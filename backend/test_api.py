"""Backend API tests for the InvestIQ upgrade.

Run while Flask is listening on http://localhost:5000:
    python test_api.py

For a deployed smoke test set INVESTIQ_API_BASE=https://www.example.com/api.

The suite creates only clearly marked TST* test rows. Run cleanup_test_rows.py
afterwards to remove them and restore the transaction-delete trigger.
"""
import json
import os
import sys
import time
import urllib.error
import urllib.request

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

BASE = os.getenv("INVESTIQ_API_BASE", "http://localhost:5000/api").rstrip("/")
PASS, FAIL = 0, 0
TODAY = time.strftime("%Y-%m-%d")
STAMP = str(int(time.time()))[-7:]
STOCK_SYMBOL = "TST" + STAMP
MF_SYMBOL = "TSTMF" + STAMP


def req(method, path, body=None, token=None):
    request = urllib.request.Request(BASE + path, method=method)
    request.add_header("Content-Type", "application/json")
    if token:
        request.add_header("Authorization", "Bearer " + token)
    data = json.dumps(body).encode() if body is not None else None
    try:
        with urllib.request.urlopen(request, data, timeout=15) as response:
            return response.status, json.loads(response.read().decode() or "{}")
    except urllib.error.HTTPError as error:
        try:
            return error.code, json.loads(error.read().decode() or "{}")
        except Exception:
            return error.code, {}


def check(name, condition, extra=""):
    global PASS, FAIL
    if condition:
        PASS += 1
        print(f"  PASS  {name}")
    else:
        FAIL += 1
        print(f"  FAIL  {name} {extra}")


