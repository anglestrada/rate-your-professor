import csv
import io
from datetime import date

from flask import Blueprint, Response, abort, jsonify, render_template

from .api import api_admin_required, json_rows
from .auth import admin_required

bp = Blueprint("admin", __name__)
# JSON routes for php/admin.php, php/admin_statistics.php and php/admin_activity.php
api = Blueprint("admin_api", __name__, url_prefix="/api")

REPORTS = {
    "departments": {
        "title": "Ratings by department",
        "headers": ["Code", "Department", "Professors", "Reviews",
                    "Avg rating", "Avg difficulty", "Would retake %"],
        "sql": """
            SELECT code, dept_name, professors, num_reviews,
                   avg_rating, avg_difficulty, pct_would_retake
            FROM v_department_rating
            ORDER BY avg_rating DESC, code
        """,
    },
    "professors": {
        "title": "Ratings by professor",
        "headers": ["Professor", "Dept", "Reviews", "Avg rating",
                    "Avg difficulty", "Would retake %", "Score"],
        "sql": """
            SELECT s.professor, s.dept, s.num_reviews, s.avg_rating,
                   s.avg_difficulty, s.pct_would_retake,
                   IF(s.num_reviews = 0, NULL, v.score)
            FROM professor_rating_summary AS s
            JOIN v_professor_score AS v ON v.prof_id = s.prof_id
            ORDER BY v.score DESC, s.professor
        """,
    },
    "terms": {
        "title": "Reviews by term",
        "headers": ["Term", "Reviews", "Avg rating", "Avg difficulty", "Would retake %"],
        "sql": """
            SELECT term, COUNT(*), ROUND(AVG(rating), 2), ROUND(AVG(difficulty), 2),
                   ROUND(100 * AVG(would_retake), 0)
            FROM visible_review_detail
            GROUP BY term
            ORDER BY RIGHT(term, 4),
                     FIELD(SUBSTRING_INDEX(term, ' ', 1), 'Winter', 'Spring', 'Summer', 'Fall')
        """,
    },
    "years": {
        "title": "Review activity by year",
        "headers": ["Year", "Reviews", "Active reviewers",
                    "Reviews per reviewer", "Reviews per account"],
    },
}


def yearly_activity(cur):
    cur.execute(
        "SELECT DISTINCT YEAR(created_at) FROM content"
        " WHERE content_type = 'review' ORDER BY 1"
    )
    years = [row[0] for row in cur.fetchall()]
    rows = []
    for year in years:
        cur.callproc("sp_avg_reviews_per_user", (year,))
        rows.append(cur.fetchone())
        while cur.nextset():
            pass
    return rows


def run_report(cur, name):
    report = REPORTS[name]
    if name == "years":
        rows = yearly_activity(cur)
    else:
        cur.execute(report["sql"])
        rows = cur.fetchall()
    return {"name": name, "title": report["title"],
            "headers": report["headers"], "rows": rows}


def load_reports(names):
    from .app import get_db

    conn = get_db()
    cur = conn.cursor()
    try:
        return [run_report(cur, name) for name in names]
    finally:
        cur.close()
        conn.close()


def load_counts():
    from .app import get_db

    conn = get_db()
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute(
            """
            SELECT
                (SELECT COUNT(*) FROM submission WHERE status = 'pending') AS requests,
                (SELECT COALESCE(SUM(open_reports), 0) FROM open_report_queue) AS reports,
                (SELECT COUNT(*) FROM open_report_queue) AS reported,
                (SELECT COUNT(*) FROM users WHERE user_status = 'suspended') AS suspended,
                (SELECT COUNT(*) FROM users WHERE user_status = 'banned') AS banned,
                (SELECT COUNT(*) FROM users) AS users,
                (SELECT COUNT(*) FROM review_history) AS rating_changes,
                (SELECT COUNT(*) FROM deleted_content) AS deleted
            """
        )
        return cur.fetchone()
    finally:
        cur.close()
        conn.close()


def load_activity():
    from .app import get_db

    conn = get_db()
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute(
            """
            SELECT h.changed_at, h.review_id, h.old_rating, h.new_rating,
                   h.old_difficulty, h.new_difficulty, h.changed_by,
                   u.username, p.first_name, p.last_name, co.subject, co.course_number
            FROM review_history AS h
            LEFT JOIN review    AS r  ON r.review_id   = h.review_id
            LEFT JOIN content   AS c  ON c.content_id  = h.review_id
            LEFT JOIN users     AS u  ON u.user_id     = c.user_id
            LEFT JOIN teaching  AS t  ON t.teaching_id = r.teaching_id
            LEFT JOIN professor AS p  ON p.prof_id     = t.prof_id
            LEFT JOIN course    AS co ON co.course_id  = t.course_id
            ORDER BY h.changed_at DESC, h.history_id DESC
            LIMIT 100
            """
        )
        changes = cur.fetchall()
        cur.execute(
            """
            SELECT d.deleted_at, d.content_id, d.content_type, d.body, d.created_at,
                   d.status, d.deleted_by, u.username
            FROM deleted_content AS d
            LEFT JOIN users AS u ON u.user_id = d.user_id
            ORDER BY d.deleted_at DESC, d.content_id DESC
            LIMIT 100
            """
        )
        deleted = cur.fetchall()
    finally:
        cur.close()
        conn.close()
    return changes, deleted


@bp.route("/admin")
@admin_required
def dashboard():
    return render_template("admin.html", counts=load_counts())


@bp.route("/admin/statistics")
@admin_required
def statistics():
    return render_template("admin_statistics.html", reports=load_reports(REPORTS),
                           today=date.today())


@bp.route("/admin/statistics/<name>.csv")
@admin_required
def statistics_csv(name):
    if name not in REPORTS:
        abort(404)
    report = load_reports([name])[0]

    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(report["headers"])
    writer.writerows(report["rows"])
    filename = f"ryp-{name}-{date.today().isoformat()}.csv"
    return Response(
        out.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@bp.route("/admin/activity")
@admin_required
def activity():
    changes, deleted = load_activity()
    return render_template("admin_activity.html", changes=changes, deleted=deleted)


@api.route("/admin/summary")
@api_admin_required
def api_summary():
    return jsonify(counts=load_counts())


@api.route("/admin/statistics")
@api_admin_required
def api_statistics():
    return jsonify(reports=load_reports(REPORTS), today=date.today().isoformat())


@api.route("/admin/activity")
@api_admin_required
def api_activity():
    changes, deleted = load_activity()
    return jsonify(changes=json_rows(changes), deleted=json_rows(deleted))
