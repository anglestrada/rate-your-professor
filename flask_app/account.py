from flask import Blueprint, render_template, session

from .auth import login_required

bp = Blueprint("account", __name__)


@bp.route("/account")
@login_required
def account():
    from .app import get_db

    user_id = session["user_id"]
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
                   p.first_name, p.last_name, co.subject, co.course_number,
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
                   rc.status AS review_status, p.first_name, p.last_name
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

    return render_template("account.html", user=user, reviews=reviews,
                           comments=comments, requests=requests)
