"""User preferences and notification settings.

All rows are scoped to the signed-in investor. Currency is intentionally limited
to INR: converting values without a licensed FX source would misrepresent the
portfolio. Preferences are applied in the frontend formatting layer; server-side
valuation payloads remain unchanged for Part 1/2 compatibility.
"""
import json

from flask import Blueprint, request, jsonify

from auth import auth_required
from db import query

settings_bp = Blueprint("settings", __name__)

THEMES = {"LIGHT", "DARK"}
DATE_FORMATS = {"YYYY-MM-DD", "DD/MM/YYYY", "MM/DD/YYYY", "DD MMM YYYY"}
DISPLAY_KEYS = ("compactTables", "highContrast", "reduceMotion")
NOTIFICATION_EVENTS = {
    "trade": "Trade confirmations",
    "price": "Price updates",
    "goal": "Goal updates",
    "sip": "SIP records",
    "security": "Security changes",
}


def _display_defaults():
    return {key: False for key in DISPLAY_KEYS}


def _safe_display(value):
    result = _display_defaults()
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except (TypeError, ValueError):
            value = {}
    if isinstance(value, dict):
        for key in DISPLAY_KEYS:
            if key in value:
                result[key] = bool(value[key])
    return result


def _default_preferences():
    return {
        "theme": "LIGHT",
        "currency": "INR",
        "dateFormat": "YYYY-MM-DD",
        "defaultPortfolioId": None,
        "display": _display_defaults(),
    }


def _preference_dto(row=None):
    base = _default_preferences()
    if not row:
        return base
    stored_theme = str(row.get("theme") or "").strip().upper()
    base.update({
        "theme": "DARK" if stored_theme == "DARK" else "LIGHT",
        "currency": row.get("currency") or base["currency"],
        "dateFormat": row.get("date_format") or base["dateFormat"],
        "defaultPortfolioId": row.get("default_portfolio_id"),
        "display": _safe_display(row.get("display_json")),
    })
    return base


@settings_bp.route("/preferences", methods=["GET"])
@auth_required
def get_preferences():
    row = query("SELECT * FROM investor_preference WHERE investor_id=%s",
                (request.investor_id,), fetchone=True)
    return jsonify(_preference_dto(row))


@settings_bp.route("/preferences", methods=["PUT"])
@auth_required
def save_preferences():
    data = request.get_json() or {}
    current = query("SELECT * FROM investor_preference WHERE investor_id=%s",
                    (request.investor_id,), fetchone=True)
    merged = _preference_dto(current)

    theme = str(data.get("theme", merged["theme"])).strip().upper()
    # Legacy clients may still send SYSTEM. Map it to LIGHT rather than letting
    # the operating system choose; no SYSTEM value is ever stored again.
    if theme == "SYSTEM":
        theme = "LIGHT"
    if theme not in THEMES:
        return jsonify({"error": "Theme must be Light or Dark"}), 400
    merged["theme"] = theme

    currency = str(data.get("currency", merged["currency"])).strip().upper()
    if currency != "INR":
        return jsonify({"error": "Only INR is supported. Other currencies need a verified FX source."}), 400
    merged["currency"] = currency

    date_format = str(data.get("dateFormat", merged["dateFormat"])).strip().upper()
    if date_format not in DATE_FORMATS:
        return jsonify({"error": "Unsupported date format"}), 400
    merged["dateFormat"] = date_format

    if "defaultPortfolioId" in data:
        raw_id = data.get("defaultPortfolioId")
        if raw_id in (None, "", 0, "0"):
            merged["defaultPortfolioId"] = None
        else:
            try:
                portfolio_id = int(raw_id)
            except (TypeError, ValueError):
                return jsonify({"error": "Choose a valid default portfolio"}), 400
            owned = query("SELECT portfolio_id FROM portfolio WHERE portfolio_id=%s AND investor_id=%s",
                          (portfolio_id, request.investor_id), fetchone=True)
            if not owned:
                return jsonify({"error": "Choose one of your own portfolios"}), 400
            merged["defaultPortfolioId"] = portfolio_id

    display = _display_defaults()
    if isinstance(data.get("display"), dict):
        display.update(_safe_display(data["display"]))
    elif current:
        display = _safe_display(current.get("display_json"))
    merged["display"] = display

    query("""INSERT INTO investor_preference
             (investor_id, theme, currency, date_format, default_portfolio_id, display_json)
             VALUES (%s,%s,%s,%s,%s,%s)
             ON DUPLICATE KEY UPDATE
                theme=VALUES(theme), currency=VALUES(currency), date_format=VALUES(date_format),
                default_portfolio_id=VALUES(default_portfolio_id), display_json=VALUES(display_json)""",
          (request.investor_id, merged["theme"], merged["currency"], merged["dateFormat"],
           merged["defaultPortfolioId"], json.dumps(merged["display"])), commit=True)
    return jsonify({**merged, "message": "Preferences saved"})


@settings_bp.route("/notifications", methods=["GET"])
@auth_required
def get_notifications():
    rows = query("""SELECT event_type, enabled FROM investor_notification_preference
                    WHERE investor_id=%s AND channel='IN_APP'""",
                 (request.investor_id,), fetchall=True) or []
    enabled = {row["event_type"]: bool(row["enabled"]) for row in rows}
    return jsonify({
        "channel": "IN_APP",
        "events": [{"type": key, "label": label, "enabled": enabled.get(key, True)}
                   for key, label in NOTIFICATION_EVENTS.items()],
        "delivery": {"email": False, "push": False, "sms": False},
        "note": "These options only control in-app confirmation messages. No push, SMS or notification email is sent.",
    })


@settings_bp.route("/notifications", methods=["PUT"])
@auth_required
def save_notifications():
    data = request.get_json() or {}
    incoming = data.get("events")
    if not isinstance(incoming, dict):
        return jsonify({"error": "Notification preferences must be provided as events"}), 400
    unknown = set(incoming) - set(NOTIFICATION_EVENTS)
    if unknown:
        return jsonify({"error": "Unknown notification category"}), 400

    current = query("""SELECT event_type, enabled FROM investor_notification_preference
                       WHERE investor_id=%s AND channel='IN_APP'""",
                    (request.investor_id,), fetchall=True) or []
    values = {row["event_type"]: bool(row["enabled"]) for row in current}
    values.update({key: bool(value) for key, value in incoming.items()})

    for event_type, enabled in values.items():
        query("""INSERT INTO investor_notification_preference
                 (investor_id, channel, event_type, enabled)
                 VALUES (%s,'IN_APP',%s,%s)
                 ON DUPLICATE KEY UPDATE enabled=VALUES(enabled)""",
              (request.investor_id, event_type, int(enabled)), commit=True)
    return get_notifications()


@settings_bp.route("/catalogue", methods=["GET"])
@auth_required
def catalogue_counts():
    """One authenticated call for the catalogue counts shown in Settings."""
    total = query("SELECT COUNT(*) AS n FROM stock", fetchone=True) or {"n": 0}
    mf = query("SELECT COUNT(*) AS n FROM stock WHERE asset_category=%s",
               ("Mutual Fund",), fetchone=True) or {"n": 0}
    index = query("SELECT COUNT(*) AS n FROM stock WHERE asset_category=%s",
                  ("Index",), fetchone=True) or {"n": 0}
    return jsonify({"total": int(total["n"]), "mutualFunds": int(mf["n"]), "indices": int(index["n"])})
