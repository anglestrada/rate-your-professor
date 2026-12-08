import secrets

from flask import (Blueprint, abort, flash, jsonify, redirect, render_template,
                   request, session, url_for)

from .api import api_admin_required, json_body, json_rows
from .auth import admin_required

bp = Blueprint("users", __name__)
# JSON routes for php/admin_users.php, at the bottom of this file
api = Blueprint("users_api", __name__, url_prefix="/api")

STATUSES = ["active", "suspended", "banned"]


@bp.before_app_request
def sign_out_blocked_users():
    # kick out users who get banned while logged in
    if "user_id" not in session or request.endpoint in (None, "static"):
        return None
    from .app import get_db

    conn = get_db()
    cur = conn.cursor()
    try:
        cur.execute("SELECT user_status FROM users WHERE user_id = ?", (session["user_id"],))
        row = cur.fetchone()
    finally:
        cur.close()
        conn.close()
    if row is None or row[0] != "active":
        session.clear()
        flash("You've been signed out. This account is no longer active.")
        return redirect(url_for("auth.login"))
    return None


def find_users(q, status):
    """Users whose username or email contains q, optionally with one status."""
    from .app import get_db

    sql = ("SELECT user_id, username, email, class_year, user_type, user_status,"
           " created_at, last_login FROM users WHERE 1=1")
    params = []
    if q:
        sql += " AND (username LIKE ? OR email LIKE ?)"
        like = "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        params += [like, like]
    if status:
        sql += " AND user_status = ?"
        params.append(status)
    sql += " ORDER BY username"

    conn = get_db()
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute(sql, params)
        return cur.fetchall()
    finally:
        cur.close()
        conn.close()


def change_status(user_id, new_status, acting_user_id):
    """Set a user's status. Returns (message, ok); ok is None if the user doesn't exist.

    Shared by set_status() and the JSON API.
    """
    from .app import get_db

    if new_status not in STATUSES:
        return "Choose active, suspended or banned.", False
    if user_id == acting_user_id:
        return "You can't change your own account's status.", False

    conn = get_db()
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute("SELECT username, user_type FROM users WHERE user_id = ?", (user_id,))
        user = cur.fetchone()
        if user is None:
            return None, None
        if user["user_type"] == "admin":
            return "Admins can't change another admin's status.", False
        cur.execute("UPDATE users SET user_status = ? WHERE user_id = ?", (new_status, user_id))
        conn.commit()
    finally:
        cur.close()
        conn.close()
    return f"{user['username']} is now {new_status}.", True


@bp.route("/admin/users")
@admin_required
def admin_users():
    q = request.args.get("q", "").strip()
    status = request.args.get("status", "")
    if status not in STATUSES:
        status = ""

    users = find_users(q, status)
    csrf_token = session.setdefault("user_status_csrf_token", secrets.token_urlsafe(32))
    return render_template("admin_users.html", users=users, statuses=STATUSES,
                           q=q, status=status, csrf_token=csrf_token)


@bp.route("/admin/users/<int:user_id>/status", methods=["POST"])
@admin_required
def set_status(user_id):
    from .app import get_db

    expected_token = session.get("user_status_csrf_token", "")
    submitted_token = request.form.get("csrf_token", "")
    if not expected_token or not secrets.compare_digest(
        submitted_token.encode("utf-8"), expected_token.encode("utf-8"),
    ):
        abort(400, description="Your form expired. Please reload this page and try again.")

    new_status = request.form.get("user_status", "")
    back = redirect(url_for("users.admin_users",
                            q=request.form.get("q") or None,
                            status=request.form.get("filter") or None))
    message, ok = change_status(user_id, new_status, session["user_id"])
    if ok is None:
        abort(404)
    flash(message)
    return back


# ---------------------------------------------------------------------------
# Admin JSON API for php/admin_users.php
# ---------------------------------------------------------------------------

@api.route("/admin/users")
@api_admin_required
def api_admin_users():
    q = request.args.get("q", "").strip()
    status = request.args.get("status", "")
    if status not in STATUSES:
        status = ""
    return jsonify(users=json_rows(find_users(q, status)), statuses=STATUSES,
                   q=q, status=status, me=session["user_id"])


@api.route("/admin/users/<int:user_id>/status", methods=["POST"])
@api_admin_required
def api_set_status(user_id):
    data = json_body()
    if data is None:
        return jsonify(error="Send a JSON object."), 415
    if not 1 <= user_id <= 4294967295:
        return jsonify(error="That user doesn't exist."), 404
    new_status = data.get("user_status")
    message, ok = change_status(user_id, new_status if isinstance(new_status, str) else "",
                                session["user_id"])
    if ok is None:
        return jsonify(error="That user doesn't exist."), 404
    if not ok:
        return jsonify(error=message), 400
    return jsonify(message=message)
