"""Safe, idempotent migration: unique usernames for InvestIQ accounts.

Run: python migrate_registration.py

Adds investor.username (nullable + unique) if missing and derives a unique
username for existing accounts exactly once. No table, column, row, trigger,
financial record or credential is dropped or recreated. Re-running is safe.
"""
import re

from config import Config
from db import connect_raw

LEDGER = "registration_username_backfill_v1"

print(f"Applying registration migration to {Config.DB_NAME}")
conn = connect_raw()
cur = conn.cursor()


def one(sql, params=None):
    cur.execute(sql, params or ())
    return cur.fetchone()


def has_column(table, column):
    return bool(one(
        "SELECT 1 FROM information_schema.columns WHERE table_schema=DATABASE() "
        "AND table_name=%s AND column_name=%s", (table, column)))


def has_index(table, index):
    return bool(one(
        "SELECT 1 FROM information_schema.statistics WHERE table_schema=DATABASE() "
        "AND table_name=%s AND index_name=%s", (table, index)))


def has_ledger(name):
    if not one("SELECT 1 FROM information_schema.tables WHERE table_schema=DATABASE() "
               "AND table_name='schema_migration'"):
        cur.execute("""CREATE TABLE schema_migration (
                       id INT NOT NULL AUTO_INCREMENT PRIMARY KEY,
                       name VARCHAR(120) NOT NULL UNIQUE,
                       applied_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
                       ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""")
        conn.commit()
    return bool(one("SELECT 1 FROM schema_migration WHERE name=%s", (name,)))


def slug(value, fallback="user"):
    text = re.sub(r"[^a-z0-9_.-]+", "", (value or "").strip().lower())
    text = text.strip("._-")[:40]
    return text or fallback


print("== investor.username ==")
if not has_column("investor", "username"):
    cur.execute("ALTER TABLE investor ADD COLUMN username VARCHAR(50) NULL DEFAULT NULL")
    conn.commit()
    print("  added investor.username")
else:
    print("  investor.username already present")

if not has_index("investor", "username"):
    cur.execute("ALTER TABLE investor ADD UNIQUE KEY username (username)")
    conn.commit()
    print("  added unique index username")
else:
    print("  unique index username already present")

if not has_ledger(LEDGER):
    rows = one("SELECT COUNT(*) FROM investor WHERE username IS NULL OR TRIM(username)=''")
    pending = int(rows[0] if rows else 0)
    filled = 0
    cur.execute("SELECT investor_id, name, email FROM investor "
                "WHERE username IS NULL OR TRIM(username)='' ORDER BY investor_id")
    for investor_id, name, email in cur.fetchall():
        base = slug(name, slug((email or "").split("@")[0], "investor"))
        candidate = base
        suffix = 2
        while one("SELECT 1 FROM investor WHERE LOWER(username)=LOWER(%s) AND investor_id<>%s",
                  (candidate, investor_id)):
            tail = f"-{suffix}"
            candidate = f"{base[:50 - len(tail)]}{tail}"
            suffix += 1
        cur.execute("UPDATE investor SET username=%s WHERE investor_id=%s", (candidate, investor_id))
        filled += 1
    conn.commit()
    cur.execute("INSERT IGNORE INTO schema_migration (name) VALUES (%s)", (LEDGER,))
    conn.commit()
    print(f"  backfilled {filled} of {pending} existing accounts")
else:
    print("  backfill already applied (ledger guard)")

remaining = one("SELECT COUNT(*) FROM investor WHERE username IS NULL OR TRIM(username)=''")
print("  accounts without username:", remaining[0] if remaining else 0)
cur.close()
conn.close()
print("done")
