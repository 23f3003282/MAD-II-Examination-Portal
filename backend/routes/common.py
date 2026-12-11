"""Helpers shared by the admin, examiner and student APIs."""
from flask import jsonify

from ..cache import cache
from ..db import EXAM_TYPES, get_db, now_str, parse_dt, rows


class ApiError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.message, self.status = message, status


def err(message, status=400):
    return jsonify(error=message), status


def require(data, *fields):
    missing = [f for f in fields if data.get(f) in (None, "")]
    if missing:
        raise ApiError("Missing field(s): " + ", ".join(missing))


TIMELINE = ("slot_creation_start", "slot_creation_end", "booking_start", "booking_end", "exam_start", "exam_end")


def validate_exam_fields(d):
    """Validate the examination form. Timeline order:
    slot creation  ->  booking  (booking may overlap the exam window for rolling vivas)
    and every slot must fit in the exam window."""
    require(d, "course_id", "title")
    if d.get("exam_type", "Viva") not in EXAM_TYPES:
        raise ApiError("Exam type must be one of: " + ", ".join(EXAM_TYPES))
    try:
        sc_s, sc_e, b_s, b_e, e_s, e_e = (parse_dt(d[k]) for k in TIMELINE)
        duration = int(d.get("duration_minutes") or 15)
    except (KeyError, ValueError):
        raise ApiError("All timeline dates are required (YYYY-MM-DDTHH:MM).")
    if not sc_s < sc_e:
        raise ApiError("Slot creation must start before it ends.")
    if not sc_e <= b_s:
        raise ApiError("Slot creation must end before student booking starts.")
    if not b_s < b_e:
        raise ApiError("Booking must start before it ends.")
    if not e_s < e_e:
        raise ApiError("Exam window start must be before its end.")
    if b_e > e_e:
        raise ApiError("Booking cannot end after the exam window ends.")
    if not 5 <= duration <= 240:
        raise ApiError("Duration must be between 5 and 240 minutes.")
    out = {k: d[k][:16] for k in TIMELINE}
    out["duration_minutes"] = duration
    return out


def exam_phase(exam):
    """What students see. Admin-controlled status, plus 'Results published'."""
    if exam["result_published"]:
        return "Results published"
    return exam["status"]


def booking_is_open(exam, now=None):
    now = now or now_str()
    return exam["status"] == "Booking Open" and exam["booking_start"] <= now <= exam["booking_end"]


def slot_creation_is_open(exam, now=None):
    now = now or now_str()
    return (exam["status"] == "Slot Creation"
            and exam["slot_creation_start"] <= now <= exam["slot_creation_end"])


EXAM_SELECT = """
SELECT e.*, c.code AS course_code, c.name AS course_name, c.status AS course_status,
       (SELECT COALESCE(SUM(max_marks),0) FROM rubric_items r WHERE r.exam_id=e.id) AS max_marks,
       (SELECT COUNT(*) FROM slots s WHERE s.exam_id=e.id AND s.status!='Cancelled') AS slot_count,
       (SELECT COALESCE(SUM(capacity),0) FROM slots s WHERE s.exam_id=e.id AND s.status!='Cancelled') AS seat_count,
       (SELECT COUNT(*) FROM bookings b WHERE b.exam_id=e.id AND b.status!='cancelled') AS booking_count,
       (SELECT COUNT(*) FROM bookings b WHERE b.exam_id=e.id AND b.status='completed') AS evaluated_count
FROM exams e JOIN courses c ON c.id = e.course_id
"""


def exam_list(where="", params=()):
    db = get_db()
    exams = rows(db.execute(EXAM_SELECT + where + " ORDER BY e.exam_start", params))
    for e in exams:
        e["phase"] = exam_phase(e)
        e["examiners"] = rows(db.execute(
            """SELECT u.id, u.name, x.completed_at FROM exam_examiners x JOIN users u ON u.id=x.examiner_id
               WHERE x.exam_id=? ORDER BY u.name""", (e["id"],)))
    return exams


def get_exam(exam_id):
    """Fresh (uncached) exam with its rubric - used by write endpoints."""
    found = exam_list(" WHERE e.id=?", (exam_id,))
    if not found:
        raise ApiError("Examination not found.", 404)
    exam = found[0]
    exam["rubric"] = rows(get_db().execute(
        "SELECT id, criterion, description, max_marks, weightage FROM rubric_items WHERE exam_id=? ORDER BY id",
        (exam_id,)))
    return exam


def cached_exam(exam_id):
    """Exam + rubric from Redis (read endpoints). Invalidated on every exam/slot/booking write."""
    return cache.get_or_set(f"exams:detail:{exam_id}", lambda: get_exam(exam_id))


def cached_schedule(exam_id):
    """Public slot schedule of an exam (no student names) - cached."""
    def build():
        return rows(get_db().execute(
            """SELECT s.id, s.start_time, s.end_time, s.capacity, s.meeting_link, s.status, s.examiner_id,
                      u.name AS examiner_name,
                      (SELECT COUNT(*) FROM bookings b WHERE b.slot_id=s.id AND b.status!='cancelled') AS booked
               FROM slots s JOIN users u ON u.id=s.examiner_id
               WHERE s.exam_id=? AND s.status!='Cancelled' ORDER BY s.start_time""", (exam_id,)))
    return cache.get_or_set(f"exams:schedule:{exam_id}", build)


def slots_with_bookings(exam_id, examiner_id=None):
    db = get_db()
    sql = """SELECT s.*, u.name AS examiner_name,
                    (SELECT COUNT(*) FROM bookings b WHERE b.slot_id=s.id AND b.status!='cancelled') AS booked
             FROM slots s JOIN users u ON u.id=s.examiner_id WHERE s.exam_id=?"""
    params = [exam_id]
    if examiner_id:
        sql += " AND s.examiner_id=?"
        params.append(examiner_id)
    slots = rows(db.execute(sql + " ORDER BY s.start_time", params))
    for s in slots:
        s["bookings"] = rows(db.execute(
            """SELECT b.id, b.status, b.booked_at, b.note, u.id AS student_id, u.name AS student_name,
                      u.roll_no, u.email, ev.total_marks, ev.max_marks, ev.remarks
               FROM bookings b JOIN users u ON u.id=b.student_id
               LEFT JOIN evaluations ev ON ev.booking_id=b.id
               WHERE b.slot_id=? AND b.status!='cancelled' ORDER BY b.booked_at""", (s["id"],)))
    return slots


def examiner_clash(db, examiner_id, start, end, ignore_slot=None):
    """Return a clashing slot row of this examiner (any exam), or None."""
    return db.execute(
        """SELECT s.start_time, x.title FROM slots s JOIN exams x ON x.id=s.exam_id
           WHERE s.examiner_id=? AND s.status!='Cancelled' AND s.start_time < ? AND s.end_time > ?
                 AND s.id != ?""", (examiner_id, end, start, ignore_slot or 0)).fetchone()
