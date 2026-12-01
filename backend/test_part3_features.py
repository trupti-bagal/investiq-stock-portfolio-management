"""Part 3 feature and regression tests using the Flask test client.

Covers SMTP transport behaviour (mocked only), AMFI mutual-fund catalogue data,
SIP lifecycle/calculations, goals, dividends with type/notes/filters, and a Part 2
valuation regression. No real email is sent and no real payment is processed.
All temporary rows use TST* names so cleanup_test_rows.py can remove them.
"""
import sys
import time
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import app as app_module  # noqa: E402
import email_service  # noqa: E402
import import_amfi_mutual_funds  # noqa: E402
import routes.auth_routes as auth_routes  # noqa: E402
from config import Config  # noqa: E402
from db import query  # noqa: E402

PASS, FAIL = 0, 0
STAMP = str(int(time.time()))[-8:]
OTP_USERNAME = f"tstp3user{STAMP}"
TODAY = date.today().isoformat()
D3 = (date.today() - timedelta(days=3)).isoformat()
D2 = (date.today() - timedelta(days=2)).isoformat()
D1 = (date.today() - timedelta(days=1)).isoformat()
tokens = {}
client = app_module.app.test_client()


def check(name, condition, extra=""):
    global PASS, FAIL
    if condition:
        PASS += 1
        print(f"  PASS  {name}")
    else:
        FAIL += 1
        print(f"  FAIL  {name} {extra}")


def req(method, path, body=None, who="a"):
    headers = {}
    if who in tokens:
        headers["Authorization"] = "Bearer " + tokens[who]
    response = client.open(path, method=method, json=body, headers=headers)
    return response.status_code, response.get_json(silent=True) or {}


def login(email, who):
    status, data = req("POST", "/api/auth/login", {"email": email, "password": "password123"})
    check(f"login {who}", status == 200 and bool(data.get("token")), str(data)[:160])
    if data.get("token"):
        tokens[who] = data["token"]


def user_id(email):
    row = query("SELECT investor_id FROM investor WHERE email=%s", (email,), fetchone=True)
    return row["investor_id"] if row else None


class FakeSMTPBase:
    instances = []

    def __init__(self, host, port, timeout=None):
        self.host, self.port, self.timeout = host, port, timeout
        self.tls = False
        self.login_args = None
        self.message = None
        self.quit_called = False
        self.instances.append(self)

    def starttls(self):
        self.tls = True

    def login(self, username, password):
        self.login_args = (username, password)

    def send_message(self, message):
        self.message = message

    def quit(self):
        self.quit_called = True


class FakeSMTP(FakeSMTPBase):
    pass


class FakeSMTPSSL(FakeSMTPBase):
    pass


class FailingSMTP(FakeSMTP):
    def send_message(self, message):
        raise RuntimeError("simulated SMTP delivery failure")


def smtp_settings(host="smtp.test.invalid", port=587, username="user@example.com",
                  password="not-a-real-password", sender="sender@example.com"):
    Config.SMTP_HOST = host
    Config.SMTP_PORT = port
    Config.SMTP_USERNAME = username
    Config.SMTP_PASSWORD = password
    Config.SENDER_EMAIL = sender


