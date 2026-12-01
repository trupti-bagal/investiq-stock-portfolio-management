"""Incremental, idempotent migration for audited safe deletion.

This migration preserves every existing table, view, trigger, procedure and
relationship. It only adds:

* a nullable owner column on custom assets so ownership can be enforced;
* two append-only audit tables that record who deleted what and the before/after
  recalculation summary.

Transaction history remains immutable: no trigger is dropped or altered, and no
transaction row is physically removed. The application hides an audited mistake
from active history and rebuilds derived holdings from the remaining trades.
"""
from config import Config
from db import connect_raw


TABLE = "schema_migration"
LEDGER = "safe_deletion_v1"


def _table_exists(cur, table):
    cur.execute("""SELECT COUNT(*) FROM information_schema.TABLES
                    WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME=%s""", (table,))
    return cur.fetchone()[0] > 0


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


def main():
    conn = connect_raw()
    cur = conn.cursor()
    try:
        cur.execute(f"SELECT COUNT(*) FROM {TABLE} WHERE name=%s", (LEDGER,))
        if cur.fetchone()[0]:
            print(f"Safe-deletion migration already applied ({LEDGER})")
            return

        print("Safe-deletion migration: custom asset ownership")
        if not _column_exists(cur, "stock", "created_by_investor_id"):
            cur.execute("""ALTER TABLE stock
                           ADD COLUMN created_by_investor_id BIGINT UNSIGNED NULL
                           AFTER is_custom""")
            print("  added stock.created_by_investor_id")
        if not _index_exists(cur, "stock", "idx_stock_custom_owner"):
            cur.execute("ALTER TABLE stock ADD INDEX idx_stock_custom_owner (created_by_investor_id)")
            print("  added index idx_stock_custom_owner")

        print("Safe-deletion migration: audit tables")
        if not _table_exists(cur, "transaction_deletion_audit"):
            cur.execute("""CREATE TABLE transaction_deletion_audit (
                deletion_id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
                transaction_id BIGINT UNSIGNED NOT NULL,
                investor_id BIGINT UNSIGNED NOT NULL,
                portfolio_id BIGINT UNSIGNED NOT NULL,
                stock_id BIGINT UNSIGNED NOT NULL,
                transaction_type VARCHAR(4) NOT NULL,
                quantity DECIMAL(16,4) NOT NULL,
                price_per_share DECIMAL(12,2) NOT NULL,
                brokerage DECIMAL(12,2) NOT NULL DEFAULT 0.00,
                transaction_date DATETIME NOT NULL,
                sip_id BIGINT UNSIGNED NULL,
                reference VARCHAR(100) NULL,
                notes VARCHAR(500) NULL,
                reason VARCHAR(500) NULL,
                deleted_by BIGINT UNSIGNED NOT NULL,
                deleted_at DATETIME NOT NULL,
                before_summary JSON NULL,
                after_summary JSON NULL,
                UNIQUE KEY uq_transaction_deletion (transaction_id),
                KEY idx_transaction_deletion_investor (investor_id, deleted_at)
            ) ENGINE=InnoDB""")
            print("  created transaction_deletion_audit")

        if not _table_exists(cur, "asset_deletion_audit"):
            cur.execute("""CREATE TABLE asset_deletion_audit (
                deletion_id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
                stock_id BIGINT UNSIGNED NOT NULL,
                symbol VARCHAR(20) NOT NULL,
                company_name VARCHAR(150) NULL,
                asset_category VARCHAR(20) NULL,
                exchange VARCHAR(20) NULL,
                created_by_investor_id BIGINT UNSIGNED NULL,
                deleted_by BIGINT UNSIGNED NOT NULL,
                deleted_at DATETIME NOT NULL,
                reason VARCHAR(500) NULL,
                dependencies JSON NULL,
                KEY idx_asset_deletion_stock (stock_id, deleted_at),
                KEY idx_asset_deletion_investor (deleted_by, deleted_at)
            ) ENGINE=InnoDB""")
            print("  created asset_deletion_audit")

        cur.execute(f"INSERT INTO {TABLE} (name) VALUES (%s)", (LEDGER,))
        conn.commit()
        print(f"Safe-deletion migration complete ({LEDGER})")
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()
        conn.close()


if __name__ == "__main__":
    print(f"Applying safe-deletion migration to {Config.DB_NAME}")
    main()
