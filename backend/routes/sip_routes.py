"""SIP tracking - one automatic monthly timeline, explicit confirmations, no guessing.

The user chooses a scheme, monthly amount, start month/year and an optional end
date. Every calendar month is generated automatically; nothing is ever marked
paid without an explicit confirmation. For a confirmation the applicable official
NAV is fetched from AMFI (last published date for non-business days), and
``units = actual amount / applicable NAV``. If no official NAV exists, the month
stays Pending NAV with no units and no fabricated trade.

Confirmed instalments are ordinary BUY rows in the single immutable transaction
ledger with ``sip_id`` set, so holdings and returns are never counted twice.
Corrections append a reversing SELL and a replacement BUY; the original history
is retained. No bank payment or auto-debit is ever performed.
"""
import calendar
import logging
import re
import uuid
from datetime import date, datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP

from flask import Blueprint, request, jsonify
from auth import auth_required
from db import get_db, query
from deletion_service import validate_new_trade, rebuild_holdings
from amfi_nav_service import NavUnavailable, lookup_key, lookup_historical_nav, update_status
from sip_calculation import (add_month, installment_date, month_key, month_sequence,
                             parse_date, planned_month_sequence, summarize)

logger = logging.getLogger(__name__)
sip_bp = Blueprint("sips", __name__)
FREQUENCIES = {"WEEKLY", "MONTHLY", "QUARTERLY", "YEARLY"}
STATUSES = {"ACTIVE", "PAUSED", "STOPPED", "COMPLETED"}
TIMELINE_STATUSES = {"UPCOMING", "UNPAID", "PENDING", "PAID", "SKIPPED", "FAILED"}
NAV_STATUSES = {"NOT_LOOKED_UP", "PENDING_NAV", "FAILED_NAV", "AVAILABLE"}
NON_PAID = {"UPCOMING", "UNPAID", "PENDING", "SKIPPED", "FAILED"}

SIP_SELECT = """SELECT sip.*, s.symbol, s.asset_category, s.amfi_code,
                   s.scheme_name AS stock_scheme_name, s.scheme_plan AS stock_scheme_plan,
                   s.scheme_option AS stock_scheme_option, c.company_name AS stock_company_name,
                   s.reference_nav AS official_nav,
                   s.reference_nav_date AS official_nav_date, s.reference_source,
                   mp.price AS manual_price, mp.valuation_date AS manual_price_date
                   FROM sip
                   LEFT JOIN stock s ON s.stock_id=sip.stock_id
                   LEFT JOIN company c ON c.company_id=s.company_id
                   LEFT JOIN manual_price mp
                     ON mp.investor_id=sip.investor_id AND mp.stock_id=sip.stock_id"""

MONTH_RE = re.compile(r"^\d{4}-\d{2}$")
NAV_EXPLANATION = (
    "NAV is the official published value of one mutual-fund unit. "
    "Units = the amount actually paid ÷ the applicable NAV. For a weekend or "
    "holiday the last published NAV is used, with its real date shown."
)


def _friendly(exc, default):
    """Log internals server-side; never leak SQL or stack details to the client."""
    logger.exception("SIP request failed")
    return default


def _as_of_from_request():
    """Optional historical valuation date; today is used when it is absent."""
    raw = (request.args.get("asOfDate") or request.args.get("as_of")
           or request.args.get("date"))
    if not raw:
        return None
    try:
        selected = parse_date(raw)
    except ValueError as exc:
        raise ValueError("As-of date must be YYYY-MM-DD") from exc
    if selected > date.today():
        raise ValueError("A future valuation date cannot be selected")
    return selected


def _as_date(value, field, required=False):
    if not value:
        if required:
            raise ValueError(f"{field} is required")
        return None
    return datetime.strptime(str(value)[:10], "%Y-%m-%d").date().isoformat()


def _next_date(anchor, frequency):
    """Advance by the SIP frequency without inventing a payment."""
    current = date.fromisoformat(anchor)
    if frequency == "WEEKLY":
        return (current + timedelta(days=7)).isoformat()
    months = {"MONTHLY": 1, "QUARTERLY": 3, "YEARLY": 12}[frequency]
    index = current.month - 1 + months
    year = current.year + index // 12
    month = index % 12 + 1
    day = min(current.day, calendar.monthrange(year, month)[1])
    return date(year, month, day).isoformat()


def _month_add(month, delta=1):
    return add_month(month, delta)


def _start_day(sip):
    raw = str(sip.get("start_date") or "")
    match = re.match(r"^\d{4}-\d{2}-(\d{2})", raw)
    return int(match.group(1)) if match else 1


def _month_date(month, sip):
    return installment_date(month, sip.get("start_date") or "1900-01-01")


def _following_date(sip, month, txn_date):
    if sip.get("frequency") == "MONTHLY":
        following = _month_date(_month_add(month), sip)
    else:
        following = _next_date(txn_date, sip.get("frequency") or "MONTHLY")
    complete = False
    if sip.get("end_date") and following > str(sip["end_date"]):
        following = str(sip["end_date"])
        complete = True
    return following, complete


def _q4(value):
    return Decimal(str(value)).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)


def _units_for(amount, nav):
    """Units are always derived; they are never entered by the user."""
    return float(_q4(Decimal(str(amount)) / Decimal(str(nav))))


def _nav_row(sip):
    """Row shape used by the strict AMFI matcher, from the selected scheme."""
    return {
        "amfi_code": sip.get("amfi_code"),
        "scheme_name": sip.get("stock_scheme_name") or sip.get("scheme_name"),
        "company_name": sip.get("stock_company_name"),
        "scheme_plan": sip.get("stock_scheme_plan"),
        "scheme_option": sip.get("stock_scheme_option"),
    }


def _nav_key(sip):
    return lookup_key(_nav_row(sip))


def _latest_official_nav(sip, as_of=None):
    """Latest published NAV on or before as-of, from official sources only."""
    cutoff = as_of.isoformat() if as_of else None
    candidates = []
    official = sip.get("official_nav")
    official_date = str(sip.get("official_nav_date") or "")[:10]
    if official is not None and official_date and (not cutoff or official_date <= cutoff):
        candidates.append((official_date, float(official),
                           sip.get("reference_source") or "AMFI"))
    cache_sql = """SELECT nav, nav_date, source FROM nav_lookup_cache
                    WHERE lookup_key=%s"""
    cache_params = [_nav_key(sip)]
    if cutoff:
        cache_sql += " AND nav_date<=%s"
        cache_params.append(cutoff)
    cache_sql += " ORDER BY nav_date DESC LIMIT 1"
    cached = query(cache_sql, tuple(cache_params), fetchone=True)
    if cached and cached.get("nav") is not None:
        candidates.append((str(cached.get("nav_date") or "")[:10], float(cached["nav"]),
                            cached.get("source") or "AMFI"))
    if not candidates:
        return None, None, None
    nav_date, nav, source = max(candidates, key=lambda item: item[0])
    return nav, nav_date or None, source


