"""Regression tests for the simplified, automatic SIP workflow.

Run: python test_sip_simplification.py

The tests use the existing local database but create only TST* fixture rows.
AMFI network access is mocked, so no NAV is fabricated and no real request is
made. All temporary state, transactions, holdings and NAV cache rows are
removed on exit.
"""
import csv
import io
import sys
import time
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import amfi_nav_service as amfi  # noqa: E402
import routes.sip_routes as sip_routes  # noqa: E402
from amfi_nav_service import NavUnavailable  # noqa: E402
from app import app  # noqa: E402
from db import connect_raw, query  # noqa: E402

PASS, FAIL = 0, 0
STAMP = str(int(time.time()))[-8:]
TODAY = date.today()
TRIGGERS = [
    "trg_transaction_before_insert", "trg_transaction_after_insert",
    "trg_transaction_before_update", "trg_transaction_before_delete",
    "trg_manual_price_history_no_update", "trg_manual_price_history_no_delete",
]


def check(name, condition, extra=""):
    global PASS, FAIL
    if condition:
        PASS += 1
        print(f"  PASS  {name}")
    else:
        FAIL += 1
        print(f"  FAIL  {name} {extra}")


def shift_month(month, delta):
    year, number = (int(part) for part in month.split("-"))
    index = year * 12 + number - 1 + delta
    return f"{index // 12:04d}-{index % 12 + 1:02d}"


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self):
        import json
        return json.dumps(self.payload).encode("utf-8")


def amfi_payload(nav, nav_date):
    return {"data": [{"mfName": "TST AMC", "schemes": [{
        "schemeName": "TST Simplified Fund",
        "navs": [{
            "NAV_Name": "TST Simplified Fund - Direct Plan - Growth",
            "hNAV_Amt": str(nav),
            "hNAV_Date": f"{nav_date}T00:00:00.000Z",
            "Plan": "Direct Plan", "Option": "GROWTH Option", "SD_ID": "1",
        }],
    }]}]}


def clear_nav_cache(key):
    query("DELETE FROM nav_lookup_cache WHERE lookup_key=%s", (key,), commit=True)
    query("DELETE FROM nav_update_status WHERE lookup_key=%s", (key,), commit=True)


def test_schema_guard():
    print("== safe migration state ==")
    row = query("SELECT COUNT(*) AS n FROM schema_migration WHERE name=%s",
                ("sip_simplified_v1",), fetchone=True)
    check("simplified SIP migration is ledgered", bool(row and int(row["n"]) == 1), str(row))
    calc = query("SELECT COUNT(*) AS n FROM schema_migration WHERE name=%s",
                 ("sip_calculation_v1",), fetchone=True)
    check("SIP calculation migration is ledgered", bool(calc and int(calc["n"]) == 1), str(calc))
    payment_column = query("""SELECT column_name FROM information_schema.columns
                              WHERE table_schema=DATABASE()
                                AND table_name='sip_instalment_state'
                                AND column_name='payment_date'""", fetchone=True)
    check("actual payment date column exists", bool(payment_column), str(payment_column))
    for name in ("sip_instalment_state_before_sip_simplification_v1",
                 "transaction_before_sip_simplification_v1",
                 "sip_instalment_state_before_sip_calculation_v1"):
        backup = query("SELECT ddl FROM schema_change_backup WHERE name=%s", (name,), fetchone=True)
        check("exact pre-change DDL is backed up: " + name,
              bool(backup and "CREATE TABLE" in str(backup["ddl"])))
    info = query("""SELECT column_type FROM information_schema.columns
                    WHERE table_schema=DATABASE() AND table_name='transaction'
                      AND column_name='price_per_share'""", fetchone=True)
    column_type = next((value for key, value in info.items()
                        if key.lower() == "column_type"), None) if info else None
    check("trade price stores six decimals", str(column_type) == "decimal(14,6)", str(column_type))


