"""Safe additive migration for the upgraded admin panel.

Creates audit log, announcement and user notification tables only.
Never drops or alters existing tables/data.
"""
from db import get_db, query

DDL = [
    """CREATE TABLE IF NOT EXISTS admin_audit_log (
        audit_id BIGINT AUTO_INCREMENT PRIMARY KEY,
        admin_id INT NOT NULL,
        action VARCHAR(80) NOT NULL,
        target_type VARCHAR(40),
        target_id VARCHAR(64),
        details TEXT,
        created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
        INDEX idx_admin_audit_admin (admin_id),
        INDEX idx_admin_audit_created (created_at)
    ) ENGINE=InnoDB""",
    """CREATE TABLE IF NOT EXISTS admin_announcement (
        announcement_id BIGINT AUTO_INCREMENT PRIMARY KEY,
        admin_id INT NOT NULL,
        title VARCHAR(160) NOT NULL,
        message TEXT NOT NULL,
        audience VARCHAR(20) NOT NULL DEFAULT 'ALL',
        created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
        expires_at DATETIME NULL,
        INDEX idx_ann_created (created_at)
    ) ENGINE=InnoDB""",
    """CREATE TABLE IF NOT EXISTS user_notification (
        notification_id BIGINT AUTO_INCREMENT PRIMARY KEY,
        investor_id INT NOT NULL,
        announcement_id BIGINT NULL,
        title VARCHAR(160) NOT NULL,
        message TEXT NOT NULL,
        is_read TINYINT(1) NOT NULL DEFAULT 0,
        created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
        INDEX idx_notif_investor (investor_id, is_read),
        INDEX idx_notif_created (created_at)
    ) ENGINE=InnoDB""",
]

def main():
    conn = get_db()
    cur = conn.cursor()
    try:
        for ddl in DDL:
            cur.execute(ddl)
        conn.commit()
        print("Admin panel tables ensured.")
    except Exception as e:
        conn.rollback()
        print("Migration failed:", e)
        raise
    finally:
        cur.close()
        conn.close()

if __name__ == "__main__":
    main()