"""Official AMFI historical NAV lookup with an explicit unavailable state.

AMFI is the only source used here. A NAV is returned only when AMFI actually
published it for the requested date, or for the most recent earlier published
date when the requested date was not a business day. The real NAV date is always
returned. No price is guessed, carried forward silently or substituted.
"""
import datetime as dt
import json
import re
import urllib.parse
import urllib.request

from config import Config
from db import query

AMFI_HISTORY_URL = Config.AMFI_HISTORY_URL
REQUEST_TIMEOUT = Config.AMFI_REQUEST_TIMEOUT_SECONDS
MAX_BACKTRACK_DAYS = Config.AMFI_MAX_LOOKBACK_DAYS
_USER_AGENT = "InvestIQ/1.0 (official AMFI NAV lookup)"


class NavUnavailable(Exception):
    """Raised when no trustworthy official NAV can be found."""


def lookup_key(row):
    """Stable key for one distinct AMFI scheme/plan/option."""
    code = str(row.get("amfi_code") or row.get("amfiCode") or "").strip()
    if code:
        return f"code:{code}"
    name = _normalise(row.get("scheme_name") or row.get("schemeName") or row.get("company_name") or "")
    return f"name:{name[:220]}"


def _normalise(value):
    text = str(value or "").lower()
    text = text.replace("&", " and ")
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _tokens(value):
    words = _normalise(value).split()
    ignore = {"option", "plan", "fund", "the", "of", "a", "an", "mutual", "direct", "regular"}
    return set(word for word in words if word not in ignore and len(word) > 2)


def _wanted_code(row):
    """AMFI scheme code when the catalogue has one. It is the safest matcher."""
    for key in ("amfi_code", "scheme_code", "amfiCode", "symbol"):
        value = str(row.get(key) or "").strip()
        if value.isdigit():
            return value
    return None


def _score(row, nav_name, plan, option):
    scheme = _normalise(row.get("scheme_name") or row.get("schemeName") or
                        str(row.get("company_name") or "").split("|")[0])
    candidate = _normalise(nav_name)
    if not scheme or not candidate:
        return 0
    if candidate == _normalise(f"{scheme} {plan or ''} {option or ''}"):
        return 100
    expected = _normalise(f"{scheme} {row.get('scheme_plan') or ''} {row.get('scheme_option') or ''} {plan} {option}")
    if expected == candidate:
        return 100
    if scheme != candidate and scheme not in candidate and candidate not in scheme:
        return 0
    wanted = _tokens(row.get("scheme_plan")) | _tokens(row.get("scheme_option"))
    found = _tokens(plan) | _tokens(option)
    if wanted and not wanted.intersection(found):
        return 0
    return 70 if scheme in candidate else 55


def _best_match(row, payload, target_date=None):
    best = None
    best_score = 0
    ties = 0
    wanted_code = _wanted_code(row)
    code_matches = []
    for house in (payload.get("data") or []):
        for scheme in (house.get("schemes") or []):
            for nav in (scheme.get("navs") or []):
                amount = str(nav.get("hNAV_Amt") or "").strip()
                if not re.fullmatch(r"\d+(\.\d+)?", amount):
                    continue
                date_text = str(nav.get("hNAV_Date") or "")[:10]
                try:
                    nav_date = dt.date.fromisoformat(date_text)
                except ValueError:
                    continue
                if target_date and nav_date.isoformat() != str(target_date)[:10]:
                    continue
                result = {
                    "nav": float(amount),
                    "navDate": nav_date.isoformat(),
                    "navName": str(nav.get("NAV_Name") or "")[:255],
                    "plan": str(nav.get("Plan") or "")[:60] or None,
                    "option": str(nav.get("Option") or "")[:80] or None,
                    "sdId": str(nav.get("SD_ID") or "")[:40] or None,
                    "source": "AMFI",
                }
                # AMFI's scheme code identifies one exact plan/option. It beats
                # name scoring, whose Plan/Option labels can be inconsistent.
                if wanted_code and result["sdId"] == wanted_code:
                    code_matches.append(result)
                    continue
                score = _score(row, nav.get("NAV_Name") or scheme.get("schemeName"),
                               nav.get("Plan"), nav.get("Option"))
                if score > best_score:
                    best = result
                    best_score = score
                    ties = 1
                elif score and score == best_score:
                    ties += 1
    if wanted_code:
        if len(code_matches) > 1:
            raise NavUnavailable("AMFI published more than one NAV for this scheme code; no NAV was invented")
        if code_matches:
            return code_matches[0]
    if not best or best_score < 55:
        raise NavUnavailable("No matching scheme NAV was published by AMFI for this date")
    if ties > 1:
        raise NavUnavailable("AMFI published more than one matching plan/option; no NAV was invented")
    return best


