"""Manual current-price management and append-only date-wise price history.

Current prices are entered by an investor, scoped to that investor, and never
derived from purchase price or seeded/simulated catalogue values.
"""
from datetime import date, datetime

from flask import Blueprint, request, jsonify

from auth import auth_required
from db import get_db, query

price_bp = Blueprint("prices", __name__)


def price_display(value):
    return "Not Updated" if value is None else f"₹{float(value):,.2f}"


def owns_stock(investor_id, stock_id):
    return bool(query("""SELECT 1 FROM holding h
                         JOIN portfolio p ON p.portfolio_id=h.portfolio_id
                         WHERE p.investor_id=%s AND h.stock_id=%s LIMIT 1""",
                      (investor_id, stock_id), fetchone=True))


def owns_portfolio(investor_id, portfolio_id):
    return bool(query("SELECT 1 FROM portfolio WHERE portfolio_id=%s AND investor_id=%s",
                      (portfolio_id, investor_id), fetchone=True))


def save_price_entry(investor_id, stock_id, price, valuation_date):
    """Append one entry and advance the investor's latest price when appropriate."""
    conn = get_db()
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute("""INSERT INTO manual_price_history
                       (investor_id, stock_id, price, valuation_date, updated_by, recorded_at)
                       VALUES (%s,%s,%s,%s,%s,NOW())""",
                    (investor_id, stock_id, price, valuation_date, investor_id))
        entry_id = cur.lastrowid
        cur.execute("SELECT price, valuation_date FROM manual_price WHERE investor_id=%s AND stock_id=%s",
                    (investor_id, stock_id))
        current = cur.fetchone()
        if not current:
            cur.execute("""INSERT INTO manual_price
                           (investor_id, stock_id, price, valuation_date, updated_by, recorded_at, updated_at)
                           VALUES (%s,%s,%s,%s,%s,NOW(),NOW())""",
                        (investor_id, stock_id, price, valuation_date, investor_id))
        elif valuation_date >= current["valuation_date"]:
            cur.execute("""UPDATE manual_price SET price=%s, valuation_date=%s,
                           updated_by=%s, updated_at=NOW()
                           WHERE investor_id=%s AND stock_id=%s""",
                        (price, valuation_date, investor_id, investor_id, stock_id))
        conn.commit()
        cur.execute("""SELECT price, valuation_date, recorded_at, updated_at
                       FROM manual_price WHERE investor_id=%s AND stock_id=%s""",
                    (investor_id, stock_id))
        latest = cur.fetchone()
        return entry_id, latest
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close(); conn.close()


@price_bp.route("/portfolio/<int:portfolio_id>", methods=["GET"])
@auth_required
def portfolio_prices(portfolio_id):
    """Latest manually entered price for every asset the investor holds."""
    if not owns_portfolio(request.investor_id, portfolio_id):
        return jsonify({"error": "Portfolio not found"}), 404
    rows = query("""SELECT h.stock_id, h.quantity, h.average_buy_price,
                           s.symbol, s.exchange, s.asset_category,
                           c.company_name AS name,
                           mp.price AS current_price, mp.valuation_date,
                           mp.recorded_at, mp.updated_by,
                           inv.name AS entered_by,
                           fp.first_purchase_date, fp.first_purchase_price
                    FROM holding h
                    JOIN stock s ON s.stock_id=h.stock_id
                    JOIN company c ON c.company_id=s.company_id
                    LEFT JOIN manual_price mp
                      ON mp.investor_id=%s AND mp.stock_id=h.stock_id
                    LEFT JOIN investor inv ON inv.investor_id=mp.updated_by
                    LEFT JOIN (
                      SELECT portfolio_id, stock_id,
                             MIN(transaction_date) AS first_purchase_date,
                             SUBSTRING_INDEX(GROUP_CONCAT(price_per_share ORDER BY transaction_date), ',', 1)
                               AS first_purchase_price
                      FROM transaction WHERE transaction_type='BUY'
                      GROUP BY portfolio_id, stock_id
                    ) fp ON fp.portfolio_id=h.portfolio_id AND fp.stock_id=h.stock_id
                    WHERE h.portfolio_id=%s
                    ORDER BY c.company_name, s.symbol""",
                 (request.investor_id, portfolio_id)) or []
    out = []
    for r in rows:
        price = r["current_price"]
        r["first_purchase_price"] = float(r["first_purchase_price"]) if r["first_purchase_price"] is not None else None
        r["priceDisplay"] = price_display(price)
        r["priceSource"] = "MANUAL" if price is not None else "NOT_UPDATED"
        r["currentValue"] = None if price is None else float(price) * float(r["quantity"])
        r["unrealizedPnl"] = (None if price is None else
                              float(price - r["average_buy_price"]) * float(r["quantity"]))
        out.append(r)
    return jsonify({"holdings": out,
                    "note": "Not Updated means no manually recorded price exists for this asset."})


