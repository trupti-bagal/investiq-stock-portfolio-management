"""Incremental, idempotent Part 3 schema migration.

The Part 1 and Part 2 schema is preserved. This migration only adds nullable
metadata columns, indexes and constraints that support the completed Part 3
features. It never drops a table, view, trigger, procedure or user row.

Run from backend/:  python migrate_part3.py
"""
import re

from config import Config
from db import connect_raw


TABLE = "schema_migration"
LEDGER = "part3_features_v1"


def _exec(cur, sql, params=None):
    cur.execute(sql, params or ())


def _column_exists(cur, table, column):
    cur.execute("""SELECT COUNT(*) FROM information_schema.COLUMNS
                   WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME=%s AND COLUMN_NAME=%s""",
                (table, column))
    return cur.fetchone()[0] > 0


def _index_exists(cur, table, index):
    cur.execute("""SELECT COUNT(*) FROM information_schema.STATISTICS
                   WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME=%s AND INDEX_NAME=%s""",
                (table, index))
    return cur.fetchone()[0] > 0


def _constraint_exists(cur, table, constraint):
    cur.execute("""SELECT COUNT(*) FROM information_schema.TABLE_CONSTRAINTS
                   WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME=%s AND CONSTRAINT_NAME=%s""",
                (table, constraint))
    return cur.fetchone()[0] > 0


def _add_column(cur, table, column, definition):
    if _column_exists(cur, table, column):
        print(f"  {table}.{column} already present")
        return
    _exec(cur, f"ALTER TABLE {table} ADD COLUMN {column} {definition}")
    print(f"  added {table}.{column}")


def _add_index(cur, table, index, columns, unique=False):
    if _index_exists(cur, table, index):
        print(f"  index {index} already present")
        return
    kind = "UNIQUE INDEX" if unique else "INDEX"
    _exec(cur, f"ALTER TABLE {table} ADD {kind} {index} ({columns})")
    print(f"  added index {index}")


def _add_fk(cur, table, name, column, ref_table, ref_column):
    if _constraint_exists(cur, table, name):
        print(f"  FK {name} already present")
        return True
    cur.execute(f"""SELECT COUNT(*) FROM {table} t
                    LEFT JOIN {ref_table} r ON r.{ref_column}=t.{column}
                    WHERE t.{column} IS NOT NULL AND r.{ref_column} IS NULL""")
    orphans = cur.fetchone()[0]
    if orphans:
        print(f"  skipped FK {name}: {orphans} existing orphan row(s) preserved")
        return False
    _exec(cur, f"""ALTER TABLE {table} ADD CONSTRAINT {name}
                   FOREIGN KEY ({column}) REFERENCES {ref_table}({ref_column})
                   ON UPDATE RESTRICT ON DELETE RESTRICT""")
    print(f"  added FK {name}")
    return True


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


def _backfill_mutual_fund_metadata(cur):
    cur.execute("""SELECT s.stock_id, s.symbol, c.company_name, c.sector, c.industry
                   FROM stock s JOIN company c ON c.company_id=s.company_id
                   WHERE s.exchange='MF'""")
    rows = cur.fetchall()
    updates = []
    for stock_id, symbol, company_name, sector, amc in rows:
        parts = [p.strip() for p in (company_name or "").split("|")]
        scheme = parts[0][:180] if parts else None
        plan = parts[1][:30] if len(parts) > 1 else None
        option = parts[2][:60] if len(parts) > 2 else None
        scheme_type, category, subcategory = _split_category(sector)
        updates.append((symbol, scheme, (amc or "")[:120] or None, plan, option,
                        scheme_type, category, subcategory, stock_id))
    if not updates:
        return
    cur.executemany("""UPDATE stock SET amfi_code=%s, scheme_name=%s, amc_name=%s,
                       scheme_plan=%s, scheme_option=%s, scheme_type=%s,
                       scheme_category=%s, scheme_subcategory=%s
                       WHERE stock_id=%s""", updates)
    print(f"  backfilled mutual fund metadata for {len(updates)} schemes")


def main():
    conn = connect_raw()
    cur = conn.cursor()
    try:
        print("Part 3 migration: mutual fund metadata")
        _add_column(cur, "stock", "amfi_code", "VARCHAR(20) NULL AFTER symbol")
        _add_column(cur, "stock", "scheme_name", "VARCHAR(180) NULL AFTER amfi_code")
        _add_column(cur, "stock", "amc_name", "VARCHAR(120) NULL AFTER scheme_name")
        _add_column(cur, "stock", "scheme_plan", "VARCHAR(30) NULL AFTER amc_name")
        _add_column(cur, "stock", "scheme_option", "VARCHAR(60) NULL AFTER scheme_plan")
        _add_column(cur, "stock", "scheme_type", "VARCHAR(40) NULL AFTER scheme_option")
        _add_column(cur, "stock", "scheme_category", "VARCHAR(80) NULL AFTER scheme_type")
        _add_column(cur, "stock", "scheme_subcategory", "VARCHAR(80) NULL AFTER scheme_category")
        _add_column(cur, "stock", "benchmark", "VARCHAR(150) NULL AFTER scheme_subcategory")

        print("Part 3 migration: dividend metadata")
        _add_column(cur, "dividend", "dividend_type", "VARCHAR(30) NOT NULL DEFAULT 'DIVIDEND' AFTER eligible_shares")
        _add_column(cur, "dividend", "notes", "VARCHAR(500) NULL AFTER dividend_type")

        print("Part 3 migration: SIP instalment reference/notes")
        _add_column(cur, "transaction", "reference", "VARCHAR(100) NULL AFTER brokerage")
        _add_column(cur, "transaction", "notes", "VARCHAR(500) NULL AFTER reference")

        conn.commit()
        _backfill_mutual_fund_metadata(cur)
        conn.commit()

        print("Part 3 migration: indexes")
        _add_index(cur, "stock", "uq_stock_amfi_code", "amfi_code", unique=True)
        _add_index(cur, "stock", "idx_stock_amc", "amc_name(60)")
        _add_index(cur, "stock", "idx_stock_scheme_category", "scheme_category(40)")
        _add_index(cur, "stock", "idx_stock_plan_option", "scheme_plan, scheme_option(30)")
        _add_index(cur, "dividend", "idx_dividend_type_date", "dividend_type, payment_date")
        _add_index(cur, "transaction", "uq_sip_instalment_reference", "sip_id, reference", unique=True)

        print("Part 3 migration: foreign keys")
        _add_fk(cur, "sip", "fk_sip_portfolio", "portfolio_id", "portfolio", "portfolio_id")
        _add_fk(cur, "sip", "fk_sip_stock", "stock_id", "stock", "stock_id")
        _add_fk(cur, "transaction", "fk_transaction_sip", "sip_id", "sip", "sip_id")

        cur.execute(f"INSERT IGNORE INTO {TABLE} (name) VALUES (%s)", (LEDGER,))
        conn.commit()
        cur.execute("SELECT COUNT(*) FROM schema_migration")
        print(f"migration ledger rows: {cur.fetchone()[0]}")
        print("Part 3 migration complete")
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()
        conn.close()


if __name__ == "__main__":
    main()
