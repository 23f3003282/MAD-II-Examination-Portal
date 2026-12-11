"""SQLite database: schema, connection helpers and demo seed data.

All tables are created in code the first time the app starts (no DB Browser).
Dates are stored as ISO strings 'YYYY-MM-DDTHH:MM', which sort correctly as text.
"""
import sqlite3
from datetime import datetime, timedelta

from flask import current_app, g
from werkzeug.security import generate_password_hash

EXAM_STATUSES = ("Draft", "Slot Creation", "Booking Open", "Closed", "Completed")
EXAM_TYPES = ("Viva", "Practical", "Project Demo", "Assessment")

SCHEMA = """
PRAGMA foreign_keys = ON;

-- One unified user table; `role` tells admin / examiner / student apart
CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    name          TEXT    NOT NULL,
    email         TEXT    NOT NULL UNIQUE,
    password_hash TEXT    NOT NULL,
    role          TEXT    NOT NULL CHECK (role IN ('admin','examiner','student')),
    phone         TEXT    DEFAULT '',
    roll_no       TEXT,                       -- students
    department    TEXT,                       -- examiners (examiner profile)
    is_active     INTEGER NOT NULL DEFAULT 1, -- admin can block / deactivate
    created_at    TEXT    NOT NULL,
    last_login    TEXT
);
-- Only ONE admin can ever exist
CREATE UNIQUE INDEX IF NOT EXISTS single_admin ON users(role) WHERE role = 'admin';

CREATE TABLE IF NOT EXISTS courses (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    code        TEXT NOT NULL UNIQUE,
    name        TEXT NOT NULL,
    description TEXT DEFAULT '',
    status      TEXT NOT NULL DEFAULT 'Active' CHECK (status IN ('Active','Inactive')),
    created_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS exams (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    course_id           INTEGER NOT NULL REFERENCES courses(id) ON DELETE CASCADE,
    title               TEXT    NOT NULL,
    exam_type           TEXT    NOT NULL DEFAULT 'Viva',
    description         TEXT    DEFAULT '',
    instructions        TEXT    DEFAULT '',     -- sent in daily reminders
    duration_minutes    INTEGER NOT NULL DEFAULT 15,
    slot_creation_start TEXT    NOT NULL,       -- examiners create slots in this period
    slot_creation_end   TEXT    NOT NULL,
    booking_start       TEXT    NOT NULL,       -- students book in this period
    booking_end         TEXT    NOT NULL,       -- also the cancellation deadline
    exam_start          TEXT    NOT NULL,       -- slots must lie in [exam_start, exam_end]
    exam_end            TEXT    NOT NULL,
    status              TEXT    NOT NULL DEFAULT 'Draft'
                        CHECK (status IN ('Draft','Slot Creation','Booking Open','Closed','Completed')),
    result_published    INTEGER NOT NULL DEFAULT 0,
    created_at          TEXT    NOT NULL
);

-- Examiners assigned to an exam (many-to-many). completed_at = examiner marked it completed
CREATE TABLE IF NOT EXISTS exam_examiners (
    exam_id      INTEGER NOT NULL REFERENCES exams(id) ON DELETE CASCADE,
    examiner_id  INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    completed_at TEXT,
    PRIMARY KEY (exam_id, examiner_id)
);

CREATE TABLE IF NOT EXISTS rubric_items (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    exam_id     INTEGER NOT NULL REFERENCES exams(id) ON DELETE CASCADE,
    criterion   TEXT    NOT NULL,
    description TEXT    DEFAULT '',
    max_marks   REAL    NOT NULL CHECK (max_marks > 0),
    weightage   REAL    NOT NULL DEFAULT 0     -- % of the total
);

CREATE TABLE IF NOT EXISTS slots (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    exam_id      INTEGER NOT NULL REFERENCES exams(id) ON DELETE CASCADE,
    examiner_id  INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    start_time   TEXT    NOT NULL,
    end_time     TEXT    NOT NULL,
    capacity     INTEGER NOT NULL DEFAULT 1 CHECK (capacity >= 1),
    meeting_link TEXT    DEFAULT '',
    status       TEXT    NOT NULL DEFAULT 'Available'
                 CHECK (status IN ('Available','Full','Cancelled','Completed'))
);

CREATE TABLE IF NOT EXISTS bookings (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    slot_id      INTEGER NOT NULL REFERENCES slots(id) ON DELETE CASCADE,
    exam_id      INTEGER NOT NULL REFERENCES exams(id) ON DELETE CASCADE,
    student_id   INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    status       TEXT    NOT NULL DEFAULT 'booked'
                 CHECK (status IN ('booked','cancelled','completed','absent')),
    booked_at    TEXT    NOT NULL,
    cancelled_at TEXT,
    note         TEXT    DEFAULT ''          -- e.g. "Rescheduled by admin"
);
-- No duplicate bookings: one active booking per student per exam
CREATE UNIQUE INDEX IF NOT EXISTS one_active_booking
    ON bookings(exam_id, student_id) WHERE status != 'cancelled';

CREATE TABLE IF NOT EXISTS evaluations (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    booking_id   INTEGER NOT NULL UNIQUE REFERENCES bookings(id) ON DELETE CASCADE,
    student_id   INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    examiner_id  INTEGER NOT NULL REFERENCES users(id),
    total_marks  REAL    NOT NULL,
    max_marks    REAL    NOT NULL,
    remarks      TEXT    DEFAULT '',
    status       TEXT    NOT NULL DEFAULT 'Submitted',
    evaluated_at TEXT    NOT NULL
);

CREATE TABLE IF NOT EXISTS evaluation_scores (
    evaluation_id  INTEGER NOT NULL REFERENCES evaluations(id) ON DELETE CASCADE,
    rubric_item_id INTEGER NOT NULL REFERENCES rubric_items(id) ON DELETE CASCADE,
    marks          REAL    NOT NULL,
    PRIMARY KEY (evaluation_id, rubric_item_id)
);

CREATE TABLE IF NOT EXISTS export_jobs (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    kind        TEXT    NOT NULL,
    status      TEXT    NOT NULL DEFAULT 'pending',  -- pending / done / failed
    file_name   TEXT,
    created_at  TEXT    NOT NULL
);
"""

