"""Investment goals CRUD - all changes persisted in the database."""
from datetime import datetime

from flask import Blueprint, request, jsonify
from auth import auth_required
from db import get_db, query

goal_bp = Blueprint("goals", __name__)
STATUSES = {"ACTIVE", "COMPLETED", "PAUSED"}


def _fmt(row):
    if not row:
        return row
    target = float(row["target_amount"])
    saved = float(row["current_amount"])
    row["targetAmount"] = target
    row["currentAmount"] = saved
    row["name"] = row["goal_name"]
    row["goalName"] = row["goal_name"]
    row["targetDate"] = row.get("target_date")
    row["remaining"] = round(max(0.0, target - saved), 2)
    row["progress"] = round(min(100.0, saved / target * 100), 2) if target else 0.0
    return row


def _parse(data, existing=None):
    name = (data.get("name") or data.get("goal_name") or "").strip()
    if not name:
        return None, "Goal name is required"
    try:
        target = float(data.get("targetAmount", data.get("target_amount", -1)))
        saved = float(data.get("currentAmount", data.get("current_amount", 0)) or 0)
    except (TypeError, ValueError):
        return None, "Amounts must be numbers"
    if target <= 0:
        return None, "Target amount must be positive"
    if saved < 0:
        return None, "Saved amount cannot be negative"
    status = (data.get("status") or (existing or {}).get("status") or "ACTIVE").upper()
    if status not in STATUSES:
        return None, "Invalid status"
    target_date = data.get("targetDate", data.get("target_date")) or None
    if target_date:
        try:
            target_date = datetime.strptime(str(target_date)[:10], "%Y-%m-%d").date().isoformat()
        except ValueError:
            return None, "Target date must be YYYY-MM-DD"
    return {
        "name": name[:150], "target": target, "saved": saved,
        "date": target_date, "description": (data.get("description") or None),
        "icon": (data.get("icon") or "🎯")[:20], "status": status,
    }, None


@goal_bp.route("", methods=["GET"])
@auth_required
def list_goals():
    rows = query(
        "SELECT * FROM investment_goal WHERE investor_id=%s ORDER BY "
        "CASE status WHEN 'ACTIVE' THEN 0 WHEN 'PAUSED' THEN 1 ELSE 2 END, goal_id DESC",
        (request.investor_id,))
    return jsonify({"goals": [_fmt(r) for r in rows or []]})


@goal_bp.route("", methods=["POST"])
@auth_required
def create_goal():
    values, error = _parse(request.get_json() or {})
    if error:
        return jsonify({"error": error}), 400
    conn = get_db()
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute("""INSERT INTO investment_goal
            (investor_id, goal_name, target_amount, current_amount, target_date, description, icon, status)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s)""",
            (request.investor_id, values["name"], values["target"], values["saved"],
             values["date"], values["description"], values["icon"], values["status"]))
        conn.commit()
        cur.execute("SELECT * FROM investment_goal WHERE goal_id=%s", (cur.lastrowid,))
        return jsonify({"goal": _fmt(cur.fetchone()), "message": "Goal saved"}), 201
    except Exception as exc:
        conn.rollback()
        return jsonify({"error": str(exc)}), 400
    finally:
        cur.close(); conn.close()


@goal_bp.route("/<int:goal_id>", methods=["PUT"])
@auth_required
def update_goal(goal_id):
    conn = get_db()
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute("SELECT * FROM investment_goal WHERE goal_id=%s AND investor_id=%s",
                    (goal_id, request.investor_id))
        existing = cur.fetchone()
        if not existing:
            return jsonify({"error": "Goal not found"}), 404
        values, error = _parse(request.get_json() or {}, existing)
        if error:
            return jsonify({"error": error}), 400
        cur.execute("""UPDATE investment_goal SET goal_name=%s, target_amount=%s, current_amount=%s,
                       target_date=%s, description=%s, icon=%s, status=%s
                       WHERE goal_id=%s AND investor_id=%s""",
                    (values["name"], values["target"], values["saved"], values["date"],
                     values["description"], values["icon"], values["status"], goal_id, request.investor_id))
        conn.commit()
        cur.execute("SELECT * FROM investment_goal WHERE goal_id=%s", (goal_id,))
        return jsonify({"goal": _fmt(cur.fetchone()), "message": "Goal updated"})
    except Exception as exc:
        conn.rollback()
        return jsonify({"error": str(exc)}), 400
    finally:
        cur.close(); conn.close()


@goal_bp.route("/<int:goal_id>/saved", methods=["PUT"])
@auth_required
def update_saved_amount(goal_id):
    """Set the manually tracked amount saved for a goal."""
    data = request.get_json() or {}
    try:
        saved = float(data.get("currentAmount", data.get("amount", -1)))
    except (TypeError, ValueError):
        return jsonify({"error": "Amount must be a number"}), 400
    if saved < 0:
        return jsonify({"error": "Saved amount cannot be negative"}), 400
    existing = query("SELECT goal_id FROM investment_goal WHERE goal_id=%s AND investor_id=%s",
                     (goal_id, request.investor_id), fetchone=True)
    if not existing:
        return jsonify({"error": "Goal not found"}), 404
    query("UPDATE investment_goal SET current_amount=%s WHERE goal_id=%s AND investor_id=%s",
          (saved, goal_id, request.investor_id), commit=True)
    return jsonify({"goal": _fmt(query("SELECT * FROM investment_goal WHERE goal_id=%s",
                                       (goal_id,), fetchone=True)), "message": "Saved amount updated"})


@goal_bp.route("/<int:goal_id>", methods=["DELETE"])
@auth_required
def delete_goal(goal_id):
    conn = get_db()
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute("DELETE FROM investment_goal WHERE goal_id=%s AND investor_id=%s",
                    (goal_id, request.investor_id))
        if cur.rowcount == 0:
            return jsonify({"error": "Goal not found"}), 404
        conn.commit()
        return jsonify({"deleted": True, "message": "Goal deleted"})
    except Exception as exc:
        conn.rollback()
        return jsonify({"error": str(exc)}), 400
    finally:
        cur.close(); conn.close()
