"""Audited deletion helpers shared by transaction, asset and valuation routes.

The immutable transaction and price-history triggers stay installed. A mistaken
trade is hidden from active history by one append-only audit row; derived
holdings, invested amounts, average cost, realised P&L and valuations are always
rebuilt from the remaining active transactions.
"""
import json
from datetime import datetime, time
from decimal import Decimal, ROUND_HALF_UP

EPS = Decimal("0.00001")
FOUR = Decimal("0.0001")
TWO = Decimal("0.01")

ACTIVE_TX = """NOT EXISTS (
    SELECT 1 FROM transaction_deletion_audit d
    WHERE d.transaction_id=t.transaction_id
)"""


def d(value):
    return Decimal(str(value if value is not None else 0))


def money(value):
    return float(d(value).quantize(TWO, rounding=ROUND_HALF_UP))


def avg_money(value):
    if value is None:
        return None
    return float(d(value).quantize(FOUR, rounding=ROUND_HALF_UP))


def json_dump(value):
    return json.dumps(value, default=str, separators=(",", ":"))


def _end_of_day(value):
    if isinstance(value, datetime):
        return value
    return datetime.combine(value, time.max)


def fetch_transactions(cur, portfolio_id, stock_id=None, before=None):
    """Active transactions only, in the order the immutable ledger recorded them."""
    where = [ACTIVE_TX, "t.portfolio_id=%s"]
    params = [portfolio_id]
    if stock_id is not None:
        where.append("t.stock_id=%s")
        params.append(stock_id)
    if before is not None:
        where.append("t.transaction_date<=%s")
        params.append(_end_of_day(before))
    cur.execute(f"""SELECT t.transaction_id, t.portfolio_id, t.stock_id,
                           t.transaction_type, t.quantity, t.price_per_share,
                           t.brokerage, t.transaction_date, t.sip_id,
                           t.reference, t.notes, t.realized_pnl,
                           s.symbol, s.exchange, s.asset_category,
                           c.company_name, c.sector
                    FROM transaction t
                    JOIN stock s ON s.stock_id=t.stock_id
                    JOIN company c ON c.company_id=s.company_id
                    WHERE {' AND '.join(where)}
                    ORDER BY DATE(t.transaction_date), t.transaction_id""", tuple(params))
    return cur.fetchall() or []


def validate_new_trade(cur, portfolio_id, stock_id, txn_type, quantity,
                       price_per_share, brokerage, transaction_date, symbol=None):
    """Check a prospective trade against the full chronological ledger.

    Same-date trades are ordered by transaction id, matching the database's
    auto-increment order. A new trade receives the next id, so it is applied
    after existing trades recorded on the same date.

    Returns ``(error_message, calculation)``. Any new violation introduced by
    this trade blocks the insert, including an oversell on the selected date or
    a later SELL that would lose its units because of a backdated entry.
    """
    rows = fetch_transactions(cur, portfolio_id)
    existing_ids = {int(r["transaction_id"]) for r in rows}
    next_id = max(existing_ids, default=0) + 1
    candidate = {
        "transaction_id": next_id,
        "portfolio_id": portfolio_id,
        "stock_id": stock_id,
        "transaction_type": str(txn_type).upper(),
        "quantity": d(quantity),
        "price_per_share": d(price_per_share),
        "brokerage": d(brokerage),
        "transaction_date": transaction_date,
        "symbol": symbol,
    }
    trade_date = str(transaction_date)[:10]
    if candidate["transaction_type"] == "SELL":
        earlier = [r for r in rows
                   if (str(r["transaction_date"])[:10], int(r["transaction_id"]))
                   < (trade_date, next_id)]
        available = replay(earlier)["positions"].get(stock_id, {}).get("quantity", Decimal("0"))
        if candidate["quantity"] > available + EPS:
            return (f"You held only {available:f} units available on {trade_date}; "
                    f"not enough to sell {candidate['quantity']:g}"), None

    combined = rows + [candidate]
    combined.sort(key=lambda r: (str(r["transaction_date"])[:10], int(r["transaction_id"])))

    before = replay(rows)
    after = replay(combined)
    before_ids = {v["transactionId"] for v in before["violations"]}
    new_violations = [v for v in after["violations"]
                      if v["transactionId"] not in before_ids]
    if new_violations:
        own = [v for v in new_violations if v["transactionId"] == next_id]
        if own:
            return own[0]["message"], None
        first = new_violations[0]
        return (f"This backdated trade would invalidate a later SELL: {first['message']}"), None

    realized = after["txRealized"].get(next_id)
    return None, {
        "transactionId": next_id,
        "realizedPnl": money(realized) if realized is not None else None,
        "positions": after["positions"],
        "realizedTotal": money(after["realized"]),
    }


