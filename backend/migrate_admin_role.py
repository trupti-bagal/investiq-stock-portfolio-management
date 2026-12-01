"""Additive migration for InvestIQ administrator roles.

This migration only adds a role column and its index to the existing investor
table. It does not create a second user table, change passwords, drop anything,
or promote any account. The initial administrator is created separately by
``setup_admin.py``.
"""
from config import Config
from db import connect_raw


TABLE = "schema_migration"
LEDGER = "admin_role_v1"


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
            print(f"Admin role migration already applied ({LEDGER})")
            return

        print("Admin role migration: investor.role")
        if not _column_exists(cur, "investor", "role"):
            cur.execute("""ALTER TABLE investor
                           ADD COLUMN role VARCHAR(20) NOT NULL DEFAULT 'INVESTOR'
                           AFTER account_status""")
            print("  added investor.role")
        if not _index_exists(cur, "investor", "idx_investor_role"):
            cur.execute("ALTER TABLE investor ADD INDEX idx_investor_role (role)")
            print("  added index idx_investor_role")

        cur.execute(f"INSERT INTO {TABLE} (name) VALUES (%s)", (LEDGER,))
        conn.commit()
        print(f"Admin role migration complete ({LEDGER})")
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()
        conn.close()


if __name__ == "__main__":
    print(f"Applying admin role migration to {Config.DB_NAME}")
    main()
