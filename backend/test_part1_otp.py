"""Part 1 auth/OTP tests using the Flask test client.

No real SMTP server is contacted: the sender is replaced with an in-memory
capture that keeps the OTP out of logs, responses and test output. Temporary
investors are removed at the end; cleanup_test_rows.py can remove any leftovers.
"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import jwt  # noqa: E402
from config import Config  # noqa: E402
from db import query  # noqa: E402
import app as app_module  # noqa: E402
import routes.auth_routes as auth_routes  # noqa: E402

PASS, FAIL = 0, 0
STAMP = str(int(time.time()))[-8:]
EMAIL = f"otptest{STAMP}@example.com"
LOCK_EMAIL = f"otptestlock{STAMP}@example.com"
USERNAME = f"otpuser{STAMP}"
LOCK_USERNAME = f"otplock{STAMP}"
captured = {}


def check(name, condition, extra=""):
    global PASS, FAIL
    if condition:
        PASS += 1
        print(f"  PASS  {name}")
    else:
        FAIL += 1
        print(f"  FAIL  {name} {extra}")


def fake_send(to_email, otp, name=""):
    # Deliberately never print or log the OTP value.
    captured[to_email] = otp


def user_id(email):
    row = query("SELECT investor_id FROM investor WHERE email=%s", (email,), fetchone=True)
    return row["investor_id"] if row else None


def main():
    global PASS, FAIL
    saved_verification = Config.EMAIL_VERIFICATION_REQUIRED
    Config.EMAIL_VERIFICATION_REQUIRED = True
    Config.SMTP_HOST = "smtp.test.invalid"
    Config.SMTP_PORT = 587
    Config.SENDER_EMAIL = "no-reply@example.com"
    Config.SMTP_USERNAME = ""
    Config.SMTP_PASSWORD = ""
    auth_routes.send_otp_email = fake_send

    app_module.app.testing = True
    client = app_module.app.test_client()

    print("== registration and OTP delivery ==")
    response = client.post("/api/auth/register", json={
        "name": "TST OTP User", "username": USERNAME, "email": EMAIL,
        "password": "Password123!", "confirmPassword": "Password123!",
        "risk_profile": "MEDIUM"})
    body = response.get_json() or {}
    check("registration returns 202 without a token", response.status_code == 202 and not body.get("token"),
          f"status={response.status_code} body={body}")
    check("delivery is reported truthfully", body.get("delivered") is True, body)
    otp1 = captured.get(EMAIL)
    check("OTP was generated as six digits", bool(otp1 and len(otp1) == 6 and otp1.isdigit()))
    check("OTP is not exposed in the response", otp1 not in str(body))
    uid = user_id(EMAIL)
    check("unverified account was created", bool(uid), f"uid={uid}")
    row = query("SELECT email_verified, username, password_hash, otp_hash, otp_attempts "
                "FROM investor WHERE investor_id=%s", (uid,), fetchone=True)
    check("account starts unverified", row and not row["email_verified"], row)
    check("username is stored with the account", row and row["username"] == USERNAME, row)
    check("password and OTP are hashed", bool(row and row["password_hash"].startswith("$2")
                                            and row["otp_hash"] and row["otp_hash"].startswith("$2")
                                            and row["otp_hash"] != otp1))

    status, login_before = response.status_code, client.post(
        "/api/auth/login", json={"email": EMAIL, "password": "Password123!"})
    check("unverified account cannot sign in", login_before.status_code == 403
          and login_before.get_json().get("emailVerified") is False,
          f"status={login_before.status_code}")

    print("== invalid, resent and expired OTP ==")
    bad = client.post("/api/auth/verify-otp", json={"email": EMAIL, "otp": "000000" if otp1 != "000000" else "999999"})
    check("incorrect OTP is rejected", bad.status_code == 400, f"status={bad.status_code} {bad.get_json()}")

    query("UPDATE investor SET otp_last_sent_at=DATE_SUB(NOW(), INTERVAL 2 MINUTE) WHERE investor_id=%s",
          (uid,), commit=True)
    resent = client.post("/api/auth/resend-otp", json={"email": EMAIL})
    otp2 = captured.get(EMAIL)
    check("resend works after the cooldown", resent.status_code == 202 and bool(otp2) and otp2 != otp1,
          f"status={resent.status_code}")
    check("resend response does not leak OTP", otp2 not in str(resent.get_json()))
    old_code = client.post("/api/auth/verify-otp", json={"email": EMAIL, "otp": otp1})
    check("previous OTP is invalidated on resend", old_code.status_code == 400,
          f"status={old_code.status_code}")

    too_soon = client.post("/api/auth/resend-otp", json={"email": EMAIL})
    check("resend cooldown is enforced", too_soon.status_code == 429
          and 0 < int(too_soon.get_json().get("retryAfter", 0)) <= 60,
          f"status={too_soon.status_code} {too_soon.get_json()}")

    query("UPDATE investor SET otp_expires_at=DATE_SUB(NOW(), INTERVAL 1 MINUTE) WHERE investor_id=%s",
          (uid,), commit=True)
    expired = client.post("/api/auth/verify-otp", json={"email": EMAIL, "otp": otp2})
    check("expired OTP is rejected", expired.status_code == 400 and "expired" in expired.get_json().get("error", "").lower(),
          f"status={expired.status_code} {expired.get_json()}")

    query("""UPDATE investor SET otp_last_sent_at=DATE_SUB(NOW(), INTERVAL 2 MINUTE),
             otp_expires_at=DATE_ADD(NOW(), INTERVAL 5 MINUTE), otp_attempts=0,
             otp_locked_until=NULL WHERE investor_id=%s""", (uid,), commit=True)
    final_resend = client.post("/api/auth/resend-otp", json={"email": EMAIL})
    otp3 = captured.get(EMAIL)
    check("fresh OTP can be requested after expiry", final_resend.status_code == 202 and bool(otp3),
          f"status={final_resend.status_code}")
    verified = client.post("/api/auth/verify-otp", json={"email": EMAIL, "otp": otp3})
    check("correct OTP activates the account", verified.status_code == 200
          and verified.get_json().get("verified") is True,
          f"status={verified.status_code} {verified.get_json()}")
    check("OTP is cleared after verification", query(
        "SELECT otp_hash FROM investor WHERE investor_id=%s", (uid,), fetchone=True)["otp_hash"] is None)

    print("== login, JWT and logout ==")
    logged_in = client.post("/api/auth/login", json={"email": EMAIL, "password": "Password123!"})
    token = logged_in.get_json().get("token")
    check("verified account can sign in", logged_in.status_code == 200 and bool(token),
          f"status={logged_in.status_code}")
    check("login exposes the saved name and username",
          logged_in.get_json().get("user", {}).get("name") == "TST OTP User"
          and logged_in.get_json().get("user", {}).get("username") == USERNAME,
          logged_in.get_json().get("user"))
    if token:
        payload = jwt.decode(token, Config.SECRET_KEY, algorithms=[Config.JWT_ALGORITHM])
        check("JWT expiry is configured", int(payload["exp"] - payload["iat"]) == Config.JWT_EXPIRES_HOURS * 3600)
        check("JWT carries a session version", "ver" in payload and "jti" in payload)
    check("protected route requires a token", client.get("/api/portfolios").status_code == 401)
    check("token resolves to the verified user", client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code == 200)
    logout = client.post("/api/auth/logout", headers={"Authorization": f"Bearer {token}"})
    check("logout succeeds", logout.status_code == 200, f"status={logout.status_code}")
    after_logout = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    check("old token is revoked after logout", after_logout.status_code == 401,
          f"status={after_logout.status_code}")
    relogin = client.post("/api/auth/login", json={"email": EMAIL, "password": "Password123!"})
    check("user can sign in again after logout", relogin.status_code == 200 and bool(relogin.get_json().get("token")))

    print("== brute-force protection ==")
    lock_reg = client.post("/api/auth/register", json={
        "name": "TST Lock User", "username": LOCK_USERNAME, "email": LOCK_EMAIL,
        "password": "Password123!", "confirmPassword": "Password123!"})
    check("second test account registered", lock_reg.status_code == 202, f"status={lock_reg.status_code}")
    lock_uid = user_id(LOCK_EMAIL)
    last = None
    for _ in range(Config.OTP_MAX_ATTEMPTS):
        last = client.post("/api/auth/verify-otp", json={"email": LOCK_EMAIL, "otp": "111111"})
    check("too many wrong OTPs triggers a lock", last.status_code == 429,
          f"status={last.status_code}")
    locked_row = query("SELECT otp_hash, otp_locked_until FROM investor WHERE investor_id=%s",
                       (lock_uid,), fetchone=True)
    check("locked account has no usable OTP", locked_row["otp_hash"] is None and bool(locked_row["otp_locked_until"]))
    locked_resend = client.post("/api/auth/resend-otp", json={"email": LOCK_EMAIL})
    check("resend is blocked while locked", locked_resend.status_code == 429,
          f"status={locked_resend.status_code}")

    print("== user isolation ==")
    portfolio = client.post("/api/portfolios", json={"portfolio_name": "TST OTP Portfolio"},
                            headers={"Authorization": f"Bearer {relogin.get_json()['token']}"})
    pid = (portfolio.get_json() or {}).get("portfolio", {}).get("portfolio_id")
    other = client.post("/api/auth/login", json={"email": "test2@example.com", "password": "password123"})
    other_token = other.get_json().get("token")
    if pid and other_token:
        cross = client.get(f"/api/portfolios/{pid}", headers={"Authorization": f"Bearer {other_token}"})
        check("another investor cannot read this portfolio", cross.status_code == 404,
              f"status={cross.status_code}")
        cross_prices = client.get(f"/api/prices/portfolio/{pid}", headers={"Authorization": f"Bearer {other_token}"})
        check("another investor cannot read manual prices", cross_prices.status_code == 404,
              f"status={cross_prices.status_code}")
    else:
        check("second test account login for isolation", False, f"status={other.status_code}")

    # Remove temporary users (and the portfolio created above) without touching
    # any pre-existing account.
    try:
        for email in (EMAIL, LOCK_EMAIL):
            ident = user_id(email)
            if not ident:
                continue
            query("DELETE FROM portfolio WHERE investor_id=%s", (ident,), commit=True)
            query("DELETE FROM investor WHERE investor_id=%s", (ident,), commit=True)
    except Exception as exc:
        print("  cleanup warning:", exc)

    Config.EMAIL_VERIFICATION_REQUIRED = saved_verification
    print(f"\n{PASS} passed, {FAIL} failed")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
