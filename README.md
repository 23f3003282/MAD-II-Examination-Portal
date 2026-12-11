# Examination Management Portal – V2 (MAD II, Sept 2026)

**Admin** sets up courses, examinations, rubrics and timelines and opens or closes each phase.
**Examiners** create slots during the slot-creation period and evaluate students with the rubric.
**Students** book one slot per examination during the booking period and see results after the admin publishes them.

| Requirement | Used | Where |
|---|---|---|
| Flask for API | Flask REST/JSON | `backend/routes/*.py` |
| VueJS for UI | Vue 3 + Vue Router (CDN) | `static/js/` |
| Jinja2 only as CDN entry point | `templates/index.html` (only template) | |
| Bootstrap for styling | Bootstrap 5 + Bootstrap Icons | `static/css/style.css` (small additions) |
| SQLite, created programmatically | `CREATE TABLE IF NOT EXISTS …` on start-up | `backend/db.py` |
| Redis for caching | cache-aside with expiry | `backend/cache.py` |
| Redis + Celery for batch jobs | worker + beat | `backend/tasks.py`, `celery_worker.py` |
| Auth: JWT based token | HS256 JWT, role-based decorator | `backend/auth.py` |
| Charts (optional) | Chart.js (CDN) on admin dashboard | `static/js/components/admin.js` |

---

## 1. Run it

```bash
python -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\activate
pip install -r requirements.txt
python app.py                     # http://127.0.0.1:5000
```
The first run creates `emp_v2.sqlite3`, the single admin and demo data.
Delete `emp_v2.sqlite3` and restart for a clean start. Demo dates are relative to the
day the database is created, so recreate it on the day of your demo.

### Redis, Celery, MailHog (Linux / macOS / WSL)
```bash
redis-server                                         # terminal 1
celery -A celery_worker.celery worker -l info        # terminal 2 (Windows native: add --pool=solo)
celery -A celery_worker.celery beat -l info          # terminal 3
MailHog                                              # terminal 4, optional: http://localhost:8025
```
Without these the app still runs: the cache falls back to memory, jobs run in-process,
and every mail is also saved as HTML in `outbox/`. `GET /api/health` shows the cache backend.

Run a scheduled job right now:
```bash
python -c "from celery_worker import flask_app; from backend.tasks import daily_reminders, monthly_report; print(daily_reminders(), monthly_report())"
```

### Tests
```bash
python -m pytest -q
```

---

## 2. Demo accounts and data

| Role | Email | Password |
|---|---|---|
| Admin (only one, created in code) | admin@emp.com | admin123 |
| Examiner | meera@emp.com / arjun@emp.com | examiner123 |
| Student | sanjoli@emp.com / rahul@emp.com / ananya@emp.com | student123 |

| Examination | Status | Demo use |
|---|---|---|
| MAD I Project Viva | Completed, results published | history, results, scorecard |
| MAD II Project Viva | Booking Open | Ananya can book; Sanjoli's viva was yesterday and waits for Meera's marks |
| MLF Oral Exam | Slot Creation | Meera/Arjun can create, edit, remove slots |
| MLF Practical Assessment | Draft | hidden from students until admin opens it |

**Viva walkthrough:** Admin → MLF Oral → Manage → status bar (open/close phases) →
Meera creates slots → Ananya books MAD II → Meera evaluates Sanjoli → Admin publishes MAD II →
Sanjoli sees result + exports history CSV.

---

## 3. Requirement checklist

**Authentication** – student register/login; admin & examiner login only (no registration);
exactly one admin (DB unique index `single_admin`); JWT; one `users` table with `role`.

