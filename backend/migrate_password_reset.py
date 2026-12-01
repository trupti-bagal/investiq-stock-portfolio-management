"""Additive migration for secure customer password recovery.

Creates only two new tables and one ledger row. It does not alter, drop or
rewrite any existing table, user, transaction, holding, audit record or trigger.
Password-reset tokens are stored only as hashes; the raw token exists solely in
the emailed link.
"""
from config import Config
from db import connect_raw


TABLE = "schema_migration"
LEDGER = "password_reset_v1"


def _table_exists(cur, table):
    cur.execute("""SELECT COUNT(*) FROM information_schema.TABLES
                    WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME=%s""", (table,))
    return cur.fetchone()[0] > 0


def main():
    conn = connect_raw()
    cur = conn.cursor()
    try:
        cur.execute(f"SELECT COUNT(*) FROM {TABLE} WHERE name=%s", (LEDGER,))
        if cur.fetchone()[0]:
            print(f"Password reset migration already applied ({LEDGER})")
            return

        print("Password reset migration: token ledger")
        if not _table_exists(cur, "password_reset_token"):
            cur.execute("""CREATE TABLE password_reset_token (
                reset_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
                investor_id BIGINT UNSIGNED NOT NULL,
                token_lookup_hash CHAR(64) NOT NULL,
                token_hash VARCHAR(255) NOT NULL,
                created_at DATETIME NOT NULL,
                expires_at DATETIME NOT NULL,
                consumed_at DATETIME NULL,
                locked_until DATETIME NULL,
                attempts INT NOT NULL DEFAULT 0,
                delivery_failed_at DATETIME NULL,
                UNIQUE KEY uq_reset_lookup (token_lookup_hash),
                KEY idx_reset_investor (investor_id, created_at),
                KEY idx_reset_expiry (expires_at),
                CONSTRAINT fk_reset_investor FOREIGN KEY (investor_id)
                    REFERENCES investor(investor_id) ON DELETE CASCADE
            ) ENGINE=InnoDB""")
            print("  created password_reset_token")

        print("Password reset migration: abuse-control audit")
        if not _table_exists(cur, "password_reset_request_audit"):
            cur.execute("""CREATE TABLE password_reset_request_audit (
                audit_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
                email_hash CHAR(64) NOT NULL,
                ip_hash CHAR(64) NOT NULL,
                requested_at DATETIME NOT NULL,
                outcome VARCHAR(20) NOT NULL DEFAULT 'IGNORED',
                reset_id BIGINT UNSIGNED NULL,
                KEY idx_reset_audit_email (email_hash, requested_at),
                KEY idx_reset_audit_ip (ip_hash, requested_at),
                CONSTRAINT fk_reset_audit_token FOREIGN KEY (reset_id)
                    REFERENCES password_reset_token(reset_id) ON DELETE SET NULL
            ) ENGINE=InnoDB""")
            print("  created password_reset_request_audit")

        cur.execute(f"INSERT INTO {TABLE} (name) VALUES (%s)", (LEDGER,))
        conn.commit()
        print(f"Password reset migration complete ({LEDGER})")
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()
        conn.close()


if __name__ == "__main__":
    print(f"Applying password reset migration to {Config.DB_NAME}")
    main()
