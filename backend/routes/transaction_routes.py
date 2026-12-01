from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP

from flask import Blueprint, request, jsonify
from auth import auth_required
from db import get_db
from deletion_service import (
    fetch_transactions, replay, transaction_preview, validate_transaction_deletion,
    validate_new_trade, record_transaction_deletion, rebuild_holdings, money,
)

transaction_bp = Blueprint("transaction", __name__)


def _owns_portfolio(cur, portfolio_id, investor_id):
    cur.execute("SELECT portfolio_id FROM portfolio WHERE portfolio_id=%s AND investor_id=%s",
                (portfolio_id, investor_id))
    return cur.fetchone() is not None


def _get_owned_transaction(cur, transaction_id, investor_id):
    """Fetch a transaction only when its portfolio belongs to this investor."""
    cur.execute("""SELECT t.*, s.symbol, c.company_name, p.investor_id
                    FROM transaction t
                    JOIN stock s ON s.stock_id=t.stock_id
                    JOIN company c ON c.company_id=s.company_id
                    JOIN portfolio p ON p.portfolio_id=t.portfolio_id
                    WHERE t.transaction_id=%s AND p.investor_id=%s
                      AND NOT EXISTS (SELECT 1 FROM transaction_deletion_audit d
                                      WHERE d.transaction_id=t.transaction_id)""",
                (transaction_id, investor_id))
    return cur.fetchone()


def _reason_from_body():
    reason = (request.get_json(silent=True) or {}).get("reason")
    return str(reason or "").strip()[:500] or None


@transaction_bp.route("", methods=["GET"])
@auth_required
def list_transactions():
    """Transaction history with search/date/type/asset filters and ownership checks."""
    portfolio_id = request.args.get("portfolio_id")
    search = (request.args.get("search") or "").strip()
    txn_type = (request.args.get("type") or "").upper()
    date_from = request.args.get("dateFrom")
    date_to = request.args.get("dateTo")
    category = request.args.get("category")
    where = ["p.investor_id=%s",
             "NOT EXISTS (SELECT 1 FROM transaction_deletion_audit d "
             "WHERE d.transaction_id=t.transaction_id)"]
    params = [request.investor_id]
    if portfolio_id:
        where.append("t.portfolio_id=%s"); params.append(portfolio_id)
    if search:
        where.append("(s.symbol LIKE %s OR c.company_name LIKE %s)")
        params += [f"%{search}%", f"%{search}%"]
    if txn_type in ("BUY", "SELL"):
        where.append("t.transaction_type=%s"); params.append(txn_type)
    if date_from:
        where.append("DATE(t.transaction_date)>=%s"); params.append(date_from)
    if date_to:
        where.append("DATE(t.transaction_date)<=%s"); params.append(date_to)
    if category:
        where.append("s.asset_category=%s"); params.append(category)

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
        rows = cur.fetchall()
        # Realised P&L is recalculated from the remaining active trades, so an
        # audited deletion changes later SELL figures without editing history.
        by_portfolio = {}
        for row in rows:
            by_portfolio.setdefault(row["portfolio_id"], []).append(row)
        for portfolio_id, visible in by_portfolio.items():
            recalculated = replay(fetch_transactions(cur, portfolio_id))
            for row in visible:
                if row["transaction_type"] == "SELL":
                    row["realized_pnl"] = money(
                        recalculated["txRealized"].get(row["transaction_id"]) or 0)
                else:
                    row["realized_pnl"] = None
        return jsonify({"transactions": rows, "total": len(rows)})
    finally:
        cur.close(); conn.close()


