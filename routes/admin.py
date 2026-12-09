"""Admin pages: user management and system statistics (FR-3).

Responsible: Giray Saygı

Routes                                              permission
    GET   /admin/users                 list + search   manage_users
    GET   /admin/users/<id>            detail + role history
    POST  /admin/users/<id>/role       change role     assign_roles
    POST  /admin/users/<id>/active     (de)activate    manage_users
    GET   /admin/users/<id>/delete     confirm page    manage_users
    POST  /admin/users/<id>/delete     delete account  manage_users
    GET   /admin/stats                 Q-07 + permission matrix   view_statistics
"""

from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for

from repositories import users as user_repo
from routes.auth import permission_required

admin_bp = Blueprint("admin", __name__, url_prefix="/admin")

PAGE_SIZE = 50
MAX_PAGE = 10_000


def _page():
    try:
        return min(max(int(request.args.get("page", 1)), 1), MAX_PAGE)
    except ValueError:
        return 1


@admin_bp.get("/users")
@permission_required("manage_users")
def users():
    search = request.args.get("q", "").strip()[:100]
    role = request.args.get("role", "")
    role = role if role in user_repo.ROLE_NAMES else None
    active = {"yes": True, "no": False}.get(request.args.get("active", ""))
    page = _page()

    rows = user_repo.list_users(limit=PAGE_SIZE, offset=(page - 1) * PAGE_SIZE,
                                search=search or None, role_name=role, is_active=active)
    total = rows[0]["total_count"] if rows else 0
    pages = max((total + PAGE_SIZE - 1) // PAGE_SIZE, 1)
    return render_template(
        "admin/users.html", users=rows, total=total, page=page, pages=pages,
        filters={"q": search, "role": role or "", "active": request.args.get("active", "")},
        roles=user_repo.ROLE_NAMES,
    )


@admin_bp.get("/users/<int:user_id>")
@permission_required("manage_users")
def user_detail(user_id):
    user = user_repo.get_user(user_id)
    if user is None:
        abort(404)
    return render_template(
        "admin/user_detail.html", user=user,
        history=user_repo.get_role_history(user_id),
        owned=user_repo.count_owned_rows(user_id),
        roles=user_repo.ROLE_NAMES,
    )


@admin_bp.post("/users/<int:user_id>/role")
@permission_required("assign_roles")
def change_role(user_id):
    new_role = request.form.get("role", "")
    reason = request.form.get("reason", "").strip()[:255]
    try:
        user_repo.change_role(user_id, new_role, g.user["user_id"], reason)
    except user_repo.UserRuleError as error:
        flash(str(error), "error")
    else:
        flash(f"Role changed to {new_role}.", "success")
    return redirect(url_for("admin.user_detail", user_id=user_id))


@admin_bp.post("/users/<int:user_id>/active")
@permission_required("manage_users")
def set_active(user_id):
    make_active = request.form.get("active") == "yes"
    try:
        user_repo.set_active(user_id, make_active, g.user["user_id"])
    except user_repo.UserRuleError as error:
        flash(str(error), "error")
    else:
        flash("Account activated." if make_active else "Account deactivated.", "success")
    return redirect(url_for("admin.user_detail", user_id=user_id))


@admin_bp.route("/users/<int:user_id>/delete", methods=["GET", "POST"])
@permission_required("manage_users")
def delete_user(user_id):
    if user_id == g.user["user_id"]:
        flash("Delete your own account from your profile page.", "error")
        return redirect(url_for("admin.user_detail", user_id=user_id))
    user = user_repo.get_user(user_id)
    if user is None:
        abort(404)
    if request.method == "GET":
        return render_template("admin/confirm_delete.html", user=user,
                               owned=user_repo.count_owned_rows(user_id))
    try:
        user_repo.delete_user(user_id)
    except user_repo.UserRuleError as error:
        flash(str(error), "error")
        return redirect(url_for("admin.user_detail", user_id=user_id))
    flash(f"User {user['username']} and all of their data were deleted.", "success")
    return redirect(url_for("admin.users"))


@admin_bp.get("/stats")
@permission_required("view_statistics")
def stats():
    per_role, above_average = user_repo.role_statistics()
    roles, permissions = user_repo.get_permission_matrix()
    return render_template("admin/stats.html", per_role=per_role,
                           above_average=above_average, roles=roles,
                           permissions=permissions)
