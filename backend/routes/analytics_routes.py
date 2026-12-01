"""Advanced analytics endpoints for the signed-in investor.

All figures come from the authoritative valuation engine (compute_valuation) and
the immutable transaction ledger. No future prices/transactions are used: every
valuation is computed as of a recorded price date that is <= the selected range.
"""
from datetime import date, datetime
from flask import Blueprint, request, jsonify

from auth import auth_required
from db import query
from routes.valuation_routes import compute_valuation

analytics_bp = Blueprint("analytics", __name__)


def _parse_date(raw, field):
    raw = (raw or "").strip()
    if not raw:
        return None, None
    try:
        return datetime.strptime(raw, "%Y-%m-%d").date(), None
    except ValueError:
        return None, f"{field} must be YYYY-MM-DD"


def _owned_portfolio_ids(investor_id, raw_ids):
    if not raw_ids:
        return [], None
    ids = []
    for part in str(raw_ids).split(","):
        part = part.strip()
        if not part:
            continue
        try:
            ids.append(int(part))
        except ValueError:
            return None, "Invalid portfolio id"
    if not ids:
        return [], None
    # validate ownership
    owned = query(
        "SELECT portfolio_id FROM portfolio WHERE investor_id=%s AND portfolio_id IN (%s)"
        % ("%s", ",".join(["%s"] * len(ids))),
        (investor_id,) + tuple(ids)) or []
    owned_set = {r["portfolio_id"] for r in owned}
    if len(owned_set) != len(set(ids)):
        return None, "Portfolio not found"
    return ids, None


def _period_key(d, period):
    if period == "quarterly":
        q = (d.month - 1) // 3 + 1
        return f"{d.year}-Q{q}"
    if period == "yearly":
        return str(d.year)
    return d.strftime("%Y-%m")


@analytics_bp.route("/performance", methods=["GET"])
@auth_required
def performance():
    portfolio_id_raw = request.args.get("portfolio_id") or request.args.get("portfolioId")
    portfolio_id = None
    if portfolio_id_raw:
        try:
            portfolio_id = int(portfolio_id_raw)
        except ValueError:
            return jsonify({"error": "Invalid portfolio"}), 400
        owned = query(
            "SELECT portfolio_id FROM portfolio WHERE portfolio_id=%s AND investor_id=%s",
            (portfolio_id, request.investor_id), fetchone=True)
        if not owned:
            return jsonify({"error": "Portfolio not found"}), 404

    date_from, err = _parse_date(request.args.get("from") or request.args.get("dateFrom"), "from")
    if err:
        return jsonify({"error": err}), 400
    date_to, err = _parse_date(request.args.get("to") or request.args.get("dateTo"), "to")
    if err:
        return jsonify({"error": err}), 400
    period = (request.args.get("period") or "monthly").strip().lower()
    if period not in ("monthly", "quarterly", "yearly"):
        return jsonify({"error": "period must be monthly, quarterly or yearly"}), 400

    # determine portfolios
    if portfolio_id is not None:
        portfolios = [portfolio_id]
    else:
        rows = query("SELECT portfolio_id FROM portfolio WHERE investor_id=%s",
                     (request.investor_id,)) or []
        portfolios = [r["portfolio_id"] for r in rows]

    if not portfolios:
        return jsonify({"series": [], "period": period, "note": "No portfolios."})

    # collect recorded price dates across portfolios
    placeholders = ",".join(["%s"] * len(portfolios))
    date_rows = query(
        f"""SELECT DISTINCT mph.valuation_date AS price_date
            FROM manual_price_history mph
            JOIN holding h ON h.stock_id=mph.stock_id
            JOIN portfolio p ON p.portfolio_id=h.portfolio_id
            WHERE p.investor_id=%s AND p.portfolio_id IN ({placeholders})
            ORDER BY mph.valuation_date""",
        (request.investor_id,) + tuple(portfolios)) or []
    dates = [r["price_date"] for r in date_rows]
    if date_from:
        dates = [d for d in dates if d >= date_from]
    if date_to:
        dates = [d for d in dates if d <= date_to]

    # build per-date valuation (aggregate across selected portfolios)
    by_period = {}
    period_order = []
    for d in dates:
        as_of = d if isinstance(d, date) else datetime.strptime(str(d)[:10], "%Y-%m-%d").date()
        total_inv = 0.0
        priced_val = 0.0
        complete = True
        assets_needing = 0
        holding_count = 0
        has_any = False
        for pid in portfolios:
            v = compute_valuation(request.investor_id, pid, as_of)
            if not v:
                continue
            has_any = True
            total_inv += float(v.get("totalInvestment") or 0)
            priced_val += float(v.get("pricedValuation") or 0)
            if not v.get("valuationComplete"):
                complete = False
            assets_needing += int(v.get("assetsNeedingPrice") or 0)
            holding_count += int(v.get("holdingCount") or 0)
        if not has_any:
            continue
        returns = (priced_val - total_inv) if complete else None
        returns_pct = (returns / total_inv * 100) if (complete and total_inv > 0 and returns is not None) else None
        current_val = priced_val if complete else None
        pk = _period_key(as_of, period)
        snap = {
            "date": as_of.isoformat(),
            "value": current_val if current_val is not None else priced_val,
            "pricedValue": priced_val,
            "investment": total_inv,
            "returns": returns,
            "returnsPct": returns_pct,
            "complete": complete,
            "assetsNeedingPrice": assets_needing,
            "holdingCount": holding_count,
        }
        # keep the last snapshot in each period
        if pk not in by_period:
            period_order.append(pk)
        by_period[pk] = snap

    series = [{"period": pk, **by_period[pk]} for pk in period_order]
    note = ("Incomplete dates are marked; partial valuations are not shown as "
            "complete returns. Only recorded price snapshots are used.")
    if not series:
        note = "No recorded price snapshots in the selected range."
    return jsonify({"period": period, "series": series, "note": note})


