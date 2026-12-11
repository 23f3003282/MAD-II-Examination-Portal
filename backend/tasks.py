"""Background jobs (Celery + Redis).

Scheduled jobs (Celery beat):
  * daily_reminders  - every day at 18:00: remind students of tomorrow's exam
                        (name, date/time, examiner, instructions) by email
                        + optional Google Chat webhook
  * monthly_report   - 1st of every month 08:00: HTML statistics report to the admin
User-triggered async jobs:
  * export_csv                 - student exports exam history as CSV (admin/examiner
                                 can export bookings); email alert when ready
  * send_result_notifications  - mail students when admin publishes results

Run:
  celery -A celery_worker.celery worker --loglevel=info
  celery -A celery_worker.celery beat   --loglevel=info

If Celery is not installed, `dispatch()` runs the job in a background thread so
the app still works during local development.
"""
import csv
import json
import os
import smtplib
import threading
import urllib.request
from datetime import datetime, timedelta
from email.mime.text import MIMEText

from .db import FMT, connect, now_str

try:
    from celery import Celery
    from celery.schedules import crontab
except ImportError:  # pragma: no cover
    Celery = None

SETTINGS = {}

if Celery is not None:
    celery = Celery("emp_v2")
else:  # minimal stand-in so the decorators below still work
    class _Shim:
        conf = {}

        def task(self, fn=None, **_kw):
            def wrap(f):
                f.delay = lambda *a, **k: threading.Thread(target=f, args=a, kwargs=k, daemon=True).start()
                return f
            return wrap(fn) if fn else wrap
    celery = _Shim()


def init_celery(app):
    SETTINGS.update(app.config)
    if Celery is None:
        return
    celery.conf.update(
        broker_url=app.config["CELERY_BROKER_URL"],
        result_backend=app.config["CELERY_RESULT_BACKEND"],
        timezone="Asia/Kolkata",
        beat_schedule={
            "daily-reminders": {"task": "backend.tasks.daily_reminders",
                                "schedule": crontab(hour=18, minute=0)},
            "monthly-report": {"task": "backend.tasks.monthly_report",
                               "schedule": crontab(day_of_month=1, hour=8, minute=0)},
        },
    )


def dispatch(task, *args):
    """Queue a task. Falls back to running it now (inline) if the broker is down,
    so a user action never fails just because Redis/Celery is not running."""
    if SETTINGS.get("TESTING"):
        return task(*args)
    try:
        return task.delay(*args)
    except Exception:
        return task(*args)


# ------------------------------------------------------------------ helpers
def _db():
    return connect(SETTINGS["DATABASE"])


def send_mail(to, subject, html):
    """Always keep a copy in outbox/ (handy for the viva demo); also try SMTP."""
    os.makedirs(SETTINGS["OUTBOX_DIR"], exist_ok=True)
    safe = "".join(ch if ch.isalnum() else "_" for ch in f"{datetime.now():%Y%m%d%H%M%S%f}_{to}")
    with open(os.path.join(SETTINGS["OUTBOX_DIR"], safe + ".html"), "w", encoding="utf-8") as f:
        f.write(f"<!-- To: {to} | Subject: {subject} -->\n{html}")
    if not SETTINGS.get("SMTP_HOST") or SETTINGS.get("TESTING"):
        return False
    try:
        msg = MIMEText(html, "html")
        msg["Subject"], msg["From"], msg["To"] = subject, SETTINGS["MAIL_FROM"], to
        with smtplib.SMTP(SETTINGS["SMTP_HOST"], SETTINGS["SMTP_PORT"], timeout=5) as s:
            s.send_message(msg)
        return True
    except OSError:
        return False


def post_gchat(text):
    url = SETTINGS.get("GCHAT_WEBHOOK")
    if not url:
        return
    req = urllib.request.Request(url, data=json.dumps({"text": text}).encode(),
                                 headers={"Content-Type": "application/json"})
    try:
        urllib.request.urlopen(req, timeout=5)
    except OSError:
        pass


def _page(title, body):
    return f"""<div style="font-family:Arial,sans-serif;max-width:640px">
<h2 style="color:#4338ca">{title}</h2>{body}
<p style="color:#888;font-size:12px">Examination Management Portal V2</p></div>"""


