"""Data-access functions for Role, "User", Permission, RolePermission and
RoleAssignment (FR-1, FR-2, FR-3).

Responsible: Giray Saygı

Every function runs parameterized raw SQL through psycopg2 (NFR-2, NFR-9).
Route handlers call these functions instead of writing SQL themselves.
One `with get_db_connection()` block is one transaction: db.py commits at
the end of the block and rolls back if anything inside it raises.
"""

import bcrypt
from psycopg2.extras import RealDictCursor

from db import get_db_connection

BCRYPT_ROUNDS = 10  # NFR-2: minimum cost factor 10
ROLE_NAMES = ("Registered User", "Content Moderator", "Admin")


class UserRuleError(Exception):
    """A business rule refused the change (e.g. removing the last admin).

    Raised inside a transaction, so db.py rolls everything back.
    The message is safe to show to the user.
    """


def hash_password(plain_password):
    hashed = bcrypt.hashpw(plain_password.encode("utf-8"), bcrypt.gensalt(BCRYPT_ROUNDS))
    return hashed.decode("utf-8")


def check_password(plain_password, password_hash):
    return bcrypt.checkpw(plain_password.encode("utf-8"), password_hash.encode("utf-8"))


# ======================================================================
# CREATE
# ======================================================================
def create_user(username, email, plain_password, role_name=None, assigned_by=None,
                reason=None):
    """Insert a user AND their first RoleAssignment in one transaction.

    Without role_name the column DEFAULT (1 = 'Registered User') is used.
    Raises psycopg2.errors.UniqueViolation for a taken username / e-mail
    and psycopg2.errors.CheckViolation for an invalid username / e-mail.
    """
    password_hash = hash_password(plain_password)
    with get_db_connection() as conn, conn.cursor() as cur:
        if role_name is None:
            cur.execute(
                """
                INSERT INTO "User" (username, email, password_hash)
                VALUES (%s, %s, %s)
                RETURNING user_id, role_id
                """,
                (username, email, password_hash),
            )
        else:
            cur.execute(
                """
                INSERT INTO "User" (username, email, password_hash, role_id)
                VALUES (%s, %s, %s, (SELECT role_id FROM Role WHERE role_name = %s))
                RETURNING user_id, role_id
                """,
                (username, email, password_hash, role_name),
            )
        user_id, role_id = cur.fetchone()
        cur.execute(
            """
            INSERT INTO RoleAssignment (user_id, role_id, assigned_by, reason)
            VALUES (%s, %s, %s, %s)
            """,
            (user_id, role_id, assigned_by, reason or "Self-registration"),
        )
        return user_id


# ======================================================================
# READ
# ======================================================================
def get_user(user_id):
    """Profile of one user (FR-2). Returns None if the id does not exist."""
    with get_db_connection() as conn, conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(
            """
            SELECT u.user_id, u.username, u.email, r.role_name,
                   u.is_active, u.created_at, u.last_login_at
            FROM "User" u
            JOIN Role r ON r.role_id = u.role_id
            WHERE u.user_id = %s
            """,
            (user_id,),
        )
        return cur.fetchone()


def get_session_user(user_id):
    """Current state of a logged-in user plus their permission codes.

    Called once per request, so a user who was deactivated or got a new
    role in the meantime is noticed at once.
    """
    with get_db_connection() as conn, conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(
            """
            SELECT u.user_id, u.username, u.is_active, r.role_name,
                   COALESCE(array_agg(p.code ORDER BY p.code)
                            FILTER (WHERE p.code IS NOT NULL), '{}') AS permissions
            FROM "User" u
            JOIN Role r                ON r.role_id = u.role_id
            LEFT JOIN RolePermission rp ON rp.role_id = r.role_id
            LEFT JOIN Permission p      ON p.permission_id = rp.permission_id
            WHERE u.user_id = %s
            GROUP BY u.user_id, u.username, u.is_active, r.role_name
            """,
            (user_id,),
        )
        return cur.fetchone()


def list_users(limit=50, offset=0, search=None, role_name=None, is_active=None):
    """Users with their role, newest first, with optional filters (FR-3).

    Every filter is a parameter; a missing one is switched off with
    "%s IS NULL OR ...", so the SQL text never changes.
    """
    pattern = f"%{search.strip()}%" if search and search.strip() else None
    with get_db_connection() as conn, conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(
            """
            SELECT u.user_id, u.username, u.email, r.role_name,
                   u.is_active, u.created_at, u.last_login_at,
                   COUNT(*) OVER () AS total_count
            FROM "User" u
            JOIN Role r ON r.role_id = u.role_id
            WHERE (%(pattern)s::text IS NULL
                   OR u.username ILIKE %(pattern)s OR u.email ILIKE %(pattern)s)
              AND (%(role)s::text IS NULL OR r.role_name = %(role)s)
              AND (%(active)s::boolean IS NULL OR u.is_active = %(active)s)
            ORDER BY u.created_at DESC, u.user_id DESC
            LIMIT %(limit)s OFFSET %(offset)s
            """,
            {"pattern": pattern, "role": role_name, "active": is_active,
             "limit": limit, "offset": offset},
        )
        return cur.fetchall()


