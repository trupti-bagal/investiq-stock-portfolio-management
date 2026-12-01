"""Authentication API with email OTP verification and revocable JWT sessions."""
from datetime import datetime, timedelta
import hashlib
import hmac
import re
import secrets
from urllib.parse import quote

from flask import Blueprint, request, jsonify
from mysql.connector import IntegrityError

from auth import auth_required, check_password, create_token, expires_at_from_payload, hash_password
from config import Config
from db import get_db, query
from email_service import (
    configuration_error, configuration_error_reset, delivery_error, delivery_error_reset,
    reset_delivery_configured, send_otp_email, send_password_reset_email, smtp_configured,
)

auth_bp = Blueprint("auth", __name__)

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
USERNAME_RE = re.compile(r"^[A-Za-z0-9_.-]{3,30}$")


def _clean_email(value):
    return (value or "").strip().lower()


def _clean_username(value):
    return (value or "").strip()


def _username_error(username):
    if len(username) < 3 or len(username) > 30:
        return "Username must be between 3 and 30 characters"
    if not USERNAME_RE.fullmatch(username):
        return "Username may contain only letters, numbers, dots, dashes and underscores"
    return None


def _new_otp():
    """Secure six-digit OTP as a string (never returned to API clients)."""
    return f"{secrets.randbelow(1_000_000):06d}"


def _otp_expiry():
    return datetime.now() + timedelta(minutes=Config.OTP_EXPIRY_MINUTES)


# Password-reset helpers. The raw token is never persisted or returned: only a
# keyed lookup hash and a bcrypt verification hash are stored.
def _reset_hash(value):
    key = str(Config.SECRET_KEY).encode("utf-8")
    return hmac.new(key, str(value).encode("utf-8"), hashlib.sha256).hexdigest()


def _new_reset_token():
    return secrets.token_urlsafe(32)


def _reset_expiry():
    return datetime.now() + timedelta(minutes=Config.PASSWORD_RESET_EXPIRY_MINUTES)


def _reset_neutral_message():
    return "If an account exists for that email, a password reset link has been sent."


def _reset_invalid_message():
    return "This password reset link is invalid or has expired."


COMMON_PASSWORDS = {
    "password", "password123", "12345678", "123456789", "qwerty123",
    "admin123", "letmein123", "welcome123", "investiq123",
}


def _password_error(password, confirm_password=None, require_confirmation=True):
    """Return a clear validation message, or None for an acceptable password."""
    if not isinstance(password, str) or len(password) < 8:
        return "Password must be at least 8 characters"
    if len(password) > 128:
        return "Password must be 128 characters or fewer"
    if require_confirmation and password != (confirm_password or ""):
        return "New password and confirmation do not match"
    if password.lower() in COMMON_PASSWORDS:
        return "Choose a password that is not a common example"
    if not re.search(r"[a-z]", password) or not re.search(r"[A-Z]", password):
        return "Use both upper and lower case letters"
    if not re.search(r"\d", password):
        return "Include at least one number"
    if not re.search(r"[^A-Za-z0-9]", password):
        return "Include at least one special character"
    return None


def _public_user(row):
    return {
        "investor_id": row["investor_id"],
        "name": row["name"],
        "username": row.get("username"),
        "email": row["email"],
        "risk_profile": row["risk_profile"],
        "emailVerified": bool(row.get("email_verified")),
        "role": str(row.get("role") or "INVESTOR").upper(),
    }


