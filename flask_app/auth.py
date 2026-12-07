import functools
import string

import bcrypt
import mariadb
from better_profanity import profanity
from email_validator import validate_email, EmailNotValidError
from flask import (Blueprint, abort, flash, redirect, render_template, request,
                   session, url_for)

bp = Blueprint("auth", __name__)

# same values as the users.class_year ENUM
CLASS_YEARS = ["Freshman", "Sophomore", "Junior", "Senior", "Graduate"]

# same message either way so it doesn't leak which usernames exist
LOGIN_FAILED = "Incorrect username or password."

# checked when the username doesn't exist so both cases take the same time
DUMMY_HASH = bcrypt.hashpw(b"not-a-real-password", bcrypt.gensalt())


def login_required(view):
    @functools.wraps(view)
    def wrapped(*args, **kwargs):
        if "user_id" not in session:
            return redirect(url_for("auth.login", next=request.full_path.rstrip("?")))
        return view(*args, **kwargs)
    return wrapped


def admin_required(view):
    @functools.wraps(view)
    def wrapped(*args, **kwargs):
        if "user_id" not in session:
            return redirect(url_for("auth.login", next=request.full_path.rstrip("?")))
        if session.get("user_type") != "admin":
            abort(403)
        return view(*args, **kwargs)
    return wrapped


def safe_next(target):
    # only redirect within this site
    if target and target.startswith("/") and not target.startswith("//"):
        # next is a path inside the app; add the app.php prefix if it's missing
        root = request.script_root
        if root and not target.startswith(root + "/"):
            target = root + target
        return target
    return url_for("test_conn")


def password_matches(password, stored_hash):
    # bcrypt raises ValueError on a malformed hash instead of returning False
    try:
        return bcrypt.checkpw(password.encode("utf-8"), stored_hash.encode("utf-8"))
    except ValueError:
        return False


def show_form(error=None):
    return render_template("register.html", class_years=CLASS_YEARS, error=error)


def check_email(email_address):
    # format only, no DNS lookup
    try:
        validate_email(email_address, check_deliverability=False)
        return True
    except EmailNotValidError:
        return False


<<<<<<< HEAD
@bp.route("/register", methods=["GET", "POST"])
def register():
    from .app import get_db

=======
# The helpers below are shared by the HTML routes in this file and the JSON
# routes in api.py, so both apply exactly the same rules.

def registration_error(username, email, password, confirm_password, class_year):
    """Return an error message for invalid sign-up details, or None."""
    if not username or len(username) > 30:
        return "Username must be 1 to 30 characters."
    if profanity.contains_profanity(username):
        return "Please choose a different username."
    if not check_email(email):
        return "Please enter a valid email address."
    if len(password) < 12:
        return "Password must be at least 12 characters."
    if not any(char.isupper() for char in password):
        return "Password must include an uppercase letter."
    if not any(char.isdigit() for char in password):
        return "Password must include a number."
    if not any(char in string.punctuation for char in password):
        return "Password must include a special character."
    if password != confirm_password:
        return "Passwords don't match."
    if class_year is not None and class_year not in CLASS_YEARS:
        return "Please pick a class year from the list."
    return None


def create_user(username, email, password, class_year):
    """Save a new account. Return None, or an error message for a duplicate."""
    from .app import get_db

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
        return None
    except mariadb.IntegrityError as e:
        # duplicate key error names the key
        if "uq_users_username" in str(e):
            return "That username is taken."
        if "uq_users_email" in str(e):
            return "That email is already registered."
        raise
    finally:
        conn.close()


def authenticate(username, password):
    """Check a login. Return (user, None) on success or (None, error message)."""
    from .app import get_db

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
            return None, LOGIN_FAILED

        user_id, username, password_hash, user_type, user_status = row

        if not password_matches(password, password_hash):
            return None, LOGIN_FAILED

        if user_status != "active":
            return None, f"This account is {user_status}. Contact the site admins."

        cur.execute("UPDATE users SET last_login = NOW() WHERE user_id = ?", (user_id,))
        conn.commit()
    finally:
        conn.close()

    return {"user_id": user_id, "username": username, "user_type": user_type}, None


def start_session(user):
    session.clear()  # drop anything from before logging in
    session["user_id"] = user["user_id"]
    session["user_type"] = user["user_type"]
    session["username"] = user["username"]


@bp.route("/register", methods=["GET", "POST"])
def register():
>>>>>>> local-updated
    if request.method == "POST":
        username = request.form["username"].strip()
        email = request.form["email"].strip()
        password = request.form["password"]
        confirm_password = request.form.get("confirm_password", "")
        class_year = request.form.get("class_year") or None

<<<<<<< HEAD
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
            # duplicate key error names the key
            if "uq_users_username" in str(e):
                return show_form("That username is taken.")
            if "uq_users_email" in str(e):
                return show_form("That email is already registered.")
            raise
        finally:
            conn.close()
=======
        error = registration_error(username, email, password, confirm_password, class_year)
        if error is None:
            error = create_user(username, email, password, class_year)
        if error is not None:
            return show_form(error)

        flash("Account created. You can log in now.")
        return redirect(url_for("auth.login"))
>>>>>>> local-updated

    return show_form()


@bp.route("/login", methods=["GET", "POST"])
def login():
<<<<<<< HEAD
    from .app import get_db

=======
>>>>>>> local-updated
    next_page = request.values.get("next", "")

    if request.method == "POST":
        username = request.form["username"].strip()
        password = request.form["password"]

<<<<<<< HEAD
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
=======
        user, error = authenticate(username, password)
        if error is not None:
            return render_template("login.html", error=error, next=next_page)

        start_session(user)
>>>>>>> local-updated
        return redirect(safe_next(next_page))

    return render_template("login.html", next=next_page)


@bp.route("/logout")
def logout():
    session.clear()
    flash("You've been logged out.")
    return redirect(url_for("test_conn"))
