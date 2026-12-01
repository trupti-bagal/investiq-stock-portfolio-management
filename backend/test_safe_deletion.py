"""Safe deletion feature and regression tests using the Flask test client.

Covers audited BUY/SELL deletion, integrity blocks, recalculation of current and
historical valuations, custom asset deletion, ownership isolation, audit rows and
verification that the immutable-history triggers remain installed. All created
rows use TST* names so cleanup_test_rows.py can remove them afterwards.
"""
import sys
import time
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import app as app_module  # noqa: E402
from db import connect_raw, query  # noqa: E402

PASS, FAIL = 0, 0
STAMP = str(int(time.time()))[-8:]
TODAY = date.today()
D4 = (TODAY - timedelta(days=4)).isoformat()
D3 = (TODAY - timedelta(days=3)).isoformat()
D2 = (TODAY - timedelta(days=2)).isoformat()
D1 = (TODAY - timedelta(days=1)).isoformat()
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
    status, data = req("POST", "/api/auth/login", {"email": email, "password": "password123"}, who=None)
    check(f"login {who}", status == 200 and bool(data.get("token")), str(data)[:160])
    if data.get("token"):
        tokens[who] = data["token"]
    return data.get("user") or {}


def user_id(email):
    row = query("SELECT investor_id FROM investor WHERE email=%s", (email,), fetchone=True)
    return row["investor_id"] if row else None


def make_portfolio(name, who="a"):
    status, data = req("POST", "/api/portfolios", {"portfolio_name": name}, who)
    check(f"create {name}", status in (200, 201) and bool(data.get("portfolio")), str(data)[:160])
    return data.get("portfolio", {}).get("portfolio_id")


def make_asset(suffix, who="a", category="Equity"):
    symbol = f"TST{stamp_fragment(suffix)}"
    status, data = req("POST", "/api/stocks/custom", {
        "name": f"TST {suffix} Asset", "symbol": symbol, "category": category,
        "exchange": "TSTEX", "sector": "Test",
    }, who)
    check(f"create asset {suffix}", status in (200, 201) and bool(data.get("stock")), str(data)[:160])
    return data.get("stock", {}).get("stock_id"), symbol


def stamp_fragment(text):
    return (text[:4] + STAMP)[:16]


def trade(portfolio_id, stock_id, kind, qty, price, txn_date, who="a"):
    status, data = req("POST", "/api/transactions", {
        "portfolio_id": portfolio_id, "stock_id": stock_id,
        "transaction_type": kind, "quantity": qty,
        "price_per_share": price, "transaction_date": txn_date,
    }, who)
    check(f"{kind} {qty}@{price} on {txn_date}", status == 201, str(data)[:200])
    return status, data


def active_transactions(portfolio_id, who="a"):
    status, data = req("GET", f"/api/transactions?portfolio_id={portfolio_id}", who=who)
    return data.get("transactions") or []


def find_txn(portfolio_id, stock_id, kind, txn_date, who="a"):
    for row in active_transactions(portfolio_id, who):
        if (row["stock_id"] == stock_id and row["transaction_type"] == kind
                and str(row["transaction_date"])[:10] == txn_date):
            return row
    return None


def set_price(stock_id, price, valuation_date, who="a"):
    status, data = req("PUT", "/api/prices", {
        "stock_id": stock_id, "price": price, "valuation_date": valuation_date,
    }, who)
    check(f"record price {valuation_date}", status == 201, str(data)[:160])


