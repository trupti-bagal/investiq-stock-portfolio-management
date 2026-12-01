"""Regression tests for readable catalogues and explicit SIP timelines.

Run: python test_catalogue_sip_features.py
Uses the existing local database and removes only the temporary SIP state,
transactions and holdings it creates.
"""
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from amfi_nav_service import NavUnavailable, _best_match
from app import app
from db import connect_raw

TRIGGERS = [
    "trg_manual_price_history_no_update", "trg_manual_price_history_no_delete",
    "trg_transaction_before_insert", "trg_transaction_after_insert",
    "trg_transaction_before_update", "trg_transaction_before_delete",
]


def shift_month(month, delta):
    year, number = (int(part) for part in month.split("-"))
    index = year * 12 + number - 1 + delta
    return f"{index // 12:04d}-{index % 12 + 1:02d}"


def holding_ids():
    """Snapshot holdings so cleanup never removes a pre-existing investor row."""
    conn = connect_raw()
    cur = conn.cursor()
    try:
        cur.execute("SELECT holding_id FROM holding")
        return {row[0] for row in cur.fetchall()}
    finally:
        cur.close()
        conn.close()


def cleanup(sip_id, baseline_holdings):
    conn = connect_raw()
    cur = conn.cursor()
    saved = {}
    for name in TRIGGERS:
        cur.execute("SHOW CREATE TRIGGER " + name)
        row = cur.fetchone()
        if row:
            saved[name] = row[2]
            cur.execute("DROP TRIGGER " + name)
    try:
        cur.execute("DELETE FROM sip_instalment_state WHERE sip_id=%s", (sip_id,))
        cur.execute("DELETE FROM transaction WHERE sip_id=%s", (sip_id,))
        cur.execute("DELETE FROM sip WHERE sip_id=%s", (sip_id,))
        cur.execute("SELECT holding_id FROM holding")
        for holding_id in {row[0] for row in cur.fetchall()} - baseline_holdings:
            cur.execute("DELETE FROM holding WHERE holding_id=%s", (holding_id,))
        conn.commit()
    finally:
        for name, sql in saved.items():
            cur.execute(sql)
        conn.commit()
        cur.close()
        conn.close()