def replay(rows, ignore_id=None):
    """Rebuild cost basis, holdings and realised P&L from recorded trades."""
    positions = {}
    realized = Decimal("0")
    tx_realized = {}
    violations = []

    for row in rows:
        tx_id = row["transaction_id"]
        if ignore_id is not None and str(tx_id) == str(ignore_id):
            continue
        qty = d(row["quantity"])
        price = d(row["price_per_share"])
        brokerage = d(row.get("brokerage"))
        pos = positions.setdefault(row["stock_id"], {
            "stock_id": row["stock_id"], "quantity": Decimal("0"),
            "cost": Decimal("0"), "symbol": row.get("symbol"),
            "name": row.get("company_name"), "exchange": row.get("exchange"),
            "asset_category": row.get("asset_category"), "sector": row.get("sector"),
        })
        if row["transaction_type"] == "BUY":
            pos["quantity"] += qty
            pos["cost"] += qty * price + brokerage
            tx_realized[tx_id] = None
            continue

        available = pos["quantity"]
        if qty > available + EPS:
            violations.append({
                "transactionId": tx_id,
                "symbol": row.get("symbol"),
                "date": str(row["transaction_date"])[:10],
                "message": (f"The SELL of {qty:g} {row.get('symbol') or 'units'} on "
                            f"{str(row['transaction_date'])[:10]} would have only "
                            f"{available:f} units available after this deletion."),
            })
        sold = min(qty, available)
        if sold > 0:
            average = pos["cost"] / available
            pos["cost"] -= average * sold
            pos["quantity"] -= sold
            pnl = (price - average) * sold - brokerage
            realized += pnl
            tx_realized[tx_id] = pnl
        else:
            tx_realized[tx_id] = None
        if pos["quantity"] < EPS:
            pos["quantity"] = Decimal("0")
            pos["cost"] = Decimal("0")

    active_positions = {k: v for k, v in positions.items() if v["quantity"] > EPS}
    return {
        "positions": active_positions,
        "realized": realized,
        "txRealized": tx_realized,
        "violations": violations,
    }


def quantity_at(rows, stock_id, as_of):
    """Quantity held in a replay up to and including a dividend payment date."""
    cutoff = _end_of_day(as_of)
    relevant = [r for r in rows
                if r["stock_id"] == stock_id and r["transaction_date"] <= cutoff]
    return replay(relevant)["positions"].get(stock_id, {}).get("quantity", Decimal("0"))


def summary_of(result, stock_id=None):
    positions = result["positions"]
    if stock_id is not None:
        pos = positions.get(stock_id)
        positions = {stock_id: pos} if pos else {}
    items = []
    total = Decimal("0")
    for pos in positions.values():
        cost = pos["cost"]
        qty = pos["quantity"]
        total += cost
        items.append({
            "stockId": pos["stock_id"],
            "symbol": pos["symbol"],
            "name": pos["name"],
            "quantity": float(qty.quantize(FOUR, rounding=ROUND_HALF_UP)),
            "averageBuyPrice": avg_money(cost / qty) if qty > 0 else None,
            "investedAmount": money(cost),
        })
    return {
        "holdings": items,
        "investedAmount": money(total),
        "realizedPnl": money(result["realized"]),
        "holdingCount": len(items),
    }


def validate_transaction_deletion(cur, txn):
    """Explain every integrity rule that blocks deletion of this trade."""
    reasons = []
    dependencies = []
    rows = fetch_transactions(cur, txn["portfolio_id"])
    before = replay(rows)
    after = replay(rows, ignore_id=txn["transaction_id"])

    if txn.get("sip_id") is not None:
        reasons.append("This trade is a recorded SIP instalment. Deleting it would "
                       "make the SIP instalment history and its calculations inconsistent.")
        dependencies.append({
            "type": "SIP instalment", "count": 1,
            "alternative": ("Stop the SIP in the SIPs page if it is still active. Its "
                            "recorded instalments remain part of immutable history and "
                            "cannot be removed independently."),
        })

    before_violations = {v["transactionId"] for v in before["violations"]}
    new_violations = [v for v in after["violations"]
                      if v["transactionId"] not in before_violations]
    if new_violations:
        reasons.extend(v["message"] for v in new_violations)
        dependencies.append({"type": "Later SELL", "count": len(new_violations),
                             "alternative": "Delete the later SELL transaction first, then retry."})

    cur.execute("""SELECT dividend_id, eligible_shares, payment_date
                    FROM dividend WHERE portfolio_id=%s AND stock_id=%s
                    ORDER BY payment_date, dividend_id""",
                (txn["portfolio_id"], txn["stock_id"]))
    dividends = cur.fetchall() or []
    broke_dividend = []
    for dividend in dividends:
        eligible = d(dividend["eligible_shares"])
        before_qty = quantity_at(rows, txn["stock_id"], dividend["payment_date"])
        if before_qty + EPS < eligible:
            continue  # already inconsistent before this deletion; do not blame it
        after_qty = quantity_at(
            [r for r in rows if str(r["transaction_id"]) != str(txn["transaction_id"])],
            txn["stock_id"], dividend["payment_date"])
        if after_qty + EPS < eligible:
            broke_dividend.append(dividend)
    if broke_dividend:
        reasons.append(
            f"Deleting this trade would leave {len(broke_dividend)} dividend record(s) "
            "with more eligible units than the holding on the payment date.")
        dependencies.append({"type": "Dividend record", "count": len(broke_dividend),
                             "alternative": "Delete or update those dividend records first."})

    return {
        "canDelete": not reasons,
        "reasons": reasons,
        "dependencies": dependencies,
        "before": summary_of(before, txn["stock_id"]),
        "after": summary_of(after, txn["stock_id"]),
        "portfolioBefore": summary_of(before),
        "portfolioAfter": summary_of(after),
        "afterReplay": after,
    }