def test_buy_deletion(a_id):
    print("== BUY deletion and recalculation ==")
    pid = make_portfolio(f"TSTDELBUY{STAMP}")
    sid, symbol = make_asset("BUY")
    trade(pid, sid, "BUY", 10, 100, D4)
    trade(pid, sid, "BUY", 5, 120, D3)
    set_price(sid, 130, D2)
    first = find_txn(pid, sid, "BUY", D4)
    check("BUY transaction found", bool(first), str(first)[:160])
    if not first:
        return None

    status, preview = req("GET", f"/api/transactions/{first['transaction_id']}/deletion-preview")
    check("BUY preview is available", status == 200 and preview.get("canDelete") is True, str(preview)[:200])
    before = preview.get("before", {}).get("holdings", [{}])[0]
    after = preview.get("after", {}).get("holdings", [{}])[0]
    check("BUY preview shows quantity effect", float(before.get("quantity", 0)) == 15
          and float(after.get("quantity", 0)) == 5, f"{before} -> {after}")
    check("BUY preview shows average cost effect", abs(float(after.get("averageBuyPrice", 0)) - 120) < 0.001)
    check("BUY preview shows invested effect", abs(float(after.get("investedAmount", 0)) - 600) < 0.01)

    status, result = req("DELETE", f"/api/transactions/{first['transaction_id']}",
                         {"reason": "Entered the wrong quantity"})
    check("BUY deleted", status == 200 and result.get("deleted") is True, str(result)[:200])
    check("deleted BUY leaves active history",
          all(r["transaction_id"] != first["transaction_id"] for r in active_transactions(pid)))
    status, portfolio = req("GET", f"/api/portfolios/{pid}")
    holding = next((h for h in portfolio.get("holdings", []) if h["stock_id"] == sid), None)
    check("holding rebuilt after BUY deletion",
          holding and float(holding["quantity"]) == 5
          and abs(float(holding["average_buy_price"]) - 120) < 0.001, str(holding)[:200])
    valuation = portfolio.get("valuation") or {}
    check("valuation rebuilt after BUY deletion",
          abs(float(valuation.get("totalInvestment", -1)) - 600) < 0.01
          and abs(float(valuation.get("currentValuation", -1)) - 650) < 0.01, str(valuation)[:240])
    audit = query("""SELECT investor_id, reason, before_summary, after_summary
                     FROM transaction_deletion_audit WHERE transaction_id=%s""",
                  (first["transaction_id"],), fetchone=True)
    check("BUY deletion audit recorded with actor and reason",
          audit and int(audit["investor_id"]) == int(a_id)
          and audit["reason"] == "Entered the wrong quantity"
          and "investedAmount" in (audit["before_summary"] or ""), str(audit)[:240])
    return pid


def test_sell_deletion_and_isolation(pid_a, b_id):
    print("== SELL deletion, isolation and historical valuation ==")
    pid = make_portfolio(f"TSTDELSELL{STAMP}")
    sid, _ = make_asset("SELL")
    trade(pid, sid, "BUY", 10, 100, D4)
    trade(pid, sid, "SELL", 4, 120, D3)
    set_price(sid, 130, D2)
    sell = find_txn(pid, sid, "SELL", D3)
    check("SELL transaction found", bool(sell), str(sell)[:160])
    if not sell:
        return

    status, other = req("DELETE", f"/api/transactions/{sell['transaction_id']}", {"reason": "x"}, "b")
    check("another investor cannot delete this transaction", status == 404, str(other)[:160])

    status, before_val = req("GET", f"/api/valuation/portfolio/{pid}?as_of={D2}")
    check("historical valuation before SELL deletion",
          status == 200 and abs(float(before_val.get("totalInvestment", -1)) - 600) < 0.01
          and abs(float(before_val.get("realizedPnl", -1)) - 80) < 0.01, str(before_val)[:240])

    status, preview = req("GET", f"/api/transactions/{sell['transaction_id']}/deletion-preview")
    check("SELL preview can delete", status == 200 and preview.get("canDelete") is True, str(preview)[:200])
    check("SELL preview shows realised P&L effect",
          abs(float(preview["portfolioBefore"]["realizedPnl"]) - 80) < 0.01
          and abs(float(preview["portfolioAfter"]["realizedPnl"])) < 0.01)

    status, result = req("DELETE", f"/api/transactions/{sell['transaction_id']}", {"reason": "Wrong sell"})
    check("SELL deleted", status == 200 and result.get("deleted") is True, str(result)[:200])
    status, after_val = req("GET", f"/api/valuation/portfolio/{pid}?as_of={D2}")
    check("historical valuation recalculated after SELL deletion",
          status == 200 and abs(float(after_val.get("totalInvestment", -1)) - 1000) < 0.01
          and abs(float(after_val.get("currentValuation", -1)) - 1300) < 0.01
          and abs(float(after_val.get("realizedPnl", -1))) < 0.01, str(after_val)[:240])
    status, portfolio = req("GET", f"/api/portfolios/{pid}")
    holding = next((h for h in portfolio.get("holdings", []) if h["stock_id"] == sid), None)
    check("holding restored after SELL deletion",
          holding and float(holding["quantity"]) == 10, str(holding)[:200])
    audit = query("SELECT deleted_by FROM transaction_deletion_audit WHERE transaction_id=%s",
                  (sell["transaction_id"],), fetchone=True)
    check("SELL deletion audit actor is owner",
          audit and int(audit["deleted_by"]) == int(pid_a and user_id("test3@example.com") or b_id),
          str(audit))


