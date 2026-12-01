"""Administrator-only platform APIs.

Every route is protected by ``auth_required`` followed by ``admin_required``.
The role is re-read from the database on each request, so tokens alone cannot
preserve administrator access after a demotion. Responses deliberately exclude
password, OTP and token-version fields.
"""
from datetime import date, datetime

from flask import Blueprint, jsonify, request

from auth import admin_required, auth_required
from db import get_db, query


def log_admin_action(admin_id, action, target_type=None, target_id=None, details=None):
    try:
        query("""INSERT INTO admin_audit_log (admin_id, action, target_type, target_id, details)
                 VALUES (%s,%s,%s,%s,%s)""",
              (admin_id, action, target_type, target_id, details), commit=True)
    except Exception:
        pass


admin_bp = Blueprint("admin", __name__)

SAFE_USER_FIELDS = """i.investor_id, i.name, i.username, i.email, i.risk_profile,
                     i.registration_date, i.account_status, i.email_verified,
                     i.last_login_at, i.password_changed_at, i.deleted_at,
                     i.created_at"""


def _count(sql, params=()):
    row = query(sql, tuple(params), fetchone=True) or {}
    return int(row.get("n") or 0)


def _bounded_int(value, default, low, high):
    try:
        return max(low, min(high, int(value)))
    except (TypeError, ValueError):
        return default


@admin_bp.route("/stats", methods=["GET"])
@auth_required
@admin_required
def stats():
    """Platform statistics derived only from current database records."""
    data = {
        "totalUsers": _count("SELECT COUNT(*) AS n FROM investor WHERE role='INVESTOR'"),
        "activeUsers": _count("""SELECT COUNT(*) AS n FROM investor
                                 WHERE role='INVESTOR' AND account_status='ACTIVE'"""),
        "totalTransactions": _count("""SELECT COUNT(*) AS n FROM transaction t
                                       JOIN portfolio p ON p.portfolio_id=t.portfolio_id
                                       JOIN investor i ON i.investor_id=p.investor_id
                                       WHERE i.role='INVESTOR'"""),
        "totalStockHoldings": _count("""SELECT COUNT(*) AS n FROM holding h
                                        JOIN portfolio p ON p.portfolio_id=h.portfolio_id
                                        JOIN investor i ON i.investor_id=p.investor_id
                                        JOIN stock s ON s.stock_id=h.stock_id
                                        WHERE i.role='INVESTOR' AND s.asset_category<>'Mutual Fund'"""),
        "totalMutualFundInvestments": _count("""SELECT COUNT(*) AS n FROM holding h
                                                JOIN portfolio p ON p.portfolio_id=h.portfolio_id
                                                JOIN investor i ON i.investor_id=p.investor_id
                                                JOIN stock s ON s.stock_id=h.stock_id
                                                WHERE i.role='INVESTOR' AND s.asset_category='Mutual Fund'"""),
        "totalSips": _count("""SELECT COUNT(*) AS n FROM sip s
                               JOIN investor i ON i.investor_id=s.investor_id
                               WHERE i.role='INVESTOR'"""),
        "newUsersThisMonth": _count("""SELECT COUNT(*) AS n FROM investor
                                       WHERE role='INVESTOR'
                                         AND YEAR(registration_date)=YEAR(CURDATE())
                                         AND MONTH(registration_date)=MONTH(CURDATE())"""),
    }
    data["recentRegistrations"] = query("""SELECT investor_id, name, email, registration_date,
                                           account_status, last_login_at
                                           FROM investor WHERE role='INVESTOR'
                                           ORDER BY registration_date DESC, created_at DESC
                                           LIMIT 5""") or []

    month_counts = {}
    for row in query("""SELECT DATE_FORMAT(registration_date, '%Y-%m') AS ym, COUNT(*) AS n
                        FROM investor
                        WHERE role='INVESTOR'
                          AND registration_date >= DATE_SUB(DATE_FORMAT(CURDATE(), '%Y-%m-01'), INTERVAL 5 MONTH)
                        GROUP BY ym"""):
        month_counts[str(row["ym"])] = int(row["n"] or 0)

    today = date.today()
    trend = []
    for back in range(5, -1, -1):
        index = today.year * 12 + today.month - 1 - back
        year, month = divmod(index, 12)
        month += 1
        key = f"{year:04d}-{month:02d}"
        trend.append({"month": key, "label": date(year, month, 1).strftime("%b %Y"),
                      "count": month_counts.get(key, 0)})
    data["registrationTrend"] = trend

    breakdown = []
    for row in query("""SELECT account_status, COUNT(*) AS n FROM investor
                        WHERE role='INVESTOR' GROUP BY account_status"""):
        status = str(row.get("account_status") or "ACTIVE").title()
        breakdown.append({"status": status, "count": int(row["n"] or 0)})
    data["accountStatusBreakdown"] = breakdown
    return jsonify(data)


