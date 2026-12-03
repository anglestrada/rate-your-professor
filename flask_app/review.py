import os
import secrets

import mariadb
from flask import (Blueprint, abort, current_app, flash, redirect,
                   render_template, request, session, url_for)

from .auth import login_required

bp = Blueprint("reviews", __name__)

GRADE_OPTIONS = (
    "A+", "A", "A-", "B+", "B", "B-", "C+", "C", "C-",
    "D+", "D", "D-", "F", "CR", "NC", "W", "IP",
)


def logged_in():
    return "user_id" in session


def validate_review(form, teaching_ids, tag_ids):
    """Return cleaned values and any form errors before inserting rows."""
    errors = []
    data = {
        "body": form.get("body", "").strip(),
        "grade": form.get("grade", "").strip() or None,
    }
    if not data["body"]:
        errors.append("Please write a review.")
    elif len(data["body"].encode("utf-8")) > 65535:
        errors.append("Your review is too long. Please shorten it.")

    for field in ("teaching_id", "rating", "difficulty"):
        try:
            data[field] = int(form.get(field, ""))
        except ValueError:
            data[field] = None

    if data["teaching_id"] not in teaching_ids:
        errors.append("Please choose a valid professor, course and term.")
    for field, label in (("rating", "Rating"), ("difficulty", "Difficulty")):
        if data[field] not in range(1, 6):
            errors.append(f"{label} must be a whole number from 1 to 5.")
    if data["grade"] is not None and data["grade"] not in GRADE_OPTIONS:
        errors.append("Please choose a valid grade or leave it unspecified.")

    for field, label in (("attendance", "Attendance"), ("textbook", "Textbook")):
        value = form.get(field, "")
        data[field] = {"": None, "0": 0, "1": 1}.get(value)
        if value not in ("", "0", "1"):
            errors.append(f"{label} must be Yes, No or Not specified.")
    retake = form.get("would_retake", "")
    data["would_retake"] = {"0": 0, "1": 1}.get(retake)
    if retake not in ("0", "1"):
        errors.append("Please choose whether you would take this professor again.")

    try:
        data["tag_ids"] = sorted({int(value) for value in form.getlist("tags")})
    except ValueError:
        data["tag_ids"] = []
        errors.append("Please choose tags from the available options.")
    if not set(data["tag_ids"]).issubset(tag_ids):
        errors.append("Please choose tags from the available options.")
    return data, errors


