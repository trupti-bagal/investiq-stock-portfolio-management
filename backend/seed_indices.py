"""Add benchmark indices using names from official NSE index constituent files.

Index levels are NOT invented: price is NULL and source is 'UNAVAILABLE'.
Indices are reference instruments (is_investable=0), not buy/sell products.
"""
import os

from db import connect_raw

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data_sources")

INDEX_NAMES = {
    "ind_nifty50list": "NIFTY 50",
    "ind_niftynext50list": "NIFTY NEXT 50",
    "ind_niftybanklist": "NIFTY BANK",
    "ind_niftyitlist": "NIFTY IT",
    "ind_niftyautolist": "NIFTY AUTO",
    "ind_niftypharmalist": "NIFTY PHARMA",
    "ind_niftyfmcglist": "NIFTY FMCG",
    "ind_niftymetallist": "NIFTY METAL",
    "ind_niftyenergylist": "NIFTY ENERGY",
    "ind_niftyfinancelist": "NIFTY FINANCIAL SERVICES",
    "ind_niftyconsumerdurableslist": "NIFTY CONSUMER DURABLES",
    "ind_niftymedialist": "NIFTY MEDIA",
    "ind_niftyhealthcarelist": "NIFTY HEALTHCARE",
    "ind_niftypsubanklist": "NIFTY PSU BANK",
    "ind_niftycommoditieslist": "NIFTY COMMODITIES",
    "ind_nifty100list": "NIFTY 100",
    "ind_nifty200list": "NIFTY 200",
    "ind_nifty500list": "NIFTY 500",
    "ind_niftymidcap100list": "NIFTY MIDCAP 100",
    "ind_niftymidcap150list": "NIFTY MIDCAP 150",
    "ind_niftysmallcap100list": "NIFTY SMALLCAP 100",
    "ind_niftysmallcap250list": "NIFTY SMALLCAP 250",
    "ind_niftylargemidcap250list": "NIFTY LARGEMIDCAP 250",
    "ind_niftymidsmallcap400list": "NIFTY MIDSMALLCAP 400",
}

EXTRA = [("SENSEX", "BSE benchmark index, no level available")]


def main():
    conn = connect_raw()
    cur = conn.cursor()
    entries = []
    for slug, name in INDEX_NAMES.items():
        if os.path.exists(os.path.join(DATA, slug + ".csv")):
            entries.append((name, "Official NSE index constituent file"))
    entries += EXTRA

    cur.execute("SELECT symbol FROM stock WHERE exchange='INDEX'")
    existing = {r[0] for r in cur.fetchall()}
    added = 0
    for name, note in entries:
        symbol = name.replace(" ", "")[:20]
        if symbol in existing:
            continue
        cur.execute("SELECT company_id FROM company WHERE company_name=%s", (name,))
        row = cur.fetchone()
        if row:
            cid = row[0]
        else:
            cur.execute("INSERT INTO company (company_name, sector, industry) VALUES (%s,'Index','Market Index')",
                        (name,))
            cid = cur.lastrowid
        cur.execute("""INSERT IGNORE INTO stock
            (company_id, symbol, exchange, current_price, last_updated, asset_category,
             instrument_type, listing_status, price_source, is_investable)
            VALUES (%s,%s,'INDEX',NULL,NOW(),'Index','INDEX','ACTIVE','UNAVAILABLE',0)""", (cid, symbol))
        added += cur.rowcount

    # Reference-only instruments: indices and forex pairs are not tradable here.
    cur.execute("UPDATE stock SET is_investable=0 WHERE exchange IN ('INDEX','FOREX')")
    conn.commit()
    cur.execute("SELECT COUNT(*) FROM stock WHERE exchange='INDEX'")
    print("index rows:", cur.fetchone()[0], "- newly added:", added)
    cur.execute("SELECT COUNT(*) FROM stock WHERE is_investable=0")
    print("reference-only instruments:", cur.fetchone()[0])
    cur.close()
    conn.close()


if __name__ == "__main__":
    main()
