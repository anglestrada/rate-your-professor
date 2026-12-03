"""Requests for new professors and courses (#23).

Logged-in users ask for a professor or course that isn't listed yet.
Admins approve a request, which creates the professor or course row, or
reject it with a reason.
"""

import re

import mariadb
from better_profanity import profanity
from flask import (Blueprint, abort, flash, redirect, render_template, request,
                   session, url_for)

from .auth import admin_required, login_required

bp = Blueprint("submissions", __name__)

# Must match the ENUM on submission.submission_type in sql/tables.sql
TYPES = ["professor", "course"]

# "CMPS 3420", "cmps3420", "CMPS-3420" -> ("CMPS", "3420")
CLASS_CODE = re.compile(r"^\s*([A-Za-z]+)\s*-?\s*([A-Za-z0-9]+)\s*$")


def departments(cur):
    cur.execute("SELECT dept_id, code, name FROM department ORDER BY code")
    return cur.fetchall()


def clean(field):
    return request.form.get(field, "").strip()


# --- Request a professor or course ------------------------------------------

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

        if kind not in TYPES:
            return show_form("Choose a professor or a course.")
        if dept is not None and dept not in {d["code"] for d in depts}:
            return show_form("Choose a department from the list.")

        if kind == "professor":
            if not prof_name:
                return show_form("Enter the professor's name.")
            if len(prof_name) > 100:
                return show_form("The name can be at most 100 characters.")
            if profanity.contains_profanity(prof_name):
                return show_form("Please enter the professor's real name.")
            class_code = None
        else:
            if not class_code:
                return show_form("Enter the course code, like CMPS 3420.")
            if len(class_code) > 20 or not CLASS_CODE.match(class_code):
                return show_form("Enter the course code like CMPS 3420.")
            prof_name = None

        cur.execute(
            "INSERT INTO submission"
            " (user_id, submission_type, submitted_prof_name, submitted_dept, submitted_class_code)"
            " VALUES (?, ?, ?, ?, ?)",
            (session["user_id"], kind, prof_name, dept, class_code),
        )
        conn.commit()
    finally:
        cur.close()
        conn.close()

    flash("Request sent. An admin will review it.")
    return redirect(url_for("test_conn"))


# --- Admin: review requests -------------------------------------------------

@bp.route("/admin/submissions")
@admin_required
def admin_list():
    from .app import get_db

    conn = get_db()
    cur = conn.cursor(dictionary=True)
    try:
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
        pending = cur.fetchall()
    finally:
        cur.close()
        conn.close()
    return render_template("admin_submissions.html", pending=pending)


def load_pending(cur, submission_id):
    """The request, or a 404 if it doesn't exist. None if already handled."""
    cur.execute("SELECT * FROM submission WHERE submission_id = ?", (submission_id,))
    sub = cur.fetchone()
    if sub is None:
        abort(404)
    if sub["status"] != "pending":
        return None
    return sub


def prefill(sub, depts):
    """Best guess at the approval form's fields, from what the user typed."""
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
        if values["dept_id"] not in {d["dept_id"] for d in depts}:
            return show_form(values, "Choose a department.")

        if sub["submission_type"] == "professor":
            if not values["first_name"] or not values["last_name"]:
                return show_form(values, "First and last name are both required.")
            if max(len(values["first_name"]), len(values["last_name"]), len(values["title"])) > 50:
                return show_form(values, "Names and title can be at most 50 characters.")
            insert = ("INSERT INTO professor (dept_id, first_name, last_name, title)"
                      " VALUES (?, ?, ?, ?)",
                      (values["dept_id"], values["first_name"], values["last_name"],
                       values["title"] or None))
        else:
            values["subject"] = values["subject"].upper()
            values["course_number"] = values["course_number"].upper()
            if not values["subject"] or not values["course_number"] or not values["title"]:
                return show_form(values, "Subject, number and title are all required.")
            if len(values["subject"]) > 10 or len(values["course_number"]) > 10:
                return show_form(values, "Subject and number can be at most 10 characters.")
            if len(values["title"]) > 150:
                return show_form(values, "The title can be at most 150 characters.")
            insert = ("INSERT INTO course (dept_id, subject, course_number, title)"
                      " VALUES (?, ?, ?, ?)",
                      (values["dept_id"], values["subject"], values["course_number"],
                       values["title"]))

        # One transaction: the new row and the status change are saved
        # together or not at all.
        try:
            cur.execute(*insert)
            cur.execute(
                "UPDATE submission SET status = 'approved', reviewed_at = NOW()"
                " WHERE submission_id = ? AND status = 'pending'",
                (submission_id,),
            )
            if cur.rowcount != 1:       # another admin got there first
                conn.rollback()
                flash("That request was already handled.")
                return redirect(url_for("submissions.admin_list"))
            conn.commit()
        except mariadb.IntegrityError as e:
            conn.rollback()
            if "uq_course_code" in str(e):
                return show_form(values, f"{values['subject']} {values['course_number']}"
                                         " is already in the database. Reject this request instead.")
            raise
        except Exception:
            conn.rollback()
            raise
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
    if not reason:
        flash("Give a reason to reject a request.")
        return redirect(url_for("submissions.admin_list"))
    if len(reason) > 255:
        flash("The reason can be at most 255 characters.")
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
