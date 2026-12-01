from flask import Flask, jsonify, request
from flask_cors import CORS
from werkzeug.exceptions import HTTPException
from werkzeug.middleware.proxy_fix import ProxyFix
import datetime
import decimal
import logging
from flask.json.provider import DefaultJSONProvider
from config import Config
from db import query
from routes.auth_routes import auth_bp
from routes.portfolio_routes import portfolio_bp
from routes.stock_routes import stock_bp
from routes.transaction_routes import transaction_bp
from routes.watchlist_routes import watchlist_bp
from routes.dividend_routes import dividend_bp
from routes.goal_routes import goal_bp
from routes.sip_routes import sip_bp
from routes.price_routes import price_bp
from routes.valuation_routes import valuation_bp
from routes.settings_routes import settings_bp
from routes.export_routes import export_bp
from routes.analytics_routes import analytics_bp
from routes.notification_routes import notification_bp
from routes.admin_routes import admin_bp

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

app = Flask(__name__)
app.config.from_object(Config)
if Config.SECRET_KEY == "dev-secret-change-me":
    app.logger.warning("SECRET_KEY is the development default; set a long random value in backend/.env")


class ISOJSONProvider(DefaultJSONProvider):
    """Serialise date/datetime as ISO strings instead of RFC 822 format."""
    @staticmethod
    def default(o):
        if isinstance(o, (datetime.datetime, datetime.date, datetime.time)):
            return o.isoformat()
        if isinstance(o, decimal.Decimal):
            return float(o)
        return DefaultJSONProvider.default(o)


app.json = ISOJSONProvider(app)

# Bearer tokens are sent explicitly, so credentialed CORS is not required.
# Empty entries are ignored to avoid accidental wildcard-like origins.
CORS_ORIGINS = [origin.strip() for origin in Config.CORS_ORIGINS.split(",") if origin.strip()]
if CORS_ORIGINS:
    CORS(app, resources={r"/api/*": {"origins": CORS_ORIGINS}})

if Config.TRUSTED_PROXY_COUNT > 0:
    count = Config.TRUSTED_PROXY_COUNT
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=count, x_proto=count,
                            x_host=count, x_port=count, x_prefix=count)


@app.after_request
def apply_security_headers(response):
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    if Config.FORCE_HTTPS or request.is_secure:
        response.headers.setdefault(
            "Strict-Transport-Security", f"max-age={Config.HSTS_MAX_AGE}; includeSubDomains")
    return response


@app.errorhandler(HTTPException)
def handle_http_error(error):
    """Return JSON for expected HTTP errors; the React client parses JSON."""
    return jsonify({"error": error.description or error.name}), error.code


@app.errorhandler(Exception)
def handle_unexpected_error(error):
    """Log details server-side, never expose stack traces or SQL to clients."""
    app.logger.exception("Unhandled API error")
    return jsonify({"error": "Internal server error"}), 500


app.register_blueprint(auth_bp, url_prefix="/api/auth")
app.register_blueprint(portfolio_bp, url_prefix="/api/portfolios")
app.register_blueprint(stock_bp, url_prefix="/api/stocks")
app.register_blueprint(transaction_bp, url_prefix="/api/transactions")
app.register_blueprint(watchlist_bp, url_prefix="/api/watchlist")
app.register_blueprint(dividend_bp, url_prefix="/api/dividends")
app.register_blueprint(goal_bp, url_prefix="/api/goals")
app.register_blueprint(sip_bp, url_prefix="/api/sips")
app.register_blueprint(price_bp, url_prefix="/api/prices")
app.register_blueprint(valuation_bp, url_prefix="/api/valuation")
app.register_blueprint(settings_bp, url_prefix="/api/settings")
app.register_blueprint(export_bp, url_prefix="/api/export")
app.register_blueprint(analytics_bp, url_prefix="/api/analytics")
app.register_blueprint(notification_bp, url_prefix="/api/notifications")
app.register_blueprint(admin_bp, url_prefix="/api/admin")

@app.route("/api/health")
def health():
    try:
        query("SELECT 1")
    except Exception:
        app.logger.exception("Database health check failed")
        return jsonify({"status": "degraded", "database": "unavailable"}), 503
    return jsonify({"status": "ok"})

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=Config.DEBUG)
