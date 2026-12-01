"""Asset catalogue API: paginated universal search, custom assets, price edits."""
from datetime import date
import re

from flask import Blueprint, request, jsonify
from auth import auth_required
from db import get_db, query
from deletion_service import asset_preview, delete_custom_asset
from routes.price_routes import owns_stock, save_price_entry

stock_bp = Blueprint("stock", __name__)

CATEGORIES = {
    "equity": "Equity", "stock": "Equity", "etf": "ETF",
    "mutual fund": "Mutual Fund", "mf": "Mutual Fund", "index fund": "Index Fund",
    "gold": "Gold", "silver": "Silver", "commodity": "Commodity",
    "index": "Index", "forex": "Forex", "other": "Other",
}
REFERENCE_ONLY = {"Index", "Forex"}

# User-facing labels. The stored catalogue values are left untouched so that
# holdings, transactions and historical records keep their original references.
SECTOR_ALIASES = {
    "Information Technology": "IT",
    "Automobile": "Automotive",
    "Telecommunications": "Telecom",
    "Power": "Energy",
    "Metals & Mining": "Metals & Mining",
    "Banking": "Banking",
    "Financial Services": "Financial Services",
    "Healthcare": "Healthcare",
    "FMCG": "FMCG",
    "Steel": "Steel",
}
NAME_ALIASES = {
    "Tata Steel Ltd": "Tata Steel Limited",
    "Tata Capital Ltd": "Tata Capital Limited",
    "Tata Capital Limited": "Tata Capital Limited",
}
FUND_HOUSE_PATTERNS = [
    ("HDFC Mutual Fund", ("hdfc",)),
    ("SBI Mutual Fund", ("sbi mutual", "sbi ")),
    ("ICICI Prudential Mutual Fund", ("icici prudential",)),
    ("Axis Mutual Fund", ("axis mutual", "axis ")),
    ("Nippon India Mutual Fund", ("nippon india",)),
    ("Kotak Mutual Fund", ("kotak",)),
    ("UTI Mutual Fund", ("uti mutual", "uti ")),
    ("Mirae Asset Mutual Fund", ("mirae asset",)),
    ("DSP Mutual Fund", ("dsp mutual", "dsp ")),
    ("Motilal Oswal Mutual Fund", ("motilal oswal",)),
    ("Tata Mutual Fund", ("tata mutual",)),
    ("Aditya Birla Sun Life Mutual Fund", ("aditya birla", "birla sun life")),
]
FUND_HOUSE_DISPLAY = {
    "Kotak Mahindra Mutual Fund": "Kotak Mutual Fund",
}
PARSED_PLAN_SQL = ("CASE WHEN LOCATE('|', c.company_name) > 0 THEN "
                   "COALESCE(NULLIF(s.scheme_plan, ''), "
                   "NULLIF(TRIM(SUBSTRING_INDEX(SUBSTRING_INDEX(c.company_name, '|', 2), '|', -1)), '')) "
                   "ELSE NULLIF(s.scheme_plan, '') END")
PARSED_OPTION_SQL = ("CASE WHEN LOCATE('|', c.company_name) > 0 THEN "
                     "COALESCE(NULLIF(s.scheme_option, ''), "
                     "NULLIF(TRIM(SUBSTRING_INDEX(c.company_name, '|', -1)), '')) "
                     "ELSE NULLIF(s.scheme_option, '') END")


def normalise_category(value):
    return CATEGORIES.get((value or "").strip().lower())


def list_category_condition(value):
    """Map friendly catalogue tabs onto stored asset categories.

    Index and Index Fund are stored separately, but users see one "Indices"
    tab. "Other" means the remaining supported assets, never a way to present
    reference-only instruments as tradable.
    """
    key = (value or "").strip().lower()
    if key in ("", "all"):
        return None, []
    if key in ("stock", "stocks", "equity"):
        return "s.asset_category='Equity'", []
    if key in ("index", "indices", "index fund", "index funds"):
        return "s.asset_category IN ('Index','Index Fund')", []
    if key == "other":
        return ("s.asset_category NOT IN ('Equity','Mutual Fund','ETF','Index',"
                "'Index Fund','Forex')"), []
    mapped = CATEGORIES.get(key)
    if mapped:
        return "s.asset_category=%s", [mapped]
    return "s.asset_category=%s", [value]