**Admin**
- Dashboard: courses, examinations, students, examiners, slots, bookings + charts (bookings vs evaluated, examiner workload, 14-day booking trend, exams by status)
- Courses: create / update / delete, status Active–Inactive, search
- Examinations: create / update / delete; type (Viva / Practical / Project Demo / Assessment), duration, max marks (sum of rubric), instructions, slot-creation dates, booking dates, exam window
- Rubric: criterion, description, max marks, weightage (auto % of total)
- Examiners: add / edit (department, phone), activate / deactivate any user; search students and examiners
- **Open / close examiner slot creation and student booking** via status: Draft → Slot Creation → Booking Open → Closed → Completed
- All examiner slots page (filter by exam / examiner / status)
- Reschedule a slot (time) and **change the assigned examiner** of a slot
- Cancel a slot (its bookings are released)
- All bookings: search (student, roll no, exam, examiner) + filters; **reschedule a booking** to another slot (= reassign student to another examiner)
- Publish / unpublish results (students are emailed in the background)
- CSV export of all bookings and marks

**Examiner**
- Dashboard: assigned examinations, created slots, booked students, pending evaluations, today's schedule
- Create slots **only during the slot-creation period** (single, or split a range by duration + break), capacity, meeting link
- Update / remove slots **before booking starts**
- View booked students; evaluate **only students in their own slots** with the rubric; marks + remarks; mark absent
- **Mark examination as completed** (when all examiners have, exam status becomes Completed)

**Student**
- Dashboard: available examinations, available slots, upcoming examinations, booked slots, published results, open-for-booking list
- Search + filter examinations (course, type, status)
- Book a slot **only during the booking period**; **one slot per examination**; no clashes
- Cancel **before the booking deadline** (booking end); booking status, examination status, history
- Results with rubric breakdown and examiner feedback; printable scorecard
- Edit profile (name, phone, roll no, password)
- Export examination history as CSV (Celery job, alert when ready)

**Other core rules (enforced in the API)**
- Overbooking prevented with a DB write lock (`BEGIN IMMEDIATE`) while counting seats
- Slot status is kept automatically: Available ↔ Full (capacity reached) → Completed (all evaluated); Cancelled by admin
- Duplicate bookings prevented by a partial unique index `(exam_id, student_id) WHERE status != 'cancelled'`
- Examiner slots must lie inside the exam window and cannot overlap their other slots
- Marks locked after results are published; rubric criteria cannot be added/removed once marks exist
- Complete history is kept (cancelled bookings are not deleted)

---

## 4. Database (ER summary)

```
users ──< exam_examiners >── exams >── courses
  │                           │
  │                           ├──< rubric_items
  │                           └──< slots >── users (examiner)
  │                                  │
  └──────────< bookings >────────────┘
                  │
                  └── evaluations ──< evaluation_scores >── rubric_items
users ──< export_jobs
```
| Table | Key columns |
|---|---|
| users | id, name, email, password_hash, role (admin/examiner/student), phone, roll_no, department, is_active |
| courses | id, code, name, description, status |
| exams | id, course_id, title, exam_type, description, instructions, duration_minutes, slot_creation_start/end, booking_start/end, exam_start/end, status, result_published |
| exam_examiners | exam_id, examiner_id, completed_at |
| rubric_items | id, exam_id, criterion, description, max_marks, weightage |
| slots | id, exam_id, examiner_id, start_time, end_time, capacity, meeting_link, status |
| bookings | id, slot_id, exam_id, student_id, status (booked/cancelled/completed/absent), booked_at, cancelled_at, note |
| evaluations | id, booking_id, student_id, examiner_id, total_marks, max_marks, remarks, status, evaluated_at |
| evaluation_scores | evaluation_id, rubric_item_id, marks |
| export_jobs | id, user_id, kind, status, file_name |

Available seats = capacity − active bookings. Foreign keys cascade on delete.

---

## 5. REST API

JSON everywhere. Send `Authorization: Bearer <jwt>`.

