"""Import/refresh Indian mutual funds from AMFI's official NAVAll.txt.

Source: https://www.amfiindia.com/spages/NAVAll.txt
Local copy: backend/data_sources/amfi_navall.txt

Each AMFI scheme code is one stock row with exchange='MF'. Scheme metadata,
plan, option, AMC and the real published NAV/date are stored as reference data.
`current_price` stays NULL: portfolio valuation still requires a manually
recorded price. Re-running refreshes NAVs and metadata without duplicating rows.

Usage:
    python import_amfi_mutual_funds.py --download
    python import_amfi_mutual_funds.py
"""
import argparse
import datetime
import os
import re
import urllib.request

from config import Config
from db import connect_raw

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data_sources", "amfi_navall.txt")
AMFI_URL = "https://www.amfiindia.com/spages/NAVAll.txt"

ROW = re.compile(
    r"^\s*(\d+);\s*([^;]*);\s*([^;]*);\s*([^;]+?);\s*([^;]*);\s*([^;]*);\s*([0-9]+\.?[0-9]*);\s*(\d{1,2}-[A-Za-z]{3}-\d{4})\s*$"
)
CATEGORY_WORDS = ("schemes(", "open ended", "close ended", "closed scheme", "interval scheme")


def download(url=AMFI_URL, target=DATA):
    """Replace the local reference file with the current official AMFI file."""
    os.makedirs(os.path.dirname(target), exist_ok=True)
    request = urllib.request.Request(url, headers={"User-Agent": "InvestIQ/1.0"})
    with urllib.request.urlopen(request, timeout=60) as response:
        payload = response.read()
    if not payload or b"Scheme Code" not in payload[:400]:
        raise RuntimeError("AMFI response did not look like NAVAll.txt")
    with open(target, "wb") as fh:
        fh.write(payload)
    print(f"downloaded official AMFI NAVAll.txt ({len(payload):,} bytes)")
    return target


def _split_category(raw):
    text = (raw or "").strip()
    match = re.match(r"^(.*?)\((.*)\)$", text)
    if not match:
        return (text[:40] or None, None, None)
    kind = match.group(1).strip()
    inner = match.group(2).strip()
    if " - " in inner:
        category, subcategory = inner.split(" - ", 1)
    else:
        category, subcategory = inner, None
    return (kind[:40] or None,
            category[:80] if category else None,
            subcategory[:80] if subcategory else None)


def parse(path=DATA):
    category, amc = "Other", "Unknown AMC"
    records = []
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            match = ROW.match(line)
            if match:
                code, isin_growth, isin_idcw, name, plan, option, nav, dt = match.groups()
                try:
                    nav_date = datetime.datetime.strptime(dt, "%d-%b-%Y").date()
                except ValueError:
                    continue
                nav = float(nav)
                if nav <= 0:
                    continue
                scheme_type, scheme_category, subcategory = _split_category(category)
                records.append({
                    "code": code,
                    "name": " ".join(name.split()),
                    "isin": "-".join(x for x in (isin_growth, isin_idcw) if x and x != "-") or None,
                    "plan": " ".join(plan.split()) or None,
                    "option": " ".join(option.split()) or None,
                    "amc": amc,
                    "category": category,
                    "scheme_type": scheme_type,
                    "scheme_category": scheme_category,
                    "subcategory": subcategory,
                    "nav": nav,
                    "date": nav_date,
                })
            elif ";" not in line:
                low = line.lower()
                if any(word in low for word in CATEGORY_WORDS):
                    category = line[:100]
                else:
                    amc = line[:120]
    return records


