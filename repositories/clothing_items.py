"""Data-access functions for ClothingItem (FR-6, FR-7).

Responsible: Hasan Basri Ayvat

Every function runs parameterized raw SQL through psycopg2 (NFR-2, NFR-9).
UPDATE and DELETE statements always contain "AND user_id = %s", so the
ownership check is part of the statement itself, not only of the route.
The same statements with example values are in crud/hasan_crud.sql and
queries/q02_wardrobe_search.sql.
"""

from psycopg2.extras import RealDictCursor

from db import get_db_connection

IMAGE_SUBDIR = "uploads/items"  # photos live in static/uploads/items/
PAGE_SIZE = 24

# Writable columns, in the order used by create_item / update_item.
ITEM_FIELDS = (
    "category_id", "brand_id", "color_id", "season_id", "occasion_id",
    "name", "size", "purchase_date", "price", "image_path",
)

# Whitelisted ORDER BY clauses for the wardrobe page (never user text).
SORT_ORDERS = {
    "name": "ci.name, ci.item_id",
    "newest": "ci.created_at DESC, ci.item_id DESC",
    "price_asc": "ci.price ASC NULLS LAST, ci.name",
    "price_desc": "ci.price DESC NULLS LAST, ci.name",
}

# Readable names instead of ids: ClothingItem joined with its five
# reference tables (Category is joined twice to get the parent category).
_ITEM_COLUMNS = """
           ci.item_id, ci.user_id, ci.name, ci.size, ci.purchase_date, ci.price,
           ci.image_path, ci.created_at, ci.updated_at,
           ci.category_id, ci.brand_id, ci.color_id, ci.season_id, ci.occasion_id,
           COALESCE(pc.name || ' / ', '') || c.name AS category,
           b.name   AS brand,
           col.name AS color,
           col.hex_code,
           s.name   AS season,
           o.name   AS occasion
"""
_ITEM_FROM = """
    FROM ClothingItem ci
    JOIN Category c        ON c.category_id   = ci.category_id
    LEFT JOIN Category pc  ON pc.category_id  = c.parent_category_id
    LEFT JOIN Brand b      ON b.brand_id      = ci.brand_id
    JOIN Color col         ON col.color_id    = ci.color_id
    JOIN Season s          ON s.season_id     = ci.season_id
    JOIN Occasion o        ON o.occasion_id   = ci.occasion_id
"""
# Q-02 filters: a NULL parameter switches its condition off.
_SEARCH_WHERE = """
    WHERE ci.user_id = %(user_id)s
      AND (%(category_id)s IS NULL
           OR ci.category_id = %(category_id)s
           OR c.parent_category_id = %(category_id)s)
      AND (%(color_id)s     IS NULL OR ci.color_id    = %(color_id)s)
      AND (%(season_id)s    IS NULL OR ci.season_id   = %(season_id)s)
      AND (%(brand_id)s     IS NULL OR ci.brand_id    = %(brand_id)s)
      AND (%(occasion_id)s  IS NULL OR ci.occasion_id = %(occasion_id)s)
      AND (%(name_pattern)s IS NULL OR ci.name ILIKE %(name_pattern)s)
"""


def _like_pattern(text):
    """'50% off' -> '%50\\% off%' so % and _ typed by the user match literally."""
    escaped = text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


# ------------------------------------------------------------------- READ
def list_reference_options(selected=None):
    """Values for the drop-downs of the item form and the filter bar (FR-6).

    Only active values are offered (integrity rule 3). ``selected`` maps a
    column (e.g. "color_id") to the id that is currently chosen; that value
    is kept in the list even if a moderator deactivated it meanwhile, so
    editing an old item does not silently change it.
    """
    selected = selected or {}

    def keep(column):
        return selected.get(column)

    with get_db_connection() as conn, conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(
            """
            SELECT c.category_id AS id,
                   COALESCE(p.name || ' / ', '') || c.name AS label,
                   c.parent_category_id IS NULL AS is_parent
            FROM Category c
            LEFT JOIN Category p ON p.category_id = c.parent_category_id
            WHERE (c.is_active AND COALESCE(p.is_active, TRUE))
               OR c.category_id = %s
            ORDER BY label
            """,
            (keep("category_id"),),
        )
        categories = cur.fetchall()

        cur.execute(
            "SELECT brand_id AS id, name AS label FROM Brand "
            "WHERE is_active OR brand_id = %s ORDER BY name",
            (keep("brand_id"),),
        )
        brands = cur.fetchall()

        cur.execute(
            "SELECT color_id AS id, name AS label, hex_code FROM Color "
            "WHERE is_active OR color_id = %s ORDER BY name",
            (keep("color_id"),),
        )
        colors = cur.fetchall()

        cur.execute(
            """
            SELECT season_id AS id, name AS label FROM Season
            WHERE is_active OR season_id = %s
            ORDER BY array_position(ARRAY['Spring', 'Summer', 'Autumn', 'Winter'],
                                    name::text), name
            """,
            (keep("season_id"),),
        )
        seasons = cur.fetchall()

        cur.execute(
            "SELECT occasion_id AS id, name AS label FROM Occasion "
            "WHERE is_active OR occasion_id = %s ORDER BY name",
            (keep("occasion_id"),),
        )
        occasions = cur.fetchall()

    return {
        "category_id": categories,
        "brand_id": brands,
        "color_id": colors,
        "season_id": seasons,
        "occasion_id": occasions,
    }