@price_bp.route("", methods=["PUT"])
@auth_required
def update_current_price():
    """Append a price entry and update the investor's latest price for an asset."""
    data = request.get_json() or {}
    try:
        stock_id = int(data.get("stock_id"))
    except (TypeError, ValueError):
        return jsonify({"error": "stock_id is required"}), 400
    try:
        price = float(data.get("price"))
    except (TypeError, ValueError):
        return jsonify({"error": "A numeric price is required"}), 400
    if price <= 0 or price > 100000000:
        return jsonify({"error": "price must be between 0 and 100,000,000"}), 400

    raw_date = str(data.get("valuation_date") or "").strip()
    try:
        valuation_date = date.fromisoformat(raw_date)
    except ValueError:
        return jsonify({"error": "valuation_date must be in YYYY-MM-DD format"}), 400
    if valuation_date > date.today():
        return jsonify({"error": "valuation_date cannot be in the future"}), 400

    if not owns_stock(request.investor_id, stock_id):
        return jsonify({"error": "Asset not found in your portfolios"}), 404

    try:
        entry_id, latest = save_price_entry(request.investor_id, stock_id, price, valuation_date)
    except Exception as exc:
        return jsonify({"error": f"Could not save price: {exc}"}), 400

    if latest:
        latest["priceDisplay"] = price_display(latest["price"])
    return jsonify({
        "message": "Current price saved",
        "entry": {"price_entry_id": entry_id, "price": price, "valuation_date": valuation_date.isoformat()},
        "latest": latest,
    }), 201


@price_bp.route("/history/<int:stock_id>", methods=["GET"])
@auth_required
def price_history(stock_id):
    """All prices this investor entered for an asset, optionally on one date."""
    selected = (request.args.get("date") or "").strip()
    params = [request.investor_id, stock_id]
    where = ""
    if selected:
        try:
            date.fromisoformat(selected)
        except ValueError:
            return jsonify({"error": "date must be in YYYY-MM-DD format"}), 400
        where = " AND mph.valuation_date=%s"
        params.append(selected)

    if not owns_stock(request.investor_id, stock_id) and not query(
            "SELECT 1 FROM manual_price_history WHERE investor_id=%s AND stock_id=%s LIMIT 1",
            (request.investor_id, stock_id), fetchone=True):
        return jsonify({"error": "Asset not found in your records"}), 404

    rows = query(f"""SELECT mph.price_entry_id, mph.price, mph.valuation_date AS date,
                            mph.recorded_at, inv.name AS entered_by
                     FROM manual_price_history mph
                     JOIN investor inv ON inv.investor_id=mph.updated_by
                     WHERE mph.investor_id=%s AND mph.stock_id=%s{where}
                     ORDER BY mph.valuation_date, mph.price_entry_id""",
                 tuple(params)) or []
    for r in rows:
        r["priceDisplay"] = price_display(r["price"])
    return jsonify({"history": rows, "available": bool(rows), "selectedDate": selected or None,
                    "message": None if rows else "Not Available"})


@price_bp.route("/portfolio/<int:portfolio_id>/history", methods=["GET"])
@auth_required
def portfolio_valuation_history(portfolio_id):
    """Date-wise portfolio valuation from recorded manual prices only."""
    if not owns_portfolio(request.investor_id, portfolio_id):
        return jsonify({"error": "Portfolio not found"}), 404
    # Delegate to the valuation engine so this legacy endpoint reports the same
    # investment/returns/completeness figures as /api/valuation.
    from routes.valuation_routes import compute_valuation
    dates = query("""SELECT DISTINCT mph.valuation_date AS price_date
                     FROM manual_price_history mph
                     JOIN holding h ON h.stock_id=mph.stock_id
                     WHERE h.portfolio_id=%s AND mph.investor_id=%s
                     ORDER BY mph.valuation_date""",
                  (portfolio_id, request.investor_id)) or []
    rows = []
    previous = None
    for d in dates:
        v = compute_valuation(request.investor_id, portfolio_id, d["price_date"])
        if not v:
            continue
        current = v["pricedValuation"]
        rows.append({
            "date": v["asOf"], "value": current,
            "investment": v["totalInvestment"],
            "unrealizedReturns": v["totalReturns"],
            "returnsPercentage": v["returnsPercentage"],
            "complete": v["valuationComplete"],
            "assetsNeedingPrice": v["assetsNeedingPrice"],
            "change": None if previous is None else round(current - previous, 2),
            "changePct": (None if not previous else round((current - previous) / previous * 100, 2)),
        })
        previous = current
    return jsonify({"history": rows,
                    "note": "Only dates with manually recorded prices are shown. "
                            "Incomplete dates are marked as incomplete."})