def test_amfi_service():
    print("== official historical NAV lookup (mocked network) ==")
    row = {
        "amfi_code": f"TSTSIPNAV{STAMP}",
        "scheme_name": "TST Simplified Fund",
        "company_name": "TST AMC",
        "scheme_plan": "Direct Plan",
        "scheme_option": "Growth",
    }
    key = amfi.lookup_key(row)
    clear_nav_cache(key)
    original = amfi.urllib.request.urlopen

    def fake_urlopen(request, timeout=None):
        requested = parse_qs(urlparse(request.full_url).query).get("from_date", [None])[0]
        if requested == "2026-09-18":
            payload = amfi_payload("11.25", "2026-09-18")
        elif requested == "2026-02-27":
            payload = amfi_payload("12.50", "2026-02-27")
        else:
            payload = {"data": []}
        return FakeResponse(payload)

    try:
        amfi.urllib.request.urlopen = fake_urlopen
        exact = amfi.lookup_historical_nav(row, "2026-09-18")
        check("exact published NAV is used with real date",
              exact["nav"] == 11.25 and exact["navDate"] == "2026-09-18"
              and exact["isExactDate"] is True, str(exact))

        backtrack = amfi.lookup_historical_nav(row, "2026-03-01")
        check("non-business day uses last published NAV across month boundary",
              backtrack["nav"] == 12.5 and backtrack["navDate"] == "2026-02-27"
              and backtrack["requestedDate"] == "2026-03-01"
              and backtrack["applicableDate"] == "2026-02-27"
              and backtrack["isExactDate"] is False, str(backtrack))
        check("non-business-day message names the real NAV date",
              "not a business day" in backtrack["message"]
              and "2026-02-27" in backtrack["message"], backtrack["message"])

        try:
            amfi.lookup_historical_nav(row, "2026-07-15")
            check("unavailable NAV raises instead of inventing one", False)
        except NavUnavailable:
            check("unavailable NAV raises instead of inventing one", True)
        status = query("SELECT status FROM nav_update_status WHERE lookup_key=%s",
                       (key,), fetchone=True)
        check("unavailable lookup is recorded honestly",
              bool(status and status["status"] == "UNAVAILABLE"), str(status))

        try:
            amfi._best_match(row, amfi_payload("11.25", "2026-09-17"), "2026-09-18")
            check("NAV for a different date is rejected", False)
        except NavUnavailable:
            check("NAV for a different date is rejected", True)

        real_row = {
            "amfi_code": "153753",
            "scheme_name": "Kotak Active Momentum Fund",
            "scheme_plan": "Direct Plan",
            "scheme_option": "Growth Option",
        }
        real_payload = {"data": [{"mfName": "Kotak Mutual Fund", "schemes": [{
            "schemeName": "Kotak Active Momentum Fund",
            "navs": [
                {"NAV_Name": "Kotak Active Momentum Fund - Regular Plan - IDCW",
                 "hNAV_Amt": "9.999", "hNAV_Date": "2026-09-01T00:00:00.000Z",
                 "Plan": "Direct Plan", "Option": "Growth Option", "SD_ID": "153756"},
                {"NAV_Name": "Kotak Active Momentum Fund - Direct Plan - Growth option",
                 "hNAV_Amt": "11.192", "hNAV_Date": "2026-09-01T00:00:00.000Z",
                 "Plan": "Direct Plan", "Option": "Growth Option", "SD_ID": "153753"},
            ],
        }]}]}
        exact_code = amfi._best_match(real_row, real_payload, "2026-09-01")
        check("exact AMFI scheme code wins over misleading plan labels",
              exact_code["nav"] == 11.192 and exact_code["sdId"] == "153753",
              str(exact_code))
    finally:
        amfi.urllib.request.urlopen = original
        clear_nav_cache(key)


def cleanup_sip_fixtures(sip_ids, stock_id, portfolio_id):
    conn = connect_raw()
    cur = conn.cursor()
    saved = {}
    for name in TRIGGERS:
        cur.execute("SHOW CREATE TRIGGER " + name)
        found = cur.fetchone()
        if found:
            saved[name] = found[2]
            cur.execute("DROP TRIGGER " + name)
    try:
        if sip_ids:
            marks = ",".join(["%s"] * len(sip_ids))
            cur.execute(f"DELETE FROM sip_instalment_state WHERE sip_id IN ({marks})", sip_ids)
            cur.execute(f"DELETE FROM transaction WHERE sip_id IN ({marks})", sip_ids)
            cur.execute(f"DELETE FROM sip WHERE sip_id IN ({marks})", sip_ids)
        if stock_id:
            cur.execute("DELETE FROM holding WHERE stock_id=%s", (stock_id,))
            for table in ("transaction_deletion_audit", "manual_price_history",
                          "manual_price", "stock_price_history", "watchlist"):
                cur.execute(f"DELETE FROM {table} WHERE stock_id=%s", (stock_id,))
            cur.execute("DELETE FROM stock WHERE stock_id=%s", (stock_id,))
        if portfolio_id:
            cur.execute("DELETE FROM portfolio WHERE portfolio_id=%s", (portfolio_id,))
        cur.execute("DELETE FROM nav_lookup_cache WHERE lookup_key LIKE %s", ("code:TSTSIM%",))
        cur.execute("DELETE FROM nav_update_status WHERE lookup_key LIKE %s", ("code:TSTSIM%",))
        conn.commit()
    finally:
        for name, ddl in saved.items():
            cur.execute(ddl)
        conn.commit()
        cur.close()
        conn.close()


