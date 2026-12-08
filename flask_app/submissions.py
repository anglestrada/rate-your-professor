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

# Same values and spelling as the term.season ENUM
SEASONS = ("Spring", "Summer", "Fall", "Winter")
# "fall 2025", "FALL2025", "Fall-2025", "2025 fall"
TERM_TEXT = re.compile(r"^\s*(?:([A-Za-z]+)\s*[-/,]?\s*(\d{4})|(\d{4})\s*[-/,]?\s*([A-Za-z]+))\s*$")
MAX_TERMS = 20


def parse_terms(entries):
    """Turn what the student typed into (season, year) pairs.

    Any capitalization works: "fAll 2025" becomes ("Fall", 2025), matching
    the term.season ENUM. Returns (terms, None) with duplicates removed, or
    (None, error) naming the first entry that isn't a real semester.
    """
    if not isinstance(entries, list) or not all(isinstance(e, str) for e in entries):
        return None, "Enter the semesters as a list, like Fall 2025."
    by_upper = {season.upper(): season for season in SEASONS}
    terms = []
    for entry in entries:
        if not entry.strip():
            continue
        match = TERM_TEXT.match(entry)
        if match is None:
            return None, f"\"{entry.strip()}\" isn't a semester. Use a season and year, like Fall 2025."
        word = (match.group(1) or match.group(4)).upper()
        year = int(match.group(2) or match.group(3))
        if word not in by_upper:
            return None, (f"\"{entry.strip()}\" isn't a semester. "
                          "The season must be Spring, Summer, Fall or Winter.")
        if not 1970 <= year <= 2100:  # same limits as term's chk_term_year
            return None, f"\"{entry.strip()}\" has a year outside 1970 to 2100."
        term = (by_upper[word], year)
        if term not in terms:
            terms.append(term)
    if len(terms) > MAX_TERMS:
        return None, f"Add at most {MAX_TERMS} semesters."
    return terms, None


def term_label(term):
    return f"{term[0]} {term[1]}"


def split_class_code(class_code):
    """"cmps-3420" -> ("CMPS", "3420"), or None if it isn't a course code."""
    match = CLASS_CODE.match(class_code or "")
    return (match.group(1).upper(), match.group(2).upper()) if match else None


def course_request_error(cur, class_code, prof_id, professor_name):
    """Rules about whether the requested course is already on the site.

    From a professor's page (prof_id set), the course must already exist and
    not be listed for that professor yet; approving links it to them.
    From the Request page (no prof_id), the course must not exist yet;
    approving adds it.
    """
    subject, number = split_class_code(class_code)
    code = f"{subject} {number}"
    course = find_course(cur, subject, number)
    if prof_id is None:
        if course is not None:
            return (f"{code} is already on the site. To add it to a professor, "
                    "open their page and choose Add a Course.")
        return None
    if course is None:
        return (f"{code} isn't on the site yet. Request the course itself from "
                "the Request page first, then add it to this professor.")
    if professor_teaches(cur, prof_id, course["course_id"]):
        return f"{professor_name} already has {code} listed."
    return None


def find_professor(cur, first_name, last_name):
    cur.execute(
        "SELECT prof_id FROM professor WHERE first_name = ? AND last_name = ?",
        (first_name, last_name),
    )
    return cur.fetchone()


def professor_request_error(cur, prof_name):
    cur.execute(
        "SELECT CONCAT(first_name, ' ', last_name) AS name FROM professor"
        " WHERE CONCAT(first_name, ' ', last_name) = ?",
        (prof_name,),
    )
    professor = cur.fetchone()
    if professor is not None:
        return f"{professor['name']} is already on the site."
    return None


def pending_request_error(cur, kind, prof_name, class_code, prof_id):
    if kind == "professor":
        cur.execute(
            "SELECT 1 FROM submission WHERE status = 'pending'"
            " AND submission_type = 'professor'"
            " AND TRIM(REGEXP_REPLACE(submitted_prof_name, '(*UCP)[[:space:]]+', ' ')) = ?",
            (prof_name,),
        )
    else:
        subject, number = split_class_code(class_code)
        cur.execute(
            "SELECT 1 FROM submission WHERE status = 'pending'"
            " AND submission_type = 'course'"
            " AND REPLACE(REPLACE(UPPER(submitted_class_code), ' ', ''), '-', '') = ?"
            " AND submitted_prof_id <=> ?",
            (subject + number, prof_id),
        )
    if cur.fetchone() is not None:
        return "That request was already sent and is waiting for an admin."
    return None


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