def display_name(row):
    """Readable company/scheme name; never a database code."""
    raw = (row.get("company_name") or row.get("name") or "").strip()
    if row.get("asset_category") == "Mutual Fund":
        scheme, _plan, _option = scheme_fields(row)
        return scheme or raw or "Unnamed scheme"
    if not raw:
        return (row.get("symbol") or "").strip() or "Unnamed instrument"
    normalised = NAME_ALIASES.get(raw)
    if normalised:
        return normalised
    return re.sub(r"\s+Ltd\.?$", " Limited", raw).strip()


def display_sector(row):
    raw = (row.get("sector") or "").strip()
    return SECTOR_ALIASES.get(raw, raw) or "—"


def scheme_fields(row):
    """Return scheme/plan/option from the dedicated columns or AMFI fallback text."""
    parts = [part.strip() for part in (row.get("company_name") or "").split("|")]
    scheme = (row.get("scheme_name") or "").strip() or (parts[0] if parts else "")
    plan = (row.get("scheme_plan") or "").strip() or (parts[1] if len(parts) > 1 else "")
    option = (row.get("scheme_option") or "").strip() or (parts[2] if len(parts) > 2 else "")
    text = f"{scheme} {plan} {option}".lower()
    if not plan:
        if "direct" in text:
            plan = "Direct Plan"
        elif "regular" in text:
            plan = "Regular Plan"
    if not option:
        if "idcw" in text or "dividend" in text:
            option = "IDCW"
        elif "growth" in text:
            option = "Growth"
    return scheme[:180], plan[:30], option[:60]


def display_fund_house(row):
    """Actual AMC name, normalised only for display/filtering."""
    amc = (row.get("amc_name") or row.get("industry") or "").strip()
    lowered = amc.lower()
    if "mutual fund" in lowered:
        return FUND_HOUSE_DISPLAY.get(amc, amc)
    text = f"{row.get('scheme_name') or ''} {row.get('company_name') or ''} {amc}".lower()
    for label, needles in FUND_HOUSE_PATTERNS:
        if any(needle in text for needle in needles):
            return label
    return amc or "Other fund house"


def _amc_condition(label):
    """Allow filtering by friendly fund-house names without changing stored data."""
    pattern_label = next((key for key, _ in FUND_HOUSE_PATTERNS if key == label), None)
    if not pattern_label:
        stored_label = next((key for key, shown in FUND_HOUSE_DISPLAY.items() if shown == label), label)
        pattern_label = next((key for key, _ in FUND_HOUSE_PATTERNS if key == stored_label), label)
    needles = [needle for known, found in FUND_HOUSE_PATTERNS if known == pattern_label for needle in found]
    if not needles:
        needles = [label.lower()]
    conditions, params = [], []
    for needle in needles:
        like = f"%{needle.lower()}%"
        conditions.extend([
            "LOWER(COALESCE(s.amc_name,'')) LIKE %s",
            "LOWER(COALESCE(c.industry,'')) LIKE %s",
            "LOWER(COALESCE(s.scheme_name,'')) LIKE %s",
            "LOWER(COALESCE(c.company_name,'')) LIKE %s",
        ])
        params.extend([like] * 4)
    return "(" + " OR ".join(conditions) + ")", params


def _search_condition(search):
    """Search readable labels as well as the underlying catalogue values."""
    like = f"%{search}%"
    conditions = [
        "s.symbol LIKE %s", "c.company_name LIKE %s", "c.sector LIKE %s",
        "c.industry LIKE %s", "s.asset_category LIKE %s", "s.exchange LIKE %s",
        "s.scheme_name LIKE %s", "s.amc_name LIKE %s", "s.amfi_code LIKE %s",
    ]
    params = [like] * len(conditions)
    lower = search.casefold()
    for stored, friendly in list(SECTOR_ALIASES.items()) + list(NAME_ALIASES.items()):
        if stored.casefold().startswith(lower) or friendly.casefold().startswith(lower):
            conditions.append("c.sector=%s" if stored in SECTOR_ALIASES else "c.company_name=%s")
            params.append(stored)
    return "(" + " OR ".join(conditions) + ")", params