def test_smtp_and_otp():
    print("== SMTP transport (mocked) ==")
    original_smtp, original_ssl = email_service.smtplib.SMTP, email_service.smtplib.SMTP_SSL
    original_sender = auth_routes.send_otp_email
    saved = (Config.SMTP_HOST, Config.SMTP_PORT, Config.SMTP_USERNAME,
             Config.SMTP_PASSWORD, Config.SENDER_EMAIL,
             Config.EMAIL_VERIFICATION_REQUIRED)
    Config.EMAIL_VERIFICATION_REQUIRED = True
    try:
        smtp_settings()
        FakeSMTPSSL.instances = FakeSMTP.instances
        email_service.smtplib.SMTP = FakeSMTP
        email_service.smtplib.SMTP_SSL = FakeSMTPSSL
        FakeSMTP.instances.clear()
        email_service.send_otp_email("to@example.com", "123456", "Tester")
        server = FakeSMTP.instances[-1]
        body = server.message.get_content() if server.message else ""
        check("STARTTLS transport sends the six-digit code", "123456" in body
              and server.tls and server.quit_called, f"tls={server.tls}")
        check("Sender, recipient and credentials are used",
              server.message["From"] == "sender@example.com"
              and server.message["To"] == "to@example.com"
              and server.login_args == ("user@example.com", "not-a-real-password"))
        check("OTP email has a verification subject", "verify" in str(server.message["Subject"]).lower())

        Config.SMTP_PORT = 465
        FakeSMTP.instances.clear()
        email_service.send_otp_email("to@example.com", "654321")
        ssl_server = FakeSMTP.instances[-1]
        check("port 465 uses SMTP_SSL without STARTTLS",
              isinstance(ssl_server, FakeSMTPSSL) and not ssl_server.tls)

        Config.SMTP_HOST = ""
        try:
            email_service.send_otp_email("to@example.com", "123456")
            check("missing SMTP config raises", False)
        except RuntimeError as exc:
            check("missing SMTP config raises", "SMTP_HOST" in str(exc))

        print("== registration honesty (mocked delivery) ==")
        email = f"otptestp3{STAMP}@example.com"
        status, data = req("POST", "/api/auth/register", {
            "name": "TST P3 User", "username": OTP_USERNAME, "email": email,
            "password": "Password123!", "confirmPassword": "Password123!"})
        check("unconfigured SMTP returns 503 delivered=false", status == 503
              and data.get("delivered") is False, f"status={status} {data}")
        check("failed registration creates no account", user_id(email) is None)

        smtp_settings()
        FakeSMTP.instances.clear()
        email_service.smtplib.SMTP = FailingSMTP
        status, data = req("POST", "/api/auth/register", {
            "name": "TST P3 User", "username": OTP_USERNAME, "email": email,
            "password": "Password123!", "confirmPassword": "Password123!"})
        check("transport failure is reported truthfully", status == 503
              and data.get("delivered") is False, f"status={status} {data}")
        check("failed delivery leaves no account", user_id(email) is None)

        captured = {}

        def capture(to_email, otp, name=""):
            captured[to_email] = otp

        auth_routes.send_otp_email = capture
        status, data = req("POST", "/api/auth/register", {
            "name": "TST P3 User", "username": OTP_USERNAME, "email": email,
            "password": "Password123!", "confirmPassword": "Password123!"})
        otp = captured.get(email)
        check("successful registration returns 202 without a token", status == 202
              and not data.get("token") and data.get("delivered") is True, f"status={status}")
        check("generated OTP is six digits and not leaked", bool(otp and len(otp) == 6
              and otp.isdigit() and otp not in str(data)))
        uid = user_id(email)
        row = query("SELECT otp_hash, email_verified FROM investor WHERE investor_id=%s", (uid,), fetchone=True)
        check("OTP is hashed and account is unverified", bool(row and row["otp_hash"].startswith("$2")
              and row["otp_hash"] != otp and not row["email_verified"]))
        status, data = req("POST", "/api/auth/verify-otp", {"email": email, "otp": otp})
        check("correct OTP verifies the account", status == 200 and data.get("verified") is True,
              f"status={status}")
        check("OTP policy is 5 minutes / 60 seconds / 5 attempts",
              (Config.OTP_EXPIRY_MINUTES, Config.OTP_RESEND_COOLDOWN_SECONDS,
               Config.OTP_MAX_ATTEMPTS) == (5, 60, 5))
    finally:
        auth_routes.send_otp_email = original_sender
        email_service.smtplib.SMTP = original_smtp
        email_service.smtplib.SMTP_SSL = original_ssl
        (Config.SMTP_HOST, Config.SMTP_PORT, Config.SMTP_USERNAME,
         Config.SMTP_PASSWORD, Config.SENDER_EMAIL,
         Config.EMAIL_VERIFICATION_REQUIRED) = saved