@admin_bp.route("/users", methods=["GET"])
@auth_required
@admin_required
def users():
    page = _bounded_int(request.args.get("page"), 1, 1, 100000)
    page_size = _bounded_int(request.args.get("pageSize"), 20, 1, 100)
    search = str(request.args.get("search") or "").strip()[:120]
    status = str(request.args.get("status") or "").strip().upper()

    clauses = ["i.role='INVESTOR'"]
    params = []
    if search:
        pattern = f"%{search.lower()}%"
        clauses.append("""(LOWER(i.name) LIKE %s OR LOWER(i.email) LIKE %s
                           OR LOWER(i.username) LIKE %s)""")
        params.extend([pattern, pattern, pattern])
    if status in ("ACTIVE", "DEACTIVATED"):
        clauses.append("UPPER(i.account_status)=%s")
        params.append(status)
    where = " AND ".join(clauses)

    total = _count(f"SELECT COUNT(*) AS n FROM investor i WHERE {where}", params)
    rows = query(f"""SELECT {SAFE_USER_FIELDS} FROM investor i
                     WHERE {where}
                     ORDER BY i.registration_date DESC, i.investor_id DESC
                     LIMIT %s OFFSET %s""",
                 tuple(params) + (page_size, (page - 1) * page_size)) or []
    return jsonify({"users": rows, "total": total, "page": page, "pageSize": page_size})


@admin_bp.route("/users/<int:investor_id>", methods=["GET"])
@auth_required
@admin_required
def user_detail(investor_id):
    user = query(f"""SELECT {SAFE_USER_FIELDS} FROM investor i
                     WHERE i.investor_id=%s AND i.role='INVESTOR'""",
                 (investor_id,), fetchone=True)
    if not user:
        return jsonify({"error": "User not found"}), 404

    activity = {
        "portfolios": _count("SELECT COUNT(*) AS n FROM portfolio WHERE investor_id=%s", (investor_id,)),
        "holdings": _count("""SELECT COUNT(*) AS n FROM holding h
                              JOIN portfolio p ON p.portfolio_id=h.portfolio_id
                              WHERE p.investor_id=%s""", (investor_id,)),
        "transactions": _count("""SELECT COUNT(*) AS n FROM transaction t
                                  JOIN portfolio p ON p.portfolio_id=t.portfolio_id
                                  WHERE p.investor_id=%s""", (investor_id,)),
        "sips": _count("SELECT COUNT(*) AS n FROM sip WHERE investor_id=%s", (investor_id,)),
        "dividends": _count("""SELECT COUNT(*) AS n FROM dividend d
                               JOIN portfolio p ON p.portfolio_id=d.portfolio_id
                               WHERE p.investor_id=%s""", (investor_id,)),
        "goals": _count("SELECT COUNT(*) AS n FROM investment_goal WHERE investor_id=%s", (investor_id,)),
        "watchlist": _count("SELECT COUNT(*) AS n FROM watchlist WHERE investor_id=%s", (investor_id,)),
    }
    return jsonify({"user": user, "activity": activity})