def test_sip_workflow():
    print("== simplified SIP lifecycle (mocked official NAV) ==")
    client = app.test_client()
    login = client.post("/api/auth/login",
                        json={"email": "test3@example.com", "password": "password123"})
    check("investor sign-in", login.status_code == 200, str(login.get_json())[:160])
    token = login.get_json().get("token") or login.get_json().get("access_token")
    headers = {"Authorization": f"Bearer {token}"}

    portfolio = client.post("/api/portfolios", headers=headers,
                            json={"portfolio_name": f"TSTSIPSim{STAMP}"})
    portfolio_id = (portfolio.get_json() or {}).get("portfolio", {}).get("portfolio_id")
    asset = client.post("/api/stocks/custom", headers=headers, json={
        "name": f"TST Simplified SIP Fund {STAMP}", "symbol": f"TSTSIFS{STAMP}",
        "exchange": "TEST MF", "category": "Mutual Fund", "sector": "Testing",
        "industry": "TST AMC",
    })
    stock_id = (asset.get_json() or {}).get("stock", {}).get("stock_id")
    check("temporary mutual fund ready", bool(portfolio_id and stock_id),
          f"portfolio={portfolio_id} stock={stock_id}")

    first_month = shift_month(TODAY.strftime("%Y-%m"), -2)
    second_month = shift_month(TODAY.strftime("%Y-%m"), -1)
    current_month = TODAY.strftime("%Y-%m")
    sip_ids = []
    original_lookup = sip_routes._lookup_official_nav
    original_latest = sip_routes._latest_official_nav
    original_validate = sip_routes.validate_new_trade

    def result(nav, nav_date, message=None):
        return {
            "nav": nav, "navDate": nav_date, "navName": "TST Simplified Fund",
            "plan": "Direct Plan", "option": "Growth", "sdId": "1", "source": "AMFI",
            "requestedDate": f"{first_month}-01", "applicableDate": nav_date,
            "isExactDate": nav_date == f"{first_month}-01",
            "message": message or "Official AMFI NAV published for this date",
            "lookupKey": f"code:TSTSIM{STAMP}",
        }

    def success_lookup(_sip, _valuation_date, allow_prior_date=True):
        return result(10.0, f"{first_month}-01")

    def unavailable_lookup(*_args, **_kwargs):
        raise NavUnavailable("No official NAV was published for this date")

    try:
        created = client.post("/api/sips", headers=headers, json={
            "portfolioId": portfolio_id, "stockId": stock_id,
            "schemeCode": f"TSTSIM{STAMP}",
            "schemeName": f"TST Simplified SIP {STAMP}",
            "amount": 1000, "frequency": "MONTHLY", "startMonth": first_month,
        })
        sip = created.get_json().get("sip") or {}
        sip_id = sip.get("sip_id")
        if sip_id:
            sip_ids.append(sip_id)
        check("SIP created with only scheme, amount, month and monthly frequency",
              created.status_code == 201 and bool(sip_id)
              and sip.get("frequency") == "MONTHLY"
              and str(sip.get("start_date"))[:7] == first_month, str(created.get_json())[:300])
        check("no instalment is assumed paid at creation",
              sip.get("amountPaid") == 0 and sip.get("units") == 0, str(sip)[:300])

        timeline = client.get(f"/api/sips/{sip_id}/timeline", headers=headers).get_json()["timeline"]
        by_month = {row["month"]: row for row in timeline["months"]}
        check("months are generated automatically from start month",
              first_month in by_month and second_month in by_month and current_month in by_month,
              str(list(by_month)[:5]))
        check("elapsed months stay unpaid and future months are upcoming",
              by_month[first_month]["status"] == "UNPAID"
              and by_month[second_month]["status"] == "UNPAID"
              and all(row["status"] == "UPCOMING" for month, row in by_month.items()
                      if month > current_month), str(timeline["months"][:3]))
        required_columns = {"month", "amount", "nav", "navDate", "units",
                            "paymentStatus", "currentValue"}
        check("timeline exposes the required month, NAV, units and value fields",
              all(required_columns.issubset(row) for row in timeline["months"]))

        # Preview is read-only and must never promise manual entry.
        sip_routes._lookup_official_nav = unavailable_lookup
        preview = client.get(f"/api/sips/{sip_id}/nav?month={first_month}", headers=headers)
        check("NAV preview reports unavailable without offering manual entry",
              preview.status_code == 422 and preview.get_json().get("pendingNav") is True
              and preview.get_json().get("manualEntryRequired") is False,
              str(preview.get_json())[:250])

        pending = client.post(f"/api/sips/{sip_id}/timeline/{first_month}", headers=headers,
                              json={"action": "CONFIRM_PAYMENT", "amount": 1000})
        pending_row = next(row for row in pending.get_json()["timeline"]["months"]
                           if row["month"] == first_month)
        check("payment with no official NAV stays Pending with no units",
              pending.status_code == 202 and pending.get_json().get("pendingNav") is True
              and pending_row["status"] == "PENDING"
              and pending_row["navStatus"] == "PENDING_NAV"
              and pending_row["nav"] is None and pending_row["units"] == 0
              and not pending_row["transactionIds"], str(pending.get_json())[:350])

        sip_routes._lookup_official_nav = success_lookup
        paid = client.post(f"/api/sips/{sip_id}/timeline/{first_month}", headers=headers,
                           json={"action": "RETRY_NAV", "amount": 1000,
                                 "nav": 999, "navDate": TODAY.isoformat()})
        paid_row = next(row for row in paid.get_json()["timeline"]["months"]
                        if row["month"] == first_month)
        check("official NAV is fetched automatically and manual NAV fields are ignored",
              paid.status_code == 201 and paid_row["status"] == "PAID"
              and paid_row["nav"] == 10 and paid_row["navDate"] == f"{first_month}-01"
              and paid_row["navSource"] == "AMFI", str(paid.get_json())[:350])
        check("units are amount divided by the applicable NAV",
              abs(float(paid_row["units"]) - 100) < 0.0001, str(paid_row))
        check("one explicit confirmation creates exactly one BUY",
              len(paid_row["transactionIds"]) == 1, str(paid_row["transactionIds"]))

        duplicate = client.post(f"/api/sips/{sip_id}/timeline/{first_month}", headers=headers,
                                json={"action": "CONFIRM_PAYMENT", "amount": 1000})
        check("a second confirmation for the same month is rejected",
              duplicate.status_code == 409 and duplicate.get_json().get("duplicate") is True,
              str(duplicate.get_json())[:200])

        sip_routes.validate_new_trade = lambda *_args, **_kwargs: ("simulated ledger rejection", None)
        failed = client.post(f"/api/sips/{sip_id}/timeline/{second_month}", headers=headers,
                             json={"action": "CONFIRM_PAYMENT", "amount": 1000})
        failed_row = next(row for row in failed.get_json()["timeline"]["months"]
                          if row["month"] == second_month)
        check("failed recording is explicit and creates no BUY",
              failed.status_code == 422 and failed_row["status"] == "FAILED"
              and failed_row["navStatus"] == "FAILED_NAV"
              and not failed_row["transactionIds"], str(failed.get_json())[:350])
        sip_routes.validate_new_trade = original_validate

        skipped = client.post(f"/api/sips/{sip_id}/timeline/{current_month}", headers=headers,
                              json={"action": "MARK_SKIPPED"})
        skipped_row = next(row for row in skipped.get_json()["timeline"]["months"]
                           if row["month"] == current_month)
        check("skipped month is explicit and creates no BUY",
              skipped.status_code == 200 and skipped_row["status"] == "SKIPPED"
              and skipped_row.get("canSkip") is True
              and not skipped_row["transactionIds"], str(skipped_row))

        second = client.post("/api/sips", headers=headers, json={
            "portfolioId": portfolio_id, "stockId": stock_id,
            "schemeCode": f"TSTSIMNB{STAMP}",
            "schemeName": f"TST Non-business SIP {STAMP}",
            "amount": 500, "frequency": "MONTHLY", "startMonth": first_month,
        })
        second_id = (second.get_json().get("sip") or {}).get("sip_id")
        if second_id:
            sip_ids.append(second_id)

        def prior_lookup(_sip, _valuation_date, allow_prior_date=True):
            return result(20.0, "2026-02-27",
                          "2026-09-01 was not a business day; using the official AMFI NAV published on 2026-02-27")

        sip_routes._lookup_official_nav = prior_lookup
        non_business = client.post(f"/api/sips/{second_id}/timeline/{first_month}", headers=headers,
                                   json={"action": "CONFIRM_PAYMENT", "amount": 500})
        nb_row = next(row for row in non_business.get_json()["timeline"]["months"]
                      if row["month"] == first_month)
        check("non-business-day confirmation stores the actual NAV date",
              non_business.status_code == 201 and nb_row["nav"] == 20
              and nb_row["navDate"] == "2026-02-27", str(nb_row))

        # Current valuation must use the latest official NAV, not the purchase NAV.
        sip_routes._latest_official_nav = lambda _sip, _as_of=None: (12.5, "2026-11-27", "AMFI")
        detail = client.get(f"/api/sips/{sip_id}", headers=headers).get_json()["sip"]
        check("valuation uses latest official NAV and date",
              detail["latestNav"] == 12.5 and detail["navDate"] == "2026-11-27"
              and detail["navSource"] == "AMFI", str(detail)[:400])
        check("current value and return use paid units only",
              abs(float(detail["currentValue"]) - 1250) < 0.01
              and abs(float(detail["returns"]) - 250) < 0.01
              and abs(float(detail["returnPercentage"]) - 25) < 0.01, str(detail)[:400])
        check("pending, skipped and failed months are not counted as invested",
              abs(float(detail["amountPaid"]) - 1000) < 0.01
              and detail["skippedInstallments"] == 1
              and detail["failedInstallments"] == 1
              and detail["pendingInstallments"] == 0, str(detail)[:400])
        check("next instalment date and SIP status are exposed",
              bool(detail.get("nextInstalmentDate")) and detail.get("sipStatus") == "ACTIVE",
              str(detail)[:250])

        unskipped = client.post(f"/api/sips/{sip_id}/timeline/{current_month}", headers=headers,
                                json={"action": "MARK_UNPAID"})
        unskipped_row = next(row for row in unskipped.get_json()["timeline"]["months"]
                             if row["month"] == current_month)
        check("skipped month can return to unpaid without a BUY",
              unskipped.status_code == 200 and unskipped_row["status"] == "UNPAID"
              and not unskipped_row["transactionIds"], str(unskipped_row))

        # Correction uses official NAV, appends a reversal and keeps history.
        sip_routes._lookup_official_nav = lambda _sip, _d, allow_prior_date=True: result(
            12.5, f"{first_month}-01")
        corrected = client.post(f"/api/sips/{sip_id}/timeline/{first_month}/correct",
                                headers=headers, json={"amount": 1200,
                                                       "notes": "Corrected amount"})
        corrected_row = next(row for row in corrected.get_json()["timeline"]["months"]
                             if row["month"] == first_month)
        check("correction uses official NAV and recalculates units",
              corrected.status_code == 200 and corrected.get_json().get("corrected") is True
              and abs(float(corrected_row["units"]) - 96) < 0.0001
              and bool(corrected_row.get("correctedAt")), str(corrected.get_json())[:400])
        check("correction appends reversal and replacement without deleting history",
              bool(corrected.get_json().get("reversalTransactionId"))
              and bool(corrected.get_json().get("replacementTransactionId"))
              and len(corrected_row["transactionIds"]) == 3,
              str(corrected_row["transactionIds"]))

        summary_export = client.get("/api/export/sips", headers=headers)
        summary_rows = list(csv.DictReader(io.StringIO(
            summary_export.get_data(as_text=True).lstrip("\ufeff"))))
        summary = next((row for row in summary_rows
                        if str(row.get("SIP ID")) == str(sip_id)), None)
        check("SIP export is signed and counts confirmed months once",
              bool(summary) and abs(float(summary["Amount paid (INR)"].replace(",", "")) - 1200) < 0.01
              and abs(float(summary["Net units"]) - 96) < 0.0001
              and int(summary["Confirmed instalments"]) == 1, str(summary))

        history_export = client.get("/api/export/sip-instalments", headers=headers)
        history_rows = list(csv.DictReader(io.StringIO(
            history_export.get_data(as_text=True).lstrip("\ufeff"))))
        matching = [row for row in history_rows
                    if f"SIP-{sip_id}-" in (row.get("Reference") or "")
                    or f"SIP-CORR-{sip_id}-" in (row.get("Reference") or "")]
        signed_units = sum(float(row["Signed units"]) for row in matching)
        signed_amount = sum(float(row["Signed amount (INR)"].replace(",", ""))
                            for row in matching)
        check(" instalment export nets out the correction reversal",
              len(matching) == 3 and abs(signed_units - 96) < 0.0001
              and abs(signed_amount - 1200) < 0.01
              and any(row["Type"] == "SELL" and float(row["Signed units"]) < 0
                      for row in matching), str(matching))

        ledger_rows = query("SELECT COUNT(*) AS n FROM transaction WHERE sip_id=%s",
                            (sip_id,), fetchone=True)
        check("SIP months are not double-counted as separate transactions",
              int(ledger_rows["n"]) == 3, str(ledger_rows))
    finally:
        sip_routes._lookup_official_nav = original_lookup
        sip_routes._latest_official_nav = original_latest
        sip_routes.validate_new_trade = original_validate
        cleanup_sip_fixtures(sip_ids, stock_id, portfolio_id)