def transaction_preview(cur, txn):
    validation = validate_transaction_deletion(cur, txn)
    after = validation.pop("afterReplay")
    return {
        "canDelete": validation["canDelete"],
        "reasons": validation["reasons"],
        "dependencies": validation["dependencies"],
        "transaction": {
            "transactionId": txn["transaction_id"],
            "type": txn["transaction_type"],
            "symbol": txn.get("symbol"),
            "name": txn.get("company_name"),
            "quantity": float(txn["quantity"]),
            "pricePerShare": money(txn["price_per_share"]),
            "brokerage": money(txn["brokerage"]),
            "totalAmount": money(d(txn["quantity"]) * d(txn["price_per_share"])),
            "date": str(txn["transaction_date"])[:10],
            "reference": txn.get("reference"),
            "notes": txn.get("notes"),
            "sipId": txn.get("sip_id"),
        },
        "before": validation.pop("before"),
        "after": validation.pop("after"),
        "portfolioBefore": validation.pop("portfolioBefore"),
        "portfolioAfter": validation.pop("portfolioAfter"),
        "notice": ("The immutable transaction trigger stays installed. A deletion is "
                   "recorded in an audit table and the trade is hidden from active history."),
    }


def rebuild_holdings(cur, portfolio_id):
    """Replace derived holdings with the replay of remaining active trades."""
    rows = fetch_transactions(cur, portfolio_id)
    result = replay(rows)
    cur.execute("DELETE FROM holding WHERE portfolio_id=%s", (portfolio_id,))
    inserts = []
    for pos in result["positions"].values():
        qty = pos["quantity"]
        inserts.append((portfolio_id, pos["stock_id"], float(qty),
                        avg_money(pos["cost"] / qty)))
    if inserts:
        cur.executemany("""INSERT INTO holding
                           (portfolio_id, stock_id, quantity, average_buy_price)
                           VALUES (%s,%s,%s,%s)""", inserts)
    return summary_of(result)


def record_transaction_deletion(cur, txn, investor_id, reason, before, after):
    cur.execute("""INSERT INTO transaction_deletion_audit
                   (transaction_id, investor_id, portfolio_id, stock_id,
                    transaction_type, quantity, price_per_share, brokerage,
                    transaction_date, sip_id, reference, notes, reason,
                    deleted_by, deleted_at, before_summary, after_summary)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,NOW(),%s,%s)""",
                (txn["transaction_id"], investor_id, txn["portfolio_id"],
                 txn["stock_id"], txn["transaction_type"], txn["quantity"],
                 txn["price_per_share"], txn["brokerage"], txn["transaction_date"],
                 txn.get("sip_id"), txn.get("reference"), txn.get("notes"),
                 reason, investor_id, json_dump(before), json_dump(after)))
    return cur.lastrowid


def _count(cur, sql, params):
    cur.execute(sql, params)
    row = cur.fetchone() or {}
    return int((row.get("n") if isinstance(row, dict) else row[0]) or 0)


