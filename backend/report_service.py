"""Server-side Portfolio Analytics PDF report generator.

Reuses the authoritative backend valuation (routes.valuation_routes.compute_valuation),
SIP calculation (sip_calculation), official NAV lookup (sip_routes._latest_official_nav),
and deletion-service ledger replay. No financial figures are recomputed here.
"""
import datetime as dt
import io
import os
from decimal import Decimal

from reportlab.lib import colors
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle,
                               PageBreak, KeepTogether)
from reportlab.graphics.shapes import Drawing
from reportlab.graphics.charts.piecharts import Pie
from reportlab.graphics.charts.barcharts import VerticalBarChart

from db import query, get_db
from deletion_service import fetch_transactions, replay, money, ACTIVE_TX
from routes.valuation_routes import compute_valuation
from routes.stock_routes import display_fund_house, scheme_fields
from sip_calculation import month_sequence
from routes.sip_routes import SIP_SELECT, _enrich as enrich_sip

# Prefer a TrueType font that contains the Indian rupee glyph; fall back to
# Helvetica (with an "Rs." prefix) when no such font is available.
FONT = "Helvetica"
FONT_BOLD = "Helvetica-Bold"
FONT_ITALIC = "Helvetica-Oblique"
CURRENCY_SYMBOL = "Rs. "
for _path, _name, _target in (
        ("C:/Windows/Fonts/arial.ttf", "ReportFont", "FONT"),
        ("C:/Windows/Fonts/arialbd.ttf", "ReportFont-Bold", "FONT_BOLD"),
        ("C:/Windows/Fonts/ariali.ttf", "ReportFont-Italic", "FONT_ITALIC")):
    try:
        if os.path.exists(_path):
            pdfmetrics.registerFont(TTFont(_name, _path))
            if _target == "FONT":
                FONT = _name
            elif _target == "FONT_BOLD":
                FONT_BOLD = _name
            elif _target == "FONT_ITALIC":
                FONT_ITALIC = _name
    except Exception:
        pass

NAVY = colors.HexColor("#0f172a")
BLUE = colors.HexColor("#2563eb")
GREEN = colors.HexColor("#16a34a")
RED = colors.HexColor("#dc2626")
GREY = colors.HexColor("#64748b")
LIGHT = colors.HexColor("#f1f5f9")
BORDER = colors.HexColor("#e2e8f0")


def _inr(value):
    if value is None:
        return "Not Available"
    try:
        n = float(value)
    except (TypeError, ValueError):
        return "Not Available"
    if n != n:  # nan
        return "Not Available"
    neg = n < 0
    s = f"{abs(n):.2f}"
    intpart, frac = s.split(".")
    if len(intpart) <= 3:
        grouped = intpart
    else:
        last3 = intpart[-3:]
        rest = intpart[:-3]
        groups = []
        while len(rest) > 2:
            groups.insert(0, rest[-2:])
            rest = rest[:-2]
        if rest:
            groups.insert(0, rest)
        grouped = ",".join(groups + [last3])
    result = CURRENCY_SYMBOL + grouped + "." + frac
    return ("-" + result) if neg else result


def _date_text(value):
    if value is None:
        return "Not Available"
    if isinstance(value, (dt.datetime, dt.date)):
        return value.strftime("%Y-%m-%d")
    text = str(value)
    return text[:10] if text else "Not Available"


def _safe(value, fallback=" - "):
    if value is None:
        return fallback
    text = str(value).strip()
    return text if text else fallback


def _num(value, digits=2):
    if value is None:
        return "Not Available"
    try:
        return f"{float(value):,.{digits}f}"
    except (TypeError, ValueError):
        return "Not Available"


