import secrets

import mariadb
from flask import (Blueprint, abort, flash, jsonify, redirect, render_template,
                   request, session, url_for)

from .api import api_login_required, json_body, json_rows
from .auth import login_required

bp = Blueprint("account", __name__)
# JSON routes for php/account.php and php/edit_comment.php, at the bottom of this file
api = Blueprint("account_api", __name__, url_prefix="/api")

MAX_ID = 4294967295


def form_token():
    return session.setdefault("account_csrf_token", secrets.token_urlsafe(32))


def token_ok():
    sent = request.form.get("csrf_token", "")
    return secrets.compare_digest(sent.encode("utf-8"), form_token().encode("utf-8"))


def call_procedure(conn, cur, name, args):
    try:
        cur.callproc(name, args)
        while cur.nextset():
            pass
        conn.commit()
    except mariadb.Error as e:
        conn.rollback()
        if e.sqlstate == "45000":
            return e.errmsg
        raise
    return None


def run_procedure(name, args):
    from .app import get_db

    conn = get_db()
    cur = conn.cursor()
    try:
        return call_procedure(conn, cur, name, args)
    finally:
        cur.close()
        conn.close()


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
            SELECT cm.comment_id, cm.review_id, c.body, c.created_at, c.status,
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
    return render_template("account.html", csrf_token=form_token(),
                           **load_account(session["user_id"]))


@bp.route("/account/comment/<int:comment_id>/edit", methods=["GET", "POST"])
@login_required
def edit_comment(comment_id):
    from .app import get_db

    conn = get_db()
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute(
            "SELECT body FROM content"
            " WHERE content_id = ? AND user_id = ? AND content_type = 'comment'",
            (comment_id, session["user_id"]),
        )
        comment = cur.fetchone()
        if comment is None:
            abort(404)
        body = comment["body"]
        error = None

        if request.method == "POST":
            body = request.form.get("body", "")
            if not token_ok():
                error = "Your form expired. Please try again."
            elif len(body.encode("utf-8")) > 65535:
                error = "Your comment is too long. Please shorten it."
            else:
                error = call_procedure(conn, cur, "sp_update_comment",
                                       (comment_id, session["user_id"], body.strip()))
                if error is None:
                    flash("Comment updated.")
                    return redirect(url_for("account.account"))
    finally:
        cur.close()
        conn.close()

    return render_template("edit_comment.html", comment_id=comment_id, body=body,
                           error=error, csrf_token=form_token())


@bp.route("/account/comment/<int:comment_id>/delete", methods=["POST"])
@login_required
def delete_comment(comment_id):
    if not token_ok():
        flash("Your form expired. Please try again.")
        return redirect(url_for("account.account"))
    error = run_procedure("sp_delete_comment", (comment_id, session["user_id"]))
    flash(error or "Comment deleted.")
    return redirect(url_for("account.account"))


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



def procedure_status(error):
    if error == "Comment not found":
        return 404
    if error.startswith("Only "):
        return 403
    return 400


@api.route("/comments/<int:comment_id>", methods=["PUT"])
@api_login_required
def api_update_comment(comment_id):
    data = json_body()
    if data is None:
        return jsonify(error="Send a JSON object."), 415
    if not 1 <= comment_id <= MAX_ID:
        return jsonify(error="Comment not found"), 404
    body = data.get("body")
    body = body.strip() if isinstance(body, str) else ""
    if len(body.encode("utf-8")) > 65535:
        return jsonify(error="Your comment is too long. Please shorten it."), 400

    error = run_procedure("sp_update_comment", (comment_id, session["user_id"], body))
    if error is not None:
        return jsonify(error=error), procedure_status(error)
    return jsonify(message="Comment updated.")


@api.route("/comments/<int:comment_id>", methods=["DELETE"])
@api_login_required
def api_delete_comment(comment_id):
    if json_body() is None:
        return jsonify(error="Send a JSON object."), 415
    if not 1 <= comment_id <= MAX_ID:
        return jsonify(error="Comment not found"), 404

    error = run_procedure("sp_delete_comment", (comment_id, session["user_id"]))
    if error is not None:
        return jsonify(error=error), procedure_status(error)
    return jsonify(message="Comment deleted.")
