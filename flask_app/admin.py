from flask import Blueprint, render_template

from .auth import admin_required

bp = Blueprint("admin", __name__)


@bp.route("/admin")
@admin_required
def dashboard():
    from .app import get_db

    conn = get_db()
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute(
            """
            SELECT
                (SELECT COUNT(*) FROM submission WHERE status = 'pending') AS requests,
                (SELECT COUNT(*) FROM report WHERE resolved_at IS NULL) AS reports,
                (SELECT COUNT(*) FROM users WHERE user_status = 'suspended') AS suspended,
                (SELECT COUNT(*) FROM users WHERE user_status = 'banned') AS banned,
                (SELECT COUNT(*) FROM users) AS users
            """
        )
        counts = cur.fetchone()
    finally:
        cur.close()
        conn.close()
    return render_template("admin.html", counts=counts)