def test_mutual_funds():
    print("== AMFI mutual fund catalogue ==")
    sample = query("""SELECT symbol, amfi_code, amc_name, scheme_category, reference_nav
                      FROM stock WHERE exchange='MF' AND amc_name LIKE '%SBI%'
                      AND reference_nav IS NOT NULL LIMIT 1""", fetchone=True)
    check("official SBI AMFI fund exists in reference data", bool(sample), str(sample))
    if sample:
        code = sample["amfi_code"] or sample["symbol"]
        status, data = req("GET", f"/api/stocks?search={code}&page=1&pageSize=10")
        row = next((s for s in data.get("stocks", []) if (s.get("amfiCode") or s.get("symbol")) == code), None)
        check("scheme search returns the AMFI fund", status == 200 and bool(row), f"status={status}")
        check("scheme metadata is shown", bool(row and row.get("amfiCode") and row.get("schemeName")
              and row.get("amcName") and row.get("schemeCategory")), str(row)[:220])
        check("NAV and NAV date are exposed separately", bool(row and row.get("referenceNav")
              and row.get("referenceNavDate")), str(row)[:220])
        check("reference NAV is never shown as a manual price", row and row.get("price") is None
              and row.get("priceSource") == "NOT_UPDATED", str(row)[:220])
        check("unavailable benchmark is not invented", row and row.get("benchmark") is None)

    status, facets_data = req("GET", "/api/stocks?category=Mutual%20Fund&page=1&pageSize=1")
    facets = facets_data.get("facets", {}) if status == 200 else {}
    check("MF facets are returned", status == 200 and all(k in facets for k in
          ("amcs", "plans", "options", "schemeCategories")), str(facets)[:200])

    def facet_value(key):
        items = facets.get(key) or []
        return items[0].get("value") if items else None

    filters = {
        "amc": facet_value("amcs"), "plan": facet_value("plans"),
        "schemeCategory": facet_value("schemeCategories"), "option": facet_value("options"),
    }
    for name, value in filters.items():
        if not value:
            continue
        encoded = quote(str(value), safe="")
        status, data = req("GET", f"/api/stocks?category=Mutual%20Fund&{name}={encoded}&page=1&pageSize=5")
        rows = data.get("stocks", [])
        key = {"amc": "amcName", "plan": "schemePlan",
               "schemeCategory": "schemeCategory", "option": "schemeOption"}[name]
        check(f"{name} filter works", status == 200 and bool(rows)
              and all((r.get(key) or "") == value for r in rows), f"status={status} rows={len(rows)}")

    status, data = req("GET", "/api/stocks?category=Mutual%20Fund&navStatus=available&page=1&pageSize=5")
    check("NAV-available filter works", status == 200 and bool(data.get("stocks"))
          and all(r.get("referenceNav") is not None for r in data["stocks"]))
    status, data = req("GET", "/api/stocks?category=Mutual%20Fund&navStatus=missing&page=1&pageSize=5")
    check("NAV-missing filter is honest", status == 200
          and all(r.get("referenceNav") is None for r in data.get("stocks", [])))

    dup = query("""SELECT COUNT(*) - COUNT(DISTINCT amfi_code) AS dupes FROM stock
                   WHERE amfi_code IS NOT NULL""", fetchone=True)["dupes"]
    check("AMFI codes are unique", dup == 0, f"duplicates={dup}")
    records = import_amfi_mutual_funds.parse()
    codes = [r["code"] for r in records]
    check("AMFI parser reads current official data", len(records) > 14000
          and len(set(codes)) == len(codes) and all(r["date"] for r in records),
          f"records={len(records)}")
    live = query("SELECT COUNT(*) AS n FROM stock WHERE current_price IS NOT NULL", fetchone=True)["n"]
    check("import does not invent live prices", live == 0, f"current_price rows={live}")


def mutual_fund_stock_id():
    row = query("""SELECT stock_id FROM stock
                   WHERE exchange='MF' AND reference_nav IS NOT NULL
                   AND stock_id NOT IN (SELECT stock_id FROM manual_price)
                   LIMIT 1""", fetchone=True)
    return row["stock_id"] if row else None


