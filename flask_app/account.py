from flask import Blueprint, jsonify, render_template, session

from .api import api_login_required, json_rows
from .auth import login_required

bp = Blueprint("account", __name__)
# JSON route for php/account.php, at the bottom of this file
api = Blueprint("account_api", __name__, url_prefix="/api")


def load_account(user_id):
    """The user's details, reviews, comments and requests, newest first."""
    from .app import get_db

    conn = get_db()
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute(
            "SELECT username, email, class_year, created_at FROM users WHERE user_id = ?",
            (user_id,),
        )
        user = cur.fetchone()

        cur.execute(
            """
            SELECT r.review_id, r.rating, r.difficulty, c.body, c.created_at, c.status,
                   p.prof_id, p.first_name, p.last_name, co.subject, co.course_number,
                   t.season, t.term_year
            FROM content AS c
            JOIN review    AS r  ON r.review_id   = c.content_id
            JOIN teaching  AS tg ON tg.teaching_id = r.teaching_id
            JOIN professor AS p  ON p.prof_id     = tg.prof_id
            JOIN course    AS co ON co.course_id  = tg.course_id
            JOIN term      AS t  ON t.term_id     = tg.term_id
            WHERE c.user_id = ?
            ORDER BY c.created_at DESC, c.content_id DESC
            """,
            (user_id,),
        )
        reviews = cur.fetchall()

        cur.execute(
            """
            SELECT cm.review_id, c.body, c.created_at, c.status,
                   rc.status AS review_status, p.prof_id, p.first_name, p.last_name
            FROM content AS c
            JOIN comment   AS cm ON cm.comment_id = c.content_id
            JOIN content   AS rc ON rc.content_id = cm.review_id
            JOIN review    AS r  ON r.review_id   = cm.review_id
            JOIN teaching  AS tg ON tg.teaching_id = r.teaching_id
            JOIN professor AS p  ON p.prof_id     = tg.prof_id
            WHERE c.user_id = ?
            ORDER BY c.created_at DESC, c.content_id DESC
            """,
            (user_id,),
        )
        comments = cur.fetchall()

        cur.execute(
            """
            SELECT submission_type, submitted_prof_name, submitted_class_code,
                   status, reject_reason, created_at
            FROM submission
            WHERE user_id = ?
            ORDER BY created_at DESC, submission_id DESC
            """,
            (user_id,),
        )
        requests = cur.fetchall()
    finally:
        cur.close()
        conn.close()

    return {"user": user, "reviews": reviews, "comments": comments, "requests": requests}


@bp.route("/account")
@login_required
def account():
    return render_template("account.html", **load_account(session["user_id"]))


@api.route("/account")
@api_login_required
def api_account():
    account = load_account(session["user_id"])
    if account["user"] is None:
        return jsonify(error="Please log in first."), 401
    return jsonify(
        user=json_rows([account["user"]])[0],
        reviews=json_rows(account["reviews"]),
        comments=json_rows(account["comments"]),
        requests=json_rows(account["requests"]),
    )