def _enrich(row, with_history=False, investor_id=None):
    """Expose only manually recorded current prices, never seeded/reference values."""
    price = None
    if investor_id and row:
        latest = query("SELECT price FROM manual_price WHERE investor_id=%s AND stock_id=%s",
                       (investor_id, row["stock_id"]), fetchone=True)
        if latest:
            price = latest["price"]
    row["price"] = float(price) if price is not None else None
    row["priceDisplay"] = "Not Updated" if price is None else f"₹{float(price):,.2f}"
    row["priceSource"] = "MANUAL" if price is not None else "NOT_UPDATED"
    row["displayName"] = display_name(row)
    row["displaySector"] = display_sector(row)
    if row.get("asset_category") == "Mutual Fund":
        scheme, plan, option = scheme_fields(row)
        row["schemeName"] = scheme
        row["schemePlan"] = plan
        row["schemeOption"] = option
        row["fundHouse"] = display_fund_house(row)
    row["referenceNav"] = float(row["reference_nav"]) if row.get("reference_nav") is not None else None
    row["referenceNavDate"] = row.get("reference_nav_date")
    row["referenceSource"] = row.get("reference_source") or None
    row["amfiCode"] = row.get("amfi_code") or None
    row["amcName"] = row.get("amc_name") or None
    row["schemeType"] = row.get("scheme_type") or None
    row["schemeCategory"] = row.get("scheme_category") or None
    row["schemeSubcategory"] = row.get("scheme_subcategory") or None
    row["benchmark"] = row.get("benchmark") or None
    row["isCustom"] = bool(row.get("is_custom"))
    row["createdByInvestorId"] = row.get("created_by_investor_id")
    row["isInvestable"] = bool(row.get("is_investable"))
    row["name"] = row.get("company_name")
    row["category"] = row.get("asset_category")
    row["exchangeName"] = row.get("exchange")
    row["industryName"] = row.get("industry")
    row["change"] = 0.0
    row["changePct"] = 0.0
    if with_history and row:
        hist = []
        if investor_id:
            hist = query("""SELECT valuation_date AS date, price
                            FROM manual_price_history
                            WHERE investor_id=%s AND stock_id=%s
                            ORDER BY valuation_date, price_entry_id""",
                         (investor_id, row["stock_id"])) or []
        if hist and len(hist) >= 2:
            latest_price = float(hist[-1]["price"])
            previous = float(hist[-2]["price"])
            row["change"] = round(latest_price - previous, 2)
            row["changePct"] = round((latest_price - previous) / previous * 100, 2) if previous else 0.0
        row["history"] = hist
    return row


