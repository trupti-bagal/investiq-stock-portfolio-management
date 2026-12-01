"""Customer-facing in-app notifications (announcements from admins)."""
from flask import Blueprint, jsonify, request

from auth import auth_required
from db import query

notification_bp = Blueprint("notifications", __name__)


@notification_bp.route("", methods=["GET"])
@auth_required
def list_notifications():
    rows = query("""SELECT notification_id, announcement_id, title, message, is_read, created_at
                    FROM user_notification WHERE investor_id=%s
                    ORDER BY created_at DESC LIMIT 50""", (request.investor_id,)) or []
    unread = query("""SELECT COUNT(*) AS n FROM user_notification
                     WHERE investor_id=%s AND is_read=0""", (request.investor_id,), fetchone=True) or {}
    return jsonify({"notifications": rows, "unread": int(unread.get("n") or 0)})


@notification_bp.route("/<int:notification_id>/read", methods=["POST"])
@auth_required
def mark_read(notification_id):
    existing = query("""SELECT notification_id FROM user_notification
                        WHERE notification_id=%s AND investor_id=%s""",
                    (notification_id, request.investor_id), fetchone=True)
    if not existing:
        return jsonify({"error": "Notification not found"}), 404
    query("""UPDATE user_notification SET is_read=1
             WHERE notification_id=%s AND investor_id=%s""",
          (notification_id, request.investor_id), commit=True)
    return jsonify({"success": True})


@notification_bp.route("/read-all", methods=["POST"])
@auth_required
def mark_all_read():
    query("""UPDATE user_notification SET is_read=1 WHERE investor_id=%s""",
          (request.investor_id,), commit=True)
    return jsonify({"success": True})