def _reset_rate_limit(email):
    """Return (email_hash, ip_hash, retry_after, error_response).

    The audit ledger stores only keyed hashes of the email and client address.
    Every request is counted, including requests for unknown emails, so the
    endpoint cannot be used as an account oracle by varying the address.
    """
    email_hash = _reset_hash(email)
    ip_hash = _reset_hash(request.remote_addr or "unknown")
    window_start = datetime.now() - timedelta(seconds=Config.PASSWORD_RESET_RATE_WINDOW_SECONDS)

    email_count = int((query(
        "SELECT COUNT(*) AS n FROM password_reset_request_audit "
        "WHERE email_hash=%s AND requested_at>=%s", (email_hash, window_start), fetchone=True) or {"n": 0})["n"])
    ip_count = int((query(
        "SELECT COUNT(*) AS n FROM password_reset_request_audit "
        "WHERE ip_hash=%s AND requested_at>=%s", (ip_hash, window_start), fetchone=True) or {"n": 0})["n"])
    last = query(
        "SELECT requested_at FROM password_reset_request_audit "
        "WHERE email_hash=%s ORDER BY requested_at DESC LIMIT 1", (email_hash,), fetchone=True)

    retry = 0
    if last and last.get("requested_at"):
        elapsed = (datetime.now() - last["requested_at"]).total_seconds()
        remaining = Config.PASSWORD_RESET_RESEND_COOLDOWN_SECONDS - elapsed
        retry = max(0, int(remaining) + 1) if remaining > 0 else 0
    if retry:
        return email_hash, ip_hash, retry, (
            jsonify({"error": f"Please wait {retry} seconds before requesting another reset link.",
                     "retryAfter": retry}), 429)

    if email_count >= Config.PASSWORD_RESET_MAX_REQUESTS_PER_EMAIL:
        retry = Config.PASSWORD_RESET_RATE_WINDOW_SECONDS
        return email_hash, ip_hash, retry, (
            jsonify({"error": "Too many password reset requests. Please try again later.",
                     "retryAfter": retry}), 429)
    if ip_count >= Config.PASSWORD_RESET_MAX_REQUESTS_PER_IP:
        retry = Config.PASSWORD_RESET_RATE_WINDOW_SECONDS
        return email_hash, ip_hash, retry, (
            jsonify({"error": "Too many password reset requests. Please try again later.",
                     "retryAfter": retry}), 429)
    return email_hash, ip_hash, 0, None


def _reset_token_row(cur, token):
    cur.execute("""SELECT r.*, i.name AS investor_name, i.role, i.account_status, i.email_verified
                   FROM password_reset_token r
                   JOIN investor i ON i.investor_id=r.investor_id
                   WHERE r.token_lookup_hash=%s""", (_reset_hash(token),))
    return cur.fetchone()


def _reset_row_is_usable(row, now=None):
    now = now or datetime.now()
    return bool(
        row and not row.get("consumed_at") and not row.get("locked_until")
        and row.get("expires_at") and row["expires_at"] > now
        and str(row.get("role") or "INVESTOR").upper() == "INVESTOR"
        and str(row.get("account_status") or "ACTIVE").upper() == "ACTIVE"
        and row.get("email_verified")
    )


