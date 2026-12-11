"""Examiner APIs: assigned exams, slot management (only in the slot-creation
period), rubric-based evaluation, and marking an examination completed."""
from datetime import timedelta

from flask import Blueprint, g, jsonify, request

from ..auth import role_required
from ..cache import cache
from ..db import FMT, get_db, now_str, one, parse_dt, refresh_slot_status, rows
from .common import (ApiError, cached_exam, examiner_clash, exam_list, get_exam, require,
                     slot_creation_is_open, slots_with_bookings)

bp = Blueprint("examiner", __name__, url_prefix="/api/examiner")


def _changed():
    cache.invalidate("exams:", "admin:")


def _assigned_exam(exam_id, fresh=False):
    ok = get_db().execute("SELECT 1 FROM exam_examiners WHERE exam_id=? AND examiner_id=?",
                          (exam_id, g.user["id"])).fetchone()
    if not ok:
        raise ApiError("This examination is not assigned to you.", 403)
    return get_exam(exam_id) if fresh else cached_exam(exam_id)


def _slots_editable(exam):
    """Slots may be changed only before student booking begins."""
    return exam["status"] in ("Draft", "Slot Creation") and now_str() < exam["booking_start"]


@bp.get("/summary")
@role_required("examiner")
def summary():
    db, uid, now = get_db(), g.user["id"], now_str()
    q = lambda sql, *p: db.execute(sql, (uid, *p)).fetchone()[0]
    return jsonify(
        exams=q("SELECT COUNT(*) FROM exam_examiners WHERE examiner_id=?"),
        slots=q("SELECT COUNT(*) FROM slots WHERE examiner_id=? AND status!='Cancelled'"),
        booked_students=q("""SELECT COUNT(*) FROM bookings b JOIN slots s ON s.id=b.slot_id
                             WHERE s.examiner_id=? AND b.status!='cancelled'"""),
        pending=q("""SELECT COUNT(*) FROM bookings b JOIN slots s ON s.id=b.slot_id
                     WHERE s.examiner_id=? AND b.status='booked' AND s.start_time<=?""", now),
        today=rows(db.execute(
            """SELECT s.start_time, s.end_time, e.title, u.name AS student_name, b.id AS booking_id, b.status
               FROM slots s JOIN exams e ON e.id=s.exam_id
               JOIN bookings b ON b.slot_id=s.id AND b.status!='cancelled'
               JOIN users u ON u.id=b.student_id
               WHERE s.examiner_id=? AND date(s.start_time)=date(?) ORDER BY s.start_time""", (uid, now))),
    )


@bp.get("/exams")
@role_required("examiner")
def my_exams():
    exams = exam_list(" WHERE e.id IN (SELECT exam_id FROM exam_examiners WHERE examiner_id=?)", (g.user["id"],))
    for e in exams:
        e["slot_creation_open"] = slot_creation_is_open(e)
        e["i_completed"] = any(x["id"] == g.user["id"] and x["completed_at"] for x in e["examiners"])
    return jsonify(exams)


@bp.get("/exams/<int:eid>")
@role_required("examiner")
def exam_detail(eid):
    exam = dict(_assigned_exam(eid))
    exam["slots"] = slots_with_bookings(eid, g.user["id"])
    exam["slot_creation_open"] = slot_creation_is_open(exam)
    exam["slots_editable"] = _slots_editable(exam)
    exam["i_completed"] = any(x["id"] == g.user["id"] and x["completed_at"] for x in exam["examiners"])
    return jsonify(exam)


def _check_slot_times(db, exam, start, end, ignore_slot=None):
    if start >= end:
        raise ApiError("Slot start must be before its end.")
    if start < parse_dt(exam["exam_start"]) or end > parse_dt(exam["exam_end"]):
        raise ApiError(f"Slots must lie inside the exam window ({exam['exam_start']} to {exam['exam_end']}).")
    clash = examiner_clash(db, g.user["id"], start.strftime(FMT), end.strftime(FMT), ignore_slot)
    if clash:
        raise ApiError(f"Overlaps your existing slot at {clash['start_time']} ({clash['title']}).", 409)