| Method | Path | Role |
|---|---|---|
| POST | `/api/auth/login`, `/api/auth/register` | public |
| GET / PUT | `/api/auth/me`, `/api/auth/profile` | any |
| GET | `/api/admin/stats` | admin |
| GET POST, PUT DELETE | `/api/admin/courses`, `/api/admin/courses/<id>` | admin |
| GET | `/api/admin/users?role=&q=` | admin |
| POST, PUT | `/api/admin/examiners`, `/api/admin/examiners/<id>` | admin |
| POST | `/api/admin/users/<id>/toggle` | admin |
| GET POST, GET PUT DELETE | `/api/admin/exams?q=&status=`, `/api/admin/exams/<id>` | admin |
| POST | `/api/admin/exams/<id>/status` `{status}` | admin |
| POST | `/api/admin/exams/<id>/publish` `{publish, force}` | admin |
| GET | `/api/admin/slots?exam_id=&examiner_id=&status=` | admin |
| PUT / POST | `/api/admin/slots/<id>` (time, examiner), `/api/admin/slots/<id>/cancel` | admin |
| GET | `/api/admin/bookings?q=&exam_id=&status=` | admin |
| POST | `/api/admin/bookings/<id>/reschedule` `{slot_id}` | admin |
| GET | `/api/examiner/summary`, `/api/examiner/exams`, `/api/examiner/exams/<id>` | examiner |
| POST | `/api/examiner/exams/<id>/slots`, `/api/examiner/exams/<id>/complete` | examiner |
| PUT / DELETE | `/api/examiner/slots/<id>` | examiner |
| GET / POST | `/api/examiner/bookings/<id>`, `/evaluate`, `/absent` | examiner |
| GET | `/api/student/summary`, `/api/student/exams?q=&course_id=&exam_type=&phase=`, `/api/student/exams/<id>` | student |
| POST | `/api/student/slots/<id>/book`, `/api/student/bookings/<id>/cancel` | student |
| GET | `/api/student/bookings`, `/api/student/results` | student |
| POST / GET | `/api/exports`, `/api/exports/<id>/download` | student, examiner, admin |

---

## 6. Caching and jobs

**Redis caching** (`cache.get_or_set`, expiry `CACHE_TIMEOUT` = 120 s):

| Key | Content |
|---|---|
| `exams:student-list` | frequently accessed examination list |
| `exams:detail:<id>` | examination + **rubric** |
| `exams:schedule:<id>` | examination **slot schedule** with seat counts |
| `admin:stats` | dashboard statistics |

Every write calls `cache.invalidate("exams:", "admin:")`, so changes show up immediately.

**Celery jobs**

| Job | Trigger | Content |
|---|---|---|
| `daily_reminders` | beat, daily 18:00 | email (+ Google Chat webhook if `EMP_GCHAT_WEBHOOK` set) to students with an exam tomorrow: exam name, date & time, examiner, instructions, link |
| `monthly_report` | beat, 1st of month 08:00 | HTML report to admin: exams conducted, students evaluated, completed bookings, pending evaluations, cancellations, most active examiners, per-exam averages |
| `export_csv` | student clicks "Export my examination history" | CSV: Student ID, Examination Name, Course, Examination Date, Examiner, Marks Obtained, Booking Status; email alert + in-app toast when ready |
| `send_result_notifications` | admin publishes results | email to each evaluated student |

---

## 7. Configuration
Env vars (optional): `EMP_SECRET_KEY`, `EMP_DATABASE`, `EMP_TOKEN_MAX_AGE`, `EMP_REDIS_URL`, `EMP_CELERY_BROKER`,
`EMP_CELERY_BACKEND`, `EMP_CACHE_TIMEOUT`, `EMP_SMTP_HOST`, `EMP_SMTP_PORT`, `EMP_MAIL_FROM`,
`EMP_GCHAT_WEBHOOK`, `EMP_ADMIN_EMAIL`, `EMP_ADMIN_PASSWORD`.

## 8. Structure
```
app.py, celery_worker.py, requirements.txt
backend/  __init__.py (create_app)  config.py  db.py  auth.py  cache.py  tasks.py
backend/routes/  auth_routes.py  admin.py  examiner.py  student.py  exports.py  common.py
templates/index.html
static/js/  api.js  app.js  components/{shared,auth,admin,examiner,student}.js
static/css/style.css
tests/test_flow.py
```