@auth_bp.route("/register", methods=["POST"])
def register():
    data = request.get_json() or {}
    name = str(data.get("name") or "").strip()
    username = _clean_username(data.get("username"))
    email = _clean_email(data.get("email"))
    password = data.get("password") or ""
    confirm_password = data.get("confirmPassword", data.get("confirm_password"))
    phone = (data.get("phone") or "").strip() or None
    risk_profile = (data.get("risk_profile") or "MEDIUM").upper()

    if len(name) < 2 or len(name) > 120:
        return jsonify({"error": "Name must be between 2 and 120 characters"}), 400
    username_error = _username_error(username)
    if username_error:
        return jsonify({"error": username_error}), 400
    if not EMAIL_RE.match(email) or len(email) > 254:
        return jsonify({"error": "Enter a valid email address"}), 400
    if len(phone or "") > 20:
        return jsonify({"error": "Phone number must be 20 characters or fewer"}), 400
    password_error = _password_error(password, confirm_password)
    if password_error:
        return jsonify({"error": password_error}), 400
    if risk_profile not in ("LOW", "MEDIUM", "HIGH"):
        risk_profile = "MEDIUM"

    if query("SELECT investor_id FROM investor WHERE email=%s", (email,), fetchone=True):
        return jsonify({"error": "Email already registered"}), 409
    if query("SELECT investor_id FROM investor WHERE LOWER(username)=LOWER(%s)", (username,), fetchone=True):
        return jsonify({"error": "Username already taken"}), 409

    # OTP verification is currently paused. Registration then creates a usable,
    # verified customer account immediately and never claims an email was sent.
    verification_required = bool(getattr(Config, "EMAIL_VERIFICATION_REQUIRED", True))
    if verification_required and not smtp_configured():
        return jsonify({"error": configuration_error(), "delivered": False}), 503

    otp = _new_otp() if verification_required else None
    otp_hash = hash_password(otp) if otp else None
    otp_expires_at = _otp_expiry() if otp else None
    otp_sent_at = datetime.now() if otp else None
    verified = 0 if verification_required else 1

    conn = get_db()
    cur = conn.cursor(dictionary=True)
    investor_id = None
    try:
        cur.execute(
            """INSERT INTO investor
               (name, username, email, phone, risk_profile, password_hash, email_verified,
                otp_hash, otp_expires_at, otp_attempts, otp_last_sent_at, token_version)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,0,%s,0)""",
            (name, username, email, phone, risk_profile, hash_password(password),
             verified, otp_hash, otp_expires_at, otp_sent_at))
        investor_id = cur.lastrowid
        conn.commit()
    except IntegrityError:
        conn.rollback()
        cur.close(); conn.close()
        # A concurrent registration can win the unique-key race; report which
        # field collided without leaking anything else about that account.
        if query("SELECT investor_id FROM investor WHERE LOWER(username)=LOWER(%s)", (username,), fetchone=True):
            return jsonify({"error": "Username already taken"}), 409
        return jsonify({"error": "Email already registered"}), 409
    except Exception:
        conn.rollback()
        cur.close(); conn.close()
        return jsonify({"error": "Could not create account"}), 500

    if verification_required:
        try:
            send_otp_email(email, otp, name)
        except Exception:
            # Roll back the just-created, unverified account. No existing user is
            # touched. The OTP is never logged or returned.
            try:
                cur.execute("DELETE FROM investor WHERE investor_id=%s AND email_verified=0", (investor_id,))
                conn.commit()
            except Exception:
                conn.rollback()
            cur.close(); conn.close()
            return jsonify({"error": delivery_error(), "delivered": False}), 503

        cur.close(); conn.close()
        return jsonify({
            "message": f"Verification code sent to {email}",
            "email": email,
            "expiresIn": Config.OTP_EXPIRY_MINUTES * 60,
            "retryAfter": Config.OTP_RESEND_COOLDOWN_SECONDS,
            "verified": False,
            "verificationRequired": True,
            "delivered": True,
        }), 202

    created = query("SELECT * FROM investor WHERE investor_id=%s", (investor_id,), fetchone=True) or {}
    cur.close(); conn.close()
    token = create_token(investor_id, email, 0, created.get("role"))
    return jsonify({
        "message": "Account created. You are now signed in.",
        "email": email,
        "user": _public_user(created),
        "token": token,
        "verified": True,
        "verificationRequired": False,
        "delivered": False,
    }), 201


@auth_bp.route("/verify-otp", methods=["POST"])
def verify_otp():
    data = request.get_json() or {}
    email = _clean_email(data.get("email"))
    otp = str(data.get("otp") or "").strip()
    if not email or not re.fullmatch(r"\d{6}", otp):
        return jsonify({"error": "Enter the six-digit verification code"}), 400
    if not getattr(Config, "EMAIL_VERIFICATION_REQUIRED", True):
        return jsonify({"error": "Email verification is currently not required",
                        "verificationRequired": False}), 410

    investor = query("SELECT * FROM investor WHERE email=%s", (email,), fetchone=True)
    if not investor or investor.get("email_verified"):
        return jsonify({"error": "Invalid or expired verification code"}), 400

    now = datetime.now()
    locked_until = investor.get("otp_locked_until")
    if locked_until and locked_until > now:
        retry = int((locked_until - now).total_seconds())
        return jsonify({"error": "Too many incorrect attempts. Try again later.", "retryAfter": retry}), 429

    expires_at = investor.get("otp_expires_at")
    otp_hash = investor.get("otp_hash")
    if not otp_hash or not expires_at or expires_at <= now:
        return jsonify({"error": "Invalid or expired verification code"}), 400

    attempts = int(investor.get("otp_attempts") or 0)
    if attempts >= Config.OTP_MAX_ATTEMPTS:
        query("""UPDATE investor SET otp_hash=NULL, otp_expires_at=NULL,
                 otp_locked_until=DATE_ADD(NOW(), INTERVAL %s MINUTE)
                 WHERE investor_id=%s""",
              (Config.OTP_LOCK_MINUTES, investor["investor_id"]), commit=True)
        return jsonify({"error": "Too many incorrect attempts. Try again later.",
                        "retryAfter": Config.OTP_LOCK_MINUTES * 60}), 429

    if not check_password(otp, otp_hash):
        attempts += 1
        if attempts >= Config.OTP_MAX_ATTEMPTS:
            query("""UPDATE investor SET otp_hash=NULL, otp_expires_at=NULL, otp_attempts=%s,
                     otp_locked_until=DATE_ADD(NOW(), INTERVAL %s MINUTE)
                     WHERE investor_id=%s""",
                  (attempts, Config.OTP_LOCK_MINUTES, investor["investor_id"]), commit=True)
            return jsonify({"error": "Too many incorrect attempts. Try again later.",
                            "retryAfter": Config.OTP_LOCK_MINUTES * 60}), 429
        query("UPDATE investor SET otp_attempts=%s WHERE investor_id=%s",
              (attempts, investor["investor_id"]), commit=True)
        return jsonify({"error": "Invalid verification code",
                        "attemptsRemaining": Config.OTP_MAX_ATTEMPTS - attempts}), 400

    query("""UPDATE investor SET email_verified=1, otp_hash=NULL, otp_expires_at=NULL,
             otp_attempts=0, otp_locked_until=NULL, otp_last_sent_at=NULL
             WHERE investor_id=%s""", (investor["investor_id"],), commit=True)
    return jsonify({"message": "Email verified. You can now sign in.",
                    "email": email, "verified": True})