def gather_report_data(investor_id, portfolio_id=None):
    investor = query(
        "SELECT investor_id, name, username, email, registration_date "
        "FROM investor WHERE investor_id=%s", (investor_id,), fetchone=True) or {}
    if portfolio_id is not None:
        portfolios = query(
            "SELECT * FROM portfolio WHERE portfolio_id=%s AND investor_id=%s",
            (portfolio_id, investor_id)) or []
    else:
        portfolios = query(
            "SELECT * FROM portfolio WHERE investor_id=%s ORDER BY portfolio_id",
            (investor_id,)) or []
    portfolios = list(portfolios)

    portfolio_valuations = []
    all_holdings = []
    for p in portfolios:
        v = compute_valuation(investor_id, p["portfolio_id"], dt.date.today())
        if v:
            portfolio_valuations.append(v)
            for h in v.get("holdings", []) or []:
                hh = dict(h)
                hh["_portfolio"] = p["portfolio_name"]
                all_holdings.append(hh)

    # stock lookup for MF fields
    stock_ids = list({h["stockId"] for h in all_holdings if h.get("stockId") is not None})
    stock_map = {}
    if stock_ids:
        placeholders = ",".join(["%s"] * len(stock_ids))
        rows = query(
            f"SELECT s.*, c.company_name, c.sector, c.industry "
            f"FROM stock s JOIN company c ON c.company_id=s.company_id "
            f"WHERE s.stock_id IN ({placeholders})", tuple(stock_ids)) or []
        for r in rows:
            stock_map[r["stock_id"]] = r

    # SIPs
    as_of = dt.date.today()
    sip_rows = query(
        SIP_SELECT + " WHERE sip.investor_id=%s "
        "ORDER BY CASE sip.status WHEN 'ACTIVE' THEN 0 ELSE 1 END, sip.sip_id DESC",
        (investor_id,)) or []
    sips = []
    for r in sip_rows:
        rr = dict(r)
        try:
            sips.append(enrich_sip(rr, as_of))
        except Exception:
            sips.append(rr)

    # recent transactions
    conn = get_db()
    cur = conn.cursor(dictionary=True)
    transactions = []
    try:
        cur.execute(
            "SELECT t.*, s.symbol, s.exchange, s.asset_category, c.company_name "
            "FROM transaction t JOIN stock s ON s.stock_id=t.stock_id "
            "JOIN company c ON c.company_id=s.company_id "
            "JOIN portfolio p ON p.portfolio_id=t.portfolio_id "
            "WHERE p.investor_id=%s AND NOT EXISTS "
            "(SELECT 1 FROM transaction_deletion_audit d WHERE d.transaction_id=t.transaction_id) "
            "ORDER BY t.transaction_date DESC, t.transaction_id DESC LIMIT 20",
            (investor_id,))
        transactions = cur.fetchall() or []
        by_port = {}
        for t in transactions:
            by_port.setdefault(t["portfolio_id"], []).append(t)
        for pid, vis in by_port.items():
            recalc = replay(fetch_transactions(cur, pid))
            for t in vis:
                if t["transaction_type"] == "SELL":
                    t["realized_pnl"] = money(
                        recalc["txRealized"].get(t["transaction_id"]) or 0)
                else:
                    t["realized_pnl"] = None
    finally:
        cur.close()
        conn.close()

    # dividends
    dividends = query(
        "SELECT d.*, s.symbol, c.company_name FROM dividend d "
        "JOIN stock s ON s.stock_id=d.stock_id "
        "JOIN company c ON c.company_id=s.company_id "
        "JOIN portfolio p ON p.portfolio_id=d.portfolio_id "
        "WHERE p.investor_id=%s "
        "ORDER BY d.payment_date DESC, d.dividend_id DESC", (investor_id,)) or []
    total_dividends = sum(float(d.get("dividend_amount") or 0) for d in dividends)

    # aggregates
    total_investment = sum(float(v.get("totalInvestment") or 0) for v in portfolio_valuations)
    priced_valuation_sum = sum(float(v.get("pricedValuation") or 0) for v in portfolio_valuations)
    valuation_complete = (all(v.get("valuationComplete") for v in portfolio_valuations)
                          if portfolio_valuations else True)
    if valuation_complete and portfolio_valuations:
        current_valuation = sum(float(v.get("currentValuation") or 0) for v in portfolio_valuations)
        total_returns = sum(float(v.get("totalReturns") or 0) for v in portfolio_valuations)
        returns_pct = (total_returns / total_investment * 100) if total_investment > 0 else None
    else:
        current_valuation = None
        total_returns = None
        returns_pct = None
    total_realized = sum(float(v.get("realizedPnl") or 0) for v in portfolio_valuations)
    assets_needing = sum(int(v.get("assetsNeedingPrice") or 0) for v in portfolio_valuations)
    holding_count = sum(int(v.get("holdingCount") or 0) for v in portfolio_valuations)
    mf_count = sum(1 for h in all_holdings if h.get("assetCategory") == "Mutual Fund")
    stock_count = holding_count - mf_count
    active_sips = sum(1 for s in sips if str(
        s.get("status") or s.get("sipStatus") or "").upper() == "ACTIVE")

    # sectors
    sectors = {}
    for h in all_holdings:
        sec = (h.get("sector") or "").strip()
        if not sec or sec == "-" or sec.lower() in ("unknown", "none", "null", ""):
            sec = "Unknown / Unclassified"
        entry = sectors.setdefault(sec, {
            "sector": sec, "count": 0, "invested": 0.0, "value": 0.0,
            "priced": 0, "profit": 0.0, "has_profit": False})
        entry["count"] += 1
        entry["invested"] += float(h.get("totalInvestment") or 0)
        if h.get("currentValuation") is not None:
            entry["value"] += float(h.get("currentValuation") or 0)
            entry["priced"] += 1
            if h.get("profitLoss") is not None:
                entry["profit"] += float(h.get("profitLoss") or 0)
                entry["has_profit"] = True
    sector_list = sorted(sectors.values(), key=lambda x: -x["invested"])
    num_sectors = len(sectors)

    # asset allocation by type
    by_type = {}
    for h in all_holdings:
        key = h.get("assetCategory") or "Other"
        by_type[key] = by_type.get(key, 0.0) + float(h.get("totalInvestment") or 0)
    type_list = sorted(by_type.items(), key=lambda x: -x[1])

    return {
        "investor": investor,
        "portfolios": portfolios,
        "portfolio_valuations": portfolio_valuations,
        "holdings": all_holdings,
        "stock_map": stock_map,
        "sips": sips,
        "transactions": transactions,
        "dividends": dividends,
        "total_dividends": total_dividends,
        "total_realized": total_realized,
        "total_investment": total_investment,
        "current_valuation": current_valuation,
        "priced_valuation_sum": priced_valuation_sum,
        "valuation_complete": valuation_complete,
        "total_returns": total_returns,
        "returns_pct": returns_pct,
        "assets_needing": assets_needing,
        "holding_count": holding_count,
        "mf_count": mf_count,
        "stock_count": stock_count,
        "num_sectors": num_sectors,
        "sector_list": sector_list,
        "type_list": type_list,
        "active_sips": active_sips,
        "generated_at": dt.datetime.now(),
    }


