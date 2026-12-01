"""Run every additive InvestIQ schema migration in the supported order.

This runner is idempotent: each underlying migration keeps its own ledger guard.
It never drops a user, transaction, holding or audit row. Take a verified backup
before running it on production, then run ``python verify_deployment.py``.

Run from backend/:  python migrate_all.py
"""
import runpy
from pathlib import Path

from config import Config

HERE = Path(__file__).resolve().parent

# Order matters: base upgrade -> OTP/security columns -> catalogue metadata ->
# deletion/settings -> username -> SIP timelines -> admin roles -> historical
# trades -> password reset -> simplified SIP precision/state -> SIP calculation metrics.
MIGRATIONS = [
    ("phase 16 catalogue and trigger fix", "migrate.py"),
    ("OTP and manual price history", "migrate_part1.py"),
    ("catalogue metadata and SIP metadata", "migrate_part3.py"),
    ("audited safe deletion", "migrate_safe_deletion.py"),
    ("settings and preferences", "migrate_settings.py"),
    ("unique usernames", "migrate_registration.py"),
    ("SIP timelines and NAV metadata", "migrate_sip_timeline.py"),
    ("administrator roles", "migrate_admin_role.py"),
    ("historical trade ordering", "migrate_historical_trades.py"),
    ("customer password recovery", "migrate_password_reset.py"),
    ("simplified SIP NAV precision and states", "migrate_sip_simplified.py"),
    ("SIP calculation metrics and payment date", "migrate_sip_calculation.py"),
]


def main():
    print(f"Target database: {Config.DB_NAME}")
    print("Ensure a current backup exists before continuing.")
    for label, filename in MIGRATIONS:
        print(f"\n== {label} ({filename}) ==")
        runpy.run_path(str(HERE / filename), run_name="__main__")
    print("\nAll additive migrations finished.")


if __name__ == "__main__":
    main()
