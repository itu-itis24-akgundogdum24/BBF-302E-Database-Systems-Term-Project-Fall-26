"""Verify the OutfitPlan / WearLog constraints and business rules.

Responsible: Mehmet Akgündoğdu

Run from the project root:   python scripts/verify_plan_wearlog_m3.py

Every check runs against temporary fixtures inside ONE transaction that is
rolled back at the end, so no test rows stay in the database. Each negative
test prints the PostgreSQL error (SQLSTATE and constraint name); each rule
test prints what was found. The output is the evidence for report section 3.3.
"""

import sys
import uuid
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from dotenv import load_dotenv
from psycopg2 import errors as pg_errors

load_dotenv(PROJECT_ROOT / ".env")

from db import get_db_connection  # noqa: E402

DAY = "CURRENT_DATE"


def expect_error(cursor, label, sql, params, error_class, constraint):
    """Run a statement that must fail with ``constraint``; undo it afterwards."""
    name = "sp_" + uuid.uuid4().hex[:8]
    cursor.execute(f"SAVEPOINT {name}")
    try:
        cursor.execute(sql, params)
    except error_class as error:
        found = error.diag.constraint_name
        if found != constraint:
            raise AssertionError(f"{label}: expected {constraint}, got {found}")
        print(f"PASS {label}\n     {error.__class__.__name__} "
              f"(SQLSTATE {error.pgcode}, constraint {found})\n     {error.diag.message_primary}")
        cursor.execute(f"ROLLBACK TO SAVEPOINT {name}")
        cursor.execute(f"RELEASE SAVEPOINT {name}")
        return
    cursor.execute(f"ROLLBACK TO SAVEPOINT {name}")
    raise AssertionError(f"{label}: the statement was accepted but must be rejected")


def one(cursor, sql, params=()):
    cursor.execute(sql, params)
    return cursor.fetchone()[0]


def make_fixtures(cursor):
    """A user with two items and two outfits. Returns the ids."""
    tag = uuid.uuid4().hex[:10]
    role_id = one(cursor, "SELECT role_id FROM Role WHERE role_name = 'Registered User'")
    user_id = one(
        cursor,
        'INSERT INTO "User" (role_id, username, email, password_hash) '
        "VALUES (%s, %s, %s, %s) RETURNING user_id",
        (role_id, f"pw_{tag}", f"pw_{tag}@databee.test", "x" * 60),
    )
    category_id = one(cursor, "INSERT INTO Category (name) VALUES (%s) RETURNING category_id", (f"c_{tag}",))
    color_id = one(cursor, "INSERT INTO Color (name, hex_code) VALUES (%s, '#123456') RETURNING color_id", (f"col_{tag}",))
    season_id = one(cursor, "INSERT INTO Season (name) VALUES (%s) RETURNING season_id", (f"s_{tag}"[:20],))
    occasion_id = one(cursor, "INSERT INTO Occasion (name) VALUES (%s) RETURNING occasion_id", (f"o_{tag}",))

    def item(name, purchase_offset):
        return one(
            cursor,
            "INSERT INTO ClothingItem (user_id, category_id, color_id, season_id, occasion_id, "
            "name, purchase_date, price) VALUES (%s, %s, %s, %s, %s, %s, CURRENT_DATE + %s, 300) "
            "RETURNING item_id",
            (user_id, category_id, color_id, season_id, occasion_id, name, purchase_offset),
        )

    old_item = item("verify old shirt", -100)       # bought 100 days ago
    new_item = item("verify new jacket", -2)        # bought 2 days ago

    def outfit(name, items):
        outfit_id = one(cursor, "INSERT INTO Outfit (user_id, name) VALUES (%s, %s) RETURNING outfit_id",
                        (user_id, name))
        for position, item_id in enumerate(items, start=1):
            cursor.execute("INSERT INTO OutfitItem (outfit_id, item_id, display_order) VALUES (%s, %s, %s)",
                           (outfit_id, item_id, position))
        return outfit_id

    outfit_a = outfit("verify outfit A", [old_item, new_item])
    outfit_b = outfit("verify outfit B", [old_item])
    return {"old_item": old_item, "new_item": new_item, "outfit_a": outfit_a, "outfit_b": outfit_b}