def get_role_history(user_id):
    """RoleAssignment rows of one user, newest first, with who assigned them."""
    with get_db_connection() as conn, conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(
            """
            SELECT ra.assignment_id, r.role_name, ra.assigned_at, ra.revoked_at,
                   ra.reason, ra.assigned_by, a.username AS assigned_by_username
            FROM RoleAssignment ra
            JOIN Role r        ON r.role_id = ra.role_id
            LEFT JOIN "User" a ON a.user_id = ra.assigned_by
            WHERE ra.user_id = %s
            ORDER BY ra.assigned_at DESC, ra.assignment_id DESC
            """,
            (user_id,),
        )
        return cur.fetchall()


def get_permission_matrix():
    """Every role with the permission codes it has (RolePermission)."""
    with get_db_connection() as conn, conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(
            """
            SELECT r.role_name,
                   COALESCE(array_agg(p.code ORDER BY p.permission_id)
                            FILTER (WHERE p.code IS NOT NULL), '{}') AS permissions
            FROM Role r
            LEFT JOIN RolePermission rp ON rp.role_id = r.role_id
            LEFT JOIN Permission p      ON p.permission_id = rp.permission_id
            GROUP BY r.role_id, r.role_name
            ORDER BY r.role_id
            """
        )
        roles = cur.fetchall()
        cur.execute("SELECT code, description FROM Permission ORDER BY permission_id")
        return roles, cur.fetchall()


def role_statistics():
    """Q-07: statistics per role and users with a larger-than-average wardrobe.

    Same SQL as queries/q07_role_statistics.sql.
    """
    with get_db_connection() as conn, conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(
            """
            SELECT
                r.role_name,
                COUNT(u.user_id)                            AS user_count,
                COUNT(u.user_id) FILTER (WHERE u.is_active) AS active_user_count,
                COALESCE(SUM(ic.item_count), 0)             AS total_items,
                COALESCE(SUM(oc.outfit_count), 0)           AS total_outfits,
                ROUND(COALESCE(SUM(ic.item_count), 0)::NUMERIC
                      / NULLIF(COUNT(u.user_id), 0), 2)     AS avg_items_per_user
            FROM Role r
            LEFT JOIN "User" u
                   ON u.role_id = r.role_id
            LEFT JOIN (SELECT user_id, COUNT(*) AS item_count
                       FROM ClothingItem GROUP BY user_id) ic
                   ON ic.user_id = u.user_id
            LEFT JOIN (SELECT user_id, COUNT(*) AS outfit_count
                       FROM Outfit GROUP BY user_id) oc
                   ON oc.user_id = u.user_id
            GROUP BY r.role_id, r.role_name
            ORDER BY r.role_id
            """
        )
        per_role = cur.fetchall()
        cur.execute(
            """
            SELECT u.user_id, u.username, r.role_name, COUNT(c.item_id) AS item_count
            FROM "User" u
            JOIN Role r ON r.role_id = u.role_id
            LEFT JOIN ClothingItem c ON c.user_id = u.user_id
            GROUP BY u.user_id, u.username, r.role_name
            HAVING COUNT(c.item_id) > (
                SELECT AVG(per_user.cnt)
                FROM (SELECT COUNT(c2.item_id) AS cnt
                      FROM "User" u2
                      LEFT JOIN ClothingItem c2 ON c2.user_id = u2.user_id
                      GROUP BY u2.user_id) AS per_user
            )
            ORDER BY item_count DESC, u.username
            LIMIT %s
            """,
            (20,),
        )
        return per_role, cur.fetchall()


def authenticate(login, plain_password):
    """Check username/e-mail + password (FR-1).

    Returns (user, None) on success and records last_login_at.
    Returns (None, "invalid") for an unknown login or a wrong password
    (the caller shows one message for both, so nobody can probe which
    usernames exist) and (None, "inactive") for a deactivated account
    whose password was right.
    """
    with get_db_connection() as conn, conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(
            """
            SELECT u.user_id, u.username, u.password_hash, u.is_active, r.role_name
            FROM "User" u
            JOIN Role r ON r.role_id = u.role_id
            WHERE u.username = %s OR LOWER(u.email) = LOWER(%s)
            """,
            (login, login),
        )
        user = cur.fetchone()
        if user is None or not check_password(plain_password, user["password_hash"]):
            return None, "invalid"
        if not user["is_active"]:
            return None, "inactive"
        cur.execute(
            'UPDATE "User" SET last_login_at = now() WHERE user_id = %s',
            (user["user_id"],),
        )
        user.pop("password_hash")
        return user, None


def verify_password(user_id, plain_password):
    """True if plain_password is the user's current password."""
    with get_db_connection() as conn, conn.cursor() as cur:
        cur.execute('SELECT password_hash FROM "User" WHERE user_id = %s', (user_id,))
        row = cur.fetchone()
        return row is not None and check_password(plain_password, row[0])