def _footer(canvas, doc):
    canvas.saveState()
    canvas.setFont(FONT, 8)
    canvas.setFillColor(GREY)
    canvas.drawString(15 * mm, 10 * mm,
                     "InvestIQ Portfolio Report  |  Confidential  |  "
                     "Generated from recorded trades, dividends and manual prices only.")
    canvas.drawRightString(A4[0] - 15 * mm, 10 * mm, f"Page {doc.page}")
    canvas.restoreState()


def _title_block(styles, data):
    story = []
    name = _safe(data["investor"].get("name") or data["investor"].get("username"), "Investor")
    email = _safe(data["investor"].get("email"), "")
    gen = data["generated_at"]
    story.append(Paragraph("InvestIQ", ParagraphStyle("brand", parent=styles["Normal"],
        fontName=FONT_BOLD, fontSize=16, textColor=BLUE, spaceAfter=0)))
    story.append(Paragraph("Portfolio Analytics Report", ParagraphStyle("title", parent=styles["Normal"],
        fontName=FONT_BOLD, fontSize=20, textColor=NAVY, spaceAfter=2)))
    story.append(Paragraph("Personal investment snapshot - stocks, mutual funds, SIPs, dividends and analytics",
        ParagraphStyle("sub", parent=styles["Normal"], fontSize=9, textColor=GREY, spaceAfter=8)))
    info = [
        ["Customer", name],
        ["Email", email],
        ["Report generated", gen.strftime("%Y-%m-%d %H:%M:%S") + " (server time)"],
        ["Valuation as of", dt.date.today().isoformat()],
        ["Valuation status", "Complete" if data["valuation_complete"] else
         f"Incomplete - {data['assets_needing']} asset(s) need a price"],
    ]
    t = Table(info, colWidths=[45 * mm, 120 * mm])
    t.setStyle(TableStyle([
        ("FONTNAME", (0, 0), (0, -1), FONT_BOLD),
        ("FONTSIZE", (0, 0), (-1, -1), 9),
        ("TEXTCOLOR", (0, 0), (0, -1), GREY),
        ("TEXTCOLOR", (1, 0), (1, -1), NAVY),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
        ("TOPPADDING", (0, 0), (-1, -1), 2),
    ]))
    story.append(t)
    story.append(Spacer(1, 6 * mm))
    note = ("All monetary values are in Indian Rupees (INR). Holdings, cost basis, realised P&amp;L and "
            "unrealised P&amp;L are derived only from your recorded BUY/SELL trades and manually entered "
            "prices. No live market data, broker feeds or simulated values are used.")
    story.append(Paragraph(note, ParagraphStyle("note", parent=styles["Normal"], fontSize=8,
        textColor=GREY, leading=10, spaceAfter=8)))
    return story