def _state_map(sip_id, as_of=None):
    sql = "SELECT * FROM sip_instalment_state WHERE sip_id=%s"
    params = [sip_id]
    if as_of:
        sql += " AND month<=%s"
        params.append(as_of.strftime("%Y-%m"))
    rows = query(sql, tuple(params)) or []
    return {str(row["month"])[:7]: row for row in rows}


def _state_counts(sip_id, as_of=None):
    states = _state_map(sip_id, as_of)
    return {
        "pendingInstallments": sum(1 for r in states.values()
                                   if str(r.get("status")).upper() == "PENDING"
                                   or r.get("nav_status") == "PENDING_NAV"),
        "failedInstallments": sum(1 for r in states.values()
                                  if str(r.get("status")).upper() == "FAILED"
                                  or r.get("nav_status") == "FAILED_NAV"),
        "skippedInstallments": sum(1 for r in states.values()
                                   if str(r.get("status")).upper() == "SKIPPED"),
        "upcomingInstallments": sum(1 for r in states.values()
                                    if str(r.get("status")).upper() == "UPCOMING"),
        "paidInstallments": sum(1 for r in states.values()
                                if str(r.get("status")).upper() == "PAID"),
    }


def _enrich(row, as_of=None):
    """Signed ledger totals plus the latest official NAV, all source-labelled."""
    if not row:
        return row
    nav, nav_date, source = _latest_official_nav(row, as_of)
    row["officialNav"] = float(row["official_nav"]) if row.get("official_nav") is not None else None
    row["officialNavDate"] = row.get("official_nav_date")
    row["valuationNav"] = nav

    # The timeline is the single calculation path for both the detail card and
    # the month table, so the two can never disagree.
    timeline = _build_timeline(row, as_of)
    summary = timeline["summary"]
    row.update(summary)
    row["summary"] = summary
    row["instalments"] = summary["paidInstallments"]
    row["units"] = summary["totalUnits"]
    row["totalInvested"] = summary["actualInvested"]
    row["amountPaid"] = summary["actualInvested"]
    row["totalSipInvestment"] = summary["actualInvested"]
    row["accumulatedUnits"] = summary["totalUnits"]
    row["latestNav"] = nav
    row["latestNavDate"] = nav_date
    row["navDate"] = nav_date
    row["navSource"] = source
    row["currentValue"] = summary["currentValue"]
    row["returns"] = summary["profitLoss"]
    row["profitLoss"] = summary["profitLoss"]
    row["returnsPct"] = summary["returnPercentage"]
    row["returnPercentage"] = summary["returnPercentage"]
    row["nextInstalmentDate"] = row.get("next_instalment_date")
    row["sipStatus"] = row.get("status")
    row["asOfDate"] = summary["asOfDate"]
    row["amount"] = float(row["amount"])
    return row


def _fetch(cur, sip_id, investor_id=None, lock=False, as_of=None):
    if lock:
        cur.execute("SELECT sip_id FROM sip WHERE sip_id=%s AND investor_id=%s FOR UPDATE",
                    (sip_id, investor_id))
        if not cur.fetchone():
            return None
    sql = SIP_SELECT + " WHERE sip.sip_id=%s"
    params = [sip_id]
    if investor_id is not None:
        sql += " AND sip.investor_id=%s"
        params.append(investor_id)
    cur.execute(sql, tuple(params))
    return _enrich(cur.fetchone(), as_of)


def _validate_stock(stock_id):
    if not stock_id:
        return None
    row = query("""SELECT s.stock_id, s.asset_category, s.is_investable
                   FROM stock s WHERE s.stock_id=%s""", (stock_id,), fetchone=True)
    if not row or row["asset_category"] != "Mutual Fund" or not row["is_investable"]:
        return "Select a valid, investable mutual fund scheme"
    return None


def _transaction_map(sip_id, as_of=None):
    """Signed transactions grouped by scheduled SIP month, not payment month."""
    sql = """SELECT transaction_id, transaction_date, transaction_type, quantity,
                    price_per_share, total_amount, reference, notes
             FROM transaction WHERE sip_id=%s"""
    params = [sip_id]
    if as_of:
        sql += " AND transaction_date<=%s"
        params.append(as_of.isoformat())
    sql += " ORDER BY transaction_date, transaction_id"
    rows = query(sql, tuple(params)) or []
    state_rows = query("""SELECT month, transaction_id FROM sip_instalment_state
                          WHERE sip_id=%s""", (sip_id,)) or []
    state_month = {int(row["transaction_id"]): str(row["month"])[:7]
                   for row in state_rows if row.get("transaction_id")}
    reference_re = re.compile(
        rf"^SIP(?:-CORR)?-{sip_id}-(\d{{4}}-\d{{2}})(?:-|$)", re.IGNORECASE)
    by_month = {}
    for row in rows:
        month = state_month.get(int(row["transaction_id"]))
        if not month:
            match = reference_re.match(str(row.get("reference") or ""))
            month = match.group(1) if match else str(row["transaction_date"])[:7]
        bucket = by_month.setdefault(month, {
            "units": 0.0, "invested": 0.0, "transactions": [], "paymentDate": None,
        })
        txn_date = str(row["transaction_date"])[:10]
        if bucket["paymentDate"] is None or txn_date > bucket["paymentDate"]:
            bucket["paymentDate"] = txn_date
        quantity = float(row["quantity"])
        amount = float(row["total_amount"] or quantity * float(row["price_per_share"]))
        sign = 1 if row["transaction_type"] == "BUY" else -1
        bucket["units"] += sign * quantity
        bucket["invested"] += sign * amount
        bucket["transactions"].append(row)
    return by_month