def test_sips(pid, mf_id):
    print("== SIP lifecycle and calculations ==")
    status, data = req("POST", "/api/stocks/custom", {
        "name": "TST3 Equity " + STAMP, "symbol": "TST3EQ" + STAMP,
        "exchange": "NSE", "category": "Equity"}, who="a")
    eq_id = (data.get("stock") or {}).get("stock_id")
    check("test equity asset created for validation", status in (200, 201) and bool(eq_id))

    status, data = req("POST", "/api/sips", {
        "portfolioId": pid, "stockId": eq_id, "schemeName": "TSTSIP3 invalid " + STAMP,
        "amount": 1000, "frequency": "MONTHLY", "startDate": D3}, who="a")
    check("SIP must link to a mutual fund", status == 400, f"status={status} {data}")

    status, data = req("POST", "/api/sips", {
        "portfolioId": pid, "stockId": mf_id, "schemeCode": "TST3SIP" + STAMP,
        "schemeName": "TSTSIP3 weekly " + STAMP, "amount": 1000, "frequency": "WEEKLY",
        "startDate": D3, "endDate": (date.today() + timedelta(days=60)).isoformat(),
        "notes": "TST manual SIP"}, who="a")
    sip_id = (data.get("sip") or {}).get("sip_id")
    check("SIP created with a linked fund", status == 201 and bool(sip_id), f"status={status} {data}")

    status, data = req("POST", f"/api/sips/{sip_id}/instalment", {
        "amount": 1000, "nav": 10, "date": D3, "reference": "TSTR1", "notes": "first manual installment"}, who="a")
    expected_next = (date.fromisoformat(D3) + timedelta(days=7)).isoformat()
    check("weekly instalment advances by 7 days", status == 201 and data.get("nextInstalmentDate") == expected_next,
          f"status={status} {data}")
    check("units are recorded from the entered NAV", abs(float(data.get("unitsRecorded")) - 100) < 0.001)

    status, data = req("POST", f"/api/sips/{sip_id}/instalment", {
        "amount": 1000, "nav": 10, "date": D3, "reference": "TSTR1", "notes": "first manual installment"}, who="a")
    check("duplicate instalment is rejected", status == 409, f"status={status} {data}")

    status, data = req("POST", f"/api/sips/{sip_id}/instalment", {
        "amount": 1000, "nav": 20, "date": expected_next, "reference": "TSTR2", "notes": "second installment"}, who="a")
    # A future instalment is now rejected at the boundary instead of being
    # recorded into immutable history and hidden by the as-of calculation.
    check("future instalment is rejected", status == 400
          and "future" in str(data.get("error", "")).lower(), f"status={status} {data}")

    status, data = req("GET", f"/api/sips/{sip_id}/instalments", who="a")
    rows = data.get("instalments", [])
    check("history contains only the confirmed instalment", len(rows) == 1
          and any(r.get("reference") == "TSTR1" and "first" in (r.get("notes") or "") for r in rows),
          str(rows)[:250])

    status, data = req("GET", f"/api/sips/{sip_id}", who="a")
    sip = data.get("sip", {})
    # The rejected future instalment never became a BUY, so as-of today only
    # the first confirmed instalment contributes capital and units.
    check("investment and unit totals come from recorded instalments as of today",
          abs(float(sip.get("totalInvested")) - 1000) < 0.01
          and abs(float(sip.get("units")) - 100) < 0.001, str(sip)[:250])

    status, _ = req("PUT", "/api/prices", {
        "stock_id": mf_id, "price": 25, "valuation_date": TODAY}, who="a")
    check("manual asset price recorded for portfolio valuation", status in (200, 201), f"status={status}")
    status, data = req("GET", f"/api/sips/{sip_id}", who="a")
    sip = data.get("sip", {})
    check("manual asset price is never used as a SIP NAV",
          sip.get("valuationPending") is True and sip.get("currentValue") is None
          and sip.get("navSource") != "MANUAL", str(sip)[:300])
    check("confirmed SIP investment still excludes future instalments",
          abs(float(sip.get("totalInvested")) - 1000) < 0.01
          and abs(float(sip.get("units")) - 100) < 0.001
          and sip.get("actualInvested") == sip.get("totalInvested"), str(sip)[:300])

    status, data = req("POST", "/api/sips", {
        "portfolioId": pid, "stockId": mutual_fund_stock_id(),
        "schemeName": "TSTSIP3 official NAV " + STAMP, "amount": 500,
        "frequency": "MONTHLY", "startDate": TODAY}, who="a")
    official_id = (data.get("sip") or {}).get("sip_id")
    check("SIP can link to an AMFI scheme", status == 201 and bool(official_id), f"status={status}")
    status, data = req("GET", "/api/sips", who="a")
    off = next((s for s in data.get("sips", []) if s.get("sip_id") == official_id), None)
    check("official NAV is labelled AMFI with a real published date", bool(off
          and off.get("officialNav") and off.get("navDate")
          and off.get("navSource") == "AMFI"), str(off)[:250] if off else "missing")

    status, data = req("POST", "/api/stocks/custom", {
        "name": "TST3 Ending Fund " + STAMP, "symbol": "TST3ME" + STAMP,
        "exchange": "TEST MF", "category": "Mutual Fund", "sector": "Testing"}, who="a")
    ending_mf_id = (data.get("stock") or {}).get("stock_id")
    status, data = req("POST", "/api/sips", {
        "portfolioId": pid, "stockId": ending_mf_id, "schemeName": "TSTSIP3 ending " + STAMP,
        "amount": 500, "frequency": "MONTHLY", "startDate": D3,
        "endDate": (date.fromisoformat(D3) + timedelta(days=7)).isoformat()}, who="a")
    ending_id = (data.get("sip") or {}).get("sip_id")
    status, data = req("POST", f"/api/sips/{ending_id}/instalment", {
        "amount": 500, "nav": 10, "date": D3}, who="a")
    end_date = (date.fromisoformat(D3) + timedelta(days=7)).isoformat()
    check("next date is capped at end date and SIP completes", status == 201
          and data.get("nextInstalmentDate") == end_date
          and (data.get("sip") or {}).get("status") == "COMPLETED", f"status={status} {data}")

    status, data = req("PUT", f"/api/sips/{sip_id}/status", {"status": "PAUSED"}, who="a")
    check("SIP pause works", status == 200 and data.get("status") == "PAUSED")
    status, data = req("PUT", f"/api/sips/{sip_id}/status", {"status": "ACTIVE"}, who="a")
    check("SIP resume works", status == 200 and data.get("status") == "ACTIVE")
    status, data = req("PUT", f"/api/sips/{sip_id}/status", {"status": "STOPPED"}, who="a")
    check("SIP stop works", status == 200 and data.get("status") == "STOPPED")
    status, data = req("POST", f"/api/sips/{sip_id}/instalment", {"amount": 100, "nav": 10, "date": TODAY}, who="a")
    check("stopped SIP rejects new instalments", status == 400, f"status={status}")
    status, data = req("DELETE", f"/api/sips/{sip_id}", who="a")
    check("SIP with instalments cannot be deleted", status == 400, f"status={status}")

    if "b" in tokens:
        status, data = req("GET", "/api/sips", who="b")
        check("other investor cannot see SIPs", all(s.get("sip_id") not in (sip_id, official_id, ending_id)
              for s in data.get("sips", [])))
        check("other investor cannot read a SIP", req("GET", f"/api/sips/{sip_id}", who="b")[0] == 404)
        check("other investor cannot change status", req("PUT", f"/api/sips/{sip_id}/status",
              {"status": "ACTIVE"}, "b")[0] == 404)
        check("other investor cannot record instalment", req("POST", f"/api/sips/{sip_id}/instalment",
              {"amount": 1, "nav": 1}, "b")[0] == 404)
        check("other investor cannot delete SIP", req("DELETE", f"/api/sips/{sip_id}", who="b")[0] == 404)
        check("other investor sees no instalment history",
              req("GET", f"/api/sips/{sip_id}/instalments", who="b")[1].get("instalments") == [])

    status, data = req("DELETE", f"/api/sips/{official_id}", who="a")
    check("unused SIP can be deleted", status == 200, f"status={status}")


