"""Data-access functions for the shared color palette (FR-8).

Responsible: Hasan Basri Ayvat

Content Moderators and Admins add, rename and (de)activate colors; only
Admins delete them. A color that is still used by an item cannot be deleted
because ClothingItem.color_id is ON DELETE RESTRICT: delete_color() then
raises psycopg2.errors.ForeignKeyViolation and the route shows a message.
The same statements with example values are in crud/hasan_crud.sql and
queries/q08_color_usage.sql.
"""

from psycopg2.extras import RealDictCursor

from db import get_db_connection


# ------------------------------------------------------------------- READ
def list_color_usage():
    """Q-08: every color with the number of items and users that use it.

    Colors with 0 items appear too (LEFT JOIN); they are candidates for
    deactivation or deletion. item_share_pct is the color's share of all items.
    """
    with get_db_connection() as conn, conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(
            """
            SELECT col.color_id,
                   col.name,
                   col.hex_code,
                   col.is_active,
                   COUNT(ci.item_id)          AS item_count,
                   COUNT(DISTINCT ci.user_id) AS user_count,
                   ROUND(100.0 * COUNT(ci.item_id)
                         / NULLIF(SUM(COUNT(ci.item_id)) OVER (), 0), 1) AS item_share_pct
            FROM Color col
            LEFT JOIN ClothingItem ci ON ci.color_id = col.color_id
            GROUP BY col.color_id, col.name, col.hex_code, col.is_active
            ORDER BY item_count DESC, col.name
            """
        )
        return cur.fetchall()


def get_color(color_id):
    with get_db_connection() as conn, conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(
            "SELECT color_id, name, hex_code, is_active FROM Color WHERE color_id = %s",
            (color_id,),
        )
        return cur.fetchone()


# ----------------------------------------------------------------- CREATE
def create_color(name, hex_code):
    """Add a color. Raises UniqueViolation if the name exists."""
    with get_db_connection() as conn, conn.cursor() as cur:
        cur.execute(
            "INSERT INTO Color (name, hex_code) VALUES (%s, %s) RETURNING color_id",
            (name, hex_code.upper()),
        )
        return cur.fetchone()[0]


# ----------------------------------------------------------------- UPDATE
def update_color(color_id, name, hex_code):
    """Rename a color or change its hex code. Returns False if it does not exist."""
    with get_db_connection() as conn, conn.cursor() as cur:
        cur.execute(
            "UPDATE Color SET name = %s, hex_code = %s WHERE color_id = %s",
            (name, hex_code.upper(), color_id),
        )
        return cur.rowcount == 1


def set_color_active(color_id, is_active):
    """Deactivate (hide from forms) or reactivate a color."""
    with get_db_connection() as conn, conn.cursor() as cur:
        cur.execute(
            "UPDATE Color SET is_active = %s WHERE color_id = %s",
            (is_active, color_id),
        )
        return cur.rowcount == 1


# ----------------------------------------------------------------- DELETE
def delete_color(color_id):
    """Admin deletes an unused color. Raises ForeignKeyViolation if items use it."""
    with get_db_connection() as conn, conn.cursor() as cur:
        cur.execute("DELETE FROM Color WHERE color_id = %s", (color_id,))
        return cur.rowcount == 1
