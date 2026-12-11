"""End-to-end API tests for the V2 requirements.

Run:  python -m pytest -q
"""
import os
import sqlite3
from datetime import datetime, timedelta

import pytest

from backend import create_app

FMT = "%Y-%m-%dT%H:%M"


def at(days=0, hours=0, minutes=0):
    return (datetime.now() + timedelta(days=days, hours=hours, minutes=minutes)).strftime(FMT)


@pytest.fixture()
def client(tmp_path):
    app = create_app({"TESTING": True, "DATABASE": str(tmp_path / "test.db"),
                      "EXPORT_DIR": str(tmp_path / "exports"), "OUTBOX_DIR": str(tmp_path / "outbox")})
    c = app.test_client()
    c.app = app
    return c


def login(c, email, pw):
    r = c.post("/api/auth/login", json={"email": email, "password": pw})
    assert r.status_code == 200, r.json
    return {"Authorization": "Bearer " + r.json["token"]}


def sql(c, query, *params):
    con = sqlite3.connect(c.app.config["DATABASE"])
    cur = con.execute(query, params)
    con.commit()
    out = cur.fetchall()
    con.close()
    return out


def test_auth_roles_and_profile(client):
    assert client.get("/api/admin/stats").status_code == 401
    assert client.get("/api/admin/stats", headers={"Authorization": "Bearer abc.def.ghi"}).status_code == 401
    student = login(client, "rahul@emp.com", "student123")
    assert client.get("/api/admin/stats", headers=student).status_code == 403
    assert client.post("/api/auth/register", json={"name": "N", "email": "n@x.com", "password": "secret1",
                                                   "roll_no": "24f1"}).status_code == 201
    me = client.get("/api/auth/me", headers=login(client, "n@x.com", "secret1")).json["user"]
    assert me["role"] == "student" and "password_hash" not in me
    # profile edit + password change
    r = client.put("/api/auth/profile", headers=student, json={"name": "Rahul V", "phone": "999",
                                                               "current_password": "student123",
                                                               "new_password": "newpass1"})
    assert r.status_code == 200 and r.json["user"]["name"] == "Rahul V"
    login(client, "rahul@emp.com", "newpass1")
    # only one admin can exist
    with pytest.raises(sqlite3.IntegrityError):
        sql(client, "INSERT INTO users(name,email,password_hash,role,created_at) VALUES ('x','x@y','h','admin','t')")


