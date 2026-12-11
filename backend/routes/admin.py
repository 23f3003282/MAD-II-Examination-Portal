"""Admin APIs: dashboard/statistics, courses, examiners & users, examinations
(timeline, status, rubric), all slots (reschedule / change examiner / cancel),
all bookings (search / reschedule) and result publication."""
import sqlite3
from datetime import datetime, timedelta

from flask import Blueprint, jsonify, request
from werkzeug.security import generate_password_hash

from ..auth import public_user, role_required
from ..cache import cache
from ..db import EXAM_STATUSES, get_db, now_str, one, parse_dt, refresh_slot_status, rows
from .common import (ApiError, examiner_clash, exam_list, get_exam, require, slots_with_bookings,
                     validate_exam_fields)

bp = Blueprint("admin", __name__, url_prefix="/api/admin")


def _changed():
    """Any admin write can change dashboards, exam lists, schedules and rubrics."""
    cache.invalidate("admin:", "exams:")


# ---------------------------------------------------------------- dashboard + reports
@bp.get("/stats")
@role_required("admin")
def stats():
    def build():
        db = get_db()
        count = lambda sql: db.execute(sql).fetchone()[0]
        since = (datetime.now() - timedelta(days=13)).strftime("%Y-%m-%d")
        trend = {r["day"]: r["n"] for r in db.execute(
            "SELECT substr(booked_at,1,10) AS day, COUNT(*) AS n FROM bookings WHERE booked_at>=? GROUP BY day",
            (since,))}
        days = [(datetime.now() - timedelta(days=i)).strftime("%Y-%m-%d") for i in range(13, -1, -1)]
        return {
            "courses": count("SELECT COUNT(*) FROM courses"),
            "exams": count("SELECT COUNT(*) FROM exams"),
            "students": count("SELECT COUNT(*) FROM users WHERE role='student'"),
            "examiners": count("SELECT COUNT(*) FROM users WHERE role='examiner'"),
            "slots": count("SELECT COUNT(*) FROM slots WHERE status!='Cancelled'"),
            "bookings": count("SELECT COUNT(*) FROM bookings"),
            "active_bookings": count("SELECT COUNT(*) FROM bookings WHERE status='booked'"),
            "evaluated": count("SELECT COUNT(*) FROM bookings WHERE status='completed'"),
            "exams_by_status": rows(db.execute("SELECT status, COUNT(*) AS n FROM exams GROUP BY status")),
            "per_exam": rows(db.execute(
                """SELECT e.title, COUNT(b.id) AS bookings,
                          COALESCE(SUM(b.status='completed'),0) AS evaluated
                   FROM exams e LEFT JOIN bookings b ON b.exam_id=e.id AND b.status!='cancelled'
                   GROUP BY e.id ORDER BY e.exam_start""")),
            "examiner_workload": rows(db.execute(
                """SELECT u.name, (SELECT COUNT(*) FROM slots s WHERE s.examiner_id=u.id AND s.status!='Cancelled') AS slots,
                          (SELECT COUNT(*) FROM evaluations ev WHERE ev.examiner_id=u.id) AS evaluations
                   FROM users u WHERE u.role='examiner' ORDER BY u.name""")),
            "booking_trend": [{"day": d, "n": trend.get(d, 0)} for d in days],
        }
    return jsonify(cache.get_or_set("admin:stats", build))


# ---------------------------------------------------------------- courses
@bp.get("/courses")
@role_required("admin")
def list_courses():
    q = f"%{request.args.get('q', '').strip()}%"
    return jsonify(rows(get_db().execute(
        """SELECT c.*, (SELECT COUNT(*) FROM exams e WHERE e.course_id=c.id) AS exam_count
           FROM courses c WHERE c.code LIKE ? OR c.name LIKE ? ORDER BY c.code""", (q, q))))


def _course_values(d):
    require(d, "code", "name")
    status = d.get("status") or "Active"
    if status not in ("Active", "Inactive"):
        raise ApiError("Course status must be Active or Inactive.")
    return d["code"].strip().upper(), d["name"].strip(), d.get("description", ""), status