@stock_bp.route("", methods=["GET"])
def list_stocks():
    """Paginated, filterable search across the full catalogue (17k+ instruments)."""
    category = request.args.get("category")
    exchange = request.args.get("exchange")
    sector = request.args.get("sector")
    industry = request.args.get("industry")
    search = (request.args.get("search") or "").strip()
    investable = request.args.get("investable")
    amc = request.args.get("amc")
    plan = request.args.get("plan")
    option = request.args.get("option")
    scheme_type = request.args.get("schemeType")
    scheme_category = request.args.get("schemeCategory")
    subcategory = request.args.get("schemeSubcategory")
    nav_status = request.args.get("navStatus")
    sort = request.args.get("sort", "name")
    try:
        page = max(1, int(request.args.get("page", 1)))
        page_size = min(100, max(1, int(request.args.get("pageSize", 24))))
    except ValueError:
        page, page_size = 1, 24

    where, params = [], []
    category_sql, category_params = list_category_condition(category)
    if category_sql:
        where.append(category_sql); params += category_params
    if exchange and exchange != "ALL":
        where.append("s.exchange=%s"); params.append(exchange.upper())
    if sector and sector != "ALL":
        stored = next((key for key, label in SECTOR_ALIASES.items() if label == sector), sector)
        where.append("c.sector=%s"); params.append(stored)
    if industry and industry != "ALL":
        where.append("c.industry=%s"); params.append(industry)
    if amc and amc != "ALL":
        condition, amc_params = _amc_condition(amc)
        where.append(condition); params += amc_params
    if plan and plan != "ALL":
        where.append(f"LOWER(COALESCE({PARSED_PLAN_SQL}, ''))=LOWER(%s)"); params.append(plan)
    if option and option != "ALL":
        where.append(f"LOWER(COALESCE({PARSED_OPTION_SQL}, ''))=LOWER(%s)"); params.append(option)
    if scheme_type and scheme_type != "ALL":
        where.append("s.scheme_type=%s"); params.append(scheme_type)
    if scheme_category and scheme_category != "ALL":
        where.append("s.scheme_category=%s"); params.append(scheme_category)
    if subcategory and subcategory != "ALL":
        where.append("s.scheme_subcategory=%s"); params.append(subcategory)
    if nav_status == "available":
        where.append("s.reference_nav IS NOT NULL")
    elif nav_status == "missing":
        where.append("s.reference_nav IS NULL")
    if search:
        condition, search_params = _search_condition(search.lower())
        where.append(condition); params += search_params
    if investable in ("true", "false"):
        where.append("s.is_investable=%s"); params.append(1 if investable == "true" else 0)

    clause = " WHERE " + " AND ".join(where) if where else ""
    total = query(f"SELECT COUNT(*) AS n FROM stock s JOIN company c ON c.company_id=s.company_id{clause}",
                  tuple(params), fetchone=True)["n"]

    # Catalogue rows never carry a current price. Reference NAVs are kept in a
    # separate clearly labelled column and are not shown as live valuations.
    scheme_expr = "COALESCE(NULLIF(s.scheme_name, ''), c.company_name)"
    orders = {
        "name": ("CASE WHEN s.asset_category='Mutual Fund' THEN "
                 f"LOWER(COALESCE(NULLIF(s.scheme_name,''), SUBSTRING_INDEX(c.company_name,'|',1))) "
                 "ELSE LOWER(c.company_name) END, s.symbol"),
        "symbol": "s.symbol",
        "price": "s.reference_nav IS NULL, s.reference_nav DESC, c.company_name",
        "updated": "s.last_updated DESC",
        "fundHouse": ("LOWER(COALESCE(s.amc_name, c.industry)), "
                      f"LOWER({scheme_expr}), s.symbol"),
    }
    order = orders.get(sort, orders["name"])
    rows = query(f"""SELECT s.*, c.company_name, c.sector, c.industry
                      FROM stock s JOIN company c ON c.company_id=s.company_id{clause}
                      ORDER BY {order} LIMIT %s OFFSET %s""",
                  tuple(params + [page_size, (page - 1) * page_size])) or []

    categories = query("SELECT asset_category AS value, COUNT(*) AS n FROM stock GROUP BY asset_category ORDER BY asset_category")
    exchanges = query("SELECT exchange AS value, COUNT(*) AS n FROM stock GROUP BY exchange ORDER BY exchange")
    amc_rows = query("""SELECT s.amc_name, c.industry, s.scheme_name, s.scheme_plan, s.scheme_option, c.company_name
                          FROM stock s JOIN company c ON c.company_id=s.company_id
                          WHERE s.asset_category='Mutual Fund' LIMIT 10000""") or []
    amc_counts = {}
    for row in amc_rows:
        label = display_fund_house(row)
        amc_counts[label] = amc_counts.get(label, 0) + 1
    amcs = [{"value": label, "n": n} for label, n in sorted(amc_counts.items())]
    plan_counts, option_counts = {}, {}
    for row in amc_rows:
        _scheme, plan, option = scheme_fields(row)
        if plan:
            plan_counts[plan] = plan_counts.get(plan, 0) + 1
        if option:
            option_counts[option] = option_counts.get(option, 0) + 1
    plans = [{"value": label, "n": n} for label, n in sorted(plan_counts.items())]
    options = [{"value": label, "n": n} for label, n in sorted(option_counts.items())]
    scheme_categories = query("""SELECT scheme_category AS value, COUNT(*) AS n FROM stock
                                 WHERE scheme_category IS NOT NULL
                                 GROUP BY scheme_category ORDER BY n DESC LIMIT 80""")
    subcategories = query("""SELECT scheme_subcategory AS value, COUNT(*) AS n FROM stock
                              WHERE scheme_subcategory IS NOT NULL
                              GROUP BY scheme_subcategory ORDER BY n DESC LIMIT 100""")
    sectors = query("""SELECT c.sector AS raw, COUNT(*) AS n FROM stock s
                        JOIN company c ON c.company_id=s.company_id
                        WHERE c.sector IS NOT NULL
                        GROUP BY c.sector ORDER BY n DESC LIMIT 100""")
    sector_counts = {}
    for item in sectors or []:
        label = display_sector(item)
        sector_counts[label] = sector_counts.get(label, 0) + int(item["n"])
    sectors = [{"value": label, "n": n} for label, n in sorted(sector_counts.items())]
    industries = query("""SELECT c.industry AS value, COUNT(*) AS n FROM stock s
                           JOIN company c ON c.company_id=s.company_id
                           WHERE c.industry IS NOT NULL
                           GROUP BY c.industry ORDER BY n DESC LIMIT 100""")
    return jsonify({
        "stocks": [_enrich(r) for r in rows],
        "total": total, "page": page, "pageSize": page_size,
        "hasMore": page * page_size < total,
        "facets": {"categories": categories or [], "exchanges": exchanges or [],
                   "amcs": amcs or [], "fundHouses": amcs or [], "plans": plans or [],
                   "options": options or [], "schemeCategories": scheme_categories or [],
                   "subcategories": subcategories or [], "sectors": sectors or [],
                   "industries": industries or []},
    })


