import secrets

from flask import (Blueprint, abort, flash, redirect, render_template, request,
                   session, url_for)

from .auth import admin_required

bp = Blueprint("users", __name__)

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


@bp.route("/admin/users")
@admin_required
def admin_users():
    from .app import get_db

    q = request.args.get("q", "").strip()
    status = request.args.get("status", "")
    if status not in STATUSES:
        status = ""

    sql = ("SELECT user_id, username, email, class_year, user_type, user_status,"
           " created_at, last_login FROM users WHERE 1=1")
    params = []
    if q:
        sql += " AND (username LIKE ? OR email LIKE ?)"
        params += [f"%{q}%", f"%{q}%"]
    if status:
        sql += " AND user_status = ?"
        params.append(status)
    sql += " ORDER BY username"

    conn = get_db()
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute(sql, params)
        users = cur.fetchall()
    finally:
        cur.close()
        conn.close()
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
    if new_status not in STATUSES:
        flash("Choose active, suspended or banned.")
        return back
    if user_id == session["user_id"]:
        flash("You can't change your own account's status.")
        return back

    conn = get_db()
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute("SELECT username, user_type FROM users WHERE user_id = ?", (user_id,))
        user = cur.fetchone()
        if user is None:
            abort(404)
        if user["user_type"] == "admin":
            flash("Admins can't change another admin's status.")
            return back
        cur.execute("UPDATE users SET user_status = ? WHERE user_id = ?", (new_status, user_id))
        conn.commit()
    finally:
        cur.close()
        conn.close()

    flash(f"{user['username']} is now {new_status}.")
    return back
