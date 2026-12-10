"""Data-access functions for OutfitPlan and WearLog (FR-12, FR-13).

Responsible: Mehmet Akgündoğdu

Every function runs parameterized raw SQL through psycopg2 (NFR-2, NFR-9).
OutfitPlan and WearLog have no user_id column (3NF), so the owner is reached
through Outfit (plans) or ClothingItem (wear records) and the ownership check
is part of every statement. A function that returns None / False / an empty
result did not touch any row because the record is missing or not the
user's; the route turns that into 403 / 404.

UNIQUE and CHECK violations are NOT caught here. They propagate as psycopg2
errors so the route can show a readable HTTP 422 message (NFR-8).

The same statements with example values are in
crud/mehmet_akgundogdu_crud.sql, queries/q05_wear_stats.sql and
queries/q06_unworn_items.sql.
"""

from psycopg2.extras import RealDictCursor

from db import get_db_connection

# Whitelisted ORDER BY clauses for Q-05 (never user text).
WEAR_ORDERS = {
    "most": "wear_count DESC, ci.name, ci.item_id",
    "least": "wear_count ASC, ci.name, ci.item_id",
}

_PLAN_COLUMNS = """
       p.plan_id, p.plan_date, p.status, p.note,
       o.outfit_id, o.name AS outfit_name,
       (SELECT COUNT(*) FROM OutfitItem oi WHERE oi.outfit_id = o.outfit_id) AS item_count,
       (SELECT COUNT(*) FROM WearLog w WHERE w.plan_id = p.plan_id)         AS logged_count
"""


# ------------------------------------------------------------ form options
def list_outfits(user_id):
    """The user's outfits for the 'plan an outfit' drop-down."""
    with get_db_connection() as conn, conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(
            "SELECT outfit_id, name FROM Outfit WHERE user_id = %s ORDER BY name, outfit_id",
            (user_id,),
        )
        return cur.fetchall()


def list_items(user_id):
    """The user's items for the 'record a wear' drop-down."""
    with get_db_connection() as conn, conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(
            "SELECT item_id, name, purchase_date FROM ClothingItem "
            "WHERE user_id = %s ORDER BY name, item_id",
            (user_id,),
        )
        return cur.fetchall()


# --------------------------------------------------------------- OutfitPlan
def list_plans(user_id, first_day, last_day):
    """Calendar view: the user's plans between two dates, oldest first."""
    with get_db_connection() as conn, conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(
            f"""
            SELECT {_PLAN_COLUMNS}
            FROM   OutfitPlan p
            JOIN   Outfit o ON o.outfit_id = p.outfit_id
            WHERE  o.user_id = %s
              AND  p.plan_date BETWEEN %s AND %s
            ORDER  BY p.plan_date, o.name, p.plan_id
            """,
            (user_id, first_day, last_day),
        )
        return cur.fetchall()


def get_plan(user_id, plan_id):
    """One plan of this user, or None."""
    with get_db_connection() as conn, conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(
            f"""
            SELECT {_PLAN_COLUMNS}
            FROM   OutfitPlan p
            JOIN   Outfit o ON o.outfit_id = p.outfit_id
            WHERE  o.user_id = %s AND p.plan_id = %s
            """,
            (user_id, plan_id),
        )
        return cur.fetchone()


