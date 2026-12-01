"""Part 2 valuation, history and trading tests using the Flask test client.

Uses only real recorded transactions and manually entered prices. All rows are
created with TST* names/symbols so cleanup_test_rows.py can remove them safely.
"""
import sys
import time
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import app as app_module  # noqa: E402
from db import query  # noqa: E402

PASS, FAIL = 0, 0
STAMP = str(int(time.time()))[-8:]
D1 = (date.today() - timedelta(days=10)).isoformat()
D2 = (date.today() - timedelta(days=5)).isoformat()
D3 = (date.today() - timedelta(days=2)).isoformat()
TODAY = date.today().isoformat()
client = app_module.app.test_client()
tokens = {}
portfolio_id = None
empty_portfolio_id = None
stock_ids = {}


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


def trade(kind, stock_id, qty, price, txn_date):
    return req("POST", "/api/transactions", {
        "portfolio_id": portfolio_id, "stock_id": stock_id,
        "transaction_type": kind, "quantity": qty,
        "price_per_share": price, "brokerage": 0,
        "transaction_date": txn_date,
    })


def price(stock_id, value, valuation_date):
    return req("PUT", "/api/prices", {
        "stock_id": stock_id, "price": value, "valuation_date": valuation_date,
    })


def valuation(as_of=None, pid=None, who="a"):
    path = f"/api/valuation/portfolio/{pid or portfolio_id}"
    if as_of:
        path += "?as_of=" + as_of
    return req("GET", path, who=who)


