"""Incremental, idempotent migration for Settings, preferences and exports.

This migration is strictly additive. It preserves every existing table, view,
trigger, procedure, relationship and financial row. It does not drop or alter
any existing column, and it never touches the six immutable triggers or the
safe-deletion audit tables.

It adds only:

* nullable account-security timestamps/status on investor;
* per-user theme/date/display preferences;
* per-user in-app notification preferences;
* a JWT revocation ledger so a single device can be signed out without
  invalidating the whole account.
"""
from config import Config
from db import connect_raw


TABLE = "schema_migration"
LEDGER = "settings_preferences_v1"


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


def _add_column(cur, table, column, ddl):
    if not _column_exists(cur, table, column):
        cur.execute(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}")
        print(f"  added {table}.{column}")


def main():
    conn = connect_raw()
    cur = conn.cursor()
    try:
        cur.execute(f"SELECT COUNT(*) FROM {TABLE} WHERE name=%s", (LEDGER,))
        if cur.fetchone()[0]:
            print(f"Settings migration already applied ({LEDGER})")
            return

        print("Settings migration: account security metadata")
        _add_column(cur, "investor", "password_changed_at", "DATETIME NULL AFTER email_verified")
        _add_column(cur, "investor", "last_login_at", "DATETIME NULL AFTER password_changed_at")
        _add_column(cur, "investor", "account_status",
                    "VARCHAR(20) NOT NULL DEFAULT 'ACTIVE' AFTER token_version")
        _add_column(cur, "investor", "deleted_at", "DATETIME NULL AFTER account_status")
        _add_column(cur, "investor", "deletion_requested_at", "DATETIME NULL AFTER deleted_at")
        _add_column(cur, "investor", "anonymised_at", "DATETIME NULL AFTER deletion_requested_at")

        print("Settings migration: user preferences")
        if not _column_exists(cur, "investor", "default_portfolio_id"):
            cur.execute("ALTER TABLE investor ADD COLUMN default_portfolio_id BIGINT UNSIGNED NULL AFTER anonymised_at")
            print("  added investor.default_portfolio_id")
        if not _table_exists(cur, "investor_preference"):
            cur.execute("""CREATE TABLE investor_preference (
                investor_id BIGINT UNSIGNED NOT NULL PRIMARY KEY,
                theme VARCHAR(16) NOT NULL DEFAULT 'SYSTEM',
                currency CHAR(3) NOT NULL DEFAULT 'INR',
                date_format VARCHAR(20) NOT NULL DEFAULT 'YYYY-MM-DD',
                default_portfolio_id BIGINT UNSIGNED NULL,
                display_json JSON NULL,
                updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
                    ON UPDATE CURRENT_TIMESTAMP,
                CONSTRAINT fk_pref_investor FOREIGN KEY (investor_id)
                    REFERENCES investor(investor_id) ON DELETE CASCADE
            ) ENGINE=InnoDB""")
            print("  created investor_preference")

        if not _table_exists(cur, "investor_notification_preference"):
            cur.execute("""CREATE TABLE investor_notification_preference (
                investor_id BIGINT UNSIGNED NOT NULL,
                channel VARCHAR(20) NOT NULL DEFAULT 'IN_APP',
                event_type VARCHAR(40) NOT NULL,
                enabled TINYINT(1) NOT NULL DEFAULT 1,
                updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
                    ON UPDATE CURRENT_TIMESTAMP,
                PRIMARY KEY (investor_id, channel, event_type),
                CONSTRAINT fk_notif_pref_investor FOREIGN KEY (investor_id)
                    REFERENCES investor(investor_id) ON DELETE CASCADE
            ) ENGINE=InnoDB""")
            print("  created investor_notification_preference")

        print("Settings migration: session revocation ledger")
        if not _table_exists(cur, "auth_token_revocation"):
            cur.execute("""CREATE TABLE auth_token_revocation (
                jti VARCHAR(32) NOT NULL PRIMARY KEY,
                investor_id BIGINT UNSIGNED NOT NULL,
                revoked_at DATETIME NOT NULL,
                expires_at DATETIME NOT NULL,
                KEY idx_revocation_investor (investor_id, revoked_at),
                KEY idx_revocation_expires (expires_at),
                CONSTRAINT fk_revocation_investor FOREIGN KEY (investor_id)
                    REFERENCES investor(investor_id) ON DELETE CASCADE
            ) ENGINE=InnoDB""")
            print("  created auth_token_revocation")
        if not _index_exists(cur, "auth_token_revocation", "idx_revocation_investor"):
            cur.execute("ALTER TABLE auth_token_revocation ADD INDEX idx_revocation_investor (investor_id, revoked_at)")
            print("  added index idx_revocation_investor")
        if not _index_exists(cur, "auth_token_revocation", "idx_revocation_expires"):
            cur.execute("ALTER TABLE auth_token_revocation ADD INDEX idx_revocation_expires (expires_at)")
            print("  added index idx_revocation_expires")

        cur.execute(f"INSERT INTO {TABLE} (name) VALUES (%s)", (LEDGER,))
        conn.commit()
        print(f"Settings migration complete ({LEDGER})")
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()
        conn.close()


if __name__ == "__main__":
    print(f"Applying settings migration to {Config.DB_NAME}")
    main()
