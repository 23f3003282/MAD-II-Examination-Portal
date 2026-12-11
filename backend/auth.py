"""JWT token authentication and role-based access control.

On login the server returns a JWT (HS256) whose payload is
    {"sub": user_id, "role": "...", "iat": issued_at, "exp": expiry}
signed with the app SECRET_KEY. The Vue app stores it and sends it on every
request as `Authorization: Bearer <token>` (or `Authentication-Token`).

The JWT is built with Python's standard library (hmac + hashlib + base64),
so no extra package is needed:   header.payload.signature  (base64url parts)

@role_required(...) verifies the signature and expiry, loads the user, rejects
blocked users and checks the role.
"""
import base64
import hashlib
import hmac
import json
import time
from functools import wraps

from flask import current_app, g, jsonify, request

from .db import get_db


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _sign(msg: str) -> str:
    key = current_app.config["SECRET_KEY"].encode()
    return _b64(hmac.new(key, msg.encode(), hashlib.sha256).digest())


def make_token(user):
    now = int(time.time())
    header = _b64(json.dumps({"alg": "HS256", "typ": "JWT"}).encode())
    payload = _b64(json.dumps({"sub": user["id"], "role": user["role"], "iat": now,
                               "exp": now + current_app.config["TOKEN_MAX_AGE"]}).encode())
    return f"{header}.{payload}.{_sign(header + '.' + payload)}"


def decode_token(token):
    """Return the payload dict, or None if the token is malformed, tampered or expired."""
    try:
        header, payload, signature = token.split(".")
        if not hmac.compare_digest(signature, _sign(header + "." + payload)):
            return None
        data = json.loads(_unb64(payload))
        return data if data.get("exp", 0) > time.time() else None
    except (ValueError, json.JSONDecodeError):
        return None


def _read_token():
    auth = request.headers.get("Authorization", "")
    token = auth[7:] if auth.startswith("Bearer ") else request.headers.get("Authentication-Token")
    return decode_token(token) if token else None


def role_required(*roles):
    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            data = _read_token()
            if not data:
                return jsonify(error="Please log in again."), 401
            user = get_db().execute("SELECT * FROM users WHERE id=?", (data["sub"],)).fetchone()
            if user is None or not user["is_active"]:
                return jsonify(error="Account not found or blocked by admin."), 401
            if roles and user["role"] not in roles:
                return jsonify(error="You are not allowed to do this."), 403
            g.user = dict(user)
            return fn(*args, **kwargs)
        return wrapper
    return decorator


def public_user(u):
    """User dict without the password hash."""
    u = dict(u)
    u.pop("password_hash", None)
    return u