def main():
    global portfolio_id, empty_portfolio_id
    print("== login and setup ==")
    login("test3@example.com", "a")
    login("test2@example.com", "b")

    status, data = req("POST", "/api/portfolios", {"portfolio_name": f"TSTVAL{STAMP}"}, who="a")
    check("temp portfolio created", status == 201, str(data)[:160])
    portfolio_id = (data.get("portfolio") or {}).get("portfolio_id")

    status, data = req("POST", "/api/portfolios", {"portfolio_name": f"TSTVALZ{STAMP}"}, who="a")
    check("empty temp portfolio created", status == 201, str(data)[:160])
    empty_portfolio_id = (data.get("portfolio") or {}).get("portfolio_id")

    for key, symbol in (("one", f"TSTV1{STAMP}"), ("two", f"TSTV2{STAMP}")):
        status, data = req("POST", "/api/stocks/custom", {
            "name": f"Test Valuation {key}", "symbol": symbol,
            "exchange": "NSE", "category": "Equity",
        }, who="a")
        check(f"asset {key} created", status == 201, str(data)[:160])
        stock_ids[key] = (data.get("stock") or data.get("asset") or {}).get("stock_id")
    check("both assets have ids", all(stock_ids.values()), str(stock_ids))

    print("\n== buying at recorded prices ==")
    status, data = trade("BUY", stock_ids["one"], 10, 100, D1)
    check("buy 10 @ 100 recorded", status in (200, 201), str(data)[:160])
    status, data = trade("BUY", stock_ids["two"], 5, 200, D1)
    check("buy 5 @ 200 recorded", status in (200, 201), str(data)[:160])

    status, txs = req("GET", f"/api/transactions?portfolio_id={portfolio_id}")
    buys = [t for t in txs.get("transactions", []) if t.get("transaction_type") == "BUY"]
    check("purchase prices are stored, not inferred",
          sorted(float(t["price_per_share"]) for t in buys) == [100.0, 200.0], str(buys)[:200])
    check("purchase date recorded",
          all(str(t["transaction_date"])[:10] == D1 for t in buys), str(buys)[:200])

    print("\n== missing prices ==")
    status, v = valuation(D1)
    check("valuation returned", status == 200, str(v)[:200])
    check("both holdings counted in investment", v.get("totalInvestment") == 2000, str(v.get("totalInvestment")))
    check("missing prices across multiple holdings", v.get("assetsNeedingPrice") == 2, str(v.get("assetsNeedingPrice")))
    check("valuation marked incomplete", v.get("valuationComplete") is False)
    check("current valuation Not Available when prices missing", v.get("currentValuation") is None)
    check("returns hidden when incomplete", v.get("totalReturns") is None and v.get("returnsPercentage") is None)

    print("\n== first price and partial completeness ==")
    status, data = price(stock_ids["one"], 120, D1)
    check("first price saved", status == 201, str(data)[:160])
    status, v = valuation(D1)
    check("one asset still needs a price", v.get("assetsNeedingPrice") == 1, str(v.get("assetsNeedingPrice")))
    check("partial valuation is reported but not as complete",
          v.get("pricedValuation") == 1200 and v.get("currentValuation") is None,
          str((v.get("pricedValuation"), v.get("currentValuation"))))
    check("returns still hidden", v.get("totalReturns") is None)

    print("\n== complete valuation ==")
    status, data = price(stock_ids["two"], 210, D2)
    check("second price saved", status == 201, str(data)[:160])
    status, v = valuation(D2)
    check("historical investment is 2000", v.get("totalInvestment") == 2000, str(v.get("totalInvestment")))
    check("historical valuation is 2250", v.get("currentValuation") == 2250, str(v.get("currentValuation")))
    check("historical returns are 250", v.get("totalReturns") == 250, str(v.get("totalReturns")))
    check("historical returns percentage is 12.5", v.get("returnsPercentage") == 12.5,
          str(v.get("returnsPercentage")))
    check("valuation marked complete", v.get("valuationComplete") is True)
    check("holdings show per-asset values", len(v.get("holdings", [])) == 2)

    print("\n== later price must not rewrite earlier valuation ==")
    status, data = price(stock_ids["one"], 150, D3)
    check("later-dated price saved", status == 201, str(data)[:160])
    status, before = valuation(D2)
    check("earlier date still uses its own price", before.get("currentValuation") == 2250,
          str(before.get("currentValuation")))
    status, later = valuation(D3)
    check("later date uses the newer price", later.get("currentValuation") == 2550,
          str(later.get("currentValuation")))
    check("later date returns 550", later.get("totalReturns") == 550, str(later.get("totalReturns")))
    status, earliest = valuation(D1)
    check("D1 remains incomplete after later prices", earliest.get("currentValuation") is None)

    print("\n== append-only price history ==")
    status, hist = req("GET", f"/api/prices/history/{stock_ids['one']}")
    entries = hist.get("history", [])
    check("two price entries retained", len(entries) == 2, str(entries)[:200])
    check("first price unchanged", [float(e["price"]) for e in entries] == [120.0, 150.0],
          str(entries)[:200])
    check("dates preserved", [e["date"] for e in entries] == [D1, D3], str(entries)[:200])
    status, vh = req("GET", f"/api/valuation/portfolio/{portfolio_id}/history")
    check("valuation history has recorded dates", len(vh.get("history", [])) == 3,
          str(vh.get("history"))[:250])
    check("incomplete historical date is flagged",
          any(not h["complete"] and h["date"] == D1 for h in vh.get("history", [])),
          str(vh.get("history"))[:250])

    print("\n== current valuation ==")
    status, v = valuation()
    check("current investment is 2000", v.get("totalInvestment") == 2000)
    check("current valuation is 2550", v.get("currentValuation") == 2550, str(v.get("currentValuation")))
    check("current returns are 550", v.get("totalReturns") == 550)
    check("last price date recorded", v.get("lastPriceDate") == D3, str(v.get("lastPriceDate")))

    print("\n== partial selling ==")
    status, data = trade("SELL", stock_ids["one"], 4, 180, D3)
    check("partial sale recorded", status in (200, 201), str(data)[:160])
    status, v = valuation()
    holding = next((h for h in v["holdings"] if h["stockId"] == stock_ids["one"]), {})
    check("partial sale leaves 6 units", holding.get("quantity") == 6, str(holding)[:200])
    check("cost basis reduced to 600", holding.get("totalInvestment") == 600, str(holding)[:200])
    check("realized P&L tracked separately", v.get("realizedPnl") == 320, str(v.get("realizedPnl")))
    check("current investment after partial sale is 1600", v.get("totalInvestment") == 1600)

    print("\n== price changes never alter trade history ==")
    status, data = price(stock_ids["one"], 160, TODAY)
    check("new current price saved", status == 201, str(data)[:160])
    status, txs = req("GET", f"/api/transactions?portfolio_id={portfolio_id}")
    prices = sorted(float(t["price_per_share"]) for t in txs.get("transactions", []))
    check("all recorded trade prices unchanged", prices == [100.0, 180.0, 200.0], str(prices))
    check("trade count preserved", len(txs.get("transactions", [])) == 3)
    status, v = valuation()
    check("valuation uses new price only", v.get("currentValuation") == 2010,
          str(v.get("currentValuation")))

    print("\n== complete selling ==")
    status, data = trade("SELL", stock_ids["one"], 6, 190, D3)
    check("complete sale recorded", status in (200, 201), str(data)[:160])
    status, v = valuation()
    check("fully sold asset removed from holdings",
          all(h["stockId"] != stock_ids["one"] for h in v.get("holdings", [])))
    check("realized P&L accumulates", v.get("realizedPnl") == 860, str(v.get("realizedPnl")))
    check("transaction history preserved after full sale",
          len(req("GET", f"/api/transactions?portfolio_id={portfolio_id}")[1].get("transactions", [])) == 4)
    status, historical = valuation(D2)
    check("historical valuation still shows the asset before it was sold",
          historical.get("currentValuation") == 2250, str(historical.get("currentValuation")))

    print("\n== dividends and zero investment ==")
    status, data = req("POST", "/api/dividends", {
        "portfolio_id": portfolio_id, "stock_id": stock_ids["two"],
        "dividend_per_share": 2, "eligible_shares": 5, "payment_date": D3,
    })
    check("dividend recorded", status in (200, 201), str(data)[:160])
    status, v = valuation()
    check("dividends tracked separately", v.get("dividendIncome") == 10, str(v.get("dividendIncome")))
    status, zero = valuation(pid=empty_portfolio_id)
    check("zero investment handled", zero.get("totalInvestment") == 0 and
          zero.get("zeroInvestment") is True and zero.get("totalReturns") is None, str(zero)[:220])

    print("\n== validation and isolation ==")
    status, data = valuation(TODAY, who="b")
    check("other investor cannot read valuation", status == 404, str(data)[:120])
    # Swap tokens so the following write is attempted by the other investor.
    tokens["a"], tokens["b"] = tokens["b"], tokens["a"]
    status, data = req("PUT", "/api/prices", {"stock_id": stock_ids["two"], "price": 999,
                                             "valuation_date": TODAY})
    check("other investor cannot change price", status in (400, 404), str(data)[:120])
    tokens["a"], tokens["b"] = tokens["b"], tokens["a"]

    tomorrow = (date.today() + timedelta(days=1)).isoformat()
    status, data = valuation(tomorrow)
    check("future valuation date rejected", status == 400, str(data)[:120])
    status, data = valuation("not-a-date")
    check("invalid valuation date rejected", status == 400, str(data)[:120])
    status, data = trade("SELL", stock_ids["two"], 100, 210, TODAY)
    check("oversell rejected", status == 400, str(data)[:120])
    status, v = valuation()
    check("holding unchanged after rejected oversell",
          any(h["stockId"] == stock_ids["two"] and h["quantity"] == 5 for h in v.get("holdings", [])))

    print(f"\nPart 2 valuation tests: {PASS} passed, {FAIL} failed")
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
