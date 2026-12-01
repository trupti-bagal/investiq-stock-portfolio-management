"""End-to-end registration test using a real local SMTP server.

No SMTP credentials are required or printed. A throwaway in-process SMTP server
listens on 127.0.0.1 and captures the real message produced by email_service.
The OTP is extracted from that message only inside this test process and is
never logged. Temporary users are removed afterwards.
"""
import re
import socketserver
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import app as app_module  # noqa: E402
from config import Config  # noqa: E402
from db import query  # noqa: E402

PASS, FAIL = 0, 0
STAMP = str(int(time.time()))[-8:]
EMAIL = f"otptestmail{STAMP}@example.com"
USERNAME = f"mailuser{STAMP}"
SECOND_EMAIL = f"otptestsecond{STAMP}@example.com"
SECOND_USERNAME = f"seconduser{STAMP}"
DUPLICATE_EMAIL = f"otptestdup{STAMP}@example.com"
DUPLICATE_USERNAME = f"dupuser{STAMP}"
NO_SMTP_EMAIL = f"otptestnosmtp{STAMP}@example.com"
FAILING_EMAIL = f"otptestfail{STAMP}@example.com"
PASSWORD = "Password123!"


def check(name, condition, extra=""):
    global PASS, FAIL
    if condition:
        PASS += 1
        print(f"  PASS  {name}")
    else:
        FAIL += 1
        print(f"  FAIL  {name} {extra}")


class SMTPHandler(socketserver.StreamRequestHandler):
    """Minimal RFC-style SMTP server sufficient for smtplib without TLS/auth."""

    def handle(self):
        self.wfile.write(b"220 localhost InvestIQ test SMTP\r\n")
        lines = []
        in_data = False
        while True:
            raw = self.rfile.readline()
            if not raw:
                break
            if in_data:
                if raw in (b".\r\n", b".\n"):
                    in_data = False
                    self.server.messages.append(b"".join(lines).decode("utf-8", "replace"))
                    lines = []
                    self.wfile.write(b"250 2.0.0 Ok: queued\r\n")
                else:
                    lines.append(raw)
                continue
            command = raw.decode("ascii", "replace").strip().upper()
            if command.startswith(("EHLO", "HELO")):
                self.wfile.write(b"250-localhost\r\n250 SIZE 33554432\r\n")
            elif command.startswith(("MAIL FROM:", "RCPT TO:")):
                self.wfile.write(b"250 2.1.0 Ok\r\n")
            elif command == "DATA":
                in_data = True
                self.wfile.write(b"354 End data with <CR><LF>.<CR><LF>\r\n")
            elif command == "QUIT":
                self.wfile.write(b"221 2.0.0 Bye\r\n")
                break
            else:
                self.wfile.write(b"250 2.0.0 Ok\r\n")


class SMTPServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self):
        super().__init__(("127.0.0.1", 0), SMTPHandler)
        self.messages = []


def user_id(email):
    row = query("SELECT investor_id FROM investor WHERE email=%s", (email,), fetchone=True)
    return row["investor_id"] if row else None


def otp_from(message):
    match = re.search(r"verification code is:\s*(\d{6})", message or "", re.I)
    return match.group(1) if match else None


def register(client, email, username, name="TST Email User", password=PASSWORD,
             confirm=PASSWORD, extra=None):
    payload = {
        "name": name, "username": username, "email": email,
        "password": password, "confirmPassword": confirm,
    }
    payload.update(extra or {})
    response = client.post("/api/auth/register", json=payload)
    return response


