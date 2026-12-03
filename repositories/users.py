"""Data-access functions for the Role and "User" tables (FR-1, FR-2, FR-3).

Every function runs parameterized raw SQL through psycopg2 (NFR-2, NFR-9).
Route handlers call these functions instead of writing SQL themselves.
"""

import bcrypt
from psycopg2.extras import RealDictCursor

from db import get_db_connection

BCRYPT_ROUNDS = 10  # NFR-2: minimum cost factor 10


def hash_password(plain_password):
    hashed = bcrypt.hashpw(plain_password.encode("utf-8"), bcrypt.gensalt(BCRYPT_ROUNDS))
    return hashed.decode("utf-8")


# ----------------------------------------------------------------- CREATE
def create_user(username, email, plain_password, role_name=None):
    """Insert a new user and return its id.

    Without role_name the column DEFAULT (1 = 'Registered User') is used.
    Raises psycopg2.errors.UniqueViolation for a taken username / e-mail.
    """
    password_hash = hash_password(plain_password)
    with get_db_connection() as conn, conn.cursor() as cur:
        if role_name is None:
            cur.execute(
                """
                INSERT INTO "User" (username, email, password_hash)
                VALUES (%s, %s, %s)
                RETURNING user_id
                """,
                (username, email, password_hash),
            )
        else:
            cur.execute(
                """
                INSERT INTO "User" (username, email, password_hash, role_id)
                VALUES (%s, %s, %s, (SELECT role_id FROM Role WHERE role_name = %s))
                RETURNING user_id
                """,
                (username, email, password_hash, role_name),
            )
        return cur.fetchone()[0]


# ------------------------------------------------------------------- READ
def list_users(limit=50):
    """All users with their role name, newest first (admin view, FR-3)."""
    with get_db_connection() as conn, conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(
            """
            SELECT u.user_id, u.username, u.email, r.role_name,
                   u.is_active, u.created_at, u.last_login_at
            FROM "User" u
            JOIN Role r ON r.role_id = u.role_id
            ORDER BY u.created_at DESC
            LIMIT %s
            """,
            (limit,),
        )
        return cur.fetchall()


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


def authenticate(login, plain_password):
    """Check username/e-mail + password (FR-1).

    Returns the user row on success and records last_login_at,
    otherwise returns None. Deactivated accounts cannot log in.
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
        if user is None or not user["is_active"]:
            return None
        if not bcrypt.checkpw(plain_password.encode("utf-8"),
                              user["password_hash"].encode("utf-8")):
            return None
        cur.execute(
            'UPDATE "User" SET last_login_at = now() WHERE user_id = %s',
            (user["user_id"],),
        )
        user.pop("password_hash")
        return user


# ----------------------------------------------------------------- UPDATE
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


def set_role(user_id, role_name):
    """Admin assigns a role (FR-3)."""
    with get_db_connection() as conn, conn.cursor() as cur:
        cur.execute(
            """
            UPDATE "User"
            SET role_id = (SELECT role_id FROM Role WHERE role_name = %s),
                updated_at = now()
            WHERE user_id = %s
            """,
            (role_name, user_id),
        )
        return cur.rowcount == 1


def set_active(user_id, is_active):
    """Admin activates / deactivates an account (FR-3)."""
    with get_db_connection() as conn, conn.cursor() as cur:
        cur.execute(
            'UPDATE "User" SET is_active = %s, updated_at = now() WHERE user_id = %s',
            (is_active, user_id),
        )
        return cur.rowcount == 1


# ----------------------------------------------------------------- DELETE
def delete_user(user_id):
    """Delete an account (FR-2 own account, FR-3 admin).

    The user's items, outfits, plans and wear logs are removed by the
    ON DELETE CASCADE foreign keys of the other tables.
    """
    with get_db_connection() as conn, conn.cursor() as cur:
        cur.execute('DELETE FROM "User" WHERE user_id = %s', (user_id,))
        return cur.rowcount == 1