@transaction_bp.route("", methods=["POST"])
@auth_required
def create_transaction():
    data = request.get_json() or {}
    portfolio_id = data.get("portfolio_id")
    stock_id = data.get("stock_id")
    txn_type = (data.get("transaction_type") or "").upper()
    quantity = data.get("quantity")
    price = data.get("price_per_share")
    brokerage = data.get("brokerage", 0) or 0
    reference = str(data.get("reference") or "").strip()[:120] or None
    notes = str(data.get("notes") or "").strip()[:500] or None
    if not portfolio_id or not stock_id or txn_type not in ("BUY", "SELL"):
        return jsonify({"error": "portfolio_id, stock_id and transaction_type (BUY/SELL) are required"}), 400
    try:
        quantity = float(quantity)
    except (TypeError, ValueError):
        return jsonify({"error": "quantity must be a number"}), 400
    if quantity <= 0:
        return jsonify({"error": "quantity must be positive"}), 400
    try:
        brokerage = float(brokerage)
    except (TypeError, ValueError):
        return jsonify({"error": "brokerage must be a number"}), 400
    if brokerage < 0:
        return jsonify({"error": "brokerage cannot be negative"}), 400

    txn_date = None
    if data.get("transaction_date") or data.get("date"):
        try:
            txn_date = datetime.strptime(str(data.get("transaction_date") or data.get("date"))[:10],
                                         "%Y-%m-%d").date().isoformat()
        except ValueError:
            return jsonify({"error": "date must be YYYY-MM-DD"}), 400

    conn = get_db()
    cur = conn.cursor(dictionary=True)
    try:
        if not _owns_portfolio(cur, portfolio_id, request.investor_id):
            return jsonify({"error": "Portfolio not found"}), 404
        cur.execute("SELECT stock_id, is_investable, asset_category FROM stock WHERE stock_id=%s",
                    (stock_id,))
        stock = cur.fetchone()
        if not stock:
            return jsonify({"error": "Asset not found"}), 404
        if not stock["is_investable"]:
            return jsonify({"error": "This reference instrument cannot be traded (indices and forex pairs are for tracking only)"}), 400
        if price in (None, ""):
            return jsonify({"error": "Enter the actual price paid or received; no price is assumed"}), 400
        try:
            price = float(price)
        except (TypeError, ValueError):
            return jsonify({"error": "price_per_share must be a number"}), 400
        if price <= 0:
            return jsonify({"error": "price_per_share must be positive"}), 400

        unit_price = Decimal(str(price)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        fee = Decimal(str(brokerage)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        effective_date = txn_date or datetime.now().date().isoformat()

        # Validate against the whole chronological ledger, not just today's
        # holding snapshot. This permits backdated trades while still blocking
        # an oversell on the selected date or any later SELL it would break.
        validation_error, calculation = validate_new_trade(
            cur, portfolio_id, stock_id, txn_type, quantity, unit_price, fee,
            effective_date, symbol=stock.get("symbol"))
        if validation_error:
            return jsonify({"error": validation_error}), 400

        proc = "sp_buy_transaction" if txn_type == "BUY" else "sp_sell_transaction"
        cur.callproc(proc, (portfolio_id, stock_id, quantity, float(unit_price), txn_date, float(fee)))
        result = None
        for r in cur.stored_results():
            rows = r.fetchall()
            if rows:
                result = rows[0]
        if result and (reference is not None or notes is not None):
            cur.execute("UPDATE `transaction` SET reference=%s, notes=%s WHERE transaction_id=%s",
                        (reference, notes, result["transaction_id"]))
        # Derived holdings are always rebuilt from the immutable ledger in date
        # order, so an older trade cannot leave a stale quantity or average cost.
        rebuild_holdings(cur, portfolio_id)
        if result:
            cur.execute("""SELECT transaction_id, total_amount, realized_pnl,
                                  transaction_date, reference, notes
                           FROM `transaction` WHERE transaction_id=%s""",
                        (result["transaction_id"],))
            result = cur.fetchone()
            if result:
                # The stored column is a legacy snapshot; the API reports the
                # replayed figure for this trade after the backdated insert.
                result["realized_pnl"] = calculation["realizedPnl"] if txn_type == "SELL" else None
                result["holdingsRebuilt"] = True
        conn.commit()
        return jsonify({"success": True, "result": result,
                        "message": f"{txn_type} recorded"}), 201
    except Exception as exc:
        conn.rollback()
        return jsonify({"error": str(exc)}), 400
    finally:
        cur.close(); conn.close()


@transaction_bp.route("/<int:transaction_id>/deletion-preview", methods=["GET"])
@auth_required
def preview_delete_transaction(transaction_id):
    """Details, integrity checks and before/after figures for the confirmation dialog."""
    conn = get_db()
    cur = conn.cursor(dictionary=True)
    try:
        txn = _get_owned_transaction(cur, transaction_id, request.investor_id)
        if not txn:
            return jsonify({"error": "Transaction not found"}), 404
        return jsonify(transaction_preview(cur, txn))
    finally:
        cur.close(); conn.close()


@transaction_bp.route("/<int:transaction_id>", methods=["DELETE"])
@auth_required
def delete_transaction(transaction_id):
    """Audited soft-delete of a mistaken BUY/SELL, then rebuild derived state.

    The BEFORE DELETE trigger is deliberately left installed: this endpoint never
    issues DELETE against the transaction table. It writes one audit row and
    rebuilds holdings from the remaining active transactions.
    """
    reason = _reason_from_body()
    conn = get_db()
    cur = conn.cursor(dictionary=True)
    try:
        txn = _get_owned_transaction(cur, transaction_id, request.investor_id)
        if not txn:
            return jsonify({"error": "Transaction not found"}), 404

        validation = validate_transaction_deletion(cur, txn)
        if not validation["canDelete"]:
            return jsonify({
                "error": "Deletion blocked to protect financial data integrity",
                "reasons": validation["reasons"],
                "dependencies": validation["dependencies"],
                "canDelete": False,
            }), 409

        before = validation["before"]
        after = validation["after"]
        portfolio_before = validation["portfolioBefore"]
        portfolio_after = validation["portfolioAfter"]
        audit_id = record_transaction_deletion(
            cur, txn, request.investor_id, reason, before, after)
        holding_summary = rebuild_holdings(cur, txn["portfolio_id"])
        conn.commit()

        return jsonify({
            "deleted": True,
            "auditId": audit_id,
            "transactionId": transaction_id,
            "transaction": {
                "type": txn["transaction_type"], "symbol": txn["symbol"],
                "quantity": float(txn["quantity"]),
                "pricePerShare": money(txn["price_per_share"]),
                "date": str(txn["transaction_date"])[:10],
            },
            "before": before,
            "after": after,
            "portfolioBefore": portfolio_before,
            "portfolioAfter": portfolio_after,
            "holdings": holding_summary,
            "message": ("Transaction removed from active history. Holdings, invested "
                        "amount, average cost, realised P&L and valuations were recalculated."),
        })
    except Exception as exc:
        conn.rollback()
        return jsonify({"error": str(exc)}), 400
    finally:
        cur.close(); conn.close()
