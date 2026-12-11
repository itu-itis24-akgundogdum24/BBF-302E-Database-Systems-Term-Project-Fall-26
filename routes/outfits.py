"""Outfit pages (FR-9, FR-10, FR-11) and outfit moderation.

Responsible: Yusuf Yiğit Yıldırım

Routes
    GET        /outfits                    own outfits (?favorites=1)
    GET, POST  /outfits/new                create outfit + items (one transaction)
    GET        /outfits/<id>               outfit details
    GET, POST  /outfits/<id>/edit          edit name, flags and items
    GET, POST  /outfits/<id>/delete        confirm and delete
    POST       /outfits/<id>/favorite      favorite on / off
    POST       /outfits/<id>/visibility    public on / off
    GET        /outfits/public             public outfit feed (Q-04)
    GET        /items/<id>/outfits         outfits that contain an item (Q-03)
    POST       /outfits/<id>/moderate      hide / remove / restore (moderate_outfits)
"""

from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for
from psycopg2 import errors as pg_errors

from repositories import clothing_items as item_repo
from repositories import outfits as outfit_repo
from routes.auth import login_required, permission_required

outfits_bp = Blueprint("outfits", __name__)


def _parse_form(form):
    data, errors = {}, {}
    data["name"] = " ".join(form.get("name", "").split())
    if not data["name"]:
        errors["name"] = "Name is required."
    elif len(data["name"]) > 100:
        errors["name"] = "Name can be at most 100 characters."
    data["description"] = form.get("description", "").strip()[:500] or None
    data["is_favorite"] = form.get("is_favorite") == "1"
    data["is_public"] = form.get("is_public") == "1"

    item_ids = []
    for value in form.getlist("item_ids"):
        if not value.isdigit():
            errors["items"] = "Invalid item."
            break
        item_ids.append(int(value))
    if not item_ids and "items" not in errors:
        errors["items"] = "Choose at least one item for the outfit."
    elif len(item_ids) > outfit_repo.MAX_ITEMS:
        errors["items"] = f"An outfit can have at most {outfit_repo.MAX_ITEMS} items."
    return data, item_ids, errors


def _save(action, data, item_ids, errors):
    """Run create/update; database rule violations become form errors."""
    try:
        return action(), errors
    except outfit_repo.OutfitRuleError as error:
        errors["items"] = str(error)
    except pg_errors.UniqueViolation as error:
        if error.diag.table_name == "outfititem":
            errors["items"] = "The same item cannot be added to an outfit twice."
        else:
            errors["name"] = f"You already have an outfit named “{data['name']}”."
    return None, errors


def _render_form(mode, values, selected, errors=None, outfit=None, status=200):
    plan_count = outfit_repo.count_plans(outfit["outfit_id"]) if outfit else 0
    return render_template(
        "outfits/form.html", mode=mode, values=values, selected=set(selected),
        items=outfit_repo.list_wardrobe_choices(g.user["user_id"]),
        errors=errors or {}, outfit=outfit, plan_count=plan_count), status


def _own_outfit_or_abort(outfit_id):
    outfit = outfit_repo.get_outfit(outfit_id)
    if outfit is None:
        abort(404)
    if outfit["user_id"] != g.user["user_id"]:
        abort(403)
    return outfit


@outfits_bp.get("/outfits")
@login_required
def list_outfits():
    favorites = request.args.get("favorites") == "1"
    outfits = outfit_repo.list_user_outfits(g.user["user_id"], favorites_only=favorites)
    return render_template("outfits/list.html", outfits=outfits, favorites=favorites)


@outfits_bp.route("/outfits/new", methods=["GET", "POST"])
@permission_required("manage_own_wardrobe")
def create_outfit():
    if request.method == "GET":
        return _render_form("create", {}, [])
    data, item_ids, errors = _parse_form(request.form)
    if not errors:
        outfit_id, errors = _save(
            lambda: outfit_repo.create_outfit(g.user["user_id"], data, item_ids),
            data, item_ids, errors)
        if outfit_id:
            flash(f"Outfit “{data['name']}” was created.", "success")
            return redirect(url_for("outfits.outfit_detail", outfit_id=outfit_id))
    return _render_form("create", request.form, item_ids, errors, status=422)