@admin_bp.route("/users/<int:investor_id>/status", methods=["POST"])
@auth_required
@admin_required
def set_user_status(investor_id):
    data = request.get_json() or {}
    status = str(data.get("accountStatus", data.get("status")) or "").strip().upper()
    if status not in ("ACTIVE", "DEACTIVATED"):
        return jsonify({"error": "Status must be ACTIVE or DEACTIVATED"}), 400
    if investor_id == request.investor_id:
        return jsonify({"error": "Administrators cannot change their own account status"}), 400

    target = query("""SELECT account_status FROM investor
                      WHERE investor_id=%s AND role='INVESTOR'""",
                   (investor_id,), fetchone=True)
    if not target:
        return jsonify({"error": "User not found"}), 404

    if status == "DEACTIVATED":
        query("""UPDATE investor SET account_status='DEACTIVATED',
                 deleted_at=COALESCE(deleted_at, NOW()), token_version=token_version+1
                 WHERE investor_id=%s""", (investor_id,), commit=True)
        message = "Account deactivated. Existing sessions were signed out; financial history is retained."
    else:
        query("""UPDATE investor SET account_status='ACTIVE', deleted_at=NULL,
                 token_version=token_version+1
                 WHERE investor_id=%s""", (investor_id,), commit=True)
        message = "Account reactivated. Existing sessions were signed out; please sign in again."

    log_admin_action(request.investor_id, "USER_STATUS_CHANGE", "investor", investor_id,
                     f"{target['account_status']} -> {status}")

    return jsonify({"success": True, "investorId": investor_id,
                    "accountStatus": status, "message": message})


# ---------- Audit logs ----------
@admin_bp.route("/audit-logs", methods=["GET"])
@auth_required
@admin_required
def audit_logs():
    page = _bounded_int(request.args.get("page"), 1, 1, 100000)
    page_size = _bounded_int(request.args.get("pageSize"), 25, 1, 100)
    rows = query("""SELECT a.audit_id, a.admin_id, i.name AS admin_name, i.email AS admin_email,
                           a.action, a.target_type, a.target_id, a.details, a.created_at
                    FROM admin_audit_log a
                    LEFT JOIN investor i ON i.investor_id=a.admin_id
                    ORDER BY a.created_at DESC, a.audit_id DESC
                    LIMIT %s OFFSET %s""",
                (page_size, (page - 1) * page_size)) or []
    total = _count("SELECT COUNT(*) AS n FROM admin_audit_log")
    return jsonify({"logs": rows, "total": total, "page": page, "pageSize": page_size})


# ---------- Announcements / notifications ----------
@admin_bp.route("/announcements", methods=["GET"])
@auth_required
@admin_required
def list_announcements():
    rows = query("""SELECT a.*, i.name AS admin_name
                    FROM admin_announcement a
                    LEFT JOIN investor i ON i.investor_id=a.admin_id
                    ORDER BY a.created_at DESC LIMIT 100""") or []
    return jsonify({"announcements": rows})


@admin_bp.route("/announcements", methods=["POST"])
@auth_required
@admin_required
def create_announcement():
    data = request.get_json() or {}
    title = str(data.get("title") or "").strip()[:160]
    message = str(data.get("message") or "").strip()[:2000]
    audience = str(data.get("audience") or "ALL").strip().upper()
    if not title or not message:
        return jsonify({"error": "Title and message are required"}), 400
    if audience not in ("ALL", "ACTIVE"):
        return jsonify({"error": "Audience must be ALL or ACTIVE"}), 400
    expires = data.get("expiresAt") or data.get("expires_at")
    expires_val = None
    if expires:
        try:
            expires_val = datetime.strptime(str(expires)[:10], "%Y-%m-%d").date().isoformat()
        except ValueError:
            return jsonify({"error": "expiresAt must be YYYY-MM-DD"}), 400
    conn = get_db()
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute("""INSERT INTO admin_announcement (admin_id, title, message, audience, expires_at)
                       VALUES (%s,%s,%s,%s,%s)""",
                    (request.investor_id, title, message, audience, expires_val))
        aid = cur.lastrowid
        # fan out to users
        if audience == "ACTIVE":
            users = query("SELECT investor_id FROM investor WHERE role='INVESTOR' AND account_status='ACTIVE'")
        else:
            users = query("SELECT investor_id FROM investor WHERE role='INVESTOR'")
        for u in (users or []):
            cur.execute("""INSERT INTO user_notification (investor_id, announcement_id, title, message)
                           VALUES (%s,%s,%s,%s)""",
                        (u["investor_id"], aid, title, message))
        conn.commit()
    except Exception as e:
        conn.rollback()
        return jsonify({"error": str(e)}), 400
    finally:
        cur.close()
        conn.close()
    log_admin_action(request.investor_id, "ANNOUNCEMENT_CREATE", "announcement", aid,
                     f"audience={audience}, recipients={len(users or [])}")
    return jsonify({"success": True, "announcementId": aid,
                    "recipients": len(users or []), "message": "Announcement created"}), 201


