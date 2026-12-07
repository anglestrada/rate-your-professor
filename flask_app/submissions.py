import re

import mariadb
from better_profanity import profanity
from flask import (Blueprint, abort, flash, jsonify, redirect, render_template,
                   request, session, url_for)

from .api import api_admin_required, api_login_required, json_body, json_rows
from .auth import admin_required, login_required

bp = Blueprint("submissions", __name__)
# JSON routes for the PHP pages, after submit() below
api = Blueprint("submissions_api", __name__, url_prefix="/api")

TYPES = ["professor", "course"]

# CMPS 3420, cmps3420, CMPS-3420
CLASS_CODE = re.compile(r"^\s*([A-Za-z]+)\s*-?\s*([A-Za-z0-9]+)\s*$")


def departments(cur):
    cur.execute("SELECT dept_id, code, dept_name AS name FROM department ORDER BY code")
    return cur.fetchall()


def clean(field):
    return request.form.get(field, "").strip()


def submission_error(kind, prof_name, class_code, dept, dept_codes):
    """Return an error message for an invalid request, or None.

    Shared by submit() and the JSON API so both apply the same rules.
    """
    if kind not in TYPES:
        return "Choose a professor or a course."
    if dept is not None and dept not in dept_codes:
        return "Choose a department from the list."

    if kind == "professor":
        if not prof_name:
            return "Enter the professor's name."
        if len(prof_name) > 100:
            return "The name can be at most 100 characters."
        if profanity.contains_profanity(prof_name):
            return "Please enter the professor's real name."
    else:
        if not class_code:
            return "Enter the course code, like CMPS 3420."
        if len(class_code) > 20 or not CLASS_CODE.match(class_code):
            return "Enter the course code like CMPS 3420."
    return None


def save_submission(conn, cur, user_id, kind, prof_name, class_code, dept):
    """Save a checked request. Only the field for its type is kept."""
    if kind == "professor":
        class_code = None
    else:
        prof_name = None
    cur.execute(
        "INSERT INTO submission"
        " (user_id, submission_type, submitted_prof_name, submitted_dept, submitted_class_code)"
        " VALUES (?, ?, ?, ?, ?)",
        (user_id, kind, prof_name, dept, class_code),
    )
    conn.commit()
    return cur.lastrowid


@bp.route("/submit", methods=["GET", "POST"])
@login_required
def submit():
    from .app import get_db

    conn = get_db()
    cur = conn.cursor(dictionary=True)
    try:
        depts = departments(cur)

        def show_form(error=None):
            return render_template("submit.html", departments=depts, error=error)

        if request.method == "GET":
            return show_form()

        kind = clean("submission_type")
        prof_name = clean("prof_name")
        class_code = clean("class_code")
        dept = clean("dept") or None

        error = submission_error(kind, prof_name, class_code, dept,
                                 {d["code"] for d in depts})
        if error is not None:
            return show_form(error)

        save_submission(conn, cur, session["user_id"], kind, prof_name, class_code, dept)
    finally:
        cur.close()
        conn.close()

    flash("Request sent. An admin will review it.")
    return redirect(url_for("test_conn"))


@api.route("/submissions/options")
def api_submission_options():
    from .app import get_db

    conn = get_db()
    cur = conn.cursor(dictionary=True)
    try:
        depts = [{"code": d["code"], "name": d["name"]} for d in departments(cur)]
    finally:
        cur.close()
        conn.close()
    return jsonify(types=TYPES, departments=depts)


@api.route("/submissions", methods=["POST"])
@api_login_required
def api_submit():
    from .app import get_db

    data = json_body()
    if data is None:
        return jsonify(error="Send a JSON object."), 415

    def text(key):
        value = data.get(key)
        return value.strip() if isinstance(value, str) else ""

    kind = text("submission_type")
    prof_name = text("prof_name")
    class_code = text("class_code")
    dept = text("dept") or None

    conn = get_db()
    cur = conn.cursor(dictionary=True)
    try:
        error = submission_error(kind, prof_name, class_code, dept,
                                 {d["code"] for d in departments(cur)})
        if error is not None:
            return jsonify(error=error), 400
        submission_id = save_submission(conn, cur, session["user_id"],
                                        kind, prof_name, class_code, dept)
    finally:
        cur.close()
        conn.close()

    return jsonify(submission_id=submission_id), 201


@bp.route("/admin/submissions")
@admin_required
def admin_list():
    from .app import get_db

    conn = get_db()
    cur = conn.cursor(dictionary=True)
    try:
        pending = load_pending_list(cur)
    finally:
        cur.close()
        conn.close()
    return render_template("admin_submissions.html", pending=pending)


def load_pending_list(cur):
    cur.execute(
        """
        SELECT s.submission_id, s.submission_type, s.submitted_prof_name,
               s.submitted_dept, s.submitted_class_code, s.created_at,
               u.username
        FROM submission AS s
        JOIN users AS u ON u.user_id = s.user_id
        WHERE s.status = 'pending'
        ORDER BY s.created_at, s.submission_id
        """
    )
    return cur.fetchall()


