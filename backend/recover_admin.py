"""Safely recover or rotate the single InvestIQ administrator password.

Use this only on the host with database access. It never creates a second
administrator and never prints or logs a password. Existing admin sessions are
revoked by incrementing token_version.

Non-interactive example (secrets supplied by the deployment platform)::

    ADMIN_EMAIL=admin@example.com \
    ADMIN_PASSWORD=... \
    ADMIN_PASSWORD_CONFIRM=... \
    ADMIN_RECOVERY_CONFIRM=RESET \
    python recover_admin.py

Set ADMIN_RECOVERY_DRY_RUN=true to validate the input without changing data.
Alternatively, omit the variables and use hidden interactive prompts.
"""
import getpass
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from auth import hash_password  # noqa: E402
from db import query  # noqa: E402
from routes.auth_routes import EMAIL_RE, _clean_email, _password_error  # noqa: E402


def _confirm_password():
    password = os.getenv("ADMIN_PASSWORD")
    if password:
        confirm = os.getenv("ADMIN_PASSWORD_CONFIRM", password)
        if password != confirm:
            print("ADMIN_PASSWORD and ADMIN_PASSWORD_CONFIRM do not match.")
            return None
        return password

    password = getpass.getpass("New administrator password: ")
    confirm = getpass.getpass("Confirm administrator password: ")
    if password != confirm:
        print("Passwords do not match. No changes were made.")
        return None
    return password


def main():
    if not query("SHOW COLUMNS FROM investor LIKE 'role'"):
        print("Run 'python migrate_admin_role.py' before recovering an administrator.")
        return 1

    total = query("SELECT COUNT(*) AS n FROM investor WHERE role='ADMIN'", fetchone=True)
    if not total or total["n"] != 1:
        print("Expected exactly one administrator. No changes were made.")
        return 1

    email = _clean_email(os.getenv("ADMIN_EMAIL") or input("Administrator email: "))
    if not EMAIL_RE.match(email) or len(email) > 254:
        print("Enter a valid administrator email address.")
        return 1

    admin = query(
        "SELECT investor_id, email, account_status FROM investor "
        "WHERE role='ADMIN' AND email=%s", (email,), fetchone=True)
    if not admin:
        print("That email is not the configured administrator. No changes were made.")
        return 1

    confirmation = os.getenv("ADMIN_RECOVERY_CONFIRM") or input("Type RESET to continue: ")
    if confirmation.strip().upper() != "RESET":
        print("Recovery was not confirmed. No changes were made.")
        return 1

    password = _confirm_password()
    if not password:
        return 1
    error = _password_error(password, require_confirmation=False)
    if error:
        print(error)
        return 1

    if os.getenv("ADMIN_RECOVERY_DRY_RUN", "").strip().lower() in ("1", "true", "yes", "on"):
        print(f"Dry run: password policy and administrator identity verified for {admin['email']}. No changes were made.")
        return 0

    query("""UPDATE investor
             SET password_hash=%s, token_version=token_version+1,
                 email_verified=1, account_status='ACTIVE'
             WHERE investor_id=%s AND role='ADMIN'""",
          (hash_password(password), admin["investor_id"]), commit=True)
    print(f"Administrator password updated for {admin['email']}. Sessions were revoked; the password was not displayed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