def _build_timeline(sip, as_of=None):
    """Automatic schedule through as-of with explicit payment state per month."""
    as_of = as_of or date.today()
    months = month_sequence(sip["start_date"], sip.get("end_date"), as_of)
    valuation_nav = sip.get("valuationNav")

    transactions = _transaction_map(sip["sip_id"], as_of)
    tx_by_id = {int(item["transaction_id"]): item
                for bucket in transactions.values() for item in bucket["transactions"]}
    states = _state_map(sip["sip_id"], as_of)
    as_of_text = as_of.isoformat()
    rows = []
    cumulative_units = 0.0
    cumulative_invested = 0.0
    for month in months:
        tx = transactions.get(month)
        state = states.get(month)
        # A state recorded later than the selected as-of date is not visible in
        # a historical view, even if its scheduled month is earlier.
        if state and state.get("transaction_id"):
            linked = tx_by_id.get(int(state["transaction_id"]))
            if linked and str(linked["transaction_date"])[:10] > as_of_text:
                state = None
                tx = None
        status = (str(state["status"]).upper() if state else
                  ("PAID" if tx else "UNPAID"))
        if status not in TIMELINE_STATUSES:
            status = "UNPAID"

        state_nav = float(state["nav"]) if state and state.get("nav") is not None else None
        state_date = str(state.get("nav_date"))[:10] if state and state.get("nav_date") else None
        tx_nav = float(tx["transactions"][0]["price_per_share"]) if tx else None
        nav = state_nav if state_nav is not None else (tx_nav if status == "PAID" else None)
        nav_date = (state_date if state_date else
                    (str(tx["transactions"][0]["transaction_date"])[:10]
                     if tx and status == "PAID" else None))
        nav_source = (state.get("nav_source") if state and state.get("nav_source") else
                      ("AMFI" if tx and status == "PAID" else None))
        nav_available = nav is not None

        amount = (float(state["amount"]) if state and state.get("amount") is not None
                  else float(sip["amount"]))
        units = float(tx["units"]) if tx and status == "PAID" and nav_available else 0.0
        invested = float(tx["invested"]) if tx and status == "PAID" and nav_available else 0.0
        current_value = units * valuation_nav if units and valuation_nav is not None else None

        if status == "PAID" and nav_available:
            cumulative_units += units
            cumulative_invested += invested
            returns = (round(cumulative_units * valuation_nav - cumulative_invested, 2)
                       if valuation_nav is not None else None)
        else:
            returns = None
        nav_status = (state.get("nav_status") if state and state.get("nav_status") else
                      ("AVAILABLE" if nav_available else
                       ("PENDING_NAV" if status in ("PENDING", "FAILED") else "NOT_LOOKED_UP")))
        message = ""
        if state:
            message = str(state.get("failure_reason") or state.get("notes") or "")
        payment_date = (str(state.get("payment_date"))[:10]
                        if state and state.get("payment_date") else
                        (tx.get("paymentDate") if tx else None))

        rows.append({
            "month": month,
            "date": _month_date(month, sip),
            "paymentDate": payment_date,
            "amount": round(amount, 2),
            "status": status,
            "paymentStatus": status,
            "nav": round(nav, 6) if nav is not None else None,
            "navDate": nav_date,
            "navStatus": nav_status,
            "navSource": nav_source,
            "navMessage": ("Official AMFI NAV" if nav_available and nav_status == "AVAILABLE"
                           else ("Pending NAV — no units calculated" if nav_status == "PENDING_NAV"
                                 else (message or "NAV not looked up yet"))),
            "units": round(units, 4),
            "invested": round(invested, 2),
            "currentValue": round(current_value, 2) if current_value is not None else None,
            "transactionIds": [item["transaction_id"] for item in tx["transactions"]] if tx else [],
            "notes": str(state.get("notes") or "") if state else None,
            "correctedAt": (str(state["corrected_at"])[:19].replace("T", " ")
                            if state and state.get("corrected_at") else None),
            "confirmedAt": (str(state["confirmed_at"])[:19].replace("T", " ")
                            if state and state.get("confirmed_at") else None),
            "message": message or None,
            "returns": returns,
            "accumulatedUnits": round(cumulative_units, 4),
            "accumulatedInvested": round(cumulative_invested, 2),
            "canConfirm": status in ("UNPAID", "UPCOMING", "FAILED"),
            "canRetry": status in ("PENDING", "FAILED"),
            "canCorrect": status == "PAID" and bool(tx),
            "canSkip": status in ("UNPAID", "PENDING", "FAILED", "SKIPPED"),
        })

    summary = summarize(
        float(sip["amount"]), sip["start_date"], sip.get("end_date"), as_of,
        rows, valuation_nav, sip.get("navDate"), sip.get("navSource"))
    return {
        "months": rows,
        "summary": summary,
        "asOfDate": summary["asOfDate"],
        "scheduledInstallments": summary["scheduledInstallments"],
        "expectedInvestment": summary["expectedInvestment"],
        "plannedInstallments": summary["plannedInstallments"],
        "plannedInvestment": summary["plannedInvestment"],
        "paidInstallments": summary["paidInstallments"],
        "actualInvested": summary["actualInvested"],
        "pendingAmount": summary["pendingAmount"],
        "skippedInstallments": summary["skippedInstallments"],
        "failedInstallments": summary["failedInstallments"],
        "paidMonths": summary["paidInstallments"],
        "unpaidMonths": summary["unpaidInstallments"],
        "skippedMonths": summary["skippedInstallments"],
        "pendingMonths": summary["pendingInstallments"],
        "failedMonths": summary["failedInstallments"],
        "upcomingMonths": summary["upcomingInstallments"],
        "pendingNavMonths": summary["pendingNavInstallments"],
        "valuationNav": valuation_nav,
        "valuationNavDate": sip.get("navDate"),
        "valuationNavSource": sip.get("navSource"),
        "nextInstalmentDate": sip.get("next_instalment_date"),
        "sipStatus": sip.get("status"),
        "navUpdate": update_status(_nav_key(sip)),
        "explanation": NAV_EXPLANATION,
        "note": ("Scheduled till date covers the start month through " + summary["asOfDate"]
                 + ", capped by the end date. The full planned term includes the selected "
                   "future end date when one is set. Only a payment you confirm becomes a BUY; "
                   "no past month is assumed paid and no future month is counted as paid."),
    }


