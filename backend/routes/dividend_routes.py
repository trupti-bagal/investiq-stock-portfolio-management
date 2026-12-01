from datetime import datetime

from flask import Blueprint, request, jsonify
from auth import auth_required
from db import get_db, query

dividend_bp = Blueprint("dividend", __name__)
DIVIDEND_TYPES = {"DIVIDEND", "IDCW", "INTERIM", "FINAL", "BONUS", "OTHER"}


def _owns_portfolio(portfolio_id, investor_id):
    row = query("SELECT portfolio_id FROM portfolio WHERE portfolio_id=%s AND investor_id=%s",
                (portfolio_id, investor_id), fetchone=True)
    return row is not None


def _stock_exists(stock_id):
    return query("SELECT stock_id FROM stock WHERE stock_id=%s", (stock_id,), fetchone=True) is not None


def _date(value, field, required=True):
    if not value:
        if required:
            raise ValueError(f"{field} is required")
        return None
    return datetime.strptime(str(value)[:10], "%Y-%m-%d").date().isoformat()


def _fmt(row):
    if not row:
        return row
    row["dividendAmount"] = float(row["dividend_amount"] or 0)
    row["dividendType"] = row.get("dividend_type") or "DIVIDEND"
    row["notes"] = row.get("notes") or None
    return row


@dividend_bp.route("", methods=["GET"])
@auth_required
def list_dividends():
    where = ["p.investor_id=%s"]
    params = [request.investor_id]

    portfolio_id = request.args.get("portfolio_id")
    if portfolio_id:
        if not _owns_portfolio(portfolio_id, request.investor_id):
            return jsonify({"error": "Portfolio not found"}), 404
        where.append("d.portfolio_id=%s")
        params.append(portfolio_id)
    stock_id = request.args.get("stock_id")
    if stock_id:
        where.append("d.stock_id=%s")
        params.append(stock_id)
    dividend_type = request.args.get("type")
    if dividend_type and dividend_type.upper() in DIVIDEND_TYPES:
        where.append("d.dividend_type=%s")
        params.append(dividend_type.upper())
    try:
        date_from = _date(request.args.get("dateFrom"), "dateFrom", required=False)
        date_to = _date(request.args.get("dateTo"), "dateTo", required=False)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    if date_from:
        where.append("d.payment_date>=%s")
        params.append(date_from)
    if date_to:
        where.append("d.payment_date<=%s")
        params.append(date_to)
    if date_from and date_to and date_from > date_to:
        return jsonify({"error": "dateFrom cannot be after dateTo"}), 400

    rows = query(f"""SELECT d.*, s.symbol, c.company_name
                     FROM dividend d
                     JOIN stock s ON s.stock_id=d.stock_id
                     JOIN company c ON c.company_id=s.company_id
                     JOIN portfolio p ON p.portfolio_id=d.portfolio_id
                     WHERE {' AND '.join(where)}
                     ORDER BY d.payment_date DESC, d.dividend_id DESC""",
                 tuple(params))
    return jsonify({"dividends": [_fmt(row) for row in rows or []]})


def _parse(data, partial=False):
    values = {}
    if not partial or "stock_id" in data:
        try:
            values["stock_id"] = int(data.get("stock_id"))
        except (TypeError, ValueError):
            raise ValueError("Select a valid asset")
    if not partial or "portfolio_id" in data:
        try:
            values["portfolio_id"] = int(data.get("portfolio_id"))
        except (TypeError, ValueError):
            raise ValueError("portfolio_id is required")
    if not partial or "dividend_per_share" in data:
        try:
            values["dividend_per_share"] = float(data.get("dividend_per_share"))
        except (TypeError, ValueError):
            raise ValueError("Dividend per unit must be a number")
        if values["dividend_per_share"] < 0:
            raise ValueError("Dividend per unit cannot be negative")
    if not partial or "eligible_shares" in data:
        try:
            values["eligible_shares"] = float(data.get("eligible_shares"))
        except (TypeError, ValueError):
            raise ValueError("Eligible quantity must be a number")
        if values["eligible_shares"] <= 0:
            raise ValueError("Eligible quantity must be greater than zero")
    if not partial or "payment_date" in data:
        values["payment_date"] = _date(data.get("payment_date"), "Payment date")
    dividend_type = (data.get("dividend_type") or data.get("type") or "DIVIDEND").upper()
    if dividend_type not in DIVIDEND_TYPES:
        raise ValueError("Invalid dividend type")
    if not partial or "dividend_type" in data or "type" in data:
        values["dividend_type"] = dividend_type
    notes = data.get("notes")
    if not partial or notes is not None:
        values["notes"] = str(notes).strip()[:500] or None
    return values


