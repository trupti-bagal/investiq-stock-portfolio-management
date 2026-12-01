from flask import Blueprint, request, jsonify
from auth import auth_required
from db import query
from routes.valuation_routes import compute_valuation
from datetime import date

portfolio_bp = Blueprint("portfolio", __name__)

@portfolio_bp.route("", methods=["GET"])
@auth_required
def list_portfolios():
    rows = query("SELECT * FROM portfolio WHERE investor_id=%s ORDER BY portfolio_id", (request.investor_id,))
    return jsonify({"portfolios": rows or []})

@portfolio_bp.route("", methods=["POST"])
@auth_required
def create_portfolio():
    data = request.get_json() or {}
    name = (data.get("portfolio_name") or "").strip()
    description = data.get("description")
    if not name:
        return jsonify({"error": "portfolio_name is required"}), 400
    try:
        query("INSERT INTO portfolio (investor_id, portfolio_name, description) VALUES (%s,%s,%s)",
              (request.investor_id, name, description), commit=True)
    except Exception as e:
        return jsonify({"error": str(e)}), 400
    row = query("SELECT * FROM portfolio WHERE investor_id=%s AND portfolio_name=%s", (request.investor_id, name), fetchone=True)
    return jsonify({"portfolio": row}), 201

@portfolio_bp.route("/<int:portfolio_id>", methods=["GET"])
@auth_required
def get_portfolio(portfolio_id):
    p = query("SELECT * FROM portfolio WHERE portfolio_id=%s AND investor_id=%s", (portfolio_id, request.investor_id), fetchone=True)
    if not p:
        return jsonify({"error": "Portfolio not found"}), 404
    holdings = query("""
        SELECT h.*, s.symbol, s.exchange, s.asset_category, s.is_custom,
               c.company_name, c.sector,
               mp.price AS current_price, mp.valuation_date,
               mp.recorded_at AS price_recorded_at, inv.name AS price_entered_by,
               CASE WHEN mp.price IS NULL THEN 'NOT_UPDATED' ELSE 'MANUAL' END AS price_source
        FROM holding h
        JOIN stock s ON s.stock_id=h.stock_id
        JOIN company c ON c.company_id=s.company_id
        LEFT JOIN manual_price mp
          ON mp.investor_id=%s AND mp.stock_id=h.stock_id
        LEFT JOIN investor inv ON inv.investor_id=mp.updated_by
        WHERE h.portfolio_id=%s
    """, (request.investor_id, portfolio_id))
    summary = query("SELECT * FROM v_investor_portfolio_summary WHERE portfolio_id=%s", (portfolio_id,), fetchone=True)
    if summary:
        priced_cost = sum(float(h["average_buy_price"]) * float(h["quantity"])
                          for h in (holdings or []) if h["current_price"] is not None)
        has_prices = int(summary.get("priced_holding_count") or 0) > 0
        if not has_prices:
            # A missing manual price means "Not Available", never a zero or cost-based valuation.
            summary["current_value"] = None
            summary["unrealized_pnl"] = None
            summary["valuation_complete"] = False
            summary["returnsPct"] = None
        else:
            summary["valuation_complete"] = not int(summary.get("unpriced_holding_count") or 0)
            summary["returnsPct"] = (round(float(summary["unrealized_pnl"]) / priced_cost * 100, 2)
                                     if priced_cost else None)
    dividends = query("""SELECT COALESCE(SUM(dividend_amount),0) AS income, COUNT(*) AS count
                         FROM dividend WHERE portfolio_id=%s""", (portfolio_id,), fetchone=True)
    sips = query("""SELECT COUNT(*) AS count, COALESCE(SUM(amount),0) AS monthly
                    FROM sip WHERE investor_id=%s AND status='ACTIVE'""", (request.investor_id,), fetchone=True)
    valuation = compute_valuation(request.investor_id, portfolio_id, date.today())
    if summary and valuation:
        # The SQL view stores realised P&L at trade time. An audited deletion
        # changes later SELL figures, so use the replayed value everywhere.
        summary["realized_pnl"] = valuation["realizedPnl"] or 0
    return jsonify({"portfolio": p, "holdings": holdings or [], "summary": summary,
                    "valuation": valuation, "dividends": dividends, "sips": sips})

@portfolio_bp.route("/<int:portfolio_id>/history", methods=["GET"])
@auth_required
def portfolio_history(portfolio_id):
    """Daily valuation from recorded price snapshots only (no invented history)."""
    p = query("SELECT portfolio_id FROM portfolio WHERE portfolio_id=%s AND investor_id=%s",
              (portfolio_id, request.investor_id), fetchone=True)
    if not p:
        return jsonify({"error": "Portfolio not found"}), 404
    rows = query("""SELECT price_date AS date, SUM(value_at_recorded_closes) AS value
                    FROM v_current_holding_price_history WHERE portfolio_id=%s
                    GROUP BY price_date ORDER BY price_date""", (portfolio_id,))
    return jsonify({"history": rows or [], "note": "Only dates with recorded price snapshots are shown."})


@portfolio_bp.route("/<int:portfolio_id>", methods=["DELETE"])
@auth_required
def delete_portfolio(portfolio_id):
    p = query("SELECT portfolio_id FROM portfolio WHERE portfolio_id=%s AND investor_id=%s", (portfolio_id, request.investor_id), fetchone=True)
    if not p:
        return jsonify({"error": "Portfolio not found"}), 404
    # prevent deleting if holdings/transactions exist
    tx = query("SELECT COUNT(*) AS c FROM transaction WHERE portfolio_id=%s", (portfolio_id,), fetchone=True)
    if tx and tx["c"] > 0:
        return jsonify({"error": "Cannot delete portfolio with transactions"}), 400
    query("DELETE FROM portfolio WHERE portfolio_id=%s", (portfolio_id,), commit=True)
    return jsonify({"deleted": True})