def test_integrity_blocks():
    print("== Integrity blocks ==")
    pid = make_portfolio(f"TSTBLOCK{STAMP}")
    sid, _ = make_asset("BLK")
    trade(pid, sid, "BUY", 10, 100, D4)
    trade(pid, sid, "SELL", 8, 120, D3)
    buy = find_txn(pid, sid, "BUY", D4)
    sell = find_txn(pid, sid, "SELL", D3)
    check("block fixture transactions found", bool(buy and sell))

    status, preview = req("GET", f"/api/transactions/{buy['transaction_id']}/deletion-preview")
    check("deleting funding BUY is blocked in preview", status == 200 and not preview.get("canDelete"),
          str(preview)[:240])
    check("block reason explains insufficient units",
          any("only" in r.lower() and "available" in r.lower() for r in preview.get("reasons", [])),
          str(preview.get("reasons"))[:240])
    status, blocked = req("DELETE", f"/api/transactions/{buy['transaction_id']}", {"reason": "x"})
    check("deleting funding BUY returns 409", status == 409, str(blocked)[:200])
    check("blocked BUY remains active",
          any(r["transaction_id"] == buy["transaction_id"] for r in active_transactions(pid)))

    status, sell_del = req("DELETE", f"/api/transactions/{sell['transaction_id']}", {"reason": "safe first"})
    check("later SELL can be deleted first", status == 200 and sell_del.get("deleted"), str(sell_del)[:200])
    status, preview = req("GET", f"/api/transactions/{buy['transaction_id']}/deletion-preview")
    check("BUY becomes deletable after SELL removal", status == 200 and preview.get("canDelete"),
          str(preview)[:200])


def test_sip_instalment_block():
    print("== SIP instalment protection ==")
    pid = make_portfolio(f"TSTSIPD{STAMP}")
    sid, _ = make_asset("SIPM", category="Mutual Fund")
    status, sip_data = req("POST", "/api/sips", {
        "schemeName": f"TSTSIP{STAMP}", "schemeCode": f"TSTSIP{STAMP}", "stockId": sid,
        "portfolioId": pid, "amount": 1000, "frequency": "MONTHLY",
        "startDate": D4, "nextDate": D4,
    })
    check("SIP fixture created", status == 201 and bool(sip_data.get("sip")), str(sip_data)[:200])
    sip_id = (sip_data.get("sip") or {}).get("sip_id")
    status, inst = req("POST", f"/api/sips/{sip_id}/instalment",
                       {"amount": 1000, "nav": 100, "date": D4, "reference": "TSTREF"})
    check("SIP instalment recorded", status == 201, str(inst)[:200])
    txn = find_txn(pid, sid, "BUY", D4)
    check("SIP instalment transaction found", bool(txn and txn.get("sip_id")))
    if txn:
        status, preview = req("GET", f"/api/transactions/{txn['transaction_id']}/deletion-preview")
        check("SIP instalment deletion blocked", status == 200 and not preview.get("canDelete"),
              str(preview)[:200])
        check("SIP block explanation mentions SIP",
              any("sip" in r.lower() for r in preview.get("reasons", [])), str(preview.get("reasons"))[:200])
        check("SIP block gives a truthful alternative",
              any("stop the sip" in str(d.get("alternative", "")).lower()
                  for d in preview.get("dependencies", [])),
              str(preview.get("dependencies"))[:200])
        status, blocked = req("DELETE", f"/api/transactions/{txn['transaction_id']}", {"reason": "x"})
        check("SIP instalment delete returns 409", status == 409, str(blocked)[:200])


