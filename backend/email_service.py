"""Email delivery for registration OTP and customer password-reset links.

Secrets and one-time values are passed only to this module for inclusion in the
outbound message. They are never logged, returned by an API, or written to a
response. Password recovery prefers Resend's HTTPS API and can fall back to the
existing SMTP relay; neither is assumed to be configured.
"""
import html
import json
import smtplib
import urllib.error
import urllib.request
from email.message import EmailMessage

from config import Config


def smtp_configured():
    """Return True only when enough settings exist to actually send mail."""
    return bool(Config.SMTP_HOST and Config.SENDER_EMAIL and Config.SMTP_PORT > 0)


def configuration_error():
    """Actionable setup guidance that never includes credential values."""
    return (
        "Email verification is unavailable because SMTP is not configured. "
        "Set SMTP_HOST, SMTP_PORT and SENDER_EMAIL in the process environment "
        "(or in a user-local backend/.env; see backend/.env.example). "
        "If your provider requires authentication, also set SMTP_USERNAME and "
        "SMTP_PASSWORD there. Keep SMTP_USE_TLS=true for real mail providers. "
        "No account is created until a verification email is actually delivered."
    )


def delivery_error(existing=False):
    """Explain a failed send without echoing credentials or the OTP."""
    outcome = ("Your existing verification code was not changed."
               if existing else "No account was created.")
    return (
        f"Verification email could not be delivered through SMTP host "
        f"{Config.SMTP_HOST}:{Config.SMTP_PORT}. Check the SMTP settings, "
        f"network access and sender address. {outcome}"
    )


def send_otp_email(to_email, otp, name=""):
    """Send a six-digit OTP using SMTP. Raises on any delivery failure.

    Callers must treat a raised exception as 'not delivered' and must not tell
    the user that a code was sent.
    """
    if not smtp_configured():
        raise RuntimeError(configuration_error())

    subject = "InvestIQ — verify your email address"
    greeting = f"Hi {name}," if name else "Hello,"
    body = (
        f"{greeting}\n\n"
        f"Your InvestIQ verification code is: {otp}\n\n"
        f"This code expires in {Config.OTP_EXPIRY_MINUTES} minutes. "
        f"If you did not request it, you can ignore this email.\n\n"
        "— InvestIQ"
    )

    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = Config.SENDER_EMAIL
    message["To"] = to_email
    message.set_content(body)

    if Config.SMTP_PORT == 465:
        server = smtplib.SMTP_SSL(Config.SMTP_HOST, Config.SMTP_PORT, timeout=10)
    else:
        server = smtplib.SMTP(Config.SMTP_HOST, Config.SMTP_PORT, timeout=10)
        if Config.SMTP_USE_TLS:
            server.starttls()

    try:
        if Config.SMTP_USERNAME:
            server.login(Config.SMTP_USERNAME, Config.SMTP_PASSWORD)
        server.send_message(message)
    finally:
        try:
            server.quit()
        except Exception:
            pass


# ---------------------------------------------------------------------------
# Customer password recovery
# ---------------------------------------------------------------------------

def reset_from_address():
    """Sender used for password-reset mail, independent of OTP sender."""
    return (Config.PASSWORD_RESET_FROM or Config.SENDER_EMAIL or "").strip()


def reset_delivery_configured():
    """True only when a reset link can actually be delivered to a customer."""
    if not (Config.PASSWORD_RESET_BASE_URL and reset_from_address()):
        return False
    return bool(Config.RESEND_API_KEY) or bool(
        Config.SMTP_HOST and Config.SMTP_PORT > 0)


def configuration_error_reset():
    """Actionable setup guidance that never includes credential values."""
    return (
        "Password recovery is temporarily unavailable because no email provider "
        "is configured. Set RESEND_API_KEY and PASSWORD_RESET_FROM (a verified "
        "Resend sending domain), or configure SMTP_HOST, SMTP_PORT and "
        "SENDER_EMAIL (PASSWORD_RESET_FROM may be used instead) plus optional "
        "SMTP_USERNAME, SMTP_PASSWORD and SMTP_USE_TLS, in the private "
        "backend/.env file. See backend/.env.example. Also set "
        "PASSWORD_RESET_BASE_URL to the public reset page. Registration OTP "
        "remains paused and is not affected."
    )