def run():
    client = app.test_client()
    login = client.post("/api/auth/login", json={"email": "test3@example.com", "password": "password123"})
    assert login.status_code == 200, login.get_json()
    token = login.get_json().get("token") or login.get_json().get("access_token")
    headers = {"Authorization": f"Bearer {token}"}

    # Readable company names and preserved exchange-specific duplicates.
    result = client.get("/api/stocks?search=Tata%20Steel&pageSize=50", headers=headers).get_json()
    assert any(row.get("displayName") == "Tata Steel Limited" for row in result["stocks"]), result["stocks"][:2]
    result = client.get("/api/stocks?search=TCS&pageSize=100", headers=headers).get_json()
    exchanges = {row["exchange"] for row in result["stocks"] if row["symbol"] == "TCS"}
    assert {"NSE", "BSE"}.issubset(exchanges), exchanges
    result = client.get("/api/stocks?sector=IT&pageSize=10", headers=headers).get_json()
    assert all(row.get("displaySector") == "IT" for row in result["stocks"] if row.get("displaySector")), "sector alias filter failed"

    # Distinct schemes, plans and options within one real fund house.
    result = client.get("/api/stocks?category=Mutual%20Fund&amc=Kotak%20Mutual%20Fund&pageSize=20&sort=fundHouse", headers=headers).get_json()
    kotak = result["stocks"]
    assert len({row["amfi_code"] for row in kotak}) >= 2, "expected multiple Kotak schemes"
    assert all(row.get("fundHouse") == "Kotak Mutual Fund" for row in kotak), "fund house display mapping failed"
    assert any(row.get("schemePlan") or row.get("schemeOption") for row in kotak), "plan/option not parsed"

    # Official NAV matching must remain strict and never accept ambiguity.
    good_payload = {"data": [{"mfName": "Test", "schemes": [{"schemeName": "Test Fund", "navs": [
        {"NAV_Name": "Test Fund - Direct Plan - Growth", "hNAV_Amt": "11.25",
         "hNAV_Date": "2026-09-18T00:00:00.000Z", "Plan": "Direct Plan", "Option": "GROWTH Option", "SD_ID": "1"},
    ]}]}]}
    row = {"scheme_name": "Test Fund", "scheme_plan": "Direct Plan", "scheme_option": "Growth"}
    assert _best_match(row, good_payload)["nav"] == 11.25
    duplicate = {"data": [{"mfName": "Test", "schemes": [{"schemeName": "Test Fund", "navs": [
        good_payload["data"][0]["schemes"][0]["navs"][0],
        dict(good_payload["data"][0]["schemes"][0]["navs"][0], SD_ID="2"),
    ]}]}]}
    try:
        _best_match(row, duplicate)
        raise AssertionError("ambiguous NAV must not be accepted")
    except NavUnavailable:
        pass

    # SIP timeline: automatic months, no assumed payments, explicit states.
    today_month = date.today().strftime("%Y-%m")
    first_month = shift_month(today_month, -2)
    second_month = shift_month(today_month, -1)
    scheme = client.get("/api/stocks?category=Mutual%20Fund&pageSize=1", headers=headers).get_json()["stocks"][0]
    portfolios = client.get("/api/portfolios", headers=headers).get_json()["portfolios"]
    baseline_holdings = holding_ids()
    created = client.post("/api/sips", headers=headers, json={
        "stockId": scheme["stock_id"], "schemeCode": scheme.get("amfi_code") or scheme["symbol"],
        "schemeName": scheme.get("scheme_name") or scheme["displayName"],
        "amount": 500, "frequency": "MONTHLY", "startMonth": first_month,
        "portfolioId": portfolios[0]["portfolio_id"], "notes": "TSTSIP timeline verification",
    })
    assert created.status_code == 201, created.get_json()
    sip_id = created.get_json()["sip"]["sip_id"]
    try:
        timeline = client.get(f"/api/sips/{sip_id}/timeline", headers=headers).get_json()["timeline"]
        months = [item["month"] for item in timeline["months"]]
        assert first_month in months and second_month in months and today_month in months
        paid_before = {item["month"]: item["status"] for item in timeline["months"]}
        assert paid_before[first_month] == "UNPAID" and paid_before[second_month] == "UNPAID", "elapsed month assumed paid"
        assert all(item["status"] != "PAID" for item in timeline["months"]), "a month was assumed paid"
        future = [item for item in timeline["months"] if item["month"] > today_month]
        assert all(item["status"] == "UPCOMING" for item in future), "future month should be upcoming"

        paid = client.post(f"/api/sips/{sip_id}/timeline/{first_month}", headers=headers, json={
            "action": "MARK_PAID", "amount": 500, "nav": 10, "navDate": f"{first_month}-01",
        })
        assert paid.status_code == 201, paid.get_json()
        row = next(item for item in paid.get_json()["timeline"]["months"] if item["month"] == first_month)
        assert row["status"] == "PAID" and row["units"] == 50 and row["invested"] == 500
        assert row["navSource"] == "MANUAL" and row["navDate"] == f"{first_month}-01"

        corrected = client.post(f"/api/sips/{sip_id}/timeline/{first_month}/correct", headers=headers, json={
            "amount": 1000, "nav": 20, "navDate": f"{first_month}-01",
        })
        assert corrected.status_code == 200, corrected.get_json()
        row = next(item for item in corrected.get_json()["timeline"]["months"] if item["month"] == first_month)
        assert row["units"] == 50 and row["invested"] == 1000 and row["correctedAt"], row

        skipped = client.post(f"/api/sips/{sip_id}/timeline/{second_month}", headers=headers,
                              json={"action": "MARK_SKIPPED"})
        assert skipped.status_code == 200, skipped.get_json()
        row = next(item for item in skipped.get_json()["timeline"]["months"] if item["month"] == second_month)
        assert row["status"] == "SKIPPED"

        unpaid = client.post(f"/api/sips/{sip_id}/timeline/{first_month}", headers=headers,
                             json={"action": "MARK_UNPAID"})
        assert unpaid.status_code == 409, unpaid.get_json()
        history = client.get(f"/api/sips/{sip_id}/timeline", headers=headers).get_json()["timeline"]
        row = next(item for item in history["months"] if item["month"] == first_month)
        assert row["status"] == "PAID" and row["transactionIds"], "history must be retained"
        print("catalogue and SIP timeline: all assertions passed")
    finally:
        cleanup(sip_id, baseline_holdings)


if __name__ == "__main__":
    run()
