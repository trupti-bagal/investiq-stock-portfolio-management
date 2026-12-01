"""Safe, incremental migration for Part 1: email OTP + manual price history.

Run: python migrate_part1.py

A full database backup must be taken before running this script. Every action is
guarded by an existence check or a migration-ledger entry, so re-running is safe.
No existing table, user, portfolio, transaction, dividend, trigger or routine is
dropped. Legacy simulated/AMFI prices are preserved in reference columns and in
stock_price_history, but are removed from stock.current_price so that no invented
or automatically sourced value is displayed as a current market price.
"""
from config import Config
from db import connect_raw

print(f"Applying Part 1 migration to {Config.DB_NAME}")
conn = connect_raw()
cur = conn.cursor()


def one(sql, params=None):
    cur.execute(sql, params or ())
    return cur.fetchone()


def column_exists(table, column):
    return bool(one(
        "SELECT 1 FROM information_schema.columns WHERE table_schema=DATABASE() "
        "AND table_name=%s AND column_name=%s", (table, column)))


def table_exists(table):
    return bool(one("SELECT 1 FROM information_schema.tables WHERE table_schema=DATABASE() "
                    "AND table_name=%s", (table,)))


def ledger_has(name):
    return bool(one("SELECT 1 FROM schema_migration WHERE name=%s", (name,)))


def mark(name):
    cur.execute("INSERT IGNORE INTO schema_migration (name) VALUES (%s)", (name,))
    print("  ledger:", name)


def apply(label, sql, params=None):
    cur.execute(sql, params or ())
    print("  applied:", label)


if not table_exists("schema_migration"):
    apply("table schema_migration", """
        CREATE TABLE schema_migration (
          id INT NOT NULL AUTO_INCREMENT PRIMARY KEY,
          name VARCHAR(120) NOT NULL UNIQUE,
          applied_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """)
if not table_exists("schema_change_backup"):
    apply("table schema_change_backup", """
        CREATE TABLE schema_change_backup (
          name VARCHAR(120) NOT NULL PRIMARY KEY,
          ddl TEXT NOT NULL,
          backed_up_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """)

print("== email verification and OTP columns ==")
for col, ddl in [
    ("email_verified", "TINYINT(1) NOT NULL DEFAULT 0"),
    ("otp_hash", "VARCHAR(255) NULL DEFAULT NULL"),
    ("otp_expires_at", "DATETIME NULL DEFAULT NULL"),
    ("otp_attempts", "INT NOT NULL DEFAULT 0"),
    ("otp_last_sent_at", "DATETIME NULL DEFAULT NULL"),
    ("otp_locked_until", "DATETIME NULL DEFAULT NULL"),
    ("token_version", "INT NOT NULL DEFAULT 0"),
]:
    if not column_exists("investor", col):
        apply(f"investor.{col}", f"ALTER TABLE investor ADD COLUMN {col} {ddl}")

# Existing accounts are grandfathered as verified. This runs exactly once,
# guarded by the ledger, so newly registered unverified users are never
# accidentally activated if this script is re-run.
if not ledger_has("part1_grandfather_verified_v1"):
    cur.execute("UPDATE investor SET email_verified=1 WHERE email_verified=0")
    print("  grandfathered existing accounts:", cur.rowcount)
    mark("part1_grandfather_verified_v1")

print("== manual price tables ==")
if not table_exists("manual_price"):
    apply("table manual_price (latest per investor and asset)", """
        CREATE TABLE manual_price (
          investor_id BIGINT UNSIGNED NOT NULL,
          stock_id BIGINT UNSIGNED NOT NULL,
          price DECIMAL(12,2) NOT NULL,
          valuation_date DATE NOT NULL,
          updated_by BIGINT UNSIGNED NOT NULL,
          recorded_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
          updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
          PRIMARY KEY (investor_id, stock_id),
          KEY idx_manual_price_stock (stock_id),
          CONSTRAINT fk_mp_investor FOREIGN KEY (investor_id) REFERENCES investor(investor_id)
            ON DELETE RESTRICT ON UPDATE CASCADE,
          CONSTRAINT fk_mp_stock FOREIGN KEY (stock_id) REFERENCES stock(stock_id)
            ON DELETE RESTRICT ON UPDATE CASCADE,
          CONSTRAINT fk_mp_updated_by FOREIGN KEY (updated_by) REFERENCES investor(investor_id)
            ON DELETE RESTRICT ON UPDATE CASCADE,
          CONSTRAINT chk_mp_price CHECK (price > 0)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """)