def _section(title, styles):
    return [Spacer(1, 4 * mm),
            Paragraph(title, ParagraphStyle("h", parent=styles["Heading2"],
                fontName=FONT_BOLD, fontSize=13, textColor=NAVY, spaceBefore=6, spaceAfter=4))]


def _overview(data, styles):
    story = _section("1. Portfolio overview", styles)
    rows = [
        ["Metric", "Value"],
        ["Total invested amount", _inr(data["total_investment"])],
        ["Current portfolio valuation", _inr(data["current_valuation"]) if data["valuation_complete"]
         else f"{_inr(data['priced_valuation_sum'])} (partial)"],
        ["Total profit / loss (unrealised)", _inr(data["total_returns"])],
        ["Return percentage", (f"{data['returns_pct']:+.2f}%" if data["returns_pct"] is not None
                               else "Not Available")],
        ["Number of stocks / other assets held", str(data["stock_count"])],
        ["Number of mutual fund schemes held", str(data["mf_count"])],
        ["Total assets held", str(data["holding_count"])],
        ["Number of active SIPs", str(data["active_sips"])],
        ["Total dividends received", _inr(data["total_dividends"])],
        ["Number of sectors represented", str(data["num_sectors"])],
        ["Realised profit / loss (from sales)", _inr(data["total_realized"])],
    ]
    if not data["valuation_complete"]:
        rows.append(["Valuation note",
                     f"Partial valuation: {data['assets_needing']} of {data['holding_count']} "
                     "assets have no recorded price. Complete values are not shown as total returns."])
    t = Table(rows, colWidths=[95 * mm, 70 * mm], repeatRows=1)
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), BLUE),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), FONT_BOLD),
        ("FONTSIZE", (0, 0), (-1, -1), 9),
        ("GRID", (0, 0), (-1, -1), 0.4, BORDER),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, LIGHT]),
        ("ALIGN", (1, 0), (1, -1), "RIGHT"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]))
    story.append(t)
    return story


def _sector_chart(data):
    sectors = [s for s in data["sector_list"] if s["invested"] > 0][:8]
    if not sectors:
        return None
    drawing = Drawing(170 * mm, 70 * mm)
    pie = Pie()
    pie.x = 10 * mm
    pie.y = 5 * mm
    pie.width = 55 * mm
    pie.height = 55 * mm
    pie.data = [s["invested"] for s in sectors]
    pie.labels = [f"{s['sector']} ({s['invested']/sum(x['invested'] for x in sectors)*100:.1f}%)"
                  for s in sectors]
    pie.slices.strokeWidth = 0.5
    for i in range(len(sectors)):
        pie.slices[i].fillColor = colors.HexColor(
            ["#2563eb", "#16a34a", "#d97706", "#7c3aed", "#0891b2",
             "#db2777", "#65a30d", "#dc2626"][i % 8])
    drawing.add(pie)
    # legend
    from reportlab.graphics.shapes import String, Rect
    x0 = 75 * mm
    y0 = 60 * mm
    total = sum(s["invested"] for s in sectors)
    for i, s in enumerate(sectors):
        y = y0 - i * 6 * mm
        drawing.add(Rect(x0, y, 4 * mm, 4 * mm, fillColor=pie.slices[i].fillColor,
                        strokeColor=None))
        drawing.add(String(x0 + 6 * mm, y + 0.5 * mm,
                          f"{s['sector']}  -  {_inr(s['invested'])}  "
                          f"({s['invested']/total*100:.1f}%)",
                          fontName=FONT, fontSize=8, fillColor=NAVY))
    return drawing


