"""Wardrobe pages (FR-6, FR-7) and the color palette page (FR-8).

Responsible: Hasan Basri Ayvat

Routes
    GET        /items                    wardrobe with filters (Q-02)
    GET, POST  /items/new                add an item (with photo upload)
    GET        /items/<id>               item details
    GET, POST  /items/<id>/edit          edit an item
    GET, POST  /items/<id>/delete        confirm and delete an item
    GET, POST  /colors                   color palette + usage (Q-08), add a color
    POST       /colors/<id>/edit         rename / recolor          (moderator)
    POST       /colors/<id>/active       deactivate / reactivate   (moderator)
    POST       /colors/<id>/delete       delete an unused color    (admin)

Login state: Giray's login stores session["user_id"] and session["role"]
(the role name). Until that page exists, a developer can put
DEV_USER_ID=<user id> into .env and run with FLASK_DEBUG=true to act as
that user. The shortcut is ignored when debug mode is off.
"""

import math
import os
import re
import uuid
from datetime import date
from decimal import Decimal, InvalidOperation
from functools import wraps

import psycopg2
from flask import (
    Blueprint, abort, current_app, flash, g, redirect, render_template,
    request, session, url_for,
)
from psycopg2 import errors as pg_errors

from repositories import clothing_items as item_repo
from repositories import colors as color_repo
from repositories import users as user_repo

items_bp = Blueprint("items", __name__)

MODERATOR_ROLES = {"Content Moderator", "Admin"}
MAX_PHOTO_BYTES = 5 * 1024 * 1024
PHOTO_EXTENSIONS = {"jpg": "jpg", "jpeg": "jpg", "png": "png", "webp": "webp"}
HEX_CODE = re.compile(r"^#[0-9A-Fa-f]{6}$")
MAX_PRICE = Decimal("99999999.99")  # NUMERIC(10,2)
MAX_PAGE = 100_000                   # keeps OFFSET far inside BIGINT

# (form field, label, required) for the five reference drop-downs.
REFERENCE_FIELDS = (
    ("category_id", "category", True),
    ("brand_id", "brand", False),
    ("color_id", "color", True),
    ("season_id", "season", True),
    ("occasion_id", "occasion", True),
)
SORT_LABELS = {
    "name": "Name (A-Z)",
    "newest": "Recently added",
    "price_asc": "Price (low to high)",
    "price_desc": "Price (high to low)",
}


# --------------------------------------------------------- login helpers
def _current_user():
    """{"user_id", "role"} of the logged-in user, or None."""
    # routes/auth.py has already loaded and checked the session user.
    if getattr(g, "user", None) is not None:
        return g.user
    if session.get("user_id") is not None:
        return {"user_id": session["user_id"],
                "role": session.get("role") or session.get("role_name")}

    dev_user_id = os.getenv("DEV_USER_ID", "").strip()
    if current_app.debug and dev_user_id.isdigit():
        user = user_repo.get_user(int(dev_user_id))
        if user and user["is_active"]:
            return {"user_id": user["user_id"], "role": user["role_name"]}
    return None


@items_bp.before_request
def require_login():
    """Every page of this blueprint needs a logged-in user (NFR-1)."""
    g.user = _current_user()
    if g.user is not None:
        return None
    for endpoint in ("auth.login", "login"):
        if endpoint in current_app.view_functions:
            next_url = request.full_path if request.query_string else request.path
            return redirect(url_for(endpoint, next=next_url))
    abort(401)


