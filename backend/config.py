import os
from dotenv import load_dotenv

load_dotenv()


def _flag(name, default=False):
    """Parse common environment boolean spellings without accepting typos."""
    value = os.getenv(name)
    if value is None or value.strip() == "":
        return default
    return value.strip().lower() not in ("0", "false", "no", "off")


class Config:
    APP_ENV = os.getenv("APP_ENV", "development").strip().lower()
    DEBUG = _flag("FLASK_DEBUG", default=False)
    SECRET_KEY = os.getenv("SECRET_KEY", "dev-secret-change-me")
    JWT_ALGORITHM = "HS256"
    JWT_EXPIRES_HOURS = int(os.getenv("JWT_EXPIRES_HOURS", "24"))
    DB_HOST = os.getenv("DB_HOST", "localhost")
    DB_PORT = int(os.getenv("DB_PORT", "3306"))
    DB_USER = os.getenv("DB_USER", "root")
    DB_PASSWORD = os.getenv("DB_PASSWORD", "")
    DB_NAME = os.getenv("DB_NAME", "stock_portfolio_management")
    CORS_ORIGINS = os.getenv("CORS_ORIGINS", "http://localhost:5173,http://localhost:5174,http://localhost:5175")
    # Number of trusted reverse proxies allowed to set X-Forwarded-* headers.
    # Keep 0 for local development; set 1 for a single TLS-terminating proxy.
    TRUSTED_PROXY_COUNT = int(os.getenv("TRUSTED_PROXY_COUNT", "0"))
    FORCE_HTTPS = _flag("FORCE_HTTPS", default=False)
    HSTS_MAX_AGE = int(os.getenv("HSTS_MAX_AGE", "31536000"))
    MAX_CONTENT_LENGTH_MB = int(os.getenv("MAX_CONTENT_LENGTH_MB", "8"))
    MAX_CONTENT_LENGTH = MAX_CONTENT_LENGTH_MB * 1024 * 1024

    if APP_ENV in ("production", "prod", "live") and SECRET_KEY == "dev-secret-change-me":
        raise RuntimeError("Production requires a unique SECRET_KEY in backend/.env")

    # Email OTP verification is paused by default. Set this to true only when
    # SMTP is deliberately configured and a verification code must be delivered.
    EMAIL_VERIFICATION_REQUIRED = _flag("EMAIL_VERIFICATION_REQUIRED", default=False)

    # Email OTP delivery. These are intentionally unset in the normal local
    # environment; no Resend/SMTP/DNS configuration is performed by the app.
    SMTP_HOST = os.getenv("SMTP_HOST", "").strip()
    SMTP_PORT = int(os.getenv("SMTP_PORT", "587") or 587)
    SMTP_USERNAME = os.getenv("SMTP_USERNAME", "").strip()
    SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")
    SENDER_EMAIL = os.getenv("SENDER_EMAIL", "").strip()
    # STARTTLS for submission ports; disable only for a trusted local relay.
    SMTP_USE_TLS = os.getenv("SMTP_USE_TLS", "true").strip().lower() not in ("0", "false", "no", "off")

    OTP_EXPIRY_MINUTES = int(os.getenv("OTP_EXPIRY_MINUTES", "5"))
    OTP_RESEND_COOLDOWN_SECONDS = int(os.getenv("OTP_RESEND_COOLDOWN_SECONDS", "60"))
    OTP_MAX_ATTEMPTS = int(os.getenv("OTP_MAX_ATTEMPTS", "5"))
    OTP_LOCK_MINUTES = int(os.getenv("OTP_LOCK_MINUTES", "15"))

    # Customer password recovery. This is independent of registration OTP: it
    # may use Resend's HTTPS API or the existing SMTP relay, but it is disabled
    # with a clear error until one of them is configured. The expiry is fixed
    # at 15 minutes by policy and is deliberately not configurable.
    PASSWORD_RESET_EXPIRY_MINUTES = 15
    PASSWORD_RESET_BASE_URL = os.getenv(
        "PASSWORD_RESET_BASE_URL", "http://localhost:5173/#/reset-password").strip().rstrip("/")
    RESEND_API_KEY = os.getenv("RESEND_API_KEY", "").strip()
    PASSWORD_RESET_FROM = os.getenv("PASSWORD_RESET_FROM", "").strip()
    PASSWORD_RESET_RESEND_COOLDOWN_SECONDS = int(
        os.getenv("PASSWORD_RESET_RESEND_COOLDOWN_SECONDS", "60"))
    PASSWORD_RESET_MAX_REQUESTS_PER_EMAIL = int(
        os.getenv("PASSWORD_RESET_MAX_REQUESTS_PER_EMAIL", "3"))
    PASSWORD_RESET_MAX_REQUESTS_PER_IP = int(
        os.getenv("PASSWORD_RESET_MAX_REQUESTS_PER_IP", "10"))
    PASSWORD_RESET_RATE_WINDOW_SECONDS = int(
        os.getenv("PASSWORD_RESET_RATE_WINDOW_SECONDS", "900"))
    PASSWORD_RESET_MAX_ATTEMPTS = int(os.getenv("PASSWORD_RESET_MAX_ATTEMPTS", "5"))
    PASSWORD_RESET_LOCK_MINUTES = int(os.getenv("PASSWORD_RESET_LOCK_MINUTES", "15"))

    # Official AMFI historical NAV lookup. There is no invented or simulated
    # fallback: a NAV is returned only when AMFI actually published one.
    AMFI_HISTORY_URL = os.getenv(
        "AMFI_HISTORY_URL", "https://www.amfiindia.com/api/nav-history").strip()
    AMFI_REQUEST_TIMEOUT_SECONDS = int(os.getenv("AMFI_REQUEST_TIMEOUT_SECONDS", "20"))
    # A valuation date that is not a business day uses the last published NAV
    # before it. Ten days covers long holiday closures and month boundaries.
    AMFI_MAX_LOOKBACK_DAYS = int(os.getenv("AMFI_MAX_LOOKBACK_DAYS", "10"))