@admin_bp.route("/announcements/<int:announcement_id>", methods=["DELETE"])
@auth_required
@admin_required
def delete_announcement(announcement_id):
    existing = query("SELECT announcement_id FROM admin_announcement WHERE announcement_id=%s",
                    (announcement_id,), fetchone=True)
    if not existing:
        return jsonify({"error": "Announcement not found"}), 404
    query("DELETE FROM admin_announcement WHERE announcement_id=%s", (announcement_id,), commit=True)
    query("DELETE FROM user_notification WHERE announcement_id=%s", (announcement_id,), commit=True)
    log_admin_action(request.investor_id, "ANNOUNCEMENT_DELETE", "announcement", announcement_id, None)
    return jsonify({"deleted": True})


# ---------- Market data management (catalogue metadata only) ----------
@admin_bp.route("/companies", methods=["GET"])
@auth_required
@admin_required
def admin_companies():
    search = str(request.args.get("search") or "").strip()[:120]
    page = _bounded_int(request.args.get("page"), 1, 1, 100000)
    page_size = _bounded_int(request.args.get("pageSize"), 25, 1, 100)
    clauses = ["1=1"]
    params = []
    if search:
        clauses.append("(c.company_name LIKE %s OR c.sector LIKE %s OR c.industry LIKE %s)")
        like = f"%{search}%"
        params.extend([like, like, like])
    where = " AND ".join(clauses)
    total = _count(f"SELECT COUNT(*) AS n FROM company c WHERE {where}", params)
    rows = query(f"""SELECT c.* FROM company c WHERE {where}
                     ORDER BY c.company_name LIMIT %s OFFSET %s""",
                tuple(params) + (page_size, (page - 1) * page_size)) or []
    return jsonify({"companies": rows, "total": total, "page": page, "pageSize": page_size})


@admin_bp.route("/companies", methods=["POST"])
@auth_required
@admin_required
def admin_create_company():
    data = request.get_json() or {}
    name = str(data.get("company_name") or "").strip()[:120]
    if not name:
        return jsonify({"error": "company_name is required"}), 400
    sector = str(data.get("sector") or "").strip()[:100] or None
    industry = str(data.get("industry") or "").strip()[:120] or None
    existing = query("SELECT company_id FROM company WHERE company_name=%s", (name,), fetchone=True)
    if existing:
        return jsonify({"error": "Company already exists"}), 409
    query("INSERT INTO company (company_name, sector, industry) VALUES (%s,%s,%s)",
          (name, sector, industry), commit=True)
    cid = query("SELECT company_id FROM company WHERE company_name=%s", (name,), fetchone=True)["company_id"]
    log_admin_action(request.investor_id, "COMPANY_CREATE", "company", cid, name)
    return jsonify({"success": True, "companyId": cid}), 201