def moderator_required(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        if g.user["role"] not in MODERATOR_ROLES:
            abort(403)
        return view(*args, **kwargs)
    return wrapper


@items_bp.context_processor
def inject_user():
    user = getattr(g, "user", None)
    return {
        "current_user": user,
        "is_moderator": bool(user and user["role"] in MODERATOR_ROLES),
        "is_admin": bool(user and user["role"] == "Admin"),
    }


# --------------------------------------------------------- error pages
@items_bp.errorhandler(401)
@items_bp.errorhandler(403)
@items_bp.errorhandler(404)
def http_error(error):
    return render_template("items/error.html", code=error.code,
                           message=error.description), error.code


@items_bp.errorhandler(psycopg2.OperationalError)
@items_bp.errorhandler(RuntimeError)
def database_unavailable(error):
    current_app.logger.exception("Database unavailable")
    return render_template("items/error.html", code=503,
                           message="The database is not reachable right now."), 503


# --------------------------------------------------------- form helpers
def _to_int(value):
    try:
        return int(value) if value not in (None, "") else None
    except (TypeError, ValueError):
        return None


def _parse_item_form(form, options):
    """Validate the add/edit form. Returns (data, errors)."""
    data, errors = {}, {}

    name = " ".join(form.get("name", "").split())
    if not name:
        errors["name"] = "Name is required."
    elif len(name) > 100:
        errors["name"] = "Name can be at most 100 characters."
    data["name"] = name

    for field, label, required in REFERENCE_FIELDS:
        value = _to_int(form.get(field))
        if value is None:
            if required:
                errors[field] = f"Choose a {label}."
        elif value not in {option["id"] for option in options[field]}:
            errors[field] = f"Choose a valid {label}."
        data[field] = value

    size = form.get("size", "").strip() or None
    if size and len(size) > 10:
        errors["size"] = "Size can be at most 10 characters."
    data["size"] = size

    data["purchase_date"] = None
    raw_date = form.get("purchase_date", "").strip()
    if raw_date:
        try:
            purchase_date = date.fromisoformat(raw_date)
        except ValueError:
            errors["purchase_date"] = "Enter a valid date."
        else:
            if purchase_date > date.today():
                errors["purchase_date"] = "Purchase date cannot be in the future."
            data["purchase_date"] = purchase_date

    data["price"] = None
    raw_price = form.get("price", "").strip().replace(",", ".")
    if raw_price:
        try:
            price = Decimal(raw_price).quantize(Decimal("0.01"))
        except InvalidOperation:
            price = None
        if price is None or not price.is_finite():  # also rejects "NaN"
            errors["price"] = "Enter a number, e.g. 349.90."
        else:
            if price < 0:
                errors["price"] = "Price cannot be negative."
            elif price > MAX_PRICE:
                errors["price"] = "Price is too large."
            data["price"] = price

    return data, errors


def _photo_type(content):
    if content.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if content.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if content[:4] == b"RIFF" and content[8:12] == b"WEBP":
        return "webp"
    return None


def _read_photo(file_storage):
    """Check an uploaded photo (NFR-4). Returns (bytes, extension).

    Raises ValueError with a message for the form if the file is rejected.
    """
    filename = file_storage.filename or ""
    extension = PHOTO_EXTENSIONS.get(filename.rsplit(".", 1)[-1].lower()) if "." in filename else None
    if extension is None:
        raise ValueError("The photo must be a JPG, PNG or WEBP file.")
    content = file_storage.read(MAX_PHOTO_BYTES + 1)
    if len(content) > MAX_PHOTO_BYTES:
        raise ValueError("The photo can be at most 5 MB.")
    if _photo_type(content) != extension:
        raise ValueError("The file is not a valid JPG, PNG or WEBP image.")
    return content, extension


def _photo_folder():
    return os.path.join(current_app.static_folder, *item_repo.IMAGE_SUBDIR.split("/"))


def _save_photo(content, extension):
    os.makedirs(_photo_folder(), exist_ok=True)
    filename = f"{uuid.uuid4().hex}.{extension}"
    with open(os.path.join(_photo_folder(), filename), "wb") as photo:
        photo.write(content)
    return f"{item_repo.IMAGE_SUBDIR}/{filename}"


def _delete_photo_file(image_path):
    """Remove a photo from static/uploads/items/ (never anything else)."""
    prefix = item_repo.IMAGE_SUBDIR + "/"
    if not image_path or not image_path.startswith(prefix):
        return
    filename = image_path[len(prefix):]
    if not filename or os.path.basename(filename) != filename:
        return
    try:
        os.remove(os.path.join(_photo_folder(), filename))
    except FileNotFoundError:
        pass


def _delete_photo_if_unused(image_path):
    # Seeded items of different users can share one dataset photo.
    if image_path and not item_repo.image_in_use(image_path):
        _delete_photo_file(image_path)


def _owned_item_or_abort(item_id):
    item = item_repo.get_item(item_id)
    if item is None:
        abort(404, "This item does not exist.")
    if item["user_id"] != g.user["user_id"]:
        abort(403, "This item belongs to another user.")
    return item


def _render_item_form(mode, values, options, errors=None, item=None, status=200):
    return render_template("items/form.html", mode=mode, values=values, options=options,
                           errors=errors or {}, item=item,
                           today=date.today().isoformat()), status


# --------------------------------------------------------- wardrobe pages
@items_bp.get("/items")
def list_items():
    """The user's wardrobe with optional filters (FR-7, Q-02)."""
    filters = {field: _to_int(request.args.get(field)) for field, _, _ in REFERENCE_FIELDS}
    filters["name"] = request.args.get("name", "").strip()[:100]
    sort = request.args.get("sort", "name")
    if sort not in item_repo.SORT_ORDERS:
        sort = "name"
    page = min(max(_to_int(request.args.get("page")) or 1, 1), MAX_PAGE)

    items, total_count, total_value = item_repo.search_items(
        g.user["user_id"], filters, sort=sort, page=page)
    options = item_repo.list_reference_options(selected=filters)

    # Paging links keep the current filters. Only known keys are copied, so
    # url_for() never receives its own options such as _external.
    query_args = {key: value for key, value in filters.items() if value}
    if sort != "name":
        query_args["sort"] = sort
    return render_template(
        "items/list.html",
        items=items, total_count=total_count, total_value=total_value,
        filters=filters, sort=sort, sort_labels=SORT_LABELS, options=options,
        page=page, page_count=max(math.ceil(total_count / item_repo.PAGE_SIZE), 1),
        query_args=query_args,
        filtering=any(value for value in filters.values()),
    )


@items_bp.route("/items/new", methods=["GET", "POST"])
def create_item():
    """Add a clothing item (FR-6)."""
    options = item_repo.list_reference_options()
    if request.method == "GET":
        return _render_item_form("create", {}, options)

    data, errors = _parse_item_form(request.form, options)
    photo = request.files.get("photo")
    content = extension = None
    if photo and photo.filename:
        try:
            content, extension = _read_photo(photo)
        except ValueError as error:
            errors["photo"] = str(error)
    if errors:
        return _render_item_form("create", request.form, options, errors, status=422)

    data["image_path"] = _save_photo(content, extension) if content else None
    try:
        item_id = item_repo.create_item(g.user["user_id"], data)
    except psycopg2.Error:
        _delete_photo_file(data["image_path"])  # no orphan files
        raise
    flash(f"“{data['name']}” was added to your wardrobe.", "success")
    return redirect(url_for("items.item_detail", item_id=item_id))


@items_bp.get("/items/<int:item_id>")
def item_detail(item_id):
    return render_template("items/detail.html", item=_owned_item_or_abort(item_id))


@items_bp.route("/items/<int:item_id>/edit", methods=["GET", "POST"])
def edit_item(item_id):
    """Edit an item of the logged-in user (FR-6)."""
    item = _owned_item_or_abort(item_id)
    options = item_repo.list_reference_options(selected=item)
    if request.method == "GET":
        return _render_item_form("edit", item, options, item=item)

    data, errors = _parse_item_form(request.form, options)
    photo = request.files.get("photo")
    content = extension = None
    if photo and photo.filename:
        try:
            content, extension = _read_photo(photo)
        except ValueError as error:
            errors["photo"] = str(error)
    if errors:
        return _render_item_form("edit", request.form, options, errors, item=item, status=422)

    old_path = item["image_path"]
    if content:
        data["image_path"] = _save_photo(content, extension)
    elif request.form.get("remove_photo"):
        data["image_path"] = None
    else:
        data["image_path"] = old_path

    try:
        updated = item_repo.update_item(item_id, g.user["user_id"], data)
    except psycopg2.Error:
        if content:
            _delete_photo_file(data["image_path"])
        raise
    if not updated:
        if content:
            _delete_photo_file(data["image_path"])
        abort(404, "This item does not exist.")

    if old_path and old_path != data["image_path"]:
        _delete_photo_if_unused(old_path)
    flash("Your changes were saved.", "success")
    return redirect(url_for("items.item_detail", item_id=item_id))


@items_bp.route("/items/<int:item_id>/delete", methods=["GET", "POST"])
def delete_item(item_id):
    """Confirm, then delete an item (FR-6). Cascades to OutfitItem / WearLog."""
    item = _owned_item_or_abort(item_id)
    if request.method == "GET":
        outfits = item_repo.list_outfits_with_item(item_id, g.user["user_id"])
        return render_template("items/confirm_delete.html", item=item, outfits=outfits)

    deleted = item_repo.delete_item(item_id, g.user["user_id"])
    if deleted is None:
        abort(404, "This item does not exist.")
    _delete_photo_if_unused(deleted["image_path"])
    flash(f"“{item['name']}” was deleted.", "success")
    return redirect(url_for("items.list_items"))


# --------------------------------------------------------- color palette
def _parse_color_form(form):
    errors = {}
    name = " ".join(form.get("name", "").split())
    hex_code = form.get("hex_code", "").strip()
    if not name:
        errors["name"] = "Color name is required."
    elif len(name) > 40:
        errors["name"] = "Color name can be at most 40 characters."
    if not HEX_CODE.match(hex_code):
        errors["hex_code"] = "Hex code must look like #1F5FBF."
    return name, hex_code, errors


def _render_palette(errors=None, new_color=None, status=200):
    colors = color_repo.list_color_usage()
    return render_template(
        "items/palette.html",
        colors=colors,
        total_items=sum(color["item_count"] for color in colors),
        unused_count=sum(1 for color in colors if color["item_count"] == 0),
        errors=errors or {},
        new_color=new_color or {},
    ), status


@items_bp.route("/colors", methods=["GET", "POST"])
@moderator_required
def color_palette():
    """Shared color palette with usage statistics (FR-8, Q-08)."""
    if request.method == "GET":
        return _render_palette()

    name, hex_code, errors = _parse_color_form(request.form)
    new_color = {"name": name, "hex_code": hex_code}
    if errors:
        return _render_palette(errors, new_color, status=422)
    try:
        color_repo.create_color(name, hex_code)
    except pg_errors.UniqueViolation:
        return _render_palette({"name": f"“{name}” is already in the palette."},
                               new_color, status=422)
    flash(f"Color “{name}” was added.", "success")
    return redirect(url_for("items.color_palette"))


@items_bp.post("/colors/<int:color_id>/edit")
@moderator_required
def edit_color(color_id):
    name, hex_code, errors = _parse_color_form(request.form)
    if errors:
        return _render_palette({"edit": " ".join(errors.values())}, status=422)
    try:
        updated = color_repo.update_color(color_id, name, hex_code)
    except pg_errors.UniqueViolation:
        return _render_palette({"edit": f"“{name}” is already in the palette."}, status=422)
    if not updated:
        abort(404, "This color does not exist.")
    flash(f"Color “{name}” was updated.", "success")
    return redirect(url_for("items.color_palette"))


@items_bp.post("/colors/<int:color_id>/active")
@moderator_required
def set_color_active(color_id):
    is_active = request.form.get("is_active") == "1"
    if not color_repo.set_color_active(color_id, is_active):
        abort(404, "This color does not exist.")
    flash("Color reactivated." if is_active
          else "Color deactivated: it is no longer offered in forms.", "success")
    return redirect(url_for("items.color_palette"))


@items_bp.post("/colors/<int:color_id>/delete")
@moderator_required
def delete_color(color_id):
    if g.user["role"] != "Admin":
        abort(403, "Only an Admin can delete colors.")
    color = color_repo.get_color(color_id)
    if color is None:
        abort(404, "This color does not exist.")
    try:
        color_repo.delete_color(color_id)
    except pg_errors.ForeignKeyViolation:
        flash(f"“{color['name']}” is still used by clothing items, so it cannot be "
              "deleted. Deactivate it instead.", "error")
    else:
        flash(f"Color “{color['name']}” was deleted.", "success")
    return redirect(url_for("items.color_palette"))
