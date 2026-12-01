"""Scoped CSV exports for the signed-in investor.

Every query joins back to the investor's own portfolio or SIP rows, and all
values are bound parameters. The export never includes tokens, password hashes
or other investors' records.
"""
import csv
import datetime as dt
import io

from flask import Blueprint, Response, jsonify, request, send_file

from auth import auth_required
from db import get_db, query
from deletion_service import ACTIVE_TX, fetch_transactions, money, replay
from sip_calculation import month_sequence
from report_service import build_report
import io

export_bp = Blueprint("exports", __name__)


def _date_text(value):
    if value is None:
        return ""
    if isinstance(value, (dt.datetime, dt.date)):
        return value.strftime("%Y-%m-%d")
    return str(value)[:10]


def _cell(value):
    """CSV cell with spreadsheet-formula injection neutralised for text."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "Yes" if value else "No"
    if isinstance(value, (dt.datetime, dt.date)):
        return _date_text(value)
    if isinstance(value, (int, float)):
        return str(value)
    text = str(value)
    if text[:1] in ("=", "+", "-", "@"):
        return "'" + text
    return text


def _csv_response(filename, headers, rows):
    buffer = io.StringIO(newline="")
    buffer.write("\ufeff")
    writer = csv.writer(buffer)
    writer.writerow(headers)
    for row in rows:
        writer.writerow([_cell(value) for value in row])
    response = Response(buffer.getvalue(), mimetype="text/csv; charset=utf-8")
    response.headers["Content-Disposition"] = f'attachment; filename="{filename}"'
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


def _requested_portfolio():
    raw = request.args.get("portfolio_id") or request.args.get("portfolioId")
    if not raw:
        return None, None
    try:
        portfolio_id = int(raw)
    except (TypeError, ValueError):
        return None, (jsonify({"error": "Invalid portfolio"}), 400)
    owned = query("SELECT portfolio_id FROM portfolio WHERE portfolio_id=%s AND investor_id=%s",
                  (portfolio_id, request.investor_id), fetchone=True)
    if not owned:
        return None, (jsonify({"error": "Portfolio not found"}), 404)
    return portfolio_id, None


@export_bp.route("/transactions", methods=["GET"])
@auth_required
def export_transactions():
    portfolio_id, error = _requested_portfolio()
    if error:
        return error
    where = ["p.investor_id=%s", ACTIVE_TX]
    params = [request.investor_id]
    if portfolio_id is not None:
        where.append("t.portfolio_id=%s")
        params.append(portfolio_id)
    search = (request.args.get("search") or "").strip()
    txn_type = (request.args.get("type") or "").upper()
    date_from = request.args.get("dateFrom")
    date_to = request.args.get("dateTo")
    category = request.args.get("category")
    if search:
        where.append("(s.symbol LIKE %s OR c.company_name LIKE %s)")
        params += [f"%{search}%", f"%{search}%"]
    if txn_type in ("BUY", "SELL"):
        where.append("t.transaction_type=%s")
        params.append(txn_type)
    if date_from:
        where.append("DATE(t.transaction_date)>=%s")
        params.append(date_from)
    if date_to:
        where.append("DATE(t.transaction_date)<=%s")
        params.append(date_to)
    if category:
        where.append("s.asset_category=%s")
        params.append(category)

    conn = get_db()
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute(f"""SELECT t.*, s.symbol, s.exchange, s.asset_category, c.company_name
                        FROM transaction t
                        JOIN stock s ON s.stock_id=t.stock_id
                        JOIN company c ON c.company_id=s.company_id
                        JOIN portfolio p ON p.portfolio_id=t.portfolio_id
                        WHERE {' AND '.join(where)}
                        ORDER BY t.transaction_date DESC, t.transaction_id DESC""", tuple(params))
        records = cur.fetchall() or []
        recalculated = {}
        for record in records:
            recalculated.setdefault(record["portfolio_id"], replay(fetch_transactions(cur, record["portfolio_id"])))
        rows = []
        for record in records:
            realised = None
            if record["transaction_type"] == "SELL":
                realised = money(recalculated[record["portfolio_id"]]["txRealized"].get(record["transaction_id"]) or 0)
            rows.append([
                _date_text(record.get("transaction_date")), record["transaction_type"],
                record.get("company_name"), record.get("symbol"), record.get("asset_category"),
                record.get("exchange"), record.get("quantity"), record.get("price_per_share"),
                record.get("brokerage"), record.get("total_amount"), realised,
                record.get("sip_id") or "", record.get("reference"), record.get("notes"),
            ])
    finally:
        cur.close()
        conn.close()

    return _csv_response("investiq-transactions.csv", [
        "Date", "Type", "Asset", "Symbol", "Category", "Exchange", "Quantity",
        "Price per unit (INR)", "Fees (INR)", "Total (INR)", "Realised P&L (INR)",
        "SIP record", "Reference", "Notes",
    ], rows)


@export_bp.route("/holdings", methods=["GET"])
@auth_required
def export_holdings():
    portfolio_id, error = _requested_portfolio()
    if error:
        return error
    where = ["p.investor_id=%s"]
    params = [request.investor_id]
    if portfolio_id is not None:
        where.append("h.portfolio_id=%s")
        params.append(portfolio_id)
    records = query(f"""SELECT p.portfolio_name, h.quantity, h.average_buy_price,
                        s.symbol, s.exchange, s.asset_category, c.company_name,
                        mp.price AS current_price, mp.valuation_date
                        FROM holding h
                        JOIN portfolio p ON p.portfolio_id=h.portfolio_id
                        JOIN stock s ON s.stock_id=h.stock_id
                        JOIN company c ON c.company_id=s.company_id
                        LEFT JOIN manual_price mp
                          ON mp.investor_id=p.investor_id AND mp.stock_id=h.stock_id
                        WHERE {' AND '.join(where)}
                        ORDER BY c.company_name, s.symbol""", tuple(params), fetchall=True) or []
    rows = []
    for record in records:
        quantity = float(record["quantity"] or 0)
        average = float(record["average_buy_price"] or 0)
        price = record.get("current_price")
        current_value = quantity * float(price) if price is not None else None
        unrealised = (float(price) - average) * quantity if price is not None else None
        rows.append([
            record.get("portfolio_name"), record.get("company_name"), record.get("symbol"),
            record.get("asset_category"), record.get("exchange"), quantity, average,
            float(price) if price is not None else None, _date_text(record.get("valuation_date")),
            "Manually Updated" if price is not None else "Not Updated",
            money(current_value) if current_value is not None else None,
            money(unrealised) if unrealised is not None else None,
        ])
    return _csv_response("investiq-holdings.csv", [
        "Portfolio", "Asset", "Symbol", "Category", "Exchange", "Quantity",
        "Average cost (INR)", "Manual price (INR)", "Price date", "Price source",
        "Current value (INR)", "Unrealised P&L (INR)",
    ], rows)


@export_bp.route("/dividends", methods=["GET"])
@auth_required
def export_dividends():
    portfolio_id, error = _requested_portfolio()
    if error:
        return error
    where = ["p.investor_id=%s"]
    params = [request.investor_id]
    if portfolio_id is not None:
        where.append("d.portfolio_id=%s")
        params.append(portfolio_id)
    stock_id = request.args.get("stock_id")
    if stock_id:
        where.append("d.stock_id=%s")
        params.append(stock_id)
    dividend_type = request.args.get("type")
    if dividend_type:
        where.append("d.dividend_type=%s")
        params.append(dividend_type.upper())
    date_from = request.args.get("dateFrom")
    if date_from:
        where.append("DATE(d.payment_date)>=%s")
        params.append(date_from)
    date_to = request.args.get("dateTo")
    if date_to:
        where.append("DATE(d.payment_date)<=%s")
        params.append(date_to)
    records = query(f"""SELECT d.*, s.symbol, c.company_name, p.portfolio_name
                        FROM dividend d
                        JOIN portfolio p ON p.portfolio_id=d.portfolio_id
                        JOIN stock s ON s.stock_id=d.stock_id
                        JOIN company c ON c.company_id=s.company_id
                        WHERE {' AND '.join(where)}
                        ORDER BY d.payment_date DESC, d.dividend_id DESC""",
                    tuple(params), fetchall=True) or []
    rows = [[
        _date_text(record.get("payment_date")), record.get("portfolio_name"),
        record.get("company_name"), record.get("symbol"), record.get("dividend_type"),
        record.get("dividend_per_share"), record.get("eligible_shares"),
        record.get("dividend_amount"), record.get("notes"),
    ] for record in records]
    return _csv_response("investiq-dividends.csv", [
        "Payment date", "Portfolio", "Asset", "Symbol", "Type", "Per unit (INR)",
        "Eligible units", "Amount (INR)", "Notes",
    ], rows)


@export_bp.route("/sips", methods=["GET"])
@auth_required
def export_sips():
    records = query(f"""SELECT s.*, st.symbol, st.asset_category,
                       COALESCE(tx.instalments,0) AS instalments,
                       COALESCE(tx.units,0) AS units,
                       COALESCE(tx.invested,0) AS invested
                       FROM sip s
                       LEFT JOIN stock st ON st.stock_id=s.stock_id
                       LEFT JOIN (
                           SELECT sip_id,
                                  COUNT(DISTINCT DATE_FORMAT(transaction_date,'%Y-%m')) AS instalments,
                                  SUM(CASE WHEN transaction_type='BUY' THEN quantity
                                           ELSE -quantity END) AS units,
                                  SUM(CASE WHEN transaction_type='BUY' THEN quantity*price_per_share
                                           ELSE -quantity*price_per_share END) AS invested
                           FROM transaction t WHERE {ACTIVE_TX} GROUP BY sip_id
                       ) tx ON tx.sip_id=s.sip_id
                       WHERE s.investor_id=%s
                       ORDER BY s.start_date DESC, s.sip_id DESC""",
                    (request.investor_id,), fetchall=True) or []
    rows = []
    for record in records:
        months = month_sequence(record.get("start_date"), record.get("end_date"))
        scheduled = len(months)
        expected = float(record.get("amount") or 0) * scheduled
        states = query("""SELECT month, status FROM sip_instalment_state
                          WHERE sip_id=%s AND month<=%s""",
                       (record.get("sip_id"), months[-1] if months else "")) or []
        by_month = {str(row["month"])[:7]: str(row["status"]).upper() for row in states}
        paid = sum(1 for month in months if by_month.get(month) == "PAID")
        skipped = sum(1 for month in months if by_month.get(month) == "SKIPPED")
        failed = sum(1 for month in months if by_month.get(month) == "FAILED")
        actual = float(record.get("invested") or 0)
        rows.append([
            record.get("sip_id"), record.get("scheme_name"), record.get("symbol"),
            record.get("asset_category"), _date_text(record.get("start_date")),
            _date_text(record.get("end_date")), record.get("frequency"),
            record.get("amount"), record.get("status"),
            scheduled, money(expected), paid,
            record.get("instalments"), record.get("units"), money(actual),
            money(max(expected - actual, 0)), skipped, failed,
            str(record.get("next_instalment_date") or "")[:10],
            "Auto-generated months; payment confirmed manually — no bank mandate or auto-debit",
        ])
    return _csv_response("investiq-sip-plans.csv", [
        "SIP ID", "Scheme", "Asset", "Category", "Start date", "End date",
        "Frequency", "Monthly amount (INR)", "Status", "Scheduled instalments",
        "Expected investment (INR)", "Paid instalments", "Confirmed instalments",
        "Net units", "Amount paid (INR)", "Pending amount (INR)",
        "Skipped instalments", "Failed instalments", "Next instalment date", "Note",
    ], rows)


@export_bp.route("/sip-instalments", methods=["GET"])
@auth_required
def export_sip_instalments():
    records = query(f"""SELECT t.transaction_date, t.transaction_type, s.symbol, c.company_name,
                        t.quantity AS units, t.price_per_share AS nav, t.total_amount AS amount,
                        t.reference, t.notes, st.status AS payment_status,
                        st.nav_source AS nav_source
                        FROM transaction t
                        JOIN sip sp ON sp.sip_id=t.sip_id
                        JOIN stock s ON s.stock_id=t.stock_id
                        JOIN company c ON c.company_id=s.company_id
                        LEFT JOIN sip_instalment_state st
                          ON st.sip_id=t.sip_id
                         AND st.month=DATE_FORMAT(t.transaction_date,'%Y-%m')
                        WHERE sp.investor_id=%s AND {ACTIVE_TX}
                        ORDER BY t.transaction_date DESC, t.transaction_id DESC""",
                    (request.investor_id,), fetchall=True) or []
    rows = []
    for record in records:
        sign = 1 if record.get("transaction_type") == "BUY" else -1
        kind = ("Correction reversal" if record.get("transaction_type") == "SELL"
                else "Confirmed instalment")
        source = record.get("nav_source") or (
            "Legacy manual entry" if record.get("reference") and
            str(record["reference"]).upper().startswith("SIP-") and not record.get("nav_source")
            else "Manually recorded")
        rows.append([
            _date_text(record.get("transaction_date")), record.get("transaction_type"),
            record.get("company_name"), record.get("symbol"), sign * float(record["units"]),
            record.get("nav"), sign * float(record["amount"]),
            record.get("payment_status"), source, record.get("reference"), record.get("notes"), kind,
        ])
    return _csv_response("investiq-sip-history.csv", [
        "Date", "Type", "Asset", "Symbol", "Signed units", "Official NAV (INR)",
        "Signed amount (INR)", "Payment status", "NAV source", "Reference", "Notes", "Record type",
    ], rows)


@export_bp.route("/portfolio-report", methods=["GET"])
@auth_required
def export_portfolio_report():
    """Generate and download a PDF portfolio analytics report for the signed-in investor."""
    portfolio_id, error = _requested_portfolio()
    if error:
        return error
    try:
        pdf_bytes = build_report(request.investor_id, portfolio_id)
    except Exception:
        import logging
        logging.exception("Portfolio report generation failed")
        return jsonify({"error": "Could not generate portfolio report"}), 500
    filename = "investiq-portfolio-report.pdf"
    return send_file(io.BytesIO(pdf_bytes), mimetype="application/pdf",
                    as_attachment=True, download_name=filename)
