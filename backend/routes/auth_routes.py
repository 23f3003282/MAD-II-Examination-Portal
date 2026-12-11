"""Login, student registration and current-user endpoints."""
import re

from flask import Blueprint, g, jsonify, request
from werkzeug.security import check_password_hash, generate_password_hash

from ..auth import make_token, public_user, role_required
from ..cache import cache
from ..db import get_db, now_str
from .common import ApiError, require

bp = Blueprint("auth", __name__, url_prefix="/api/auth")
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


@bp.post("/login")
def login():
    data = request.get_json(silent=True) or {}
    require(data, "email", "password")
    db = get_db()
    user = db.execute("SELECT * FROM users WHERE email=?", (data["email"].strip().lower(),)).fetchone()
    if user is None or not check_password_hash(user["password_hash"], data["password"]):
        raise ApiError("Invalid email or password.", 401)
    if not user["is_active"]:
        raise ApiError("Your account has been blocked by the admin.", 403)
    db.execute("UPDATE users SET last_login=? WHERE id=?", (now_str(), user["id"]))
    db.commit()
    return jsonify(token=make_token(user), user=public_user(user))


@bp.post("/register")
def register():
    """Only students self-register. Examiners are added by the admin."""
    data = request.get_json(silent=True) or {}
    require(data, "name", "email", "password", "roll_no")
    email = data["email"].strip().lower()
    if not EMAIL_RE.match(email):
        raise ApiError("Please enter a valid email.")
    if len(data["password"]) < 6:
        raise ApiError("Password must be at least 6 characters.")
    db = get_db()
    if db.execute("SELECT 1 FROM users WHERE email=?", (email,)).fetchone():
        raise ApiError("An account with this email already exists.", 409)
    db.execute(
        "INSERT INTO users(name,email,password_hash,role,roll_no,created_at) VALUES (?,?,?,?,?,?)",
        (data["name"].strip(), email, generate_password_hash(data["password"]), "student",
         data["roll_no"].strip(), now_str()),
    )
    db.commit()
    cache.invalidate("admin:")
    return jsonify(message="Registered successfully. Please log in."), 201


@bp.get("/me")
@role_required()
def me():
    return jsonify(user=public_user(g.user))


@bp.put("/profile")
@role_required()
def update_profile():
    """Any user can edit name / phone (and roll no or department); password change needs the current one."""
    d = request.get_json(silent=True) or {}
    require(d, "name")
    db, u = get_db(), g.user
    extra_col = {"student": "roll_no", "examiner": "department"}.get(u["role"])
    db.execute("UPDATE users SET name=?, phone=? WHERE id=?", (d["name"].strip(), d.get("phone", "").strip(), u["id"]))
    if extra_col and d.get(extra_col) is not None:
        db.execute(f"UPDATE users SET {extra_col}=? WHERE id=?", (str(d[extra_col]).strip(), u["id"]))
    if d.get("new_password"):
        if not check_password_hash(u["password_hash"], d.get("current_password", "")):
            raise ApiError("Current password is wrong.")
        if len(d["new_password"]) < 6:
            raise ApiError("New password must be at least 6 characters.")
        db.execute("UPDATE users SET password_hash=? WHERE id=?", (generate_password_hash(d["new_password"]), u["id"]))
    db.commit()
    cache.invalidate("admin:", "exams:")
    user = db.execute("SELECT * FROM users WHERE id=?", (u["id"],)).fetchone()
    return jsonify(user=public_user(user), message="Profile updated.")
