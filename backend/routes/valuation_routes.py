"""Portfolio valuation from real transactions and manually recorded prices.

Every number in this module comes from data the investor actually recorded:
BUY/SELL transactions for cost basis and holdings, and manual_price_history for
prices. Missing prices stay missing - they are never replaced with zero, the
purchase price, a reference NAV, or a simulated value.
"""
from datetime import date
from decimal import Decimal, ROUND_HALF_UP

from flask import Blueprint, request, jsonify

from auth import auth_required
from db import query
from deletion_service import fetch_transactions, replay

valuation_bp = Blueprint("valuation", __name__)

TWO_PLACES = Decimal("0.01")


def _money(value):
    if value is None:
        return None
    return float(Decimal(value).quantize(TWO_PLACES, rounding=ROUND_HALF_UP))


def _parse_date(value, field):
    try:
        return date.fromisoformat(str(value).strip())
    except (TypeError, ValueError):
        return None


def _latest_prices(investor_id, as_of):
    """Last manually entered price on or before a date, per asset.

    A price labelled with a later date is deliberately ignored, so a historical
    valuation can never see a price that did not apply on the selected date.
    """
    rows = query("""SELECT stock_id, price, valuation_date
                    FROM manual_price_history
                    WHERE investor_id=%s AND valuation_date<=%s
                    ORDER BY stock_id, valuation_date, price_entry_id""",
                 (investor_id, as_of)) or []
    latest = {}
    for row in rows:
        latest[row["stock_id"]] = row
    return latest


def _positions_from_replay(result):
    return [{
        "stock_id": p["stock_id"], "quantity": p["quantity"], "cost": p["cost"],
        "symbol": p["symbol"], "exchange": p["exchange"], "name": p["name"],
        "sector": p["sector"], "asset_category": p["asset_category"],
    } for p in result["positions"].values()]


def _open_replay_cursor():
    from db import get_db
    conn = get_db()
    return conn, conn.cursor(dictionary=True)


def _historical_holdings(investor_id, portfolio_id, as_of):
    """Rebuild holdings and cost basis from active trades on or before a date."""
    conn, cur = _open_replay_cursor()
    try:
        result = replay(fetch_transactions(cur, portfolio_id, before=as_of))
        return _positions_from_replay(result), result["realized"]
    finally:
        cur.close(); conn.close()


def _current_holdings(investor_id, portfolio_id):
    """Current holdings also come from active trades, never stale stored P&L."""
    conn, cur = _open_replay_cursor()
    try:
        result = replay(fetch_transactions(cur, portfolio_id))
        return _positions_from_replay(result), result["realized"]
    finally:
        cur.close(); conn.close()


