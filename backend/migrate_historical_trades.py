"""Safe migration: allow historical BUY/SELL trades in any date order.

The root cause is the date-order SIGNAL inside ``trg_transaction_before_insert``.
This migration removes only that check, preserves the trigger name and every
other validation (including the SELL quantity guard), and keeps the exact old
DDL in ``schema_change_backup``. It then rebuilds derived holdings from the
existing chronological ledger. No transaction, audit row or user is deleted.
"""
from config import Config
from db import connect_raw


TABLE = "schema_migration"
LEDGER = "historical_trade_order_v1"
BACKUP_NAME = "trg_transaction_before_insert_before_historical_trade_fix"
TRIGGER = "trg_transaction_before_insert"

DECLARATION = "    DECLARE v_latest_transaction_date DATETIME DEFAULT NULL;\n\n"
ORDER_BLOCK = """        SELECT MAX(transaction_date)
        INTO v_latest_transaction_date
        FROM `transaction`
        WHERE portfolio_id = NEW.portfolio_id
            AND stock_id = NEW.stock_id;

        IF v_latest_transaction_date IS NOT NULL
             AND NEW.transaction_date < v_latest_transaction_date THEN
                SIGNAL SQLSTATE '45000'
                        SET MESSAGE_TEXT = 'Trades for a portfolio stock must be recorded in date order';
        END IF;

"""


def main():
    from deletion_service import rebuild_holdings

    conn = connect_raw()
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute(f"SELECT COUNT(*) AS n FROM {TABLE} WHERE name=%s", (LEDGER,))
        applied = int(cur.fetchone()["n"])
        if applied:
            print(f"Historical trade migration already applied ({LEDGER})")
            return

        cur.execute("SHOW CREATE TRIGGER " + TRIGGER)
        row = cur.fetchone()
        if not row:
            raise RuntimeError(f"Missing expected trigger: {TRIGGER}")
        ddl = row.get("SQL Original Statement") or next(
            value for value in row.values() if isinstance(value, str) and "CREATE" in value.upper())

        if DECLARATION in ddl and ORDER_BLOCK in ddl:
            cur.execute("""INSERT IGNORE INTO schema_change_backup (name, ddl)
                           VALUES (%s,%s)""", (BACKUP_NAME, ddl))
            new_ddl = ddl.replace(DECLARATION, "").replace(ORDER_BLOCK, "")
            if "date order" in new_ddl.lower():
                raise RuntimeError("Refusing to recreate trigger: date-order check remains")
            cur.execute("DROP TRIGGER " + TRIGGER)
            cur.execute(new_ddl)
            print("  removed date-order restriction from " + TRIGGER)
        else:
            print("  date-order restriction is already absent; trigger kept unchanged")

        # Derived holdings must match the chronological replay of the immutable
        # ledger. This is idempotent and touches only derived holding rows.
        cur.execute("SELECT portfolio_id FROM portfolio ORDER BY portfolio_id")
        portfolios = [r["portfolio_id"] for r in cur.fetchall() or []]
        for portfolio_id in portfolios:
            rebuild_holdings(cur, portfolio_id)
        print(f"  rebuilt chronological holdings for {len(portfolios)} portfolio(s)")

        cur.execute(f"INSERT INTO {TABLE} (name) VALUES (%s)", (LEDGER,))
        conn.commit()
        print(f"Historical trade migration complete ({LEDGER})")
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()
        conn.close()


if __name__ == "__main__":
    print(f"Applying historical trade migration to {Config.DB_NAME}")
    main()
