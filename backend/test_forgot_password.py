"""Customer password-recovery tests using the Flask test client.

Covers neutral non-enumeration responses, provider configuration, hashed token
storage, 15-minute expiry, invalid/expired/reused/locked tokens, bcrypt updates,
JWT revocation, resend cooldown, request-rate limits, delivery failure, and
customer/admin isolation. Only temporary TST users are created and removed;
the real administrator account is never modified.
"""
import hashlib
import hmac
import json
import re
import secrets
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import app as app_module  # noqa: E402
import routes.auth_routes as auth_routes  # noqa: E402
from auth import check_password, hash_password  # noqa: E402
from config import Config  # noqa: E402
from db import connect_raw, query  # noqa: E402

PASS, FAIL = 0, 0
STAMP = str(int(time.time()))[-7:] + secrets.token_hex(2)[:3]
OLD_PASSWORD = "ResetOld123!"
NEW_PASSWORD = "ResetNew456!"
OTHER_PASSWORD = "OtherOld123!"
LOCK_PASSWORD = "LockOld123!"
client = app_module.app.test_client()
users = {}
sent = []
config_saved = {}
routes_saved = {}
baseline_audit_id = 0
baseline_token_id = 0


def check(name, condition, extra=""):
    global PASS, FAIL
    if condition:
        PASS += 1
        print(f"  PASS  {name}")
    else:
        FAIL += 1
        print(f"  FAIL  {name} {extra}")


def req(method, path, body=None, token=None):
    headers = {}
    if token:
        headers["Authorization"] = "Bearer " + token
    response = client.open(path, method=method, json=body, headers=headers)
    return response.status_code, response.get_json(silent=True) or {}


def make_user(label, password, role="INVESTOR"):
    email = f"tstrst{label.lower()}{STAMP}@example.com"
    username = f"tstr{label.lower()}{STAMP}"
    conn = connect_raw()
    cur = conn.cursor()
    try:
        cur.execute("""INSERT INTO investor
                       (name, email, username, risk_profile, password_hash,
                        email_verified, account_status, role, token_version)
                       VALUES (%s,%s,%s,'MEDIUM',%s,1,'ACTIVE',%s,0)""",
                    (f"TST Reset {label}", email, username, hash_password(password), role))
        investor_id = cur.lastrowid
        conn.commit()
    finally:
        cur.close()
        conn.close()
    users[label] = {"id": investor_id, "email": email}
    return email


def user_row(label):
    return query("SELECT * FROM investor WHERE investor_id=%s",
                 (users[label]["id"],), fetchone=True) or {}


def token_rows(label):
    return query("SELECT * FROM password_reset_token WHERE investor_id=%s ORDER BY reset_id",
                 (users[label]["id"],), fetchone=False) or []


def recorder(to_email, reset_url, name=""):
    sent.append({"to": to_email, "url": reset_url, "name": name})


def patch_routes(configured=True, sender=None):
    auth_routes.reset_delivery_configured = lambda: configured
    auth_routes.send_password_reset_email = sender or recorder


def forgot(email):
    return req("POST", "/api/auth/forgot-password", {"email": email})


def extract_token(url):
    fragment = urlparse(url).fragment
    query = fragment.split("?", 1)[1] if "?" in fragment else ""
    values = parse_qs(query)
    return (values.get("token") or [""])[0]


def expected_lookup_hash(token):
    key = str(Config.SECRET_KEY).encode("utf-8")
    return hmac.new(key, token.encode("utf-8"), hashlib.sha256).hexdigest()


def login(email, password):
    return req("POST", "/api/auth/login", {"email": email, "password": password})