def _values(data, existing=None):
    stock_id = data.get("stockId", data.get("stock_id"))
    scheme_code = data.get("schemeCode", data.get("scheme_code"))
    if scheme_code is None and existing:
        scheme_code = existing["scheme_code"]
    scheme_name = (data.get("schemeName", data.get("scheme_name")) or "").strip()
    if not scheme_name and existing:
        scheme_name = existing["scheme_name"]
    if not scheme_name:
        raise ValueError("Select a mutual fund scheme")
    try:
        amount = float(data.get("amount", data.get("monthlyAmount", -1)))
    except (TypeError, ValueError):
        raise ValueError("SIP amount must be a number")
    if amount <= 0:
        raise ValueError("SIP amount must be positive")
    frequency = (data.get("frequency") or "MONTHLY").upper()
    if frequency not in FREQUENCIES:
        raise ValueError("Invalid frequency")
    status = (data.get("status") or (existing or {}).get("status") or "ACTIVE").upper()
    if status not in STATUSES:
        raise ValueError("Invalid status")
    start_month = str(data.get("startMonth") or data.get("start_month") or "").strip()
    if start_month and not MONTH_RE.match(start_month):
        raise ValueError("Start month must be YYYY-MM")
    start_input = data.get("startDate", data.get("start_date")) or (
        f"{start_month}-01" if start_month else None)
    start = _as_date(start_input, "Start month/year", not existing)
    if not start and existing:
        start = str(existing["start_date"])
    end = _as_date(data.get("endDate", data.get("end_date")), "End date")
    if end and start and end < start:
        raise ValueError("End date cannot be before the start date")
    next_date = (_as_date(data.get("nextDate", data.get("next_instalment_date")),
                          "Next instalment date") or start)
    if next_date and start and next_date < start:
        raise ValueError("Next instalment date cannot be before the start date")
    if stock_id:
        error = _validate_stock(stock_id)
        if error:
            raise ValueError(error)
    elif existing and existing.get("stock_id"):
        stock_id = existing["stock_id"]
    else:
        stock_id = None
    portfolio_id = data.get("portfolioId", data.get("portfolio_id"))
    notes = data.get("notes")
    if notes is None and existing:
        notes = existing.get("notes")
    return dict(stock_id=stock_id, scheme_code=scheme_code, scheme_name=scheme_name[:250],
                amount=amount, frequency=frequency, start=start, end=end,
                next_date=next_date, status=status, portfolio_id=portfolio_id,
                notes=(str(notes)[:500] if notes else None))


@sip_bp.route("", methods=["GET"])
@auth_required
def list_sips():
    try:
        as_of = _as_of_from_request()
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    rows = query(SIP_SELECT + """ WHERE sip.investor_id=%s
                    ORDER BY CASE sip.status WHEN 'ACTIVE' THEN 0 ELSE 1 END, sip.sip_id DESC""",
                 (request.investor_id,))
    return jsonify({"sips": [_enrich(row, as_of) for row in rows or []]})


@sip_bp.route("/<int:sip_id>", methods=["GET"])
@auth_required
def get_sip(sip_id):
    try:
        as_of = _as_of_from_request()
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    conn = get_db()
    cur = conn.cursor(dictionary=True)
    try:
        sip = _fetch(cur, sip_id, request.investor_id, as_of=as_of)
        if not sip:
            return jsonify({"error": "SIP not found"}), 404
        return jsonify({"sip": sip})
    finally:
        cur.close()
        conn.close()