# ======================================================================
# UPDATE
# ======================================================================
def update_email(user_id, new_email):
    """A user changes their own e-mail (FR-2). Returns True if a row changed."""
    with get_db_connection() as conn, conn.cursor() as cur:
        cur.execute(
            'UPDATE "User" SET email = %s, updated_at = now() WHERE user_id = %s',
            (new_email, user_id),
        )
        return cur.rowcount == 1


def update_password(user_id, new_plain_password):
    with get_db_connection() as conn, conn.cursor() as cur:
        cur.execute(
            'UPDATE "User" SET password_hash = %s, updated_at = now() WHERE user_id = %s',
            (hash_password(new_plain_password), user_id),
        )
        return cur.rowcount == 1


def _lock_admins(cur):
    """Lock every active admin row and return their ids.

    FOR UPDATE makes two admins who demote each other at the same moment
    wait for one another, so the "last admin" check cannot be bypassed.
    """
    cur.execute(
        """
        SELECT u.user_id
        FROM "User" u
        JOIN Role r ON r.role_id = u.role_id
        WHERE r.role_name = 'Admin' AND u.is_active
        ORDER BY u.user_id
        FOR UPDATE OF u
        """
    )
    return [row[0] for row in cur.fetchall()]


def _lock_target(cur, user_id):
    cur.execute(
        """
        SELECT u.user_id, u.role_id, r.role_name, u.is_active
        FROM "User" u
        JOIN Role r ON r.role_id = u.role_id
        WHERE u.user_id = %s
        FOR UPDATE OF u
        """,
        (user_id,),
    )
    row = cur.fetchone()
    if row is None:
        raise UserRuleError("This user no longer exists.")
    return row


def change_role(user_id, new_role_name, admin_id, reason=None):
    """Admin assigns a new role (FR-3), in ONE transaction:

    1. close the active RoleAssignment row (revoked_at = now()),
    2. insert the new RoleAssignment row (assigned_by = the admin),
    3. update "User".role_id, the user's current role.
    A rule violation raises UserRuleError and everything is rolled back.
    """
    if new_role_name not in ROLE_NAMES:
        raise UserRuleError("Unknown role.")
    if user_id == admin_id:
        raise UserRuleError("You cannot change your own role.")
    with get_db_connection() as conn, conn.cursor() as cur:
        admins = _lock_admins(cur)
        _, _, current_role, is_active = _lock_target(cur, user_id)
        if current_role == new_role_name:
            raise UserRuleError(f"The user already has the role {new_role_name}.")
        if current_role == "Admin" and is_active and admins == [user_id]:
            raise UserRuleError("The last active admin cannot be demoted.")

        cur.execute("SELECT role_id FROM Role WHERE role_name = %s", (new_role_name,))
        new_role_id = cur.fetchone()[0]
        cur.execute(
            """
            UPDATE RoleAssignment SET revoked_at = now()
            WHERE user_id = %s AND revoked_at IS NULL
            """,
            (user_id,),
        )
        cur.execute(
            """
            INSERT INTO RoleAssignment (user_id, role_id, assigned_by, reason)
            VALUES (%s, %s, %s, %s)
            """,
            (user_id, new_role_id, admin_id, reason or None),
        )
        cur.execute(
            'UPDATE "User" SET role_id = %s, updated_at = now() WHERE user_id = %s',
            (new_role_id, user_id),
        )
        return True


def set_active(user_id, is_active, admin_id):
    """Admin activates / deactivates an account (FR-3).

    Refuses to deactivate yourself or the last active admin.
    """
    if user_id == admin_id and not is_active:
        raise UserRuleError("You cannot deactivate your own account.")
    with get_db_connection() as conn, conn.cursor() as cur:
        admins = _lock_admins(cur)
        _, _, role_name, currently_active = _lock_target(cur, user_id)
        if currently_active == is_active:
            raise UserRuleError("Nothing to change.")
        if not is_active and role_name == "Admin" and admins == [user_id]:
            raise UserRuleError("The last active admin cannot be deactivated.")
        cur.execute(
            'UPDATE "User" SET is_active = %s, updated_at = now() WHERE user_id = %s',
            (is_active, user_id),
        )
        return True


# ======================================================================
# DELETE
# ======================================================================
def delete_user(user_id):
    """Delete an account (FR-2 own account, FR-3 admin).

    The user's items, outfits, plans, wear logs and role history are
    removed by ON DELETE CASCADE; outfits this user moderated keep their
    status, with moderated_by set to NULL (ON DELETE SET NULL).
    The last active admin cannot be deleted.
    """
    with get_db_connection() as conn, conn.cursor() as cur:
        admins = _lock_admins(cur)
        if admins == [user_id]:
            raise UserRuleError("The last active admin cannot be deleted.")
        cur.execute('DELETE FROM "User" WHERE user_id = %s', (user_id,))
        return cur.rowcount == 1


def count_owned_rows(user_id):
    """What a delete would remove: shown on the confirmation page."""
    with get_db_connection() as conn, conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(
            """
            SELECT (SELECT COUNT(*) FROM ClothingItem WHERE user_id = %(id)s) AS items,
                   (SELECT COUNT(*) FROM Outfit       WHERE user_id = %(id)s) AS outfits
            """,
            {"id": user_id},
        )
        return cur.fetchone()