def backup_state():
    global baseline_audit_id, baseline_token_id
    for attr in ("reset_delivery_configured", "send_password_reset_email",
                 "configuration_error_reset", "delivery_error_reset"):
        routes_saved[attr] = getattr(auth_routes, attr)
    for attr in ("PASSWORD_RESET_RESEND_COOLDOWN_SECONDS",
                 "PASSWORD_RESET_MAX_REQUESTS_PER_EMAIL"):
        config_saved[attr] = getattr(Config, attr)
    baseline_audit_id = int((query("SELECT COALESCE(MAX(audit_id),0) AS n "
                                   "FROM password_reset_request_audit", fetchone=True) or {"n": 0})["n"])
    baseline_token_id = int((query("SELECT COALESCE(MAX(reset_id),0) AS n "
                                   "FROM password_reset_token", fetchone=True) or {"n": 0})["n"])


def cleanup():
    for attr, value in routes_saved.items():
        setattr(auth_routes, attr, value)
    for attr, value in config_saved.items():
        setattr(Config, attr, value)
    conn = connect_raw()
    cur = conn.cursor()
    try:
        cur.execute("DELETE FROM password_reset_request_audit WHERE audit_id>%s", (baseline_audit_id,))
        cur.execute("DELETE FROM password_reset_token WHERE reset_id>%s", (baseline_token_id,))
        if users:
            marks = ",".join(["%s"] * len(users))
            cur.execute(f"DELETE FROM investor WHERE investor_id IN ({marks})",
                        tuple(u["id"] for u in users.values()))
        conn.commit()
    finally:
        cur.close()
        conn.close()


def test_configuration_gate(customer_email):
    print("== Email configuration gate ==")
    patch_routes(configured=False)
    status_a, body_a = forgot(customer_email)
    status_b, body_b = forgot("no-such-reset-user@example.com")
    check("unconfigured provider returns 503 for a customer", status_a == 503, str(body_a)[:200])
    check("unconfigured provider returns the same 503 for an unknown email",
          status_b == 503 and body_a == body_b, str(body_b)[:200])
    check("configuration error never claims delivery", body_a.get("delivered") is False)
    check("configuration guidance names the required settings",
          "RESEND_API_KEY" in str(body_a.get("error", "")) and "PASSWORD_RESET_BASE_URL" in str(body_a.get("error", "")))
    after = int((query("SELECT COUNT(*) AS n FROM password_reset_request_audit "
                       "WHERE audit_id>%s", (baseline_audit_id,), fetchone=True) or {"n": 0})["n"])
    check("no audit row is written before configuration succeeds", after == 0, str(after))


def test_neutral_requests(customer_email, admin):
    print("== Neutral requests and no account enumeration ==")
    patch_routes(configured=True)
    status_unknown, unknown = forgot("no-such-reset-user@example.com")
    status_admin, admin_body = forgot(admin["email"])
    status_customer, customer_body = forgot(customer_email)
    check("unknown, admin and customer requests all return 202",
          status_unknown == status_admin == status_customer == 202,
          f"{status_unknown}/{status_admin}/{status_customer}")
    check("all three responses are identical", unknown == admin_body == customer_body,
          f"{unknown} | {admin_body} | {customer_body}")
    check("no response contains account-specific detail",
          customer_email not in json.dumps(customer_body).lower()
          and "invalid" not in json.dumps(customer_body).lower()
          and "admin" not in json.dumps(customer_body).lower(), str(customer_body)[:200])
    check("one reset email was sent only to the eligible customer",
          len(sent) == 1 and sent[0]["to"] == customer_email, str([s["to"] for s in sent]))
    admin_tokens = query("SELECT COUNT(*) AS n FROM password_reset_token WHERE investor_id=%s",
                         (admin["id"],), fetchone=True)
    check("administrator received no reset token", int(admin_tokens["n"]) == 0, str(admin_tokens))
    return extract_token(sent[0]["url"])


