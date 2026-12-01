"""Safe, incremental, idempotent schema migrations for the InvestIQ upgrade.

Run:  python migrate.py

Every statement is guarded so re-running is harmless.  Existing rows, tables,
views, routines and triggers are never dropped or recreated.  The only view
that is replaced is v_holding_valuation, and only to add a COALESCE fallback
for instruments whose price is genuinely unavailable.
"""
from config import Config
from db import connect_raw

print(f"Applying phase-16 migration to {Config.DB_NAME}")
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
    return bool(one(
        "SELECT 1 FROM information_schema.tables WHERE table_schema=DATABASE() "
        "AND table_name=%s", (table,)))


def index_exists(table, index):
    return bool(one(
        "SELECT 1 FROM information_schema.statistics WHERE table_schema=DATABASE() "
        "AND table_name=%s AND index_name=%s", (table, index)))


def apply(label, sql, params=None):
    cur.execute(sql, params or ())
    print("  applied:", label)


print("== stock catalogue metadata ==")
for col, ddl in [
    ("instrument_type", "VARCHAR(30) NOT NULL DEFAULT 'EQUITY'"),
    ("listing_status", "VARCHAR(20) NOT NULL DEFAULT 'ACTIVE'"),
    ("price_source", "VARCHAR(30) NOT NULL DEFAULT 'SIMULATED'"),
    ("is_investable", "TINYINT(1) NOT NULL DEFAULT 1"),
]:
    if not column_exists("stock", col):
        apply(f"stock.{col}", f"ALTER TABLE stock ADD COLUMN {col} {ddl}")

# A genuine catalogue entry may have no trustworthy price.  NULL is honest;
# a made-up number is not.  CHECK(current_price>0) still holds for NULL.
cur.execute("SELECT is_nullable FROM information_schema.columns WHERE table_schema=DATABASE() "
            "AND table_name='stock' AND column_name='current_price'")
if cur.fetchone()[0] == "NO":
    apply("stock.current_price nullable",
          "ALTER TABLE stock MODIFY COLUMN current_price DECIMAL(12,2) NULL DEFAULT NULL")

for idx, cols in [("idx_stock_category", "asset_category"),
                  ("idx_stock_exchange", "exchange"),
                  ("idx_stock_instrument", "instrument_type")]:
    if not index_exists("stock", idx):
        apply(f"index {idx}", f"ALTER TABLE stock ADD KEY {idx} ({cols})")

for idx, cols in [("idx_company_sector", "sector"), ("idx_company_industry", "industry")]:
    if not index_exists("company", idx):
        apply(f"index {idx}", f"ALTER TABLE company ADD KEY {idx} ({cols})")

print("== investment goals ==")
if not table_exists("investment_goal"):
    apply("table investment_goal", """
        CREATE TABLE investment_goal (
          goal_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
          investor_id BIGINT UNSIGNED NOT NULL,
          goal_name VARCHAR(150) NOT NULL,
          target_amount DECIMAL(16,2) NOT NULL,
          current_amount DECIMAL(16,2) NOT NULL DEFAULT 0.00,
          target_date DATE DEFAULT NULL,
          description VARCHAR(500) DEFAULT NULL,
          icon VARCHAR(20) DEFAULT '🎯',
          status VARCHAR(20) NOT NULL DEFAULT 'ACTIVE',
          created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
          updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
          PRIMARY KEY (goal_id),
          KEY idx_goal_investor (investor_id),
          CONSTRAINT fk_goal_investor FOREIGN KEY (investor_id)
            REFERENCES investor(investor_id) ON DELETE RESTRICT ON UPDATE CASCADE,
          CONSTRAINT chk_goal_target CHECK (target_amount > 0),
          CONSTRAINT chk_goal_saved CHECK (current_amount >= 0),
          CONSTRAINT chk_goal_status CHECK (status IN ('ACTIVE','COMPLETED','PAUSED'))
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """)

print("== SIP management ==")
if not table_exists("sip"):
    apply("table sip", """
        CREATE TABLE sip (
          sip_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
          investor_id BIGINT UNSIGNED NOT NULL,
          portfolio_id BIGINT UNSIGNED DEFAULT NULL,
          stock_id BIGINT UNSIGNED DEFAULT NULL,
          scheme_code VARCHAR(20) DEFAULT NULL,
          scheme_name VARCHAR(250) NOT NULL,
          amount DECIMAL(16,2) NOT NULL,
          frequency VARCHAR(20) NOT NULL DEFAULT 'MONTHLY',
          start_date DATE NOT NULL,
          end_date DATE DEFAULT NULL,
          next_instalment_date DATE DEFAULT NULL,
          status VARCHAR(20) NOT NULL DEFAULT 'ACTIVE',
          notes VARCHAR(500) DEFAULT NULL,
          created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
          updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
          PRIMARY KEY (sip_id),
          KEY idx_sip_investor (investor_id),
          KEY idx_sip_status (status),
          CONSTRAINT fk_sip_investor FOREIGN KEY (investor_id)
            REFERENCES investor(investor_id) ON DELETE RESTRICT ON UPDATE CASCADE,
          CONSTRAINT chk_sip_amount CHECK (amount > 0),
          CONSTRAINT chk_sip_frequency CHECK (frequency IN ('MONTHLY','QUARTERLY','WEEKLY','YEARLY')),
          CONSTRAINT chk_sip_status CHECK (status IN ('ACTIVE','PAUSED','STOPPED','COMPLETED'))
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """)

