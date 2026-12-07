from flask import Blueprint, jsonify, render_template

from .api import api_admin_required
from .auth import admin_required

bp = Blueprint("admin", __name__)
# JSON route for php/admin.php, at the bottom of this file
api = Blueprint("admin_api", __name__, url_prefix="/api")


def load_counts():
    """Numbers for the admin dashboard."""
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
        return cur.fetchone()
    finally:
        cur.close()
        conn.close()


@bp.route("/admin")
@admin_required
def dashboard():
    return render_template("admin.html", counts=load_counts())


@api.route("/admin/summary")
@api_admin_required
def api_summary():
    return jsonify(counts=load_counts())