def test_asset_deletion():
    print("== Custom asset deletion and catalogue protection ==")
    sid, symbol = make_asset("CLE")
    status, _ = req("POST", "/api/watchlist", {"stock_id": sid})
    check("asset added to watchlist", status == 201, str(status))
    status, preview = req("GET", f"/api/stocks/{sid}/deletion-preview")
    check("unreferenced custom asset can be deleted", status == 200 and preview.get("canDelete"),
          str(preview)[:240])
    check("own watchlist entry is handled safely",
          preview.get("counts", {}).get("watchlistOwn") == 1, str(preview.get("counts")))
    status, result = req("DELETE", f"/api/stocks/{sid}", {"reason": "Created by mistake"})
    check("custom asset deleted", status == 200 and result.get("deleted") is True, str(result)[:200])
    status, gone = req("GET", f"/api/stocks/{sid}")
    check("deleted asset no longer fetchable", status == 404, str(gone)[:160])
    status, watchlist = req("GET", "/api/watchlist")
    check("own watchlist entry removed with asset",
          all(w["stock_id"] != sid for w in watchlist.get("watchlist", [])), str(watchlist)[:200])
    audit = query("""SELECT deleted_by, reason, dependencies FROM asset_deletion_audit
                     WHERE stock_id=%s""", (sid,), fetchone=True)
    check("asset deletion audit recorded", audit and audit["reason"] == "Created by mistake"
          and "Your watchlist" in (audit["dependencies"] or ""), str(audit)[:240])

    ref_sid, _ = make_asset("REF")
    pid = make_portfolio(f"TSTREFD{STAMP}")
    trade(pid, ref_sid, "BUY", 1, 50, D2)
    status, preview = req("GET", f"/api/stocks/{ref_sid}/deletion-preview")
    check("referenced asset deletion blocked", status == 200 and not preview.get("canDelete"),
          str(preview)[:240])
    check("asset dependency explains transactions",
          any(d.get("type") == "Transaction history" for d in preview.get("dependencies", [])),
          str(preview.get("dependencies"))[:240])
    check("blocked asset offers a watchlist-safe alternative",
          any("watchlist" in str(d.get("alternative", "")).lower()
              for d in preview.get("dependencies", [])),
          str(preview.get("dependencies"))[:240])
    status, blocked = req("DELETE", f"/api/stocks/{ref_sid}")
    check("referenced asset delete returns 409", status == 409, str(blocked)[:200])
    check("referenced asset still exists", req("GET", f"/api/stocks/{ref_sid}")[0] == 200)

    status, catalogue = req("GET", "/api/stocks?pageSize=1")
    official = (catalogue.get("stocks") or [{}])[0]
    official_id = official.get("stock_id", official.get("id"))
    status, preview = req("GET", f"/api/stocks/{official_id}/deletion-preview")
    check("official catalogue asset cannot be deleted", status == 200 and not preview.get("canDelete"),
          str(preview)[:200])
    status, blocked = req("DELETE", f"/api/stocks/{official_id}")
    check("official catalogue delete returns 409", status == 409, str(blocked)[:200])

    foreign_sid, _ = make_asset("OWN", who="a")
    status, preview = req("GET", f"/api/stocks/{foreign_sid}/deletion-preview", who="b")
    check("other investor cannot preview-delete asset", status == 200 and not preview.get("canDelete"),
          str(preview)[:200])
    status, blocked = req("DELETE", f"/api/stocks/{foreign_sid}", {"reason": "x"}, "b")
    check("other investor cannot delete asset", status == 409, str(blocked)[:200])


def test_triggers_preserved():
    print("== Immutable trigger preservation ==")
    expected = {
        "trg_transaction_before_insert", "trg_transaction_after_insert",
        "trg_transaction_before_update", "trg_transaction_before_delete",
        "trg_manual_price_history_no_update", "trg_manual_price_history_no_delete",
    }
    rows = query("SELECT TRIGGER_NAME FROM information_schema.TRIGGERS WHERE TRIGGER_SCHEMA=DATABASE()")
    names = {r["TRIGGER_NAME"] for r in rows or []}
    check("all six immutable triggers remain installed", expected.issubset(names), str(sorted(names)))

    conn = connect_raw()
    cur = conn.cursor()
    try:
        cur.execute("SELECT transaction_id FROM transaction ORDER BY transaction_id LIMIT 1")
        row = cur.fetchone()
        blocked = False
        if row:
            try:
                cur.execute("DELETE FROM transaction WHERE transaction_id=%s", (row[0],))
                conn.rollback()
            except Exception as exc:
                blocked = "Transaction history cannot be deleted" in str(exc)
                conn.rollback()
        check("raw transaction DELETE still rejected by trigger", blocked)
    finally:
        cur.close(); conn.close()


def main():
    a = login("test3@example.com", "a")
    login("test2@example.com", "b")
    a_id = a.get("investor_id") or user_id("test3@example.com")
    test_buy_deletion(a_id)
    test_sell_deletion_and_isolation(a_id, user_id("test2@example.com"))
    test_integrity_blocks()
    test_sip_instalment_block()
    test_asset_deletion()
    test_triggers_preserved()
    print(f"\nSafe deletion tests: {PASS} passed, {FAIL} failed")
    if FAIL:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
