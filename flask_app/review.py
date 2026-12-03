import os

from flask import Blueprint, abort, render_template, request, session

from .auth import login_required

bp = Blueprint("reviews", __name__)

GRADE_OPTIONS = (
    "A+", "A", "A-", "B+", "B", "B-", "C+", "C", "C-",
    "D+", "D", "D-", "F", "CR", "NC", "W", "IP",
)


def logged_in():
    return "user_id" in session


@bp.route("/review/new", methods=["GET", "POST"])
@login_required
def new_review():
    from .app import get_db

    db = get_db()
    cur = db.cursor(dictionary=True)
    try:
        cur.execute(
            """
            SELECT teaching.teaching_id, p.first_name, p.last_name,
                   c.subject, c.course_number, c.title AS course_title,
                   t.season, t.term_year
            FROM teaching
            JOIN professor AS p ON p.prof_id = teaching.prof_id
            JOIN course AS c ON c.course_id = teaching.course_id
            JOIN term AS t ON t.term_id = teaching.term_id
            ORDER BY p.last_name, p.first_name, c.subject, c.course_number,
                     t.term_year DESC, t.season
            """
        )
        teaching_options = cur.fetchall()
        cur.execute("SELECT tag_id, label FROM tag ORDER BY label")
        tags = cur.fetchall()
    finally:
        cur.close()
        db.close()

    # Validation and transaction handling will be added in the next steps.
    # Until then, even a direct POST must not claim that a review was saved.
    status = 501 if request.method == "POST" else 200
    return render_template(
        "new_review.html",
        teaching_options=teaching_options,
        tags=tags,
        grades=GRADE_OPTIONS,
    ), status


@bp.route("/review/<int:review_id>")
def review_page(review_id):
    # Import when handling a request to avoid a circular import at startup.
    from .app import get_db

    db = get_db()
    cur = db.cursor(dictionary=True)
    try:
        cur.execute(
            """
            SELECT r.review_id, r.rating, r.difficulty,
                   content.body, content.created_at, u.username,
                   p.prof_id, p.first_name, p.last_name,
                   c.subject, c.course_number, c.title AS course_title,
                   t.season, t.term_year,
                   (SELECT COALESCE(SUM(v.value), 0)
                    FROM vote AS v
                    WHERE v.content_id = r.review_id) AS score
            FROM review AS r
            JOIN content ON content.content_id = r.review_id
            JOIN users AS u ON u.user_id = content.user_id
            JOIN teaching ON teaching.teaching_id = r.teaching_id
            JOIN professor AS p ON p.prof_id = teaching.prof_id
            JOIN course AS c ON c.course_id = teaching.course_id
            JOIN term AS t ON t.term_id = teaching.term_id
            WHERE r.review_id = ? AND content.status = 'visible'
            """,
            (review_id,),
        )
        review = cur.fetchone()

        if review is None:          # missing, hidden, or removed
            abort(404)

        cur.execute(
            """
            SELECT t.label
            FROM tag AS t
            JOIN review_tag AS rt ON rt.tag_id = t.tag_id
            WHERE rt.review_id = ?
            ORDER BY t.label
            """,
            (review_id,),
        )
        tags = [row["label"] for row in cur.fetchall()]
        cur.execute(
            """
            SELECT c.comment_id, content.body, content.created_at, u.username
            FROM comment AS c
            JOIN content ON content.content_id = c.comment_id
            JOIN users AS u ON u.user_id = content.user_id
            WHERE c.review_id = ? AND content.status = 'visible'
            ORDER BY content.created_at, c.comment_id
            """,
            (review_id,),
        )
        comments = cur.fetchall()
    finally:
        cur.close()
        db.close()
    return render_template(
        "review.html",
        review=review,
        tags=tags,
        comments=comments,
        logged_in=logged_in(),
        php_url=os.getenv("PHP_URL", "").rstrip("/"),
    )
