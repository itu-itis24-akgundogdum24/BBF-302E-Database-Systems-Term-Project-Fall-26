"""Reference-data management (FR-4) and wardrobe summary (Q-01).

Responsible: Mehmet Ali Türkoğlu

Routes
    GET   /catalog                                  list categories, brands, seasons
    POST  /catalog/<resource>/create                add a value
    POST  /catalog/<resource>/<id>/update           rename (category: also move)
    POST  /catalog/<resource>/<id>/active           deactivate / reactivate
    POST  /catalog/<resource>/<id>/delete           delete permanently
    GET   /wardrobe/summary[?format=json]           Q-01 ROLLUP summary

Access control (NFR-1) comes from the database, not from role names:
routes/auth.py loads the logged-in user's permissions from RolePermission on
every request, and permission_required() answers 403 when a code is missing.
    manage_reference_data   Content Moderator, Admin   (view, add, edit, deactivate)
    delete_reference_data   Admin                      (permanent delete)
A guest is redirected to /login by login_required.
"""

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
    url_for,
)
from psycopg2 import errors as pg_errors

from db import get_db_connection
from queries import catalog as catalog_queries
from queries.wardrobe import get_wardrobe_summary, group_wardrobe_summary
from routes.auth import login_required, permission_required

MANAGE_REFERENCE_DATA = "manage_reference_data"
DELETE_REFERENCE_DATA = "delete_reference_data"

catalog_bp = Blueprint("catalog", __name__)
RESOURCES = {
    "category": {"label": "Categories", "singular": "Category", "max_length": 50},
    "brand": {"label": "Brands", "singular": "Brand", "max_length": 80},
    "season": {"label": "Seasons", "singular": "Season", "max_length": 20},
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
@permission_required(MANAGE_REFERENCE_DATA)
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
@permission_required(MANAGE_REFERENCE_DATA)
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
@permission_required(MANAGE_REFERENCE_DATA)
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
@permission_required(MANAGE_REFERENCE_DATA)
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
@permission_required(DELETE_REFERENCE_DATA)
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
@login_required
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
    grand_total, parents = group_wardrobe_summary(rows)
    return render_template("wardrobe/summary.html", rows=rows,
                           grand_total=grand_total, parents=parents)
