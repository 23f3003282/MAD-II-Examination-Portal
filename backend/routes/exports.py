"""Async CSV export: the request only creates a job; Celery writes the file and
emails an alert when it is ready. The Vue page polls GET /api/exports until the
job is 'done' (then shows a toast) and downloads it.

Students export their own examination history (the required job); admin and
examiners can also export the bookings they are responsible for."""
import os

from flask import Blueprint, current_app, g, jsonify, send_from_directory

from ..auth import role_required
from ..db import get_db, now_str, rows
from ..tasks import dispatch, export_csv
from .common import ApiError

bp = Blueprint("exports", __name__, url_prefix="/api/exports")


@bp.post("")
@role_required("admin", "examiner", "student")
def start_export():
    db = get_db()
    job_id = db.execute("INSERT INTO export_jobs(user_id,kind,created_at) VALUES (?,?,?)",
                        (g.user["id"], "history_csv" if g.user["role"] == "student" else "bookings_csv", now_str())).lastrowid
    db.commit()
    dispatch(export_csv, job_id)
    return jsonify(id=job_id, message="Export started. You will be alerted when the CSV is ready."), 202


@bp.get("")
@role_required("admin", "examiner", "student")
def list_exports():
    return jsonify(rows(get_db().execute(
        "SELECT * FROM export_jobs WHERE user_id=? ORDER BY id DESC LIMIT 10", (g.user["id"],))))


@bp.get("/<int:jid>/download")
@role_required("admin", "examiner", "student")
def download(jid):
    job = get_db().execute("SELECT * FROM export_jobs WHERE id=? AND user_id=?", (jid, g.user["id"])).fetchone()
    if job is None or job["status"] != "done":
        raise ApiError("Export not ready.", 404)
    return send_from_directory(os.path.abspath(current_app.config["EXPORT_DIR"]), job["file_name"],
                               as_attachment=True)
