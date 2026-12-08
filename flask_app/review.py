import secrets

import mariadb
from flask import (Blueprint, abort, current_app, flash, redirect,
                   jsonify, render_template, request, session, url_for)
from werkzeug.datastructures import MultiDict

from .api import api_admin_required, api_login_required, json_body, json_rows
from .auth import admin_required, login_required

bp = Blueprint("reviews", __name__)
# JSON routes for the PHP pages, at the bottom of this file
api = Blueprint("reviews_api", __name__, url_prefix="/api")

DUPLICATE_SECTION_SIGNAL = "This user already reviewed this section"
DUPLICATE_SECTION_ERROR = "You already reviewed this section. Edit your review instead."

GRADE_OPTIONS = (
    "A+", "A", "A-", "B+", "B", "B-", "C+", "C", "C-",
    "D+", "D", "D-", "F", "CR", "NC", "W", "IP",
)

REPORT_REASONS = {
    "spam": "Spam",
    "harassment": "Harassment",
    "personal attack": "Personal attack",
    "off-topic": "Off-topic",
    "false information": "False information",
    "other": "Other",
}


def logged_in():
    return "user_id" in session


REVIEW_MIN_LENGTH = 10
REVIEW_MAX_LENGTH = 2000


def validate_review(form, teaching_ids, tag_ids):
    """Return cleaned values and any form errors before inserting rows."""
    errors = []
    data = {
        "body": form.get("body", "").replace("\r\n", "\n").strip(),
        "grade": form.get("grade", "").strip() or None,
    }
    if not data["body"]:
        errors.append("Please write a review.")
    elif len(data["body"]) < REVIEW_MIN_LENGTH:
        errors.append(f"Please write at least {REVIEW_MIN_LENGTH} characters.")
    elif len(data["body"]) > REVIEW_MAX_LENGTH:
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


def review_form_options(cur):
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
    return teaching_options, cur.fetchall()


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
        teaching_options, tags = review_form_options(cur)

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
                    except mariadb.Error as e:
                        if e.sqlstate == "45000" and e.errmsg == DUPLICATE_SECTION_SIGNAL:
                            errors = [DUPLICATE_SECTION_ERROR]
                            status = 400
                        else:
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


def find_owned_review(cur, review_id, user_id, lock=False):
    """The review if user_id wrote it. Returns (review, None) or (None, 404/403).

    Shared by owned_review() and the JSON API. Columns are listed instead of
    r.* so review's own columns can't clash with content.user_id.
    """
    if not 1 <= review_id <= 4294967295:
        return None, 404
    query = """
        SELECT r.review_id, r.teaching_id, r.rating, r.difficulty, r.grade,
               r.attendance, r.textbook, r.would_retake,
               content.user_id, content.body, content.status
        FROM review AS r JOIN content ON content.content_id = r.review_id
        WHERE r.review_id = ?
    """
    if lock:
        query += " FOR UPDATE"
    cur.execute(query, (review_id,))
    review = cur.fetchone()
    if review is None:
        return None, 404
    if review["user_id"] != user_id:
        return None, 403
    return review, None


def owned_review(cur, review_id, lock=False):
    review, problem = find_owned_review(cur, review_id, session["user_id"], lock)
    if problem is not None:
        abort(problem)
    return review


def update_review(db, cur, review_id, data):
    """Save the review text, fields and replacement tags together."""
    try:
        cur.execute("UPDATE content SET body = ? WHERE content_id = ?", (data["body"], review_id))
        cur.execute(
            """
            UPDATE review SET teaching_id = ?, rating = ?, difficulty = ?, grade = ?,
                              attendance = ?, textbook = ?, would_retake = ?
            WHERE review_id = ?
            """,
            (data["teaching_id"], data["rating"], data["difficulty"], data["grade"],
             data["attendance"], data["textbook"], data["would_retake"], review_id),
        )
        cur.execute("DELETE FROM review_tag WHERE review_id = ?", (review_id,))
        for tag_id in data["tag_ids"]:
            cur.execute("INSERT INTO review_tag (review_id, tag_id) VALUES (?, ?)", (review_id, tag_id))
        db.commit()
    except Exception:
        db.rollback()
        raise


@bp.route("/review/<int:review_id>/edit", methods=["GET", "POST"])
@login_required
def edit_review(review_id):
    from .app import get_db

    csrf_token = session.setdefault("edit_review_csrf_token", secrets.token_urlsafe(32))
    errors = []
    status = 200
    db = get_db()
    db.autocommit = False
    cur = db.cursor(dictionary=True)
    try:
        review = owned_review(cur, review_id, lock=request.method == "POST")
        teaching_options, tags = review_form_options(cur)
        cur.execute("SELECT tag_id FROM review_tag WHERE review_id = ? ORDER BY tag_id", (review_id,))
        selected_tags = [str(row["tag_id"]) for row in cur.fetchall()]
        form = {key: "" if value is None else str(value) for key, value in review.items()}
        if request.method == "POST":
            form = request.form
            selected_tags = form.getlist("tags")
            if not secrets.compare_digest(form.get("csrf_token", "").encode("utf-8"), csrf_token.encode("utf-8")):
                errors = ["Your form expired. Please reload this page and try again."]
            else:
                data, errors = validate_review(
                    form, {option["teaching_id"] for option in teaching_options},
                    {tag["tag_id"] for tag in tags},
                )
            if errors:
                status = 400
            else:
                try:
                    update_review(db, cur, review_id, data)
                except mariadb.Error as e:
                    if e.sqlstate == "45000" and e.errmsg == DUPLICATE_SECTION_SIGNAL:
                        errors = [DUPLICATE_SECTION_ERROR]
                        status = 400
                    else:
                        current_app.logger.exception("Failed to update a review")
                        errors = ["We couldn't update your review. Please try again."]
                        status = 500
                else:
                    session.pop("edit_review_csrf_token", None)
                    flash("Your review was updated.")
                    destination = "reviews.review_page" if review["status"] == "visible" else "reviews.edit_review"
                    return redirect(url_for(destination, review_id=review_id), code=303)
    finally:
        cur.close()
        db.close()

    return render_template(
        "edit_review.html", review=review, teaching_options=teaching_options,
        tags=tags, grades=GRADE_OPTIONS, form=form, selected_tags=selected_tags,
        csrf_token=csrf_token, errors=errors,
    ), status