if not table_exists("manual_price_history"):
    apply("table manual_price_history (append-only)", """
        CREATE TABLE manual_price_history (
          price_entry_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
          investor_id BIGINT UNSIGNED NOT NULL,
          stock_id BIGINT UNSIGNED NOT NULL,
          price DECIMAL(12,2) NOT NULL,
          valuation_date DATE NOT NULL,
          updated_by BIGINT UNSIGNED NOT NULL,
          recorded_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
          PRIMARY KEY (price_entry_id),
          KEY idx_mph_lookup (investor_id, stock_id, valuation_date, price_entry_id),
          KEY idx_mph_stock (stock_id),
          CONSTRAINT fk_mph_investor FOREIGN KEY (investor_id) REFERENCES investor(investor_id)
            ON DELETE RESTRICT ON UPDATE CASCADE,
          CONSTRAINT fk_mph_stock FOREIGN KEY (stock_id) REFERENCES stock(stock_id)
            ON DELETE RESTRICT ON UPDATE CASCADE,
          CONSTRAINT fk_mph_updated_by FOREIGN KEY (updated_by) REFERENCES investor(investor_id)
            ON DELETE RESTRICT ON UPDATE CASCADE,
          CONSTRAINT chk_mph_price CHECK (price > 0)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """)

print("== preserve reference NAVs, remove fake current prices ==")
for col, ddl in [
    ("reference_nav", "DECIMAL(12,4) NULL DEFAULT NULL"),
    ("reference_nav_date", "DATE NULL DEFAULT NULL"),
    ("reference_source", "VARCHAR(20) NULL DEFAULT NULL"),
]:
    if not column_exists("stock", col):
        apply(f"stock.{col}", f"ALTER TABLE stock ADD COLUMN {col} {ddl}")

if not ledger_has("part1_reference_nav_v1"):
    cur.execute("""UPDATE stock s
                   LEFT JOIN (SELECT stock_id, MAX(price_date) AS d
                              FROM stock_price_history GROUP BY stock_id) h
                     ON h.stock_id=s.stock_id
                   SET s.reference_nav=s.current_price,
                       s.reference_nav_date=COALESCE(h.d, DATE(s.last_updated)),
                       s.reference_source='AMFI'
                   WHERE s.price_source='AMFI' AND s.current_price IS NOT NULL
                     AND s.reference_nav IS NULL""")
    print("  AMFI NAVs preserved in reference_nav:", cur.rowcount)
    cur.execute("UPDATE stock SET current_price=NULL, price_source='UNAVAILABLE'")
    print("  current prices cleared:", cur.rowcount)
    mark("part1_reference_nav_v1")

