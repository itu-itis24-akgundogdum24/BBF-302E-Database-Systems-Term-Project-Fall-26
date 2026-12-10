"""Seed OutfitPlan and WearLog after clothing and outfit data is loaded."""

import random
import sys
from datetime import timedelta
from pathlib import Path

from dotenv import load_dotenv
from psycopg2.extras import execute_values

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))
load_dotenv(PROJECT_ROOT / ".env")

from db import get_db_connection  # noqa: E402

random.seed(42)

MAX_PLANS = 4000
PAST_DAYS = 180
FUTURE_DAYS = 30
WORN_SHARE = 0.85
DIRECT_SHARE = 0.30
QUIET_SHARE = 0.15
NOTES = [
    None, None, None, "Work", "Dinner", "Weekend trip", "Meeting",
    "Birthday", "Casual day", "Interview",
]


def main():
    with get_db_connection() as connection, connection.cursor() as cursor:
        cursor.execute("SELECT COUNT(*) FROM OutfitPlan")
        if cursor.fetchone()[0] > 0:
            print("OutfitPlan already has rows; keeping the existing plans and logs.")
            return

        # The database decides what "today" is (CURRENT_DATE), because the
        # CHECK constraints of schema/08 use it. Python's date.today() could
        # differ for a few hours if the server runs in another time zone.
        cursor.execute("SELECT CURRENT_DATE")
        today = cursor.fetchone()[0]
        cursor.execute("SELECT outfit_id FROM Outfit ORDER BY outfit_id")
        outfit_ids = [row[0] for row in cursor.fetchall()]
        if not outfit_ids:
            raise RuntimeError("No outfits found. Run the Outfit seed (05) first.")

        plans = []
        for outfit_id in outfit_ids:
            count = random.choices((0, 1, 2), weights=(40, 40, 20))[0]
            for offset in random.sample(range(-PAST_DAYS, FUTURE_DAYS + 1), count):
                plans.append((outfit_id, today + timedelta(days=offset)))
        random.shuffle(plans)
        plans = plans[:MAX_PLANS]

        plan_rows = []
        for outfit_id, plan_date in plans:
            if plan_date < today:
                status = "worn" if random.random() < WORN_SHARE else "cancelled"
            else:
                status = "planned"
            plan_rows.append((outfit_id, plan_date, status, random.choice(NOTES)))

        if plan_rows:
            execute_values(
                cursor,
                """
                INSERT INTO OutfitPlan (outfit_id, plan_date, status, note)
                VALUES %s
                """,
                plan_rows,
                page_size=1000,
            )

        cursor.execute(
            """
            INSERT INTO WearLog (item_id, worn_date, plan_id)
            SELECT oi.item_id, p.plan_date, p.plan_id
            FROM OutfitPlan p
            JOIN OutfitItem oi ON oi.outfit_id = p.outfit_id
            JOIN ClothingItem ci ON ci.item_id = oi.item_id
            WHERE p.status = 'worn'
              AND p.plan_date <= CURRENT_DATE
              AND (ci.purchase_date IS NULL OR ci.purchase_date <= p.plan_date)
            ON CONFLICT (item_id, worn_date) DO NOTHING
            """
        )
        plan_logs = cursor.rowcount

        cursor.execute("SELECT item_id, purchase_date FROM ClothingItem")
        items = cursor.fetchall()
        direct_target = round(plan_logs * DIRECT_SHARE / (1 - DIRECT_SHARE))
        window_start = today - timedelta(days=PAST_DAYS)
        direct = set()
        attempts = 0
        while items and len(direct) < direct_target and attempts < direct_target * 5:
            attempts += 1
            item_id, purchase_date = random.choice(items)
            earliest = max(window_start, purchase_date) if purchase_date else window_start
            if earliest <= today:
                worn_date = earliest + timedelta(
                    days=random.randint(0, (today - earliest).days)
                )
                direct.add((item_id, worn_date))

        if direct:
            execute_values(
                cursor,
                """
                INSERT INTO WearLog (item_id, worn_date)
                VALUES %s
                ON CONFLICT (item_id, worn_date) DO NOTHING
                """,
                list(direct),
                page_size=1000,
            )

        quiet_items = random.sample(
            [item_id for item_id, _ in items],
            int(len(items) * QUIET_SHARE),
        )
        if quiet_items:
            cursor.execute(
                """
                DELETE FROM WearLog
                WHERE item_id = ANY(%s)
                  AND worn_date >= CURRENT_DATE - INTERVAL '3 months'
                """,
                (quiet_items,),
            )

        cursor.execute("SELECT COUNT(*) FROM OutfitPlan")
        plan_count = cursor.fetchone()[0]
        cursor.execute("SELECT COUNT(*) FROM WearLog")
        wear_count = cursor.fetchone()[0]

    print(f"Seeded {plan_count} outfit plans and {wear_count} wear logs.")


if __name__ == "__main__":
    main()
