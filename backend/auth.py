"""Authentication helpers: bcrypt passwords, JWTs, and session invalidation.

Two revocation mechanisms are supported:

* ``token_version`` invalidates every token issued before a global logout or a
  password change (this is the original Part 1 behaviour and is unchanged).
* ``auth_token_revocation`` records an individual JWT id so "sign out of this
  device" does not sign out the user's other sessions.

Both are checked on every authenticated request.
"""
from datetime import datetime, timedelta, timezone
from functools import wraps
import secrets

import bcrypt
import jwt
from flask import request, jsonify

from config import Config
from db import query


def hash_password(password):
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def check_password(password, hashed):
    try:
        return bcrypt.checkpw(password.encode("utf-8"), hashed.encode("utf-8"))
    except (TypeError, ValueError, AttributeError):
        return False


def create_token(investor_id, email, token_version=0, role="INVESTOR"):
    now = datetime.now(timezone.utc)
    payload = {
        "investor_id": investor_id,
        "email": email,
        "role": str(role or "INVESTOR").upper(),
        "ver": int(token_version or 0),
        "iat": now,
        "exp": now + timedelta(hours=Config.JWT_EXPIRES_HOURS),
        "jti": secrets.token_hex(8),
    }
    return jwt.encode(payload, Config.SECRET_KEY, algorithm=Config.JWT_ALGORITHM)


def decode_token(token):
    return jwt.decode(token, Config.SECRET_KEY, algorithms=[Config.JWT_ALGORITHM])


def expires_at_from_payload(payload):
    """Return a naive UTC datetime suitable for a MySQL DATETIME column."""
    try:
        exp = payload.get("exp")
        if exp is None:
            raise ValueError("no exp")
        return datetime.fromtimestamp(float(exp), timezone.utc).replace(tzinfo=None)
    except (TypeError, ValueError, OverflowError, OSError):
        return (datetime.now(timezone.utc) + timedelta(hours=Config.JWT_EXPIRES_HOURS)).replace(tzinfo=None)


def auth_required(f):
    """Require a valid JWT whose account and individual session are still active."""
    @wraps(f)
    def wrapper(*args, **kwargs):
        header = request.headers.get("Authorization", "")
        if not header.startswith("Bearer "):
            return jsonify({"error": "Missing or invalid authorization header"}), 401
        token = header.split(" ", 1)[1].strip()
        try:
            payload = decode_token(token)
            investor_id = payload["investor_id"]
        except jwt.ExpiredSignatureError:
            return jsonify({"error": "Token expired"}), 401
        except (jwt.InvalidTokenError, KeyError, TypeError):
            return jsonify({"error": "Invalid token"}), 401

        investor = query(
            """SELECT investor_id, email, token_version, account_status, role
               FROM investor WHERE investor_id=%s""",
            (investor_id,), fetchone=True)
        if not investor:
            return jsonify({"error": "Invalid token"}), 401
        if str(investor.get("account_status") or "ACTIVE").upper() != "ACTIVE":
            return jsonify({"error": "This account is no longer active"}), 403

        try:
            token_version = int(payload.get("ver", 0))
        except (TypeError, ValueError):
            token_version = -1
        if token_version != int(investor["token_version"] or 0):
            return jsonify({"error": "Session expired. Please sign in again."}), 401

        jti = str(payload.get("jti") or "")[:32]
        if jti and query("SELECT 1 FROM auth_token_revocation WHERE jti=%s", (jti,), fetchone=True):
            return jsonify({"error": "Session expired. Please sign in again."}), 401

        # Additive request context. Existing routes keep using investor_id and
        # investor_email exactly as before.
        request.investor_id = investor["investor_id"]
        request.investor_email = investor["email"]
        request.investor_role = str(investor.get("role") or "INVESTOR").upper()
        request.token_payload = payload
        request.token_jti = jti or None
        return f(*args, **kwargs)
    return wrapper


def admin_required(f):
    """Require an administrator whose current database role is still ADMIN.

    Apply after ``auth_required`` so the live role is available on the request.
    A stale JWT containing role=ADMIN cannot keep access after demotion.
    """
    @wraps(f)
    def wrapper(*args, **kwargs):
        role = str(getattr(request, "investor_role", "INVESTOR") or "INVESTOR").upper()
        if role != "ADMIN":
            return jsonify({"error": "Administrator access required"}), 403
        return f(*args, **kwargs)
    return wrapper