def test_sip_calculation_requirements():
    """Database-backed checks for the explicit expected-vs-actual examples."""
    print("== SIP calculation requirements (database-backed, mocked official NAV) ==")
    global STAMP
    stamp = f"C{STAMP}"
    client = app.test_client()
    login = client.post("/api/auth/login",
                        json={"email": "test3@example.com", "password": "password123"})
    token = login.get_json().get("token") or login.get_json().get("access_token")
    headers = {"Authorization": f"Bearer {token}"}
    check("calculation test investor sign-in", login.status_code == 200,
          str(login.get_json())[:160])

    portfolio = client.post("/api/portfolios", headers=headers,
                            json={"portfolio_name": f"TSTSIPCalc{stamp}"})
    portfolio_id = (portfolio.get_json() or {}).get("portfolio", {}).get("portfolio_id")
    asset = client.post("/api/stocks/custom", headers=headers, json={
        "name": f"TST Calculation Fund {stamp}", "symbol": f"TSTCALC{stamp}",
        "exchange": "TEST MF", "category": "Mutual Fund", "sector": "Testing",
        "industry": "TST AMC",
    })
    stock_id = (asset.get_json() or {}).get("stock", {}).get("stock_id")
    check("calculation fixtures ready", bool(portfolio_id and stock_id),
          f"portfolio={portfolio_id} stock={stock_id}")

    original_lookup = sip_routes._lookup_official_nav
    original_latest = sip_routes._latest_official_nav
    sip_ids = []

    def official_lookup(_sip, valuation_date, allow_prior_date=True):
        nav_date = str(valuation_date)[:10]
        return {
            "nav": 10.0, "navDate": nav_date, "source": "AMFI",
            "navName": "TST Calculation Fund", "plan": "Direct Plan",
            "option": "Growth", "sdId": "1", "requestedDate": nav_date,
            "applicableDate": nav_date, "isExactDate": True,
            "message": "Official AMFI NAV published for this date",
        }

    def unavailable_lookup(*_args, **_kwargs):
        raise NavUnavailable("No official NAV was published for this date")

    def latest_nav(_sip, as_of=None):
        if as_of is not None and as_of < date(2026, 7, 1):
            return 11.0, "2026-06-30", "AMFI"
        return 12.5, "2026-11-27", "AMFI"

    try:
        sip_routes._lookup_official_nav = official_lookup
        sip_routes._latest_official_nav = latest_nav

        def create_sip(label, start_date, end_date=None, amount=1000):
            payload = {
                "portfolioId": portfolio_id, "stockId": stock_id,
                "schemeCode": f"TSTSIM{label}{stamp}",
                "schemeName": f"TST Calculation SIP {label} {stamp}",
                "amount": amount, "frequency": "MONTHLY", "startDate": start_date,
            }
            if end_date:
                payload["endDate"] = end_date
            created = client.post("/api/sips", headers=headers, json=payload)
            sip_id = (created.get_json() or {}).get("sip", {}).get("sip_id")
            if sip_id:
                sip_ids.append(sip_id)
            check(f"SIP {label} created", created.status_code == 201 and bool(sip_id),
                  str(created.get_json())[:250])
            return sip_id

        # January–November at ₹1,000 with a mid-month configured date.
        main_id = create_sip("M", "2026-01-15")
        first = client.get(f"/api/sips/{main_id}/timeline", headers=headers).get_json()["timeline"]
        second = client.get(f"/api/sips/{main_id}/timeline", headers=headers).get_json()["timeline"]
        months = [row["month"] for row in first["months"]]
        check("Jan–Nov 2026 produces exactly 11 scheduled months",
              months == [f"2026-{number:02d}" for number in range(1, 12)], str(months))
        check("expected investment is scheduled months × monthly amount",
              first["scheduledInstallments"] == 11
              and first["expectedInvestment"] == 11000.0, str(first["summary"]))
        check("mid-month start follows the configured SIP date",
              first["months"][0]["date"] == "2026-01-15"
              and first["months"][1]["date"] == "2026-02-15", str(first["months"][:2]))
        check("repeated timeline reads never duplicate months",
              months == [row["month"] for row in second["months"]]
              and len(months) == len(set(months)), str(months))
        state_rows = query("SELECT COUNT(*) AS n FROM sip_instalment_state WHERE sip_id=%s",
                           (main_id,), fetchone=True)
        check("no hidden payment rows are generated on read",
              int(state_rows["n"]) == 0, str(state_rows))

        for number in range(1, 9):
            month = f"2026-{number:02d}"
            payload = {"action": "CONFIRM_PAYMENT", "amount": 1000}
            if number == 1:
                payload["paymentDate"] = "2026-01-16"
            confirmed = client.post(f"/api/sips/{main_id}/timeline/{month}",
                                    headers=headers, json=payload)
            check(f"{month} payment confirmed with official NAV",
                  confirmed.status_code == 201, str(confirmed.get_json())[:220])

        jan_state = query("""SELECT payment_date, amount, status FROM sip_instalment_state
                             WHERE sip_id=%s AND month='2026-01'""", (main_id,), fetchone=True)
        check("actual payment date and amount are recorded",
              str(jan_state.get("payment_date"))[:10] == "2026-01-16"
              and float(jan_state["amount"]) == 1000.0
              and jan_state["status"] == "PAID", str(jan_state))

        duplicate = client.post(f"/api/sips/{main_id}/timeline/2026-01",
                                headers=headers, json={"action": "CONFIRM_PAYMENT", "amount": 1000})
        check("duplicate confirmation is rejected",
              duplicate.status_code == 409 and duplicate.get_json().get("duplicate") is True,
              str(duplicate.get_json())[:180])

        skipped = client.post(f"/api/sips/{main_id}/timeline/2026-09",
                              headers=headers, json={"action": "MARK_SKIPPED"})
        check("September is explicitly skipped", skipped.status_code == 200,
              str(skipped.get_json())[:180])

        detail = client.get(f"/api/sips/{main_id}", headers=headers).get_json()["sip"]
        check("8 of 11 paid months produce ₹8,000 actual invested",
              detail["scheduledInstallments"] == 11
              and detail["paidInstallments"] == 8
              and detail["actualInvested"] == 8000.0, str(detail["summary"]))
        check("one skipped month keeps expected, paid and pending distinct",
              detail["expectedInvestment"] == 11000.0
              and detail["actualInvested"] == 8000.0
              and detail["pendingAmount"] == 3000.0
              and detail["skippedInstallments"] == 1
              and detail["skippedAmount"] == 1000.0, str(detail["summary"]))
        check("paid months create NAV-derived units and a latest-NAV value",
              abs(float(detail["totalUnits"]) - 800) < 0.0001
              and abs(float(detail["currentValue"]) - 10000) < 0.01
              and abs(float(detail["profitLoss"]) - 2000) < 0.01, str(detail["summary"]))
        check("valuation uses the real NAV date and source",
              detail["latestNav"] == 12.5 and detail["latestNavDate"] == "2026-11-27"
              and detail["navSource"] == "AMFI", str(detail["summary"]))

        # A historical view must not see later months or later NAVs.
        historical = client.get(f"/api/sips/{main_id}?asOfDate=2026-06-30",
                                headers=headers).get_json()["sip"]
        historical_timeline = client.get(
            f"/api/sips/{main_id}/timeline?asOfDate=2026-06-30",
            headers=headers).get_json()["timeline"]
        historical_months = [row["month"] for row in historical_timeline["months"]]
        check("historical valuation excludes future installments",
              historical_months == [f"2026-{number:02d}" for number in range(1, 7)]
              and historical["scheduledInstallments"] == 6
              and historical["paidInstallments"] == 6
              and historical["actualInvested"] == 6000.0,
              str(historical["summary"]))
        check("historical valuation excludes future NAVs",
              historical["latestNav"] == 11.0
              and historical["latestNavDate"] == "2026-06-30"
              and abs(float(historical["currentValue"]) - 6600) < 0.01,
              str(historical["summary"]))

        invalid_as_of = client.get("/api/sips?asOfDate=not-a-date", headers=headers)
        future_as_of = client.get(
            f"/api/sips?asOfDate={(date.today() + timedelta(days=1)).isoformat()}",
            headers=headers)
        check("invalid as-of date is rejected",
              invalid_as_of.status_code == 400
              and "as-of" in str(invalid_as_of.get_json()).lower(),
              str(invalid_as_of.get_json())[:180])
        check("future as-of date is rejected",
              future_as_of.status_code == 400
              and "future" in str(future_as_of.get_json()).lower(),
              str(future_as_of.get_json())[:180])

        # Missing official NAV must leave a month pending with no trade or units.
        no_nav_id = create_sip("N", "2026-01-01")
        sip_routes._lookup_official_nav = unavailable_lookup
        pending = client.post(f"/api/sips/{no_nav_id}/timeline/2026-01",
                              headers=headers, json={"action": "CONFIRM_PAYMENT", "amount": 1000})
        no_nav_detail = client.get(f"/api/sips/{no_nav_id}", headers=headers).get_json()["sip"]
        no_nav_txs = query("SELECT COUNT(*) AS n FROM transaction WHERE sip_id=%s",
                           (no_nav_id,), fetchone=True)
        check("missing NAV creates no units or returns",
              pending.status_code == 202
              and no_nav_detail["totalUnits"] == 0
              and no_nav_detail["currentValue"] is None
              and no_nav_detail["profitLoss"] is None
              and no_nav_detail["returnPercentage"] is None
              and int(no_nav_txs["n"]) == 0, str(no_nav_detail["summary"]))
        check("missing NAV month stays pending with no fabricated trade",
              no_nav_detail["paidInstallments"] == 0
              and no_nav_detail["pendingInstallments"] == 1, str(no_nav_detail["summary"]))
        sip_routes._lookup_official_nav = official_lookup

        # An earlier end date stops the automatic schedule.
        end_id = create_sip("E", "2026-01-01", "2026-04-30")
        end_timeline = client.get(f"/api/sips/{end_id}/timeline", headers=headers).get_json()["timeline"]
        check("end date is respected by the automatic schedule",
              [row["month"] for row in end_timeline["months"]]
              == ["2026-01", "2026-02", "2026-03", "2026-04"]
              and end_timeline["scheduledInstallments"] == 4,
              str([row["month"] for row in end_timeline["months"]]))
        outside = client.post(f"/api/sips/{end_id}/timeline/2026-05",
                              headers=headers, json={"action": "MARK_SKIPPED"})
        check("a month after the end date cannot be generated",
              outside.status_code == 400, str(outside.get_json())[:180])

        # Explicit planned term vs elapsed schedule (the calculator UI shows both).
        plan_a_id = create_sip("A", "2026-03-01", "2027-02-28", 100)
        plan_a = client.get(f"/api/sips/{plan_a_id}", headers=headers).get_json()["sip"]
        check("Mar 2026-Feb 2027 plans 12 installments and Rs 1,200",
              plan_a["plannedInstallments"] == 12
              and plan_a["plannedInvestment"] == 1200.0
              and plan_a["scheduledInstallments"] == 9
              and plan_a["expectedInvestment"] == 900.0,
              str(plan_a["summary"]))
        plan_b_id = create_sip("B", "2026-03-01", "2027-03-31", 100)
        plan_b = client.get(f"/api/sips/{plan_b_id}", headers=headers).get_json()["sip"]
        check("Mar 2026-Mar 2027 plans 13 installments and Rs 1,300",
              plan_b["plannedInstallments"] == 13
              and plan_b["plannedInvestment"] == 1300.0
              and plan_b["scheduledInstallments"] == 9,
              str(plan_b["summary"]))
        open_id = create_sip("O", "2026-03-15", None, 100)
        open_sip = client.get(f"/api/sips/{open_id}", headers=headers).get_json()["sip"]
        check("open-ended SIP never plans or schedules future installments",
              open_sip["plannedInstallments"] == open_sip["scheduledInstallments"] == 9
              and open_sip["plannedInvestment"] == open_sip["expectedInvestment"] == 900.0,
              str(open_sip["summary"]))

        # A correction must replace units and amounts without double counting.
        corrected = client.post(f"/api/sips/{main_id}/timeline/2026-01/correct",
                                headers=headers, json={"amount": 1200,
                                                       "notes": "Database calculation check"})
        corrected_detail = client.get(f"/api/sips/{main_id}", headers=headers).get_json()["sip"]
        signed = query("""SELECT COALESCE(SUM(CASE WHEN transaction_type='BUY'
                                THEN quantity*price_per_share
                                ELSE -quantity*price_per_share END),0) AS amount
                          FROM transaction WHERE sip_id=%s""", (main_id,), fetchone=True)
        check("corrected instalment recalculates totals and units",
              corrected.status_code == 200
              and abs(float(corrected_detail["actualInvested"]) - 8200) < 0.01
              and abs(float(corrected_detail["totalUnits"]) - 820) < 0.0001
              and abs(float(corrected_detail["currentValue"]) - 10250) < 0.01
              and abs(float(signed["amount"]) - 8200) < 0.01,
              str(corrected_detail["summary"]))
    finally:
        sip_routes._lookup_official_nav = original_lookup
        sip_routes._latest_official_nav = original_latest
        cleanup_sip_fixtures(sip_ids, stock_id, portfolio_id)


def main():
    app.testing = True
    test_schema_guard()
    test_amfi_service()
    test_sip_workflow()
    test_sip_calculation_requirements()
    print(f"\nSIP simplification checks: {PASS} passed, {FAIL} failed")
    if FAIL:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
