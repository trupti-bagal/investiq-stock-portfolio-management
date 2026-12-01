"""Historical BUY/SELL ordering and recalculation tests.

Runs against the live MySQL database through the Flask test client. Test rows
are clearly marked TST* and removed in ``finally`` using the same verbatim
trigger backup/restore pattern as the production migrations. No existing user,
transaction, holding or audit row is modified.
"""
import secrets
import sys
import time
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import app as app_module  # noqa: E402
from auth import hash_password  # noqa: E402
from db import connect_raw, query  # noqa: E402

PASS, FAIL = 0, 0
STAMP = str(int(time.time()))[-7:] + secrets.token_hex(2)[:3]
TODAY = date.today()
OLD = (TODAY - timedelta(days=10)).isoformat()
MID = (TODAY - timedelta(days=6)).isoformat()
NEW = (TODAY - timedelta(days=2)).isoformat()
LATEST = (TODAY - timedelta(days=1)).isoformat()
SAME = (TODAY - timedelta(days=3)).isoformat()
PASSWORD = "HistoryTest123!"
TRIGGERS = [
    "trg_transaction_before_insert", "trg_transaction_after_insert",
    "trg_transaction_before_update", "trg_transaction_before_delete",
    "trg_manual_price_history_no_update", "trg_manual_price_history_no_delete",
]

client = app_module.app.test_client()
user_ids = []
portfolio_ids = []
stock_ids = []
saved_triggers = {}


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


def make_user(label):
    email = f"tsthist{label.lower()}{STAMP}@example.com"
    username = f"tsth{label.lower()}{STAMP}"
    conn = connect_raw()
    cur = conn.cursor()
    try:
        cur.execute("""INSERT INTO investor
                       (name, email, username, risk_profile, password_hash,
                        email_verified, token_version)
                       VALUES (%s,%s,%s,'MEDIUM',%s,1,0)""",
                    (f"TST History {label}", email, username, hash_password(PASSWORD)))
        investor_id = cur.lastrowid
        conn.commit()
    finally:
        cur.close()
        conn.close()
    user_ids.append(investor_id)
    status, data = req("POST", "/api/auth/login", {"email": email, "password": PASSWORD})
    check(f"login history user {label}", status == 200 and bool(data.get("token")), str(data)[:160])
    return investor_id, data.get("token")


def make_portfolio(token, label):
    status, data = req("POST", "/api/portfolios",
                       {"portfolio_name": f"TSTHIST{label}{STAMP}"}, token)
    check(f"create portfolio {label}", status in (200, 201) and bool(data.get("portfolio")), str(data)[:160])
    portfolio_id = (data.get("portfolio") or {}).get("portfolio_id")
    if portfolio_id:
        portfolio_ids.append(portfolio_id)
    return portfolio_id


def make_asset(token, label):
    symbol = f"TSTH{label[:3]}{STAMP}"[:24]
    status, data = req("POST", "/api/stocks/custom", {
        "name": f"TST History {label}", "symbol": symbol, "category": "Equity",
        "exchange": "TSTEX", "sector": "Test",
    }, token)
    check(f"create asset {label}", status in (200, 201) and bool(data.get("stock")), str(data)[:160])
    stock_id = (data.get("stock") or {}).get("stock_id")
    if stock_id:
        stock_ids.append(stock_id)
    return stock_id


def trade(token, portfolio_id, stock_id, kind, qty, price, day):
    return req("POST", "/api/transactions", {
        "portfolio_id": portfolio_id, "stock_id": stock_id,
        "transaction_type": kind, "quantity": qty, "price_per_share": price,
        "transaction_date": day, "reference": "TST-HIST",
    }, token)


def set_price(token, stock_id, price, day):
    status, data = req("PUT", "/api/prices", {
        "stock_id": stock_id, "price": price, "valuation_date": day,
    }, token)
    check(f"record manual price {price} on {day}", status in (200, 201), str(data)[:160])


def active_trades(token, portfolio_id):
    status, data = req("GET", f"/api/transactions?portfolio_id={portfolio_id}", token=token)
    return data.get("transactions") or []


def portfolio_holding(token, portfolio_id, stock_id):
    status, data = req("GET", f"/api/portfolios/{portfolio_id}", token=token)
    rows = data.get("holdings") or []
    return next((h for h in rows if h["stock_id"] == stock_id), None)


def valuation(token, portfolio_id):
    status, data = req("GET", f"/api/valuation/portfolio/{portfolio_id}", token=token)
    return status, data


def near(actual, expected, tolerance=0.02):
    try:
        return abs(float(actual) - float(expected)) <= tolerance
    except (TypeError, ValueError):
        return False