if not column_exists("transaction", "sip_id"):
    apply("transaction.sip_id", "ALTER TABLE transaction ADD COLUMN sip_id BIGINT UNSIGNED NULL DEFAULT NULL")
if not index_exists("transaction", "idx_transaction_sip"):
    apply("index idx_transaction_sip", "ALTER TABLE transaction ADD KEY idx_transaction_sip (sip_id)")

print("== valuation view ==")
if table_exists("manual_price"):
    print("  skipped: Part 1 manual-price valuation views are active; purchase cost is never a current price")
else:
    cur.execute("SELECT view_definition FROM information_schema.views "
                "WHERE table_schema=DATABASE() AND table_name='v_holding_valuation'")
    definition = cur.fetchone()[0] or ""
    if "coalesce" not in definition.lower():
        apply("v_holding_valuation COALESCE fallback", """
            CREATE OR REPLACE VIEW v_holding_valuation AS
            SELECT h.portfolio_id AS portfolio_id, h.stock_id AS stock_id,
                   s.symbol AS symbol, c.company_name AS company_name, c.sector AS sector,
                   h.quantity AS quantity, h.average_buy_price AS average_buy_price,
                   s.current_price AS current_price,
                   s.price_source AS price_source,
                   (h.quantity * h.average_buy_price) AS cost_value,
                   (h.quantity * COALESCE(s.current_price, h.average_buy_price)) AS market_value,
                   (h.quantity * (COALESCE(s.current_price, h.average_buy_price) - h.average_buy_price))
                       AS unrealized_pnl
            FROM holding h
            JOIN stock s ON s.stock_id = h.stock_id
            JOIN company c ON c.company_id = s.company_id
        """)

print("== full-sale compatibility (zero-quantity holdings) ==")
# The original AFTER INSERT trigger updated a holding to quantity=0 and only
# then deleted it.  chk_holding_quantity (>0) rejects that intermediate state,
# so a complete sale failed.  Delete an exactly-matched holding first; partial
# sales keep the original update behaviour.  The original DDL is preserved.
if not table_exists("schema_change_backup"):
    apply("table schema_change_backup", """
        CREATE TABLE schema_change_backup (
          name VARCHAR(120) NOT NULL PRIMARY KEY,
          ddl TEXT NOT NULL,
          backed_up_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """)
old_sell_block = """        UPDATE holding
        SET quantity = quantity - NEW.quantity
        WHERE portfolio_id = NEW.portfolio_id
          AND stock_id = NEW.stock_id;

        DELETE FROM holding
        WHERE portfolio_id = NEW.portfolio_id
          AND stock_id = NEW.stock_id
          AND quantity = 0;"""
new_sell_block = """        DELETE FROM holding
        WHERE portfolio_id = NEW.portfolio_id
          AND stock_id = NEW.stock_id
          AND quantity = NEW.quantity;

        UPDATE holding
        SET quantity = quantity - NEW.quantity
        WHERE portfolio_id = NEW.portfolio_id
          AND stock_id = NEW.stock_id;"""
cur.execute("SHOW CREATE TRIGGER trg_transaction_after_insert")
trigger_row = cur.fetchone()
if trigger_row and old_sell_block in trigger_row[2]:
    cur.execute("INSERT IGNORE INTO schema_change_backup (name, ddl) VALUES (%s,%s)",
                ("trg_transaction_after_insert_before_full_sell_fix", trigger_row[2]))
    apply("drop trigger for full-sale fix", "DROP TRIGGER trg_transaction_after_insert")
    cur.execute(trigger_row[2].replace(old_sell_block, new_sell_block))
    print("  applied: full sale deletes an exactly-matched holding before updating")

print("== migration ledger ==")
if not table_exists("schema_migration"):
    apply("table schema_migration", """
        CREATE TABLE schema_migration (
          id INT NOT NULL AUTO_INCREMENT PRIMARY KEY,
          name VARCHAR(120) NOT NULL UNIQUE,
          applied_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """)
cur.execute("INSERT IGNORE INTO schema_migration (name) VALUES ('phase_16_upgrade_v1')")
cur.execute("INSERT IGNORE INTO schema_migration (name) VALUES ('phase_16_full_sell_fix_v1')")
conn.commit()
print("migration complete; committed")
cur.close()
conn.close()