def create_plan(user_id, outfit_id, plan_date, note):
    """Plan an outfit for a date. Returns the new plan_id, or None when the
    outfit does not belong to the user. A second plan of the same outfit on
    the same date raises UniqueViolation (outfitplan_outfit_id_plan_date_key)."""
    with get_db_connection() as conn, conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO OutfitPlan (outfit_id, plan_date, note)
            SELECT o.outfit_id, %s, %s
            FROM   Outfit o
            WHERE  o.outfit_id = %s AND o.user_id = %s
            RETURNING plan_id
            """,
            (plan_date, note, outfit_id, user_id),
        )
        row = cur.fetchone()
        return row[0] if row else None


def update_plan(user_id, plan_id, outfit_id, plan_date, note):
    """Change outfit / date / note of a still 'planned' plan. Both the current
    and the new outfit must belong to the user. Returns plan_id or None."""
    with get_db_connection() as conn, conn.cursor() as cur:
        cur.execute(
            """
            UPDATE OutfitPlan p
            SET    outfit_id = %s, plan_date = %s, note = %s, updated_at = now()
            WHERE  p.plan_id = %s
              AND  p.status  = 'planned'
              AND  EXISTS (SELECT 1 FROM Outfit o
                           WHERE o.outfit_id = p.outfit_id AND o.user_id = %s)
              AND  EXISTS (SELECT 1 FROM Outfit o2
                           WHERE o2.outfit_id = %s AND o2.user_id = %s)
            RETURNING p.plan_id
            """,
            (outfit_id, plan_date, note, plan_id, user_id, outfit_id, user_id),
        )
        row = cur.fetchone()
        return row[0] if row else None


def cancel_plan(user_id, plan_id):
    """status = 'cancelled' (the row stays, so the history is kept)."""
    with get_db_connection() as conn, conn.cursor() as cur:
        cur.execute(
            """
            UPDATE OutfitPlan p
            SET    status = 'cancelled', updated_at = now()
            FROM   Outfit o
            WHERE  o.outfit_id = p.outfit_id AND o.user_id = %s
              AND  p.plan_id = %s AND p.status = 'planned'
            RETURNING p.plan_id
            """,
            (user_id, plan_id),
        )
        return cur.fetchone() is not None


def delete_plan(user_id, plan_id):
    """Delete a plan. WearLog.plan_id becomes NULL (ON DELETE SET NULL), so
    the wear history survives."""
    with get_db_connection() as conn, conn.cursor() as cur:
        cur.execute(
            """
            DELETE FROM OutfitPlan p
            USING  Outfit o
            WHERE  o.outfit_id = p.outfit_id AND o.user_id = %s AND p.plan_id = %s
            RETURNING p.plan_id
            """,
            (user_id, plan_id),
        )
        return cur.fetchone() is not None


def mark_plan_worn(user_id, plan_id):
    """Mark a planned outfit as worn: ONE transaction (NFR-5).

    Step A  UPDATE the plan to 'worn' (owner, status 'planned', not in the
            future).
    Step B  INSERT one WearLog row per outfit item. ON CONFLICT DO NOTHING
            skips an item already logged that day instead of failing the
            whole transaction; items bought after the plan date are skipped
            too (the wearlog_not_before_purchase trigger would reject them).

    Returns {"ok": True, "logged": n, "items": m} on success, otherwise
    {"ok": False, "reason": "not_found" | "not_planned" | "future"}.
    """
    with get_db_connection() as conn, conn.cursor() as cur:
        cur.execute(
            """
            UPDATE OutfitPlan p
            SET    status = 'worn', updated_at = now()
            FROM   Outfit o
            WHERE  o.outfit_id = p.outfit_id AND o.user_id = %s
              AND  p.plan_id = %s
              AND  p.status = 'planned'
              AND  p.plan_date <= CURRENT_DATE
            RETURNING p.outfit_id
            """,
            (user_id, plan_id),
        )
        updated = cur.fetchone()
        if updated is None:
            cur.execute(
                """
                SELECT p.status, p.plan_date > CURRENT_DATE AS in_future
                FROM   OutfitPlan p JOIN Outfit o ON o.outfit_id = p.outfit_id
                WHERE  o.user_id = %s AND p.plan_id = %s
                """,
                (user_id, plan_id),
            )
            row = cur.fetchone()
            if row is None:
                return {"ok": False, "reason": "not_found"}
            if row[0] != "planned":
                return {"ok": False, "reason": "not_planned"}
            return {"ok": False, "reason": "future"}

        outfit_id = updated[0]
        cur.execute(
            """
            INSERT INTO WearLog (item_id, worn_date, plan_id)
            SELECT oi.item_id, p.plan_date, p.plan_id
            FROM   OutfitPlan p
            JOIN   OutfitItem   oi ON oi.outfit_id = p.outfit_id
            JOIN   ClothingItem ci ON ci.item_id   = oi.item_id
            WHERE  p.plan_id = %s
              AND  (ci.purchase_date IS NULL OR ci.purchase_date <= p.plan_date)
            ON CONFLICT (item_id, worn_date) DO NOTHING
            """,
            (plan_id,),
        )
        logged = cur.rowcount
        cur.execute("SELECT COUNT(*) FROM OutfitItem WHERE outfit_id = %s", (outfit_id,))
        return {"ok": True, "logged": logged, "items": cur.fetchone()[0]}


# ------------------------------------------------------------------ WearLog
def get_item_for_wear(user_id, item_id):
    """(item_id, name, purchase_date) of an item of this user, or None."""
    with get_db_connection() as conn, conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(
            "SELECT item_id, name, purchase_date FROM ClothingItem "
            "WHERE item_id = %s AND user_id = %s",
            (item_id, user_id),
        )
        return cur.fetchone()


def record_wear(user_id, item_id, worn_date):
    """Record wearing one item directly (plan_id NULL). Returns wear_id or
    None when the item is not the user's. A second record of the same item on
    the same day raises UniqueViolation; a date before the purchase date or in
    the future raises CheckViolation."""
    with get_db_connection() as conn, conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO WearLog (item_id, worn_date)
            SELECT c.item_id, %s
            FROM   ClothingItem c
            WHERE  c.item_id = %s AND c.user_id = %s
            RETURNING wear_id
            """,
            (worn_date, item_id, user_id),
        )
        row = cur.fetchone()
        return row[0] if row else None