def backup_triggers():
    conn = connect_raw()
    cur = conn.cursor(dictionary=True)
    try:
        for name in TRIGGERS:
            cur.execute("SHOW CREATE TRIGGER " + name)
            row = cur.fetchone()
            if row:
                saved_triggers[name] = row["SQL Original Statement"]
                cur.execute("DROP TRIGGER " + name)
        conn.commit()
    finally:
        cur.close()
        conn.close()


def restore_triggers():
    conn = connect_raw()
    cur = conn.cursor()
    try:
        for name, ddl in saved_triggers.items():
            cur.execute(ddl)
        conn.commit()
    finally:
        cur.close()
        conn.close()


def cleanup():
    if not saved_triggers:
        return
    conn = connect_raw()
    cur = conn.cursor()
    try:
        if stock_ids:
            marks = ",".join(["%s"] * len(stock_ids))
            for table in ("transaction_deletion_audit", "asset_deletion_audit", "dividend",
                          "transaction", "holding", "manual_price_history", "manual_price",
                          "stock_price_history", "watchlist"):
                cur.execute(f"DELETE FROM {table} WHERE stock_id IN ({marks})", tuple(stock_ids))
            cur.execute(f"DELETE FROM stock WHERE stock_id IN ({marks})", tuple(stock_ids))
        if portfolio_ids:
            marks = ",".join(["%s"] * len(portfolio_ids))
            for table in ("transaction_deletion_audit", "holding", "dividend", "portfolio"):
                cur.execute(f"DELETE FROM {table} WHERE portfolio_id IN ({marks})", tuple(portfolio_ids))
        if user_ids:
            marks = ",".join(["%s"] * len(user_ids))
            cur.execute(f"DELETE FROM investor WHERE investor_id IN ({marks})", tuple(user_ids))
        conn.commit()
    finally:
        cur.close()
        conn.close()
        restore_triggers()


def test_backdated_buy(token):
    print("== Backdated BUY ==")
    pid = make_portfolio(token, "BUY")
    sid = make_asset(token, "BUYB")
    if not pid or not sid:
        return
    trade(token, pid, sid, "BUY", 10, 100, NEW)
    trade(token, pid, sid, "SELL", 4, 120, LATEST)
    set_price(token, sid, 150, LATEST)

    status, result = trade(token, pid, sid, "BUY", 5, 110, OLD)
    check("backdated BUY accepted", status == 201, str(result)[:200])
    rows = active_trades(token, pid)
    check("all three trades remain in active history", len(rows) == 3, str(len(rows)))
    check("transaction IDs are preserved and unique",
          len({r["transaction_id"] for r in rows}) == 3)
    check("backdated BUY has a later ID but an earlier date",
          any(r["transaction_date"].startswith(OLD) for r in rows)
          and max(r["transaction_id"] for r in rows)
          > min(r["transaction_id"] for r in rows))

    holding = portfolio_holding(token, pid, sid)
    check("holding quantity rebuilt chronologically",
          holding and near(float(holding["quantity"]), 11), str(holding)[:200])
    check("average purchase price rebuilt chronologically",
          holding and near(float(holding["average_buy_price"]), 1550 / 15, 0.01), str(holding)[:200])

    status, value = valuation(token, pid)
    check("realised P&L rebuilt after backdated BUY",
          status == 200 and near(value.get("realizedPnl"), 66.67), str(value.get("realizedPnl")))
    item = next((h for h in value.get("holdings", []) if h["stockId"] == sid), None)
    check("purchase, sale and current prices stay separate",
          item and near(item.get("averageBuyPrice"), 1550 / 15, 0.02)
          and near(item.get("currentPrice"), 150)
          and any(r["transaction_type"] == "SELL" and near(r["price_per_share"], 120)
                  for r in rows), str(item)[:240])


def test_backdated_sell(token):
    print("== Backdated SELL ==")
    pid = make_portfolio(token, "SELL")
    sid = make_asset(token, "SELLB")
    if not pid or not sid:
        return
    trade(token, pid, sid, "BUY", 10, 100, OLD)
    trade(token, pid, sid, "SELL", 2, 120, LATEST)

    status, result = trade(token, pid, sid, "SELL", 3, 130, MID)
    check("backdated SELL accepted when units were held on that date", status == 201, str(result)[:200])
    check("backdated SELL reports its own realised P&L",
          status == 201 and near((result.get("result") or {}).get("realized_pnl"), 90), str(result)[:200])

    holding = portfolio_holding(token, pid, sid)
    check("holding quantity after two chronological SELLs",
          holding and near(float(holding["quantity"]), 5), str(holding)[:200])
    status, value = valuation(token, pid)
    check("total realised P&L after backdated SELL",
          status == 200 and near(value.get("realizedPnl"), 130), str(value.get("realizedPnl")))
    sells = [r for r in active_trades(token, pid) if r["transaction_type"] == "SELL"]
    check("each SELL keeps its chronological realised P&L",
          sorted(near(r["realized_pnl"], expected, 0.01) for r, expected
                 in zip(sorted(sells, key=lambda r: str(r["transaction_date"])[:10]), [90, 40]))
          == [True, True], str([(str(r["transaction_date"])[:10], r["realized_pnl"]) for r in sells])[:240])


