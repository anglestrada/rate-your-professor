"""JSON endpoints for the PHP pages.

PHP renders all the HTML and calls these from the server through
php/includes/flask.php. Every response is JSON, never a template.

POST routes only accept a JSON body. A cross-site HTML form can't send
application/json, so another site can't trick a browser into calling them.
"""

import functools
from datetime import date, datetime

from flask import Blueprint, jsonify, request, session

from .auth import (authenticate, create_user, registration_error,
                   start_session, CLASS_YEARS)

bp = Blueprint("api", __name__, url_prefix="/api")


def api_login_required(view):
    """Like auth.login_required, but answers with JSON instead of a redirect."""
    @functools.wraps(view)
    def wrapped(*args, **kwargs):
        if "user_id" not in session:
            return jsonify(error="Please log in first."), 401
        return view(*args, **kwargs)
    return wrapped


def api_admin_required(view):
    """Like auth.admin_required, but answers with JSON: 401 logged out, 403 not admin."""
    @functools.wraps(view)
    def wrapped(*args, **kwargs):
        if "user_id" not in session:
            return jsonify(error="Please log in first."), 401
        if session.get("user_type") != "admin":
            return jsonify(error="Only admins can do that."), 403
        return view(*args, **kwargs)
    return wrapped


def json_rows(rows):
    """Database rows as JSON-ready dicts, with dates as ISO 8601 text."""
    return [
        {key: value.isoformat() if isinstance(value, (date, datetime)) else value
         for key, value in row.items()}
        for row in rows
    ]


def current_user():
    if "user_id" not in session:
        return None
    return {
        "user_id": session["user_id"],
        "username": session["username"],
        "user_type": session["user_type"],
    }


def json_body():
    """Return the request's JSON object, or None if it isn't one."""
    if not request.is_json:
        return None
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else None


def text(data, key):
    value = data.get(key)
    return value if isinstance(value, str) else ""


@bp.route("/me")
def me():
    user = current_user()
    return jsonify(logged_in=user is not None, user=user)


@bp.route("/login", methods=["POST"])
def login():
    data = json_body()
    if data is None:
        return jsonify(error="Send a JSON object."), 415

    user, error = authenticate(text(data, "username").strip(), text(data, "password"))
    if error is not None:
        return jsonify(error=error), 401

    start_session(user)
    return jsonify(user=user)


@bp.route("/register", methods=["POST"])
def register():
    data = json_body()
    if data is None:
        return jsonify(error="Send a JSON object."), 415

    username = text(data, "username").strip()
    email = text(data, "email").strip()
    password = text(data, "password")
    confirm_password = text(data, "confirm_password")
    class_year = text(data, "class_year") or None

    error = registration_error(username, email, password, confirm_password, class_year)
    if error is not None:
        return jsonify(error=error), 400

    error = create_user(username, email, password, class_year)
    if error is not None:
        return jsonify(error=error), 409

    return jsonify(created=True), 201


@bp.route("/register/options")
def register_options():
    return jsonify(class_years=CLASS_YEARS)


@bp.route("/logout", methods=["POST"])
def logout():
    if json_body() is None:
        return jsonify(error="Send a JSON object."), 415
    session.clear()
    return jsonify(logged_in=False)