def delete_review_content(db, cur, review_id):
    """Delete every comment's content before cascades remove its comment row."""
    try:
        cur.execute("SELECT comment_id FROM comment WHERE review_id = ? FOR UPDATE", (review_id,))
        comment_ids = [row["comment_id"] for row in cur.fetchall()]
        # Capture all IDs first: deleting a parent also cascades to child comment rows.
        for comment_id in comment_ids:
            cur.execute("DELETE FROM content WHERE content_id = ?", (comment_id,))
        cur.execute("DELETE FROM content WHERE content_id = ?", (review_id,))
        db.commit()
    except Exception:
        db.rollback()
        raise


@bp.route("/review/<int:review_id>/delete", methods=["GET", "POST"])
@login_required
def delete_review(review_id):
    from .app import get_db

    csrf_token = session.setdefault("delete_review_csrf_token", secrets.token_urlsafe(32))
    errors = []
    status = 200
    db = get_db()
    db.autocommit = False
    cur = db.cursor(dictionary=True)
    try:
        review = owned_review(cur, review_id, lock=request.method == "POST")
        if request.method == "POST":
            if not secrets.compare_digest(request.form.get("csrf_token", "").encode("utf-8"), csrf_token.encode("utf-8")):
                errors = ["Your form expired. Please reload this page and try again."]
                status = 400
            else:
                try:
                    delete_review_content(db, cur, review_id)
                except mariadb.Error:
                    current_app.logger.exception("Failed to delete a review")
                    errors = ["We couldn't delete your review. Please try again."]
                    status = 500
                else:
                    session.pop("delete_review_csrf_token", None)
                    flash("Your review was deleted.")
                    return redirect(url_for("test_conn"), code=303)
    finally:
        cur.close()
        db.close()

    return render_template("delete_review.html", review=review, csrf_token=csrf_token, errors=errors), status


@bp.route("/admin/reports")
@admin_required
def admin_reports():
    return render_admin_reports()


def load_open_reports(cur):
    """Unresolved reports, oldest first, with the reported content."""
    cur.execute(
        """
        SELECT report.report_id, report.reason, report.summary,
               report.created_at, reporter.username AS reporter,
               content.content_id, content.content_type, content.body,
               content.status, author.username AS author,
               comment.parent_comment_id
        FROM report
        JOIN content ON content.content_id = report.content_id
        JOIN users AS reporter ON reporter.user_id = report.reporter_id
        JOIN users AS author ON author.user_id = content.user_id
        LEFT JOIN comment ON comment.comment_id = content.content_id
        WHERE report.resolved_at IS NULL
        ORDER BY report.created_at, report.report_id
        """
    )
    return cur.fetchall()


MODERATED_PAGE_SIZE = 100


