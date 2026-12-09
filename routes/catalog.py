"""Reference-data management (FR-4) and wardrobe summary (Q-01)."""

import os
from functools import wraps

import psycopg2
from flask import (
    Blueprint,
    abort,
    current_app,
    flash,
    g,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from psycopg2 import errors as pg_errors

from db import get_db_connection
from queries import catalog as catalog_queries
from queries.wardrobe import get_wardrobe_summary
from repositories import users as user_repo
from routes.items import MODERATOR_ROLES, moderator_required

catalog_bp = Blueprint("catalog", __name__)
RESOURCES = {
    "category": {"label": "Categories", "singular": "Category", "max_length": 50},
    "brand": {"label": "Brands", "singular": "Brand", "max_length": 80},
    "season": {"label": "Seasons", "singular": "Season", "max_length": 20},
}


def _current_user():
    # routes/auth.py has already loaded and checked the session user.
    if getattr(g, "user", None) is not None:
        return g.user
    if session.get("user_id") is not None:
        return {
            "user_id": session["user_id"],
            "role": session.get("role") or session.get("role_name"),
        }

    dev_user_id = os.getenv("DEV_USER_ID", "").strip()
    if current_app.debug and dev_user_id.isdigit():
        user = user_repo.get_user(int(dev_user_id))
        if user and user["is_active"]:
            return {"user_id": user["user_id"], "role": user["role_name"]}
    return None


@catalog_bp.before_request
def require_login():
    g.user = _current_user()
    if g.user is None:
        abort(401, "Please sign in to access this page.")


def admin_required(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        if g.user["role"] != "Admin":
            abort(403, "Only an Admin can permanently delete reference data.")
        return view(*args, **kwargs)

    return wrapper


@catalog_bp.context_processor
def inject_user():
    user = getattr(g, "user", None)
    return {
        "current_user": user,
        "is_moderator": bool(user and user["role"] in MODERATOR_ROLES),
        "is_admin": bool(user and user["role"] == "Admin"),
    }


def _resource_or_404(resource):
    if resource not in RESOURCES:
        abort(404, "Unknown reference-data type.")
    return RESOURCES[resource]


def _catalog_url():
    return redirect(url_for("catalog.catalog_index"))


def _name_or_flash(resource):
    name = " ".join(request.form.get("name", "").split())
    max_length = RESOURCES[resource]["max_length"]
    if not name:
        flash("A name is required.", "error")
        return None
    if len(name) > max_length:
        flash(f"The name can be at most {max_length} characters.", "error")
        return None
    return name


def _parent_category_id():
    value = request.form.get("parent_category_id", "").strip()
    if not value:
        return None
    try:
        return int(value)
    except ValueError:
        flash("Choose a valid parent category.", "error")
        return False


def _flash_database_constraint(error):
    if isinstance(error, pg_errors.UniqueViolation):
        flash("That name is already in use for this reference data.", "error")
    elif isinstance(error, pg_errors.ForeignKeyViolation):
        flash(
            "This record is still referenced by other data and cannot be deleted.",
            "error",
        )
    elif isinstance(error, pg_errors.CheckViolation):
        constraint = getattr(getattr(error, "diag", None), "constraint_name", None)
        if constraint == "category_no_hierarchy_cycle":
            message = "A category cannot be moved below itself or one of its descendants."
        elif constraint == "category_not_own_parent":
            message = "A category cannot be its own parent."
        else:
            message = "The change violates a category or reference-data rule."
        flash(message, "error")


@catalog_bp.get("/catalog")
@moderator_required
def catalog_index():
    with get_db_connection() as connection:
        records = {
            resource: catalog_queries.list_reference_records(connection, resource)
            for resource in RESOURCES
        }
        active_categories = catalog_queries.list_active_categories(connection)
    return render_template(
        "catalog/index.html",
        resources=RESOURCES,
        records=records,
        active_categories=active_categories,
    )


@catalog_bp.post("/catalog/<resource>/create")
@moderator_required
def create_reference(resource):
    _resource_or_404(resource)
    name = _name_or_flash(resource)
    parent_id = _parent_category_id() if resource == "category" else None
    if name is None or parent_id is False:
        return _catalog_url()
    try:
        with get_db_connection() as connection:
            catalog_queries.create_reference_record(
                connection, resource, name, parent_id
            )
    except (pg_errors.UniqueViolation, pg_errors.CheckViolation) as error:
        _flash_database_constraint(error)
    except pg_errors.ForeignKeyViolation:
        flash("The selected parent category does not exist.", "error")
    else:
        flash(f"{RESOURCES[resource]['singular']} added.", "success")
    return _catalog_url()


@catalog_bp.post("/catalog/<resource>/<int:record_id>/update")
@moderator_required
def update_reference(resource, record_id):
    _resource_or_404(resource)
    name = _name_or_flash(resource)
    parent_id = _parent_category_id() if resource == "category" else None
    if name is None or parent_id is False:
        return _catalog_url()
    try:
        with get_db_connection() as connection:
            updated = catalog_queries.update_reference_record(
                connection, resource, record_id, name, parent_id
            )
    except (pg_errors.UniqueViolation, pg_errors.CheckViolation) as error:
        _flash_database_constraint(error)
    except pg_errors.ForeignKeyViolation:
        flash("The selected parent category does not exist.", "error")
    else:
        if updated is None:
            abort(404, "Reference data record not found.")
        flash(f"{RESOURCES[resource]['singular']} updated.", "success")
    return _catalog_url()


@catalog_bp.post("/catalog/<resource>/<int:record_id>/active")
@moderator_required
def set_reference_active(resource, record_id):
    _resource_or_404(resource)
    raw_value = request.form.get("is_active")
    if raw_value not in {"true", "false"}:
        abort(400, "Invalid active status.")
    with get_db_connection() as connection:
        updated = catalog_queries.set_reference_active(
            connection, resource, record_id, raw_value == "true"
        )
    if updated is None:
        abort(404, "Reference data record not found.")
    flash(
        "Reference data reactivated."
        if raw_value == "true"
        else "Reference data deactivated; existing records are preserved.",
        "success",
    )
    return _catalog_url()


@catalog_bp.post("/catalog/<resource>/<int:record_id>/delete")
@admin_required
def delete_reference(resource, record_id):
    _resource_or_404(resource)
    try:
        with get_db_connection() as connection:
            deleted = catalog_queries.delete_reference_record(
                connection, resource, record_id
            )
    except pg_errors.ForeignKeyViolation as error:
        _flash_database_constraint(error)
    else:
        if deleted is None:
            abort(404, "Reference data record not found.")
        flash(f"{RESOURCES[resource]['singular']} permanently deleted.", "success")
    return _catalog_url()


@catalog_bp.get("/wardrobe/summary")
def wardrobe_summary():
    try:
        with get_db_connection() as connection:
            rows = get_wardrobe_summary(connection, g.user["user_id"])
    except (psycopg2.Error, RuntimeError):
        current_app.logger.exception("Could not load Q-01 wardrobe summary")
        return "Database unavailable", 503

    for row in rows:
        if row["parent_cat_is_total"]:
            row["row_type"] = "grand_total"
        elif row["sub_cat_is_total"]:
            row["row_type"] = "parent_subtotal"
        elif row["brand_is_total"]:
            row["row_type"] = "category_subtotal"
        else:
            row["row_type"] = "detail"

    if request.args.get("format") == "json":
        return jsonify(rows=rows)
    return render_template("wardrobe/summary.html", rows=rows)