def save_submission(conn, cur, user_id, kind, prof_name, class_code, dept,
                    prof_id=None, terms=()):
    """Save a checked request. Only the field for its type is kept.

    A course request can name the professor (prof_id) and the semesters
    they taught it (terms); those are saved together with the request.
    """
    if kind == "professor":
        class_code = None
        prof_id, terms = None, ()
    else:
        prof_name = None
    try:
        if prof_id is None:
            cur.execute(
                "INSERT INTO submission"
                " (user_id, submission_type, submitted_prof_name, submitted_dept, submitted_class_code)"
                " VALUES (?, ?, ?, ?, ?)",
                (user_id, kind, prof_name, dept, class_code),
            )
        else:
            cur.execute(
                "INSERT INTO submission"
                " (user_id, submission_type, submitted_prof_name, submitted_dept,"
                " submitted_class_code, submitted_prof_id)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                (user_id, kind, prof_name, dept, class_code, prof_id),
            )
        submission_id = cur.lastrowid
        for season, year in terms:
            cur.execute(
                "INSERT INTO submission_term (submission_id, season, term_year) VALUES (?, ?, ?)",
                (submission_id, season, year),
            )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return submission_id


def check_and_save_submission(conn, cur, user_id, kind, prof_name, class_code, dept,
                              prof_id=None, professor_name=None, terms=()):
    if kind == "professor":
        # Serialize the check and insert within this database. The request
        # closes the connection (and releases its advisory lock) in finally.
        cur.execute(
            "SELECT GET_LOCK(CONCAT('ryp.', SHA2(CONCAT(DATABASE(), ':professor-request'), 224)), 5)"
            " AS acquired"
        )
        if cur.fetchone()["acquired"] != 1:
            return None, "Requests are busy. Please try again.", 503
        # Validation may have opened a snapshot before another request committed.
        conn.rollback()
        error = professor_request_error(cur, prof_name)
    else:
        error = course_request_error(cur, class_code, prof_id, professor_name)

    if error is None:
        error = pending_request_error(cur, kind, prof_name, class_code, prof_id)
    if error is not None:
        return None, error, 409

    submission_id = save_submission(conn, cur, user_id, kind, prof_name, class_code, dept,
                                    prof_id=prof_id, terms=terms)
    return submission_id, None, 201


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
        prof_name = " ".join(clean("prof_name").split())
        class_code = clean("class_code")
        dept = clean("dept") or None

        error = submission_error(kind, prof_name, class_code, dept,
                                 {d["code"] for d in depts})
        if error is not None:
            return show_form(error)
        _, error, status = check_and_save_submission(
            conn, cur, session["user_id"], kind, prof_name, class_code, dept,
        )
        if error is not None:
            return show_form(error), 503 if status == 503 else 200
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
    prof_name = " ".join(text("prof_name").split())
    class_code = text("class_code")
    dept = text("dept") or None

    # Optional for a course: which professor taught it, and when
    prof_id, terms = None, []
    if kind == "course" and data.get("prof_id") not in (None, ""):
        prof_id = api_number(data.get("prof_id"))
        if prof_id is None:
            return jsonify(error="That professor doesn't exist."), 400
        terms, error = parse_terms(data.get("terms", []))
        if error is not None:
            return jsonify(error=error), 400
        if not terms:
            return jsonify(error="Add at least one semester this professor taught the course."), 400

    conn = get_db()
    cur = conn.cursor(dictionary=True)
    try:
        error = submission_error(kind, prof_name, class_code, dept,
                                 {d["code"] for d in departments(cur)})
        if error is not None:
            return jsonify(error=error), 400
        professor_name = None
        if prof_id is not None:
            cur.execute("SELECT first_name, last_name FROM professor WHERE prof_id = ?", (prof_id,))
            professor = cur.fetchone()
            if professor is None:
                return jsonify(error="That professor doesn't exist."), 400
            professor_name = f"{professor['first_name']} {professor['last_name']}"
        submission_id, error, status = check_and_save_submission(
            conn, cur, session["user_id"], kind, prof_name, class_code, dept,
            prof_id=prof_id, professor_name=professor_name, terms=terms,
        )
        if error is not None:
            return jsonify(error=error), status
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
               u.username, s.submitted_prof_id,
               p.first_name AS prof_first_name, p.last_name AS prof_last_name,
               (SELECT GROUP_CONCAT(CONCAT(st.season, ' ', st.term_year)
                                    ORDER BY st.term_year,
                                             FIELD(st.season, 'Spring', 'Summer', 'Fall', 'Winter')
                                    SEPARATOR ', ')
                FROM submission_term AS st
                WHERE st.submission_id = s.submission_id) AS terms
        FROM submission AS s
        JOIN users AS u ON u.user_id = s.user_id
        LEFT JOIN professor AS p ON p.prof_id = s.submitted_prof_id
        WHERE s.status = 'pending'
        ORDER BY s.created_at, s.submission_id
        """
    )
    return cur.fetchall()


def get_submission(cur, submission_id):
    """The request, plus its professor's name and semesters for a course request."""
    cur.execute(
        """
        SELECT s.*, p.first_name AS prof_first_name, p.last_name AS prof_last_name,
               p.dept_id AS prof_dept_id
        FROM submission AS s
        LEFT JOIN professor AS p ON p.prof_id = s.submitted_prof_id
        WHERE s.submission_id = ?
        """,
        (submission_id,),
    )
    sub = cur.fetchone()
    if sub is None:
        return None
    sub["terms"] = []
    if sub.get("submitted_prof_id") is not None:
        cur.execute(
            """
            SELECT season, term_year FROM submission_term
            WHERE submission_id = ?
            ORDER BY term_year, FIELD(season, 'Spring', 'Summer', 'Fall', 'Winter')
            """,
            (submission_id,),
        )
        sub["terms"] = [(row["season"], row["term_year"]) for row in cur.fetchall()]
    return sub


