"""Read-only post-migration/deployment checks for InvestIQ.

Run from backend/:  python verify_deployment.py

The script reports counts and verifies required tables, columns, migration
ledgers and the six immutable triggers. It does not modify any data.
"""
import sys

from config import Config
from db import query


REQUIRED_TABLES = [
    "investor", "company", "stock", "portfolio", "holding", "transaction",
    "dividend", "sip", "investment_goal", "watchlist", "schema_migration",
    "transaction_deletion_audit", "asset_deletion_audit", "investor_preference",
    "investor_notification_preference", "auth_token_revocation",
    "sip_instalment_state", "nav_lookup_cache", "nav_update_status",
    "password_reset_token", "password_reset_request_audit",
]

REQUIRED_COLUMNS = {
    "investor": ["username", "role", "account_status", "password_hash", "token_version"],
    "stock": ["current_price", "price_source", "asset_category", "is_investable"],
    "portfolio": ["investor_id"],
    "transaction": ["portfolio_id", "stock_id", "sip_id", "price_per_share"],
    "sip_instalment_state": ["sip_id", "month", "status", "nav_status",
                             "failure_reason", "confirmed_at", "transaction_id",
                             "payment_date"],
}

REQUIRED_LEDGERS = [
    "phase_16_upgrade_v1", "phase_16_full_sell_fix_v1",
    "part1_grandfather_verified_v1", "part1_reference_nav_v1",
    "part1_views_v1", "part1_history_immutable_v1",
    "part1_auth_otp_v1", "part1_manual_prices_v1",
    "part3_features_v1", "safe_deletion_v1", "settings_preferences_v1",
    "registration_username_backfill_v1", "sip_timeline_v1", "admin_role_v1",
    "historical_trade_order_v1", "password_reset_v1", "sip_simplified_v1",
    "sip_calculation_v1",
]

REQUIRED_TRIGGERS = {
    "trg_transaction_before_insert", "trg_transaction_after_insert",
    "trg_transaction_before_update", "trg_transaction_before_delete",
    "trg_manual_price_history_no_update", "trg_manual_price_history_no_delete",
}


def values(rows):
    # MySQL capitalises information_schema column names differently by version.
    return {str(next(iter(row.values()))) for row in rows}


def main():
    problems = []
    print(f"Database: {Config.DB_NAME}")
    query("SELECT 1")

    tables = values(query(
        "SELECT table_name FROM information_schema.tables WHERE table_schema=DATABASE()"))
    missing_tables = [name for name in REQUIRED_TABLES if name not in tables]
    if missing_tables:
        problems.append("missing tables: " + ", ".join(missing_tables))

    columns = query(
        "SELECT table_name, column_name FROM information_schema.columns "
        "WHERE table_schema=DATABASE()")
    available = {(str(list(row.values())[0]), str(list(row.values())[1])) for row in columns}
    missing_columns = [
        f"{table}.{column}" for table, names in REQUIRED_COLUMNS.items()
        for column in names if (table, column) not in available]
    if missing_columns:
        problems.append("missing columns: " + ", ".join(missing_columns))

    ledgers = values(query("SELECT name FROM schema_migration"))
    missing_ledgers = [name for name in REQUIRED_LEDGERS if name not in ledgers]
    if missing_ledgers:
        problems.append("missing migration ledgers: " + ", ".join(missing_ledgers))

    triggers = {str(list(row.values())[0]) for row in query("SHOW TRIGGERS")}
    missing_triggers = sorted(REQUIRED_TRIGGERS - triggers)
    if missing_triggers:
        problems.append("missing triggers: " + ", ".join(missing_triggers))

    counts = query("""SELECT
        (SELECT COUNT(*) FROM investor) investors,
        (SELECT COUNT(*) FROM investor WHERE role='ADMIN') administrators,
        (SELECT COUNT(*) FROM stock) stocks,
        (SELECT COUNT(*) FROM transaction) transactions,
        (SELECT COUNT(*) FROM holding) holdings,
        (SELECT COUNT(*) FROM dividend) dividends,
        (SELECT COUNT(*) FROM sip) sips,
        (SELECT COUNT(*) FROM investment_goal) goals,
        (SELECT COUNT(*) FROM manual_price_history) price_entries""", fetchone=True)
    print("counts:", counts)
    if not counts or counts["administrators"] < 1:
        problems.append("no administrator account found; run setup_admin.py")

    if problems:
        for problem in problems:
            print("FAIL:", problem)
        return 1
    print("OK: required schema, ledgers, triggers and administrator are present")
    return 0


if __name__ == "__main__":
    sys.exit(main())