def test_goals():
    print("== investment goals ==")
    status, data = req("POST", "/api/goals", {
        "name": "TST3GOAL " + STAMP, "targetAmount": 10000, "currentAmount": 2500,
        "targetDate": (date.today() + timedelta(days=90)).isoformat(),
        "description": "TST emergency fund", "status": "ACTIVE"}, who="a")
    goal = data.get("goal", {})
    goal_id = goal.get("goal_id")
    check("goal created with target, date and description", status == 201 and bool(goal_id)
          and float(goal.get("progress")) == 25 and goal.get("targetDate")
          and goal.get("description") == "TST emergency fund", f"status={status} {data}")
    status, data = req("PUT", f"/api/goals/{goal_id}/saved", {"currentAmount": 7500}, who="a")
    check("saved amount updates quickly", status == 200 and float(data["goal"]["progress"]) == 75,
          f"status={status} {data}")
    status, data = req("PUT", f"/api/goals/{goal_id}/saved", {"currentAmount": -1}, who="a")
    check("negative saved amount rejected", status == 400, f"status={status}")
    status, data = req("PUT", f"/api/goals/{goal_id}", {
        "name": "TST3GOAL updated " + STAMP, "targetAmount": 20000, "currentAmount": 5000,
        "status": "ACTIVE"}, who="a")
    check("goal edit persists", status == 200 and data["goal"]["targetAmount"] == 20000
          and data["goal"]["name"].startswith("TST3GOAL"), f"status={status} {data}")
    status, data = req("POST", "/api/goals", {"name": "", "targetAmount": 100}, who="a")
    check("goal name is required", status == 400, f"status={status}")
    status, data = req("POST", "/api/goals", {"name": "TST3 negative", "targetAmount": -1}, who="a")
    check("positive target is required", status == 400, f"status={status}")
    if "b" in tokens:
        check("other investor cannot see goal", all(g.get("goal_id") != goal_id
              for g in req("GET", "/api/goals", who="b")[1].get("goals", [])))
        check("other investor cannot update saved amount", req("PUT", f"/api/goals/{goal_id}/saved",
              {"currentAmount": 1}, "b")[0] == 404)
        check("other investor cannot delete goal", req("DELETE", f"/api/goals/{goal_id}", who="b")[0] == 404)
    check("goal delete works", req("DELETE", f"/api/goals/{goal_id}", who="a")[0] == 200)