def num(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def main():
    print("== authentication ==")
    status, login = req("POST", "/auth/login", {"email": "test3@example.com", "password": "password123"})
    token = login.get("token") or login.get("access_token")
    check("login succeeds", status == 200 and bool(token), f"status={status}")
    if not token:
        print("Cannot continue without a token")
        return 1
    status, _ = req("POST", "/auth/login", {"email": "test3@example.com", "password": "wrong-password"})
    check("wrong password rejected", status in (400, 401), f"status={status}")
    status, _ = req("GET", "/auth/me", token=token)
    check("token resolves to a user", status == 200, f"status={status}")
    status, login2 = req("POST", "/auth/login", {"email": "test2@example.com", "password": "password123"})
    token2 = login2.get("token") or login2.get("access_token")
    check("second test account login", status == 200 and bool(token2), f"status={status}")

    print("== paginated catalogue ==")
    status, page1 = req("GET", "/stocks?page=1&pageSize=10")
    check("pagination metadata present", status == 200 and page1.get("total", 0) > 16000
          and len(page1.get("stocks", [])) == 10 and page1.get("hasMore") is True, f"status={status}")
    facet_categories = {f["value"] for f in page1.get("facets", {}).get("categories", [])}
    check("facets returned", {"Equity", "ETF", "Mutual Fund", "Index", "Gold", "Forex"}.issubset(facet_categories)
          and len(page1.get("facets", {}).get("exchanges", [])) >= 2, f"{page1.get('facets')}")
    status, mf = req("GET", "/stocks?category=Mutual+Fund&pageSize=5")
    check("MF category filter", status == 200 and mf.get("total", 0) > 14000
          and all(s["asset_category"] == "Mutual Fund" for s in mf["stocks"]))
    check("catalogue prices are empty until recorded manually", all(
          s["price"] is None and s["priceSource"] == "NOT_UPDATED" for s in mf["stocks"]),
          f"{[(s['symbol'], s['priceSource']) for s in mf['stocks']]}")
    status, index = req("GET", "/stocks?category=Index&pageSize=3")
    check("index instruments are reference-only", status == 200 and index.get("total", 0) > 0
          and all(s["isInvestable"] is False for s in index["stocks"]))
    status, search = req("GET", "/stocks?search=RELIANCE&exchange=NSE&pageSize=20")
    check("universal search finds NSE equity", status == 200 and any(
          s["symbol"] == "RELIANCE" and s["exchange"] == "NSE" for s in search["stocks"]))

    print("== custom asset safety ==")
    status, duplicate = req("POST", "/stocks/custom", {
        "name": "Reliance Industries Limited", "symbol": "RELIANCE", "category": "Equity",
        "exchange": "NSE", "sector": "Energy"}, token)
    check("same symbol and exchange not duplicated", status in (200, 201) and duplicate.get("created") is False,
          f"status={status} created={duplicate.get('created')}")
    status, other_listing = req("POST", "/stocks/custom", {
        "name": "Reliance Industries Limited", "symbol": "RELIANCE", "category": "Equity",
        "exchange": "BSE", "sector": "Energy"}, token)
    check("same symbol on another exchange allowed", status in (200, 201), f"status={status}")
    status, _ = req("POST", "/stocks/custom", {"name": "", "symbol": "", "category": "", "exchange": ""}, token)
    check("invalid custom asset rejected", status == 400, f"status={status}")
    status, no_price = req("POST", "/stocks/custom", {
        "name": "No Price Test " + STAMP, "symbol": "TSTNP" + STAMP, "category": "Equity",
        "exchange": "NSE", "sector": "Testing"}, token)
    check("asset with no verified price is allowed", status == 201 and no_price["stock"]["price"] is None
          and no_price["stock"]["priceSource"] == "NOT_UPDATED", f"status={status}")

    print("== portfolios, trades and price editing ==")
    status, portfolios = req("GET", "/portfolios", token=token)
    check("portfolio list returned", status == 200 and bool(portfolios.get("portfolios")), f"status={status}")
    pid = portfolios["portfolios"][0]["portfolio_id"]
    status, before = req("GET", f"/portfolios/{pid}", token=token)
    check("portfolio summary separates P&L types", status == 200 and all(
          key in (before.get("summary") or {}) for key in
          ["total_invested", "current_value", "unrealized_pnl", "realized_pnl", "dividend_income"]),
          f"{before.get('summary')}")
    before_cost = num(before["summary"]["total_invested"])
    before_count = int(before["summary"]["holding_count"])
    before_realized = num(before["summary"]["realized_pnl"])

    status, created = req("POST", "/stocks/custom", {
        "name": "API Test Company " + STAMP, "symbol": STOCK_SYMBOL, "category": "Equity",
        "exchange": "NSE", "sector": "Testing"}, token)
    sid = created.get("stock", {}).get("stock_id")
    check("test asset created", status == 201 and bool(sid), f"status={status} {created}")

    status, _ = req("POST", "/transactions", {
        "portfolio_id": pid, "stock_id": sid, "transaction_type": "BUY",
        "quantity": 10, "price_per_share": 100}, token)
    check("buy recorded", status == 201, f"status={status}")

    status, unpriced = req("GET", f"/prices/portfolio/{pid}", token=token)
    unpriced_holding = next((p for p in unpriced["holdings"] if p["stock_id"] == sid), None)
    check("holding without a manual price shows Not Updated", unpriced_holding
          and unpriced_holding["current_price"] is None
          and unpriced_holding["priceDisplay"] == "Not Updated"
          and unpriced_holding["currentValue"] is None, f"{unpriced_holding}")

    status, price_result = req("PUT", "/prices", {"stock_id": sid, "price": 125,
                                                  "valuation_date": TODAY}, token)
    check("manual price update accepted", status in (200, 201), f"status={status} {price_result}")
    status, portfolio_prices = req("GET", f"/prices/portfolio/{pid}", token=token)
    priced = next((p for p in portfolio_prices["holdings"] if p["stock_id"] == sid), None)
    check("manual price appears for the owning investor", priced
          and num(priced["current_price"]) == 125 and priced["priceSource"] == "MANUAL"
          and num(priced["currentValue"]) == 1250, f"{priced}")
    status, history = req("GET", f"/prices/history/{sid}", token=token)
    check("price history records the entry", status == 200
          and any(h["price"] == 125 for h in history["history"]), f"{history}")
    status, other_history = req("GET", f"/prices/history/{sid}", token=token2)
    check("price history is isolated per investor", status in (200, 404)
          and not [h for h in other_history.get("history", []) or [] if h["price"] == 125],
          f"status={status} {other_history}")

    YESTERDAY = time.strftime("%Y-%m-%d", time.localtime(time.time() - 86400))
    status, _ = req("PUT", "/prices", {"stock_id": sid, "price": 110,
                                       "valuation_date": YESTERDAY}, token)
    check("historical-date price accepted", status in (200, 201), f"status={status}")
    status, history = req("GET", f"/prices/history/{sid}", token=token)
    check("historical entries are preserved", status == 200
          and any(h["price"] == 125 for h in history["history"])
          and any(h["price"] == 110 for h in history["history"]), f"{history}")
    status, dated = req("GET", f"/prices/history/{sid}?date={TODAY}", token=token)
    check("history can be filtered by date", status == 200 and len(dated["history"]) >= 1
          and all(h["date"] == TODAY for h in dated["history"]), f"{dated}")
    status, future = req("PUT", "/prices", {"stock_id": sid, "price": 200,
                                            "valuation_date": "2099-01-01"}, token)
    check("future valuation date rejected", status == 400, f"status={status}")

    status, after_edit = req("GET", f"/portfolios/{pid}", token=token)
    holding = next((h for h in after_edit["holdings"] if h["stock_id"] == sid), None)
    check("price edit never changes average cost", holding and num(holding["average_buy_price"]) == 100
          and num(holding["quantity"]) == 10, f"{holding}")
    check("holding uses the latest manual price", holding and num(holding["current_price"]) == 125
          and holding["price_source"] == "MANUAL", f"{holding}")

    status, _ = req("POST", "/transactions", {
        "portfolio_id": pid, "stock_id": sid, "transaction_type": "BUY",
        "quantity": 10, "price_per_share": 120}, token)
    status, after_buy = req("GET", f"/portfolios/{pid}", token=token)
    holding = next((h for h in after_buy["holdings"] if h["stock_id"] == sid), None)
    check("average cost recalculated on second buy", holding and num(holding["quantity"]) == 20
          and abs(num(holding["average_buy_price"]) - 110) < 0.01, f"{holding}")

    status, oversell = req("POST", "/transactions", {
        "portfolio_id": pid, "stock_id": sid, "transaction_type": "SELL",
        "quantity": 25, "price_per_share": 130}, token)
    check("oversell rejected", status == 400 and "not enough" in oversell.get("error", "").lower(),
          f"status={status} {oversell}")
    status, bad_date = req("POST", "/transactions", {
        "portfolio_id": pid, "stock_id": sid, "transaction_type": "SELL",
        "quantity": 1, "price_per_share": 130, "transaction_date": "not-a-date"}, token)
    check("invalid trade date rejected", status == 400, f"status={status}")
    status, _ = req("POST", "/transactions", {
        "portfolio_id": pid, "stock_id": sid, "transaction_type": "SELL",
        "quantity": 5, "price_per_share": 130}, token)
    status, after_sell = req("GET", f"/portfolios/{pid}", token=token)
    holding = next((h for h in after_sell["holdings"] if h["stock_id"] == sid), None)
    check("partial sell leaves 15 units", holding and num(holding["quantity"]) == 15, f"{holding}")
    summary = after_sell["summary"]
    check("remaining cost basis is accurate", abs((num(summary["total_invested"]) - before_cost) - 1650) < 0.02,
          f"delta={num(summary['total_invested']) - before_cost}")
    check("holding count increased by one", int(summary["holding_count"]) == before_count + 1,
          f"{summary['holding_count']} vs {before_count}")
    check("realised P&L recorded on sale", abs((num(summary["realized_pnl"]) - before_realized) - 100) < 0.02,
          f"delta={num(summary['realized_pnl']) - before_realized}")
    status, sells = req("GET", f"/transactions?portfolio_id={pid}&type=SELL&search={STOCK_SYMBOL}"
                        f"&dateFrom={TODAY}&dateTo={TODAY}", token=token)
    check("transaction filters work", status == 200 and len(sells["transactions"]) == 1
          and abs(num(sells["transactions"][0]["realized_pnl"]) - 100) < 0.02, f"{sells}")
    status, index_trade = req("POST", "/transactions", {
        "portfolio_id": pid, "stock_id": index["stocks"][0]["stock_id"], "transaction_type": "BUY",
        "quantity": 1, "price_per_share": 1}, token)
    check("reference instrument cannot be traded", status == 400, f"status={status}")
    status, missing_price_trade = req("POST", "/transactions", {
        "portfolio_id": pid, "stock_id": no_price["stock"]["stock_id"], "transaction_type": "BUY",
        "quantity": 1}, token)
    check("buy without price or market price rejected", status == 400, f"status={status}")

    print("== dividends ==")
    status, dividend = req("POST", "/dividends", {
        "portfolio_id": pid, "stock_id": sid, "dividend_per_share": 2.5,
        "eligible_shares": 15, "payment_date": TODAY}, token)
    check("dividend created", status == 201 and abs(num(dividend["dividend"]["dividend_amount"]) - 37.5) < 0.01,
          f"status={status}")
    dividend_id = dividend["dividend"]["dividend_id"]
    status, updated = req("PUT", f"/dividends/{dividend_id}", {"dividend_per_share": 3.0}, token)
    check("dividend updated", status == 200 and abs(num(updated["dividend"]["dividend_amount"]) - 45) < 0.01)
    status, dividend_list = req("GET", f"/dividends?portfolio_id={pid}", token=token)
    check("dividend list returns records", status == 200 and len(dividend_list["dividends"]) >= 1)
    status, invalid_dividend = req("POST", "/dividends", {"portfolio_id": pid, "stock_id": sid}, token)
    check("dividend validation", status == 400, f"status={status}")

    print("== goals CRUD and isolation ==")
    status, goal = req("POST", "/goals", {
        "name": "TST Goal " + STAMP, "targetAmount": 100000, "currentAmount": 25000,
        "targetDate": "2027-01-01", "description": "Test goal", "status": "ACTIVE"}, token)
    goal_id = goal.get("goal", {}).get("goal_id")
    check("goal created", status == 201 and bool(goal_id), f"status={status}")
    status, goal_update = req("PUT", f"/goals/{goal_id}", {
        "name": "TST Goal Updated " + STAMP, "targetAmount": 120000, "currentAmount": 30000}, token)
    check("goal updated with progress", status == 200 and abs(num(goal_update["goal"]["progress"]) - 25) < 0.01)
    if token2:
        status, _ = req("PUT", f"/goals/{goal_id}", {"targetAmount": 999}, token=token2)
        check("other investor cannot edit goal", status == 404, f"status={status}")
        status, _ = req("DELETE", f"/goals/{goal_id}", token=token2)
        check("other investor cannot delete goal", status == 404, f"status={status}")
    status, _ = req("DELETE", f"/goals/{goal_id}", token=token)
    check("goal deleted", status == 200, f"status={status}")

    print("== SIP lifecycle ==")
    status, mf_stock = req("POST", "/stocks/custom", {
        "name": "TST SIP Fund " + STAMP, "symbol": MF_SYMBOL, "category": "Mutual Fund",
        "exchange": "TEST MF", "sector": "Testing", "price": 10, "industry": "Test AMC"}, token)
    mf_id = mf_stock.get("stock", {}).get("stock_id")
    check("test MF scheme created", status == 201 and bool(mf_id), f"status={status}")
    status, sip = req("POST", "/sips", {
        "portfolioId": pid, "stockId": mf_id, "schemeCode": MF_SYMBOL,
        "schemeName": "TSTSIP " + STAMP, "amount": 1000, "frequency": "MONTHLY",
        "startDate": TODAY, "status": "ACTIVE", "notes": "TSTSIP test marker"}, token)
    sip_id = sip.get("sip", {}).get("sip_id")
    check("SIP created", status == 201 and bool(sip_id), f"status={status}")
    status, bad_sip = req("POST", "/sips", {
        "schemeName": "TSTSIP invalid", "amount": -5, "startDate": TODAY}, token)
    check("invalid SIP amount rejected", status == 400, f"status={status}")
    status, instalment = req("POST", f"/sips/{sip_id}/instalment", {
        "amount": 1000, "nav": 10, "date": TODAY}, token)
    check("instalment recorded manually", status == 201 and abs(num(instalment.get("unitsRecorded")) - 100) < 0.001,
          f"status={status} {instalment}")
    status, sips = req("GET", "/sips", token=token)
    tracked = next((s for s in sips["sips"] if s["sip_id"] == sip_id), None)
    check("SIP aggregates units and investment", tracked and tracked["instalments"] == 1
          and abs(num(tracked["units"]) - 100) < 0.001
          and abs(num(tracked["totalInvested"]) - 1000) < 0.01, f"{tracked}")
    status, instalments = req("GET", f"/sips/{sip_id}/instalments", token=token)
    check("SIP instalment history", status == 200 and len(instalments["instalments"]) == 1)
    status, sip_tx = req("GET", f"/transactions?portfolio_id={pid}&search={MF_SYMBOL}", token=token)
    check("instalment appears as a BUY transaction", len(sip_tx["transactions"]) == 1
          and bool(sip_tx["transactions"][0]["sip_id"]), f"{sip_tx['transactions']}")
    status, _ = req("DELETE", f"/sips/{sip_id}", token=token)
    check("SIP with instalments cannot be deleted silently", status == 400, f"status={status}")
    status, _ = req("PUT", f"/sips/{sip_id}/status", {"status": "PAUSED"}, token)
    check("SIP status can be paused", status == 200, f"status={status}")
    if token2:
        status, sips2 = req("GET", "/sips", token=token2)
        check("other investor cannot see SIP", all(s["sip_id"] != sip_id for s in sips2["sips"]))
        status, _ = req("PUT", f"/sips/{sip_id}/status", {"status": "ACTIVE"}, token=token2)
        check("other investor cannot change SIP", status == 404, f"status={status}")
        status, _ = req("POST", f"/sips/{sip_id}/instalment", {"amount": 1, "nav": 1}, token=token2)
        check("other investor cannot record instalment", status == 404, f"status={status}")
    status, simple_sip = req("POST", "/sips", {
        "schemeName": "TSTSIP temporary " + STAMP, "amount": 500, "startDate": TODAY}, token)
    temp_id = simple_sip.get("sip", {}).get("sip_id")
    status, _ = req("DELETE", f"/sips/{temp_id}", token=token)
    check("unused SIP can be deleted", status == 200, f"status={status}")

    print("== isolation and full sale ==")
    if token2:
        status, _ = req("PUT", f"/dividends/{dividend_id}", {"dividend_per_share": 9}, token=token2)
        check("other investor cannot edit dividend", status == 404, f"status={status}")
        status, _ = req("DELETE", f"/dividends/{dividend_id}", token=token2)
        check("other investor cannot delete dividend", status == 404, f"status={status}")
        status, _ = req("GET", f"/portfolios/{pid}", token=token2)
        check("other investor cannot read portfolio", status == 404, f"status={status}")
        status, _ = req("GET", f"/dividends?portfolio_id={pid}", token=token2)
        check("other investor cannot list dividends", status == 404, f"status={status}")
        status, _ = req("POST", "/transactions", {
            "portfolio_id": pid, "stock_id": sid, "transaction_type": "BUY",
            "quantity": 1, "price_per_share": 100}, token=token2)
        check("other investor cannot trade in portfolio", status == 404, f"status={status}")
    status, _ = req("DELETE", f"/dividends/{dividend_id}", token=token)
    check("dividend cleanup", status == 200, f"status={status}")
    status, _ = req("POST", "/transactions", {
        "portfolio_id": pid, "stock_id": sid, "transaction_type": "SELL",
        "quantity": 15, "price_per_share": 140}, token)
    status, final = req("GET", f"/portfolios/{pid}", token=token)
    check("full sale removes holding", status == 200 and not any(h["stock_id"] == sid for h in final["holdings"]))
    check("total realised P&L is accurate", abs((num(final["summary"]["realized_pnl"]) - before_realized) - 550) < 0.02,
          f"delta={num(final['summary']['realized_pnl']) - before_realized}")
    status, all_txs = req("GET", f"/transactions?portfolio_id={pid}&search={STOCK_SYMBOL}", token=token)
    check("full transaction history retained", len(all_txs["transactions"]) == 4, f"{len(all_txs['transactions'])}")
    status, _ = req("GET", "/portfolios")
    check("unauthenticated request rejected", status in (401, 403), f"status={status}")

    print(f"\n{PASS} passed, {FAIL} failed")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