def get_submission(cur, submission_id):
    cur.execute("SELECT * FROM submission WHERE submission_id = ?", (submission_id,))
    return cur.fetchone()


def load_pending(cur, submission_id):
    # None if it was already approved or rejected
    sub = get_submission(cur, submission_id)
    if sub is None:
        abort(404)
    if sub["status"] != "pending":
        return None
    return sub


def approval_insert(sub, values, depts):
    """Check the admin's details for a request. Returns (insert, None) or (None, error).

    Upper-cases subject and course number in values, as the form shows them.
    Shared by approve() and the JSON API.
    """
    if values["dept_id"] not in {d["dept_id"] for d in depts}:
        return None, "Choose a department."

    if sub["submission_type"] == "professor":
        if not values["first_name"] or not values["last_name"]:
            return None, "First and last name are both required."
        if max(len(values["first_name"]), len(values["last_name"]), len(values["title"])) > 50:
            return None, "Names and title can be at most 50 characters."
        return ("INSERT INTO professor (dept_id, first_name, last_name, title)"
                " VALUES (?, ?, ?, ?)",
                (values["dept_id"], values["first_name"], values["last_name"],
                 values["title"] or None)), None

    values["subject"] = values["subject"].upper()
    values["course_number"] = values["course_number"].upper()
    if not values["subject"] or not values["course_number"] or not values["title"]:
        return None, "Subject, number and title are all required."
    if len(values["subject"]) > 10 or len(values["course_number"]) > 10:
        return None, "Subject and number can be at most 10 characters."
    if len(values["title"]) > 150:
        return None, "The title can be at most 150 characters."
    return ("INSERT INTO course (dept_id, subject, course_number, title)"
            " VALUES (?, ?, ?, ?)",
            (values["dept_id"], values["subject"], values["course_number"],
             values["title"])), None


def save_approval(conn, cur, submission_id, insert, values):
    """Add the professor or course and mark the request approved, together.

    Returns None when saved, "handled" if someone else already handled it,
    or the error message for a course that already exists.
    """
    try:
        cur.execute(*insert)
        cur.execute(
            "UPDATE submission SET status = 'approved', reviewed_at = NOW()"
            " WHERE submission_id = ? AND status = 'pending'",
            (submission_id,),
        )
        if cur.rowcount != 1:  # someone else already handled it
            conn.rollback()
            return "handled"
        conn.commit()
        return None
    except mariadb.IntegrityError as e:
        conn.rollback()
        if "uq_course_code" in str(e):
            return (f"{values['subject']} {values['course_number']}"
                    " is already in the database. Reject this request instead.")
        raise
    except Exception:
        conn.rollback()
        raise


def reject_reason_error(reason):
    if not reason:
        return "Give a reason to reject a request."
    if len(reason) > 255:
        return "The reason can be at most 255 characters."
    return None


def prefill(sub, depts):
    dept_id = next((d["dept_id"] for d in depts if d["code"] == sub["submitted_dept"]), None)
    if sub["submission_type"] == "professor":
        first, _, last = sub["submitted_prof_name"].partition(" ")
        return {"first_name": first, "last_name": last.strip(), "title": "",
                "dept_id": dept_id}
    match = CLASS_CODE.match(sub["submitted_class_code"])
    subject, number = (match.group(1).upper(), match.group(2).upper()) if match else ("", "")
    if dept_id is None:
        dept_id = next((d["dept_id"] for d in depts if d["code"] == subject), None)
    return {"subject": subject, "course_number": number, "title": "", "dept_id": dept_id}


@bp.route("/admin/submissions/<int:submission_id>/approve", methods=["GET", "POST"])
@admin_required
def approve(submission_id):
    from .app import get_db

    conn = get_db()
    cur = conn.cursor(dictionary=True)
    try:
        sub = load_pending(cur, submission_id)
        if sub is None:
            flash("That request was already handled.")
            return redirect(url_for("submissions.admin_list"))
        depts = departments(cur)

        def show_form(values, error=None):
            return render_template("approve.html", sub=sub, departments=depts,
                                   values=values, error=error)

        if request.method == "GET":
            return show_form(prefill(sub, depts))

        values = {k: clean(k) for k in
                  ("first_name", "last_name", "title", "subject", "course_number")}
        try:
            values["dept_id"] = int(request.form.get("dept_id", ""))
        except ValueError:
            values["dept_id"] = None

        insert, error = approval_insert(sub, values, depts)
        if error is not None:
            return show_form(values, error)

        outcome = save_approval(conn, cur, submission_id, insert, values)
        if outcome == "handled":
            flash("That request was already handled.")
            return redirect(url_for("submissions.admin_list"))
        if outcome is not None:
            return show_form(values, outcome)
    finally:
        cur.close()
        conn.close()

    flash("Request approved and added.")
    return redirect(url_for("submissions.admin_list"))