def _sector_analytics(data, styles):
    story = _section("2. Sector-wise analytics", styles)
    if not data["sector_list"]:
        story.append(Paragraph("No holdings recorded yet, so sector analysis is not available.",
                               styles["Normal"]))
        return story
    rows = [["Sector", "Assets", "Invested", "Current value", "Allocation %", "P&L"]]
    total_inv = data["total_investment"] or 1
    for s in data["sector_list"]:
        rows.append([
            s["sector"], str(s["count"]), _inr(s["invested"]),
            (_inr(s["value"]) if s["priced"] == s["count"] and s["count"] > 0
             else (f"{s['priced']}/{s['count']} priced")),
            f"{s['invested']/total_inv*100:.1f}%",
            (_inr(s["profit"]) if s["has_profit"] and s["priced"] == s["count"]
             else "Not Available"),
        ])
    t = Table(rows, colWidths=[40 * mm, 14 * mm, 30 * mm, 32 * mm, 22 * mm, 27 * mm],
              repeatRows=1)
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), BLUE),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), FONT_BOLD),
        ("FONTSIZE", (0, 0), (-1, -1), 8),
        ("GRID", (0, 0), (-1, -1), 0.4, BORDER),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, LIGHT]),
        ("ALIGN", (1, 1), (-1, -1), "RIGHT"),
        ("ALIGN", (0, 0), (0, -1), "LEFT"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 2),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
    ]))
    story.append(t)
    ch = _sector_chart(data)
    if ch is not None:
        story.append(Spacer(1, 4 * mm))
        story.append(Paragraph("Sector allocation by invested amount",
                               ParagraphStyle("cap", parent=styles["Normal"], fontSize=8,
                                             textColor=GREY, spaceAfter=2)))
        story.append(ch)
    story.append(Paragraph("Assets without verified sector information are grouped under "
                           "\"Unknown / Unclassified\". Catalogue and watchlist entries "
                           "are never counted as holdings.", ParagraphStyle("fn", parent=styles["Normal"],
        fontSize=8, textColor=GREY, leading=10, spaceBefore=4)))
    return story


def _stock_holdings(data, styles):
    story = _section("3. Stock holdings", styles)
    mf_ids = {h["stockId"] for h in data["holdings"] if h.get("assetCategory") == "Mutual Fund"}
    stocks = [h for h in data["holdings"] if h.get("stockId") not in mf_ids
              or h.get("assetCategory") != "Mutual Fund"]
    # simpler: non-MF holdings
    stocks = [h for h in data["holdings"] if h.get("assetCategory") != "Mutual Fund"]
    if not stocks:
        story.append(Paragraph("No stock / non-mutual-fund holdings recorded.", styles["Normal"]))
        return story
    rows = [["Company", "Symbol", "Sector", "Qty", "Avg price", "Invested",
             "Latest price", "Price date", "Current value", "Unrealised P&L"]]
    for h in stocks:
        price = h.get("currentPrice")
        price_cell = (_inr(price) if price is not None else "Price Not Updated")
        date_cell = (_date_text(h.get("priceDate")) if price is not None else " - ")
        value_cell = (_inr(h.get("currentValuation")) if price is not None else "Not Available")
        pnl_cell = (_inr(h.get("profitLoss")) if price is not None else "Not Available")
        sector = _safe(h.get("sector"), "Unknown / Unclassified")
        if sector in ("-", " - "):
            sector = "Unknown / Unclassified"
        rows.append([
            _safe(h.get("name"), " - "), _safe(h.get("symbol"), " - "), sector,
            _num(h.get("quantity"), 4), _inr(h.get("averageBuyPrice")),
            _inr(h.get("totalInvestment")), price_cell, date_cell, value_cell, pnl_cell,
        ])
    t = Table(rows, colWidths=[30 * mm, 16 * mm, 22 * mm, 14 * mm, 22 * mm, 22 * mm,
                               22 * mm, 18 * mm, 22 * mm, 22 * mm], repeatRows=1)
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), BLUE),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), FONT_BOLD),
        ("FONTSIZE", (0, 0), (-1, -1), 7),
        ("GRID", (0, 0), (-1, -1), 0.3, BORDER),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, LIGHT]),
        ("ALIGN", (3, 1), (-1, -1), "RIGHT"),
        ("ALIGN", (0, 0), (2, -1), "LEFT"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 2),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
    ]))
    story.append(t)
    return story