# ------------------------------------------------------------------ scheduled
@celery.task(name="backend.tasks.daily_reminders")
def daily_reminders():
    """Daily (18:00): remind every student who has an examination tomorrow.
    Contains exam name, date & time, assigned examiner and instructions."""
    tomorrow = (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d")
    conn = _db()
    items = conn.execute(
        """SELECT u.name, u.email, e.title, e.instructions, s.start_time, s.end_time, s.meeting_link,
                  x.name AS examiner
           FROM bookings b JOIN slots s ON s.id=b.slot_id JOIN users u ON u.id=b.student_id
           JOIN exams e ON e.id=b.exam_id JOIN users x ON x.id=s.examiner_id
           WHERE b.status='booked' AND date(s.start_time)=?""", (tomorrow,)).fetchall()
    conn.close()
    for r in items:
        date, start = r["start_time"].split("T")
        end = r["end_time"].split("T")[1]
        link = f"<li>Meeting link: <a href='{r['meeting_link']}'>{r['meeting_link']}</a></li>" if r["meeting_link"] else ""
        send_mail(r["email"], f"Reminder: {r['title']} tomorrow", _page(
            "Examination reminder",
            f"<p>Hi {r['name']},</p><ul><li>Examination: <b>{r['title']}</b></li>"
            f"<li>Date &amp; time: <b>{date}, {start} - {end}</b></li><li>Examiner: {r['examiner']}</li>{link}</ul>"
            f"<p><b>Instructions:</b> {r['instructions'] or 'Join 5 minutes early.'}</p>"))
        post_gchat(f"Reminder for {r['name']}: {r['title']} on {date} at {start} with {r['examiner']}.")
    return f"{len(items)} reminder(s) sent"


@celery.task(name="backend.tasks.monthly_report")
def monthly_report():
    """1st of every month (08:00): HTML statistics report of the previous month, mailed to the admin."""
    
    first_this = datetime.now().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    first_prev, first_this = first_this, datetime.now() + timedelta(days=1)
    # first_prev = (first_this - timedelta(days=1)).replace(day=1)
    lo, hi = first_prev.strftime(FMT), first_this.strftime(FMT)
    label = first_prev.strftime("%B %Y")
    conn = _db()
    one = lambda sql, *p: conn.execute(sql, p).fetchone()[0] or 0
    conducted = one("""SELECT COUNT(DISTINCT s.exam_id) FROM slots s JOIN bookings b ON b.slot_id=s.id
                       WHERE s.start_time>=? AND s.start_time<? AND b.status IN ('completed','absent')""", lo, hi)
    evaluated = one("SELECT COUNT(DISTINCT student_id) FROM evaluations WHERE evaluated_at>=? AND evaluated_at<?", lo, hi)
    completed = one("""SELECT COUNT(*) FROM bookings b JOIN slots s ON s.id=b.slot_id
                       WHERE b.status='completed' AND s.start_time>=? AND s.start_time<?""", lo, hi)
    pending = one("""SELECT COUNT(*) FROM bookings b JOIN slots s ON s.id=b.slot_id
                     WHERE b.status='booked' AND s.start_time<?""", hi)
    cancelled = one("SELECT COUNT(*) FROM bookings WHERE status='cancelled' AND cancelled_at>=? AND cancelled_at<?", lo, hi)
    active = conn.execute(
        """SELECT u.name, COUNT(ev.id) AS n FROM evaluations ev JOIN users u ON u.id=ev.examiner_id
           WHERE ev.evaluated_at>=? AND ev.evaluated_at<? GROUP BY u.id ORDER BY n DESC LIMIT 5""", (lo, hi)).fetchall()
    per_exam = conn.execute(
        """SELECT e.title, COUNT(b.id) AS total, SUM(b.status='completed') AS done, AVG(ev.total_marks*100.0/ev.max_marks) AS avg
           FROM bookings b JOIN slots s ON s.id=b.slot_id JOIN exams e ON e.id=b.exam_id
           LEFT JOIN evaluations ev ON ev.booking_id=b.id
           WHERE s.start_time>=? AND s.start_time<? AND b.status!='cancelled' GROUP BY e.id""", (lo, hi)).fetchall()
    admin = conn.execute("SELECT email FROM users WHERE role='admin'").fetchone()
    conn.close()
    card = lambda k, v: (f"<td style='padding:10px;background:#eef2ff;border-radius:8px;text-align:center'>"
                         f"<div style='font-size:22px;font-weight:bold'>{v}</div><div style='font-size:12px'>{k}</div></td>")
    examiners = "".join(f"<li>{r['name']} - {r['n']} evaluation(s)</li>" for r in active) or "<li>No evaluations</li>"
    exams = "".join(f"<tr><td>{r['title']}</td><td>{r['total']}</td><td>{r['done'] or 0}</td>"
                    f"<td>{'-' if r['avg'] is None else f'{r[3]:.1f}%'}</td></tr>" for r in per_exam)
    html = _page(f"Monthly examination report: {label}",
                 "<table cellspacing=6><tr>" + card("Exams conducted", conducted) + card("Students evaluated", evaluated)
                 + card("Completed bookings", completed) + card("Pending evaluations", pending)
                 + card("Cancellations", cancelled) + "</tr></table>"
                 + f"<h3>Most active examiners</h3><ol>{examiners}</ol>"
                 + "<h3>By examination</h3><table border=1 cellpadding=6 style='border-collapse:collapse'>"
                 + f"<tr><th>Exam</th><th>Bookings</th><th>Evaluated</th><th>Avg score</th></tr>{exams}</table>")
    send_mail(admin["email"], f"EMP monthly report - {label}", html)
    return f"report for {label} sent"


# ------------------------------------------------------------------ user-triggered
@celery.task(name="backend.tasks.send_result_notifications")
def send_result_notifications(exam_id):
    conn = _db()
    rows = conn.execute(
        """SELECT u.name, u.email, e.title, ev.total_marks, ev.max_marks
           FROM evaluations ev JOIN bookings b ON b.id=ev.booking_id JOIN users u ON u.id=b.student_id
           JOIN exams e ON e.id=b.exam_id WHERE b.exam_id=?""", (exam_id,)).fetchall()
    conn.close()
    for r in rows:
        send_mail(r["email"], f"Result published: {r['title']}", _page(
            "Your result is out",
            f"<p>Hi {r['name']}, you scored <b>{r['total_marks']:g} / {r['max_marks']:g}</b> in "
            f"{r['title']}. Log in to see the rubric-wise breakdown and remarks.</p>"))
    return len(rows)


STUDENT_SQL = """SELECT st.roll_no AS student_id, e.title AS exam, c.code || ' - ' || c.name AS course,
                        s.start_time AS exam_date, x.name AS examiner,
                        CASE WHEN e.result_published=1 THEN ev.total_marks END AS marks,
                        CASE WHEN e.result_published=1 THEN ev.max_marks END AS max_marks, b.status
                 FROM bookings b JOIN slots s ON s.id=b.slot_id JOIN exams e ON e.id=b.exam_id
                 JOIN courses c ON c.id=e.course_id JOIN users st ON st.id=b.student_id
                 JOIN users x ON x.id=s.examiner_id LEFT JOIN evaluations ev ON ev.booking_id=b.id
                 WHERE b.student_id=? ORDER BY s.start_time"""
STAFF_SQL = """SELECT e.title AS exam, c.code AS course, st.name AS student, st.roll_no, st.email,
                      s.start_time AS slot_start, x.name AS examiner, b.status,
                      ev.total_marks, ev.max_marks, ev.remarks
               FROM bookings b JOIN slots s ON s.id=b.slot_id JOIN exams e ON e.id=b.exam_id
               JOIN courses c ON c.id=e.course_id JOIN users st ON st.id=b.student_id
               JOIN users x ON x.id=s.examiner_id LEFT JOIN evaluations ev ON ev.booking_id=b.id"""


@celery.task(name="backend.tasks.export_csv")
def export_csv(job_id):
    """Student: own examination history. Examiner: bookings in own slots. Admin: everything.
    When done, the job is marked 'done' and an email alert is sent."""
    conn = _db()
    job = conn.execute("""SELECT j.*, u.role, u.name, u.email FROM export_jobs j JOIN users u ON u.id=j.user_id
                          WHERE j.id=?""", (job_id,)).fetchone()
    try:
        if job["role"] == "student":
            data = conn.execute(STUDENT_SQL, (job["user_id"],)).fetchall()
            header = ["Student ID", "Examination Name", "Course", "Examination Date", "Examiner",
                      "Marks Obtained", "Max Marks", "Booking Status"]
        else:
            sql, params = STAFF_SQL, ()
            if job["role"] == "examiner":
                sql, params = sql + " WHERE s.examiner_id=?", (job["user_id"],)
            data = conn.execute(sql + " ORDER BY e.title, s.start_time", params).fetchall()
            header = ["Exam", "Course", "Student", "Roll no", "Email", "Slot", "Examiner",
                      "Status", "Marks", "Max marks", "Remarks"]
        os.makedirs(SETTINGS["EXPORT_DIR"], exist_ok=True)
        name = f"emp_{job['role']}_export_{job_id}_{datetime.now():%Y%m%d_%H%M%S}.csv"
        with open(os.path.join(SETTINGS["EXPORT_DIR"], name), "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(header)
            w.writerows([tuple(r) for r in data])
        conn.execute("UPDATE export_jobs SET status='done', file_name=? WHERE id=?", (name, job_id))
    except Exception:
        conn.execute("UPDATE export_jobs SET status='failed' WHERE id=?", (job_id,))
        raise
    finally:
        conn.commit()
        conn.close()
    send_mail(job["email"], "Your EMP export is ready", _page(
        "CSV export ready", f"<p>Hi {job['name']}, your export <b>{name}</b> ({len(data)} rows) is ready. "
                            f"Download it from your dashboard.</p>"))
    return name
