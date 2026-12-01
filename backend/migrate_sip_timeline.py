"""Additive-safe migration for SIP timelines and historical NAV metadata.

This migration only creates new tables and a ledger row. It never drops,
recreates or mutates any existing table, row, trigger or financial record.

Run from backend/:  python migrate_sip_timeline.py
"""
from db import connect_raw

TABLE = "schema_migration"
LEDGER = "sip_timeline_v1"

STATEMENTS = [
    """CREATE TABLE IF NOT EXISTS sip_instalment_state (
        state_id INT AUTO_INCREMENT PRIMARY KEY,
        sip_id INT NOT NULL,
        month CHAR(7) NOT NULL,
        status VARCHAR(10) NOT NULL,
        amount DECIMAL(12,2) NULL,
        nav DECIMAL(14,6) NULL,
        nav_date DATE NULL,
        nav_source VARCHAR(30) NULL,
        transaction_id INT NULL,
        notes VARCHAR(500) NULL,
        corrected_at DATETIME NULL,
        created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
        updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
        UNIQUE KEY uq_sip_instalment_month (sip_id, month),
        KEY idx_sip_instalment_status (status)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""",
    """CREATE TABLE IF NOT EXISTS nav_lookup_cache (
        cache_id INT AUTO_INCREMENT PRIMARY KEY,
        lookup_key VARCHAR(255) NOT NULL,
        nav_date DATE NOT NULL,
        nav DECIMAL(14,6) NOT NULL,
        nav_name VARCHAR(255) NULL,
        plan VARCHAR(60) NULL,
        `option` VARCHAR(80) NULL,
        sd_id VARCHAR(40) NULL,
        source VARCHAR(30) NOT NULL DEFAULT 'AMFI',
        fetched_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
        UNIQUE KEY uq_nav_lookup_key_date (lookup_key, nav_date)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""",
    """CREATE TABLE IF NOT EXISTS nav_update_status (
        lookup_key VARCHAR(255) NOT NULL PRIMARY KEY,
        last_success_at DATETIME NULL,
        last_attempt_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
        last_nav_date DATE NULL,
        last_nav DECIMAL(14,6) NULL,
        source VARCHAR(30) NULL,
        status VARCHAR(20) NOT NULL DEFAULT 'UNKNOWN',
        message VARCHAR(300) NULL,
        updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""",
]


def main():
    conn = connect_raw()
    cur = conn.cursor()
    try:
        print("SIP timeline migration: creating additive tables")
        for statement in STATEMENTS:
            cur.execute(statement)
        cur.execute(f"INSERT IGNORE INTO {TABLE} (name) VALUES (%s)", (LEDGER,))
        conn.commit()
        cur.execute("SELECT COUNT(*) FROM schema_migration")
        print(f"migration ledger rows: {cur.fetchone()[0]}")
        print("SIP timeline migration complete")
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()
        conn.close()


if __name__ == "__main__":
    main()