def main():
    global PASS, FAIL
    saved = (Config.SMTP_HOST, Config.SMTP_PORT, Config.SMTP_USERNAME,
             Config.SMTP_PASSWORD, Config.SENDER_EMAIL, Config.SMTP_USE_TLS,
             Config.EMAIL_VERIFICATION_REQUIRED)
    Config.EMAIL_VERIFICATION_REQUIRED = True
    server = SMTPServer()
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    Config.SMTP_HOST = "127.0.0.1"
    Config.SMTP_PORT = server.server_address[1]
    Config.SMTP_USERNAME = ""
    Config.SMTP_PASSWORD = ""
    Config.SENDER_EMAIL = "no-reply@investiq.test"
    Config.SMTP_USE_TLS = False

    app_module.app.testing = True
    client = app_module.app.test_client()
    cleanup_emails = [EMAIL, SECOND_EMAIL, DUPLICATE_EMAIL, NO_SMTP_EMAIL, FAILING_EMAIL]

    try:
        print("== real SMTP delivery and registration ==")
        before = len(server.messages)
        response = register(client, EMAIL, USERNAME, name="Trupti Bagal")
        data = response.get_json() or {}
        check("registration returns 202 with delivered=true",
              response.status_code == 202 and data.get("delivered") is True
              and not data.get("token"), f"status={response.status_code} {data}")
        check("success message confirms actual delivery",
              "sent" in (data.get("message") or "").lower(), data)
        check("one real email reached the SMTP server", len(server.messages) == before + 1,
              len(server.messages) - before)
        message = server.messages[-1] if len(server.messages) > before else ""
        check("email is addressed to the registered user", f"To: {EMAIL}" in message, message[:120])
        check("email comes from configured sender", "no-reply@investiq.test" in message)
        otp1 = otp_from(message)
        check("real email contains a six-digit OTP", bool(otp1 and len(otp1) == 6), bool(otp1))
        check("OTP is absent from the API response", not otp1 or otp1 not in str(data))

        uid = user_id(EMAIL)
        row = query("SELECT name, username, email_verified, password_hash, otp_hash "
                    "FROM investor WHERE investor_id=%s", (uid,), fetchone=True)
        check("full name and username are stored",
              row and row["name"] == "Trupti Bagal" and row["username"] == USERNAME, row)
        check("account starts unverified with hashed password and OTP",
              row and not row["email_verified"] and row["password_hash"].startswith("$2")
              and row["otp_hash"].startswith("$2") and row["otp_hash"] != otp1, row)

        print("== verification, resend and expiry ==")
        before_login = client.post("/api/auth/login", json={"email": EMAIL, "password": PASSWORD})
        check("unverified account cannot sign in", before_login.status_code == 403,
              before_login.get_json())

        wrong = client.post("/api/auth/verify-otp", json={"email": EMAIL, "otp": "999999" if otp1 != "999999" else "111111"})
        check("invalid OTP is rejected with remaining attempts",
              wrong.status_code == 400 and (wrong.get_json() or {}).get("attemptsRemaining", 0) == 4,
              wrong.get_json())

        too_soon = client.post("/api/auth/resend-otp", json={"email": EMAIL})
        too_soon_body = too_soon.get_json() or {}
        check("resend cooldown returns a clear retry time",
              too_soon.status_code == 429 and 0 < int(too_soon_body.get("retryAfter", 0)) <= 60
              and "wait" in too_soon_body.get("error", "").lower(), too_soon_body)

        query("UPDATE investor SET otp_expires_at=DATE_SUB(NOW(), INTERVAL 1 MINUTE) "
              "WHERE investor_id=%s", (uid,), commit=True)
        expired = client.post("/api/auth/verify-otp", json={"email": EMAIL, "otp": otp1})
        check("expired OTP is rejected", expired.status_code == 400
              and "expired" in (expired.get_json() or {}).get("error", "").lower(),
              expired.get_json())

        query("UPDATE investor SET otp_last_sent_at=DATE_SUB(NOW(), INTERVAL 2 MINUTE) "
              "WHERE investor_id=%s", (uid,), commit=True)
        resent = client.post("/api/auth/resend-otp", json={"email": EMAIL})
        resent_body = resent.get_json() or {}
        check("resend delivers a fresh code after cooldown",
              resent.status_code == 202 and resent_body.get("delivered") is True
              and len(server.messages) == before + 2, resent_body)
        otp2 = otp_from(server.messages[-1])
        check("resent OTP differs from the first", bool(otp2 and otp2 != otp1))
        old_code = client.post("/api/auth/verify-otp", json={"email": EMAIL, "otp": otp1})
        check("old OTP is invalidated by resend", old_code.status_code == 400, old_code.get_json())

        verified = client.post("/api/auth/verify-otp", json={"email": EMAIL, "otp": otp2})
        check("correct resent OTP activates the account",
              verified.status_code == 200 and (verified.get_json() or {}).get("verified") is True,
              verified.get_json())
        cleared = query("SELECT otp_hash, email_verified FROM investor WHERE investor_id=%s",
                        (uid,), fetchone=True)
        check("verification clears the OTP and activates the account",
              cleared and cleared["otp_hash"] is None and bool(cleared["email_verified"]), cleared)

        print("== login, profile and isolation ==")
        logged_in = client.post("/api/auth/login", json={"email": EMAIL, "password": PASSWORD})
        token = (logged_in.get_json() or {}).get("token")
        check("verified account can sign in", logged_in.status_code == 200 and bool(token),
              logged_in.get_json())
        login_user = (logged_in.get_json() or {}).get("user", {})
        check("login returns the real saved profile",
              login_user.get("name") == "Trupti Bagal" and login_user.get("username") == USERNAME,
              login_user)
        headers = {"Authorization": f"Bearer {token}"}
        me = client.get("/api/auth/me", headers=headers)
        me_user = (me.get_json() or {}).get("user", {})
        check("/auth/me returns the same name and username",
              me.status_code == 200 and me_user.get("name") == "Trupti Bagal"
              and me_user.get("username") == USERNAME and bool(me_user.get("email_verified")),
              me_user)
        update = client.put("/api/auth/me", headers=headers,
                            json={"name": "Trupti B.", "username": USERNAME})
        check("profile update preserves username", update.status_code == 200
              and (update.get_json() or {}).get("user", {}).get("username") == USERNAME,
              update.get_json())
        client.put("/api/auth/me", headers=headers, json={"name": "Trupti Bagal"})

        portfolio = client.post("/api/portfolios", headers=headers,
                                json={"portfolio_name": "TST Email Portfolio"})
        pid = ((portfolio.get_json() or {}).get("portfolio") or {}).get("portfolio_id")

        second = register(client, SECOND_EMAIL, SECOND_USERNAME, name="Aarav Mehta")
        check("second user registration delivers its own email",
              second.status_code == 202 and len(server.messages) == before + 3,
              second.get_json())
        second_otp = otp_from(server.messages[-1])
        client.post("/api/auth/verify-otp", json={"email": SECOND_EMAIL, "otp": second_otp})
        second_login = client.post("/api/auth/login", json={"email": SECOND_EMAIL, "password": PASSWORD})
        second_token = (second_login.get_json() or {}).get("token")
        second_user = (second_login.get_json() or {}).get("user", {})
        check("second user's greeting data is their own",
              second_user.get("name") == "Aarav Mehta" and second_user.get("username") == SECOND_USERNAME,
              second_user)
        if pid and second_token:
            cross = client.get(f"/api/portfolios/{pid}",
                               headers={"Authorization": f"Bearer {second_token}"})
            check("second user cannot read the first user's portfolio", cross.status_code == 404,
                  cross.status_code)
        else:
            check("portfolio isolation setup", False, f"pid={pid} token={bool(second_token)}")

        print("== duplicate and validation failures ==")
        dup_email = register(client, EMAIL, DUPLICATE_USERNAME)
        check("duplicate email is rejected", dup_email.status_code == 409
              and "email" in (dup_email.get_json() or {}).get("error", "").lower(),
              dup_email.get_json())
        dup_username = register(client, DUPLICATE_EMAIL, USERNAME)
        check("duplicate username is rejected", dup_username.status_code == 409
              and "username" in (dup_username.get_json() or {}).get("error", "").lower(),
              dup_username.get_json())
        check("duplicate attempts send no email", len(server.messages) == before + 3,
              len(server.messages) - before)
        check("duplicate attempts create no account",
              user_id(DUPLICATE_EMAIL) is None)

        mismatch = register(client, DUPLICATE_EMAIL, DUPLICATE_USERNAME, confirm="Different123!")
        check("password confirmation mismatch is rejected",
              mismatch.status_code == 400
              and "confirm" in (mismatch.get_json() or {}).get("error", "").lower(),
              mismatch.get_json())
        bad_username = register(client, DUPLICATE_EMAIL, "ab")
        check("invalid username is rejected", bad_username.status_code == 400,
              bad_username.get_json())

        print("== honest SMTP failure ==")
        saved_host = Config.SMTP_HOST
        Config.SMTP_HOST = ""
        no_smtp = register(client, NO_SMTP_EMAIL, "nosmtpuser")
        no_smtp_body = no_smtp.get_json() or {}
        check("missing SMTP config is explained with setup steps",
              no_smtp.status_code == 503 and no_smtp_body.get("delivered") is False
              and "SMTP_HOST" in no_smtp_body.get("error", "")
              and "backend/.env" in no_smtp_body.get("error", ""), no_smtp_body)
        check("no account is created without SMTP", user_id(NO_SMTP_EMAIL) is None)
        Config.SMTP_HOST = "127.0.0.1"
        closed_port = Config.SMTP_PORT
        Config.SMTP_PORT = 1
        failing = register(client, FAILING_EMAIL, "failuser")
        failing_body = failing.get_json() or {}
        check("delivery failure is reported truthfully with host details",
              failing.status_code == 503 and failing_body.get("delivered") is False
              and "No account was created" in failing_body.get("error", ""), failing_body)
        check("delivery failure sends nothing and creates no account",
              user_id(FAILING_EMAIL) is None and len(server.messages) == before + 3,
              len(server.messages) - before)
        Config.SMTP_PORT = closed_port
        Config.SMTP_HOST = saved_host
    finally:
        (Config.SMTP_HOST, Config.SMTP_PORT, Config.SMTP_USERNAME,
         Config.SMTP_PASSWORD, Config.SENDER_EMAIL, Config.SMTP_USE_TLS,
         Config.EMAIL_VERIFICATION_REQUIRED) = saved
        for email in cleanup_emails:
            ident = user_id(email)
            if not ident:
                continue
            try:
                query("DELETE FROM portfolio WHERE investor_id=%s", (ident,), commit=True)
                query("DELETE FROM investor WHERE investor_id=%s", (ident,), commit=True)
            except Exception as exc:
                print("  cleanup warning:", exc)
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)

    print(f"\n{PASS} passed, {FAIL} failed")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