@bp.post("/exams/<int:eid>/slots")
@role_required("examiner")
def create_slots(eid):
    """Create one slot, or many back-to-back slots when `duration` is given.
    body: start_time, end_time, capacity, meeting_link, duration (min, optional), gap (min, optional)"""
    exam = _assigned_exam(eid, fresh=True)
    if not slot_creation_is_open(exam):
        raise ApiError(f"Slot creation is closed (status: {exam['status']}, period "
                       f"{exam['slot_creation_start']} to {exam['slot_creation_end']}).")
    d = request.get_json(silent=True) or {}
    require(d, "start_time", "end_time")
    try:
        start, end = parse_dt(d["start_time"]), parse_dt(d["end_time"])
        capacity = int(d.get("capacity") or 1)
        duration = int(d.get("duration") or 0)
        gap = int(d.get("gap") or 0)
    except ValueError:
        raise ApiError("Invalid date or number.")
    if capacity < 1 or duration < 0 or gap < 0:
        raise ApiError("Capacity, duration and break must be positive.")

    pieces = []
    if duration:
        cur = start
        while cur + timedelta(minutes=duration) <= end:
            pieces.append((cur, cur + timedelta(minutes=duration)))
            cur += timedelta(minutes=duration + gap)
        if not pieces:
            raise ApiError("The time range is shorter than one slot.")
        if len(pieces) > 60:
            raise ApiError("That would create more than 60 slots; choose a smaller range.")
    else:
        pieces.append((start, end))

    db = get_db()
    for s, e in pieces:
        _check_slot_times(db, exam, s, e)
    db.executemany(
        "INSERT INTO slots(exam_id,examiner_id,start_time,end_time,capacity,meeting_link) VALUES (?,?,?,?,?,?)",
        [(eid, g.user["id"], s.strftime(FMT), e.strftime(FMT), capacity, d.get("meeting_link", "")) for s, e in pieces])
    db.commit()
    _changed()
    return jsonify(message=f"{len(pieces)} slot(s) created."), 201


def _my_slot(sid):
    slot = get_db().execute("SELECT * FROM slots WHERE id=? AND examiner_id=?", (sid, g.user["id"])).fetchone()
    if slot is None:
        raise ApiError("Slot not found.", 404)
    exam = get_exam(slot["exam_id"])
    if not _slots_editable(exam):
        raise ApiError("Student booking has begun; slots can no longer be changed (ask the admin).")
    if get_db().execute("SELECT 1 FROM bookings WHERE slot_id=? AND status!='cancelled'", (sid,)).fetchone():
        raise ApiError("Students have booked this slot.", 409)
    return dict(slot), exam


@bp.put("/slots/<int:sid>")
@role_required("examiner")
def update_slot(sid):
    slot, exam = _my_slot(sid)
    d = request.get_json(silent=True) or {}
    try:
        start = parse_dt(d.get("start_time") or slot["start_time"])
        end = parse_dt(d.get("end_time") or slot["end_time"])
        capacity = int(d.get("capacity") or slot["capacity"])
    except ValueError:
        raise ApiError("Invalid date or number.")
    if capacity < 1:
        raise ApiError("Capacity must be at least 1.")
    db = get_db()
    _check_slot_times(db, exam, start, end, ignore_slot=sid)
    db.execute("UPDATE slots SET start_time=?, end_time=?, capacity=?, meeting_link=? WHERE id=?",
               (start.strftime(FMT), end.strftime(FMT), capacity, d.get("meeting_link", slot["meeting_link"]), sid))
    db.commit()
    _changed()
    return jsonify(message="Slot updated.")


@bp.delete("/slots/<int:sid>")
@role_required("examiner")
def delete_slot(sid):
    _my_slot(sid)
    db = get_db()
    db.execute("DELETE FROM slots WHERE id=?", (sid,))
    db.commit()
    _changed()
    return jsonify(message="Slot removed.")


def _my_booking(bid):
    """Examiners can only open bookings that are in THEIR slots."""
    b = get_db().execute(
        """SELECT b.*, s.start_time, s.end_time, s.examiner_id, u.name AS student_name, u.roll_no, u.email
           FROM bookings b JOIN slots s ON s.id=b.slot_id JOIN users u ON u.id=b.student_id
           WHERE b.id=?""", (bid,)).fetchone()
    if b is None or b["examiner_id"] != g.user["id"]:
        raise ApiError("Booking not found in your slots.", 404)
    return dict(b)


@bp.get("/bookings/<int:bid>")
@role_required("examiner")
def booking_detail(bid):
    b = _my_booking(bid)
    db = get_db()
    b["exam"] = cached_exam(b["exam_id"])
    ev = one(db.execute("SELECT * FROM evaluations WHERE booking_id=?", (bid,)).fetchone())
    if ev:
        ev["scores"] = {r["rubric_item_id"]: r["marks"] for r in db.execute(
            "SELECT * FROM evaluation_scores WHERE evaluation_id=?", (ev["id"],))}
    b["evaluation"] = ev
    return jsonify(b)