@analytics_bp.route("/holdings", methods=["GET"])
@auth_required
def holdings_analytics():
    portfolio_id_raw = request.args.get("portfolio_id") or request.args.get("portfolioId")
    portfolio_id = None
    if portfolio_id_raw:
        try:
            portfolio_id = int(portfolio_id_raw)
        except ValueError:
            return jsonify({"error": "Invalid portfolio"}), 400
        owned = query(
            "SELECT portfolio_id FROM portfolio WHERE portfolio_id=%s AND investor_id=%s",
            (portfolio_id, request.investor_id), fetchone=True)
        if not owned:
            return jsonify({"error": "Portfolio not found"}), 404

    if portfolio_id is not None:
        portfolios = [portfolio_id]
    else:
        rows = query("SELECT portfolio_id FROM portfolio WHERE investor_id=%s",
                     (request.investor_id,)) or []
        portfolios = [r["portfolio_id"] for r in rows]

    all_holdings = []
    total_inv = 0.0
    for pid in portfolios:
        v = compute_valuation(request.investor_id, pid, date.today())
        if not v:
            continue
        for h in v.get("holdings", []) or []:
            hh = dict(h)
            hh["_portfolioId"] = pid
            all_holdings.append(hh)
            total_inv += float(h.get("totalInvestment") or 0)

    # sort by profit/loss desc where available
    priced = [h for h in all_holdings if h.get("profitLoss") is not None]
    unpriced = [h for h in all_holdings if h.get("profitLoss") is None]
    top = sorted(priced, key=lambda h: float(h.get("profitLoss") or 0), reverse=True)[:5]
    worst = sorted(priced, key=lambda h: float(h.get("profitLoss") or 0))[:5]

    return jsonify({
        "holdings": all_holdings,
        "topPerformers": top,
        "worstPerformers": worst,
        "valuationComplete": all(
            (compute_valuation(request.investor_id, pid, date.today()) or {}).get("valuationComplete", True)
            for pid in portfolios) if portfolios else True,
    })