@auth_bp.route("/resend-otp", methods=["POST"])
def resend_otp():
    data = request.get_json() or {}
    email = _clean_email(data.get("email"))
    if not email:
        return jsonify({"error": "Email is required"}), 400
    if not getattr(Config, "EMAIL_VERIFICATION_REQUIRED", True):
        return jsonify({"error": "Email verification is currently not required",
                        "verificationRequired": False}), 410

    investor = query("SELECT * FROM investor WHERE email=%s", (email,), fetchone=True)
    if not investor or investor.get("email_verified"):
        return jsonify({"error": "No unverified account found for that email"}), 400

    now = datetime.now()
    locked_until = investor.get("otp_locked_until")
    if locked_until and locked_until > now:
        retry = int((locked_until - now).total_seconds())
        return jsonify({"error": "Too many incorrect attempts. Try again later.", "retryAfter": retry}), 429

    last_sent = investor.get("otp_last_sent_at")
    if last_sent:
        elapsed = (now - last_sent).total_seconds()
        if elapsed < Config.OTP_RESEND_COOLDOWN_SECONDS:
            retry = int(Config.OTP_RESEND_COOLDOWN_SECONDS - elapsed) + 1
            return jsonify({"error": f"Please wait {retry} seconds before requesting another code.",
                            "retryAfter": retry}), 429

    if not smtp_configured():
        return jsonify({"error": configuration_error(), "delivered": False}), 503

    otp = _new_otp()
    try:
        # Send first. Only after confirmed delivery do we replace the old OTP.
        send_otp_email(email, otp, investor["name"])
    except Exception:
        return jsonify({"error": delivery_error(existing=True), "delivered": False}), 503

    query("""UPDATE investor SET otp_hash=%s, otp_expires_at=%s, otp_attempts=0,
             otp_last_sent_at=NOW(), otp_locked_until=NULL WHERE investor_id=%s""",
          (hash_password(otp), _otp_expiry(), investor["investor_id"]), commit=True)
    return jsonify({"message": f"Verification code resent to {email}",
                    "retryAfter": Config.OTP_RESEND_COOLDOWN_SECONDS, "delivered": True}), 202