# Discovery-only groups. They are built from verified AMFI rows, grouped by the
# real fund house and sorted alphabetically. They are not a ranking.
FUND_HOUSE_LIMIT = 25


def _fund_house_group_key(row):
    label = display_fund_house(row)
    return label if label in {name for name, _ in FUND_HOUSE_PATTERNS} else "Other available fund houses"


@stock_bp.route("/popular-mutual-funds", methods=["GET"])
def popular_mutual_funds():
    """Verified AMFI schemes grouped by fund house, with no invented ranking."""
    conditions, params = [], []
    for _label, needles in FUND_HOUSE_PATTERNS:
        for needle in needles:
            like = f"%{needle.lower()}%"
            conditions.extend([
                "LOWER(COALESCE(s.amc_name,'')) LIKE %s",
                "LOWER(COALESCE(c.industry,'')) LIKE %s",
                "LOWER(COALESCE(s.scheme_name,'')) LIKE %s",
                "LOWER(COALESCE(c.company_name,'')) LIKE %s",
            ])
            params += [like] * 4
    rows = query(f"""SELECT s.*, c.company_name, c.sector, c.industry
                      FROM stock s JOIN company c ON c.company_id=s.company_id
                      WHERE s.asset_category='Mutual Fund' AND s.reference_nav IS NOT NULL
                        AND s.amfi_code IS NOT NULL AND ({' OR '.join(conditions)})
                      ORDER BY LOWER(COALESCE(s.scheme_name, c.company_name)), s.amfi_code
                      LIMIT 10000""", tuple(params)) or []
    grouped = {}
    seen = set()
    for row in rows:
        key = row.get("amfi_code") or row.get("stock_id")
        if key in seen:
            continue
        seen.add(key)
        grouped.setdefault(_fund_house_group_key(row), []).append(row)
    groups = []
    for house in sorted(grouped, key=lambda value: (value == "Other available fund houses", value.lower())):
        source_rows = grouped[house]
        items = []
        for row in source_rows[:FUND_HOUSE_LIMIT]:
            item = _enrich(row)
            item["fundHouse"] = house
            items.append(item)
        groups.append({
            "fundHouse": house,
            "items": items,
            "totalSchemes": len(source_rows),
            "isRanking": False,
        })
    return jsonify({
        "groups": groups,
        "source": "AMFI NAVAll.txt",
        "isRanking": False,
        "note": ("Verified AMFI schemes grouped by fund house and ordered alphabetically. "
                 "Distinct plans and options remain separate. This is a discovery aid, "
                 "not a recommendation or performance ranking."),
    })