@outfits_bp.get("/outfits/<int:outfit_id>")
@login_required
def outfit_detail(outfit_id):
    outfit = outfit_repo.get_outfit(outfit_id)
    if outfit is None:
        abort(404)
    is_owner = outfit["user_id"] == g.user["user_id"]
    can_moderate = "moderate_outfits" in g.user["permissions"]
    shared = outfit["is_public"] and outfit["moderation_status"] == "visible"
    if not (is_owner or shared or can_moderate):
        abort(404)
    return render_template("outfits/detail.html", outfit=outfit, is_owner=is_owner,
                           can_moderate=can_moderate)


@outfits_bp.route("/outfits/<int:outfit_id>/edit", methods=["GET", "POST"])
@permission_required("manage_own_wardrobe")
def edit_outfit(outfit_id):
    outfit = _own_outfit_or_abort(outfit_id)
    if request.method == "GET":
        return _render_form("edit", outfit, [i["item_id"] for i in outfit["items"]],
                            outfit=outfit)
    data, item_ids, errors = _parse_form(request.form)
    if not errors:
        updated, errors = _save(
            lambda: outfit_repo.update_outfit(outfit_id, g.user["user_id"], data, item_ids),
            data, item_ids, errors)
        if updated:
            flash("Your changes were saved.", "success")
            return redirect(url_for("outfits.outfit_detail", outfit_id=outfit_id))
    return _render_form("edit", request.form, item_ids, errors, outfit=outfit, status=422)


@outfits_bp.route("/outfits/<int:outfit_id>/delete", methods=["GET", "POST"])
@permission_required("manage_own_wardrobe")
def delete_outfit(outfit_id):
    outfit = _own_outfit_or_abort(outfit_id)
    if request.method == "GET":
        return render_template("outfits/confirm_delete.html", outfit=outfit,
                               plan_count=outfit_repo.count_plans(outfit_id))
    outfit_repo.delete_outfit(outfit_id, g.user["user_id"])
    flash(f"Outfit “{outfit['name']}” was deleted.", "success")
    return redirect(url_for("outfits.list_outfits"))


@outfits_bp.post("/outfits/<int:outfit_id>/favorite")
@permission_required("manage_own_wardrobe")
def toggle_favorite(outfit_id):
    outfit = _own_outfit_or_abort(outfit_id)
    outfit_repo.set_flag(outfit_id, g.user["user_id"], "is_favorite", not outfit["is_favorite"])
    return redirect(request.referrer or url_for("outfits.list_outfits"))


@outfits_bp.post("/outfits/<int:outfit_id>/visibility")
@permission_required("manage_own_wardrobe")
def toggle_visibility(outfit_id):
    outfit = _own_outfit_or_abort(outfit_id)
    outfit_repo.set_flag(outfit_id, g.user["user_id"], "is_public", not outfit["is_public"])
    flash("The outfit is now private." if outfit["is_public"]
          else "The outfit is now public.", "success")
    return redirect(request.referrer or url_for("outfits.list_outfits"))


@outfits_bp.get("/outfits/public")
@login_required
def public_outfits():
    try:
        page = min(max(int(request.args.get("page", 1)), 1), 10_000)
    except ValueError:
        page = 1
    rows, total = outfit_repo.public_outfits(page=page)
    pages = max((total + outfit_repo.PUBLIC_PAGE_SIZE - 1) // outfit_repo.PUBLIC_PAGE_SIZE, 1)
    return render_template("outfits/public.html", outfits=rows, total=total,
                           page=page, pages=pages)


@outfits_bp.get("/items/<int:item_id>/outfits")
@login_required
def item_outfits(item_id):
    item = item_repo.get_item(item_id)
    if item is None:
        abort(404)
    if item["user_id"] != g.user["user_id"]:
        abort(403)
    return render_template("outfits/item_outfits.html", item=item,
                           outfits=outfit_repo.outfits_with_item(item_id, g.user["user_id"]))


@outfits_bp.post("/outfits/<int:outfit_id>/moderate")
@permission_required("moderate_outfits")
def moderate_outfit(outfit_id):
    status = request.form.get("status", "")
    if status not in outfit_repo.MODERATION_STATUSES:
        abort(400)
    note = request.form.get("note", "").strip()[:255] or None
    if not outfit_repo.moderate_outfit(outfit_id, g.user["user_id"], status, note):
        abort(404)
    flash(f"The outfit is now {status}.", "success")
    return redirect(url_for("outfits.outfit_detail", outfit_id=outfit_id))
