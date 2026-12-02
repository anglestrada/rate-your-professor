import functools
import string

import bcrypt
import mariadb
from better_profanity import profanity
from email_validator import validate_email, EmailNotValidError
from flask import (Blueprint, abort, flash, redirect, render_template, request,
                   session, url_for)

bp = Blueprint("auth", __name__)

# Must match the ENUM on users.class_year in sql/tables.sql
CLASS_YEARS = ["Freshman", "Sophomore", "Junior", "Senior", "Graduate"]

# One message for every failed login, so it never reveals whether the
# username exists
LOGIN_FAILED = "Incorrect username or password."

# Checked against when the username doesn't exist, so a failed login takes
# the same time either way and timing can't reveal real usernames either
DUMMY_HASH = bcrypt.hashpw(b"not-a-real-password", bcrypt.gensalt())


# --- Decorators (#10) -------------------------------------------------------
# Put these under @bp.route / @app.route on any page that needs a login:
#
#     @app.route("/review/new", methods=["GET", "POST"])
#     @login_required
#     def new_review():
#         user_id = session["user_id"]
#         ...

def login_required(view):
    """Send logged-out visitors to /login, then back to this page after."""
    @functools.wraps(view)
    def wrapped(*args, **kwargs):
        if "user_id" not in session:
            return redirect(url_for("auth.login", next=request.full_path.rstrip("?")))
        return view(*args, **kwargs)
    return wrapped


def admin_required(view):
    """Like login_required, but also refuses anyone who isn't an admin (403)."""
    @functools.wraps(view)
    def wrapped(*args, **kwargs):
        if "user_id" not in session:
            return redirect(url_for("auth.login", next=request.full_path.rstrip("?")))
        if session.get("user_type") != "admin":
            abort(403)
        return view(*args, **kwargs)
    return wrapped


def safe_next(target):
    """Only follow ?next= to a page on this site, never to another website."""
    if target and target.startswith("/") and not target.startswith("//"):
        return target
    return url_for("test_conn")


def password_matches(password, stored_hash):
    """bcrypt check that treats a malformed stored hash as a wrong password.

    The mock users in data.sql have placeholder hashes until #11, and bcrypt
    raises ValueError on those instead of returning False.
    """
    try:
        return bcrypt.checkpw(password.encode("utf-8"), stored_hash.encode("utf-8"))
    except ValueError:
        return False


# --- Register (#8) ----------------------------------------------------------


def show_form(error=None):
    """Render the register form, always with the class year options."""
    return render_template("register.html", class_years=CLASS_YEARS, error=error)


def check_email(email_address):
    """Check the email's format. No DNS lookup, so test addresses work."""
    try:
        validate_email(email_address, check_deliverability=False)
        return True
    except EmailNotValidError:
        return False


@bp.route("/register", methods=["GET", "POST"])
def register():
    from .app import get_db

    if request.method == "POST":
        username = request.form["username"].strip()
        email = request.form["email"].strip()
        password = request.form["password"]
        confirm_password = request.form.get("confirm_password", "")
        class_year = request.form.get("class_year") or None

        # Validate everything before touching the database
        if not username or len(username) > 30:
            return show_form("Username must be 1 to 30 characters.")
        if profanity.contains_profanity(username):
            return show_form("Please choose a different username.")
        if not check_email(email):
            return show_form("Please enter a valid email address.")
        if len(password) < 12:
            return show_form("Password must be at least 12 characters.")
        if not any(char.isupper() for char in password):
            return show_form("Password must include an uppercase letter.")
        if not any(char.isdigit() for char in password):
            return show_form("Password must include a number.")
        if not any(char in string.punctuation for char in password):
            return show_form("Password must include a special character.")
        if password != confirm_password:
            return show_form("Passwords don't match.")
        if class_year is not None and class_year not in CLASS_YEARS:
            return show_form("Please pick a class year from the list.")

        # Store a bcrypt hash, never the plain password
        password_hash = bcrypt.hashpw(
            password.encode("utf-8"), bcrypt.gensalt()
        ).decode("utf-8")

        conn = get_db()
        try:
            cur = conn.cursor()
            cur.execute(
                "INSERT INTO users (username, email, password_hash, class_year) "
                "VALUES (?, ?, ?, ?)",
                (username, email, password_hash, class_year),
            )
            conn.commit()
            flash("Account created. You can log in now.")
            return redirect(url_for("auth.login"))
        except mariadb.IntegrityError as e:
            # MariaDB error 1062 names the unique key that was violated
            if "uq_users_username" in str(e):
                return show_form("That username is taken.")
            if "uq_users_email" in str(e):
                return show_form("That email is already registered.")
            raise
        finally:
            conn.close()

    return show_form()


# --- Login and logout (#9) --------------------------------------------------

@bp.route("/login", methods=["GET", "POST"])
def login():
    from .app import get_db

    next_page = request.values.get("next", "")

    if request.method == "POST":
        username = request.form["username"].strip()
        password = request.form["password"]

        conn = get_db()
        try:
            cur = conn.cursor()
            cur.execute(
                "SELECT user_id, username, password_hash, user_type, user_status "
                "FROM users WHERE username = ?",
                (username,),
            )
            row = cur.fetchone()

            if row is None:
                bcrypt.checkpw(password.encode("utf-8"), DUMMY_HASH)  # same timing
                return render_template("login.html", error=LOGIN_FAILED, next=next_page)

            user_id, username, password_hash, user_type, user_status = row

            if not password_matches(password, password_hash):
                return render_template("login.html", error=LOGIN_FAILED, next=next_page)

            # Only reached with the right password, so naming the status is safe
            if user_status != "active":
                return render_template(
                    "login.html", next=next_page,
                    error=f"This account is {user_status}. Contact the site admins.",
                )

            cur.execute("UPDATE users SET last_login = NOW() WHERE user_id = ?", (user_id,))
            conn.commit()
        finally:
            conn.close()

        session.clear()  # drop anything from before logging in
        session["user_id"] = user_id
        session["user_type"] = user_type
        session["username"] = username
        return redirect(safe_next(next_page))

    return render_template("login.html", next=next_page)


@bp.route("/logout")
def logout():
    session.clear()
    flash("You've been logged out.")
    return redirect(url_for("test_conn"))
