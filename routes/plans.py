"""Outfit calendar, wear records and usage statistics (FR-12, FR-13).

Responsible: Mehmet Akgündoğdu

Routes
    GET        /calendar                       month view of the user's plans
    POST       /calendar/plans                 plan an outfit for a date
    GET, POST  /calendar/plans/<id>/edit       change outfit / date / note
    POST       /calendar/plans/<id>/cancel     cancel a plan (history is kept)
    POST       /calendar/plans/<id>/delete     delete a plan
    POST       /calendar/plans/<id>/worn       mark as worn (one transaction)
    POST       /calendar/wear                  record wearing a single item
    POST       /calendar/wear/<id>/delete      remove a wear record
    GET        /stats/usage                    Q-05 and Q-06

All SQL lives in repositories/plans.py. Rules that need the session or the
current date are checked here before the SQL runs (integrity rule 5) and
are enforced again by the database (schema/06 and schema/08): a failed form
answers HTTP 422, a record that is not the user's answers 403 / 404.
"""

from datetime import date, timedelta

from flask import (
    Blueprint, abort, flash, g, redirect, render_template, request, url_for,
)
from psycopg2 import errors as pg_errors

from repositories import plans as plan_repo
from routes.auth import login_required

plans_bp = Blueprint("plans", __name__)

MAX_NOTE_LENGTH = 255  # OutfitPlan.note is VARCHAR(255)
CALENDAR_YEARS = range(1900, 2101)  # dates outside these years are typing errors


# ------------------------------------------------------------ small helpers
def _to_int(value):
    try:
        return int(value) if value not in (None, "") else None
    except (TypeError, ValueError):
        return None


def _to_date(value):
    try:
        day = date.fromisoformat((value or "").strip())
    except ValueError:
        return None
    return day if day.year in CALENDAR_YEARS else None


def _month_start(text):
    """First day of the month named by 'YYYY-MM' (this month if invalid)."""
    return _to_date(f"{text}-01") or date.today().replace(day=1)


