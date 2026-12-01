"""Regression tests for paused OTP, administrator RBAC and admin statistics.

Run: python test_admin_rbac.py
Temporary investors use otptest* addresses; cleanup removes only those rows.
"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import jwt  # noqa: E402
import app as app_module  # noqa: E402
from auth import hash_password  # noqa: E402
from config import Config  # noqa: E402
from db import query  # noqa: E402

PASS, FAIL = 0, 0
STAMP = str(int(time.time()))[-8:]
ADMIN_EMAIL = f"otptestadmin{STAMP}@example.com"
CUSTOMER_EMAIL = f"otptestcust{STAMP}@example.com"
PAUSED_EMAIL = f"otptestpaused{STAMP}@example.com"
ADMIN_USERNAME = f"otpadmin{STAMP}"
CUSTOMER_USERNAME = f"otpcust{STAMP}"
PAUSED_USERNAME = f"otppaused{STAMP}"
PASSWORD = "StrongPass123!"

SENSITIVE_KEYS = {"password_hash", "otp_hash", "otp_expires_at", "otp_attempts",
                  "otp_last_sent_at", "otp_locked_until", "token_version"}


def check(name, condition, extra=""):
    global PASS, FAIL
    if condition:
        PASS += 1
        print(f"  PASS  {name}")
    else:
        FAIL += 1
        print(f"  FAIL  {name} {extra}")


def user_id(email):
    row = query("SELECT investor_id FROM investor WHERE email=%s", (email,), fetchone=True)
    return row["investor_id"] if row else None


def insert_user(name, email, username, role):
    query("""INSERT INTO investor
             (name, username, email, risk_profile, password_hash, email_verified,
              token_version, account_status, role, registration_date)
             VALUES (%s,%s,%s,'MEDIUM',%s,1,0,'ACTIVE',%s,CURDATE())""",
          (name, username, email, hash_password(PASSWORD), role), commit=True)
    return user_id(email)


def platform_counts():
    def count(sql, params=()):
        row = query(sql, tuple(params), fetchone=True) or {}
        return int(row.get("n") or 0)
    return {
        "totalUsers": count("SELECT COUNT(*) n FROM investor WHERE role='INVESTOR'"),
        "activeUsers": count("SELECT COUNT(*) n FROM investor WHERE role='INVESTOR' AND account_status='ACTIVE'"),
        "totalTransactions": count("""SELECT COUNT(*) n FROM transaction t
                                      JOIN portfolio p ON p.portfolio_id=t.portfolio_id
                                      JOIN investor i ON i.investor_id=p.investor_id
                                      WHERE i.role='INVESTOR'"""),
        "totalStockHoldings": count("""SELECT COUNT(*) n FROM holding h
                                       JOIN portfolio p ON p.portfolio_id=h.portfolio_id
                                       JOIN investor i ON i.investor_id=p.investor_id
                                       JOIN stock s ON s.stock_id=h.stock_id
                                       WHERE i.role='INVESTOR' AND s.asset_category<>'Mutual Fund'"""),
        "totalMutualFundInvestments": count("""SELECT COUNT(*) n FROM holding h
                                               JOIN portfolio p ON p.portfolio_id=h.portfolio_id
                                               JOIN investor i ON i.investor_id=p.investor_id
                                               JOIN stock s ON s.stock_id=h.stock_id
                                               WHERE i.role='INVESTOR' AND s.asset_category='Mutual Fund'"""),
        "totalSips": count("""SELECT COUNT(*) n FROM sip s
                              JOIN investor i ON i.investor_id=s.investor_id
                              WHERE i.role='INVESTOR'"""),
    }


def main():
    global PASS, FAIL
    saved_verification = Config.EMAIL_VERIFICATION_REQUIRED
    Config.EMAIL_VERIFICATION_REQUIRED = False
    app_module.app.testing = True
    client = app_module.app.test_client()
    admin_id = customer_id = paused_id = None

    try:
        print("== paused OTP registration ==")
        response = client.post("/api/auth/register", json={
            "name": "TST Paused User", "username": PAUSED_USERNAME, "email": PAUSED_EMAIL,
            "password": PASSWORD, "confirmPassword": PASSWORD, "role": "ADMIN"})
        body = response.get_json() or {}
        check("paused registration succeeds without SMTP", response.status_code == 201
              and body.get("verificationRequired") is False and body.get("delivered") is False,
              f"status={response.status_code} {body}")
        check("registration issues a usable session", bool(body.get("token")), body)
        check("registration cannot self-assign ADMIN",
              (body.get("user") or {}).get("role") == "INVESTOR", body.get("user"))
        paused_id = user_id(PAUSED_EMAIL)
        row = query("SELECT email_verified, otp_hash, role FROM investor WHERE investor_id=%s",
                    (paused_id,), fetchone=True)
        check("new account is verified and has no OTP", bool(row and row["email_verified"]
              and not row["otp_hash"] and row["role"] == "INVESTOR"), row)
        me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {body['token']}"})
        check("registration token opens protected route", me.status_code == 200,
              f"status={me.status_code}")
        check("verify-otp reports verification is paused",
              client.post("/api/auth/verify-otp", json={"email": PAUSED_EMAIL, "otp": "123456"}).status_code == 410)
        check("resend-otp reports verification is paused",
              client.post("/api/auth/resend-otp", json={"email": PAUSED_EMAIL}).status_code == 410)

        print("== admin and customer login separation ==")
        admin_id = insert_user("TST Admin RBAC", ADMIN_EMAIL, ADMIN_USERNAME, "ADMIN")
        customer_id = insert_user("TST Customer RBAC", CUSTOMER_EMAIL, CUSTOMER_USERNAME, "INVESTOR")
        admin_login = client.post("/api/auth/login", json={"email": ADMIN_EMAIL, "password": PASSWORD})
        customer_login = client.post("/api/auth/login", json={"email": CUSTOMER_EMAIL, "password": PASSWORD})
        admin_body = admin_login.get_json() or {}
        customer_body = customer_login.get_json() or {}
        check("administrator can sign in", admin_login.status_code == 200
              and (admin_body.get("user") or {}).get("role") == "ADMIN", admin_body)
        check("customer can still sign in", customer_login.status_code == 200
              and (customer_body.get("user") or {}).get("role") == "INVESTOR", customer_body)
        payload = jwt.decode(admin_body["token"], Config.SECRET_KEY, algorithms=[Config.JWT_ALGORITHM])
        check("admin JWT carries the role claim", payload.get("role") == "ADMIN", payload)
        admin_headers = {"Authorization": f"Bearer {admin_body['token']}"}
        customer_headers = {"Authorization": f"Bearer {customer_body['token']}"}

        print("== admin API protection ==")
        check("unauthenticated admin API is rejected",
              client.get("/api/admin/stats").status_code == 401)
        customer_stats = client.get("/api/admin/stats", headers=customer_headers)
        check("customer cannot read admin statistics", customer_stats.status_code == 403,
              f"status={customer_stats.status_code} {customer_stats.get_json()}")
        customer_users = client.get("/api/admin/users", headers=customer_headers)
        check("customer cannot list users", customer_users.status_code == 403,
              f"status={customer_users.status_code}")

        print("== statistics from actual records ==")
        expected = platform_counts()
        stats = client.get("/api/admin/stats", headers=admin_headers)
        data = stats.get_json() or {}
        check("administrator can read statistics", stats.status_code == 200,
              f"status={stats.status_code} {data}")
        for key, value in expected.items():
            check(f"statistic {key} matches database", data.get(key) == value,
                  f"expected={value} actual={data.get(key)}")
        check("recent registrations come from real users",
              all(str(row.get("role", "INVESTOR")).upper() != "ADMIN"
                  for row in data.get("recentRegistrations", [])))
        check("registration trend has six actual months", len(data.get("registrationTrend", [])) == 6)

        print("== user management ==")
        listing = client.get(f"/api/admin/users?search={CUSTOMER_EMAIL}&page=1&pageSize=20",
                             headers=admin_headers)
        listed = listing.get_json() or {}
        found = next((row for row in listed.get("users", []) if row.get("investor_id") == customer_id), None)
        check("admin search finds a customer by email", listing.status_code == 200 and bool(found),
              f"status={listing.status_code} total={listed.get('total')}")
        check("admin listing excludes administrator accounts",
              all(row.get("investor_id") != admin_id for row in listed.get("users", [])))
        check("admin listing exposes no password or OTP fields",
              not any(SENSITIVE_KEYS.intersection(row.keys()) for row in listed.get("users", [])))
        detail = client.get(f"/api/admin/users/{customer_id}", headers=admin_headers)
        detail_data = detail.get_json() or {}
        check("admin can open customer details", detail.status_code == 200
              and (detail_data.get("user") or {}).get("email") == CUSTOMER_EMAIL, detail_data)
        check("customer details expose no password or OTP fields",
              not SENSITIVE_KEYS.intersection((detail_data.get("user") or {}).keys()))
        check("activity summary is included", "activity" in detail_data
              and "transactions" in (detail_data.get("activity") or {}))
        check("admin cannot view another administrator as a customer",
              client.get(f"/api/admin/users/{admin_id}", headers=admin_headers).status_code == 404)

        print("== account status control ==")
        self_change = client.post(f"/api/admin/users/{admin_id}/status",
                                  json={"accountStatus": "DEACTIVATED"}, headers=admin_headers)
        check("admin cannot deactivate self", self_change.status_code == 400,
              f"status={self_change.status_code}")
        bad_status = client.post(f"/api/admin/users/{customer_id}/status",
                                 json={"accountStatus": "UNKNOWN"}, headers=admin_headers)
        check("invalid status is rejected", bad_status.status_code == 400)

        deactivate = client.post(f"/api/admin/users/{customer_id}/status",
                                 json={"accountStatus": "DEACTIVATED"}, headers=admin_headers)
        check("admin can deactivate a customer", deactivate.status_code == 200
              and (deactivate.get_json() or {}).get("accountStatus") == "DEACTIVATED",
              deactivate.get_json())
        check("deactivated customer token stops working",
              client.get("/api/auth/me", headers=customer_headers).status_code == 403)
        check("deactivated customer cannot sign in",
              client.post("/api/auth/login", json={"email": CUSTOMER_EMAIL, "password": PASSWORD}).status_code == 403)

        reactivate = client.post(f"/api/admin/users/{customer_id}/status",
                                 json={"accountStatus": "ACTIVE"}, headers=admin_headers)
        check("admin can reactivate a customer", reactivate.status_code == 200
              and (reactivate.get_json() or {}).get("accountStatus") == "ACTIVE",
              reactivate.get_json())
        check("reactivated customer can sign in again",
              client.post("/api/auth/login", json={"email": CUSTOMER_EMAIL, "password": PASSWORD}).status_code == 200)

        print("== live role recheck ==")
        query("UPDATE investor SET role='INVESTOR' WHERE investor_id=%s", (admin_id,), commit=True)
        after_demotion = client.get("/api/admin/stats", headers=admin_headers)
        check("demoted administrator loses access immediately", after_demotion.status_code == 403,
              f"status={after_demotion.status_code}")
    finally:
        Config.EMAIL_VERIFICATION_REQUIRED = saved_verification
        for ident in (admin_id, customer_id, paused_id, user_id(ADMIN_EMAIL),
                      user_id(CUSTOMER_EMAIL), user_id(PAUSED_EMAIL)):
            if not ident:
                continue
            try:
                query("DELETE FROM portfolio WHERE investor_id=%s", (ident,), commit=True)
                query("DELETE FROM investor WHERE investor_id=%s", (ident,), commit=True)
            except Exception as exc:
                print("  cleanup warning:", exc)

    print(f"\n{PASS} passed, {FAIL} failed")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