@bp.route("/admin/submissions/<int:submission_id>/reject", methods=["POST"])
@admin_required
def reject(submission_id):
    from .app import get_db

    reason = clean("reject_reason")
    error = reject_reason_error(reason)
    if error is not None:
        flash(error)
        return redirect(url_for("submissions.admin_list"))

    conn = get_db()
    cur = conn.cursor(dictionary=True)
    try:
        if load_pending(cur, submission_id) is None:
            flash("That request was already handled.")
            return redirect(url_for("submissions.admin_list"))
        cur.execute(
            "UPDATE submission SET status = 'rejected', reject_reason = ?, reviewed_at = NOW()"
            " WHERE submission_id = ? AND status = 'pending'",
            (reason, submission_id),
        )
        conn.commit()
    finally:
        cur.close()
        conn.close()

    flash("Request rejected.")
    return redirect(url_for("submissions.admin_list"))


# ---------------------------------------------------------------------------
# Admin JSON API for php/admin_requests.php and php/admin_approve.php.
# Uses the same checks as admin_list(), approve() and reject() above.
# ---------------------------------------------------------------------------

def api_number(value):
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    return number if 1 <= number <= 4294967295 else None


@api.route("/admin/submissions")
@api_admin_required
def api_admin_submissions():
    from .app import get_db

    conn = get_db()
    cur = conn.cursor(dictionary=True)
    try:
        pending = load_pending_list(cur)
    finally:
        cur.close()
        conn.close()
    return jsonify(pending=json_rows(pending))


@api.route("/admin/submissions/<int:submission_id>")
@api_admin_required
def api_admin_submission(submission_id):
    """A pending request with suggested values for the approve form."""
    from .app import get_db

    if api_number(submission_id) is None:
        return jsonify(error="That request doesn't exist."), 404
    conn = get_db()
    cur = conn.cursor(dictionary=True)
    try:
        sub = get_submission(cur, submission_id)
        if sub is None:
            return jsonify(error="That request doesn't exist."), 404
        if sub["status"] != "pending":
            return jsonify(error="That request was already handled."), 409
        depts = departments(cur)
    finally:
        cur.close()
        conn.close()
    return jsonify(submission=json_rows([sub])[0], values=prefill(sub, depts),
                   departments=depts)


@api.route("/admin/submissions/<int:submission_id>/approve", methods=["POST"])
@api_admin_required
def api_approve(submission_id):
    """Add the professor or course with the admin's details and approve the request."""
    from .app import get_db

    data = json_body()
    if data is None:
        return jsonify(error="Send a JSON object."), 415
    if api_number(submission_id) is None:
        return jsonify(error="That request doesn't exist."), 404
    values = {}
    for key in ("first_name", "last_name", "title", "subject", "course_number"):
        value = data.get(key)
        values[key] = value.strip() if isinstance(value, str) else ""
    values["dept_id"] = api_number(data.get("dept_id"))

    conn = get_db()
    cur = conn.cursor(dictionary=True)
    try:
        sub = get_submission(cur, submission_id)
        if sub is None:
            return jsonify(error="That request doesn't exist."), 404
        if sub["status"] != "pending":
            return jsonify(error="That request was already handled."), 409
        insert, error = approval_insert(sub, values, departments(cur))
        if error is not None:
            return jsonify(error=error, values=values), 400
        outcome = save_approval(conn, cur, submission_id, insert, values)
    finally:
        cur.close()
        conn.close()
    if outcome == "handled":
        return jsonify(error="That request was already handled."), 409
    if outcome is not None:
        return jsonify(error=outcome, values=values), 409
    return jsonify(message="Request approved and added.")


@api.route("/admin/submissions/<int:submission_id>/reject", methods=["POST"])
@api_admin_required
def api_reject(submission_id):
    from .app import get_db

    data = json_body()
    if data is None:
        return jsonify(error="Send a JSON object."), 415
    reason = data.get("reject_reason")
    reason = reason.strip() if isinstance(reason, str) else ""
    error = reject_reason_error(reason)
    if error is not None:
        return jsonify(error=error), 400
    if api_number(submission_id) is None:
        return jsonify(error="That request doesn't exist."), 404

    conn = get_db()
    cur = conn.cursor(dictionary=True)
    try:
        sub = get_submission(cur, submission_id)
        if sub is None:
            return jsonify(error="That request doesn't exist."), 404
        cur.execute(
            "UPDATE submission SET status = 'rejected', reject_reason = ?, reviewed_at = NOW()"
            " WHERE submission_id = ? AND status = 'pending'",
            (reason, submission_id),
        )
        handled = cur.rowcount != 1
        conn.commit()
    finally:
        cur.close()
        conn.close()
    if handled:
        return jsonify(error="That request was already handled."), 409
    return jsonify(message="Request rejected.")
