"""Data-access functions for Outfit and OutfitItem (FR-9, FR-10, FR-11).

Responsible: Yusuf Yiğit Yıldırım
All statements are parameterized raw SQL. One "with get_db_connection()"
block is one transaction, so a failed step rolls back the whole operation.
"""

from psycopg2.extras import RealDictCursor

from db import get_db_connection

MAX_ITEMS = 20
PUBLIC_PAGE_SIZE = 20
MODERATION_STATUSES = ("visible", "hidden", "removed")
PREVIEW_COUNT = 4  # photos shown per outfit on the list pages


class OutfitRuleError(Exception):
    """A rule was broken inside the transaction; the message can be shown."""


_INSERT_ITEMS = """
    INSERT INTO OutfitItem (outfit_id, item_id, display_order)
    SELECT %(outfit_id)s, ci.item_id, sel.ord
    FROM unnest(%(item_ids)s::int[]) WITH ORDINALITY AS sel(item_id, ord)
    JOIN ClothingItem ci ON ci.item_id = sel.item_id
    WHERE ci.user_id = %(user_id)s
"""


def _add_items(cur, outfit_id, user_id, item_ids):
    if not item_ids:
        raise OutfitRuleError("An outfit needs at least one item.")
    if len(item_ids) > MAX_ITEMS:
        raise OutfitRuleError(f"An outfit can have at most {MAX_ITEMS} items.")
    cur.execute(_INSERT_ITEMS, {"outfit_id": outfit_id, "user_id": user_id,
                                "item_ids": list(item_ids)})
    # Items of other users are filtered out by the JOIN, so fewer rows mean
    # the request contained an item the user does not own.
    if cur.rowcount != len(item_ids):
        raise OutfitRuleError("One of the selected items does not belong to you.")


def list_user_outfits(user_id, favorites_only=False):
    with get_db_connection() as conn, conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(
            """
            SELECT o.outfit_id, o.name, o.is_favorite, o.is_public, o.moderation_status,
                   o.created_at, COUNT(oi.item_id) AS item_count,
                   STRING_AGG(ci.name, ', ' ORDER BY oi.display_order) AS items,
                   (ARRAY_AGG(ci.image_path ORDER BY oi.display_order))[1:%s] AS previews
            FROM Outfit o
            LEFT JOIN OutfitItem oi  ON oi.outfit_id = o.outfit_id
            LEFT JOIN ClothingItem ci ON ci.item_id = oi.item_id
            WHERE o.user_id = %s AND (NOT %s OR o.is_favorite)
            GROUP BY o.outfit_id
            ORDER BY o.is_favorite DESC, o.created_at DESC
            """,
            (PREVIEW_COUNT, user_id, favorites_only),
        )
        return cur.fetchall()


def get_outfit(outfit_id):
    """Outfit with its owner and items, or None."""
    with get_db_connection() as conn, conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(
            """
            SELECT o.*, u.username AS owner, m.username AS moderator
            FROM Outfit o
            JOIN "User" u      ON u.user_id = o.user_id
            LEFT JOIN "User" m ON m.user_id = o.moderated_by
            WHERE o.outfit_id = %s
            """,
            (outfit_id,),
        )
        outfit = cur.fetchone()
        if outfit is None:
            return None
        cur.execute(
            """
            SELECT ci.item_id, ci.name, ci.price, ci.image_path,
                   COALESCE(pc.name || ' / ', '') || c.name AS category,
                   s.name AS season, oc.name AS occasion
            FROM OutfitItem oi
            JOIN ClothingItem ci  ON ci.item_id = oi.item_id
            JOIN Category c       ON c.category_id = ci.category_id
            LEFT JOIN Category pc ON pc.category_id = c.parent_category_id
            JOIN Season s         ON s.season_id = ci.season_id
            JOIN Occasion oc      ON oc.occasion_id = ci.occasion_id
            WHERE oi.outfit_id = %s
            ORDER BY oi.display_order
            """,
            (outfit_id,),
        )
        outfit["items"] = cur.fetchall()
        return outfit


def list_wardrobe_choices(user_id):
    """The user's items for the outfit form, grouped by category in the page."""
    with get_db_connection() as conn, conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(
            """
            SELECT ci.item_id, ci.name,
                   COALESCE(pc.name || ' / ', '') || c.name AS category,
                   s.name AS season, oc.name AS occasion
            FROM ClothingItem ci
            JOIN Category c       ON c.category_id = ci.category_id
            LEFT JOIN Category pc ON pc.category_id = c.parent_category_id
            JOIN Season s         ON s.season_id = ci.season_id
            JOIN Occasion oc      ON oc.occasion_id = ci.occasion_id
            WHERE ci.user_id = %s
            ORDER BY category, ci.name
            """,
            (user_id,),
        )
        return cur.fetchall()


def count_plans(outfit_id):
    with get_db_connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT COUNT(*) FROM OutfitPlan WHERE outfit_id = %s", (outfit_id,))
        return cur.fetchone()[0]