def _mf_holdings(data, styles):
    story = _section("4. Mutual fund holdings", styles)
    mfs = [h for h in data["holdings"] if h.get("assetCategory") == "Mutual Fund"]
    if not mfs:
        story.append(Paragraph("No mutual fund holdings recorded.", styles["Normal"]))
        return story
    rows = [["Fund house", "Scheme name", "Plan", "Option", "Units", "Invested",
             "NAV", "NAV date", "Current value", "P&L"]]
    for h in mfs:
        sid = h.get("stockId")
        stock = data["stock_map"].get(sid, {}) if sid is not None else {}
        scheme, plan, option = scheme_fields(stock) if stock else ("", "", "")
        if not scheme:
            scheme = _safe(h.get("name"), " - ")
        fund_house = display_fund_house(stock) if stock else _safe(stock.get("amc_name") if stock else None, " - ")
        # current value / pnl based on recorded price (manual) if present
        price = h.get("currentPrice")
        nav_display = _inr(price) if price is not None else "Price Not Updated"
        nav_date = _date_text(h.get("priceDate")) if price is not None else " - "
        # reference NAV from catalogue
        ref_nav = stock.get("reference_nav") if stock else None
        ref_date = stock.get("reference_nav_date") if stock else None
        if price is None and ref_nav is not None:
            nav_display = f"Ref. NAV {_inr(ref_nav)}"
            nav_date = _date_text(ref_date)
        value_cell = (_inr(h.get("currentValuation")) if price is not None else "Not Available")
        pnl_cell = (_inr(h.get("profitLoss")) if price is not None else "Not Available")
        rows.append([
            _safe(fund_house, " - "), _safe(scheme, " - "), _safe(plan, " - ") or " - ",
            _safe(option, " - ") or " - ", _num(h.get("quantity"), 4),
            _inr(h.get("totalInvestment")), nav_display, nav_date, value_cell, pnl_cell,
        ])
    t = Table(rows, colWidths=[26 * mm, 34 * mm, 16 * mm, 16 * mm, 16 * mm, 20 * mm,
                               22 * mm, 18 * mm, 20 * mm, 18 * mm], repeatRows=1)
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), BLUE),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), FONT_BOLD),
        ("FONTSIZE", (0, 0), (-1, -1), 7),
        ("GRID", (0, 0), (-1, -1), 0.3, BORDER),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, LIGHT]),
        ("ALIGN", (4, 1), (-1, -1), "RIGHT"),
        ("ALIGN", (0, 0), (3, -1), "LEFT"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 2),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
    ]))
    story.append(t)
    story.append(Paragraph("NAV shown is your manually recorded price when available; otherwise the "
                           "catalogue reference NAV (AMFI) is shown for information and is not used "
                           "as a valuation. Different plans and options are kept separate.",
                           ParagraphStyle("fn", parent=styles["Normal"], fontSize=8, textColor=GREY,
                                         leading=10, spaceBefore=4)))
    return story


def _sip_report(data, styles):
    story = _section("5. SIP report", styles)
    sips = data["sips"]
    if not sips:
        story.append(Paragraph("No SIP plans recorded.", styles["Normal"]))
        return story
    for idx, s in enumerate(sips, start=1):
        status = _safe(s.get("status") or s.get("sipStatus"), " - ")
        nav = s.get("latestNav")
        nav_date = s.get("latestNavDate") or s.get("navDate")
        valuation_pending = bool(s.get("valuationPending"))
        block = []
        block.append(Paragraph(f"SIP {idx}: {_safe(s.get('scheme_name') or s.get('symbol'), 'Mutual fund SIP')}",
                              ParagraphStyle("sip", parent=styles["Normal"], fontName=FONT_BOLD,
                                            fontSize=10, textColor=NAVY, spaceAfter=2)))
        rows = [
            ["Field", "Value"],
            ["Status", status],
            ["Monthly installment", _inr(s.get("amount"))],
            ["Start date", _date_text(s.get("start_date"))],
            ["End date", _date_text(s.get("end_date")) if s.get("end_date") else "Not set"],
            ["Frequency", _safe(s.get("frequency"), "MONTHLY")],
            ["Scheduled installments (till date)", str(s.get("scheduledInstallments", s.get("scheduled_installments", " - ")))],
            ["Expected investment till date", _inr(s.get("expectedInvestment", s.get("expected_investment")))],
            ["Paid installments", str(s.get("paidInstallments", s.get("paid_installments", " - ")))],
            ["Actual amount invested", _inr(s.get("actualInvested", s.get("actual_invested")))],
            ["Pending installments", str(s.get("pendingInstallments", s.get("pending_installments", " - ")))],
            ["Skipped installments", str(s.get("skippedInstallments", s.get("skipped_installments", " - ")))],
            ["Failed installments", str(s.get("failedInstallments", s.get("failed_installments", " - ")))],
            ["Total accumulated units", (_num(s.get("totalUnits", s.get("total_units")), 4)
                                         if s.get("totalUnits", s.get("total_units")) is not None else "Not Available")],
            ["Latest NAV", (_inr(nav) if nav is not None else "NAV Not Available")],
            ["NAV date", (_date_text(nav_date) if nav is not None else "Not Available")],
            ["Current value", ("Valuation pending" if valuation_pending
                               else _inr(s.get("currentValue", s.get("current_value"))))],
            ["Profit / loss", ("Not Available" if valuation_pending
                               else _inr(s.get("profitLoss", s.get("profit_loss"))))],
        ]
        t = Table(rows, colWidths=[70 * mm, 95 * mm], repeatRows=1)
        t.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), BLUE),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTNAME", (0, 0), (-1, 0), FONT_BOLD),
            ("FONTSIZE", (0, 0), (-1, -1), 8),
            ("GRID", (0, 0), (-1, -1), 0.3, BORDER),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, LIGHT]),
            ("FONTNAME", (0, 1), (0, -1), FONT),
            ("TOPPADDING", (0, 0), (-1, -1), 2),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
        ]))
        block.append(t)
        block.append(Spacer(1, 3 * mm))
        story.append(KeepTogether(block))
    story.append(Paragraph("Expected investment and actual investment are reported separately. "
                           "Only confirmed paid installments count as actual invested capital. "
                           "No units or returns are fabricated when NAV is unavailable.",
                           ParagraphStyle("fn", parent=styles["Normal"], fontSize=8, textColor=GREY,
                                         leading=10, spaceBefore=4)))
    return story