def asset_dependencies(cur, stock, investor_id):
    """List every reference that must be respected before deleting a custom asset."""
    stock_id = stock["stock_id"]
    queries = {
        "transaction": "SELECT COUNT(*) AS n FROM transaction WHERE stock_id=%s",
        "holding": "SELECT COUNT(*) AS n FROM holding WHERE stock_id=%s",
        "dividend": "SELECT COUNT(*) AS n FROM dividend WHERE stock_id=%s",
        "sip": "SELECT COUNT(*) AS n FROM sip WHERE stock_id=%s",
        "manual_price": "SELECT COUNT(*) AS n FROM manual_price WHERE stock_id=%s",
        "manual_price_history": "SELECT COUNT(*) AS n FROM manual_price_history WHERE stock_id=%s",
        "stock_price_history": "SELECT COUNT(*) AS n FROM stock_price_history WHERE stock_id=%s",
    }
    counts = {name: _count(cur, sql, (stock_id,)) for name, sql in queries.items()}

    own_watchlist = _count(
        cur, "SELECT COUNT(*) AS n FROM watchlist WHERE stock_id=%s AND investor_id=%s",
        (stock_id, investor_id))
    other_watchlist = _count(
        cur, "SELECT COUNT(*) AS n FROM watchlist WHERE stock_id=%s AND investor_id<>%s",
        (stock_id, investor_id))
    counts["watchlistOwn"] = own_watchlist
    counts["watchlistOther"] = other_watchlist

    reasons = []
    dependencies = []
    labels = {
        "transaction": ("Transaction history",
                        "The immutable trade ledger must keep this asset reference. Leave the "
                        "catalogue row in place; remove only your watchlist entry if that is your goal."),
        "holding": ("Current holding",
                    "This holding is derived from recorded trades. Leave the catalogue row in place "
                    "rather than removing the financial history behind it."),
        "dividend": ("Dividend record",
                     "Dividend records must keep their asset. Leave the catalogue row in place."),
        "sip": ("SIP plan", "The SIP plan must keep its scheme reference. Leave the catalogue row in place."),
        "manual_price": ("Current manual price",
                         "Recorded prices are immutable. Leave the catalogue row in place."),
        "manual_price_history": ("Price history",
                                 "Price history entries are immutable. Leave the catalogue row in place."),
        "stock_price_history": ("Catalogue price history",
                                "Historical catalogue rows must remain. Leave this row in place."),
    }
    for key, (label, alternative) in labels.items():
        if counts[key]:
            reasons.append(f"{counts[key]} {label.lower()} record(s) reference this asset.")
            dependencies.append({"type": label, "count": counts[key],
                                 "alternative": alternative})
    if own_watchlist:
        dependencies.append({"type": "Your watchlist", "count": own_watchlist,
                             "alternative": "These entries will be removed with the asset."})
    if other_watchlist:
        reasons.append(f"{other_watchlist} watchlist entry/entry(s) belonging to other investors reference this asset.")
        dependencies.append({"type": "Other investors' watchlists", "count": other_watchlist,
                             "alternative": "Only the creator may delete this asset, and other users' lists must remain untouched."})

    if not stock.get("is_custom"):
        reasons.append("Official catalogue records are shared by every investor and cannot be deleted here.")
    elif stock.get("created_by_investor_id") is None:
        reasons.append("This custom asset was created before ownership tracking; its owner cannot be verified, so it is protected.")
    elif int(stock["created_by_investor_id"]) != int(investor_id):
        reasons.append("Only the investor who created this custom asset may delete it.")

    return {
        "counts": counts,
        "reasons": reasons,
        "dependencies": dependencies,
        "canDelete": not reasons,
    }


def asset_preview(cur, stock, investor_id):
    validation = asset_dependencies(cur, stock, investor_id)
    return {
        "canDelete": validation["canDelete"],
        "reasons": validation["reasons"],
        "dependencies": validation["dependencies"],
        "counts": validation["counts"],
        "asset": {
            "stockId": stock["stock_id"],
            "symbol": stock["symbol"],
            "name": stock.get("company_name"),
            "category": stock.get("asset_category"),
            "exchange": stock.get("exchange"),
            "isCustom": bool(stock.get("is_custom")),
            "createdByInvestorId": stock.get("created_by_investor_id"),
        },
        "notice": ("Deleting a custom asset removes only its catalogue row and your own "
                   "watchlist entries. Financial history is never cascaded away."),
    }


def delete_custom_asset(cur, stock, investor_id, reason):
    """Delete an unreferenced custom asset. Caller owns the database transaction."""
    validation = asset_dependencies(cur, stock, investor_id)
    if not validation["canDelete"]:
        return None, validation
    cur.execute("DELETE FROM watchlist WHERE stock_id=%s AND investor_id=%s",
                (stock["stock_id"], investor_id))
    cur.execute("""INSERT INTO asset_deletion_audit
                   (stock_id, symbol, company_name, asset_category, exchange,
                    created_by_investor_id, deleted_by, deleted_at, reason, dependencies)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,NOW(),%s,%s)""",
                (stock["stock_id"], stock["symbol"], stock.get("company_name"),
                 stock.get("asset_category"), stock.get("exchange"),
                 stock.get("created_by_investor_id"), investor_id, reason,
                 json_dump(validation["dependencies"])))
    audit_id = cur.lastrowid
    cur.execute("DELETE FROM stock WHERE stock_id=%s", (stock["stock_id"],))
    return {"deletionId": audit_id, "counts": validation["counts"]}, validation