def find_course(cur, subject, course_number, lock=False):
    """The course with this code (uq_course_code), or None."""
    query = "SELECT course_id, dept_id, title FROM course WHERE subject = ? AND course_number = ?"
    if lock:
        query += " FOR UPDATE"
    cur.execute(query, (subject, course_number))
    return cur.fetchone()


def professor_teaches(cur, prof_id, course_id):
    cur.execute(
        "SELECT 1 AS found FROM teaching WHERE prof_id = ? AND course_id = ? LIMIT 1",
        (prof_id, course_id),
    )
    return cur.fetchone() is not None


def approval_plan(cur, sub, subject, course_number):
    """What approving a course request for a professor will do, for the admin page."""
    if sub["submission_type"] != "course" or sub.get("submitted_prof_id") is None:
        return None
    course = find_course(cur, subject, course_number) if subject and course_number else None
    teaches = course is not None and professor_teaches(cur, sub["submitted_prof_id"], course["course_id"])
    return {
        "professor": f"{sub['prof_first_name']} {sub['prof_last_name']}",
        "terms": [term_label(t) for t in sub["terms"]],
        "course_exists": course is not None,
        "already_teaches": teaches,
    }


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


def link_course_to_professor(cur, sub, insert, values):
    """For a course request that names a professor. Returns the success message.

    The course is added unless it already exists. If the professor doesn't
    teach it yet, one teaching row is added per requested semester (adding
    missing term rows first). If they already teach it, nothing changes.
    """
    prof_id = sub["submitted_prof_id"]
    professor = f"{sub['prof_first_name']} {sub['prof_last_name']}"
    code = f"{values['subject']} {values['course_number']}"

    course = find_course(cur, values["subject"], values["course_number"], lock=True)
    if course is None:
        cur.execute(*insert)
        course_id, added = cur.lastrowid, True
    else:
        course_id, added = course["course_id"], False

    if professor_teaches(cur, prof_id, course_id):
        return f"{professor} already teaches {code}, so nothing was added."

    for season, year in sub["terms"]:
        cur.execute("SELECT term_id FROM term WHERE season = ? AND term_year = ?", (season, year))
        term = cur.fetchone()
        if term is None:
            cur.execute("INSERT INTO term (season, term_year) VALUES (?, ?)", (season, year))
            term_id = cur.lastrowid
        else:
            term_id = term["term_id"]
        # modality uses its default, In-Person
        cur.execute(
            "INSERT INTO teaching (prof_id, course_id, term_id) VALUES (?, ?, ?)",
            (prof_id, course_id, term_id),
        )
    terms = ", ".join(term_label(t) for t in sub["terms"])
    first = f"Added {code} and linked it" if added else f"{code} already existed, so it was linked"
    return f"{first} to {professor} for {terms}."