@bp.post("/bookings/<int:bid>/evaluate")
@role_required("examiner")
def evaluate(bid):
    """body: {scores: {rubric_item_id: marks}, remarks}"""
    b = _my_booking(bid)
    exam = get_exam(b["exam_id"])
    if exam["result_published"]:
        raise ApiError("Results are published; marks are locked.")
    if b["status"] == "cancelled":
        raise ApiError("This booking was cancelled.")
    if b["start_time"] > now_str():
        raise ApiError("You can evaluate only after the slot has started.")
    d = request.get_json(silent=True) or {}
    scores = d.get("scores") or {}
    total, clean = 0.0, []
    for item in exam["rubric"]:
        raw = scores.get(str(item["id"]), scores.get(item["id"]))
        try:
            marks = float(raw)
        except (TypeError, ValueError):
            raise ApiError(f"Enter marks for '{item['criterion']}'.")
        if not 0 <= marks <= item["max_marks"]:
            raise ApiError(f"Marks for '{item['criterion']}' must be between 0 and {item['max_marks']:g}.")
        clean.append((item["id"], marks))
        total += marks

    db = get_db()
    existing = db.execute("SELECT id FROM evaluations WHERE booking_id=?", (bid,)).fetchone()
    if existing:
        ev_id = existing["id"]
        db.execute("UPDATE evaluations SET total_marks=?, max_marks=?, remarks=?, evaluated_at=? WHERE id=?",
                   (total, exam["max_marks"], d.get("remarks", ""), now_str(), ev_id))
        db.execute("DELETE FROM evaluation_scores WHERE evaluation_id=?", (ev_id,))
    else:
        ev_id = db.execute(
            """INSERT INTO evaluations(booking_id,student_id,examiner_id,total_marks,max_marks,remarks,evaluated_at)
               VALUES (?,?,?,?,?,?,?)""",
            (bid, b["student_id"], g.user["id"], total, exam["max_marks"], d.get("remarks", ""), now_str())).lastrowid
    db.executemany("INSERT INTO evaluation_scores VALUES (?,?,?)", [(ev_id, rid, m) for rid, m in clean])
    db.execute("UPDATE bookings SET status='completed' WHERE id=?", (bid,))
    refresh_slot_status(db, b["slot_id"])
    db.commit()
    _changed()
    return jsonify(message=f"Saved: {total:g} / {exam['max_marks']:g}", total=total)


@bp.post("/bookings/<int:bid>/absent")
@role_required("examiner")
def mark_absent(bid):
    b = _my_booking(bid)
    if b["start_time"] > now_str():
        raise ApiError("You can mark absence only after the slot has started.")
    if b["status"] != "booked":
        raise ApiError("Only a pending booking can be marked absent.")
    db = get_db()
    db.execute("UPDATE bookings SET status='absent' WHERE id=?", (bid,))
    refresh_slot_status(db, b["slot_id"])
    db.commit()
    _changed()
    return jsonify(message="Marked absent.")


@bp.post("/exams/<int:eid>/complete")
@role_required("examiner")
def complete_exam(eid):
    """Examiner marks the examination completed for their part. When every
    assigned examiner has done so, the exam status becomes 'Completed'."""
    _assigned_exam(eid, fresh=True)
    db, uid = get_db(), g.user["id"]
    pending = db.execute(
        """SELECT COUNT(*) FROM bookings b JOIN slots s ON s.id=b.slot_id
           WHERE b.exam_id=? AND s.examiner_id=? AND b.status='booked'""", (eid, uid)).fetchone()[0]
    if pending:
        raise ApiError(f"{pending} student(s) in your slots are not evaluated / marked absent yet.")
    db.execute("UPDATE exam_examiners SET completed_at=? WHERE exam_id=? AND examiner_id=?", (now_str(), eid, uid))
    left = db.execute("SELECT COUNT(*) FROM exam_examiners WHERE exam_id=? AND completed_at IS NULL",
                      (eid,)).fetchone()[0]
    if not left:
        db.execute("UPDATE exams SET status='Completed' WHERE id=?", (eid,))
    db.commit()
    _changed()
    return jsonify(message="Marked completed." + ("" if left else " All examiners are done: exam is Completed."))
