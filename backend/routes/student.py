"""Student APIs: dashboard, browse/search exams, book & cancel slots, history and results."""
import sqlite3

from flask import Blueprint, g, jsonify, request

from ..auth import role_required
from ..cache import cache
from ..db import get_db, now_str, refresh_slot_status, rows
from .common import ApiError, booking_is_open, cached_exam, cached_schedule, exam_list, get_exam

bp = Blueprint("student", __name__, url_prefix="/api/student")


def _visible_exams():
    """Exams students may see: not Draft, and the course is Active. Cached in Redis."""
    return cache.get_or_set(
        "exams:student-list",
        lambda: exam_list(" WHERE e.status!='Draft' AND c.status='Active'"))


def _my_active_bookings():
    return {r["exam_id"]: dict(r) for r in get_db().execute(
        """SELECT b.exam_id, b.id, b.status, b.slot_id, s.start_time FROM bookings b JOIN slots s ON s.id=b.slot_id
           WHERE b.student_id=? AND b.status!='cancelled'""", (g.user["id"],))}


@bp.get("/summary")
@role_required("student")
def summary():
    db, uid, now = get_db(), g.user["id"], now_str()
    exams = _visible_exams()
    mine = _my_active_bookings()
    open_exams = [e for e in exams if booking_is_open(e, now)]
    free_slots = 0
    for e in open_exams:
        if e["id"] not in mine:
            free_slots += sum(1 for s in cached_schedule(e["id"])
                              if s["start_time"] > now and s["booked"] < s["capacity"])
    upcoming = rows(db.execute(
        """SELECT b.id, s.start_time, s.end_time, s.meeting_link, e.title, e.exam_type, c.code AS course_code,
                  u.name AS examiner_name
           FROM bookings b JOIN slots s ON s.id=b.slot_id JOIN exams e ON e.id=b.exam_id
           JOIN courses c ON c.id=e.course_id JOIN users u ON u.id=s.examiner_id
           WHERE b.student_id=? AND b.status='booked' AND s.end_time>=? ORDER BY s.start_time""", (uid, now)))
    booked_total = db.execute("SELECT COUNT(*) FROM bookings WHERE student_id=? AND status!='cancelled'",
                              (uid,)).fetchone()[0]
    published = db.execute(
        """SELECT COUNT(*) FROM evaluations ev JOIN bookings b ON b.id=ev.booking_id
           JOIN exams e ON e.id=b.exam_id WHERE b.student_id=? AND e.result_published=1""", (uid,)).fetchone()[0]
    return jsonify(available_exams=len([e for e in open_exams if e["id"] not in mine]),
                   available_slots=free_slots, upcoming=upcoming, booked=booked_total, results=published,
                   open_exams=[{"id": e["id"], "title": e["title"], "course_code": e["course_code"],
                                "booking_end": e["booking_end"], "booked": e["id"] in mine} for e in open_exams])


@bp.get("/exams")
@role_required("student")
def browse():
    """Search + filters: q (title/course), course_id, exam_type, phase (status)."""
    exams = _visible_exams()
    q = request.args.get("q", "").strip().lower()
    course_id = request.args.get("course_id", "")
    etype = request.args.get("exam_type", "")
    phase = request.args.get("phase", "")
    if q:
        exams = [e for e in exams if q in (e["title"] + e["course_code"] + e["course_name"]).lower()]
    if course_id:
        exams = [e for e in exams if str(e["course_id"]) == course_id]
    if etype:
        exams = [e for e in exams if e["exam_type"] == etype]
    if phase:
        exams = [e for e in exams if e["phase"] == phase]
    mine = _my_active_bookings()
    for e in exams:
        e["my_booking"] = mine.get(e["id"])
        e["booking_open"] = booking_is_open(e)
    courses = rows(get_db().execute("SELECT id, code, name FROM courses WHERE status='Active' ORDER BY code"))
    return jsonify(exams=exams, courses=courses)


@bp.get("/exams/<int:eid>")
@role_required("student")
def exam_slots(eid):
    exam = dict(cached_exam(eid))
    if exam["status"] == "Draft" or exam["course_status"] != "Active":
        raise ApiError("Examination not found.", 404)
    now = now_str()
    exam["slots"] = []
    for s in cached_schedule(eid):        # schedule comes from Redis, no student names
        s["available"] = s["capacity"] - s["booked"]
        s["is_past"] = s["start_time"] <= now
        exam["slots"].append(s)
    exam["booking_open"] = booking_is_open(exam, now)
    exam["can_cancel_until"] = exam["booking_end"]
    mine = get_db().execute(
        "SELECT id, slot_id, status FROM bookings WHERE exam_id=? AND student_id=? AND status!='cancelled'",
        (eid, g.user["id"])).fetchone()
    exam["my_booking"] = dict(mine) if mine else None
    return jsonify(exam)