def delete_wear(user_id, wear_id):
    """Remove a wear record the user created by mistake."""
    with get_db_connection() as conn, conn.cursor() as cur:
        cur.execute(
            """
            DELETE FROM WearLog w
            USING  ClothingItem c
            WHERE  c.item_id = w.item_id AND c.user_id = %s AND w.wear_id = %s
            RETURNING w.wear_id
            """,
            (user_id, wear_id),
        )
        return cur.fetchone() is not None


def list_recent_wears(user_id, limit=10):
    """Usage history: the user's latest wear records."""
    with get_db_connection() as conn, conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(
            """
            SELECT w.wear_id, w.worn_date, w.plan_id, c.item_id, c.name AS item_name
            FROM   WearLog w
            JOIN   ClothingItem c ON c.item_id = w.item_id
            WHERE  c.user_id = %s
            ORDER  BY w.worn_date DESC, w.wear_id DESC
            LIMIT  %s
            """,
            (user_id, limit),
        )
        return cur.fetchall()


# ------------------------------------------------------- usage statistics
def wear_stats(user_id, order="most", limit=5):
    """Q-05: most / least worn items with wear count and cost per wear.

    LEFT JOIN keeps never-worn items (count 0); NULLIF(COUNT, 0) avoids a
    division by zero, so cost_per_wear is NULL for them.
    """
    order_by = WEAR_ORDERS[order]  # KeyError on anything but the two keys
    with get_db_connection() as conn, conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(
            f"""
            SELECT ci.item_id, ci.name, ci.price,
                   COUNT(w.wear_id) AS wear_count,
                   ROUND(ci.price / NULLIF(COUNT(w.wear_id), 0), 2) AS cost_per_wear
            FROM   ClothingItem ci
            LEFT   JOIN WearLog w ON w.item_id = ci.item_id
            WHERE  ci.user_id = %s
            GROUP  BY ci.item_id, ci.name, ci.price
            ORDER  BY {order_by}
            LIMIT  %s
            """,
            (user_id, limit),
        )
        return cur.fetchall()


def unworn_items(user_id, limit=50):
    """Q-06: items not worn in the last 3 months, with the last worn date.

    Returns (rows, total): rows are cut to ``limit``, total counts them all.
    """
    where = """
        FROM ClothingItem ci
        WHERE ci.user_id = %s
          AND NOT EXISTS (SELECT 1 FROM WearLog w
                          WHERE w.item_id = ci.item_id
                            AND w.worn_date >= CURRENT_DATE - INTERVAL '3 months')
    """
    with get_db_connection() as conn, conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute("SELECT COUNT(*) AS n " + where, (user_id,))
        total = cur.fetchone()["n"]
        cur.execute(
            """
            SELECT ci.item_id, ci.name, ci.price,
                   (SELECT MAX(w2.worn_date) FROM WearLog w2
                    WHERE w2.item_id = ci.item_id) AS last_worn
            """ + where + """
            ORDER BY last_worn NULLS FIRST, ci.name, ci.item_id
            LIMIT %s
            """,
            (user_id, limit),
        )
        return cur.fetchall(), total