def test_dividends(pid, stock_id):
    print("== dividends with type, notes and filters ==")
    before = query("SELECT COUNT(*) AS n FROM dividend", fetchone=True)["n"]
    status, data = req("POST", "/api/dividends", {
        "portfolio_id": pid, "stock_id": stock_id, "dividend_type": "IDCW",
        "dividend_per_share": 2.5, "eligible_shares": 100,
        "payment_date": D2, "notes": "TST first payout"}, who="a")
    first = data.get("dividend", {})
    first_id = first.get("dividend_id")
    check("dividend with type and notes is recorded", status == 201 and bool(first_id)
          and first.get("dividendType") == "IDCW" and first.get("notes") == "TST first payout"
          and abs(float(first.get("dividendAmount")) - 250) < 0.01, f"status={status} {data}")
    status, data = req("POST", "/api/dividends", {
        "portfolio_id": pid, "stock_id": stock_id, "dividend_type": "FINAL",
        "dividend_per_share": 1, "eligible_shares": 50, "payment_date": D1}, who="a")
    second_id = (data.get("dividend") or {}).get("dividend_id")
    check("second dividend recorded", status == 201 and bool(second_id), f"status={status}")

    status, data = req("GET", f"/api/dividends?portfolio_id={pid}&type=IDCW", who="a")
    check("type filter works", status == 200 and [d["dividend_id"] for d in data["dividends"]] == [first_id],
          str(data)[:200])
    status, data = req("GET", f"/api/dividends?portfolio_id={pid}&dateFrom={D1}", who="a")
    check("date-from filter works", status == 200 and [d["dividend_id"] for d in data["dividends"]] == [second_id],
          str(data)[:200])
    status, data = req("GET", f"/api/dividends?portfolio_id={pid}&stock_id={stock_id}", who="a")
    check("asset filter works", status == 200 and {d["dividend_id"] for d in data["dividends"]}
          == {first_id, second_id})
    check("reversed date range rejected", req("GET", f"/api/dividends?portfolio_id={pid}&dateFrom={TODAY}&dateTo={D1}",
          who="a")[0] == 400)

    status, data = req("POST", "/api/dividends", {
        "portfolio_id": pid, "stock_id": stock_id, "dividend_type": "UNKNOWN",
        "dividend_per_share": 1, "eligible_shares": 1, "payment_date": D1}, who="a")
    check("invalid dividend type rejected", status == 400, f"status={status}")
    status, data = req("POST", "/api/dividends", {
        "portfolio_id": pid, "stock_id": stock_id, "dividend_per_share": 1,
        "eligible_shares": 1, "payment_date": "not-a-date"}, who="a")
    check("invalid payment date rejected", status == 400, f"status={status}")
    status, data = req("POST", "/api/dividends", {
        "portfolio_id": pid, "stock_id": stock_id, "dividend_per_share": -1,
        "eligible_shares": 1, "payment_date": D1}, who="a")
    check("negative per-unit amount rejected", status == 400, f"status={status}")

    status, data = req("PUT", f"/api/dividends/{first_id}", {
        "dividend_type": "INTERIM", "notes": "TST updated"}, who="a")
    check("dividend type and notes can be updated", status == 200
          and data["dividend"].get("dividendType") == "INTERIM"
          and data["dividend"].get("notes") == "TST updated", f"status={status} {data}")

    if "b" in tokens:
        check("other investor cannot list dividends", req("GET", f"/api/dividends?portfolio_id={pid}", who="b")[0] == 404)
        check("other investor cannot read dividend", req("GET", f"/api/dividends/{first_id}", who="b")[0] == 404)
        check("other investor cannot edit dividend", req("PUT", f"/api/dividends/{first_id}",
              {"notes": "hacked"}, "b")[0] == 404)
        check("other investor cannot delete dividend", req("DELETE", f"/api/dividends/{first_id}", who="b")[0] == 404)
    check("dividend delete works", req("DELETE", f"/api/dividends/{first_id}", who="a")[0] == 200)
    check("second dividend delete works", req("DELETE", f"/api/dividends/{second_id}", who="a")[0] == 200)
    after = query("SELECT COUNT(*) AS n FROM dividend", fetchone=True)["n"]
    check("existing dividend records are preserved", after == before, f"before={before} after={after}")