@bp.post("/slots/<int:sid>/book")
@role_required("student")
def book(sid):
    db = get_db()
    slot = db.execute("SELECT * FROM slots WHERE id=?", (sid,)).fetchone()
    if slot is None or slot["status"] == "Cancelled":
        raise ApiError("Slot not found.", 404)
    exam = get_exam(slot["exam_id"])
    now = now_str()
    if not booking_is_open(exam, now):
        raise ApiError("Booking is not open for this examination right now.")
    if slot["start_time"] <= now:
        raise ApiError("This slot has already started.")
    # BEGIN IMMEDIATE takes a write lock, so two students cannot grab the last seat together
    db.execute("BEGIN IMMEDIATE")
    try:
        taken = db.execute("SELECT COUNT(*) FROM bookings WHERE slot_id=? AND status!='cancelled'",
                           (sid,)).fetchone()[0]
        if taken >= slot["capacity"]:
            raise ApiError("Sorry, this slot is full.", 409)
        clash = db.execute(
            """SELECT e.title FROM bookings b JOIN slots s ON s.id=b.slot_id JOIN exams e ON e.id=b.exam_id
               WHERE b.student_id=? AND b.status='booked' AND s.start_time<? AND s.end_time>?""",
            (g.user["id"], slot["end_time"], slot["start_time"])).fetchone()
        if clash:
            raise ApiError(f"You already have '{clash['title']}' at this time.", 409)
        db.execute("INSERT INTO bookings(slot_id,exam_id,student_id,status,booked_at) VALUES (?,?,?,?,?)",
                   (sid, slot["exam_id"], g.user["id"], "booked", now))
        refresh_slot_status(db, sid)    # becomes 'Full' automatically when capacity is reached
        db.commit()
    except sqlite3.IntegrityError:
        db.rollback()
        raise ApiError("You already have a booking for this examination (one slot per exam).", 409)
    except ApiError:
        db.rollback()
        raise
    cache.invalidate("exams:", "admin:")
    return jsonify(message=f"Slot booked: {slot['start_time'].replace('T', ' ')}"), 201


@bp.post("/bookings/<int:bid>/cancel")
@role_required("student")
def cancel(bid):
    db = get_db()
    b = db.execute(
        """SELECT b.*, s.start_time, e.booking_end FROM bookings b JOIN slots s ON s.id=b.slot_id
           JOIN exams e ON e.id=b.exam_id WHERE b.id=? AND b.student_id=?""", (bid, g.user["id"])).fetchone()
    if b is None:
        raise ApiError("Booking not found.", 404)
    if b["status"] != "booked":
        raise ApiError("Only an active booking can be cancelled.")
    now = now_str()
    if now > b["booking_end"]:
        raise ApiError("The booking deadline has passed; cancellation is closed.")
    if b["start_time"] <= now:
        raise ApiError("The slot has already started; it cannot be cancelled.")
    db.execute("UPDATE bookings SET status='cancelled', cancelled_at=? WHERE id=?", (now, bid))
    refresh_slot_status(db, b["slot_id"])
    db.commit()
    cache.invalidate("exams:", "admin:")
    return jsonify(message="Booking cancelled. You can book another slot.")


@bp.get("/bookings")
@role_required("student")
def my_bookings():
    """Upcoming (future active bookings) and history (everything else)."""
    data = rows(get_db().execute(
        """SELECT b.id, b.status, b.booked_at, b.cancelled_at, b.note, s.start_time, s.end_time, s.meeting_link,
                  e.id AS exam_id, e.title, e.exam_type, e.status AS exam_status, e.result_published,
                  e.booking_end, c.code AS course_code, u.name AS examiner_name
           FROM bookings b JOIN slots s ON s.id=b.slot_id JOIN exams e ON e.id=b.exam_id
           JOIN courses c ON c.id=e.course_id JOIN users u ON u.id=s.examiner_id
           WHERE b.student_id=? ORDER BY s.start_time""", (g.user["id"],)))
    now = now_str()
    for b in data:
        b["can_cancel"] = b["status"] == "booked" and now <= b["booking_end"] and b["start_time"] > now
    upcoming = [b for b in data if b["status"] == "booked" and b["end_time"] >= now]
    history = [b for b in data if b not in upcoming][::-1]
    return jsonify(upcoming=upcoming, history=history)


@bp.get("/results")
@role_required("student")
def results():
    """Only results of exams the admin has published are visible."""
    db = get_db()
    data = rows(db.execute(
        """SELECT ev.id AS evaluation_id, ev.total_marks, ev.max_marks, ev.remarks, ev.evaluated_at,
                  e.title, e.exam_type, c.code AS course_code, c.name AS course_name,
                  u.name AS examiner_name, s.start_time, st.name AS student_name, st.roll_no
           FROM evaluations ev JOIN bookings b ON b.id=ev.booking_id JOIN exams e ON e.id=b.exam_id
           JOIN courses c ON c.id=e.course_id JOIN slots s ON s.id=b.slot_id JOIN users u ON u.id=s.examiner_id
           JOIN users st ON st.id=b.student_id
           WHERE b.student_id=? AND e.result_published=1 ORDER BY s.start_time DESC""", (g.user["id"],)))
    for r in data:
        r["breakdown"] = rows(db.execute(
            """SELECT ri.criterion, ri.max_marks, ri.weightage, es.marks FROM evaluation_scores es
               JOIN rubric_items ri ON ri.id=es.rubric_item_id WHERE es.evaluation_id=? ORDER BY ri.id""",
            (r["evaluation_id"],)))
        r["percentage"] = round(100 * r["total_marks"] / r["max_marks"], 1) if r["max_marks"] else 0
    absent = rows(db.execute(
        """SELECT e.title, c.code AS course_code FROM bookings b JOIN exams e ON e.id=b.exam_id
           JOIN courses c ON c.id=e.course_id
           WHERE b.student_id=? AND b.status='absent' AND e.result_published=1""", (g.user["id"],)))
    return jsonify(results=data, absent=absent)