def compute_valuation(investor_id, portfolio_id, as_of):
    """Calculate one portfolio's valuation. Returns plain JSON-safe values."""
    portfolio = query("""SELECT portfolio_id, portfolio_name
                         FROM portfolio WHERE portfolio_id=%s AND investor_id=%s""",
                      (portfolio_id, investor_id), fetchone=True)
    if not portfolio:
        return None

    is_current = as_of >= date.today()
    if is_current:
        positions, realized = _current_holdings(investor_id, portfolio_id)
    else:
        positions, realized = _historical_holdings(investor_id, portfolio_id, as_of)
    prices = _latest_prices(investor_id, as_of)

    holdings = []
    total_investment = Decimal("0")
    priced_value = Decimal("0")
    priced_count = 0
    last_price_date = None
    last_recorded_at = None
    for pos in positions:
        qty = pos["quantity"]
        cost = pos["cost"]
        total_investment += cost
        price_row = prices.get(pos["stock_id"])
        price = Decimal(price_row["price"]) if price_row else None
        value = qty * price if price is not None else None
        profit = value - cost if value is not None else None
        profit_pct = ((profit / cost * 100) if profit is not None and cost > 0 else None)
        if price is not None:
            priced_value += value
            priced_count += 1
            if last_price_date is None or price_row["valuation_date"] > last_price_date:
                last_price_date = price_row["valuation_date"]
        holdings.append({
            "stockId": pos["stock_id"], "symbol": pos["symbol"], "exchange": pos["exchange"],
            "name": pos["name"], "sector": pos["sector"], "assetCategory": pos["asset_category"],
            "quantity": float(qty), "averageBuyPrice": _money(cost / qty),
            "totalInvestment": _money(cost),
            "currentPrice": _money(price),
            "priceDate": price_row["valuation_date"].isoformat() if price_row else None,
            "currentValuation": _money(value),
            "profitLoss": _money(profit),
            "profitLossPercentage": _money(profit_pct),
            "needsPrice": price is None,
            "priceSource": "MANUAL" if price is not None else "NOT_UPDATED",
            "priceDisplay": "Not Updated" if price is None else f"₹{float(price):,.2f}",
        })

    missing = len(holdings) - priced_count
    complete = missing == 0
    zero_investment = total_investment == 0
    current_value = _money(priced_value) if complete else None
    total_returns = (_money(priced_value - total_investment)
                     if complete and not zero_investment else None)
    returns_pct = (_money((priced_value - total_investment) / total_investment * 100)
                   if complete and not zero_investment else None)

    dividend_row = query("""SELECT COALESCE(SUM(dividend_amount),0) AS total
                            FROM dividend WHERE portfolio_id=%s AND payment_date<=%s""",
                         (portfolio_id, as_of), fetchone=True)

    recorded = query("""SELECT MAX(mph.valuation_date) AS price_date,
                               MAX(mph.recorded_at) AS recorded_at
                        FROM manual_price_history mph
                        JOIN holding h ON h.stock_id=mph.stock_id
                        JOIN portfolio p ON p.portfolio_id=h.portfolio_id
                        WHERE p.portfolio_id=%s AND mph.investor_id=%s AND mph.valuation_date<=%s""",
                     (portfolio_id, investor_id, as_of), fetchone=True) or {}
    if recorded.get("recorded_at"):
        last_recorded_at = str(recorded["recorded_at"])[:10]

    return {
        "portfolioId": portfolio_id,
        "portfolioName": portfolio["portfolio_name"],
        "asOf": as_of.isoformat(),
        "isCurrent": is_current,
        "holdingCount": len(holdings),
        "pricedHoldingCount": priced_count,
        "assetsNeedingPrice": missing,
        "totalInvestment": _money(total_investment),
        "currentValuation": current_value,
        "pricedValuation": _money(priced_value),
        "totalReturns": total_returns,
        "returnsPercentage": returns_pct,
        "valuationComplete": complete,
        "zeroInvestment": zero_investment,
        "realizedPnl": _money(realized),
        "dividendIncome": _money(dividend_row["total"] if dividend_row else 0),
        "lastPriceDate": (str(recorded["price_date"])[:10] if recorded.get("price_date") else None),
        "lastValuationUpdateDate": last_recorded_at,
        "holdings": holdings,
        "explanation": (
            "No investments recorded yet." if not holdings else
            "Valuation is incomplete: update the missing asset prices." if not complete else
            "Returns are unrealised profit or loss at your latest recorded prices."
        ),
        "note": "Only manually recorded prices and actual BUY/SELL transactions are used.",
    }


@valuation_bp.route("/portfolio/<int:portfolio_id>", methods=["GET"])
@auth_required
def portfolio_valuation(portfolio_id):
    """Current or selected-date valuation, scoped to the signed-in investor."""
    raw = (request.args.get("as_of") or request.args.get("date") or "").strip()
    if raw:
        as_of = _parse_date(raw, "as_of")
        if as_of is None:
            return jsonify({"error": "as_of must be in YYYY-MM-DD format"}), 400
        if as_of > date.today():
            return jsonify({"error": "as_of cannot be in the future"}), 400
    else:
        as_of = date.today()
    result = compute_valuation(request.investor_id, portfolio_id, as_of)
    if result is None:
        return jsonify({"error": "Portfolio not found"}), 404
    return jsonify(result)


@valuation_bp.route("/portfolio/<int:portfolio_id>/history", methods=["GET"])
@auth_required
def portfolio_valuation_history(portfolio_id):
    """Valuation on every date that has an actual recorded price."""
    if not query("SELECT 1 FROM portfolio WHERE portfolio_id=%s AND investor_id=%s",
                 (portfolio_id, request.investor_id), fetchone=True):
        return jsonify({"error": "Portfolio not found"}), 404
    rows = query("""SELECT DISTINCT mph.valuation_date AS price_date
                    FROM manual_price_history mph
                    JOIN holding h ON h.stock_id=mph.stock_id
                    WHERE h.portfolio_id=%s AND mph.investor_id=%s
                    ORDER BY mph.valuation_date""", (portfolio_id, request.investor_id)) or []
    history = []
    previous = None
    for row in rows:
        as_of = row["price_date"]
        valuation = compute_valuation(request.investor_id, portfolio_id, as_of)
        if not valuation:
            continue
        value = valuation["pricedValuation"]
        history.append({
            "date": as_of.isoformat(),
            "value": value,
            "investment": valuation["totalInvestment"],
            "unrealizedReturns": valuation["totalReturns"],
            "returnsPercentage": valuation["returnsPercentage"],
            "complete": valuation["valuationComplete"],
            "assetsNeedingPrice": valuation["assetsNeedingPrice"],
            "holdingCount": valuation["holdingCount"],
            "change": None if previous is None else _money(Decimal(value) - Decimal(previous)),
            "changePct": (None if not previous else
                          _money((Decimal(value) - Decimal(previous)) / Decimal(previous) * 100)),
        })
        previous = value
    return jsonify({"history": history,
                    "note": "Only dates with manually recorded prices are shown. "
                            "Incomplete dates are marked and never presented as complete returns."})