FMT = "%Y-%m-%dT%H:%M"


def now_str():
    return datetime.now().strftime(FMT)


def parse_dt(value):
    """Accept 'YYYY-MM-DDTHH:MM' (HTML datetime-local) with optional seconds."""
    if not value:
        raise ValueError("date/time is required")
    return datetime.strptime(value[:16], FMT)


def connect(path):
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def get_db():
    if "db" not in g:
        g.db = connect(current_app.config["DATABASE"])
    return g.db


def close_db(_exc=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def rows(cursor_or_list):
    return [dict(r) for r in cursor_or_list]


def one(row):
    return dict(row) if row is not None else None


def refresh_slot_status(db, slot_id):
    """Keep slots.status in sync: Full when capacity is reached, Completed when the
    slot is over and every student in it is evaluated/absent. Cancelled is sticky."""
    s = db.execute("SELECT * FROM slots WHERE id=?", (slot_id,)).fetchone()
    if s is None or s["status"] == "Cancelled":
        return
    counts = db.execute(
        """SELECT SUM(status!='cancelled') AS active, SUM(status='booked') AS pending
           FROM bookings WHERE slot_id=?""", (slot_id,)).fetchone()
    active, pending = counts["active"] or 0, counts["pending"] or 0
    if active and not pending and s["end_time"] <= now_str():
        status = "Completed"
    elif active >= s["capacity"]:
        status = "Full"
    else:
        status = "Available"
    db.execute("UPDATE slots SET status=? WHERE id=?", (status, slot_id))


def init_db(path, admin_email, admin_password, seed_demo=True):
    """Create tables, the single admin superuser and (optionally) demo data."""
    conn = connect(path)
    conn.executescript(SCHEMA)
    if not conn.execute("SELECT 1 FROM users WHERE role='admin'").fetchone():
        conn.execute(
            "INSERT INTO users(name,email,password_hash,role,created_at) VALUES (?,?,?,?,?)",
            ("Super Admin", admin_email, generate_password_hash(admin_password), "admin", now_str()),
        )
        if seed_demo:
            _seed(conn)
    conn.commit()
    conn.close()


def _seed(conn):
    """Small, realistic demo data so every dashboard has something to show."""
    t = now_str()
    pw = generate_password_hash
    for name, email, dept, phone in [("Dr. Meera Iyer", "meera@emp.com", "Computer Science", "9840000001"),
                                     ("Prof. Arjun Rao", "arjun@emp.com", "Data Science", "9840000002")]:
        conn.execute("""INSERT INTO users(name,email,password_hash,role,department,phone,created_at)
                        VALUES (?,?,?,?,?,?,?)""", (name, email, pw("examiner123"), "examiner", dept, phone, t))
    for name, email, roll in [("Sanjoli Vashisth", "sanjoli@emp.com", "23f1000001"),
                              ("Rahul Verma", "rahul@emp.com", "23f1000002"),
                              ("Ananya Das", "ananya@emp.com", "23f1000003")]:
        conn.execute("INSERT INTO users(name,email,password_hash,role,roll_no,created_at) VALUES (?,?,?,?,?,?)",
                     (name, email, pw("student123"), "student", roll, t))
    # user ids: 1 admin, 2 Meera, 3 Arjun, 4 Sanjoli, 5 Rahul, 6 Ananya
    for code, name, desc in [("BSCS2003", "Modern Application Development I", "Flask, Jinja2, SQLite"),
                             ("BSCS2006", "Modern Application Development II", "Vue, REST APIs, Redis, Celery"),
                             ("BSDA2001", "Machine Learning Foundations", "Linear algebra, probability, optimisation")]:
        conn.execute("INSERT INTO courses(code,name,description,created_at) VALUES (?,?,?,?)", (code, name, desc, t))

    def at(days, hour=10, minute=0):
        d = datetime.now().replace(hour=hour, minute=minute, second=0, microsecond=0) + timedelta(days=days)
        return d.strftime(FMT)

    instr = "Keep your ID card and project ready. Join the meeting 5 minutes early."
    exams = [
        # course, title, type, desc, duration, sc_start, sc_end, b_start, b_end, ex_start, ex_end, status, published
        (1, "MAD I Project Viva", "Project Demo", "Project demo + code walkthrough", 20,
         at(-30), at(-22), at(-21), at(-8), at(-6, 9), at(-3, 18), "Completed", 1),
        (2, "MAD II Project Viva", "Viva", "Vue + Flask project defence", 15,
         at(-10), at(-3), at(-2), at(3), at(-1, 9), at(6, 18), "Booking Open", 0),
        (3, "MLF Oral Exam", "Viva", "Concept questions from weeks 1-8", 20,
         at(-1), at(4), at(5), at(8), at(9, 9), at(12, 18), "Slot Creation", 0),
        (3, "MLF Practical Assessment", "Assessment", "Hands-on notebook task", 30,
         at(10), at(14), at(15), at(18), at(20, 9), at(24, 18), "Draft", 0),
    ]
    for e in exams:
        conn.execute(
            """INSERT INTO exams(course_id,title,exam_type,description,duration_minutes,slot_creation_start,
               slot_creation_end,booking_start,booking_end,exam_start,exam_end,status,result_published,
               instructions,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", (*e, instr, t))
    for exam_id, ex_id in [(1, 2), (2, 2), (2, 3), (3, 3), (3, 2), (4, 3)]:
        conn.execute("INSERT INTO exam_examiners(exam_id,examiner_id) VALUES (?,?)", (exam_id, ex_id))
    conn.execute("UPDATE exam_examiners SET completed_at=? WHERE exam_id=1", (at(-3),))

    rubric = {
        1: [("Functionality", "All core features work", 10), ("Code quality", "Structure, naming", 5),
            ("Viva answers", "Understanding of own code", 5)],
        2: [("Core functionality", "", 10), ("Backend jobs & caching", "Celery, Redis", 5),
            ("UI / UX", "", 5), ("Viva answers", "", 10)],
        3: [("Concept clarity", "", 10), ("Problem solving", "", 10)],
        4: [("Correctness", "", 15), ("Explanation", "", 5)],
    }
    for exam_id, items in rubric.items():
        total = sum(m for _, _, m in items)
        for crit, desc, mx in items:
            conn.execute("""INSERT INTO rubric_items(exam_id,criterion,description,max_marks,weightage)
                            VALUES (?,?,?,?,?)""", (exam_id, crit, desc, mx, round(100 * mx / total, 1)))

    link = "https://meet.google.com/emp-demo"
    slot_defs = [
        (1, 2, at(-5, 10), at(-5, 10, 20)), (1, 2, at(-5, 10, 30), at(-5, 10, 50)),
        (1, 2, at(-4, 11), at(-4, 11, 20)),                                     # ids 1-3 (done)
        (2, 2, at(1, 10), at(1, 10, 15)), (2, 2, at(1, 10, 30), at(1, 10, 45)),
        (2, 3, at(2, 14), at(2, 14, 15)), (2, 3, at(2, 14, 30), at(2, 14, 45)),  # ids 4-7
        (3, 3, at(9, 11), at(9, 11, 20)), (3, 3, at(10, 11), at(10, 11, 20)),    # ids 8-9
        (2, 2, at(-1, 15), at(-1, 15, 15)),                                     # id 10: held, needs marks
    ]
    for exam_id, ex_id, s, e in slot_defs:
        conn.execute("INSERT INTO slots(exam_id,examiner_id,start_time,end_time,meeting_link) VALUES (?,?,?,?,?)",
                     (exam_id, ex_id, s, e, link))

    for slot_id, student_id, scores, remark in [
        (1, 4, [9, 4, 5], "Excellent demo and clear answers."),
        (2, 5, [7, 3, 3], "Works well; revise ORM relationships."),
        (3, 6, [8, 4, 4], "Good project, minor UI issues."),
    ]:
        bid = conn.execute("INSERT INTO bookings(slot_id,exam_id,student_id,status,booked_at) VALUES (?,?,?,?,?)",
                           (slot_id, 1, student_id, "completed", at(-10))).lastrowid
        ev = conn.execute(
            """INSERT INTO evaluations(booking_id,student_id,examiner_id,total_marks,max_marks,remarks,evaluated_at)
               VALUES (?,?,?,?,?,?,?)""", (bid, student_id, 2, sum(scores), 20, remark, at(-5, 12))).lastrowid
        for rubric_id, marks in zip([1, 2, 3], scores):
            conn.execute("INSERT INTO evaluation_scores VALUES (?,?,?)", (ev, rubric_id, marks))
    for slot_id, student_id in [(4, 5), (10, 4)]:   # Rahul tomorrow, Sanjoli held yesterday
        conn.execute("INSERT INTO bookings(slot_id,exam_id,student_id,status,booked_at) VALUES (?,?,?,?,?)",
                     (slot_id, 2, student_id, "booked", at(-2)))
    for sid in range(1, 11):
        refresh_slot_status(conn, sid)