def _fetch_date(row, target_date):
    key = lookup_key(row)
    cached = query("""SELECT nav, nav_date, nav_name, plan, `option`, sd_id, source
                      FROM nav_lookup_cache WHERE lookup_key=%s AND nav_date=%s""",
                   (key, target_date), fetchone=True)
    if cached:
        return {
            "nav": float(cached["nav"]),
            "navDate": str(cached["nav_date"])[:10],
            "navName": cached["nav_name"],
            "plan": cached["plan"],
            "option": cached["option"],
            "sdId": cached["sd_id"],
            "source": cached["source"],
            "fromCache": True,
        }
    params = urllib.parse.urlencode({
        "query_type": "all_for_date",
        "from_date": target_date,
    })
    request = urllib.request.Request(
        f"{AMFI_HISTORY_URL}?{params}",
        headers={"User-Agent": _USER_AGENT, "Accept": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT) as response:
            payload = json.load(response)
    except Exception as exc:
        raise NavUnavailable(f"AMFI could not be reached: {exc.__class__.__name__}") from exc
    result = _best_match(row, payload, target_date)
    if result["navDate"] != str(target_date)[:10]:
        raise NavUnavailable("AMFI did not publish a NAV for the requested date")
    query("""INSERT INTO nav_lookup_cache
             (lookup_key, nav_date, nav, nav_name, plan, `option`, sd_id, source)
             VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
             ON DUPLICATE KEY UPDATE nav=VALUES(nav), nav_name=VALUES(nav_name),
               plan=VALUES(plan), `option`=VALUES(`option`), sd_id=VALUES(sd_id)""",
          (key, result["navDate"], result["nav"], result["navName"],
           result["plan"], result["option"], result["sdId"], result["source"]),
          commit=True)
    result["fromCache"] = False
    return result


def _record_status(key, status, message, result=None):
    query("""INSERT INTO nav_update_status
             (lookup_key, last_success_at, last_attempt_at, last_nav_date, last_nav, source, status, message)
             VALUES (%s,%s,NOW(),%s,%s,%s,%s,%s)
             ON DUPLICATE KEY UPDATE
               last_success_at=IF(VALUES(status)='SUCCESS', NOW(), last_success_at),
               last_attempt_at=NOW(),
               last_nav_date=IF(VALUES(status)='SUCCESS', VALUES(last_nav_date), last_nav_date),
               last_nav=IF(VALUES(status)='SUCCESS', VALUES(last_nav), last_nav),
               source=IF(VALUES(status)='SUCCESS', VALUES(source), source),
               status=VALUES(status), message=VALUES(message)""",
          (key, dt.datetime.now() if status == "SUCCESS" else None,
           result["navDate"] if result else None, result["nav"] if result else None,
           result["source"] if result else None, status, str(message)[:300]),
          commit=True)


def lookup_historical_nav(row, target_date, allow_prior_date=True):
    """Return an official NAV for a valuation date, or raise NavUnavailable.

    Indian mutual-fund valuation rules use the last published NAV when the
    valuation date is not a business day. ``allow_prior_date`` keeps that
    explicit rule controllable; it is true for every user-facing SIP flow.
    """
    try:
        requested = dt.date.fromisoformat(str(target_date)[:10])
    except (TypeError, ValueError) as exc:
        raise NavUnavailable("NAV date must be YYYY-MM-DD") from exc
    today = dt.date.today()
    if requested > today:
        raise NavUnavailable("A future month cannot have a published NAV")
    key = lookup_key(row)
    last_error = None
    offsets = range(MAX_BACKTRACK_DAYS + 1) if allow_prior_date else range(1)
    for offset in offsets:
        candidate = requested - dt.timedelta(days=offset)
        try:
            result = _fetch_date(row, candidate.isoformat())
            actual = dt.date.fromisoformat(result["navDate"])
            if actual > requested or (requested - actual).days > MAX_BACKTRACK_DAYS:
                raise NavUnavailable("AMFI returned a NAV outside the allowed lookback window")
            result["requestedDate"] = requested.isoformat()
            result["applicableDate"] = result["navDate"]
            result["isExactDate"] = actual == requested
            result["message"] = (
                "Official AMFI NAV published for this date" if actual == requested else
                f"{requested.isoformat()} was not a business day; using the official AMFI "
                f"NAV published on {result['navDate']}"
            )
            result["lookupKey"] = key
            _record_status(key, "SUCCESS", result["message"], result)
            return result
        except NavUnavailable as exc:
            last_error = str(exc)
    _record_status(key, "UNAVAILABLE", last_error or "No official NAV found")
    raise NavUnavailable(last_error or "No official NAV was published for this date")


def update_status(lookup_key_value):
    row = query("""SELECT last_success_at, last_attempt_at, last_nav_date, last_nav,
                    source, status, message FROM nav_update_status WHERE lookup_key=%s""",
                (lookup_key_value,), fetchone=True)
    if not row:
        return {
            "lastSuccessfulUpdate": None,
            "lastAttemptAt": None,
            "lastNavDate": None,
            "source": None,
            "status": "NOT_UPDATED",
            "message": "No successful official NAV lookup has been recorded yet",
        }
    return {
        "lastSuccessfulUpdate": str(row["last_success_at"])[:19].replace("T", " ") if row["last_success_at"] else None,
        "lastAttemptAt": str(row["last_attempt_at"])[:19].replace("T", " ") if row["last_attempt_at"] else None,
        "lastNavDate": str(row["last_nav_date"])[:10] if row["last_nav_date"] else None,
        "lastNav": float(row["last_nav"]) if row["last_nav"] is not None else None,
        "source": row["source"],
        "status": row["status"],
        "message": row["message"],
    }