def test_oversell_on_selected_date(token):
    print("== Oversell on the selected date ==")
    pid = make_portfolio(token, "OVER")
    sid = make_asset(token, "OVERB")
    if not pid or not sid:
        return
    trade(token, pid, sid, "BUY", 5, 100, OLD)
    trade(token, pid, sid, "SELL", 2, 110, MID)
    before = active_trades(token, pid)

    status, result = trade(token, pid, sid, "SELL", 4, 120, MID)
    check("oversell on selected date rejected", status == 400, str(result)[:200])
    check("oversell error explains available units",
          "only" in str(result.get("error", "")).lower()
          and "available" in str(result.get("error", "")).lower(), str(result)[:200])
    after = active_trades(token, pid)
    check("rejected oversell left no transaction", len(after) == len(before) == 2)
    holding = portfolio_holding(token, pid, sid)
    check("rejected oversell left holding unchanged",
          holding and near(float(holding["quantity"]), 3), str(holding)[:200])


def test_backdated_trade_breaks_later_sell(token):
    print("== Backdated trade that would invalidate a later SELL ==")
    pid = make_portfolio(token, "LATER")
    sid = make_asset(token, "LATB")
    if not pid or not sid:
        return
    trade(token, pid, sid, "BUY", 3, 100, OLD)
    trade(token, pid, sid, "SELL", 3, 120, LATEST)
    before = active_trades(token, pid)

    status, result = trade(token, pid, sid, "SELL", 1, 110, MID)
    check("backdated SELL that starves later SELL rejected", status == 400, str(result)[:200])
    check("error identifies the later SELL dependency",
          "later sell" in str(result.get("error", "")).lower(), str(result)[:200])
    check("invalid backdated trade left no transaction",
          len(active_trades(token, pid)) == len(before) == 2)


def test_same_date_order(token):
    print("== Same-date ordering ==")
    pid = make_portfolio(token, "SAME")
    sid = make_asset(token, "SAME")
    if not pid or not sid:
        return
    trade(token, pid, sid, "BUY", 6, 100, SAME)
    trade(token, pid, sid, "SELL", 2, 110, SAME)
    status, result = trade(token, pid, sid, "BUY", 2, 90, SAME)
    check("third same-date trade accepted", status == 201, str(result)[:200])
    rows = active_trades(token, pid)
    check("same-date trades ordered by transaction id",
          len(rows) == 3
          and [r["transaction_id"] for r in sorted(rows, key=lambda r: r["transaction_id"])]
          == sorted(r["transaction_id"] for r in rows))
    holding = portfolio_holding(token, pid, sid)
    check("same-date replay uses old cost before new purchase",
          holding and near(float(holding["quantity"]), 6)
          and near(float(holding["average_buy_price"]), 580 / 6, 0.01), str(holding)[:200])
    status, value = valuation(token, pid)
    check("same-date realised P&L is 20", status == 200 and near(value.get("realizedPnl"), 20),
          str(value.get("realizedPnl")))


def main():
    print(f"Historical trade tests ({STAMP})")
    baseline_audit = query("SELECT COUNT(*) AS n FROM transaction_deletion_audit", fetchone=True)["n"]
    backup_triggers()
    try:
        _, token = make_user("A")
        if not token:
            return
        test_backdated_buy(token)
        test_backdated_sell(token)
        test_oversell_on_selected_date(token)
        test_backdated_trade_breaks_later_sell(token)
        test_same_date_order(token)

        after_audit = query("SELECT COUNT(*) AS n FROM transaction_deletion_audit", fetchone=True)["n"]
        check("existing transaction audit history untouched", after_audit == baseline_audit,
              f"{baseline_audit} -> {after_audit}")
    finally:
        cleanup()

    rows = query("SELECT TRIGGER_NAME FROM information_schema.TRIGGERS WHERE TRIGGER_SCHEMA=DATABASE()")
    names = {r["TRIGGER_NAME"] for r in rows or []}
    check("all six immutable triggers restored", set(TRIGGERS).issubset(names), str(sorted(names)))

    print(f"\nHistorical trade tests: {PASS} passed, {FAIL} failed")
    if FAIL:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