@auth_bp.route("/login", methods=["POST"])
def login():
    data = request.get_json() or {}
    email = _clean_email(data.get("email"))
    password = data.get("password") or ""
    if not email or not password:
        return jsonify({"error": "Email and password are required"}), 400

    investor = query("SELECT * FROM investor WHERE email=%s", (email,), fetchone=True)
    if not investor or not investor.get("password_hash") or not check_password(password, investor["password_hash"]):
        return jsonify({"error": "Invalid credentials"}), 401
    if str(investor.get("account_status") or "ACTIVE").upper() != "ACTIVE":
        return jsonify({"error": "This account is no longer active"}), 403
    if not investor.get("email_verified"):
        return jsonify({"error": "Email not verified. Check your inbox for the verification code.",
                        "emailVerified": False, "email": email}), 403

    token = create_token(investor["investor_id"], investor["email"],
                         investor.get("token_version", 0), investor.get("role"))
    query("UPDATE investor SET last_login_at=NOW() WHERE investor_id=%s",
          (investor["investor_id"],), commit=True)
    return jsonify({"token": token, "user": _public_user(investor)})


@auth_bp.route("/forgot-password", methods=["POST"])
def forgot_password():
    """Start a customer-only password reset without revealing account existence.

    A neutral response is used for unknown, inactive and administrator emails.
    Delivery configuration is checked first, so an unconfigured provider returns
    the same explicit 503 for every submitted address.
    """
    data = request.get_json() or {}
    email = _clean_email(data.get("email"))
    if not EMAIL_RE.match(email) or len(email) > 254:
        return jsonify({"error": "Enter a valid email address"}), 400
    if not reset_delivery_configured():
        return jsonify({"error": configuration_error_reset(), "delivered": False}), 503

    email_hash, ip_hash, _retry, rate_error = _reset_rate_limit(email)
    if rate_error:
        return rate_error

    neutral = {
        "message": _reset_neutral_message(),
        "retryAfter": Config.PASSWORD_RESET_RESEND_COOLDOWN_SECONDS,
    }
    conn = get_db()
    cur = conn.cursor(dictionary=True)
    audit_id = None
    reset_id = None
    raw_token = None
    investor = None
    try:
        cur.execute("""INSERT INTO password_reset_request_audit
                       (email_hash, ip_hash, requested_at, outcome)
                       VALUES (%s, %s, NOW(), 'IGNORED')""", (email_hash, ip_hash))
        audit_id = cur.lastrowid

        cur.execute("""SELECT investor_id, name, email FROM investor
                       WHERE email=%s AND UPPER(role)='INVESTOR'
                       AND account_status='ACTIVE' AND email_verified=1""", (email,))
        investor = cur.fetchone()
        if investor:
            raw_token = _new_reset_token()
            cur.execute("""INSERT INTO password_reset_token
                           (investor_id, token_lookup_hash, token_hash, created_at, expires_at)
                           VALUES (%s, %s, %s, NOW(), %s)""",
                        (investor["investor_id"], _reset_hash(raw_token),
                         hash_password(raw_token), _reset_expiry()))
            reset_id = cur.lastrowid
            cur.execute("""UPDATE password_reset_request_audit
                           SET outcome='SENT', reset_id=%s WHERE audit_id=%s""",
                        (reset_id, audit_id))
        conn.commit()
    except Exception:
        conn.rollback()
        cur.close(); conn.close()
        return jsonify({"error": "Could not process the password reset request"}), 500
    cur.close(); conn.close()

    if not investor:
        # Deliberately identical to the success response. No token was created.
        return jsonify(neutral), 202

    base = Config.PASSWORD_RESET_BASE_URL
    separator = "&" if "?" in base else "?"
    reset_url = f"{base}{separator}token={quote(raw_token, safe='')}"
    provider = ("Resend" if Config.RESEND_API_KEY
                else f"SMTP host {Config.SMTP_HOST}:{Config.SMTP_PORT}")
    try:
        send_password_reset_email(investor["email"], reset_url, investor["name"])
    except Exception:
        # Invalidate the just-created token so a failed delivery cannot leave a
        # usable link behind. The error is explicit: no success is claimed.
        query("""UPDATE password_reset_token SET consumed_at=NOW(), delivery_failed_at=NOW()
                 WHERE reset_id=%s AND consumed_at IS NULL""", (reset_id,), commit=True)
        query("UPDATE password_reset_request_audit SET outcome='FAILED' WHERE audit_id=%s",
              (audit_id,), commit=True)
        return jsonify({"error": delivery_error_reset(provider), "delivered": False}), 503
    return jsonify(neutral), 202