@stock_bp.route("/<int:stock_id>", methods=["GET"])
def get_stock(stock_id):
    row = query("""SELECT s.*, c.company_name, c.sector, c.industry
                    FROM stock s JOIN company c ON c.company_id=s.company_id
                    WHERE s.stock_id=%s""", (stock_id,), fetchone=True)
    if not row:
        return jsonify({"error": "Asset not found"}), 404
    return jsonify({"stock": _enrich(row, with_history=True)})


@stock_bp.route("/custom", methods=["POST"])
@auth_required
def create_custom_asset():
    data = request.get_json() or {}
    name = (data.get("name") or "").strip()
    symbol = (data.get("symbol") or "").strip().upper()
    category = normalise_category(data.get("category"))
    exchange = (data.get("exchange") or "").strip().upper()
    sector = (data.get("sector") or "").strip() or "Custom"
    if not name or not symbol or not category or not exchange:
        return jsonify({"error": "name, symbol, a valid category and exchange are required"}), 400
    if len(symbol) > 20:
        return jsonify({"error": "symbol is too long (max 20 characters)"}), 400

    existing = query("""SELECT s.*, c.company_name, c.sector, c.industry FROM stock s
                         JOIN company c ON c.company_id=s.company_id
                         WHERE s.symbol=%s AND s.exchange=%s""", (symbol, exchange), fetchone=True)
    if existing:
        return jsonify({"stock": _enrich(existing), "created": False,
                        "message": "An asset with this symbol already exists on this exchange"}), 200

    # A catalogue entry never carries a current market price. Prices are recorded
    # later through /api/prices for a specific investor and a specific date.
    query("""INSERT INTO stock
             (company_id, symbol, exchange, current_price, last_updated, asset_category,
              is_custom, created_by_investor_id, instrument_type, listing_status,
              price_source, is_investable)
             VALUES (%s,%s,%s,NULL,NOW(),%s,1,%s,'CUSTOM','ACTIVE','UNAVAILABLE',%s)""",
          (company_id_from(name, sector, data), symbol, exchange, category,
           request.investor_id, 0 if category in REFERENCE_ONLY else 1), commit=True)
    row = query("""SELECT s.*, c.company_name, c.sector, c.industry FROM stock s
                    JOIN company c ON c.company_id=s.company_id
                    WHERE s.symbol=%s AND s.exchange=%s""", (symbol, exchange), fetchone=True)
    return jsonify({"stock": _enrich(row), "created": True,
                    "message": "Asset added. Current price is empty until you record it manually."}), 201


def company_id_from(name, sector, data):
    company = query("SELECT company_id FROM company WHERE company_name=%s", (name,), fetchone=True)
    if company:
        return company["company_id"]
    query("INSERT INTO company (company_name, sector, industry) VALUES (%s,%s,%s)",
          (name, sector[:100], (data.get("industry") or "Custom")[:120]), commit=True)
    return query("SELECT company_id FROM company WHERE company_name=%s", (name,), fetchone=True)["company_id"]