def search_items(user_id, filters=None, sort="name", page=1, page_size=PAGE_SIZE):
    """Q-02: multi-criteria wardrobe search (FR-7).

    ``filters`` may contain category_id, color_id, season_id, brand_id,
    occasion_id and name; missing / None values are ignored. Choosing a
    parent category (e.g. Apparel) also returns the items of its
    subcategories. Returns (rows, total_count, total_value).
    """
    filters = filters or {}
    name = (filters.get("name") or "").strip()
    params = {
        "user_id": user_id,
        "category_id": filters.get("category_id"),
        "color_id": filters.get("color_id"),
        "season_id": filters.get("season_id"),
        "brand_id": filters.get("brand_id"),
        "occasion_id": filters.get("occasion_id"),
        "name_pattern": _like_pattern(name) if name else None,
        "limit": page_size,
        "offset": (max(page, 1) - 1) * page_size,
    }
    order_by = SORT_ORDERS.get(sort, SORT_ORDERS["name"])

    with get_db_connection() as conn, conn.cursor(cursor_factory=RealDictCursor) as cur:
        # The window functions add the number and total price of ALL matching
        # items to every row, so one query fills both the page and the summary.
        cur.execute(
            "SELECT COUNT(*) OVER () AS total_count, SUM(ci.price) OVER () AS total_value,"
            + _ITEM_COLUMNS + _ITEM_FROM + _SEARCH_WHERE
            + " ORDER BY " + order_by
            + " LIMIT %(limit)s OFFSET %(offset)s",
            params,
        )
        rows = cur.fetchall()
        if rows:
            return rows, rows[0]["total_count"], rows[0]["total_value"]
        if params["offset"] == 0:
            return rows, 0, None

        # Page past the end: still report how many items match.
        cur.execute(
            "SELECT COUNT(*) AS total_count, SUM(ci.price) AS total_value"
            + _ITEM_FROM + _SEARCH_WHERE,
            params,
        )
        summary = cur.fetchone()
        return rows, summary["total_count"], summary["total_value"]


def get_item(item_id):
    """One item with readable reference names, or None if it does not exist.

    The row contains user_id, so the route can answer 403 for an item that
    belongs to somebody else and 404 for an id that does not exist (NFR-1).
    """
    with get_db_connection() as conn, conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute("SELECT" + _ITEM_COLUMNS + _ITEM_FROM + " WHERE ci.item_id = %s",
                    (item_id,))
        return cur.fetchone()


def list_outfits_with_item(item_id, user_id):
    """Names of the user's outfits that contain the item (shown before deleting)."""
    with get_db_connection() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT o.name
            FROM OutfitItem oi
            JOIN Outfit o ON o.outfit_id = oi.outfit_id
            WHERE oi.item_id = %s AND o.user_id = %s
            ORDER BY o.name
            """,
            (item_id, user_id),
        )
        return [row[0] for row in cur.fetchall()]


def image_in_use(image_path):
    """True if any item still points to this photo (seeded photos are shared)."""
    with get_db_connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT EXISTS (SELECT 1 FROM ClothingItem WHERE image_path = %s)",
                    (image_path,))
        return cur.fetchone()[0]


# ----------------------------------------------------------------- CREATE
def create_item(user_id, data):
    """Insert an item for the logged-in user and return its id (FR-6).

    ``data`` holds the ITEM_FIELDS values (brand_id, size, purchase_date,
    price and image_path may be None).
    """
    with get_db_connection() as conn, conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO ClothingItem (user_id, category_id, brand_id, color_id,
                                      season_id, occasion_id, name, size,
                                      purchase_date, price, image_path)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING item_id
            """,
            (user_id, *(data.get(field) for field in ITEM_FIELDS)),
        )
        return cur.fetchone()[0]


# ----------------------------------------------------------------- UPDATE
def update_item(item_id, user_id, data):
    """Change an item of the logged-in user. Returns False if no row matched."""
    with get_db_connection() as conn, conn.cursor() as cur:
        cur.execute(
            """
            UPDATE ClothingItem
            SET category_id = %s, brand_id = %s, color_id = %s, season_id = %s,
                occasion_id = %s, name = %s, size = %s, purchase_date = %s,
                price = %s, image_path = %s, updated_at = now()
            WHERE item_id = %s AND user_id = %s
            """,
            (*(data.get(field) for field in ITEM_FIELDS), item_id, user_id),
        )
        return cur.rowcount == 1


# ----------------------------------------------------------------- DELETE
def delete_item(item_id, user_id):
    """Delete an item of the logged-in user (FR-6).

    Its OutfitItem and WearLog rows are removed by ON DELETE CASCADE (NFR-6).
    Returns the deleted row's image_path in a dict, or None if nothing matched.
    """
    with get_db_connection() as conn, conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(
            """
            DELETE FROM ClothingItem
            WHERE item_id = %s AND user_id = %s
            RETURNING item_id, image_path
            """,
            (item_id, user_id),
        )
        return cur.fetchone()