def public_outfits(page=1, page_size=PUBLIC_PAGE_SIZE):
    """Q-04: public and visible outfits with owner, item count and total price."""
    with get_db_connection() as conn, conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(
            """
            SELECT o.outfit_id, o.name, u.username AS owner,
                   COUNT(oi.item_id)          AS item_count,
                   COALESCE(SUM(ci.price), 0) AS total_price,
                   o.created_at,
                   (ARRAY_AGG(ci.image_path ORDER BY oi.display_order))[1:%s] AS previews,
                   COUNT(*) OVER ()           AS total_count
            FROM Outfit o
            JOIN "User" u        ON u.user_id = o.user_id
            JOIN OutfitItem oi   ON oi.outfit_id = o.outfit_id
            JOIN ClothingItem ci ON ci.item_id = oi.item_id
            WHERE o.is_public = TRUE
              AND o.moderation_status = 'visible'
            GROUP BY o.outfit_id, o.name, u.username, o.created_at
            ORDER BY o.created_at DESC, o.outfit_id DESC
            LIMIT %s OFFSET %s
            """,
            (PREVIEW_COUNT, page_size, (max(page, 1) - 1) * page_size),
        )
        rows = cur.fetchall()
        return rows, (rows[0]["total_count"] if rows else 0)


def outfits_with_item(item_id, user_id):
    """Q-03: the user's outfits that contain the item, with all their items."""
    with get_db_connection() as conn, conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(
            """
            SELECT o.outfit_id, o.name, o.is_favorite, o.is_public,
                   COUNT(ci.item_id)                                   AS item_count,
                   STRING_AGG(ci.name, ', ' ORDER BY oi.display_order) AS items
            FROM Outfit o
            JOIN OutfitItem oi   ON oi.outfit_id = o.outfit_id
            JOIN ClothingItem ci ON ci.item_id = oi.item_id
            WHERE o.user_id = %s
              AND o.outfit_id IN (SELECT outfit_id FROM OutfitItem WHERE item_id = %s)
            GROUP BY o.outfit_id, o.name, o.is_favorite, o.is_public
            ORDER BY o.is_favorite DESC, o.name
            """,
            (user_id, item_id),
        )
        return cur.fetchall()


def create_outfit(user_id, data, item_ids):
    """Insert the outfit and its items in ONE transaction; returns the new id."""
    with get_db_connection() as conn, conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO Outfit (user_id, name, description, is_favorite, is_public)
            VALUES (%s, %s, %s, %s, %s)
            RETURNING outfit_id
            """,
            (user_id, data["name"], data["description"], data["is_favorite"],
             data["is_public"]),
        )
        outfit_id = cur.fetchone()[0]
        _add_items(cur, outfit_id, user_id, item_ids)
        return outfit_id


def update_outfit(outfit_id, user_id, data, item_ids):
    """Change name, flags and items in one transaction. False if not owned."""
    with get_db_connection() as conn, conn.cursor() as cur:
        cur.execute(
            """
            UPDATE Outfit
            SET name = %s, description = %s, is_favorite = %s, is_public = %s,
                updated_at = now()
            WHERE outfit_id = %s AND user_id = %s
            """,
            (data["name"], data["description"], data["is_favorite"], data["is_public"],
             outfit_id, user_id),
        )
        if cur.rowcount != 1:
            return False
        cur.execute("DELETE FROM OutfitItem WHERE outfit_id = %s", (outfit_id,))
        _add_items(cur, outfit_id, user_id, item_ids)
        return True


def set_flag(outfit_id, user_id, column, value):
    """Toggle is_favorite or is_public of an own outfit."""
    statements = {
        "is_favorite": "UPDATE Outfit SET is_favorite = %s, updated_at = now() "
                       "WHERE outfit_id = %s AND user_id = %s",
        "is_public": "UPDATE Outfit SET is_public = %s, updated_at = now() "
                     "WHERE outfit_id = %s AND user_id = %s",
    }
    with get_db_connection() as conn, conn.cursor() as cur:
        cur.execute(statements[column], (value, outfit_id, user_id))
        return cur.rowcount == 1


def moderate_outfit(outfit_id, moderator_id, status, note):
    with get_db_connection() as conn, conn.cursor() as cur:
        cur.execute(
            """
            UPDATE Outfit
            SET moderation_status = %s, moderated_by = %s, moderated_at = now(),
                moderation_note = %s, updated_at = now()
            WHERE outfit_id = %s
            """,
            (status, moderator_id, note, outfit_id),
        )
        return cur.rowcount == 1


def delete_outfit(outfit_id, user_id):
    """OutfitItem and OutfitPlan rows go with it (ON DELETE CASCADE)."""
    with get_db_connection() as conn, conn.cursor() as cur:
        cur.execute("DELETE FROM Outfit WHERE outfit_id = %s AND user_id = %s",
                    (outfit_id, user_id))
        return cur.rowcount == 1