def load_moderated(cur, requested_page):
    """One page of hidden and removed posts, newest first."""
    cur.execute("SELECT COUNT(*) AS total FROM content WHERE status IN ('hidden', 'removed')")
    total = cur.fetchone()["total"]
    pages = max(1, (total + MODERATED_PAGE_SIZE - 1) // MODERATED_PAGE_SIZE)
    page = min(max(1, requested_page), pages)
    cur.execute(
        """
        SELECT content.content_id, content.content_type, content.body,
               content.status, content.created_at, author.username AS author,
               comment.parent_comment_id
        FROM content
        JOIN users AS author ON author.user_id = content.user_id
        LEFT JOIN comment ON comment.comment_id = content.content_id
        WHERE content.status IN ('hidden', 'removed')
        ORDER BY content.content_id DESC
        LIMIT ? OFFSET ?
        """,
        (MODERATED_PAGE_SIZE, (page - 1) * MODERATED_PAGE_SIZE),
    )
    return cur.fetchall(), {"page": page, "pages": pages, "total": total}


def moderate_report(db, cur, report_id, action):
    """Hide, remove or resolve in one transaction.

    Returns None when saved, or (status, message) when the report can't be
    handled; the caller rolls back. Shared by resolve_report() and the API.
    """
    cur.execute("SELECT content_id FROM report WHERE report_id = ?", (report_id,))
    report = cur.fetchone()
    if report is None:
        return 404, None
    content_id = report["content_id"]
    # Serialize actions for the same content before checking the report again.
    cur.execute("SELECT status FROM content WHERE content_id = ? FOR UPDATE", (content_id,))
    content = cur.fetchone()
    if content is None:
        return 404, None
    cur.execute("SELECT resolved_at FROM report WHERE report_id = ? FOR UPDATE", (report_id,))
    report = cur.fetchone()
    if report is None:
        return 404, None
    if report["resolved_at"] is not None:
        return 409, "This report has already been resolved. Reload the queue."
    if action == "resolve":
        cur.execute("UPDATE report SET resolved_at = NOW() WHERE report_id = ?", (report_id,))
    else:
        # Removing moderated content keeps its record for administrators.
        status = "removed" if action == "remove" or content["status"] == "removed" else "hidden"
        cur.execute("UPDATE content SET status = ? WHERE content_id = ?", (status, content_id))
        cur.execute(
            "UPDATE report SET resolved_at = NOW() WHERE content_id = ? AND resolved_at IS NULL",
            (content_id,),
        )
    db.commit()
    return None


def render_admin_reports(error=None):
    from .app import get_db

    db = get_db()
    cur = db.cursor(dictionary=True)
    try:
        reports = load_open_reports(cur)
    finally:
        cur.close()
        db.close()

    csrf_token = session.setdefault("moderation_csrf_token", secrets.token_urlsafe(32))
    return render_template("admin_reports.html", reports=reports, reasons=REPORT_REASONS,
                           csrf_token=csrf_token, error=error)


@bp.route("/admin/reports/<int:report_id>/resolve", methods=["POST"])
@admin_required
def resolve_report(report_id):
    from .app import get_db

    if not 1 <= report_id <= 4294967295:
        abort(404)
    expected_token = session.get("moderation_csrf_token", "")
    submitted_token = request.form.get("csrf_token", "")
    if not expected_token or not secrets.compare_digest(
        submitted_token.encode("utf-8"), expected_token.encode("utf-8"),
    ):
        abort(400, description="Your form expired. Please reload the queue and try again.")
    action = request.form.get("action")
    if action not in ("hide", "remove", "resolve"):
        abort(400, description="Choose a valid moderation action.")

    db = get_db()
    db.autocommit = False
    cur = db.cursor(dictionary=True)
    try:
        problem = moderate_report(db, cur, report_id, action)
        if problem is not None:
            db.rollback()
            abort(problem[0], description=problem[1])
    except mariadb.Error:
        db.rollback()
        current_app.logger.exception("Failed to resolve a report")
        return render_admin_reports("We couldn't save the moderation action. Please try again."), 500
    finally:
        cur.close()
        db.close()

    flash("Report resolved." if action == "resolve" else "Content moderated and its open reports resolved.")
    return redirect(url_for("reviews.admin_reports"), code=303)


@bp.route("/review/<int:review_id>/report", methods=["GET", "POST"])
@login_required
def report_review(review_id):
    return handle_report(review_id)


@bp.route("/review/<int:review_id>/comment/<int:comment_id>/report", methods=["GET", "POST"])
@login_required
def report_comment(review_id, comment_id):
    return handle_report(review_id, comment_id)


def find_report_target(cur, review_id, comment_id=None, lock=False):
    """The visible review, and visible comment on it, being reported.

    Returns (review, comment, None), or (None, None, "review"/"comment") for
    the one that's missing. Shared by handle_report() and the JSON API.
    """
    query = """
        SELECT r.review_id, content.body, p.prof_id, p.first_name, p.last_name
        FROM review AS r
        JOIN content ON content.content_id = r.review_id
        JOIN teaching ON teaching.teaching_id = r.teaching_id
        JOIN professor AS p ON p.prof_id = teaching.prof_id
        WHERE r.review_id = ? AND content.status = 'visible'
    """
    if lock:
        query += " FOR UPDATE"
    cur.execute(query, (review_id,))
    reported_review = cur.fetchone()
    if reported_review is None:
        return None, None, "review"

    reported_comment = None
    if comment_id is not None:
        query = """
            SELECT c.comment_id, content.body, u.username
            FROM comment AS c
            JOIN content ON content.content_id = c.comment_id
            JOIN users AS u ON u.user_id = content.user_id
            WHERE c.comment_id = ? AND c.review_id = ? AND content.status = 'visible'
        """
        if lock:
            query += " FOR UPDATE"
        cur.execute(query, (comment_id, review_id))
        reported_comment = cur.fetchone()
        if reported_comment is None:
            return None, None, "comment"
    return reported_review, reported_comment, None


def report_errors(reason, summary):
    """Problems with a report's reason or summary (summary may be None)."""
    errors = []
    if reason not in REPORT_REASONS:
        errors.append("Please choose a reason for your report.")
    if summary is not None and len(summary) > 500:
        errors.append("Please keep the summary to 500 characters or fewer.")
    return errors


def is_own_post(cur, content_id, user_id):
    cur.execute("SELECT 1 FROM content WHERE content_id = ? AND user_id = ?", (content_id, user_id))
    return cur.fetchone() is not None


def report_blocked(cur, content_id, user_id):
    """Why this user can't report this post, or None."""
    if is_own_post(cur, content_id, user_id):
        return "You can't report your own post."
    cur.execute(
        "SELECT 1 FROM report WHERE content_id = ? AND reporter_id = ? AND resolved_at IS NULL",
        (content_id, user_id),
    )
    if cur.fetchone() is not None:
        return "You already reported this. An admin will review it."
    return None


def save_report(db, cur, reporter_id, content_id, reason, summary):
    cur.execute(
        "INSERT INTO report (reporter_id, content_id, reason, summary) VALUES (?, ?, ?, ?)",
        (reporter_id, content_id, reason, summary),
    )
    db.commit()


def handle_report(review_id, comment_id=None):
    from .app import get_db

    if not 1 <= review_id <= 4294967295 or (comment_id is not None and not 1 <= comment_id <= 4294967295):
        abort(404)
    report_action = url_for("reviews.report_review", review_id=review_id)
    return_url = url_for("reviews.review_page", review_id=review_id)
    if comment_id is not None:
        report_action = url_for("reviews.report_comment", review_id=review_id, comment_id=comment_id)
        return_url = url_for("reviews.review_page", review_id=review_id, _anchor=f"comment-{comment_id}")
    csrf_token = session.get("report_csrf_token")
    if csrf_token is None:
        csrf_token = secrets.token_urlsafe(32)
        session["report_csrf_token"] = csrf_token
    errors = []
    status = 200
    db = get_db()
    db.autocommit = False
    cur = db.cursor(dictionary=True)
    try:
        reported_review, reported_comment, missing = find_report_target(
            cur, review_id, comment_id, lock=request.method == "POST",
        )
        if missing == "review":
            abort(404)
        if missing == "comment":
            abort(404, description="Comment not found.")

        if request.method == "POST":
            submitted_token = request.form.get("report_csrf_token", "")
            reason = request.form.get("reason", "").strip()
            summary = request.form.get("summary", "").strip() or None
            if not secrets.compare_digest(submitted_token.encode("utf-8"), csrf_token.encode("utf-8")):
                errors = ["Your form expired. Please reload this page and try again."]
            else:
                errors = report_errors(reason, summary)
            if not errors:
                blocked = report_blocked(
                    cur, comment_id if comment_id is not None else review_id, session["user_id"])
                errors = [blocked] if blocked else []
            if errors:
                status = 400
            else:
                try:
                    save_report(db, cur, session["user_id"],
                                comment_id if comment_id is not None else review_id,
                                reason, summary)
                except mariadb.Error:
                    db.rollback()
                    current_app.logger.exception("Failed to save a report")
                    errors = ["We couldn't submit your report. Please try again."]
                    status = 500
                else:
                    session.pop("report_csrf_token", None)
                    flash("Your report was submitted. Thank you.")
                    return redirect(return_url, code=303)
    finally:
        cur.close()
        db.close()

    return render_template(
        "report_review.html",
        reported_review=reported_review,
        reported_comment=reported_comment,
        report_action=report_action,
        return_url=return_url,
        reasons=REPORT_REASONS,
        form=request.form,
        errors=errors,
        csrf_token=csrf_token,
    ), status


OWN_VOTE = "You can't vote on your own post."


def save_vote(db, cur, content_id, user_id, value):
    """Change a user's vote, or remove it when the same value is clicked."""
    db.autocommit = False
    try:
        cur.execute(
            "SELECT value FROM vote WHERE content_id = ? AND user_id = ? FOR UPDATE",
            (content_id, user_id),
        )
        current_vote = cur.fetchone()
        if current_vote is not None and current_vote["value"] == value:
            cur.execute("DELETE FROM vote WHERE content_id = ? AND user_id = ?", (content_id, user_id))
        else:
            cur.execute(
                """
                INSERT INTO vote (content_id, user_id, value) VALUES (?, ?, ?)
                ON DUPLICATE KEY UPDATE value = VALUES(value)
                """,
                (content_id, user_id, value),
            )
        db.commit()
    except Exception:
        db.rollback()
        raise


@bp.route("/review/<int:review_id>/vote", methods=["GET", "POST"])
@login_required
def vote_review(review_id):
    return handle_vote(review_id)


@bp.route("/review/<int:review_id>/comment/<int:comment_id>/vote", methods=["GET", "POST"])
@login_required
def vote_comment(review_id, comment_id):
    return handle_vote(review_id, comment_id)


def handle_vote(review_id, comment_id=None):
    from .app import get_db

    if not 1 <= review_id <= 4294967295 or (comment_id is not None and not 1 <= comment_id <= 4294967295):
        abort(404)
    anchor = f"comment-{comment_id}" if comment_id is not None else "review-votes"

    # Login returns with GET; only an explicit POST may change the vote.
    if request.method == "GET":
        return redirect(url_for("reviews.review_page", review_id=review_id, _anchor=anchor))

    submitted_token = request.form.get("vote_csrf_token", "")
    expected_token = session.get("vote_csrf_token", "")
    value = request.form.get("value", "")
    error = None
    status = 400
    db = get_db()
    db.autocommit = False
    cur = db.cursor(dictionary=True)
    try:
        # Lock the visible review so concurrent requests cannot race a toggle.
        cur.execute(
            """
            SELECT r.review_id
            FROM review AS r JOIN content AS c ON c.content_id = r.review_id
            WHERE r.review_id = ? AND c.status = 'visible'
            FOR UPDATE
            """,
            (review_id,),
        )
        if cur.fetchone() is None:
            abort(404)

        if comment_id is not None:
            cur.execute(
                """
                SELECT c.comment_id
                FROM comment AS c JOIN content ON content.content_id = c.comment_id
                WHERE c.comment_id = ? AND c.review_id = ? AND content.status = 'visible'
                FOR UPDATE
                """,
                (comment_id, review_id),
            )
            if cur.fetchone() is None:
                abort(404, description="Comment not found.")

        if not expected_token or not secrets.compare_digest(
            submitted_token.encode("utf-8"), expected_token.encode("utf-8"),
        ):
            error = "Your form expired. Please reload this page and try again."
        elif value not in ("1", "-1"):
            error = "Please choose Upvote or Downvote."
        elif is_own_post(cur, comment_id if comment_id is not None else review_id, session["user_id"]):
            error = OWN_VOTE
        else:
            try:
                content_id = comment_id if comment_id is not None else review_id
                save_vote(db, cur, content_id, session["user_id"], int(value))
            except mariadb.Error:
                current_app.logger.exception("Failed to save a vote")
                error = "We couldn't save your vote. Please try again."
                status = 500
            else:
                return redirect(url_for(
                    "reviews.review_page", review_id=review_id, _anchor=anchor,
                ), code=303)
    finally:
        cur.close()
        db.close()
    return render_review_page(review_id, vote_error=error, vote_error_comment_id=comment_id), status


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


def find_comment_target(cur, review_id, parent_id):
    """Lock the visible review, and the visible parent comment on it if any.

    Returns None when they exist, otherwise "review" or "parent" for the
    one that's missing. Shared by new_comment() and the JSON API.
    """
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
        return "review"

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
            return "parent"
    return None


def comment_body_error(body):
    """Return an error message for an empty or oversized comment, or None."""
    if not body:
        return "Please write a comment."
    if len(body.encode("utf-8")) > 65535:
        return "Your comment is too long. Please shorten it."
    return None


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
        missing = find_comment_target(cur, review_id, parent_id)
        if missing == "review":
            abort(404)
        if missing == "parent":
            abort(404, description="Comment not found.")

        body_error = comment_body_error(body)
        if not expected_token or not secrets.compare_digest(
            submitted_token.encode("utf-8"), expected_token.encode("utf-8"),
        ):
            error = "Your form expired. Please reload this page and try again."
        elif body_error is not None:
            error = body_error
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


def render_review_page(review_id, comment_error=None, comment_body="", parent_comment_id=None,
                       vote_error=None, vote_error_comment_id=None):
    # Import when handling a request to avoid a circular import at startup.
    from .app import get_db

    db = get_db()
    cur = db.cursor(dictionary=True)
    try:
        loaded = load_review_page(cur, review_id, session.get("user_id"))
    finally:
        cur.close()
        db.close()
    if loaded is None:          # missing, hidden, or removed
        abort(404)
    review, tags, comments = loaded

    comments, comments_by_id = build_comment_threads(comments)
    reply_parent = comments_by_id.get(parent_comment_id)
    if parent_comment_id is not None and reply_parent is None:
        abort(404, description="Comment not found.")

    comment_csrf_token = session.get("comment_csrf_token", "")
    if logged_in() and not comment_csrf_token:
        comment_csrf_token = secrets.token_urlsafe(32)
        session["comment_csrf_token"] = comment_csrf_token
    vote_csrf_token = session.get("vote_csrf_token", "")
    if logged_in() and not vote_csrf_token:
        vote_csrf_token = secrets.token_urlsafe(32)
        session["vote_csrf_token"] = vote_csrf_token
    return render_template(
        "review.html",
        review=review,
        tags=tags,
        comments=comments,
        logged_in=logged_in(),
        comment_error=comment_error,
        comment_body=comment_body,
        comment_csrf_token=comment_csrf_token,
        reply_parent=reply_parent,
        vote_error=vote_error,
        vote_error_comment_id=vote_error_comment_id,
        vote_csrf_token=vote_csrf_token,
    )


def load_review_page(cur, review_id, user_id):
    """A visible review, its tag labels and its visible comments, or None.

    Scores and user_vote (the given user's vote, 0 if none) are included for
    the review and each comment. Shared by review_page() and the JSON API.
    """
    cur.execute(
        """
        SELECT r.review_id, r.rating, r.difficulty, r.grade, r.would_retake,
               content.body, content.created_at, content.user_id, u.username,
               p.prof_id, p.first_name, p.last_name,
               c.subject, c.course_number, c.title AS course_title,
               t.season, t.term_year,
               (SELECT COALESCE(SUM(v.value), 0)
                FROM vote AS v
                WHERE v.content_id = r.review_id) AS score,
               COALESCE((SELECT v.value FROM vote AS v
                         WHERE v.content_id = r.review_id AND v.user_id = ?), 0) AS user_vote
        FROM review AS r
        JOIN content ON content.content_id = r.review_id
        JOIN users AS u ON u.user_id = content.user_id
        JOIN teaching ON teaching.teaching_id = r.teaching_id
        JOIN professor AS p ON p.prof_id = teaching.prof_id
        JOIN course AS c ON c.course_id = teaching.course_id
        JOIN term AS t ON t.term_id = teaching.term_id
        WHERE r.review_id = ? AND content.status = 'visible'
        """,
        (user_id, review_id),
    )
    review = cur.fetchone()

    if review is None:          # missing, hidden, or removed
        return None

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
        SELECT c.comment_id, c.parent_comment_id, content.body, content.created_at, u.username,
               (SELECT COALESCE(SUM(v.value), 0)
                FROM vote AS v WHERE v.content_id = c.comment_id) AS score,
               COALESCE((SELECT v.value FROM vote AS v
                         WHERE v.content_id = c.comment_id AND v.user_id = ?), 0) AS user_vote
        FROM comment AS c
        JOIN content ON content.content_id = c.comment_id
        JOIN users AS u ON u.user_id = content.user_id
        WHERE c.review_id = ? AND content.status = 'visible'
        ORDER BY content.created_at, c.comment_id
        """,
        (user_id, review_id),
    )
    return review, tags, cur.fetchall()


# ---------------------------------------------------------------------------
# JSON API for the PHP pages (php/professorpage.php and php/tag_search.php).
# These reuse validate_review() and save_review() above, so a review written
# from PHP follows exactly the same rules as one written on /review/new.
# ---------------------------------------------------------------------------

REVIEW_FIELDS = ("teaching_id", "body", "rating", "difficulty", "grade",
                 "attendance", "textbook", "would_retake")
MAX_ID = 4294967295  # INT UNSIGNED


def form_from_json(data):
    """Turn a JSON review into the form shape validate_review() expects."""
    pairs = []
    for field in REVIEW_FIELDS:
        value = data.get(field)
        if value is None:
            value = ""
        elif isinstance(value, bool):
            value = str(int(value))
        else:
            value = str(value)
        pairs.append((field, value))
    tags = data.get("tags", [])
    if not isinstance(tags, list):
        tags = ["not a list"]  # validate_review() reports it as an invalid tag
    pairs.extend(("tags", str(tag)) for tag in tags)
    return MultiDict(pairs)


@api.route("/reviews/options")
def api_review_options():
    return jsonify(grades=list(GRADE_OPTIONS))


@api.route("/reviews", methods=["POST"])
@api_login_required
def api_new_review():
    from .app import get_db

    data = json_body()
    if data is None:
        return jsonify(errors=["Send a JSON object."]), 415
    form = form_from_json(data)

    db = get_db()
    cur = db.cursor(dictionary=True)
    try:
        teaching_ids = set()
        try:
            teaching_id = int(form.get("teaching_id", ""))
        except ValueError:
            teaching_id = None
        if teaching_id is not None and 1 <= teaching_id <= MAX_ID:
            cur.execute("SELECT teaching_id FROM teaching WHERE teaching_id = ?", (teaching_id,))
            teaching_ids = {row["teaching_id"] for row in cur.fetchall()}
        cur.execute("SELECT tag_id FROM tag")
        tag_ids = {row["tag_id"] for row in cur.fetchall()}

        review, errors = validate_review(form, teaching_ids, tag_ids)
        if errors:
            return jsonify(errors=errors), 400
        try:
            review_id = save_review(db, cur, session["user_id"], review)
        except mariadb.Error as e:
            if e.sqlstate == "45000" and e.errmsg == DUPLICATE_SECTION_SIGNAL:
                return jsonify(errors=[DUPLICATE_SECTION_ERROR]), 400
            current_app.logger.exception("Failed to save a review from the API")
            return jsonify(errors=["We couldn't save your review. Please try again."]), 500
    finally:
        cur.close()
        db.close()

    return jsonify(review_id=review_id), 201


@api.route("/reviews/<int:review_id>/comments", methods=["POST"])
@api_login_required
def api_new_comment(review_id):
    """Comment on a review, or reply to a comment with parent_comment_id.

    Uses the same checks as new_comment(), then saves with the sp_add_comment
    procedure. The author is always the logged-in user from the session.
    """
    from .app import get_db

    data = json_body()
    if data is None:
        return jsonify(errors=["Send a JSON object."]), 415

    parent_id = data.get("parent_comment_id")
    if parent_id in (None, ""):
        parent_id = None
    else:
        try:
            parent_id = int(parent_id)
        except (TypeError, ValueError):
            parent_id = 0
        if not 1 <= parent_id <= MAX_ID:
            return jsonify(errors=["Choose a valid comment to reply to."]), 400
    body = data.get("body")
    body = body.strip() if isinstance(body, str) else ""
    if not 1 <= review_id <= MAX_ID:
        return jsonify(errors=["That review isn't available."]), 404

    db = get_db()
    db.autocommit = False
    cur = db.cursor(dictionary=True)
    try:
        missing = find_comment_target(cur, review_id, parent_id)
        if missing == "review":
            return jsonify(errors=["That review isn't available."]), 404
        if missing == "parent":
            return jsonify(errors=["That comment isn't available to reply to."]), 404
        error = comment_body_error(body)
        if error is not None:
            return jsonify(errors=[error]), 400
        try:
            cur.callproc("sp_add_comment",
                         (session["user_id"], review_id, parent_id, body, None))
            comment_id = cur.fetchone()["p_comment_id"]
            while cur.nextset():
                pass
            db.commit()
        except mariadb.Error as e:
            if e.sqlstate == "45000":
                return jsonify(errors=[e.errmsg]), 400
            current_app.logger.exception("Failed to save a comment from the API")
            return jsonify(errors=["We couldn't post your comment. Please try again."]), 500
    finally:
        db.rollback()  # releases the FOR UPDATE locks if nothing was saved
        cur.close()
        db.close()

    return jsonify(comment_id=comment_id), 201


def api_id_ok(*ids):
    return all(value is None or 1 <= value <= MAX_ID for value in ids)


def optional_id(value):
    """An optional JSON/query ID: None if blank, 0 if invalid, else the int."""
    if value in (None, ""):
        return None
    try:
        number = int(value)
    except (TypeError, ValueError):
        return 0
    return number if 1 <= number <= MAX_ID else 0


@api.route("/reviews/<int:review_id>")
def api_review(review_id):
    """A visible review with its tags and visible comments, for php/review.php."""
    from .app import get_db

    if not api_id_ok(review_id):
        return jsonify(error="That review isn't available."), 404
    user_id = session.get("user_id")
    db = get_db()
    cur = db.cursor(dictionary=True)
    try:
        loaded = load_review_page(cur, review_id, user_id)
    finally:
        cur.close()
        db.close()
    if loaded is None:
        return jsonify(error="That review isn't available."), 404
    review, tags, comments = loaded
    return jsonify(
        review=json_rows([review])[0],
        tags=tags,
        comments=json_rows(comments),
        is_owner=user_id is not None and review["user_id"] == user_id,
    )


@api.route("/reviews/<int:review_id>/votes", methods=["POST"])
@api_login_required
def api_vote(review_id):
    """Upvote (1) or downvote (-1) a review, or a comment with comment_id.

    Sending the user's current vote again removes it, like handle_vote().
    """
    from .app import get_db

    data = json_body()
    if data is None:
        return jsonify(errors=["Send a JSON object."]), 415
    comment_id = optional_id(data.get("comment_id"))
    if comment_id == 0 or not api_id_ok(review_id):
        return jsonify(errors=["That review or comment isn't available."]), 404
    if str(data.get("value")) not in ("1", "-1"):
        return jsonify(errors=["Please choose Upvote or Downvote."]), 400

    db = get_db()
    db.autocommit = False
    cur = db.cursor(dictionary=True)
    try:
        # Lock the visible review (and comment) so concurrent toggles can't race.
        missing = find_comment_target(cur, review_id, comment_id)
        if missing is not None:
            return jsonify(errors=["That review or comment isn't available."]), 404
        if is_own_post(cur, comment_id or review_id, session["user_id"]):
            return jsonify(errors=[OWN_VOTE]), 403
        try:
            save_vote(db, cur, comment_id or review_id, session["user_id"], int(data["value"]))
        except mariadb.Error:
            current_app.logger.exception("Failed to save a vote from the API")
            return jsonify(errors=["We couldn't save your vote. Please try again."]), 500
    finally:
        db.rollback()  # releases the locks if nothing was saved
        cur.close()
        db.close()
    return jsonify(saved=True)


def review_owner_error(problem):
    if problem == 403:
        return jsonify(errors=["You can only change your own reviews."]), 403
    return jsonify(errors=["That review isn't available."]), 404


@api.route("/reviews/<int:review_id>/edit")
@api_login_required
def api_edit_review_form(review_id):
    """The user's own review, for php/edit_review.php and delete_review.php.

    Includes the course/term choices for the review's professor.
    """
    from .app import get_db

    db = get_db()
    cur = db.cursor(dictionary=True)
    try:
        review, problem = find_owned_review(cur, review_id, session["user_id"])
        if problem is not None:
            return review_owner_error(problem)
        cur.execute(
            """
            SELECT teaching.prof_id, teaching.course_id, p.first_name, p.last_name
            FROM teaching JOIN professor AS p ON p.prof_id = teaching.prof_id
            WHERE teaching.teaching_id = ?
            """,
            (review["teaching_id"],),
        )
        teaching = cur.fetchone()
        cur.execute(
            """
            SELECT t.teaching_id, t.course_id, c.subject, c.course_number, c.title,
                   tt.season, tt.term_year
            FROM teaching AS t
            JOIN course AS c ON t.course_id = c.course_id
            JOIN term AS tt ON t.term_id = tt.term_id
            WHERE t.prof_id = ?
            ORDER BY c.subject, c.course_number, tt.term_year DESC,
                     FIELD(tt.season, 'Spring', 'Summer', 'Fall', 'Winter') DESC
            """,
            (teaching["prof_id"],),
        )
        teaching_options = cur.fetchall()
        cur.execute("SELECT tag_id FROM review_tag WHERE review_id = ? ORDER BY tag_id", (review_id,))
        tag_ids = [row["tag_id"] for row in cur.fetchall()]
    finally:
        cur.close()
        db.close()

    review = {**review, **teaching, "tags": tag_ids}
    return jsonify(review=review, teaching_options=teaching_options, grades=list(GRADE_OPTIONS))


@api.route("/reviews/<int:review_id>", methods=["PUT"])
@api_login_required
def api_update_review(review_id):
    """Save changes to the user's own review, with the same checks as edit_review().

    Keeps the author, date, votes, reports and moderation status.
    """
    from .app import get_db

    data = json_body()
    if data is None:
        return jsonify(errors=["Send a JSON object."]), 415
    form = form_from_json(data)

    db = get_db()
    db.autocommit = False
    cur = db.cursor(dictionary=True)
    try:
        review, problem = find_owned_review(cur, review_id, session["user_id"], lock=True)
        if problem is not None:
            return review_owner_error(problem)
        teaching_id = optional_id(form.get("teaching_id"))
        teaching_ids = set()
        if teaching_id:
            cur.execute("SELECT teaching_id FROM teaching WHERE teaching_id = ?", (teaching_id,))
            teaching_ids = {row["teaching_id"] for row in cur.fetchall()}
        cur.execute("SELECT tag_id FROM tag")
        tag_ids = {row["tag_id"] for row in cur.fetchall()}

        cleaned, errors = validate_review(form, teaching_ids, tag_ids)
        if errors:
            return jsonify(errors=errors), 400
        try:
            update_review(db, cur, review_id, cleaned)
        except mariadb.Error as e:
            if e.sqlstate == "45000" and e.errmsg == DUPLICATE_SECTION_SIGNAL:
                return jsonify(errors=[DUPLICATE_SECTION_ERROR]), 400
            current_app.logger.exception("Failed to update a review from the API")
            return jsonify(errors=["We couldn't update your review. Please try again."]), 500
    finally:
        db.rollback()  # releases the lock if nothing was saved
        cur.close()
        db.close()
    return jsonify(review_id=review_id, status=review["status"])


@api.route("/reviews/<int:review_id>", methods=["DELETE"])
@api_login_required
def api_delete_review(review_id):
    """Permanently delete the user's own review and all its comments and replies."""
    from .app import get_db

    if json_body() is None:
        return jsonify(errors=["Send a JSON object."]), 415
    db = get_db()
    db.autocommit = False
    cur = db.cursor(dictionary=True)
    try:
        review, problem = find_owned_review(cur, review_id, session["user_id"], lock=True)
        if problem is not None:
            return review_owner_error(problem)
        try:
            delete_review_content(db, cur, review_id)
        except mariadb.Error:
            current_app.logger.exception("Failed to delete a review from the API")
            return jsonify(errors=["We couldn't delete your review. Please try again."]), 500
    finally:
        db.rollback()
        cur.close()
        db.close()
    return jsonify(deleted=True)


@api.route("/reports/target")
@api_login_required
def api_report_target():
    """What's being reported (?review_id=N, optional &comment_id=M), for php/report.php."""
    from .app import get_db

    review_id = optional_id(request.args.get("review_id"))
    comment_id = optional_id(request.args.get("comment_id"))
    if not review_id or comment_id == 0:
        return jsonify(errors=["That review or comment isn't available."]), 404
    db = get_db()
    cur = db.cursor(dictionary=True)
    try:
        review, comment, missing = find_report_target(cur, review_id, comment_id)
    finally:
        cur.close()
        db.close()
    if missing is not None:
        return jsonify(errors=["That review or comment isn't available."]), 404
    return jsonify(review=review, comment=comment, reasons=REPORT_REASONS)


@api.route("/reports", methods=["POST"])
@api_login_required
def api_report():
    """Report a review, or a comment on it with comment_id. The reporter is the logged-in user."""
    from .app import get_db

    data = json_body()
    if data is None:
        return jsonify(errors=["Send a JSON object."]), 415
    review_id = optional_id(data.get("review_id"))
    comment_id = optional_id(data.get("comment_id"))
    if not review_id or comment_id == 0:
        return jsonify(errors=["That review or comment isn't available."]), 404
    reason = data.get("reason")
    reason = reason.strip() if isinstance(reason, str) else ""
    summary = data.get("summary")
    summary = (summary.strip() if isinstance(summary, str) else "") or None

    db = get_db()
    db.autocommit = False
    cur = db.cursor(dictionary=True)
    try:
        _, _, missing = find_report_target(cur, review_id, comment_id, lock=True)
        if missing is not None:
            return jsonify(errors=["That review or comment isn't available."]), 404
        errors = report_errors(reason, summary)
        if errors:
            return jsonify(errors=errors), 400
        blocked = report_blocked(cur, comment_id or review_id, session["user_id"])
        if blocked is not None:
            return jsonify(errors=[blocked]), 409
        try:
            save_report(db, cur, session["user_id"], comment_id or review_id, reason, summary)
        except mariadb.Error:
            current_app.logger.exception("Failed to save a report from the API")
            return jsonify(errors=["We couldn't submit your report. Please try again."]), 500
    finally:
        db.rollback()
        cur.close()
        db.close()
    return jsonify(reported=True), 201


@api.route("/admin/reports")
@api_admin_required
def api_admin_reports():
    from .app import get_db

    db = get_db()
    cur = db.cursor(dictionary=True)
    try:
        reports = load_open_reports(cur)
        requested_page = request.args.get("moderated_page", 1, type=int)
        moderated, pagination = load_moderated(cur, requested_page)
    finally:
        cur.close()
        db.close()
    return jsonify(reports=json_rows(reports), moderated=json_rows(moderated),
                   moderated_pagination=pagination, reasons=REPORT_REASONS)


@api.route("/admin/content/<int:content_id>/restore", methods=["POST"])
@api_admin_required
def api_restore_content(content_id):
    from .app import get_db

    if not api_id_ok(content_id):
        return jsonify(error="That post doesn't exist."), 404

    db = get_db()
    cur = db.cursor()
    try:
        cur.execute(
            "UPDATE content SET status = 'visible'"
            " WHERE content_id = ? AND status IN ('hidden', 'removed')",
            (content_id,),
        )
        restored = cur.rowcount == 1
        db.commit()
    finally:
        cur.close()
        db.close()
    if not restored:
        return jsonify(error="That post isn't hidden or removed."), 404
    return jsonify(message="Post restored.")


@api.route("/admin/reports/<int:report_id>/resolve", methods=["POST"])
@api_admin_required
def api_resolve_report(report_id):
    """action: "hide" or "remove" (also resolves all its open reports) or "resolve"."""
    from .app import get_db

    data = json_body()
    if data is None:
        return jsonify(error="Send a JSON object."), 415
    action = data.get("action")
    if action not in ("hide", "remove", "resolve"):
        return jsonify(error="Choose a valid moderation action."), 400
    if not api_id_ok(report_id):
        return jsonify(error="That report doesn't exist."), 404

    db = get_db()
    db.autocommit = False
    cur = db.cursor(dictionary=True)
    try:
        problem = moderate_report(db, cur, report_id, action)
        if problem is not None:
            db.rollback()
            return jsonify(error=problem[1] or "That report doesn't exist."), problem[0]
    except mariadb.Error:
        db.rollback()
        current_app.logger.exception("Failed to resolve a report from the API")
        return jsonify(error="We couldn't save the moderation action. Please try again."), 500
    finally:
        cur.close()
        db.close()
    message = "Report resolved." if action == "resolve" else "Content moderated and its open reports resolved."
    return jsonify(message=message)


@api.route("/tags")
def api_tags():
    """Tags for the review form.

    ?q=word   tags whose label contains the word, most used first
    ?ids=1,2  these tags, so PHP can show the ones a user already picked
    ?limit=n  how many to return (1-20, default 10)
    With neither q nor ids, returns the most used tags.
    """
    from .app import get_db

    try:
        limit = max(1, min(int(request.args.get("limit", "10")), 20))
    except ValueError:
        limit = 10
    ids = request.args.get("ids", "").strip()
    query = request.args.get("q", "").strip()[:40]  # tag.label is VARCHAR(40)

    wanted = []
    if ids:
        try:
            wanted = sorted({int(value) for value in ids.split(",") if value.strip()})[:20]
        except ValueError:
            return jsonify(error="ids must be a comma-separated list of numbers."), 400
        if not wanted:
            return jsonify(tags=[])

    db = get_db()
    cur = db.cursor(dictionary=True)
    try:
        if wanted:
            placeholders = ", ".join("?" for _ in wanted)
            cur.execute(
                f"SELECT tag_id, label FROM tag WHERE tag_id IN ({placeholders}) ORDER BY label",
                wanted,
            )
        else:
            # escape LIKE wildcards so "%" or "_" are searched for literally
            pattern = query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            cur.execute(
                f"""
                SELECT t.tag_id, t.label
                FROM tag AS t
                LEFT JOIN review_tag AS rt ON rt.tag_id = t.tag_id
                WHERE t.label LIKE ?
                GROUP BY t.tag_id, t.label
                ORDER BY COUNT(rt.review_id) DESC, t.label
                LIMIT {limit}
                """,
                (f"%{pattern}%",),
            )
        tags = cur.fetchall()
    finally:
        cur.close()
        db.close()

    return jsonify(tags=tags)