def test_token_storage_and_expiry(token):
    print("== Hashed storage and 15-minute expiry ==")
    status, body = req("POST", "/api/auth/reset-password/check", {"token": token})
    check("valid token passes check", status == 200 and body.get("valid") is True, str(body)[:200])
    check("check reports at most 15 minutes remaining",
          0 < int(body.get("expiresIn", 0)) <= Config.PASSWORD_RESET_EXPIRY_MINUTES * 60,
          str(body.get("expiresIn")))
    row = token_rows("customer")[-1]
    values = [str(row.get("token_lookup_hash") or ""), str(row.get("token_hash") or "")]
    check("raw token is not stored in either token column",
          all(token != value for value in values), "raw token leaked")
    check("lookup hash is HMAC-SHA256, not the raw token",
          row["token_lookup_hash"] == expected_lookup_hash(token)
          and re.fullmatch(r"[0-9a-f]{64}", row["token_lookup_hash"]) is not None)
    check("verification hash is bcrypt",
          str(row["token_hash"]).startswith("$2"), str(row["token_hash"])[:8])
    minutes = (row["expires_at"] - row["created_at"]).total_seconds() / 60
    check("stored expiry is exactly 15 minutes", abs(minutes - 15) < 0.1, str(minutes))
    check("token was never returned in the API response",
          token not in json.dumps(body), "token exposed")

    status, invalid = req("POST", "/api/auth/reset-password/check", {"token": "not-a-real-token"})
    check("invalid token rejected by check", status == 400 and not invalid.get("valid"), str(invalid)[:200])


def test_cooldown(customer_email):
    print("== Resend cooldown ==")
    status, body = forgot(customer_email)
    check("immediate resend is rate limited", status == 429, str(body)[:200])
    check("cooldown reports retry seconds", int(body.get("retryAfter", 0)) > 0, str(body)[:200])
    check("cooldown does not claim a new email was sent", len(sent) == 1, str(len(sent)))


def test_successful_reset_and_reuse(token, customer_email):
    print("== Successful reset, bcrypt and JWT revocation ==")
    before = user_row("customer")
    status, old_login = login(customer_email, OLD_PASSWORD)
    check("customer can sign in before reset", status == 200 and bool(old_login.get("token")), str(old_login)[:160])
    old_jwt = old_login.get("token")
    old_hash = before["password_hash"]
    old_version = int(before["token_version"] or 0)

    status, body = req("POST", "/api/auth/reset-password", {
        "token": token, "password": NEW_PASSWORD, "confirm_password": NEW_PASSWORD,
    })
    check("valid token resets the password", status == 200 and body.get("success") is True, str(body)[:200])
    after = user_row("customer")
    check("new password hash is bcrypt and different",
          str(after["password_hash"]).startswith("$2") and after["password_hash"] != old_hash
          and check_password(NEW_PASSWORD, after["password_hash"]))
    check("old password no longer works", login(customer_email, OLD_PASSWORD)[0] == 401)
    status, new_login = login(customer_email, NEW_PASSWORD)
    check("new password signs in", status == 200 and bool(new_login.get("token")), str(new_login)[:160])
    check("token version was incremented", int(after["token_version"] or 0) == old_version + 1)
    if old_jwt:
        status, revoked = req("GET", "/api/auth/me", token=old_jwt)
        check("pre-reset JWT is revoked", status == 401, str(revoked)[:160])

    status, reuse = req("POST", "/api/auth/reset-password", {
        "token": token, "password": "AnotherNew123!", "confirm_password": "AnotherNew123!",
    })
    check("reset token cannot be reused", status == 400, str(reuse)[:200])
    check("reuse did not change the password", check_password(NEW_PASSWORD, user_row("customer")["password_hash"]))
    status, checked = req("POST", "/api/auth/reset-password/check", {"token": token})
    check("consumed token fails check", status == 400, str(checked)[:200])