def main():
    with get_db_connection() as connection, connection.cursor() as cursor:
        ids = make_fixtures(cursor)
        old_item, new_item = ids["old_item"], ids["new_item"]
        outfit_a, outfit_b = ids["outfit_a"], ids["outfit_b"]

        print("=== OutfitPlan constraints ===")
        plan_a = one(cursor, "INSERT INTO OutfitPlan (outfit_id, plan_date) "
                             "VALUES (%s, CURRENT_DATE - 10) RETURNING plan_id", (outfit_a,))
        expect_error(cursor, "T1 same outfit twice on one date",
                     "INSERT INTO OutfitPlan (outfit_id, plan_date) VALUES (%s, CURRENT_DATE - 10)",
                     (outfit_a,), pg_errors.UniqueViolation, "outfitplan_outfit_id_plan_date_key")
        expect_error(cursor, "T2 unknown status value",
                     "INSERT INTO OutfitPlan (outfit_id, plan_date, status) "
                     "VALUES (%s, CURRENT_DATE - 9, 'finished')",
                     (outfit_a,), pg_errors.CheckViolation, "outfitplan_status_check")
        expect_error(cursor, "T3 plan for a nonexistent outfit",
                     "INSERT INTO OutfitPlan (outfit_id, plan_date) VALUES (-1, CURRENT_DATE)",
                     (), pg_errors.ForeignKeyViolation, "outfitplan_outfit_id_fkey")
        expect_error(cursor, "T4 a future plan cannot be 'worn'",
                     "INSERT INTO OutfitPlan (outfit_id, plan_date, status) "
                     "VALUES (%s, CURRENT_DATE + 5, 'worn')",
                     (outfit_a,), pg_errors.CheckViolation, "outfitplan_worn_not_future_ck")

        print("\n=== WearLog constraints ===")
        cursor.execute("INSERT INTO WearLog (item_id, worn_date) VALUES (%s, CURRENT_DATE - 20)", (old_item,))
        expect_error(cursor, "T5 same item twice on one day",
                     "INSERT INTO WearLog (item_id, worn_date) VALUES (%s, CURRENT_DATE - 20)",
                     (old_item,), pg_errors.UniqueViolation, "wearlog_item_id_worn_date_key")
        expect_error(cursor, "T6 wear record for a nonexistent item",
                     "INSERT INTO WearLog (item_id, worn_date) VALUES (-1, CURRENT_DATE)",
                     (), pg_errors.ForeignKeyViolation, "wearlog_item_id_fkey")
        expect_error(cursor, "T7 item worn before its purchase date (trigger)",
                     "INSERT INTO WearLog (item_id, worn_date) VALUES (%s, CURRENT_DATE - 30)",
                     (new_item,), pg_errors.CheckViolation, "wearlog_not_before_purchase")
        expect_error(cursor, "T8 wear record in the future",
                     "INSERT INTO WearLog (item_id, worn_date) VALUES (%s, CURRENT_DATE + 1)",
                     (old_item,), pg_errors.CheckViolation, "wearlog_not_future_ck")

        print("\n=== Mark as worn: transaction with ON CONFLICT ===")
        # old_item is already logged on CURRENT_DATE - 10 directly; the plan
        # of outfit A (old_item + new_item) on that date must skip it, and
        # new_item (bought 2 days ago) must be skipped too. No error.
        cursor.execute("INSERT INTO WearLog (item_id, worn_date) VALUES (%s, CURRENT_DATE - 10)", (old_item,))
        cursor.execute("UPDATE OutfitPlan SET status = 'worn' WHERE plan_id = %s", (plan_a,))
        cursor.execute(
            """
            INSERT INTO WearLog (item_id, worn_date, plan_id)
            SELECT oi.item_id, p.plan_date, p.plan_id
            FROM OutfitPlan p
            JOIN OutfitItem oi ON oi.outfit_id = p.outfit_id
            JOIN ClothingItem ci ON ci.item_id = oi.item_id
            WHERE p.plan_id = %s
              AND (ci.purchase_date IS NULL OR ci.purchase_date <= p.plan_date)
            ON CONFLICT (item_id, worn_date) DO NOTHING
            """,
            (plan_a,),
        )
        inserted = cursor.rowcount
        assert inserted == 0, f"expected 0 new rows (both items skipped), got {inserted}"
        print("PASS T9 ON CONFLICT DO NOTHING skipped the already logged item and the item "
              "bought later; the transaction did not fail (0 rows inserted)")

        print("\n=== Delete behaviour (NFR-6) ===")
        plan_b = one(cursor, "INSERT INTO OutfitPlan (outfit_id, plan_date, status) "
                             "VALUES (%s, CURRENT_DATE - 3, 'worn') RETURNING plan_id", (outfit_b,))
        cursor.execute("INSERT INTO WearLog (item_id, worn_date, plan_id) VALUES (%s, CURRENT_DATE - 3, %s)",
                       (old_item, plan_b))
        cursor.execute("DELETE FROM OutfitPlan WHERE plan_id = %s", (plan_b,))
        kept = one(cursor, "SELECT COUNT(*) FROM WearLog WHERE item_id = %s AND worn_date = CURRENT_DATE - 3",
                   (old_item,))
        orphan = one(cursor, "SELECT plan_id FROM WearLog WHERE item_id = %s AND worn_date = CURRENT_DATE - 3",
                     (old_item,))
        assert kept == 1 and orphan is None
        print("PASS T10 deleting a plan keeps its wear record and sets WearLog.plan_id to NULL")

        plan_c = one(cursor, "INSERT INTO OutfitPlan (outfit_id, plan_date, status) "
                             "VALUES (%s, CURRENT_DATE - 4, 'worn') RETURNING plan_id", (outfit_b,))
        cursor.execute("INSERT INTO WearLog (item_id, worn_date, plan_id) VALUES (%s, CURRENT_DATE - 4, %s)",
                       (old_item, plan_c))
        cursor.execute("DELETE FROM Outfit WHERE outfit_id = %s", (outfit_b,))
        plans_left = one(cursor, "SELECT COUNT(*) FROM OutfitPlan WHERE outfit_id = %s", (outfit_b,))
        logs_left = one(cursor, "SELECT COUNT(*) FROM WearLog WHERE item_id = %s AND worn_date = CURRENT_DATE - 4",
                        (old_item,))
        assert plans_left == 0 and logs_left == 1
        print("PASS T11 deleting an outfit deletes its plans (0 left) but keeps the wear records (1 kept)")

        connection.rollback()  # nothing of the above stays in the database
        print("\nAll checks passed. Every test row was rolled back.")


if __name__ == "__main__":
    main()