@dividend_bp.route("", methods=["POST"])
@auth_required
def create_dividend():
    try:
        values = _parse(request.get_json() or {})
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    if not _owns_portfolio(values["portfolio_id"], request.investor_id):
        return jsonify({"error": "Portfolio not found"}), 404
    if not _stock_exists(values["stock_id"]):
        return jsonify({"error": "Asset not found"}), 404
    conn = get_db()
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute("""INSERT INTO dividend
                 (stock_id, portfolio_id, dividend_per_share, eligible_shares,
                  dividend_type, notes, payment_date)
                 VALUES (%s,%s,%s,%s,%s,%s,%s)""",
              (values["stock_id"], values["portfolio_id"], values["dividend_per_share"],
               values["eligible_shares"], values["dividend_type"], values["notes"],
               values["payment_date"]))
        dividend_id = cur.lastrowid
        conn.commit()
        cur.execute("SELECT * FROM dividend WHERE dividend_id=%s", (dividend_id,))
        return jsonify({"dividend": _fmt(cur.fetchone()), "message": "Dividend recorded"}), 201
    except Exception as exc:
        conn.rollback()
        return jsonify({"error": str(exc)}), 400
    finally:
        cur.close(); conn.close()


@dividend_bp.route("/<int:dividend_id>", methods=["GET"])
@auth_required
def get_dividend(dividend_id):
    row = query("""SELECT d.*, s.symbol, c.company_name FROM dividend d
                   JOIN stock s ON s.stock_id=d.stock_id
                   JOIN company c ON c.company_id=s.company_id
                   JOIN portfolio p ON p.portfolio_id=d.portfolio_id
                   WHERE d.dividend_id=%s AND p.investor_id=%s""",
                (dividend_id, request.investor_id), fetchone=True)
    if not row:
        return jsonify({"error": "Dividend not found"}), 404
    return jsonify({"dividend": _fmt(row)})


@dividend_bp.route("/<int:dividend_id>", methods=["PUT"])
@auth_required
def update_dividend(dividend_id):
    existing = query("""SELECT d.* FROM dividend d
                        JOIN portfolio p ON p.portfolio_id=d.portfolio_id
                        WHERE d.dividend_id=%s AND p.investor_id=%s""",
                     (dividend_id, request.investor_id), fetchone=True)
    if not existing:
        return jsonify({"error": "Dividend not found"}), 404
    try:
        values = _parse(request.get_json() or {}, partial=True)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    if "portfolio_id" in values and not _owns_portfolio(values["portfolio_id"], request.investor_id):
        return jsonify({"error": "Portfolio not found"}), 404
    if "stock_id" in values and not _stock_exists(values["stock_id"]):
        return jsonify({"error": "Asset not found"}), 404
    if not values:
        return jsonify({"error": "No fields to update"}), 400
    assignments = ", ".join(f"{key}=%s" for key in values)
    try:
        query(f"UPDATE dividend SET {assignments} WHERE dividend_id=%s",
              tuple(list(values.values()) + [dividend_id]), commit=True)
    except Exception as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({"dividend": _fmt(query("SELECT * FROM dividend WHERE dividend_id=%s",
                                          (dividend_id,), fetchone=True)),
                    "message": "Dividend updated"})


@dividend_bp.route("/<int:dividend_id>", methods=["DELETE"])
@auth_required
def delete_dividend(dividend_id):
    existing = query("""SELECT d.dividend_id FROM dividend d
                        JOIN portfolio p ON p.portfolio_id=d.portfolio_id
                        WHERE d.dividend_id=%s AND p.investor_id=%s""",
                     (dividend_id, request.investor_id), fetchone=True)
    if not existing:
        return jsonify({"error": "Dividend not found"}), 404
    query("DELETE FROM dividend WHERE dividend_id=%s", (dividend_id,), commit=True)
    return jsonify({"deleted": True, "message": "Dividend deleted"})
