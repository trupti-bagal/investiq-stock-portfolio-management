"""Settings, preference, session and export regression tests.

Uses the Flask test client and a temporary, clearly marked investor. No SMTP
server is contacted and no pre-existing financial row is modified. The temporary
investor is removed in a finally block; it owns no trades, so the immutable
transaction triggers are never bypassed.
"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from auth import hash_password  # noqa: E402
from db import query  # noqa: E402
import app as app_module  # noqa: E402

PASS, FAIL = 0, 0
STAMP = str(int(time.time()))[-8:]
EMAIL = f"settingstest{STAMP}@example.com"
EMAIL_2 = f"settingstestb{STAMP}@example.com"
OLD_PASSWORD = "SettingsTest1!"
NEW_PASSWORD = "UpdatedSettings2!"


def check(name, condition, extra=""):
    global PASS, FAIL
    if condition:
        PASS += 1
        print(f"  PASS  {name}")
    else:
        FAIL += 1
        print(f"  FAIL  {name} {extra}")


def auth(token):
    return {"Authorization": f"Bearer {token}"}


def login(client, password=OLD_PASSWORD, email=None):
    response = client.post("/api/auth/login", json={"email": email or EMAIL, "password": password})
    return response.status_code, (response.get_json() or {}).get("token")


def cleanup(uid):
    for table in ("auth_token_revocation", "investor_preference", "investor_notification_preference"):
        query(f"DELETE FROM {table} WHERE investor_id=%s", (uid,), commit=True)
    query("DELETE FROM portfolio WHERE investor_id=%s", (uid,), commit=True)
    query("DELETE FROM investor WHERE investor_id=%s", (uid,), commit=True)


def main():
    global PASS, FAIL
    app_module.app.testing = True
    client = app_module.app.test_client()

    query("""INSERT INTO investor
             (name, email, phone, risk_profile, password_hash, email_verified,
              otp_attempts, token_version, account_status)
             VALUES (%s,%s,%s,%s,%s,1,0,0,'ACTIVE')""",
          ("TST Settings User", EMAIL, None, "MEDIUM", hash_password(OLD_PASSWORD)),
          commit=True)
    # query() does not return LAST_INSERT_ID, so resolve the unique test email.
    uid_row = query("SELECT investor_id FROM investor WHERE email=%s", (EMAIL,), fetchone=True)
    uid = uid_row["investor_id"] if uid_row else None
    query("""INSERT INTO investor
             (name, email, phone, risk_profile, password_hash, email_verified,
              otp_attempts, token_version, account_status)
             VALUES (%s,%s,%s,%s,%s,1,0,0,'ACTIVE')""",
          ("TST Settings User B", EMAIL_2, None, "MEDIUM", hash_password(OLD_PASSWORD)),
          commit=True)
    uid2_row = query("SELECT investor_id FROM investor WHERE email=%s", (EMAIL_2,), fetchone=True)
    uid2 = uid2_row["investor_id"] if uid2_row else None
    if not uid or not uid2:
        print("Could not create the temporary settings test investors")
        return 1

    try:
        print("== health and authentication guards ==")
        check("health endpoint is available", client.get("/api/health").status_code == 200)
        check("preferences require a token", client.get("/api/settings/preferences").status_code == 401)
        check("exports require a token", client.get("/api/export/transactions").status_code == 401)
        check("change password requires a token", client.post("/api/auth/change-password", json={}).status_code == 401)

        status, token = login(client)
        check("temporary verified investor can sign in", status == 200 and bool(token), f"status={status}")
        if not token:
            return 1

        print("== portfolio preference validation and persistence ==")
        defaults = client.get("/api/settings/preferences", headers=auth(token)).get_json() or {}
        check("defaults are light, safe and INR-only", defaults.get("theme") == "LIGHT"
              and defaults.get("currency") == "INR"
              and defaults.get("dateFormat") == "YYYY-MM-DD", defaults)
        bad_theme = client.put("/api/settings/preferences", json={"theme": "NEON"}, headers=auth(token))
        check("invalid theme rejected", bad_theme.status_code == 400, bad_theme.get_json())
        legacy_theme = client.put("/api/settings/preferences", json={"theme": "SYSTEM"}, headers=auth(token))
        check("legacy SYSTEM preference becomes Light", legacy_theme.status_code == 200
              and (legacy_theme.get_json() or {}).get("theme") == "LIGHT", legacy_theme.get_json())
        bad_currency = client.put("/api/settings/preferences", json={"currency": "USD"}, headers=auth(token))
        check("unsupported currency rejected with an honest reason", bad_currency.status_code == 400
              and "FX source" in bad_currency.get_json().get("error", ""), bad_currency.get_json())
        bad_date = client.put("/api/settings/preferences", json={"dateFormat": "DD-MM-YY"}, headers=auth(token))
        check("invalid date format rejected", bad_date.status_code == 400, bad_date.get_json())

        portfolio = client.post("/api/portfolios", json={"portfolio_name": "TST Settings Portfolio"},
                                headers=auth(token))
        pid = (portfolio.get_json() or {}).get("portfolio", {}).get("portfolio_id")
        check("temporary portfolio created", portfolio.status_code in (200, 201) and bool(pid),
              f"status={portfolio.status_code}")
        foreign = client.put("/api/settings/preferences", json={"defaultPortfolioId": 999999999},
                             headers=auth(token))
        check("cannot choose another investor's portfolio", foreign.status_code == 400, foreign.get_json())

        saved = client.put("/api/settings/preferences", json={
            "theme": "DARK", "dateFormat": "DD/MM/YYYY", "defaultPortfolioId": pid,
            "display": {"compactTables": True, "highContrast": False},
        }, headers=auth(token))
        saved_body = saved.get_json() or {}
        check("preferences saved with validated values", saved.status_code == 200
              and saved_body.get("theme") == "DARK"
              and saved_body.get("dateFormat") == "DD/MM/YYYY"
              and saved_body.get("display", {}).get("compactTables") is True, saved_body)
        reloaded = client.get("/api/settings/preferences", headers=auth(token)).get_json() or {}
        check("preferences persist across requests", reloaded.get("theme") == "DARK"
              and reloaded.get("defaultPortfolioId") == pid, reloaded)

        print("== theme preferences are isolated per investor ==")
        status2, token2 = login(client, OLD_PASSWORD, EMAIL_2)
        check("second temporary investor can sign in", status2 == 200 and bool(token2), f"status={status2}")
        if token2:
            defaults2 = client.get("/api/settings/preferences", headers=auth(token2)).get_json() or {}
            check("second investor without a preference gets Light", defaults2.get("theme") == "LIGHT", defaults2)
            saved2 = client.put("/api/settings/preferences", json={
                "theme": "LIGHT", "dateFormat": "DD MMM YYYY",
            }, headers=auth(token2))
            check("second investor can save Light", saved2.status_code == 200
                  and (saved2.get_json() or {}).get("theme") == "LIGHT", saved2.get_json())
            first_after = client.get("/api/settings/preferences", headers=auth(token)).get_json() or {}
            second_after = client.get("/api/settings/preferences", headers=auth(token2)).get_json() or {}
            check("one investor's theme does not change another's", first_after.get("theme") == "DARK"
                  and second_after.get("theme") == "LIGHT", {"first": first_after, "second": second_after})

        print("== honest notification settings ==")
        notifications = client.get("/api/settings/notifications", headers=auth(token)).get_json() or {}
        delivery = notifications.get("delivery") or {}
        check("no push/email/SMS delivery is claimed", delivery == {"email": False, "push": False, "sms": False}, delivery)
        check("notification note limits scope to in-app", "No push" in notifications.get("note", ""),
              notifications.get("note"))
        updated = client.put("/api/settings/notifications", json={"events": {"price": False}},
                             headers=auth(token))
        events = {e["type"]: e["enabled"] for e in (updated.get_json() or {}).get("events", [])}
        check("one category can be disabled without changing others", updated.status_code == 200
              and events.get("price") is False and events.get("trade") is True, events)
        unknown = client.put("/api/settings/notifications", json={"events": {"unknown": True}},
                             headers=auth(token))
        check("unknown notification category rejected", unknown.status_code == 400, unknown.get_json())

        print("== profile updates ==")
        bad_profile = client.put("/api/auth/me", json={"risk_profile": "EXTREME"}, headers=auth(token))
        check("invalid risk profile rejected", bad_profile.status_code == 400, bad_profile.get_json())
        profile = client.put("/api/auth/me", json={
            "name": "TST Settings Updated", "phone": "9876543210", "risk_profile": "HIGH",
        }, headers=auth(token))
        check("safe profile fields update", profile.status_code == 200
              and (profile.get_json() or {}).get("user", {}).get("risk_profile") == "HIGH",
              f"status={profile.status_code}")
        too_long = client.put("/api/auth/me", json={"phone": "1" * 21}, headers=auth(token))
        check("phone length matches the database column", too_long.status_code == 400, too_long.get_json())

        print("== CSV exports are scoped and truthful ==")
        catalogue = client.get("/api/settings/catalogue", headers=auth(token)).get_json() or {}
        check("catalogue counts are available once authenticated", catalogue.get("total", 0) > 16000
              and catalogue.get("mutualFunds", 0) > 14000, catalogue)
        for path, header in (
            ("/api/export/transactions", "Date,Type,Asset,Symbol"),
            ("/api/export/holdings", "Portfolio,Asset,Symbol"),
            ("/api/export/dividends", "Payment date,Portfolio,Asset"),
            ("/api/export/sips", "SIP ID,Scheme,Asset"),
            ("/api/export/sip-instalments", "Date,Type,Asset,Symbol"),
        ):
            response = client.get(path, headers=auth(token))
            text = response.get_data(as_text=True)
            check(f"{path.rsplit('/', 1)[-1]} export has a CSV header", response.status_code == 200
                  and response.mimetype.startswith("text/csv")
                  and text.lstrip("\ufeff").startswith(header), f"status={response.status_code} {text[:80]}")
        other_portfolio = query("""SELECT p.portfolio_id FROM portfolio p
                                   JOIN investor i ON i.investor_id=p.investor_id
                                   WHERE i.email=%s LIMIT 1""", ("test3@example.com",), fetchone=True)
        if other_portfolio:
            cross = client.get(f"/api/export/transactions?portfolio_id={other_portfolio['portfolio_id']}",
                               headers=auth(token))
            check("cannot export another investor's portfolio", cross.status_code == 404,
                  f"status={cross.status_code}")

        print("== security information ==")
        security = client.get("/api/auth/security", headers=auth(token)).get_json() or {}
        check("security page reports controls honestly", security.get("emailVerified") is True
              and security.get("loginTwoFactor") is False
              and security.get("sessionControls", {}).get("currentDevice") is True
              and security.get("sessionControls", {}).get("allDevices") is True, security)

        print("== password change and session revocation ==")
        weak = client.post("/api/auth/change-password", json={
            "current_password": OLD_PASSWORD, "new_password": "password123",
            "confirm_password": "password123",
        }, headers=auth(token))
        check("weak/common password rejected", weak.status_code == 400, weak.get_json())
        mismatch = client.post("/api/auth/change-password", json={
            "current_password": OLD_PASSWORD, "new_password": "StrongerPass3!",
            "confirm_password": "DifferentPass3!",
        }, headers=auth(token))
        check("password confirmation enforced", mismatch.status_code == 400, mismatch.get_json())
        wrong_current = client.post("/api/auth/change-password", json={
            "current_password": "WrongPassword1!", "new_password": "StrongerPass3!",
            "confirm_password": "StrongerPass3!",
        }, headers=auth(token))
        check("current password is verified", wrong_current.status_code == 401, wrong_current.get_json())
        changed = client.post("/api/auth/change-password", json={
            "current_password": OLD_PASSWORD, "new_password": NEW_PASSWORD,
            "confirm_password": NEW_PASSWORD,
        }, headers=auth(token))
        check("strong password change succeeds", changed.status_code == 200
              and changed.get_json().get("scope") == "all_devices", changed.get_json())
        check("old token invalid after password change",
              client.get("/api/auth/me", headers=auth(token)).status_code == 401)

        status_a, token_a = login(client, NEW_PASSWORD)
        status_b, token_b = login(client, NEW_PASSWORD)
        check("new password can sign in on two devices", status_a == 200 and status_b == 200
              and bool(token_a) and bool(token_b), f"statuses={status_a},{status_b}")
        current = client.post("/api/auth/logout-current", headers=auth(token_a))
        check("current-device logout succeeds", current.status_code == 200
              and current.get_json().get("scope") == "current_device", current.get_json())
        check("revoked device token is rejected", client.get("/api/auth/me", headers=auth(token_a)).status_code == 401)
        check("other device remains signed in", client.get("/api/auth/me", headers=auth(token_b)).status_code == 200)
        all_devices = client.post("/api/auth/logout-all", headers=auth(token_b))
        check("logout-all alias succeeds", all_devices.status_code == 200
              and all_devices.get_json().get("scope") == "all_devices", all_devices.get_json())
        check("all tokens rejected after logout-all", client.get("/api/auth/me", headers=auth(token_b)).status_code == 401)

        print("== account deactivation retains financial history ==")
        status, token_c = login(client, NEW_PASSWORD)
        check("sign-in works again after logout-all", status == 200 and bool(token_c), f"status={status}")
        preview = client.get("/api/auth/account/deletion-preview", headers=auth(token_c)).get_json() or {}
        check("deletion preview explains retention", preview.get("financialHistoryRetained") is True
              and preview.get("automaticReactivation") is False
              and "portfolios" in (preview.get("counts") or {}), preview)
        bad_confirm = client.post("/api/auth/account/delete", json={
            "confirmation": "DELETE", "password": "wrong",
        }, headers=auth(token_c))
        check("deactivation verifies the password", bad_confirm.status_code == 401, bad_confirm.get_json())
        bad_word = client.post("/api/auth/account/delete", json={
            "confirmation": "yes", "password": NEW_PASSWORD,
        }, headers=auth(token_c))
        check("typed confirmation is enforced", bad_word.status_code == 400, bad_word.get_json())
        deactivate = client.post("/api/auth/account/delete", json={
            "confirmation": "DELETE", "password": NEW_PASSWORD,
        }, headers=auth(token_c))
        check("account is deactivated, not hard-deleted", deactivate.status_code == 200
              and deactivate.get_json().get("accountStatus") == "DEACTIVATED", deactivate.get_json())
        persisted = query("SELECT account_status, deleted_at FROM investor WHERE investor_id=%s",
                          (uid,), fetchone=True) or {}
        check("deactivation timestamp and status persist", persisted.get("account_status") == "DEACTIVATED"
              and bool(persisted.get("deleted_at")), persisted)
        check("deactivated account cannot use an existing token",
              client.get("/api/auth/me", headers=auth(token_c)).status_code == 403)
        check("deactivated account cannot sign in",
              login(client, NEW_PASSWORD)[0] == 403)
    finally:
        for temporary_uid in (uid, uid2):
            try:
                cleanup(temporary_uid)
            except Exception as exc:
                print("  cleanup warning:", exc)

    print(f"\n{PASS} passed, {FAIL} failed")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