def save_approval(conn, cur, sub, insert, values):
    """Add the professor or course and mark the request approved, together.

    Returns ("ok", message) when saved, ("handled", None) if someone else
    already handled it, or ("error", message) for a professor that already
    exists, or a course that already exists on a request that doesn't name
    a professor.
    """
    submission_id = sub["submission_id"]
    message = "Request approved and added."
    try:
        if sub["submission_type"] == "course" and sub.get("submitted_prof_id") is not None:
            message = link_course_to_professor(cur, sub, insert, values)
        elif (sub["submission_type"] == "professor"
                and find_professor(cur, values["first_name"], values["last_name"]) is not None):
            conn.rollback()
            return "error", (f"{values['first_name']} {values['last_name']}"
                             " is already in the database. Reject this request instead.")
        else:
            cur.execute(*insert)
        cur.execute(
            "UPDATE submission SET status = 'approved', reviewed_at = NOW()"
            " WHERE submission_id = ? AND status = 'pending'",
            (submission_id,),
        )
        if cur.rowcount != 1:  # someone else already handled it
            conn.rollback()
            return "handled", None
        conn.commit()
        return "ok", message
    except mariadb.IntegrityError as e:
        conn.rollback()
        if "uq_course_code" in str(e):
            return "error", (f"{values['subject']} {values['course_number']}"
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


def prefill(sub, depts, cur=None):
    dept_id = next((d["dept_id"] for d in depts if d["code"] == sub["submitted_dept"]), None)
    if sub["submission_type"] == "professor":
        first, _, last = sub["submitted_prof_name"].partition(" ")
        return {"first_name": first, "last_name": last.strip(), "title": "",
                "dept_id": dept_id}
    match = CLASS_CODE.match(sub["submitted_class_code"])
    subject, number = (match.group(1).upper(), match.group(2).upper()) if match else ("", "")
    if dept_id is None:
        dept_id = next((d["dept_id"] for d in depts if d["code"] == subject), None)
    if dept_id is None:
        dept_id = sub.get("prof_dept_id")
    title = ""
    # An existing course keeps its own title and department
    course = find_course(cur, subject, number) if cur is not None and subject and number else None
    if course is not None:
        title, dept_id = course["title"], course["dept_id"]
    return {"subject": subject, "course_number": number, "title": title, "dept_id": dept_id}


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
            return show_form(prefill(sub, depts, cur))

        values = {k: clean(k) for k in
                  ("first_name", "last_name", "title", "subject", "course_number")}
        try:
            values["dept_id"] = int(request.form.get("dept_id", ""))
        except ValueError:
            values["dept_id"] = None

        insert, error = approval_insert(sub, values, depts)
        if error is not None:
            return show_form(values, error)

        outcome, message = save_approval(conn, cur, sub, insert, values)
        if outcome == "handled":
            flash("That request was already handled.")
            return redirect(url_for("submissions.admin_list"))
        if outcome == "error":
            return show_form(values, message)
    finally:
        cur.close()
        conn.close()

    flash(message)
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
        values = prefill(sub, depts, cur)
        plan = approval_plan(cur, sub, values.get("subject"), values.get("course_number"))
    finally:
        cur.close()
        conn.close()
    sub = {**sub, "terms": [term_label(t) for t in sub["terms"]]}
    return jsonify(submission=json_rows([sub])[0], values=values,
                   departments=depts, plan=plan)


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
        outcome, message = save_approval(conn, cur, sub, insert, values)
    finally:
        cur.close()
        conn.close()
    if outcome == "handled":
        return jsonify(error="That request was already handled."), 409
    if outcome == "error":
        return jsonify(error=message, values=values), 409
    return jsonify(message=message)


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