@admin_bp.route("/companies/<int:company_id>", methods=["PUT"])
@auth_required
@admin_required
def admin_update_company(company_id):
    existing = query("SELECT company_id FROM company WHERE company_id=%s", (company_id,), fetchone=True)
    if not existing:
        return jsonify({"error": "Company not found"}), 404
    data = request.get_json() or {}
    fields = []
    params = []
    if "sector" in data:
        fields.append("sector=%s"); params.append(str(data.get("sector") or "").strip()[:100] or None)
    if "industry" in data:
        fields.append("industry=%s"); params.append(str(data.get("industry") or "").strip()[:120] or None)
    if "company_name" in data:
        nm = str(data.get("company_name") or "").strip()[:120]
        if nm:
            fields.append("company_name=%s"); params.append(nm)
    if not fields:
        return jsonify({"error": "No fields to update"}), 400
    params.append(company_id)
    query(f"UPDATE company SET {', '.join(fields)} WHERE company_id=%s", tuple(params), commit=True)
    log_admin_action(request.investor_id, "COMPANY_UPDATE", "company", company_id, ", ".join(fields))
    return jsonify({"success": True})


@admin_bp.route("/stocks/<int:stock_id>/reference", methods=["PUT"])
@auth_required
@admin_required
def admin_update_stock_reference(stock_id):
    row = query("SELECT stock_id FROM stock WHERE stock_id=%s", (stock_id,), fetchone=True)
    if not row:
        return jsonify({"error": "Stock not found"}), 404
    data = request.get_json() or {}
    fields = []
    params = []
    if "reference_nav" in data:
        try:
            val = data.get("reference_nav")
            val = float(val) if val not in (None, "") else None
            if val is not None and val <= 0:
                return jsonify({"error": "reference_nav must be positive"}), 400
        except (TypeError, ValueError):
            return jsonify({"error": "reference_nav must be a number"}), 400
        fields.append("reference_nav=%s"); params.append(val)
    if "reference_nav_date" in data:
        rd = data.get("reference_nav_date")
        if rd in (None, ""):
            fields.append("reference_nav_date=%s"); params.append(None)
        else:
            try:
                datetime.strptime(str(rd)[:10], "%Y-%m-%d")
            except ValueError:
                return jsonify({"error": "reference_nav_date must be YYYY-MM-DD"}), 400
            fields.append("reference_nav_date=%s"); params.append(str(rd)[:10])
    if "reference_source" in data:
        fields.append("reference_source=%s"); params.append(str(data.get("reference_source") or "").strip()[:60] or None)
    if "sector" in data:
        # sector lives on company; update via company_id join not here; store not applicable
        pass
    if "is_investable" in data:
        fields.append("is_investable=%s"); params.append(1 if data.get("is_investable") else 0)
    if not fields:
        return jsonify({"error": "No fields to update"}), 400
    params.append(stock_id)
    query(f"UPDATE stock SET {', '.join(fields)} WHERE stock_id=%s", tuple(params), commit=True)
    log_admin_action(request.investor_id, "STOCK_REFERENCE_UPDATE", "stock", stock_id, ", ".join(fields))
    return jsonify({"success": True})


@admin_bp.route("/export/stats", methods=["GET"])
@auth_required
@admin_required
def admin_export_stats():
    from flask import Response
    import io, csv
    # gather minimal platform stats
    rows = [
        ["Metric", "Value"],
        ["Total users", _count("SELECT COUNT(*) AS n FROM investor WHERE role='INVESTOR'")],
        ["Active users", _count("SELECT COUNT(*) AS n FROM investor WHERE role='INVESTOR' AND account_status='ACTIVE'")],
        ["Total transactions", _count("SELECT COUNT(*) AS n FROM transaction")],
        ["Total holdings", _count("SELECT COUNT(*) AS n FROM holding")],
        ["Total SIPs", _count("SELECT COUNT(*) AS n FROM sip")],
        ["Total dividends", _count("SELECT COUNT(*) AS n FROM dividend")],
        ["Total goals", _count("SELECT COUNT(*) AS n FROM investment_goal")],
        ["Total stocks", _count("SELECT COUNT(*) AS n FROM stock")],
        ["Total companies", _count("SELECT COUNT(*) AS n FROM company")],
    ]
    buf = io.StringIO(newline="")
    w = csv.writer(buf)
    for r in rows:
        w.writerow(r)
    resp = Response(buf.getvalue(), mimetype="text/csv; charset=utf-8")
    resp.headers["Content-Disposition"] = 'attachment; filename="investiq-platform-stats.csv"'
    return resp