def test_full_workflow(client):
    admin = login(client, "admin@emp.com", "admin123")
    course = client.post("/api/admin/courses", json={"code": "bscs3001", "name": "Software Eng"}, headers=admin).json
    ex_id = client.post("/api/admin/examiners", headers=admin, json={
        "name": "Dr X", "email": "x@emp.com", "password": "examiner123", "phone": "1"}).json["id"]
    exam_body = dict(course_id=course["id"], title="SE Viva", exam_type="Viva", duration_minutes=15,
                     instructions="Bring ID", slot_creation_start=at(-1), slot_creation_end=at(0, 2),
                     booking_start=at(0, 3), booking_end=at(3), exam_start=at(0, -2), exam_end=at(5),
                     examiner_ids=[ex_id],
                     rubric=[{"criterion": "Design", "max_marks": 10}, {"criterion": "Answers", "max_marks": 10}])
    bad = dict(exam_body, slot_creation_end=at(4))   # slot creation overlapping booking
    assert client.post("/api/admin/exams", json=bad, headers=admin).status_code == 400
    exam = client.post("/api/admin/exams", json=exam_body, headers=admin).json
    eid = exam["id"]
    assert exam["status"] == "Draft" and exam["max_marks"] == 20 and exam["rubric"][0]["weightage"] == 50

    # Examiner cannot create slots while status is Draft
    examiner = login(client, "x@emp.com", "examiner123")
    start = (datetime.now() + timedelta(days=1)).replace(hour=16, minute=0)  # avoid seeded slots
    rng = {"start_time": start.strftime(FMT), "end_time": (start + timedelta(hours=1)).strftime(FMT),
           "duration": 15, "gap": 5, "capacity": 1}
    assert client.post(f"/api/examiner/exams/{eid}/slots", headers=examiner, json=rng).status_code == 400
    # Admin cannot open booking with no slots
    assert client.post(f"/api/admin/exams/{eid}/status", headers=admin, json={"status": "Booking Open"}).status_code == 400
    assert client.post(f"/api/admin/exams/{eid}/status", headers=admin, json={"status": "Slot Creation"}).status_code == 200
    r = client.post(f"/api/examiner/exams/{eid}/slots", headers=examiner, json=rng)
    assert r.status_code == 201 and r.json["message"].startswith("3 slot")
    assert client.post(f"/api/examiner/exams/{eid}/slots", headers=examiner, json={
        "start_time": start.strftime(FMT), "end_time": (start + timedelta(minutes=10)).strftime(FMT)}).status_code == 409
    assert client.post(f"/api/examiner/exams/{eid}/slots", headers=examiner, json={
        "start_time": at(10), "end_time": at(10, 1)}).status_code == 400     # outside exam window
    client.post(f"/api/examiner/exams/{eid}/slots", headers=examiner,
                json={"start_time": at(0, 0, -30), "end_time": at(0, 0, -10)})  # already-held slot
    det = client.get(f"/api/examiner/exams/{eid}", headers=examiner).json
    assert det["slot_creation_open"] and det["slots_editable"]
    s0 = [s for s in det["slots"] if s["start_time"] == start.strftime(FMT)][0]
    assert client.put(f"/api/examiner/slots/{s0['id']}", headers=examiner, json={"capacity": 2}).status_code == 200

    # Students cannot book until admin opens booking AND booking period started
    student = login(client, "ananya@emp.com", "student123")
    other = login(client, "rahul@emp.com", "student123")
    assert client.post(f"/api/student/slots/{s0['id']}/book", headers=student).status_code == 400
    client.post(f"/api/admin/exams/{eid}/status", headers=admin, json={"status": "Booking Open"})
    assert client.post(f"/api/student/slots/{s0['id']}/book", headers=student).status_code == 400  # period not started
    sql(client, "UPDATE exams SET slot_creation_end=?, booking_start=? WHERE id=?", at(-1, 1), at(-1, 2), eid)
    client.post(f"/api/admin/exams/{eid}/status", headers=admin, json={"status": "Booking Open"})  # clears cache

    # Examiner can no longer edit slots once booking has begun
    assert client.put(f"/api/examiner/slots/{s0['id']}", headers=examiner, json={"capacity": 3}).status_code == 400

    found = client.get("/api/student/exams?q=se viva", headers=student).json["exams"]
    assert [e["title"] for e in found] == ["SE Viva"] and found[0]["booking_open"]
    detail = client.get(f"/api/student/exams/{eid}", headers=student).json
    future = [s for s in detail["slots"] if not s["is_past"]]
    assert len(future) == 3 and "bookings" not in future[0]
    assert client.post(f"/api/student/slots/{s0['id']}/book", headers=student).status_code == 201
    assert client.post(f"/api/student/slots/{future[1]['id']}/book", headers=student).status_code == 409  # 1 per exam
    assert client.post(f"/api/student/slots/{s0['id']}/book", headers=other).status_code == 201         # capacity 2
    assert sql(client, "SELECT status FROM slots WHERE id=?", s0["id"])[0][0] == "Full"
    third = login(client, "sanjoli@emp.com", "student123")
    assert client.post(f"/api/student/slots/{s0['id']}/book", headers=third).status_code == 409         # full

    # Cancel (before deadline) frees the seat -> slot back to Available
    up = client.get("/api/student/bookings", headers=student).json["upcoming"]
    bid = [b for b in up if b["exam_id"] == eid][0]["id"]
    assert client.post(f"/api/student/bookings/{bid}/cancel", headers=student).status_code == 200
    assert sql(client, "SELECT status FROM slots WHERE id=?", s0["id"])[0][0] == "Available"
    assert client.post(f"/api/student/slots/{future[1]['id']}/book", headers=student).status_code == 201

    # Admin: all slots, reschedule booking to another slot, change slot examiner
    slots = client.get(f"/api/admin/slots?exam_id={eid}", headers=admin).json
    assert len(slots) == 4
    rahul_bid = [b for b in client.get(f"/api/admin/bookings?q=Rahul&exam_id={eid}", headers=admin).json][0]["id"]
    r = client.post(f"/api/admin/bookings/{rahul_bid}/reschedule", headers=admin, json={"slot_id": future[2]["id"]})
    assert r.status_code == 200
    r = client.put(f"/api/admin/slots/{future[2]['id']}", headers=admin, json={"examiner_id": 2})  # Meera takes it
    assert r.status_code == 200
    assert any(x["id"] == 2 for x in client.get(f"/api/admin/exams/{eid}", headers=admin).json["examiners"])

    # Past slot: give it a booking and evaluate it
    past = [s for s in detail["slots"] if s["is_past"]][0]
    assert client.post(f"/api/student/slots/{past['id']}/book", headers=third).status_code == 400
    sql(client, "INSERT INTO bookings(slot_id,exam_id,student_id,status,booked_at) VALUES (?,?,4,'booked',?)",
        past["id"], eid, at())
    past_bid = sql(client, "SELECT id FROM bookings WHERE slot_id=?", past["id"])[0][0]
    rubric = client.get(f"/api/examiner/bookings/{past_bid}", headers=examiner).json["exam"]["rubric"]
    assert client.post(f"/api/examiner/bookings/{past_bid}/evaluate", headers=examiner, json={
        "scores": {str(rubric[0]["id"]): 11, str(rubric[1]["id"]): 5}}).status_code == 400
    ok = {str(rubric[0]["id"]): 8, str(rubric[1]["id"]): 7.5}
    r = client.post(f"/api/examiner/bookings/{past_bid}/evaluate", headers=examiner, json={"scores": ok, "remarks": "Good"})
    assert r.status_code == 200 and r.json["total"] == 15.5
    assert sql(client, "SELECT status FROM slots WHERE id=?", past["id"])[0][0] == "Completed"
    # Meera cannot evaluate Ananya's booking in Dr X's slot
    ananya_bid = [b for b in client.get("/api/student/bookings", headers=student).json["upcoming"]
                  if b["exam_id"] == eid][0]["id"]
    meera = login(client, "meera@emp.com", "examiner123")
    assert client.get(f"/api/examiner/bookings/{ananya_bid}", headers=meera).status_code == 404

    # Examiner cannot complete while students are pending
    assert client.post(f"/api/examiner/exams/{eid}/complete", headers=examiner).status_code == 400

    # Results hidden until published
    assert all(x["title"] != "SE Viva" for x in client.get("/api/student/results", headers=third).json["results"])
    assert client.post(f"/api/admin/exams/{eid}/publish", headers=admin, json={}).status_code == 409
    assert client.post(f"/api/admin/exams/{eid}/publish", headers=admin, json={"force": True}).status_code == 200
    res = [x for x in client.get("/api/student/results", headers=third).json["results"] if x["title"] == "SE Viva"]
    assert res[0]["total_marks"] == 15.5 and len(res[0]["breakdown"]) == 2 and res[0]["remarks"] == "Good"
    assert os.listdir(client.app.config["OUTBOX_DIR"])
    assert client.post(f"/api/examiner/bookings/{past_bid}/evaluate", headers=examiner, json={"scores": ok}).status_code == 400

    # Deactivated users are locked out
    client.post("/api/admin/users/6/toggle", headers=admin)
    assert client.get("/api/student/exams", headers=student).status_code == 401


