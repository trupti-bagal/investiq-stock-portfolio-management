"""Additive-safe migration for explicit SIP payment dates.

This migration adds one nullable column to the existing SIP state table so an
 instalment can record the date the investor actually paid, which may differ
from the configured monthly due date. It never drops or recreates a table or
row. The exact pre-change DDL is stored in ``schema_change_backup`` and the
script is guarded by its own ledger, so re-running it is safe.

Run from backend/:  python migrate_sip_calculation.py
"""
from config import Config
from db import connect_raw

TABLE = "schema_migration"
LEDGER = "sip_calculation_v1"
BACKUP_NAME = "sip_instalment_state_before_sip_calculation_v1"


def _applied(cur):
    cur.execute(f"SELECT COUNT(*) AS n FROM {TABLE} WHERE name=%s", (LEDGER,))
    return int(cur.fetchone()["n"]) > 0


def _has_column(cur, table, column):
    cur.execute("""SELECT column_name FROM information_schema.columns
                    WHERE table_schema=DATABASE() AND table_name=%s AND column_name=%s""",
                (table, column))
    return cur.fetchone() is not None


def _backup_ddl(cur, table, name):
    cur.execute(f"SHOW CREATE TABLE `{table}`")
    row = cur.fetchone()
    ddl = row.get("Create Table") or next(
        value for value in row.values() if isinstance(value, str) and "CREATE TABLE" in value.upper())
    cur.execute("INSERT IGNORE INTO schema_change_backup (name, ddl) VALUES (%s,%s)", (name, ddl))


def main():
    conn = connect_raw()
    cur = conn.cursor(dictionary=True)
    try:
        if _applied(cur):
            print(f"SIP calculation migration already applied ({LEDGER})")
            return

        print("SIP calculation migration: saving exact table DDL")
        _backup_ddl(cur, "sip_instalment_state", BACKUP_NAME)
        if not _has_column(cur, "sip_instalment_state", "payment_date"):
            print("  adding sip_instalment_state.payment_date")
            cur.execute("""ALTER TABLE `sip_instalment_state`
                           ADD COLUMN `payment_date` DATE NULL AFTER `nav_date`""")
        else:
            print("  sip_instalment_state.payment_date already present")
        cur.execute(f"INSERT IGNORE INTO {TABLE} (name) VALUES (%s)", (LEDGER,))
        conn.commit()
        print(f"SIP calculation migration complete ({LEDGER})")
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()
        conn.close()


if __name__ == "__main__":
    print(f"Applying SIP calculation migration to {Config.DB_NAME}")
    main()