@bp.post("/courses")
@role_required("admin")
def create_course():
    vals = _course_values(request.get_json(silent=True) or {})
    db = get_db()
    try:
        cid = db.execute("INSERT INTO courses(code,name,description,status,created_at) VALUES (?,?,?,?,?)",
                         (*vals, now_str())).lastrowid
    except sqlite3.IntegrityError:
        raise ApiError("A course with this code already exists.", 409)
    db.commit()
    _changed()
    return jsonify(one(db.execute("SELECT * FROM courses WHERE id=?", (cid,)).fetchone())), 201


@bp.put("/courses/<int:cid>")
@role_required("admin")
def update_course(cid):
    vals = _course_values(request.get_json(silent=True) or {})
    db = get_db()
    try:
        cur = db.execute("UPDATE courses SET code=?, name=?, description=?, status=? WHERE id=?", (*vals, cid))
    except sqlite3.IntegrityError:
        raise ApiError("A course with this code already exists.", 409)
    if cur.rowcount == 0:
        raise ApiError("Course not found.", 404)
    db.commit()
    _changed()
    return jsonify(message="Course updated.")


@bp.delete("/courses/<int:cid>")
@role_required("admin")
def delete_course(cid):
    db = get_db()
    if db.execute("DELETE FROM courses WHERE id=?", (cid,)).rowcount == 0:
        raise ApiError("Course not found.", 404)
    db.commit()
    _changed()
    return jsonify(message="Course and its examinations deleted.")


# ---------------------------------------------------------------- users / examiners
@bp.get("/users")
@role_required("admin")
def list_users():
    role = request.args.get("role", "")
    q = f"%{request.args.get('q', '').strip()}%"
    sql = """SELECT * FROM users WHERE role!='admin'
             AND (name LIKE ? OR email LIKE ? OR IFNULL(roll_no,'') LIKE ? OR IFNULL(department,'') LIKE ?)"""
    params = [q, q, q, q]
    if role:
        sql += " AND role=?"
        params.append(role)
    db = get_db()
    users = [public_user(u) for u in db.execute(sql + " ORDER BY role, name", params)]
    for u in users:
        if u["role"] == "student":
            u["bookings"] = db.execute(
                "SELECT COUNT(*) FROM bookings WHERE student_id=? AND status!='cancelled'", (u["id"],)).fetchone()[0]
        else:
            u["exams"] = db.execute(
                "SELECT COUNT(*) FROM exam_examiners WHERE examiner_id=?", (u["id"],)).fetchone()[0]
    return jsonify(users)


@bp.post("/examiners")
@role_required("admin")
def create_examiner():
    d = request.get_json(silent=True) or {}
    require(d, "name", "email", "password")
    if len(d["password"]) < 6:
        raise ApiError("Password must be at least 6 characters.")
    db = get_db()
    try:
        cur = db.execute(
            """INSERT INTO users(name,email,password_hash,role,department,phone,created_at)
               VALUES (?,?,?,?,?,?,?)""",
            (d["name"].strip(), d["email"].strip().lower(), generate_password_hash(d["password"]),
             "examiner", d.get("department", ""), d.get("phone", ""), now_str()))
    except sqlite3.IntegrityError:
        raise ApiError("This email is already registered.", 409)
    db.commit()
    _changed()
    return jsonify(id=cur.lastrowid, message="Examiner added."), 201


@bp.put("/examiners/<int:uid>")
@role_required("admin")
def update_examiner(uid):
    d = request.get_json(silent=True) or {}
    require(d, "name")
    db = get_db()
    cur = db.execute("UPDATE users SET name=?, department=?, phone=? WHERE id=? AND role='examiner'",
                     (d["name"].strip(), d.get("department", ""), d.get("phone", ""), uid))
    if cur.rowcount == 0:
        raise ApiError("Examiner not found.", 404)
    if d.get("password"):
        db.execute("UPDATE users SET password_hash=? WHERE id=?", (generate_password_hash(d["password"]), uid))
    db.commit()
    _changed()
    return jsonify(message="Examiner updated.")