@sip_bp.route("", methods=["POST"])
@auth_required
def create_sip():
    try:
        values = _values(request.get_json() or {})
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    conn = get_db()
    cur = conn.cursor(dictionary=True)
    try:
        if values["portfolio_id"]:
            cur.execute("SELECT portfolio_id FROM portfolio WHERE portfolio_id=%s AND investor_id=%s",
                        (values["portfolio_id"], request.investor_id))
            if not cur.fetchone():
                return jsonify({"error": "Portfolio not found"}), 404
        cur.execute("""INSERT INTO sip
            (investor_id, portfolio_id, stock_id, scheme_code, scheme_name, amount,
             frequency, start_date, end_date, next_instalment_date, status, notes)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
            (request.investor_id, values["portfolio_id"], values["stock_id"],
             values["scheme_code"], values["scheme_name"], values["amount"],
             values["frequency"], values["start"], values["end"], values["next_date"],
             values["status"], values["notes"]))
        conn.commit()
        return jsonify({"sip": _fetch(cur, cur.lastrowid, request.investor_id),
                        "message": "SIP created. Monthly months are ready for confirmation."}), 201
    except Exception as exc:
        conn.rollback()
        return jsonify({"error": _friendly(exc, "Could not create this SIP")}), 400
    finally:
        cur.close()
        conn.close()


@sip_bp.route("/<int:sip_id>", methods=["PUT"])
@auth_required
def update_sip(sip_id):
    conn = get_db()
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute("SELECT * FROM sip WHERE sip_id=%s AND investor_id=%s",
                    (sip_id, request.investor_id))
        existing = cur.fetchone()
        if not existing:
            return jsonify({"error": "SIP not found"}), 404
        try:
            values = _values(request.get_json() or {}, existing)
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        cur.execute("SELECT COUNT(*) AS n FROM transaction WHERE sip_id=%s", (sip_id,))
        if cur.fetchone()["n"] > 0:
            fixed = (
                str(values["stock_id"]) != str(existing["stock_id"]),
                str(values["portfolio_id"] or "") != str(existing["portfolio_id"] or ""),
                str(values["start"]) != str(existing["start_date"]),
            )
            if any(fixed):
                return jsonify({"error": ("The scheme, portfolio and start date cannot change after "
                                          "an instalment is confirmed. Stop this SIP and create a new one.")}), 400
        if values["portfolio_id"]:
            cur.execute("SELECT portfolio_id FROM portfolio WHERE portfolio_id=%s AND investor_id=%s",
                        (values["portfolio_id"], request.investor_id))
            if not cur.fetchone():
                return jsonify({"error": "Portfolio not found"}), 404
        cur.execute("""UPDATE sip SET portfolio_id=%s, stock_id=%s, scheme_code=%s, scheme_name=%s,
                        amount=%s, frequency=%s, start_date=%s, end_date=%s,
                        next_instalment_date=%s, status=%s, notes=%s
                        WHERE sip_id=%s AND investor_id=%s""",
                    (values["portfolio_id"] or existing["portfolio_id"],
                     values["stock_id"] or existing["stock_id"], values["scheme_code"],
                     values["scheme_name"], values["amount"], values["frequency"],
                     values["start"], values["end"], values["next_date"], values["status"],
                     values["notes"], sip_id, request.investor_id))
        conn.commit()
        return jsonify({"sip": _fetch(cur, sip_id, request.investor_id), "message": "SIP updated"})
    except Exception as exc:
        conn.rollback()
        return jsonify({"error": _friendly(exc, "Could not update this SIP")}), 400
    finally:
        cur.close()
        conn.close()


@sip_bp.route("/<int:sip_id>/status", methods=["PUT"])
@auth_required
def change_status(sip_id):
    status = (request.get_json() or {}).get("status", "").upper()
    if status not in STATUSES:
        return jsonify({"error": "Invalid status"}), 400
    conn = get_db()
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute("UPDATE sip SET status=%s WHERE sip_id=%s AND investor_id=%s",
                    (status, sip_id, request.investor_id))
        if cur.rowcount == 0:
            return jsonify({"error": "SIP not found"}), 404
        conn.commit()
        return jsonify({"status": status, "message": f"SIP {status.lower()}"})
    finally:
        cur.close()
        conn.close()


def _lookup_official_nav(sip, valuation_date, allow_prior_date=True):
    if not sip.get("stock_id"):
        raise NavUnavailable("Link a mutual fund scheme before looking up a NAV")
    return lookup_historical_nav(_nav_row(sip), valuation_date,
                                 allow_prior_date=allow_prior_date)


def _resolve_nav(sip, month, data, txn_date, allow_manual=True):
    """Return ``(nav, date, source, detail)`` without ever inventing a NAV."""
    raw = data.get("nav") if allow_manual else None
    if raw not in (None, ""):
        try:
            nav = float(raw)
        except (TypeError, ValueError) as exc:
            raise ValueError("NAV must be a number") from exc
        if nav <= 0:
            raise ValueError("NAV must be positive")
        nav_date = str(data.get("navDate") or txn_date)[:10]
        try:
            date.fromisoformat(nav_date)
        except ValueError as exc:
            raise ValueError("NAV date must be YYYY-MM-DD") from exc
        if nav_date > date.today().isoformat():
            raise ValueError("A future NAV cannot be confirmed")
        return nav, nav_date, "MANUAL", {
            "message": "Manually confirmed NAV (advanced compatibility entry)",
            "navDate": nav_date, "isExactDate": True,
        }
    result = _lookup_official_nav(sip, txn_date)
    return result["nav"], result["navDate"], result["source"], result


def _upsert_state(cur, sip_id, month, status, amount=None, nav=None, nav_date=None,
                  source=None, transaction_id=None, notes=None, corrected=False,
                  nav_status=None, failure_reason=None, confirmed_at=None,
                  payment_date=None):
    if status not in TIMELINE_STATUSES:
        raise ValueError("Invalid instalment status")
    cur.execute("""INSERT INTO sip_instalment_state
        (sip_id, month, status, amount, nav, nav_date, payment_date, nav_source,
         transaction_id, notes, corrected_at, nav_status, failure_reason, confirmed_at)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
        ON DUPLICATE KEY UPDATE
          status=VALUES(status), amount=VALUES(amount), nav=VALUES(nav),
          nav_date=VALUES(nav_date),
          payment_date=COALESCE(VALUES(payment_date), payment_date),
          nav_source=VALUES(nav_source), transaction_id=VALUES(transaction_id),
          notes=VALUES(notes), nav_status=VALUES(nav_status),
          failure_reason=VALUES(failure_reason),
          confirmed_at=COALESCE(VALUES(confirmed_at), confirmed_at),
          corrected_at=IF(VALUES(corrected_at) IS NULL, corrected_at, VALUES(corrected_at))""",
        (sip_id, month, status, amount, nav, nav_date, payment_date, source,
         transaction_id, notes, datetime.now() if corrected else None, nav_status,
         str(failure_reason)[:500] if failure_reason else None, confirmed_at))


def _record_paid(cur, sip, month, txn_date, amount, nav, nav_date, source, notes=None,
                 reference=None, payment_date=None):
    """Append one signed BUY and the matching state; caller commits."""
    payment_date = payment_date or txn_date
    units = _units_for(amount, nav)
    trade_error, _ = validate_new_trade(
        cur, sip["portfolio_id"], sip["stock_id"], "BUY", units, nav, 0,
        txn_date, symbol=sip.get("symbol"))
    if trade_error:
        return None, trade_error
    reference = str(reference or "").strip()[:100] or f"SIP-{sip['sip_id']}-{month}"
    cur.execute("""INSERT INTO transaction
        (portfolio_id, stock_id, transaction_type, quantity, price_per_share,
         transaction_date, brokerage, sip_id, reference, notes)
        VALUES (%s,%s,'BUY',%s,%s,%s,0,%s,%s,%s)""",
        (sip["portfolio_id"], sip["stock_id"], units, nav, txn_date,
         sip["sip_id"], reference, str(notes or "")[:500] or None))
    transaction_id = cur.lastrowid
    rebuild_holdings(cur, sip["portfolio_id"])
    _upsert_state(cur, sip["sip_id"], month, "PAID", amount, nav, nav_date,
                  source, transaction_id, notes, nav_status="AVAILABLE",
                  failure_reason=None, confirmed_at=datetime.now(),
                  payment_date=payment_date)
    following, complete = _following_date(sip, month, txn_date)
    if complete:
        cur.execute("UPDATE sip SET next_instalment_date=%s, status='COMPLETED' WHERE sip_id=%s",
                    (following, sip["sip_id"]))
    else:
        cur.execute("UPDATE sip SET next_instalment_date=%s WHERE sip_id=%s",
                    (following, sip["sip_id"]))
    return {"transactionId": transaction_id, "units": units, "following": following,
            "completed": complete}, None


@sip_bp.route("/<int:sip_id>/instalment", methods=["POST"])
@auth_required
def record_instalment(sip_id):
    """Compatibility endpoint; NAV is looked up automatically unless explicitly supplied."""
    data = request.get_json() or {}
    conn = get_db()
    cur = conn.cursor(dictionary=True)
    try:
        sip = _fetch(cur, sip_id, request.investor_id, lock=True)
        if not sip:
            return jsonify({"error": "SIP not found"}), 404
        if sip["status"] in ("STOPPED", "COMPLETED"):
            return jsonify({"error": "This SIP is not active"}), 400
        if not sip["stock_id"] or not sip["portfolio_id"]:
            return jsonify({"error": "This SIP has no linked portfolio/scheme; edit it first"}), 400
        cur.execute("SELECT portfolio_id FROM portfolio WHERE portfolio_id=%s AND investor_id=%s",
                    (sip["portfolio_id"], request.investor_id))
        if not cur.fetchone():
            return jsonify({"error": "Portfolio not found"}), 404
        try:
            amount = float(data.get("amount") or sip["amount"])
        except (TypeError, ValueError):
            return jsonify({"error": "A numeric amount is required"}), 400
        if amount <= 0:
            return jsonify({"error": "Amount must be positive"}), 400
        try:
            txn_date = _as_date(data.get("date"), "Date") or date.today().isoformat()
        except ValueError:
            return jsonify({"error": "Date must be YYYY-MM-DD"}), 400
        if txn_date > date.today().isoformat():
            return jsonify({"error": "A future instalment cannot be recorded"}), 400
        if txn_date < str(sip["start_date"]):
            return jsonify({"error": "Instalment date cannot be before the SIP start date"}), 400
        if sip["end_date"] and txn_date > str(sip["end_date"]):
            return jsonify({"error": "Instalment date is after the SIP end date"}), 400

        raw_nav = data.get("nav")
        if raw_nav in (None, ""):
            # Normal flow: the caller never supplies a NAV. It is looked up from
            # official AMFI data for the instalment date, or reported unavailable.
            try:
                official = _lookup_official_nav(sip, txn_date)
            except NavUnavailable as exc:
                return jsonify({
                    "error": "NAV unavailable for this instalment date",
                    "message": str(exc), "pendingNav": True,
                    "manualEntryRequired": False,
                    "navStatus": "PENDING_NAV",
                }), 202
            nav = official["nav"]
            nav_date = official["navDate"]
            nav_source = official["source"]
            nav_message = official.get("message") or "Official AMFI NAV"
        else:
            # Explicit advanced compatibility only; the normal UI never sends it.
            try:
                nav = float(raw_nav)
                nav_date = _as_date(data.get("navDate"), "NAV date") or txn_date
            except (TypeError, ValueError):
                return jsonify({"error": "A numeric NAV and valid date are required"}), 400
            if nav <= 0 or nav_date > date.today().isoformat():
                return jsonify({"error": "NAV must be positive and cannot be in the future"}), 400
            nav_source = "MANUAL"
            nav_message = "Manually supplied NAV (advanced compatibility entry)"

        reference = str(data.get("reference") or "").strip()[:100] or None
        notes = str(data.get("notes") or "").strip()[:500] or None
        units = _units_for(amount, nav)
        cur.execute("""SELECT transaction_id FROM transaction
                       WHERE sip_id=%s AND transaction_date=%s AND quantity=%s
                         AND price_per_share=%s
                         AND ((%s IS NULL AND reference IS NULL) OR reference=%s)
                       LIMIT 1""",
                    (sip_id, txn_date, units, nav, reference, reference))
        if cur.fetchone():
            return jsonify({"error": "This instalment was already recorded"}), 409

        recorded, error = _record_paid(cur, sip, str(txn_date)[:7], txn_date, amount, nav,
                                       nav_date, nav_source, notes, reference,
                                       payment_date=txn_date)
        if error:
            return jsonify({"error": error}), 400
        conn.commit()
        return jsonify({"sip": _fetch(cur, sip_id, request.investor_id),
                        "unitsRecorded": recorded["units"],
                        "nextInstalmentDate": recorded["following"],
                        "nav": nav, "navDate": nav_date, "navSource": nav_source,
                        "navMessage": nav_message,
                        "message": ("Instalment recorded with official NAV"
                                    if nav_source != "MANUAL" else
                                    "Instalment recorded with advanced manual NAV")}), 201
    except ValueError as exc:
        conn.rollback()
        return jsonify({"error": str(exc)}), 400
    except Exception as exc:
        conn.rollback()
        return jsonify({"error": _friendly(exc, "Could not record this instalment")}), 400
    finally:
        cur.close()
        conn.close()


@sip_bp.route("/<int:sip_id>/instalments", methods=["GET"])
@auth_required
def instalment_history(sip_id):
    rows = query("""SELECT t.transaction_id, t.transaction_date, t.quantity AS units,
                     t.price_per_share AS nav, t.total_amount AS amount,
                     t.reference, t.notes, t.transaction_type
                     FROM transaction t JOIN sip s ON s.sip_id=t.sip_id
                     WHERE t.sip_id=%s AND s.investor_id=%s
                     ORDER BY t.transaction_date DESC, t.transaction_id DESC""",
                 (sip_id, request.investor_id))
    return jsonify({"instalments": rows or []})


@sip_bp.route("/<int:sip_id>/timeline", methods=["GET"])
@auth_required
def sip_timeline(sip_id):
    """Automatic monthly timeline with explicit payment states."""
    try:
        as_of = _as_of_from_request()
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    conn = get_db()
    cur = conn.cursor(dictionary=True)
    try:
        sip = _fetch(cur, sip_id, request.investor_id, as_of=as_of)
        if not sip:
            return jsonify({"error": "SIP not found"}), 404
        return jsonify({"sipId": sip_id, "timeline": _build_timeline(sip, as_of)})
    finally:
        cur.close()
        conn.close()


@sip_bp.route("/<int:sip_id>/nav", methods=["GET"])
@auth_required
def sip_historical_nav(sip_id):
    """Read-only official NAV preview. There is no manual fallback in this flow."""
    conn = get_db()
    cur = conn.cursor(dictionary=True)
    try:
        sip = _fetch(cur, sip_id, request.investor_id)
        if not sip:
            return jsonify({"error": "SIP not found"}), 404
        if not sip.get("stock_id"):
            return jsonify({"error": "Link a mutual fund scheme before looking up a NAV"}), 400
        month = str(request.args.get("month") or "").strip()
        requested = request.args.get("date") or (_month_date(month, sip) if MONTH_RE.match(month) else "")
        if not requested:
            return jsonify({"error": "Provide a month (YYYY-MM) or date (YYYY-MM-DD)"}), 400
        try:
            result = _lookup_official_nav(sip, requested)
        except NavUnavailable as exc:
            return jsonify({
                "error": str(exc), "available": False, "nav": None,
                "navStatus": "PENDING_NAV", "manualEntryRequired": False,
                "pendingNav": True,
                "navUpdate": update_status(_nav_key(sip)),
            }), 422
        return jsonify({
            "available": True, "manualEntryRequired": False, "navStatus": "AVAILABLE",
            "lookupKey": _nav_key(sip), **result,
            "navUpdate": update_status(_nav_key(sip)),
        })
    finally:
        cur.close()
        conn.close()


@sip_bp.route("/<int:sip_id>/timeline/<month>", methods=["POST"])
@auth_required
def set_timeline_month(sip_id, month):
    """Generate/confirm/skip months. Only CONFIRM_PAYMENT or MARK_PAID create a BUY."""
    if not MONTH_RE.match(month):
        return jsonify({"error": "Month must be YYYY-MM"}), 400
    data = request.get_json() or {}
    action = str(data.get("action") or "TOGGLE").upper()
    conn = get_db()
    cur = conn.cursor(dictionary=True)
    try:
        sip = _fetch(cur, sip_id, request.investor_id, lock=True)
        if not sip:
            return jsonify({"error": "SIP not found"}), 404
        if str(sip["start_date"])[:7] > month:
            return jsonify({"error": "Month is before the SIP start month"}), 400
        if sip.get("end_date") and month > str(sip["end_date"])[:7]:
            return jsonify({"error": "Month is after the SIP end month"}), 400
        if month > date.today().strftime("%Y-%m"):
            return jsonify({"error": "A future month cannot be confirmed"}), 400

        existing = _transaction_map(sip_id).get(month)
        state = _state_map(sip_id).get(month)
        current_status = (str(state["status"]).upper() if state else
                          ("PAID" if existing else "UNPAID"))
        if action == "TOGGLE":
            if current_status == "PAID":
                return jsonify({"error": ("A confirmed instalment cannot be unchecked. "
                                          "Use correction instead.")}), 409
            action = "CONFIRM_PAYMENT"

        if action in ("CONFIRM_PAYMENT", "MARK_PAID", "RETRY_NAV"):
            if sip["status"] in ("STOPPED", "COMPLETED"):
                return jsonify({"error": "This SIP is not active"}), 400
            if current_status == "PAID" or (existing and any(
                    tx["transaction_type"] == "BUY" for tx in existing["transactions"])):
                return jsonify({"error": "This month was already confirmed", "duplicate": True}), 409
            if not sip["stock_id"] or not sip["portfolio_id"]:
                return jsonify({"error": "This SIP has no linked portfolio/scheme; edit it first"}), 400
            cur.execute("SELECT portfolio_id FROM portfolio WHERE portfolio_id=%s AND investor_id=%s",
                        (sip["portfolio_id"], request.investor_id))
            if not cur.fetchone():
                return jsonify({"error": "Portfolio not found"}), 404
            raw_amount = data.get("amount")
            amount = float(sip["amount"]) if raw_amount in (None, "") else float(raw_amount)
            if amount <= 0:
                return jsonify({"error": "Amount must be positive"}), 400

            # The due date follows the configured SIP day. A user may record a
            # different actual payment date, but it must belong to this month.
            due_date = _month_date(month, sip)
            raw_payment_date = data.get("paymentDate", data.get("payment_date"))
            if raw_payment_date not in (None, ""):
                txn_date = _as_date(raw_payment_date, "Payment date", required=True)
                if str(txn_date)[:7] != month:
                    raise ValueError("Payment date must be in the selected SIP month")
            elif state and state.get("payment_date"):
                txn_date = str(state["payment_date"])[:10]
            else:
                txn_date = due_date
            if txn_date > date.today().isoformat():
                raise ValueError("A future payment date cannot be confirmed")
            if txn_date < str(sip["start_date"])[:10]:
                raise ValueError("A payment cannot predate the SIP start date")
            notes = str(data.get("notes") or "")[:500] or None

            # Advanced MARK_PAID may carry a NAV; the beginner CONFIRM_PAYMENT
            # and RETRY_NAV paths always use the official AMFI lookup only.
            try:
                nav, nav_date, source, detail = _resolve_nav(
                    sip, month, data, txn_date, allow_manual=(action == "MARK_PAID"))
            except NavUnavailable as exc:
                pending_status = "FAILED" if action == "RETRY_NAV" else "PENDING"
                _upsert_state(cur, sip_id, month, pending_status, amount, None, None,
                              None, None, notes, nav_status="PENDING_NAV",
                              failure_reason=str(exc), confirmed_at=datetime.now(),
                              payment_date=txn_date)
                conn.commit()
                return jsonify({
                    "status": pending_status, "available": False, "pendingNav": True,
                    "navStatus": "PENDING_NAV",
                    "message": (f"Payment noted, but no official NAV is available. "
                                f"No units were calculated. {exc}"),
                    "navUpdate": update_status(_nav_key(sip)),
                    "timeline": _build_timeline(_fetch(cur, sip_id, request.investor_id)),
                }), 202
            except ValueError as exc:
                return jsonify({"error": str(exc)}), 422

            recorded, trade_error = _record_paid(cur, sip, month, txn_date, amount, nav,
                                                 nav_date, source, notes,
                                                 f"SIP-{sip_id}-{month}",
                                                 payment_date=txn_date)
            if trade_error:
                _upsert_state(cur, sip_id, month, "FAILED", amount, nav, nav_date,
                              source, None, notes, nav_status="FAILED_NAV",
                              failure_reason=trade_error, confirmed_at=datetime.now(),
                              payment_date=txn_date)
                conn.commit()
                return jsonify({
                    "status": "FAILED", "failed": True, "navStatus": "FAILED_NAV",
                    "error": trade_error,
                    "message": f"Confirmation could not be recorded: {trade_error}",
                    "timeline": _build_timeline(_fetch(cur, sip_id, request.investor_id)),
                }), 422
            conn.commit()
            return jsonify({
                "status": "PAID", "transactionId": recorded["transactionId"],
                "units": recorded["units"], "nav": nav, "navDate": nav_date,
                "paymentDate": txn_date, "navSource": source, "navMessage": detail.get("message"),
                "nextInstalmentDate": recorded["following"],
                "message": "Payment confirmed without processing any bank debit",
                "timeline": _build_timeline(_fetch(cur, sip_id, request.investor_id)),
            }), 201

        if action in ("MARK_UNPAID", "MARK_SKIPPED", "MARK_PENDING"):
            next_status = action.replace("MARK_", "")
            if existing:
                return jsonify({"error": ("A confirmed instalment cannot be changed to "
                                          f"{next_status.lower()}; use correction instead.")}), 409
            _upsert_state(cur, sip_id, month, next_status, None, None, None, None,
                          None, str(data.get("notes") or "")[:500] or None,
                          nav_status="NOT_LOOKED_UP", failure_reason=None, confirmed_at=None)
            conn.commit()
            return jsonify({"status": next_status,
                            "message": f"Month marked {next_status.lower()}",
                            "timeline": _build_timeline(_fetch(cur, sip_id, request.investor_id))})
        return jsonify({"error": "Invalid action"}), 400
    except ValueError as exc:
        conn.rollback()
        return jsonify({"error": str(exc)}), 400
    except Exception as exc:
        conn.rollback()
        return jsonify({"error": _friendly(exc, "Could not update this SIP month")}), 400
    finally:
        cur.close()
        conn.close()


@sip_bp.route("/<int:sip_id>/timeline/<month>/correct", methods=["POST"])
@auth_required
def correct_timeline_month(sip_id, month):
    """Append an auditable reversal and replacement using an official NAV."""
    if not MONTH_RE.match(month):
        return jsonify({"error": "Month must be YYYY-MM"}), 400
    data = request.get_json() or {}
    conn = get_db()
    cur = conn.cursor(dictionary=True)
    try:
        sip = _fetch(cur, sip_id, request.investor_id, lock=True)
        if not sip:
            return jsonify({"error": "SIP not found"}), 404
        bucket = _transaction_map(sip_id).get(month)
        state = _state_map(sip_id).get(month)
        original = None
        if state and state.get("transaction_id"):
            cur.execute("""SELECT t.* FROM transaction t JOIN sip s ON s.sip_id=t.sip_id
                            WHERE t.transaction_id=%s AND t.sip_id=%s AND s.investor_id=%s""",
                        (state["transaction_id"], sip_id, request.investor_id))
            original = cur.fetchone()
        if not original and bucket:
            buys = [tx for tx in bucket["transactions"] if tx["transaction_type"] == "BUY"]
            original = buys[-1] if buys else None
        if not original or str(original["transaction_date"])[:7] != month:
            return jsonify({"error": "No recorded instalment exists for this month"}), 400

        raw_amount = data.get("amount")
        amount = (float(raw_amount) if raw_amount not in (None, "")
                  else (float(state["amount"]) if state and state.get("amount") else float(sip["amount"])))
        if amount <= 0:
            return jsonify({"error": "Amount must be positive"}), 400

        original_date = str(original["transaction_date"])[:10]
        explicit_nav = data.get("nav")
        try:
            if explicit_nav not in (None, ""):
                nav, nav_date, source, detail = _resolve_nav(
                    sip, month, data, original_date, allow_manual=True)
            else:
                if not sip.get("stock_id"):
                    raise NavUnavailable("Link a mutual fund scheme before looking up a NAV")
                if state and state.get("nav_date"):
                    result = _lookup_official_nav(sip, str(state["nav_date"])[:10],
                                                  allow_prior_date=False)
                else:
                    result = _lookup_official_nav(sip, original_date)
                nav, nav_date, source = result["nav"], result["navDate"], result["source"]
                detail = result
        except NavUnavailable as exc:
            return jsonify({"error": str(exc), "available": False, "pendingNav": True,
                            "message": "No official NAV was published; the instalment was not changed"}), 422
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 422

        cur.execute("""SELECT COALESCE(SUM(CASE WHEN transaction_type='BUY' THEN quantity
                        ELSE -quantity END),0) AS available
                        FROM transaction WHERE portfolio_id=%s AND stock_id=%s""",
                    (sip["portfolio_id"], sip["stock_id"]))
        available = float(cur.fetchone()["available"])
        original_units = float(original["quantity"])
        if available + 0.000001 < original_units:
            return jsonify({"error": "Not enough units remain to reverse this instalment"}), 400
        new_units = _units_for(amount, nav)
        reversal_nav = (float(state["nav"]) if state and state.get("nav") is not None
                        else float(original["price_per_share"]))
        suffix = uuid.uuid4().hex[:10]
        reversal_ref = f"SIP-CORR-{sip_id}-{month}-{suffix}-REV"[:100]
        replacement_ref = f"SIP-CORR-{sip_id}-{month}-{suffix}-NEW"[:100]
        notes = str(data.get("notes") or "Corrected from SIP timeline")[:500]

        trade_error, _ = validate_new_trade(
            cur, sip["portfolio_id"], sip["stock_id"], "SELL", original_units,
            reversal_nav, 0, original_date, symbol=sip.get("symbol"))
        if trade_error:
            return jsonify({"error": trade_error}), 422
        cur.execute("""INSERT INTO transaction
            (portfolio_id, stock_id, transaction_type, quantity, price_per_share,
             transaction_date, brokerage, sip_id, reference, notes)
            VALUES (%s,%s,'SELL',%s,%s,%s,0,%s,%s,%s)""",
            (sip["portfolio_id"], sip["stock_id"], original_units, reversal_nav,
             original_date, sip_id, reversal_ref,
             f"Correction reversal of transaction {original['transaction_id']}"[:500]))
        reversal_id = cur.lastrowid
        rebuild_holdings(cur, sip["portfolio_id"])

        trade_error, _ = validate_new_trade(
            cur, sip["portfolio_id"], sip["stock_id"], "BUY", new_units, nav, 0,
            original_date, symbol=sip.get("symbol"))
        if trade_error:
            conn.rollback()
            return jsonify({"error": trade_error}), 422
        cur.execute("""INSERT INTO transaction
            (portfolio_id, stock_id, transaction_type, quantity, price_per_share,
             transaction_date, brokerage, sip_id, reference, notes)
            VALUES (%s,%s,'BUY',%s,%s,%s,0,%s,%s,%s)""",
            (sip["portfolio_id"], sip["stock_id"], new_units, nav, original_date,
             sip_id, replacement_ref, notes))
        replacement_id = cur.lastrowid
        rebuild_holdings(cur, sip["portfolio_id"])
        _upsert_state(cur, sip_id, month, "PAID", amount, nav, nav_date,
                      source, replacement_id, notes, corrected=True,
                      nav_status="AVAILABLE", failure_reason=None,
                      confirmed_at=datetime.now(),
                      payment_date=(str(state.get("payment_date"))[:10]
                                    if state and state.get("payment_date") else original_date))
        conn.commit()
        return jsonify({
            "status": "PAID", "corrected": True, "reversalTransactionId": reversal_id,
            "replacementTransactionId": replacement_id, "units": new_units,
            "nav": nav, "navDate": nav_date, "navSource": source,
            "message": "Instalment corrected; original history retained and reversed",
            "timeline": _build_timeline(_fetch(cur, sip_id, request.investor_id)),
        })
    except ValueError as exc:
        conn.rollback()
        return jsonify({"error": str(exc)}), 400
    except Exception as exc:
        conn.rollback()
        return jsonify({"error": _friendly(exc, "Could not correct this instalment")}), 400
    finally:
        cur.close()
        conn.close()


@sip_bp.route("/<int:sip_id>", methods=["DELETE"])
@auth_required
def delete_sip(sip_id):
    conn = get_db()
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute("""SELECT COUNT(*) AS n FROM transaction t
                       JOIN sip s ON s.sip_id=t.sip_id
                       WHERE t.sip_id=%s AND s.investor_id=%s""",
                    (sip_id, request.investor_id))
        if cur.fetchone()["n"] > 0:
            return jsonify({"error": "Cannot delete a SIP with recorded instalments; stop it instead"}), 400
        cur.execute("DELETE FROM sip_instalment_state WHERE sip_id=%s", (sip_id,))
        cur.execute("DELETE FROM sip WHERE sip_id=%s AND investor_id=%s",
                    (sip_id, request.investor_id))
        if cur.rowcount == 0:
            return jsonify({"error": "SIP not found"}), 404
        conn.commit()
        return jsonify({"deleted": True})
    except Exception as exc:
        conn.rollback()
        return jsonify({"error": _friendly(exc, "Could not delete this SIP")}), 400
    finally:
        cur.close()
        conn.close()
