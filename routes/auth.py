"""Login, registration and profile pages (FR-1, FR-2) and the shared
login / permission helpers that every blueprint can use (NFR-1).

Responsible: Giray Saygı

Routes
    GET        /                     home: wardrobe if logged in, else login
    GET, POST  /register             create an account (Registered User)
    GET, POST  /login                log in with username or e-mail
    POST       /logout               log out
    GET        /profile              own profile + role history
    POST       /profile/email        change e-mail
    POST       /profile/password     change password
    POST       /profile/delete       delete own account (password needed)

Session contract (other blueprints read these keys):
    session["user_id"]   the logged-in user's id
    session["role"]      the role name, e.g. "Content Moderator"
    session["username"]

Shared helpers
    login_required             view decorator: redirect to /login
    permission_required(code)  view decorator: 403 unless the role has the
                               permission in RolePermission
    csrf_field()               Jinja helper: hidden CSRF token input that
                               every POST form in templates/ contains

CSRF protection (NFR-1)
    Every POST/PUT/PATCH/DELETE request must send the per-session token
    (form field "csrf_token" or header "X-CSRF-Token"); otherwise the
    request is rejected with 400 before the view runs (only the SELECT of
    load_logged_in_user, which reads the session user, runs earlier). The check is
    off while app.testing is True unless CSRF_ENABLED=True is set, so the
    route tests can post forms directly.
"""

import hmac
import re
import secrets
from functools import wraps
from urllib.parse import urlsplit

import psycopg2
from flask import (
    Blueprint, abort, current_app, flash, g, redirect, render_template,
    request, session, url_for,
)
from markupsafe import Markup
from psycopg2 import errors as pg_errors

from repositories import users as user_repo

auth_bp = Blueprint("auth", __name__)

USERNAME_RE = re.compile(r"^[A-Za-z0-9_.]{3,30}$")
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
MIN_PASSWORD_LENGTH = 8
MAX_PASSWORD_LENGTH = 72  # bcrypt uses at most 72 bytes


# ======================================================================
# Shared helpers (registered for the whole app)
# ======================================================================
@auth_bp.before_app_request
def load_logged_in_user():
    """Re-read the session user from the database on every request.

    * deleted or deactivated account -> logged out at once
    * role changed by an admin       -> session["role"] updated at once
    If the database cannot be reached, the session is kept as it is and
    the page itself reports the database error.
    """
    g.user = None
    user_id = session.get("user_id")
    if user_id is None:
        return None
    try:
        user = user_repo.get_session_user(user_id)
    except (psycopg2.Error, RuntimeError):
        g.user = {"user_id": user_id, "role": session.get("role"),
                  "username": session.get("username"), "permissions": []}
        return None

    if user is None or not user["is_active"]:
        session.clear()
        flash("Your session has ended because the account is no longer active.", "error")
        return None

    session["role"] = user["role_name"]
    session["username"] = user["username"]
    g.user = {"user_id": user["user_id"], "role": user["role_name"],
              "username": user["username"], "permissions": list(user["permissions"])}
    return None


@auth_bp.app_context_processor
def inject_current_user():
    user = getattr(g, "user", None)
    role = user["role"] if user else None
    return {
        "current_user": user,
        "is_moderator": role in ("Content Moderator", "Admin"),
        "is_admin": role == "Admin",
        "has_permission": lambda code: bool(user and code in user.get("permissions", ())),
        "has_endpoint": lambda name: name in current_app.view_functions,
    }


def _safe_next(target):
    """Only allow redirects inside this site (no open redirect)."""
    if not target:
        return None
    parts = urlsplit(target)
    if parts.scheme or parts.netloc or not target.startswith("/") or target.startswith("//"):
        return None
    return target