def delivery_error_reset(provider="email provider", detail=""):
    """Explain a failed reset-email send without echoing secrets or tokens."""
    suffix = f" ({detail})" if detail else ""
    return (
        f"Password recovery email could not be delivered through {provider}{suffix}. "
        "Check the provider settings, network access and sender address. "
        "No password was changed."
    )


def _reset_message(to_email, reset_url, name=""):
    greeting = f"Hi {name}," if name else "Hello,"
    minutes = Config.PASSWORD_RESET_EXPIRY_MINUTES
    text = (
        f"{greeting}\n\n"
        "We received a request to reset your InvestIQ password.\n\n"
        f"Open this link to choose a new password: {reset_url}\n\n"
        f"The link expires in {minutes} minutes and can be used only once. "
        "If you did not request this, you can ignore this email; your password "
        "will not change.\n\n"
        "— InvestIQ"
    )
    safe_url = html.escape(reset_url, quote=True)
    safe_name = html.escape(name or "there")
    markup = (
        "<html><body>"
        f"<p>Hi {safe_name},</p>"
        "<p>We received a request to reset your InvestIQ password.</p>"
        f'<p><a href="{safe_url}">Choose a new password</a></p>'
        f"<p>The link expires in {minutes} minutes and can be used only once. "
        "If you did not request this, you can ignore this email; your password "
        "will not change.</p>"
        "<p>— InvestIQ</p>"
        "</body></html>"
    )
    message = EmailMessage()
    message["Subject"] = "InvestIQ — reset your password"
    message["From"] = reset_from_address()
    message["To"] = to_email
    message.set_content(text)
    message.add_alternative(markup, subtype="html")
    return message


def _send_reset_via_resend(message, to_email):
    payload = {
        "from": reset_from_address(),
        "to": [to_email],
        "subject": message["Subject"],
        "text": message.get_content(),
    }
    request = urllib.request.Request(
        "https://api.resend.com/emails",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {Config.RESEND_API_KEY}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            if response.status >= 400:
                raise RuntimeError(delivery_error_reset("Resend", f"HTTP {response.status}"))
    except urllib.error.HTTPError as exc:
        # Do not echo the response body: it can contain account/provider detail.
        raise RuntimeError(delivery_error_reset("Resend", f"HTTP {exc.code}")) from None
    except (urllib.error.URLError, OSError) as exc:
        raise RuntimeError(delivery_error_reset("Resend", type(exc).__name__)) from None


def _send_reset_via_smtp(message):
    if not (Config.SMTP_HOST and Config.SMTP_PORT > 0):
        raise RuntimeError(configuration_error_reset())
    if Config.SMTP_PORT == 465:
        server = smtplib.SMTP_SSL(Config.SMTP_HOST, Config.SMTP_PORT, timeout=10)
    else:
        server = smtplib.SMTP(Config.SMTP_HOST, Config.SMTP_PORT, timeout=10)
        if Config.SMTP_USE_TLS:
            server.starttls()
    try:
        if Config.SMTP_USERNAME:
            server.login(Config.SMTP_USERNAME, Config.SMTP_PASSWORD)
        server.send_message(message)
    finally:
        try:
            server.quit()
        except Exception:
            pass


def send_password_reset_email(to_email, reset_url, name=""):
    """Deliver a one-time reset link. Raises on any delivery failure.

    The URL contains a high-entropy token. Callers must treat a raised
    exception as 'not delivered' and must not claim an email was sent.
    """
    if not reset_delivery_configured():
        raise RuntimeError(configuration_error_reset())
    message = _reset_message(to_email, reset_url, name)
    if Config.RESEND_API_KEY:
        _send_reset_via_resend(message, to_email)
    else:
        try:
            _send_reset_via_smtp(message)
        except RuntimeError:
            raise
        except Exception as exc:
            raise RuntimeError(delivery_error_reset(
                f"SMTP host {Config.SMTP_HOST}:{Config.SMTP_PORT}",
                type(exc).__name__)) from None