def _transactions(data, styles):
    story = _section("6. Recent transactions", styles)
    txs = data["transactions"]
    if not txs:
        story.append(Paragraph("No transactions recorded.", styles["Normal"]))
        return story
    rows = [["Date", "Type", "Asset", "Symbol", "Qty", "Price", "Total", "Realised P&L"]]
    for t in txs:
        rows.append([
            _date_text(t.get("transaction_date")), _safe(t.get("transaction_type"), " - "),
            _safe(t.get("company_name"), " - "), _safe(t.get("symbol"), " - "),
            _num(t.get("quantity"), 4), _inr(t.get("price_per_share")),
            _inr(t.get("total_amount")),
            (_inr(t.get("realized_pnl")) if t.get("transaction_type") == "SELL"
             else " - "),
        ])
    t = Table(rows, colWidths=[20 * mm, 14 * mm, 34 * mm, 18 * mm, 16 * mm, 22 * mm,
                               24 * mm, 24 * mm], repeatRows=1)
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), BLUE),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), FONT_BOLD),
        ("FONTSIZE", (0, 0), (-1, -1), 7),
        ("GRID", (0, 0), (-1, -1), 0.3, BORDER),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, LIGHT]),
        ("ALIGN", (4, 1), (-1, -1), "RIGHT"),
        ("ALIGN", (0, 0), (3, -1), "LEFT"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 2),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
    ]))
    story.append(t)
    return story


def _dividends(data, styles):
    story = _section("7. Dividend history", styles)
    divs = data["dividends"]
    if not divs:
        story.append(Paragraph("No dividends recorded.", styles["Normal"]))
        story.append(Paragraph(f"Total dividends received: {_inr(data['total_dividends'])}",
                               styles["Normal"]))
        return story
    rows = [["Date", "Asset", "Symbol", "Type", "Per unit", "Units", "Amount"]]
    for d in divs[:30]:
        rows.append([
            _date_text(d.get("payment_date")), _safe(d.get("company_name"), " - "),
            _safe(d.get("symbol"), " - "), _safe(d.get("dividend_type"), "DIVIDEND"),
            _inr(d.get("dividend_per_share")), _num(d.get("eligible_shares"), 4),
            _inr(d.get("dividend_amount")),
        ])
    t = Table(rows, colWidths=[20 * mm, 34 * mm, 18 * mm, 18 * mm, 22 * mm, 18 * mm,
                               24 * mm], repeatRows=1)
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), BLUE),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), FONT_BOLD),
        ("FONTSIZE", (0, 0), (-1, -1), 7),
        ("GRID", (0, 0), (-1, -1), 0.3, BORDER),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, LIGHT]),
        ("ALIGN", (4, 1), (-1, -1), "RIGHT"),
        ("ALIGN", (0, 0), (3, -1), "LEFT"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 2),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
    ]))
    story.append(t)
    story.append(Spacer(1, 2 * mm))
    story.append(Paragraph(f"Total dividends received: {_inr(data['total_dividends'])}",
                           ParagraphStyle("tot", parent=styles["Normal"], fontName=FONT_BOLD,
                                         fontSize=9, textColor=NAVY)))
    return story