@stock_bp.route("/<int:stock_id>/price", methods=["PUT"])
@auth_required
def update_price(stock_id):
    """Backward-compatible alias that writes only investor-scoped manual prices."""
    data = request.get_json() or {}
    try:
        price = float(data.get("price"))
    except (TypeError, ValueError):
        return jsonify({"error": "A numeric price is required"}), 400
    if price <= 0 or price > 100000000:
        return jsonify({"error": "price must be between 0 and 100,000,000"}), 400

    raw_date = str(data.get("valuation_date") or date.today().isoformat())
    try:
        valuation_date = date.fromisoformat(raw_date)
    except ValueError:
        return jsonify({"error": "valuation_date must be in YYYY-MM-DD format"}), 400
    if valuation_date > date.today():
        return jsonify({"error": "valuation_date cannot be in the future"}), 400
    if not owns_stock(request.investor_id, stock_id):
        return jsonify({"error": "Asset not found in your portfolios"}), 404

    try:
        _entry_id, latest = save_price_entry(request.investor_id, stock_id, price, valuation_date)
    except Exception as exc:
        return jsonify({"error": f"Could not save price: {exc}"}), 400

    row = query("""SELECT s.*, c.company_name, c.sector, c.industry FROM stock s
                   JOIN company c ON c.company_id=s.company_id WHERE s.stock_id=%s""",
                (stock_id,), fetchone=True)
    stock = _enrich(row, with_history=True, investor_id=request.investor_id)
    return jsonify({"stock": stock, "latest": latest,
                    "message": "Price updated (Manually Updated)"})


@stock_bp.route("/<int:stock_id>/history", methods=["GET"])
@auth_required
def stock_history(stock_id):
    """Backward-compatible alias for investor-scoped manual price history."""
    if not owns_stock(request.investor_id, stock_id) and not query(
            "SELECT 1 FROM manual_price_history WHERE investor_id=%s AND stock_id=%s LIMIT 1",
            (request.investor_id, stock_id), fetchone=True):
        return jsonify({"history": [], "available": False, "message": "Not Available"})
    rows = query("""SELECT valuation_date AS date, price FROM manual_price_history
                    WHERE investor_id=%s AND stock_id=%s ORDER BY valuation_date, price_entry_id""",
                 (request.investor_id, stock_id)) or []
    return jsonify({"history": rows, "available": bool(rows),
                    "message": None if rows else "Not Available"})


def _get_stock_row(stock_id):
    return query("""SELECT s.*, c.company_name, c.sector, c.industry
                     FROM stock s JOIN company c ON c.company_id=s.company_id
                     WHERE s.stock_id=%s""", (stock_id,), fetchone=True)


def _asset_reason():
    reason = (request.get_json(silent=True) or {}).get("reason")
    return str(reason or "").strip()[:500] or None


@stock_bp.route("/<int:stock_id>/deletion-preview", methods=["GET"])
@auth_required
def preview_delete_asset(stock_id):
    """Show asset details and every dependency before any deletion is allowed."""
    stock = _get_stock_row(stock_id)
    if not stock:
        return jsonify({"error": "Asset not found"}), 404
    conn = get_db()
    cur = conn.cursor(dictionary=True)
    try:
        return jsonify(asset_preview(cur, stock, request.investor_id))
    finally:
        cur.close(); conn.close()


@stock_bp.route("/<int:stock_id>", methods=["DELETE"])
@auth_required
def delete_asset(stock_id):
    """Delete only an unreferenced custom asset owned by the signed-in investor."""
    stock = _get_stock_row(stock_id)
    if not stock:
        return jsonify({"error": "Asset not found"}), 404
    conn = get_db()
    cur = conn.cursor(dictionary=True)
    try:
        result, validation = delete_custom_asset(cur, stock, request.investor_id,
                                                 _asset_reason())
        if result is None:
            return jsonify({
                "error": "Deletion blocked to protect financial data integrity",
                "reasons": validation["reasons"],
                "dependencies": validation["dependencies"],
                "counts": validation["counts"],
                "canDelete": False,
            }), 409
        conn.commit()
        return jsonify({
            "deleted": True,
            "auditId": result["deletionId"],
            "stockId": stock_id,
            "symbol": stock["symbol"],
            "counts": result["counts"],
            "message": ("Custom asset deleted. No transaction, dividend, SIP, holding "
                        "or price-history record was changed."),
        })
    except Exception as exc:
        conn.rollback()
        return jsonify({"error": str(exc)}), 400
    finally:
        cur.close(); conn.close()