def save_review(db, cur, user_id, data):
    """Save the content, review and tags together, or roll them all back."""
    db.autocommit = False
    try:
        cur.execute(
            "INSERT INTO content (user_id, content_type, body) VALUES (?, 'review', ?)",
            (user_id, data["body"]),
        )
        review_id = cur.lastrowid
        cur.execute(
            """
            INSERT INTO review (review_id, teaching_id, rating, difficulty,
                                grade, attendance, textbook, would_retake)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (review_id, data["teaching_id"], data["rating"], data["difficulty"],
             data["grade"], data["attendance"], data["textbook"], data["would_retake"]),
        )
        for tag_id in data["tag_ids"]:
            cur.execute(
                "INSERT INTO review_tag (review_id, tag_id) VALUES (?, ?)",
                (review_id, tag_id),
            )
        db.commit()
        return review_id
    except Exception:
        db.rollback()
        raise


@bp.route("/review/new", methods=["GET", "POST"])
@login_required
def new_review():
    from .app import get_db

    csrf_token = session.get("review_csrf_token")
    if csrf_token is None:
        csrf_token = secrets.token_urlsafe(32)
        session["review_csrf_token"] = csrf_token
    errors = []
    status = 200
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

        if request.method == "POST":
            submitted_token = request.form.get("csrf_token", "")
            if not secrets.compare_digest(submitted_token.encode("utf-8"), csrf_token.encode("utf-8")):
                errors = ["Your form expired. Please reload this page and try again."]
                status = 400
            else:
                data, errors = validate_review(
                    request.form,
                    {option["teaching_id"] for option in teaching_options},
                    {tag["tag_id"] for tag in tags},
                )
                if errors:
                    status = 400
                else:
                    try:
                        review_id = save_review(db, cur, session["user_id"], data)
                    except mariadb.Error:
                        current_app.logger.exception("Failed to save a review")
                        errors = ["We couldn't save your review. Please try again."]
                        status = 500
                    else:
                        session.pop("review_csrf_token", None)
                        flash("Your review was posted.")
                        return redirect(
                            url_for("reviews.review_page", review_id=review_id), code=303,
                        )
    finally:
        cur.close()
        db.close()

    return render_template(
        "new_review.html",
        teaching_options=teaching_options,
        tags=tags,
        grades=GRADE_OPTIONS,
        errors=errors,
        form=request.form,
        selected_tags=request.form.getlist("tags"),
        csrf_token=csrf_token,
    ), status


@bp.route("/review/<int:review_id>")
def review_page(review_id):
    parent_id = parse_parent_comment_id(request.args.get("reply_to"))
    return render_review_page(review_id, parent_comment_id=parent_id)


def parse_parent_comment_id(value):
    if value is None or value == "":
        return None
    try:
        parent_id = int(value)
    except ValueError:
        abort(400, description="Choose a valid comment to reply to.")
    if not 1 <= parent_id <= 4294967295:
        abort(400, description="Choose a valid comment to reply to.")
    return parent_id


def build_comment_threads(comments):
    nodes = {comment["comment_id"]: {**comment, "replies": []} for comment in comments}
    roots = []
    for comment in nodes.values():
        parent = nodes.get(comment["parent_comment_id"])
        if parent is None:
            # Keep visible replies readable if their parent was moderated.
            roots.append(comment)
        else:
            parent["replies"].append(comment)
    return roots, nodes


def save_comment(db, cur, user_id, review_id, body, parent_comment_id=None):
    """Save a comment or reply and its content together."""
    db.autocommit = False
    try:
        cur.execute(
            "INSERT INTO content (user_id, content_type, body) VALUES (?, 'comment', ?)",
            (user_id, body),
        )
        comment_id = cur.lastrowid
        cur.execute(
            "INSERT INTO comment (comment_id, review_id, parent_comment_id) VALUES (?, ?, ?)",
            (comment_id, review_id, parent_comment_id),
        )
        db.commit()
        return comment_id
    except Exception:
        db.rollback()
        raise


@bp.route("/review/<int:review_id>/comment", methods=["GET", "POST"])
@login_required
def new_comment(review_id):
    from .app import get_db

    # A login redirect returns here with GET, then opens the on-page form.
    if request.method == "GET":
        parent_id = parse_parent_comment_id(request.args.get("parent_comment_id"))
        return redirect(url_for(
            "reviews.review_page", review_id=review_id, reply_to=parent_id, _anchor="add-comment",
        ))

    parent_id = parse_parent_comment_id(request.form.get("parent_comment_id"))
    raw_body = request.form.get("body", "")
    body = raw_body.strip()
    submitted_token = request.form.get("csrf_token", "")
    expected_token = session.get("comment_csrf_token", "")
    error = None
    status = 400
    db = get_db()
    db.autocommit = False
    cur = db.cursor(dictionary=True)
    try:
        cur.execute(
            """
            SELECT r.review_id
            FROM review AS r
            JOIN content AS c ON c.content_id = r.review_id
            WHERE r.review_id = ? AND c.status = 'visible'
            FOR UPDATE
            """,
            (review_id,),
        )
        if cur.fetchone() is None:
            abort(404)

        if parent_id is not None:
            cur.execute(
                """
                SELECT c.comment_id
                FROM comment AS c
                JOIN content AS content ON content.content_id = c.comment_id
                WHERE c.comment_id = ? AND c.review_id = ? AND content.status = 'visible'
                FOR UPDATE
                """,
                (parent_id, review_id),
            )
            if cur.fetchone() is None:
                abort(404, description="Comment not found.")

        if not expected_token or not secrets.compare_digest(
            submitted_token.encode("utf-8"), expected_token.encode("utf-8"),
        ):
            error = "Your form expired. Please reload this page and try again."
        elif not body:
            error = "Please write a comment."
        elif len(body.encode("utf-8")) > 65535:
            error = "Your comment is too long. Please shorten it."
        else:
            try:
                comment_id = save_comment(db, cur, session["user_id"], review_id, body, parent_id)
            except mariadb.Error:
                current_app.logger.exception("Failed to save a comment")
                error = "We couldn't post your comment. Please try again."
                status = 500
            else:
                session.pop("comment_csrf_token", None)
                flash("Your reply was posted." if parent_id is not None else "Your comment was posted.")
                return redirect(url_for(
                    "reviews.review_page", review_id=review_id, _anchor=f"comment-{comment_id}",
                ), code=303)
    finally:
        cur.close()
        db.close()

    return render_review_page(
        review_id, comment_error=error, comment_body=raw_body, parent_comment_id=parent_id,
    ), status


def render_review_page(review_id, comment_error=None, comment_body="", parent_comment_id=None):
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
            SELECT c.comment_id, c.parent_comment_id, content.body, content.created_at, u.username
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

    comments, comments_by_id = build_comment_threads(comments)
    reply_parent = comments_by_id.get(parent_comment_id)
    if parent_comment_id is not None and reply_parent is None:
        abort(404, description="Comment not found.")

    comment_csrf_token = session.get("comment_csrf_token", "")
    if logged_in() and not comment_csrf_token:
        comment_csrf_token = secrets.token_urlsafe(32)
        session["comment_csrf_token"] = comment_csrf_token
    return render_template(
        "review.html",
        review=review,
        tags=tags,
        comments=comments,
        logged_in=logged_in(),
        php_url=os.getenv("PHP_URL", "").rstrip("/"),
        comment_error=comment_error,
        comment_body=comment_body,
        comment_csrf_token=comment_csrf_token,
        reply_parent=reply_parent,
    )