def _iso(value):
    return value.isoformat() if value else None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--download", action="store_true",
                        help="fetch the current official NAVAll.txt before importing")
    parser.add_argument("--url", default=AMFI_URL, help="official AMFI NAVAll.txt URL")
    parser.add_argument("--file", default=DATA, help="local NAVAll.txt path")
    args = parser.parse_args()

    if args.download:
        download(args.url, args.file)

    records = parse(args.file)
    print("AMFI schemes with a valid published NAV:", len(records))
    if not records:
        raise SystemExit("AMFI file missing or unreadable")

    conn = connect_raw()
    cur = conn.cursor()
    try:
        cur.execute("SELECT company_id, company_name FROM company")
        company_ids = {name.casefold(): company_id for company_id, name in cur.fetchall()}
        cur.execute("SELECT symbol, stock_id FROM stock WHERE exchange='MF'")
        existing = {symbol: stock_id for symbol, stock_id in cur.fetchall()}
        cur.execute("SELECT amfi_code, stock_id FROM stock WHERE amfi_code IS NOT NULL")
        existing.update({code: stock_id for code, stock_id in cur.fetchall()})

        new_companies, new_stocks, updates = {}, [], []
        seen_codes = set()
        for record in records:
            code = record["code"]
            if code in seen_codes:
                continue
            seen_codes.add(code)
            record["company_name"] = (
                f"{record['name'][:88]} | {(record['plan'] or '')[:14]} | {(record['option'] or '')[:16]}"
            )
            key = record["company_name"].casefold()
            if key not in company_ids and key not in new_companies:
                new_companies[key] = (record["company_name"], record["category"], record["amc"])

            metadata = (code, record["name"][:180], record["amc"][:120] or None,
                        (record["plan"] or "")[:30] or None,
                        (record["option"] or "")[:60] or None,
                        record["scheme_type"], record["scheme_category"], record["subcategory"])
            stock_id = existing.get(code)
            if stock_id:
                updates.append((record["nav"], _iso(record["date"])) + metadata + (stock_id,))
            else:
                new_stocks.append((record, metadata))

        for offset in range(0, len(new_companies), 400):
            batch = list(new_companies.values())[offset:offset + 400]
            cur.executemany(
                "INSERT IGNORE INTO company (company_name, sector, industry) VALUES (%s,%s,%s)", batch)
        conn.commit()
        cur.execute("SELECT company_id, company_name FROM company")
        company_ids = {name.casefold(): company_id for company_id, name in cur.fetchall()}

        # Reference NAVs are never written to current_price and never treated as
        # a manually verified current price.
        for offset in range(0, len(new_stocks), 400):
            batch = new_stocks[offset:offset + 400]
            rows = []
            for record, metadata in batch:
                company_id = company_ids.get(record["company_name"].casefold())
                if not company_id:
                    continue
                rows.append((company_id, record["code"]) + metadata + (record["nav"], _iso(record["date"])))
            cur.executemany("""
                INSERT IGNORE INTO stock
                  (company_id, symbol, amfi_code, scheme_name, amc_name, scheme_plan,
                   scheme_option, scheme_type, scheme_category, scheme_subcategory,
                   exchange, current_price, last_updated, asset_category, is_custom,
                   instrument_type, listing_status, price_source, is_investable,
                   reference_nav, reference_nav_date, reference_source)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'MF',NULL,NOW(),'Mutual Fund',0,
                        'MUTUAL_FUND','ACTIVE','UNAVAILABLE',1,%s,%s,'AMFI')
            """, rows)
        conn.commit()

        for offset in range(0, len(updates), 400):
            cur.executemany("""
                UPDATE stock SET reference_nav=%s, reference_nav_date=%s,
                  reference_source='AMFI', amfi_code=%s, scheme_name=%s, amc_name=%s,
                  scheme_plan=%s, scheme_option=%s, scheme_type=%s,
                  scheme_category=%s, scheme_subcategory=%s, last_updated=NOW()
                WHERE stock_id=%s
            """, updates[offset:offset + 400])
        conn.commit()

        cur.execute("SELECT COUNT(*) FROM stock WHERE exchange='MF'")
        mf_rows = cur.fetchone()[0]
        cur.execute("SELECT COUNT(*) FROM stock WHERE reference_source='AMFI' AND reference_nav IS NOT NULL")
        nav_rows = cur.fetchone()[0]
        cur.execute("SELECT COUNT(*) FROM stock WHERE current_price IS NOT NULL")
        live_price_rows = cur.fetchone()[0]
        print(f"mutual fund rows: {mf_rows:,}; AMFI NAV rows: {nav_rows:,}")
        print(f"new schemes: {len(new_stocks):,}; NAV/metadata refreshes: {len(updates):,}")
        print(f"stock.current_price non-null rows: {live_price_rows} (must stay 0)")
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()
        conn.close()


if __name__ == "__main__":
    main()