def test_valuation_regression():
    print("== Part 2 valuation regression ==")
    status, data = req("POST", "/api/portfolios", {"portfolio_name": "TST3VAL" + STAMP}, who="a")
    pid = (data.get("portfolio") or {}).get("portfolio_id")
    check("temporary valuation portfolio created", status == 201 and bool(pid), f"status={status}")
    status, data = req("POST", "/api/stocks/custom", {
        "name": "TST3 Val " + STAMP, "symbol": "TST3V" + STAMP,
        "exchange": "NSE", "category": "Equity"}, who="a")
    sid = (data.get("stock") or {}).get("stock_id")
    status, data = req("POST", "/api/transactions", {
        "portfolio_id": pid, "stock_id": sid, "transaction_type": "BUY",
        "quantity": 10, "price_per_share": 100, "brokerage": 0,
        "transaction_date": D2}, who="a")
    check("trade at recorded price accepted", status in (200, 201), f"status={status} {data}")
    status, data = req("GET", f"/api/valuation/portfolio/{pid}", who="a")
    check("missing manual price keeps valuation incomplete", status == 200
          and data.get("valuationComplete") is False and data.get("currentValuation") is None
          and data.get("assetsNeedingPrice") == 1, str(data)[:250])
    status, data = req("PUT", "/api/prices", {
        "stock_id": sid, "price": 120, "valuation_date": D1}, who="a")
    check("manual price recorded", status in (200, 201), f"status={status}")
    status, data = req("GET", f"/api/valuation/portfolio/{pid}", who="a")
    check("complete valuation uses manual price only", status == 200
          and data.get("valuationComplete") is True
          and abs(float(data.get("currentValuation")) - 1200) < 0.01, str(data)[:250])


def main():
    app_module.app.testing = True
    login("test3@example.com", "a")
    login("test2@example.com", "b")

    test_smtp_and_otp()
    test_mutual_funds()

    status, data = req("POST", "/api/portfolios", {"portfolio_name": "TST3P3" + STAMP}, who="a")
    pid = (data.get("portfolio") or {}).get("portfolio_id")
    check("Part 3 temporary portfolio created", status == 201 and bool(pid), f"status={status}")
    status, data = req("POST", "/api/stocks/custom", {
        "name": "TST3 SIP Fund " + STAMP, "symbol": "TST3MF" + STAMP,
        "exchange": "TEST MF", "category": "Mutual Fund", "sector": "Testing",
        "industry": "Test AMC"}, who="a")
    mf_id = (data.get("stock") or {}).get("stock_id")
    check("Part 3 test mutual fund created", status in (200, 201) and bool(mf_id), f"status={status}")

    test_sips(pid, mf_id)
    test_goals()
    test_dividends(pid, mf_id)
    test_valuation_regression()

    print(f"\nPart 3 checks: {PASS} passed, {FAIL} failed")
    if FAIL:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