@bp.post("/users/<int:uid>/toggle")
@role_required("admin")
def toggle_user(uid):
    db = get_db()
    if db.execute("UPDATE users SET is_active = 1 - is_active WHERE id=? AND role!='admin'", (uid,)).rowcount == 0:
        raise ApiError("User not found.", 404)
    db.commit()
    _changed()
    active = db.execute("SELECT is_active FROM users WHERE id=?", (uid,)).fetchone()[0]
    return jsonify(is_active=active, message="User activated." if active else "User deactivated.")


# ---------------------------------------------------------------- examinations
@bp.get("/exams")
@role_required("admin")
def list_exams():
    exams = exam_list()
    q = request.args.get("q", "").strip().lower()
    status = request.args.get("status", "")
    if q:
        exams = [e for e in exams if q in (e["title"] + e["course_code"] + e["course_name"]).lower()]
    if status:
        exams = [e for e in exams if e["status"] == status]
    return jsonify(exams)


def _save_examiners(db, exam_id, examiner_ids):
    valid = {r[0] for r in db.execute("SELECT id FROM users WHERE role='examiner'")}
    ids = {int(i) for i in examiner_ids or []}
    if not ids:
        raise ApiError("Assign at least one examiner.")
    if not ids <= valid:
        raise ApiError("Unknown examiner selected.")
    current = {r[0] for r in db.execute("SELECT examiner_id FROM exam_examiners WHERE exam_id=?", (exam_id,))}
    for removed in current - ids:
        if db.execute("SELECT 1 FROM slots WHERE exam_id=? AND examiner_id=? AND status!='Cancelled'",
                      (exam_id, removed)).fetchone():
            raise ApiError("This examiner already has slots in the exam. Move them first (All slots → change examiner).")
        db.execute("DELETE FROM exam_examiners WHERE exam_id=? AND examiner_id=?", (exam_id, removed))
    for added in ids - current:
        db.execute("INSERT INTO exam_examiners(exam_id,examiner_id) VALUES (?,?)", (exam_id, added))


def _save_rubric(db, exam_id, rubric):
    if not rubric:
        raise ApiError("Add at least one rubric criterion.")
    items = []
    for r in rubric:
        crit = (r.get("criterion") or "").strip()
        try:
            mx = float(r.get("max_marks"))
        except (TypeError, ValueError):
            raise ApiError("Rubric max marks must be numbers.")
        if not crit or mx <= 0:
            raise ApiError("Every rubric row needs a criterion and positive max marks.")
        items.append((r.get("id"), crit, (r.get("description") or "").strip(), mx))
    total = sum(i[3] for i in items)
    evaluated = db.execute("SELECT 1 FROM evaluations ev JOIN bookings b ON b.id=ev.booking_id WHERE b.exam_id=?",
                           (exam_id,)).fetchone()
    existing = {r[0] for r in db.execute("SELECT id FROM rubric_items WHERE exam_id=?", (exam_id,))}
    keep = {int(i[0]) for i in items if i[0]}
    if evaluated and (existing != keep or any(not i[0] for i in items)):
        raise ApiError("Students are already evaluated: you can edit criteria text but not add or remove criteria.")
    for rid in existing - keep:
        db.execute("DELETE FROM rubric_items WHERE id=?", (rid,))
    for rid, crit, desc, mx in items:
        weight = round(100 * mx / total, 1)   # weightage = share of total marks
        if rid and int(rid) in existing:
            if evaluated:   # max marks frozen once marks exist
                db.execute("UPDATE rubric_items SET criterion=?, description=? WHERE id=?", (crit, desc, rid))
            else:
                db.execute("UPDATE rubric_items SET criterion=?, description=?, max_marks=?, weightage=? WHERE id=?",
                           (crit, desc, mx, weight, rid))
        else:
            db.execute("""INSERT INTO rubric_items(exam_id,criterion,description,max_marks,weightage)
                          VALUES (?,?,?,?,?)""", (exam_id, crit, desc, mx, weight))