def _shift_month(first_day, months):
    index = first_day.year * 12 + first_day.month - 1 + months
    return date(index // 12, index % 12 + 1, 1)


def _month_key(day):
    return day.strftime("%Y-%m")


def _unique_message(error):
    constraint = getattr(getattr(error, "diag", None), "constraint_name", "") or ""
    if "outfit_id_plan_date" in constraint:
        return "This outfit is already planned for that date."
    if "item_id_worn_date" in constraint:
        return "This item is already recorded as worn on that date."
    return "This record already exists."


def _check_message(error):
    constraint = getattr(getattr(error, "diag", None), "constraint_name", "") or ""
    if constraint == "wearlog_not_before_purchase":
        return "An item cannot be worn before its purchase date."
    if constraint in ("wearlog_not_future_ck", "outfitplan_worn_not_future_ck"):
        return "A wear record cannot be in the future."
    return "The database rejected these values."


def _validate_plan_form(form, current_date=None):
    """(values, errors) for the add / edit plan form.

    A plan is for today or a later day. ``current_date`` is the date of the
    plan being edited: an open plan whose day has passed may keep that date,
    so its outfit or note can still be corrected.
    """
    values = {
        "outfit_id": _to_int(form.get("outfit_id")),
        "plan_date": _to_date(form.get("plan_date")),
        "note": (form.get("note") or "").strip() or None,
    }
    errors = {}
    if values["outfit_id"] is None:
        errors["outfit_id"] = "Choose an outfit."
    if values["plan_date"] is None:
        errors["plan_date"] = "Enter a valid date."
    elif values["plan_date"] < date.today() and values["plan_date"] != current_date:
        errors["plan_date"] = ("An outfit cannot be planned for a past date. Use "
                               "\"Record wearing one item\" for clothes you already wore.")
    if values["note"] and len(values["note"]) > MAX_NOTE_LENGTH:
        errors["note"] = f"The note can have at most {MAX_NOTE_LENGTH} characters."
    return values, errors


def _render_calendar(month_first, form=None, errors=None, status=200):
    user_id = g.user["user_id"]
    last_day = _shift_month(month_first, 1) - timedelta(days=1)
    plans = plan_repo.list_plans(user_id, month_first, last_day)

    by_day = {}
    for plan in plans:
        by_day.setdefault(plan["plan_date"], []).append(plan)

    return render_template(
        "plans/calendar.html",
        month_first=month_first,
        month_key=_month_key(month_first),
        prev_month=_month_key(_shift_month(month_first, -1)),
        next_month=_month_key(_shift_month(month_first, 1)),
        days=sorted(by_day.items()),
        plan_count=len(plans),
        outfits=plan_repo.list_outfits(user_id),
        items=plan_repo.list_items(user_id),
        recent_wears=plan_repo.list_recent_wears(user_id),
        today=date.today(),
        form=form or {},
        errors=errors or {},
    ), status


def _plan_or_404(plan_id):
    plan = plan_repo.get_plan(g.user["user_id"], plan_id)
    if plan is None:
        abort(404)
    return plan


# ------------------------------------------------------------------ calendar
@plans_bp.get("/calendar")
@login_required
def calendar_page():
    return _render_calendar(_month_start(request.args.get("month")))


@plans_bp.post("/calendar/plans")
@login_required
def create_plan():
    values, errors = _validate_plan_form(request.form)
    month_first = (values["plan_date"] or date.today()).replace(day=1)
    if not errors:
        try:
            plan_id = plan_repo.create_plan(
                g.user["user_id"], values["outfit_id"], values["plan_date"], values["note"])
        except pg_errors.UniqueViolation as error:
            errors["plan_date"] = _unique_message(error)
        else:
            if plan_id is None:
                abort(403)  # the outfit exists but is not the user's
            flash("The outfit has been planned.", "success")
            return redirect(url_for("plans.calendar_page", month=_month_key(month_first)))
    return _render_calendar(month_first, form=request.form, errors=errors, status=422)


@plans_bp.route("/calendar/plans/<int:plan_id>/edit", methods=["GET", "POST"])
@login_required
def edit_plan(plan_id):
    plan = _plan_or_404(plan_id)
    if plan["status"] != "planned":
        flash("Only a plan that is still 'planned' can be changed.", "error")
        return redirect(url_for("plans.calendar_page", month=_month_key(plan["plan_date"])))

    user_id = g.user["user_id"]
    errors = {}
    form = {"outfit_id": plan["outfit_id"], "plan_date": plan["plan_date"].isoformat(),
            "note": plan["note"] or ""}
    if request.method == "POST":
        form = request.form
        values, errors = _validate_plan_form(request.form, plan["plan_date"])
        if not errors:
            try:
                updated = plan_repo.update_plan(
                    user_id, plan_id, values["outfit_id"], values["plan_date"], values["note"])
            except pg_errors.UniqueViolation as error:
                errors["plan_date"] = _unique_message(error)
            else:
                if updated is None:
                    abort(403)  # new outfit is not the user's (or plan changed meanwhile)
                flash("The plan has been updated.", "success")
                return redirect(url_for(
                    "plans.calendar_page", month=_month_key(values["plan_date"])))
    return render_template("plans/edit.html", plan=plan, form=form, errors=errors,
                           min_date=min(plan["plan_date"], date.today()),
                           outfits=plan_repo.list_outfits(user_id)), (422 if errors else 200)


@plans_bp.post("/calendar/plans/<int:plan_id>/cancel")
@login_required
def cancel_plan(plan_id):
    plan = _plan_or_404(plan_id)
    if plan_repo.cancel_plan(g.user["user_id"], plan_id):
        flash("The plan has been cancelled.", "success")
    else:
        flash("Only a plan that is still 'planned' can be cancelled.", "error")
    return redirect(url_for("plans.calendar_page", month=_month_key(plan["plan_date"])))


@plans_bp.post("/calendar/plans/<int:plan_id>/delete")
@login_required
def delete_plan(plan_id):
    plan = _plan_or_404(plan_id)
    plan_repo.delete_plan(g.user["user_id"], plan_id)
    flash("The plan has been deleted. Wear records that came from it are kept.", "success")
    return redirect(url_for("plans.calendar_page", month=_month_key(plan["plan_date"])))


@plans_bp.post("/calendar/plans/<int:plan_id>/worn")
@login_required
def mark_worn(plan_id):
    plan = _plan_or_404(plan_id)
    result = plan_repo.mark_plan_worn(g.user["user_id"], plan_id)
    if result["ok"]:
        skipped = result["items"] - result["logged"]
        message = f"Marked as worn: {result['logged']} wear record(s) created."
        if skipped:
            message += (f" {skipped} item(s) were skipped (already recorded that day "
                        "or bought later).")
        flash(message, "success")
    elif result["reason"] == "future":
        flash("A plan in the future cannot be marked as worn yet.", "error")
    elif result["reason"] == "not_planned":
        flash("Only a plan that is still 'planned' can be marked as worn.", "error")
    else:
        abort(404)
    return redirect(url_for("plans.calendar_page", month=_month_key(plan["plan_date"])))


# ----------------------------------------------------------------- wear log
@plans_bp.post("/calendar/wear")
@login_required
def add_wear():
    user_id = g.user["user_id"]
    item_id = _to_int(request.form.get("item_id"))
    worn_date = _to_date(request.form.get("worn_date"))
    errors = {}
    item = plan_repo.get_item_for_wear(user_id, item_id) if item_id is not None else None

    if item_id is None:
        errors["item_id"] = "Choose an item."
    elif item is None:
        abort(403)  # not the user's item (or it does not exist)
    if worn_date is None:
        errors["worn_date"] = "Enter a valid date."
    elif worn_date > date.today():
        errors["worn_date"] = "A wear record cannot be in the future."
    elif item and item["purchase_date"] and worn_date < item["purchase_date"]:
        errors["worn_date"] = ("An item cannot be worn before its purchase date "
                               f"({item['purchase_date']}).")

    month_first = (worn_date or date.today()).replace(day=1)
    if not errors:
        try:
            plan_repo.record_wear(user_id, item_id, worn_date)
        except pg_errors.UniqueViolation as error:
            errors["worn_date"] = _unique_message(error)
        except pg_errors.CheckViolation as error:
            errors["worn_date"] = _check_message(error)
        else:
            flash("The wear record has been saved.", "success")
            return redirect(url_for("plans.calendar_page", month=_month_key(month_first)))
    form = {"wear_item_id": request.form.get("item_id"),
            "wear_date": request.form.get("worn_date")}
    return _render_calendar(month_first, form=form, errors=errors, status=422)


@plans_bp.post("/calendar/wear/<int:wear_id>/delete")
@login_required
def delete_wear(wear_id):
    if plan_repo.delete_wear(g.user["user_id"], wear_id):
        flash("The wear record has been removed.", "success")
    else:
        abort(404)
    return redirect(url_for("plans.calendar_page"))


# --------------------------------------------------------------- statistics
@plans_bp.get("/stats/usage")
@login_required
def usage_stats():
    user_id = g.user["user_id"]
    unworn, unworn_total = plan_repo.unworn_items(user_id)
    return render_template(
        "plans/usage.html",
        most_worn=plan_repo.wear_stats(user_id, "most"),
        least_worn=plan_repo.wear_stats(user_id, "least"),
        unworn=unworn,
        unworn_total=unworn_total,
    )