def login_required(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        if g.get("user") is None:
            next_url = request.full_path if request.query_string else request.path
            return redirect(url_for("auth.login", next=next_url))
        return view(*args, **kwargs)
    return wrapper


def permission_required(code):
    """403 unless the logged-in user's role has this permission."""
    def decorator(view):
        @wraps(view)
        @login_required
        def wrapper(*args, **kwargs):
            if code not in g.user["permissions"]:
                abort(403)
            return view(*args, **kwargs)
        return wrapper
    return decorator


def _start_session(user):
    session.clear()            # new session id after login
    session["user_id"] = user["user_id"]
    session["role"] = user["role_name"]
    session["username"] = user["username"]


def _password_problem(password, confirm):
    if len(password) < MIN_PASSWORD_LENGTH:
        return f"The password must be at least {MIN_PASSWORD_LENGTH} characters."
    if len(password.encode("utf-8")) > MAX_PASSWORD_LENGTH:
        return f"The password can be at most {MAX_PASSWORD_LENGTH} bytes."
    if password != confirm:
        return "The two passwords do not match."
    return None


def _unique_field(error):
    """Which UNIQUE constraint a UniqueViolation came from."""
    name = getattr(getattr(error, "diag", None), "constraint_name", "") or ""
    return "email" if "email" in name else "username"


# ======================================================================
# CSRF protection (whole app)
# ======================================================================
CSRF_SESSION_KEY = "_csrf_token"
CSRF_FORM_FIELD = "csrf_token"
CSRF_HEADER = "X-CSRF-Token"
UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


def get_csrf_token():
    """The token of the current session (created on first use)."""
    token = session.get(CSRF_SESSION_KEY)
    if not token:
        token = secrets.token_urlsafe(32)
        session[CSRF_SESSION_KEY] = token
    return token


def _csrf_enabled():
    return current_app.config.get("CSRF_ENABLED", not current_app.testing)


@auth_bp.before_app_request
def csrf_protect():
    """Reject state-changing requests that do not carry the session token."""
    if request.method not in UNSAFE_METHODS or not _csrf_enabled():
        return None
    expected = session.get(CSRF_SESSION_KEY)
    sent = request.form.get(CSRF_FORM_FIELD) or request.headers.get(CSRF_HEADER)
    if not expected or not sent or not hmac.compare_digest(expected, sent):
        current_app.logger.warning("CSRF check failed for %s %s", request.method, request.path)
        abort(400, description="This form has expired or was not sent from this site. "
                               "Go back, reload the page and try again.")
    return None


@auth_bp.app_context_processor
def inject_csrf_helpers():
    def csrf_field():
        return Markup('<input type="hidden" name="%s" value="%s">'
                      % (CSRF_FORM_FIELD, get_csrf_token()))
    return {"csrf_token": get_csrf_token, "csrf_field": csrf_field}


# ======================================================================
# Error pages
# ======================================================================
@auth_bp.app_errorhandler(400)
def bad_request(error):
    message = getattr(error, "description", None) or "The request could not be processed."
    return render_template("error.html", code=400, message=message), 400


@auth_bp.app_errorhandler(403)
def forbidden(error):
    return render_template("error.html", code=403,
                           message="You do not have permission to open this page."), 403


@auth_bp.app_errorhandler(psycopg2.OperationalError)
@auth_bp.app_errorhandler(RuntimeError)
def database_unavailable(error):
    current_app.logger.exception("Database unavailable")
    return render_template("error.html", code=503,
                           message="The database is not reachable right now."), 503


@auth_bp.app_errorhandler(404)
def not_found(error):
    return render_template("error.html", code=404, message="Page not found."), 404


# ======================================================================
# Routes
# ======================================================================
@auth_bp.get("/")
def home():
    if g.get("user") is None:
        return redirect(url_for("auth.login"))
    if "items.list_items" in current_app.view_functions:
        return redirect(url_for("items.list_items"))
    return redirect(url_for("auth.profile"))


@auth_bp.route("/register", methods=["GET", "POST"])
def register():
    if g.get("user") is not None:
        return redirect(url_for("auth.home"))
    form = {"username": "", "email": ""}
    errors = {}
    if request.method == "POST":
        form["username"] = request.form.get("username", "").strip()
        form["email"] = request.form.get("email", "").strip()
        password = request.form.get("password", "")
        confirm = request.form.get("confirm", "")

        if not USERNAME_RE.match(form["username"]):
            errors["username"] = "3-30 characters: letters, digits, '_' or '.'."
        if len(form["email"]) > 254 or not EMAIL_RE.match(form["email"]):
            errors["email"] = "Enter a valid e-mail address."
        problem = _password_problem(password, confirm)
        if problem:
            errors["password"] = problem

        if not errors:
            try:
                user_repo.create_user(form["username"], form["email"], password)
            except pg_errors.UniqueViolation as error:
                field = _unique_field(error)
                errors[field] = f"This {'e-mail' if field == 'email' else 'username'} is already registered."
            except pg_errors.CheckViolation:
                errors["email"] = "The username or e-mail was rejected by the database."
            else:
                flash("Your account is ready. You can log in now.", "success")
                return redirect(url_for("auth.login"))
    return render_template("auth/register.html", form=form, errors=errors), (
        400 if errors else 200)


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    next_url = _safe_next(request.values.get("next"))
    if g.get("user") is not None:
        return redirect(next_url or url_for("auth.home"))
    login_value = ""
    error = None
    if request.method == "POST":
        login_value = request.form.get("login", "").strip()
        password = request.form.get("password", "")
        if not login_value or not password:
            error = "Enter your username or e-mail and your password."
        else:
            user, problem = user_repo.authenticate(login_value, password)
            if problem == "inactive":
                error = "This account has been deactivated. Please contact an admin."
            elif user is None:
                error = "Wrong username / e-mail or password."
            else:
                _start_session(user)
                flash(f"Welcome, {user['username']}.", "success")
                return redirect(next_url or url_for("auth.home"))
    return render_template("auth/login.html", login_value=login_value, error=error,
                           next_url=next_url), (401 if error else 200)


@auth_bp.post("/logout")
def logout():
    session.clear()
    flash("You have been logged out.", "success")
    return redirect(url_for("auth.login"))


@auth_bp.get("/profile")
@login_required
def profile():
    user = user_repo.get_user(g.user["user_id"])
    history = user_repo.get_role_history(g.user["user_id"])
    return render_template("auth/profile.html", user=user, history=history)


@auth_bp.post("/profile/email")
@login_required
def change_email():
    new_email = request.form.get("email", "").strip()
    if len(new_email) > 254 or not EMAIL_RE.match(new_email):
        flash("Enter a valid e-mail address.", "error")
    else:
        try:
            user_repo.update_email(g.user["user_id"], new_email)
        except pg_errors.UniqueViolation:
            flash("This e-mail is already used by another account.", "error")
        else:
            flash("Your e-mail has been updated.", "success")
    return redirect(url_for("auth.profile"))


@auth_bp.post("/profile/password")
@login_required
def change_password():
    current = request.form.get("current_password", "")
    new = request.form.get("new_password", "")
    confirm = request.form.get("confirm", "")
    if not user_repo.verify_password(g.user["user_id"], current):
        flash("Your current password is wrong.", "error")
    elif _password_problem(new, confirm):
        flash(_password_problem(new, confirm), "error")
    else:
        user_repo.update_password(g.user["user_id"], new)
        flash("Your password has been changed.", "success")
    return redirect(url_for("auth.profile"))


@auth_bp.post("/profile/delete")
@login_required
def delete_account():
    if not user_repo.verify_password(g.user["user_id"], request.form.get("password", "")):
        flash("Your password is wrong; the account was not deleted.", "error")
        return redirect(url_for("auth.profile"))
    try:
        user_repo.delete_user(g.user["user_id"])
    except user_repo.UserRuleError as error:
        flash(str(error), "error")
        return redirect(url_for("auth.profile"))
    session.clear()
    flash("Your account and all of its data have been deleted.", "success")
    return redirect(url_for("auth.login"))
