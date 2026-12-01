from flask import Blueprint, request, jsonify
from auth import auth_required
from db import query

watchlist_bp = Blueprint("watchlist", __name__)

@watchlist_bp.route("", methods=["GET"])
@auth_required
def list_watchlist():
    rows = query("""SELECT w.*, s.symbol, c.company_name, mp.price AS current_price,
                            mp.valuation_date AS price_date, s.exchange, s.asset_category,
                            s.amfi_code, s.scheme_name, s.amc_name, s.scheme_plan,
                            s.scheme_option, s.scheme_category, s.scheme_subcategory,
                            s.reference_nav, s.reference_nav_date, s.reference_source,
                            s.is_investable,
                            CASE WHEN mp.price IS NULL THEN 'NOT_UPDATED' ELSE 'MANUAL' END AS price_source
                     FROM watchlist w
                     JOIN stock s ON s.stock_id=w.stock_id
                     JOIN company c ON c.company_id=s.company_id
                     LEFT JOIN manual_price mp
                       ON mp.investor_id=w.investor_id AND mp.stock_id=w.stock_id
                     WHERE w.investor_id=%s ORDER BY w.watchlist_id DESC""", (request.investor_id,))
    for row in rows or []:
        row["priceDisplay"] = "Not Updated" if row["current_price"] is None else f"₹{float(row['current_price']):,.2f}"
        row["referenceNavDisplay"] = ("Not published" if row["reference_nav"] is None
                                      else f"₹{float(row['reference_nav']):,.4f}")
    return jsonify({"watchlist": rows or []})

@watchlist_bp.route("", methods=["POST"])
@auth_required
def add_watchlist():
    data = request.get_json() or {}
    stock_id = data.get("stock_id")
    if not stock_id:
        return jsonify({"error": "stock_id required"}), 400
    try:
        query("INSERT INTO watchlist (investor_id, stock_id) VALUES (%s,%s)", (request.investor_id, stock_id), commit=True)
    except Exception as e:
        return jsonify({"error": str(e)}), 400
    return jsonify({"success": True}), 201

@watchlist_bp.route("/<int:stock_id>", methods=["DELETE"])
@auth_required
def remove_watchlist(stock_id):
    query("DELETE FROM watchlist WHERE investor_id=%s AND stock_id=%s", (request.investor_id, stock_id), commit=True)
    return jsonify({"deleted": True})
