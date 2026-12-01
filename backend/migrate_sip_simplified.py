"""Safe migration for the simplified, automatic SIP workflow.

This migration makes room for six-decimal NAVs and explicit instalment states,
without deleting or rewriting any financial row:

* widens ``transaction.price_per_share`` from 2 to 6 decimals so NAV is stored
  exactly enough for ``units = amount / NAV``;
* widens SIP state identifiers to match the bigint transaction/SIP keys;
* adds explicit NAV-status, failure-reason and confirmation columns.

The exact pre-change DDL of each altered table is saved to
``schema_change_backup`` before any ALTER, and the whole script is guarded by
its own migration ledger. Re-running it is safe.
"""
from config import Config
from db import connect_raw

TABLE = "schema_migration"
LEDGER = "sip_simplified_v1"
BACKUPS = {
    "sip_instalment_state": "sip_instalment_state_before_sip_simplification_v1",
    "transaction": "transaction_before_sip_simplification_v1",
}


def _applied(cur):
    cur.execute(f"SELECT COUNT(*) AS n FROM {TABLE} WHERE name=%s", (LEDGER,))
    return int(cur.fetchone()["n"]) > 0


def _column(cur, table, name):
    cur.execute("""SELECT column_type FROM information_schema.columns
                   WHERE table_schema=DATABASE() AND table_name=%s AND column_name=%s""",
                (table, name))
    row = cur.fetchone()
    if not row:
        return None
    value = next(value for key, value in row.items() if key.lower() == "column_type")
    return str(value)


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
            print(f"SIP simplification migration already applied ({LEDGER})")
            return

        print("SIP simplification migration: saving exact table DDL")
        for table, backup_name in BACKUPS.items():
            _backup_ddl(cur, table, backup_name)

        price_type = _column(cur, "transaction", "price_per_share")
        if price_type != "decimal(14,6)":
            print(f"  widening transaction.price_per_share ({price_type} -> decimal(14,6))")
            cur.execute("ALTER TABLE `transaction` MODIFY COLUMN `price_per_share` DECIMAL(14,6) NOT NULL")

        state_sip = _column(cur, "sip_instalment_state", "sip_id")
        state_tx = _column(cur, "sip_instalment_state", "transaction_id")
        state_status = _column(cur, "sip_instalment_state", "status")
        needs_state_change = (
            state_sip != "bigint unsigned"
            or state_tx != "bigint unsigned"
            or state_status != "varchar(20)"
        )
        if needs_state_change:
            print("  aligning SIP state keys and status width")
            cur.execute("""ALTER TABLE `sip_instalment_state`
                MODIFY COLUMN `sip_id` BIGINT UNSIGNED NOT NULL,
                MODIFY COLUMN `status` VARCHAR(20) NOT NULL,
                MODIFY COLUMN `transaction_id` BIGINT UNSIGNED NULL""")

        for column, definition in (
            ("nav_status", "VARCHAR(20) NULL AFTER nav_source"),
            ("failure_reason", "VARCHAR(500) NULL AFTER nav_status"),
            ("confirmed_at", "DATETIME NULL AFTER failure_reason"),
        ):
            if not _column(cur, "sip_instalment_state", column):
                print(f"  adding sip_instalment_state.{column}")
                cur.execute(f"ALTER TABLE `sip_instalment_state` ADD COLUMN `{column}` {definition}")

        cur.execute(f"INSERT INTO {TABLE} (name) VALUES (%s)", (LEDGER,))
        conn.commit()
        print(f"SIP simplification migration complete ({LEDGER})")
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()
        conn.close()


if __name__ == "__main__":
    print(f"Applying SIP simplification migration to {Config.DB_NAME}")
    main()