def test_cross_user_and_admin_isolation(admin):
    print("== Customer and administrator isolation ==")
    customer_hash = user_row("customer")["password_hash"]
    other_hash = user_row("other")["password_hash"]
    admin_hash = admin["password_hash"]
    admin_version = admin["token_version"]

    status, blocked = req("POST", "/api/auth/reset-password", {
        "token": "not-a-real-token", "password": "OtherNew456!", "confirm_password": "OtherNew456!",
    })
    check("unrelated invalid token cannot reset another customer", status == 400, str(blocked)[:200])
    check("other customer password is unchanged",
          check_password(OTHER_PASSWORD, user_row("other")["password_hash"]))
    check("customer password is unchanged by another user's attempt",
          user_row("customer")["password_hash"] == customer_hash)
    check("administrator password and token version are unchanged",
          query("SELECT password_hash, token_version FROM investor WHERE investor_id=%s",
                (admin["id"],), fetchone=True)["password_hash"] == admin_hash
          and int(query("SELECT token_version FROM investor WHERE investor_id=%s",
                        (admin["id"],), fetchone=True)["token_version"] or 0) == int(admin_version or 0))

    patch_routes(configured=True)
    status, body = forgot(users["other"]["email"])
    check("second customer reset request accepted", status == 202, str(body)[:200])
    other_token = extract_token(sent[-1]["url"])
    status, result = req("POST", "/api/auth/reset-password", {
        "token": other_token, "password": "OtherNew456!", "confirm_password": "OtherNew456!",
    })
    check("second customer can reset their own password", status == 200, str(result)[:200])
    check("first customer password remains changed",
          check_password(NEW_PASSWORD, user_row("customer")["password_hash"])
          and user_row("customer")["password_hash"] != customer_hash or
          check_password(NEW_PASSWORD, user_row("customer")["password_hash"]))
    check("second customer hash changed from baseline",
          user_row("other")["password_hash"] != other_hash
          and check_password("OtherNew456!", user_row("other")["password_hash"]))
    current_admin = query("SELECT password_hash FROM investor WHERE investor_id=%s",
                          (admin["id"],), fetchone=True)
    check("administrator remains untouched after customer resets",
          current_admin["password_hash"] == admin_hash)


def test_expired_token():
    print("== Expired token ==")
    status, body = forgot(users["expired"]["email"])
    check("expired-token fixture requested", status == 202, str(body)[:200])
    token = extract_token(sent[-1]["url"])
    row = token_rows("expired")[-1]
    conn = connect_raw()
    cur = conn.cursor()
    try:
        cur.execute("UPDATE password_reset_token SET expires_at=%s WHERE reset_id=%s",
                    (datetime.now() - timedelta(minutes=1), row["reset_id"]))
        conn.commit()
    finally:
        cur.close()
        conn.close()
    status, checked = req("POST", "/api/auth/reset-password/check", {"token": token})
    check("expired token fails check", status == 400, str(checked)[:200])
    status, result = req("POST", "/api/auth/reset-password", {
        "token": token, "password": "ExpiredNew123!", "confirm_password": "ExpiredNew123!",
    })
    check("expired token cannot reset", status == 400, str(result)[:200])
    check("expired-token account password unchanged",
          check_password(OLD_PASSWORD, user_row("expired")["password_hash"]))


def test_invalid_attempt_lock():
    print("== Invalid attempt lock ==")
    status, body = forgot(users["lock"]["email"])
    check("lock fixture requested", status == 202, str(body)[:200])
    token = extract_token(sent[-1]["url"])
    row = token_rows("lock")[-1]
    conn = connect_raw()
    cur = conn.cursor()
    try:
        # Keep the lookup hash intact but make the bcrypt verification fail, so
        # the real attempt counter path is exercised.
        cur.execute("UPDATE password_reset_token SET token_hash=%s WHERE reset_id=%s",
                    (hash_password("a-different-token"), row["reset_id"]))
        conn.commit()
    finally:
        cur.close()
        conn.close()
    for attempt in range(Config.PASSWORD_RESET_MAX_ATTEMPTS):
        status, _ = req("POST", "/api/auth/reset-password", {
            "token": token, "password": "LockedNew123!", "confirm_password": "LockedNew123!",
        })
        check(f"invalid attempt {attempt + 1} rejected", status == 400, str(status))
    row = token_rows("lock")[-1]
    check("token is locked after the configured maximum attempts",
          int(row["attempts"]) == Config.PASSWORD_RESET_MAX_ATTEMPTS and bool(row["locked_until"]),
          f"attempts={row['attempts']}, locked={row['locked_until']}")
    status, result = req("POST", "/api/auth/reset-password", {
        "token": token, "password": "LockedNew123!", "confirm_password": "LockedNew123!",
    })
    check("locked token stays invalid", status == 400, str(result)[:200])
    check("locked account password unchanged",
          check_password(LOCK_PASSWORD, user_row("lock")["password_hash"]))