@auth_bp.route("/reset-password/check", methods=["POST"])
def check_reset_token():
    """Validate a reset link without consuming it, for the browser's link state."""
    data = request.get_json() or {}
    token = str(data.get("token") or "").strip()
    if not token or len(token) > 256:
        return jsonify({"error": _reset_invalid_message()}), 400
    row = query("""SELECT r.*, i.role, i.account_status, i.email_verified
                   FROM password_reset_token r
                   JOIN investor i ON i.investor_id=r.investor_id
                   WHERE r.token_lookup_hash=%s""", (_reset_hash(token),), fetchone=True)
    if not _reset_row_is_usable(row) or not check_password(token, row["token_hash"]):
        return jsonify({"error": _reset_invalid_message()}), 400
    remaining = max(0, int((row["expires_at"] - datetime.now()).total_seconds()))
    return jsonify({"valid": True, "expiresIn": remaining})


@auth_bp.route("/reset-password", methods=["POST"])
def reset_password():
    """Consume a one-time token, set a new bcrypt hash and revoke all sessions."""
    data = request.get_json() or {}
    token = str(data.get("token") or "").strip()
    password = data.get("password", data.get("new_password")) or ""
    confirm_password = data.get("confirm_password", data.get("confirmPassword"))
    error = _password_error(password, confirm_password)
    if error:
        return jsonify({"error": error}), 400
    if not token or len(token) > 256:
        return jsonify({"error": _reset_invalid_message()}), 400

    conn = get_db()
    cur = conn.cursor(dictionary=True)
    try:
        row = _reset_token_row(cur, token)
        if not _reset_row_is_usable(row) or not check_password(token, row["token_hash"]):
            # Only a genuinely wrong token increases the attempt counter.
            # Expired/consumed/locked links stay invalid without extra writes.
            if (row and not row.get("consumed_at") and not row.get("locked_until")
                    and row.get("expires_at") and row["expires_at"] > datetime.now()):
                attempts = int(row.get("attempts") or 0) + 1
                if attempts >= Config.PASSWORD_RESET_MAX_ATTEMPTS:
                    cur.execute("""UPDATE password_reset_token
                                   SET attempts=%s, locked_until=DATE_ADD(NOW(), INTERVAL %s MINUTE),
                                       consumed_at=NOW()
                                   WHERE reset_id=%s AND consumed_at IS NULL AND locked_until IS NULL""",
                                (attempts, Config.PASSWORD_RESET_LOCK_MINUTES, row["reset_id"]))
                else:
                    cur.execute("""UPDATE password_reset_token SET attempts=%s
                                   WHERE reset_id=%s AND consumed_at IS NULL""",
                                (attempts, row["reset_id"]))
            conn.commit()
            return jsonify({"error": _reset_invalid_message()}), 400

        cur.execute("""UPDATE password_reset_token SET consumed_at=NOW()
                       WHERE reset_id=%s AND consumed_at IS NULL""", (row["reset_id"],))
        consumed = cur.rowcount
        cur.execute("""UPDATE investor
                       SET password_hash=%s, password_changed_at=NOW(), token_version=token_version+1
                       WHERE investor_id=%s AND UPPER(role)='INVESTOR' AND account_status='ACTIVE'""",
                    (hash_password(password), row["investor_id"]))
        updated = cur.rowcount
        if consumed != 1 or updated != 1:
            conn.rollback()
            return jsonify({"error": _reset_invalid_message()}), 400

        # Any other outstanding links for this customer become unusable too.
        cur.execute("""UPDATE password_reset_token SET consumed_at=NOW()
                       WHERE investor_id=%s AND consumed_at IS NULL""", (row["investor_id"],))
        conn.commit()
    except Exception:
        conn.rollback()
        cur.close(); conn.close()
        return jsonify({"error": "Could not reset the password"}), 500
    cur.close(); conn.close()
    return jsonify({
        "success": True,
        "message": "Password reset successful. Please sign in with your new password.",
    })


@auth_bp.route("/logout", methods=["POST"])
@auth_bp.route("/logout-all", methods=["POST"])
@auth_required
def logout():
    """Invalidate every JWT issued to this account before now."""
    query("UPDATE investor SET token_version=token_version+1 WHERE investor_id=%s",
          (request.investor_id,), commit=True)
    return jsonify({"success": True, "scope": "all_devices", "message": "Signed out of all devices"})