def _exam_values(d, t):
    return (d["course_id"], d["title"].strip(), d.get("exam_type") or "Viva", d.get("description", ""),
            d.get("instructions", ""), t["duration_minutes"], t["slot_creation_start"], t["slot_creation_end"],
            t["booking_start"], t["booking_end"], t["exam_start"], t["exam_end"])


@bp.post("/exams")
@role_required("admin")
def create_exam():
    d = request.get_json(silent=True) or {}
    t = validate_exam_fields(d)
    db = get_db()
    if not db.execute("SELECT 1 FROM courses WHERE id=?", (d["course_id"],)).fetchone():
        raise ApiError("Course not found.", 404)
    status = d.get("status") or "Draft"
    if status not in EXAM_STATUSES:
        raise ApiError("Invalid status.")
    exam_id = db.execute(
        """INSERT INTO exams(course_id,title,exam_type,description,instructions,duration_minutes,
           slot_creation_start,slot_creation_end,booking_start,booking_end,exam_start,exam_end,status,created_at)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", (*_exam_values(d, t), status, now_str())).lastrowid
    try:
        _save_examiners(db, exam_id, d.get("examiner_ids"))
        _save_rubric(db, exam_id, d.get("rubric"))
    except ApiError:
        db.rollback()
        raise
    db.commit()
    _changed()
    return jsonify(get_exam(exam_id)), 201


@bp.get("/exams/<int:eid>")
@role_required("admin")
def exam_detail(eid):
    exam = get_exam(eid)
    exam["slots"] = slots_with_bookings(eid)
    return jsonify(exam)


@bp.put("/exams/<int:eid>")
@role_required("admin")
def update_exam(eid):
    d = request.get_json(silent=True) or {}
    t = validate_exam_fields(d)
    db = get_db()
    get_exam(eid)
    outside = db.execute(
        "SELECT COUNT(*) FROM slots WHERE exam_id=? AND status!='Cancelled' AND (start_time<? OR end_time>?)",
        (eid, t["exam_start"], t["exam_end"])).fetchone()[0]
    if outside:
        raise ApiError(f"{outside} existing slot(s) fall outside the new exam window.")
    db.execute(
        """UPDATE exams SET course_id=?, title=?, exam_type=?, description=?, instructions=?, duration_minutes=?,
           slot_creation_start=?, slot_creation_end=?, booking_start=?, booking_end=?, exam_start=?, exam_end=?
           WHERE id=?""", (*_exam_values(d, t), eid))
    try:
        _save_examiners(db, eid, d.get("examiner_ids"))
        _save_rubric(db, eid, d.get("rubric"))
    except ApiError:
        db.rollback()
        raise
    db.commit()
    _changed()
    return jsonify(get_exam(eid))


@bp.delete("/exams/<int:eid>")
@role_required("admin")
def delete_exam(eid):
    db = get_db()
    if db.execute("DELETE FROM exams WHERE id=?", (eid,)).rowcount == 0:
        raise ApiError("Examination not found.", 404)
    db.commit()
    _changed()
    return jsonify(message="Examination deleted.")


@bp.post("/exams/<int:eid>/status")
@role_required("admin")
def set_status(eid):
    """Open/close examiner slot creation and student booking:
    Draft -> Slot Creation -> Booking Open -> Closed -> Completed (admin may move in any direction)."""
    status = (request.get_json(silent=True) or {}).get("status")
    if status not in EXAM_STATUSES:
        raise ApiError("Status must be one of: " + ", ".join(EXAM_STATUSES))
    db = get_db()
    exam = get_exam(eid)
    if status == "Booking Open" and not exam["slot_count"]:
        raise ApiError("No slots exist yet - keep slot creation open until examiners add slots.")
    db.execute("UPDATE exams SET status=? WHERE id=?", (status, eid))
    db.commit()
    _changed()
    return jsonify(message=f"{exam['title']}: status set to {status}.")


@bp.post("/exams/<int:eid>/publish")
@role_required("admin")
def publish(eid):
    """Publish (or hide) results. Publishing mails every evaluated student in the background."""
    d = request.get_json(silent=True) or {}
    flag = 1 if d.get("publish", True) else 0
    db = get_db()
    exam = get_exam(eid)
    pending = db.execute("SELECT COUNT(*) FROM bookings WHERE exam_id=? AND status='booked'", (eid,)).fetchone()[0]
    if flag and pending and not d.get("force"):
        raise ApiError(f"{pending} booked student(s) are not evaluated yet. Publish anyway?", 409)
    db.execute("UPDATE exams SET result_published=? WHERE id=?", (flag, eid))
    db.commit()
    _changed()
    if flag:
        from ..tasks import dispatch, send_result_notifications
        dispatch(send_result_notifications, eid)
    return jsonify(message=("Results published for " if flag else "Results hidden for ") + exam["title"])


# ---------------------------------------------------------------- all examiner slots
@bp.get("/slots")
@role_required("admin")
def all_slots():
    sql = """SELECT s.*, e.title AS exam_title, u.name AS examiner_name,
                    (SELECT COUNT(*) FROM bookings b WHERE b.slot_id=s.id AND b.status!='cancelled') AS booked
             FROM slots s JOIN exams e ON e.id=s.exam_id JOIN users u ON u.id=s.examiner_id WHERE 1=1"""
    params = []
    for arg, col in (("exam_id", "s.exam_id"), ("examiner_id", "s.examiner_id"), ("status", "s.status")):
        if request.args.get(arg):
            sql += f" AND {col}=?"
            params.append(request.args[arg])
    return jsonify(rows(get_db().execute(sql + " ORDER BY s.start_time", params)))


@bp.put("/slots/<int:sid>")
@role_required("admin")
def admin_update_slot(sid):
    """Exceptional changes: reschedule the slot time and/or change its examiner.
    Booked students move with the slot (they are emailed by the daily reminder)."""
    d = request.get_json(silent=True) or {}
    db = get_db()
    slot = db.execute("SELECT * FROM slots WHERE id=?", (sid,)).fetchone()
    if slot is None:
        raise ApiError("Slot not found.", 404)
    exam = get_exam(slot["exam_id"])
    try:
        start = parse_dt(d.get("start_time") or slot["start_time"])
        end = parse_dt(d.get("end_time") or slot["end_time"])
    except ValueError:
        raise ApiError("Invalid date.")
    examiner_id = int(d.get("examiner_id") or slot["examiner_id"])
    if start >= end:
        raise ApiError("Slot start must be before its end.")
    if start < parse_dt(exam["exam_start"]) or end > parse_dt(exam["exam_end"]):
        raise ApiError("The slot must stay inside the exam window.")
    if not db.execute("SELECT 1 FROM users WHERE id=? AND role='examiner' AND is_active=1", (examiner_id,)).fetchone():
        raise ApiError("Examiner not found.")
    s, e = start.strftime("%Y-%m-%dT%H:%M"), end.strftime("%Y-%m-%dT%H:%M")
    clash = examiner_clash(db, examiner_id, s, e, ignore_slot=sid)
    if clash:
        raise ApiError(f"That examiner is busy at {clash['start_time']} ({clash['title']}).", 409)
    if examiner_id != slot["examiner_id"]:
        if db.execute("SELECT 1 FROM evaluations ev JOIN bookings b ON b.id=ev.booking_id WHERE b.slot_id=?",
                      (sid,)).fetchone():
            raise ApiError("Students in this slot are already evaluated; the examiner cannot change.")
        db.execute("INSERT OR IGNORE INTO exam_examiners(exam_id,examiner_id) VALUES (?,?)",
                   (slot["exam_id"], examiner_id))
    db.execute("UPDATE slots SET start_time=?, end_time=?, examiner_id=? WHERE id=?", (s, e, examiner_id, sid))
    db.execute("UPDATE bookings SET note='Rescheduled by admin' WHERE slot_id=? AND status='booked'", (sid,))
    refresh_slot_status(db, sid)
    db.commit()
    _changed()
    return jsonify(message="Slot updated.")


@bp.post("/slots/<int:sid>/cancel")
@role_required("admin")
def admin_cancel_slot(sid):
    db = get_db()
    if db.execute("UPDATE slots SET status='Cancelled' WHERE id=?", (sid,)).rowcount == 0:
        raise ApiError("Slot not found.", 404)
    n = db.execute("""UPDATE bookings SET status='cancelled', cancelled_at=?, note='Slot cancelled by admin'
                      WHERE slot_id=? AND status='booked'""", (now_str(), sid)).rowcount
    db.commit()
    _changed()
    return jsonify(message=f"Slot cancelled; {n} booking(s) released.")


# ---------------------------------------------------------------- all bookings
@bp.get("/bookings")
@role_required("admin")
def all_bookings():
    sql = """SELECT b.id, b.status, b.booked_at, b.note, b.exam_id, b.slot_id, s.start_time, s.end_time,
                    e.title AS exam_title, st.name AS student_name, st.roll_no, ex.name AS examiner_name,
                    ev.total_marks, ev.max_marks
             FROM bookings b JOIN slots s ON s.id=b.slot_id JOIN exams e ON e.id=b.exam_id
             JOIN users st ON st.id=b.student_id JOIN users ex ON ex.id=s.examiner_id
             LEFT JOIN evaluations ev ON ev.booking_id=b.id WHERE 1=1"""
    params = []
    if request.args.get("exam_id"):
        sql += " AND b.exam_id=?"
        params.append(request.args["exam_id"])
    if request.args.get("status"):
        sql += " AND b.status=?"
        params.append(request.args["status"])
    if request.args.get("q"):
        q = f"%{request.args['q'].strip()}%"
        sql += " AND (st.name LIKE ? OR IFNULL(st.roll_no,'') LIKE ? OR e.title LIKE ? OR ex.name LIKE ?)"
        params += [q, q, q, q]
    return jsonify(rows(get_db().execute(sql + " ORDER BY s.start_time DESC", params)))


@bp.post("/bookings/<int:bid>/reschedule")
@role_required("admin")
def reschedule_booking(bid):
    """Move a student to another slot of the same exam (possibly another examiner).
    Booking-period rules are skipped (admin override), capacity still applies."""
    new_slot_id = (request.get_json(silent=True) or {}).get("slot_id")
    db = get_db()
    b = db.execute("SELECT * FROM bookings WHERE id=?", (bid,)).fetchone()
    if b is None:
        raise ApiError("Booking not found.", 404)
    if b["status"] != "booked":
        raise ApiError("Only an active (not yet evaluated) booking can be rescheduled.")
    slot = db.execute("SELECT * FROM slots WHERE id=?", (new_slot_id,)).fetchone()
    if slot is None or slot["exam_id"] != b["exam_id"] or slot["status"] == "Cancelled":
        raise ApiError("Choose an open slot of the same examination.")
    if slot["id"] == b["slot_id"]:
        raise ApiError("The student is already in this slot.")
    taken = db.execute("SELECT COUNT(*) FROM bookings WHERE slot_id=? AND status!='cancelled'", (slot["id"],)).fetchone()[0]
    if taken >= slot["capacity"]:
        raise ApiError("That slot is full.", 409)
    db.execute("UPDATE bookings SET slot_id=?, note='Rescheduled by admin' WHERE id=?", (slot["id"], bid))
    refresh_slot_status(db, b["slot_id"])
    refresh_slot_status(db, slot["id"])
    db.commit()
    _changed()
    return jsonify(message="Booking moved to " + slot["start_time"].replace("T", " "))