@analytics_bp.route("/compare", methods=["GET"])
@auth_required
def compare():
    raw = request.args.get("portfolio_ids") or request.args.get("portfolioIds") or ""
    ids, err = _owned_portfolio_ids(request.investor_id, raw)
    if err:
        return jsonify({"error": err}), 400
    if not ids:
        # default: all portfolios
        rows = query("SELECT portfolio_id FROM portfolio WHERE investor_id=%s",
                     (request.investor_id,)) or []
        ids = [r["portfolio_id"] for r in rows]
    if not ids:
        return jsonify({"portfolios": []})

    result = []
    for pid in ids:
        p = query("SELECT portfolio_id, portfolio_name, description FROM portfolio "
                  "WHERE portfolio_id=%s AND investor_id=%s",
                  (pid, request.investor_id), fetchone=True)
        if not p:
            continue
        v = compute_valuation(request.investor_id, pid, date.today())
        if not v:
            continue
        # sector + asset type breakdown
        sectors = {}
        types = {}
        for h in v.get("holdings", []) or []:
            sec = (h.get("sector") or "").strip() or "Unknown / Unclassified"
            if sec in ("-", "—"):
                sec = "Unknown / Unclassified"
            sectors[sec] = sectors.get(sec, 0.0) + float(h.get("totalInvestment") or 0)
            cat = h.get("assetCategory") or "Other"
            types[cat] = types.get(cat, 0.0) + float(h.get("totalInvestment") or 0)
        mf_count = sum(1 for h in v.get("holdings", []) or [] if h.get("assetCategory") == "Mutual Fund")
        stock_count = int(v.get("holdingCount") or 0) - mf_count
        result.append({
            "portfolioId": pid,
            "portfolioName": p["portfolio_name"],
            "description": p.get("description"),
            "totalInvestment": v.get("totalInvestment"),
            "currentValuation": v.get("currentValuation"),
            "pricedValuation": v.get("pricedValuation"),
            "totalReturns": v.get("totalReturns"),
            "returnsPercentage": v.get("returnsPercentage"),
            "realizedPnl": v.get("realizedPnl"),
            "dividendIncome": v.get("dividendIncome"),
            "valuationComplete": v.get("valuationComplete"),
            "assetsNeedingPrice": v.get("assetsNeedingPrice"),
            "holdingCount": v.get("holdingCount"),
            "stockCount": stock_count,
            "mfCount": mf_count,
            "activeSips": None,
            "sectors": sectors,
            "assetTypes": types,
        })
    # active sips per portfolio
    for item in result:
        sips = query("SELECT COUNT(*) c FROM sip WHERE investor_id=%s AND portfolio_id=%s AND status='ACTIVE'",
                     (request.investor_id, item["portfolioId"]), fetchone=True)
        item["activeSips"] = int((sips or {}).get("c") or 0)
    return jsonify({"portfolios": result})


@analytics_bp.route("/filters", methods=["GET"])
@auth_required
def filters():
    """Distinct sectors/asset types present in the investor's holdings."""
    portfolios = query("SELECT portfolio_id FROM portfolio WHERE investor_id=%s",
                       (request.investor_id,)) or []
    sectors = set()
    types = set()
    for p in portfolios:
        v = compute_valuation(request.investor_id, p["portfolio_id"], date.today())
        if not v:
            continue
        for h in v.get("holdings", []) or []:
            sec = (h.get("sector") or "").strip()
            if not sec or sec in ("-", "—"):
                sec = "Unknown / Unclassified"
            sectors.add(sec)
            types.add(h.get("assetCategory") or "Other")
    return jsonify({"sectors": sorted(sectors), "assetTypes": sorted(types)})