@auth_bp.route("/logout-current", methods=["POST"])
@auth_required
def logout_current():
    """Revoke only the JWT used for this request; other devices keep working."""
    jti = getattr(request, "token_jti", None)
    if jti:
        query("""INSERT INTO auth_token_revocation (jti, investor_id, revoked_at, expires_at)
                 VALUES (%s, %s, NOW(), %s)
                 ON DUPLICATE KEY UPDATE revoked_at=VALUES(revoked_at), expires_at=VALUES(expires_at)""",
              (jti, request.investor_id, expires_at_from_payload(getattr(request, "token_payload", {}))),
              commit=True)
    return jsonify({"success": True, "scope": "current_device",
                    "message": "Signed out on this device"})


@auth_bp.route("/me", methods=["GET"])
@auth_required
def me():
    investor = query("""SELECT investor_id, name, username, email, phone, risk_profile,
                        registration_date, email_verified, account_status, role,
                        password_changed_at, last_login_at
                        FROM investor WHERE investor_id=%s""",
                     (request.investor_id,), fetchone=True)
    if not investor:
        return jsonify({"error": "User not found"}), 404
    return jsonify({"user": investor})


@auth_bp.route("/me", methods=["PUT"])
@auth_required
def update_me():
    """Edit only the safe profile fields. Email changes need a future OTP flow."""
    data = request.get_json() or {}
    allowed = {}
    if "name" in data:
        name = str(data.get("name") or "").strip()
        if len(name) < 2 or len(name) > 120:
            return jsonify({"error": "Name must be between 2 and 120 characters"}), 400
        allowed["name"] = name
    if "username" in data:
        username = _clean_username(data.get("username"))
        username_error = _username_error(username)
        if username_error:
            return jsonify({"error": username_error}), 400
        if query("SELECT investor_id FROM investor WHERE LOWER(username)=LOWER(%s) "
                 "AND investor_id<>%s", (username, request.investor_id), fetchone=True):
            return jsonify({"error": "Username already taken"}), 409
        allowed["username"] = username
    if "phone" in data:
        phone = str(data.get("phone") or "").strip()
        if len(phone) > 20:
            return jsonify({"error": "Phone number must be 20 characters or fewer"}), 400
        allowed["phone"] = phone or None
    if "risk_profile" in data:
        risk_profile = str(data.get("risk_profile") or "").strip().upper()
        if risk_profile not in ("LOW", "MEDIUM", "HIGH"):
            return jsonify({"error": "Risk profile must be Low, Medium or High"}), 400
        allowed["risk_profile"] = risk_profile
    if not allowed:
        return jsonify({"error": "No supported profile changes were provided"}), 400

    # Column names come only from the whitelist above; all values are bound.
    assignments = ", ".join(f"{column}=%s" for column in allowed)
    try:
        query(f"UPDATE investor SET {assignments} WHERE investor_id=%s",
              tuple(allowed.values()) + (request.investor_id,), commit=True)
    except IntegrityError:
        if "username" in allowed:
            return jsonify({"error": "Username already taken"}), 409
        raise
    return me()


@auth_bp.route("/change-password", methods=["POST"])
@auth_required
def change_password():
    data = request.get_json() or {}
    current = data.get("current_password") or ""
    new_password = data.get("new_password") or ""
    confirm_password = data.get("confirm_password") or ""
    row = query("SELECT password_hash FROM investor WHERE investor_id=%s",
                (request.investor_id,), fetchone=True)
    if not row or not check_password(str(current), row["password_hash"]):
        return jsonify({"error": "Current password is incorrect"}), 401
    error = _password_error(new_password, confirm_password)
    if error:
        return jsonify({"error": error}), 400
    if check_password(new_password, row["password_hash"]):
        return jsonify({"error": "Choose a password you have not used before"}), 400

    query("""UPDATE investor
             SET password_hash=%s, password_changed_at=NOW(), token_version=token_version+1
             WHERE investor_id=%s""",
          (hash_password(new_password), request.investor_id), commit=True)
    return jsonify({"success": True, "scope": "all_devices",
                    "message": "Password changed. Please sign in again on every device."})