def _asset_allocation(data, styles):
    story = _section("8. Asset allocation by type", styles)
    if not data["type_list"]:
        story.append(Paragraph("No holdings recorded.", styles["Normal"]))
        return story
    rows = [["Asset type", "Invested amount", "Share"]]
    total = data["total_investment"] or 1
    for name, val in data["type_list"]:
        rows.append([name, _inr(val), f"{val/total*100:.1f}%"])
    t = Table(rows, colWidths=[70 * mm, 50 * mm, 45 * mm], repeatRows=1)
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), BLUE),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), FONT_BOLD),
        ("FONTSIZE", (0, 0), (-1, -1), 9),
        ("GRID", (0, 0), (-1, -1), 0.4, BORDER),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, LIGHT]),
        ("ALIGN", (1, 1), (-1, -1), "RIGHT"),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]))
    story.append(t)
    # bar chart
    if len(data["type_list"]) > 1:
        drawing = Drawing(170 * mm, 60 * mm)
        bc = VerticalBarChart()
        bc.x = 15 * mm
        bc.y = 5 * mm
        bc.width = 140 * mm
        bc.height = 45 * mm
        bc.data = [[v for _, v in data["type_list"]]]
        bc.categoryAxis.categoryNames = [n for n, _ in data["type_list"]]
        bc.valueAxis.valueMin = 0
        bc.bars[0].fillColor = BLUE
        drawing.add(bc)
        story.append(Spacer(1, 3 * mm))
        story.append(drawing)
    return story


def _summary(data, styles):
    story = _section("9. Investment summary", styles)
    lines = [
        f"Total invested amount: {_inr(data['total_investment'])}",
        f"Current portfolio valuation: "
        + (_inr(data['current_valuation']) if data['valuation_complete']
           else f"{_inr(data['priced_valuation_sum'])} (partial - {_inr(data['total_investment'] - data['priced_valuation_sum'])} unpriced)"),
        f"Unrealised profit / loss: {_inr(data['total_returns'])}",
        f"Return percentage: " + (f"{data['returns_pct']:+.2f}%" if data['returns_pct'] is not None
                                  else "Not Available"),
        f"Realised profit / loss: {_inr(data['total_realized'])}",
        f"Total dividends received: {_inr(data['total_dividends'])}",
        f"Assets held: {data['holding_count']} ({data['stock_count']} stocks/other, "
        f"{data['mf_count']} mutual funds)",
        f"Active SIPs: {data['active_sips']}",
        f"Sectors represented: {data['num_sectors']}",
        f"Assets needing a price: {data['assets_needing']}",
    ]
    for line in lines:
        story.append(Paragraph("*  " + line, ParagraphStyle("li", parent=styles["Normal"],
            fontSize=9, leading=13, spaceAfter=2, leftIndent=6 * mm)))
    story.append(Spacer(1, 4 * mm))
    story.append(Paragraph("End of report. Generated by InvestIQ from your own recorded data.",
                           ParagraphStyle("end", parent=styles["Normal"], fontSize=8, textColor=GREY)))
    return story


def build_report(investor_id, portfolio_id=None):
    data = gather_report_data(investor_id, portfolio_id)
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm,
                            topMargin=15 * mm, bottomMargin=18 * mm, title="InvestIQ Portfolio Report")
    styles = getSampleStyleSheet()
    story = []
    story += _title_block(styles, data)
    story += _overview(data, styles)
    story.append(PageBreak())
    story += _sector_analytics(data, styles)
    story.append(PageBreak())
    story += _stock_holdings(data, styles)
    story.append(PageBreak())
    story += _mf_holdings(data, styles)
    story.append(PageBreak())
    story += _sip_report(data, styles)
    story.append(PageBreak())
    story += _transactions(data, styles)
    story += _dividends(data, styles)
    story.append(PageBreak())
    story += _asset_allocation(data, styles)
    story += _summary(data, styles)
    doc.build(story, onFirstPage=_footer, onLaterPages=_footer)
    buffer.seek(0)
    return buffer.getvalue()