print("== valuation views from manual prices only ==")
if not ledger_has("part1_views_v1"):
    for view in ["v_holding_valuation", "v_portfolio_summary",
                 "v_investor_portfolio_summary", "v_current_holding_price_history"]:
        cur.execute("SHOW CREATE VIEW " + view)
        old = cur.fetchone()
        if old:
            cur.execute("INSERT IGNORE INTO schema_change_backup (name, ddl) VALUES (%s,%s)",
                        ("before_part1_" + view, old[1]))

    apply("v_holding_valuation", """
        CREATE OR REPLACE VIEW v_holding_valuation AS
        SELECT h.portfolio_id AS portfolio_id, p.investor_id AS investor_id,
               h.stock_id AS stock_id, s.symbol AS symbol,
               c.company_name AS company_name, c.sector AS sector,
               h.quantity AS quantity, h.average_buy_price AS average_buy_price,
               mp.price AS current_price, mp.valuation_date AS valuation_date,
               CASE WHEN mp.price IS NULL THEN 'NOT_UPDATED' ELSE 'MANUAL' END AS price_source,
               (h.quantity * h.average_buy_price) AS cost_value,
               CASE WHEN mp.price IS NULL THEN NULL ELSE h.quantity * mp.price END AS market_value,
               CASE WHEN mp.price IS NULL THEN NULL
                    ELSE h.quantity * (mp.price - h.average_buy_price) END AS unrealized_pnl
        FROM holding h
        JOIN portfolio p ON p.portfolio_id = h.portfolio_id
        JOIN stock s ON s.stock_id = h.stock_id
        JOIN company c ON c.company_id = s.company_id
        LEFT JOIN manual_price mp
          ON mp.investor_id = p.investor_id AND mp.stock_id = h.stock_id
    """)
    apply("v_portfolio_summary", """
        CREATE OR REPLACE VIEW v_portfolio_summary AS
        SELECT p.portfolio_id AS portfolio_id, p.investor_id AS investor_id,
               p.portfolio_name AS portfolio_name,
               COALESCE(t.holding_count,0) AS holding_count,
               COALESCE(t.cost_value,0.00) AS cost_value,
               COALESCE(t.market_value,0.00) AS market_value,
               COALESCE(t.unrealized_pnl,0.00) AS unrealized_pnl,
               COALESCE(t.priced_holding_count,0) AS priced_holding_count,
               COALESCE(t.unpriced_holding_count,0) AS unpriced_holding_count,
               COALESCE(t.unpriced_cost_value,0.00) AS unpriced_cost_value
        FROM portfolio p
        LEFT JOIN (
          SELECT portfolio_id, COUNT(*) AS holding_count, SUM(cost_value) AS cost_value,
                 SUM(CASE WHEN market_value IS NOT NULL THEN market_value ELSE 0 END) AS market_value,
                 SUM(CASE WHEN unrealized_pnl IS NOT NULL THEN unrealized_pnl ELSE 0 END) AS unrealized_pnl,
                 SUM(CASE WHEN market_value IS NOT NULL THEN 1 ELSE 0 END) AS priced_holding_count,
                 SUM(CASE WHEN market_value IS NULL THEN 1 ELSE 0 END) AS unpriced_holding_count,
                 SUM(CASE WHEN market_value IS NULL THEN cost_value ELSE 0 END) AS unpriced_cost_value
          FROM v_holding_valuation GROUP BY portfolio_id
        ) t ON t.portfolio_id = p.portfolio_id
    """)
    apply("v_investor_portfolio_summary", """
        CREATE OR REPLACE VIEW v_investor_portfolio_summary AS
        SELECT i.investor_id AS investor_id, i.name AS investor_name,
               p.portfolio_id AS portfolio_id, p.portfolio_name AS portfolio_name,
               s.holding_count AS holding_count,
               s.cost_value AS total_invested,
               s.market_value AS current_value,
               s.unrealized_pnl AS unrealized_pnl,
               s.priced_holding_count AS priced_holding_count,
               s.unpriced_holding_count AS unpriced_holding_count,
               s.unpriced_cost_value AS unpriced_cost_value,
               CASE WHEN s.unpriced_holding_count = 0 THEN 1 ELSE 0 END AS valuation_complete,
               COALESCE(r.realized_pnl,0.00) AS realized_pnl,
               COALESCE(d.dividend_income,0.00) AS dividend_income
        FROM investor i
        JOIN portfolio p ON p.investor_id = i.investor_id
        JOIN v_portfolio_summary s ON s.portfolio_id = p.portfolio_id
        LEFT JOIN v_realized_pnl_by_portfolio r ON r.portfolio_id = p.portfolio_id
        LEFT JOIN v_dividend_income_by_portfolio d ON d.portfolio_id = p.portfolio_id
    """)
    apply("v_current_holding_price_history", """
        CREATE OR REPLACE VIEW v_current_holding_price_history AS
        SELECT h.portfolio_id AS portfolio_id, latest.price_date AS price_date,
               SUM(h.quantity * latest.price) AS value_at_recorded_closes
        FROM holding h
        JOIN portfolio p ON p.portfolio_id = h.portfolio_id
        JOIN (
          SELECT mph.investor_id, mph.stock_id, mph.valuation_date AS price_date, mph.price
          FROM manual_price_history mph
          JOIN (
            SELECT investor_id, stock_id, valuation_date, MAX(price_entry_id) AS max_id
            FROM manual_price_history GROUP BY investor_id, stock_id, valuation_date
          ) m ON m.max_id = mph.price_entry_id
        ) latest ON latest.investor_id = p.investor_id AND latest.stock_id = h.stock_id
        GROUP BY h.portfolio_id, latest.price_date
    """)
    mark("part1_views_v1")

print("== immutable manual price history ==")
if not ledger_has("part1_history_immutable_v1"):
    for trigger_name in ("trg_manual_price_history_no_update", "trg_manual_price_history_no_delete"):
        exists = one("SELECT 1 FROM information_schema.triggers WHERE trigger_schema=DATABASE() "
                     "AND trigger_name=%s", (trigger_name,))
        if not exists:
            event = "UPDATE" if trigger_name.endswith("no_update") else "DELETE"
            apply("trigger " + trigger_name, f"""
                CREATE TRIGGER {trigger_name}
                BEFORE {event} ON manual_price_history
                FOR EACH ROW
                BEGIN
                  SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Price history entries are immutable';
                END
            """)
    mark("part1_history_immutable_v1")

mark("part1_auth_otp_v1")
mark("part1_manual_prices_v1")
conn.commit()
print("Part 1 migration complete; committed.")
cur.close()
conn.close()