@auth_bp.route("/security", methods=["GET"])
@auth_required
def security_info():
    row = query("""SELECT email_verified, password_changed_at, last_login_at,
                   account_status, token_version FROM investor WHERE investor_id=%s""",
                (request.investor_id,), fetchone=True) or {}
    return jsonify({
        "emailVerified": bool(row.get("email_verified")),
        "passwordChangedAt": row.get("password_changed_at"),
        "lastLoginAt": row.get("last_login_at"),
        "accountStatus": row.get("account_status") or "ACTIVE",
        "sessionControls": {"currentDevice": True, "allDevices": True},
        "loginTwoFactor": False,
        "emailVerificationRequired": bool(getattr(Config, "EMAIL_VERIFICATION_REQUIRED", True)),
        "otpEmailDeliveryConfigured": smtp_configured(),
        "passwordRecoveryConfigured": reset_delivery_configured(),
        "passwordResetExpiresInMinutes": Config.PASSWORD_RESET_EXPIRY_MINUTES,
        "tokenExpiresInHours": Config.JWT_EXPIRES_HOURS,
    })


@auth_bp.route("/account/deletion-preview", methods=["GET"])
@auth_required
def account_deletion_preview():
    """Show what deactivation affects before asking for confirmation."""
    counts = {}
    checks = {
        "portfolios": ("SELECT COUNT(*) AS n FROM portfolio WHERE investor_id=%s", (request.investor_id,)),
        "transactions": ("""SELECT COUNT(*) AS n FROM transaction t JOIN portfolio p
                            ON p.portfolio_id=t.portfolio_id WHERE p.investor_id=%s""", (request.investor_id,)),
        "holdings": ("""SELECT COUNT(*) AS n FROM holding h JOIN portfolio p
                        ON p.portfolio_id=h.portfolio_id WHERE p.investor_id=%s""", (request.investor_id,)),
        "dividends": ("""SELECT COUNT(*) AS n FROM dividend d JOIN portfolio p
                         ON p.portfolio_id=d.portfolio_id WHERE p.investor_id=%s""", (request.investor_id,)),
        "sips": ("SELECT COUNT(*) AS n FROM sip WHERE investor_id=%s", (request.investor_id,)),
        "goals": ("SELECT COUNT(*) AS n FROM investment_goal WHERE investor_id=%s", (request.investor_id,)),
        "manualPrices": ("SELECT COUNT(*) AS n FROM manual_price WHERE investor_id=%s", (request.investor_id,)),
        "watchlist": ("SELECT COUNT(*) AS n FROM watchlist WHERE investor_id=%s", (request.investor_id,)),
        "deletionAudits": ("""SELECT COUNT(*) AS n FROM transaction_deletion_audit
                              WHERE investor_id=%s""", (request.investor_id,)),
    }
    for key, (sql, params) in checks.items():
        counts[key] = int((query(sql, params, fetchone=True) or {"n": 0})["n"])
    return jsonify({
        "counts": counts,
        "financialHistoryRetained": True,
        "automaticReactivation": False,
        "message": "Deactivation locks sign-in. Financial records and audit history are retained.",
    })


@auth_bp.route("/account/delete", methods=["POST"])
@auth_required
def deactivate_account():
    """Deactivate an account without deleting immutable financial history."""
    data = request.get_json() or {}
    if str(data.get("confirmation") or "").strip().upper() != "DELETE":
        return jsonify({"error": "Type DELETE to confirm account deactivation"}), 400
    row = query("SELECT password_hash FROM investor WHERE investor_id=%s",
                (request.investor_id,), fetchone=True)
    if not row or not check_password(str(data.get("password") or ""), row["password_hash"]):
        return jsonify({"error": "Password is incorrect"}), 401

    query("""UPDATE investor
             SET account_status='DEACTIVATED', deleted_at=NOW(),
                 deletion_requested_at=COALESCE(deletion_requested_at, NOW()),
                 token_version=token_version+1
             WHERE investor_id=%s AND account_status='ACTIVE'""",
          (request.investor_id,), commit=True)
    return jsonify({
        "success": True,
        "accountStatus": "DEACTIVATED",
        "financialHistoryRetained": True,
        "automaticReactivation": False,
        "message": "Account deactivated. Financial history is retained for audit and accuracy.",
    })