def test_examiner_completes_exam(client):
    meera = login(client, "meera@emp.com", "examiner123")
    r = client.post("/api/examiner/exams/2/complete", headers=meera)
    assert r.status_code == 400                     # Sanjoli (slot 10) not evaluated yet
    rubric = client.get("/api/examiner/bookings/5", headers=meera).json["exam"]["rubric"]
    client.post("/api/examiner/bookings/5/evaluate", headers=meera,
                json={"scores": {str(x["id"]): 5 for x in rubric}})
    # Rahul's slot is tomorrow -> still pending
    assert client.post("/api/examiner/exams/2/complete", headers=meera).status_code == 400
    sql(client, "UPDATE bookings SET status='absent' WHERE id=4")
    assert client.post("/api/examiner/exams/2/complete", headers=meera).status_code == 200
    arjun = login(client, "arjun@emp.com", "examiner123")
    r = client.post("/api/examiner/exams/2/complete", headers=arjun)
    assert "Completed" in r.json["message"]
    assert sql(client, "SELECT status FROM exams WHERE id=2")[0][0] == "Completed"


def test_exports_jobs(client):
    student = login(client, "sanjoli@emp.com", "student123")
    assert client.post("/api/exports", headers=student).status_code == 202
    job = client.get("/api/exports", headers=student).json[0]
    assert job["status"] == "done"
    text = client.get(f"/api/exports/{job['id']}/download", headers=student).data.decode()
    assert text.startswith("Student ID,Examination Name,Course,Examination Date,Examiner,Marks Obtained")
    assert "23f1000001" in text and "Rahul" not in text
    assert any("export" in open(os.path.join(client.app.config["OUTBOX_DIR"], f)).read().lower()
               for f in os.listdir(client.app.config["OUTBOX_DIR"]))       # alert mail
    examiner = login(client, "meera@emp.com", "examiner123")
    client.post("/api/exports", headers=examiner)
    ej = client.get("/api/exports", headers=examiner).json[0]
    assert "Prof. Arjun Rao" not in client.get(f"/api/exports/{ej['id']}/download", headers=examiner).data.decode()
    assert client.get(f"/api/exports/{job['id']}/download", headers=examiner).status_code == 404  # not theirs

    from backend import tasks
    assert "reminder" in tasks.daily_reminders()
    assert "report" in tasks.monthly_report()


def test_cache_invalidation_and_visibility(client):
    student = login(client, "ananya@emp.com", "student123")
    titles = [e["title"] for e in client.get("/api/student/exams", headers=student).json["exams"]]
    assert "MLF Practical Assessment" not in titles          # Draft exams are hidden
    admin = login(client, "admin@emp.com", "admin123")
    client.post("/api/admin/exams/4/status", headers=admin, json={"status": "Slot Creation"})
    titles = [e["title"] for e in client.get("/api/student/exams", headers=student).json["exams"]]
    assert "MLF Practical Assessment" in titles
    client.put("/api/admin/courses/3", headers=admin, json={"code": "BSDA2001", "name": "MLF", "status": "Inactive"})
    titles = [e["title"] for e in client.get("/api/student/exams", headers=student).json["exams"]]
    assert not any(t.startswith("MLF") for t in titles)      # inactive course hidden
