"""Import the complete NSE listed-equity catalogue from official NSE files.

Sources (downloaded into backend/data_sources):
  * nse_equity_list.csv - https://archives.nseindia.com/content/equities/EQUITY_L.csv
  * ind_*.csv           - official NSE index constituent files (real Industry column)

Nothing is fabricated: instruments without a verified price get NULL and the
price source 'UNAVAILABLE'. Existing rows and prices are never overwritten.
"""
import csv
import glob
import os

from db import connect_raw

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data_sources")

# NSE's own industry labels -> beginner-friendly sector labels.
SECTOR_MAP = {
    "Information Technology": "Information Technology",
    "Financial Services": "Financial Services",
    "Fast Moving Consumer Goods": "FMCG",
    "Oil Gas & Consumable Fuels": "Oil and Gas",
    "Metals & Mining": "Metals and Mining",
    "Automobile and Auto Components": "Automobile",
    "Healthcare": "Healthcare",
    "Construction Materials": "Cement and Construction Materials",
    "Capital Goods": "Capital Goods",
    "Consumer Durables": "Consumer Durables",
    "Consumer Services": "Consumer Services",
    "Telecommunication": "Telecommunications",
    "Media Entertainment & Publication": "Media and Entertainment",
    "Realty": "Real Estate",
    "Textiles": "Textiles",
    "Chemicals": "Chemicals",
    "Construction": "Construction",
    "Power": "Power",
    "Diversified": "Diversified",
    "Services": "Services",
}


def industry_map():
    """symbol -> raw NSE industry. Parse from the right: names can contain commas."""
    result = {}
    for path in glob.glob(os.path.join(DATA, "ind_*.csv")):
        with open(path, "r", encoding="utf-8-sig", errors="replace") as fh:
            rows = list(csv.reader(fh))
        if not rows or len(rows[0]) < 5:
            continue
        for row in rows[1:]:
            if len(row) < 5:
                continue
            symbol, industry = row[-3].strip().upper(), row[-4].strip()
            if symbol and industry and symbol not in result:
                result[symbol] = industry
    return result


def main():
    inds = industry_map()
    print("industry data from official NSE index files:", len(inds))

    rows = []
    with open(os.path.join(DATA, "nse_equity_list.csv"), "r", encoding="utf-8-sig", errors="replace") as fh:
        for r in csv.reader(fh):
            if len(r) < 2 or not r[0].strip() or r[0].strip().upper() == "SYMBOL":
                continue
            rows.append((r[0].strip().upper()[:20], " ".join(r[1].split())[:150]))
    print("official NSE equity instruments:", len(rows))

    conn = connect_raw()
    cur = conn.cursor()
    cur.execute("SELECT company_id, company_name FROM company")
    company_ids = {name: cid for cid, name in cur.fetchall()}
    cur.execute("SELECT symbol FROM stock WHERE exchange='NSE'")
    existing = {s[0] for s in cur.fetchall()}
    cur.execute("SELECT symbol, company_id FROM stock")
    symbol_company = dict(cur.fetchall())

    new_companies = {}
    new_stocks = []
    enriched = 0
    for symbol, name in rows:
        raw = inds.get(symbol)
        industry = raw or "Not available"
        sector = SECTOR_MAP.get(raw, "Unclassified") if raw else "Unclassified"
        if raw:
            enriched += 1

        if name not in company_ids and name not in new_companies:
            new_companies[name] = (sector, industry)
        elif name in company_ids and symbol not in symbol_company and sector != "Unclassified":
            cur.execute("UPDATE company SET sector=%s, industry=%s WHERE company_id=%s "
                        "AND sector IN ('Unclassified','Other','')", (sector, industry, company_ids[name]))

        if symbol not in existing:
            new_stocks.append((name, symbol))

    for i in range(0, len(new_companies), 400):
        batch = list(new_companies.items())[i:i + 400]
        cur.executemany("INSERT IGNORE INTO company (company_name, sector, industry) VALUES (%s,%s,%s)",
                        [(name, vals[0], vals[1]) for name, vals in batch])
    conn.commit()
    cur.execute("SELECT company_id, company_name FROM company")
    company_ids = {name: cid for cid, name in cur.fetchall()}

    for i in range(0, len(new_stocks), 400):
        batch = new_stocks[i:i + 400]
        cur.executemany("""
            INSERT IGNORE INTO stock
              (company_id, symbol, exchange, current_price, last_updated, asset_category,
               is_custom, instrument_type, listing_status, price_source, is_investable)
            VALUES (%s, %s, 'NSE', NULL, NOW(), 'Equity', 0, 'EQUITY', 'ACTIVE', 'UNAVAILABLE', 1)
        """, [(company_ids[name], symbol) for name, symbol in batch])
    conn.commit()

    cur.execute("SELECT COUNT(*) FROM stock WHERE exchange='NSE'")
    print("NSE rows now in database:", cur.fetchone()[0])
    cur.execute("SELECT COUNT(*) FROM stock WHERE price_source='UNAVAILABLE'")
    print("unpriced (honest 'Unavailable') rows:", cur.fetchone()[0])
    cur.execute("SELECT COUNT(*) FROM stock WHERE exchange='NSE' AND price_source='UNAVAILABLE'")
    print("unpriced NSE rows:", cur.fetchone()[0])
    print("new companies created:", len(new_companies), "- new stocks created:", len(new_stocks))
    print("rows with official industry:", enriched)

    cur.close()
    conn.close()


if __name__ == "__main__":
    main()