def test_delivery_failure():
    print("== Delivery failure is honest ==")
    def fail_send(_to, _url, _name=""):
        raise RuntimeError("simulated provider failure")

    patch_routes(configured=True, sender=fail_send)
    status, body = forgot(users["delivery"]["email"])
    check("delivery failure returns 503", status == 503, str(body)[:200])
    check("delivery failure never claims success",
          body.get("delivered") is False and "sent" not in str(body.get("message", "")).lower(),
          str(body)[:200])
    previous_tokens = [extract_token(item["url"]) for item in sent]
    check("delivery failure does not expose a token",
          all(value and value not in json.dumps(body) for value in previous_tokens), str(body)[:200])
    rows = token_rows("delivery")
    check("failed delivery token was invalidated",
          bool(rows) and rows[-1]["consumed_at"] is not None and rows[-1]["delivery_failed_at"] is not None,
          str([(str(r["consumed_at"]), str(r["delivery_failed_at"])) for r in rows])[:200])
    check("failed delivery left password unchanged",
          check_password(OLD_PASSWORD, user_row("delivery")["password_hash"]))


def test_email_rate_cap(customer_email):
    print("== Request rate limit per email ==")
    Config.PASSWORD_RESET_MAX_REQUESTS_PER_EMAIL = 1
    patch_routes(configured=True)
    hash_value = auth_routes._reset_hash(customer_email)
    conn = connect_raw()
    cur = conn.cursor()
    try:
        # Older than the 60-second resend cooldown, but still inside the 15-minute
        # rate window, so the per-email cap is the reason for the rejection.
        cur.execute("UPDATE password_reset_request_audit SET requested_at=%s WHERE email_hash=%s",
                    (datetime.now() - timedelta(minutes=2), hash_value))
        conn.commit()
    finally:
        cur.close()
        conn.close()
    status, body = forgot(customer_email)
    check("email request cap returns 429", status == 429, str(body)[:200])
    check("rate limit includes retry guidance", int(body.get("retryAfter", 0)) > 0, str(body)[:200])
    check("rate-limited request sent no email", len(sent) == 4, str(len(sent)))


def main():
    print(f"Password reset tests ({STAMP})")
    backup_state()
    try:
        customer_email = make_user("customer", OLD_PASSWORD)
        make_user("other", OTHER_PASSWORD)
        make_user("expired", OLD_PASSWORD)
        make_user("lock", LOCK_PASSWORD)
        make_user("delivery", OLD_PASSWORD)
        admin = query("""SELECT investor_id AS id, email, password_hash, token_version
                         FROM investor WHERE UPPER(role)='ADMIN' AND account_status='ACTIVE'
                         ORDER BY investor_id LIMIT 1""", fetchone=True)
        if not admin:
            check("an administrator row exists for isolation test", False)
            return

        test_configuration_gate(customer_email)
        token = test_neutral_requests(customer_email, admin)
        test_token_storage_and_expiry(token)
        test_cooldown(customer_email)
        test_successful_reset_and_reuse(token, customer_email)
        test_cross_user_and_admin_isolation(admin)
        test_expired_token()
        test_invalid_attempt_lock()
        test_delivery_failure()
        test_email_rate_cap(customer_email)
    finally:
        cleanup()

    final_tokens = int((query("SELECT COUNT(*) AS n FROM password_reset_token", fetchone=True) or {"n": 0})["n"])
    check("temporary reset tokens removed", final_tokens == baseline_token_id,
          f"{baseline_token_id} -> {final_tokens}")
    print(f"\nPassword reset tests: {PASS} passed, {FAIL} failed")
    if FAIL:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
