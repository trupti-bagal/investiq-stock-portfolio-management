"""Create the single initial InvestIQ administrator.

Run after ``migrate_admin_role.py``::

    set ADMIN_EMAIL=admin@example.com
    set ADMIN_PASSWORD=<strong-password>
    python setup_admin.py

If either variable is absent, the script prompts securely with getpass. The
password is bcrypt-hashed before storage and is never printed or sent to the
frontend. The script refuses to run when an ADMIN row already exists; roles are
not exposed to registration or any customer-facing API.
"""
import getpass
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from mysql.connector import IntegrityError  # noqa: E402

from auth import hash_password  # noqa: E402
from db import query  # noqa: E402
from routes.auth_routes import EMAIL_RE, _clean_email, _password_error  # noqa: E402


def _unique_username(base):
    candidate = re.sub(r"[^A-Za-z0-9_.-]", "", base.lower()) or "admin"
    if len(candidate) < 3:
        candidate = (candidate + "admin")[:3]
    candidate = candidate[:30]
    original = candidate
    suffix = 2
    while query("SELECT investor_id FROM investor WHERE LOWER(username)=LOWER(%s)",
                (candidate,), fetchone=True):
        tail = f"-{suffix}"
        candidate = f"{original[:30 - len(tail)]}{tail}"
        suffix += 1
    return candidate


def main():
    if not query("SHOW COLUMNS FROM investor LIKE 'role'"):
        print("Run 'python migrate_admin_role.py' before creating an administrator.")
        return 1

    if query("SELECT investor_id FROM investor WHERE role='ADMIN' LIMIT 1", fetchone=True):
        print("An administrator already exists. No changes were made.")
        return 0

    email = _clean_email(os.getenv("ADMIN_EMAIL") or input("Admin email: "))
    if not EMAIL_RE.match(email) or len(email) > 254:
        print("Enter a valid administrator email address.")
        return 1

    password = os.getenv("ADMIN_PASSWORD")
    if password:
        confirm = os.getenv("ADMIN_PASSWORD_CONFIRM", password)
        if password != confirm:
            print("ADMIN_PASSWORD and ADMIN_PASSWORD_CONFIRM do not match.")
            return 1
    else:
        password = getpass.getpass("New administrator password: ")
        confirm = getpass.getpass("Confirm administrator password: ")
        if password != confirm:
            print("Passwords do not match. No account was created.")
            return 1

    error = _password_error(password, require_confirmation=False)
    if error:
        print(error)
        return 1

    if query("SELECT investor_id FROM investor WHERE email=%s", (email,), fetchone=True):
        print("That email already belongs to an account. Use a dedicated administrator email.")
        return 1

    name = (os.getenv("ADMIN_NAME") or "InvestIQ Administrator").strip()[:120]
    username = _unique_username(email.split("@", 1)[0])
    try:
        query("""INSERT INTO investor
                 (name, username, email, phone, risk_profile, password_hash,
                  email_verified, token_version, account_status, role, registration_date)
                 VALUES (%s,%s,%s,NULL,'MEDIUM',%s,1,0,'ACTIVE','ADMIN',CURDATE())""",
              (name, username, email, hash_password(password)), commit=True)
    except IntegrityError:
        print("The email or username was claimed concurrently. No duplicate account was created.")
        return 1

    print(f"Administrator created for {email}. The password was bcrypt-hashed and was not displayed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
