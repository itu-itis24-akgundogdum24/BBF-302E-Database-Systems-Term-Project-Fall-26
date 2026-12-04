# 06_plan_wearlog.py  (Mehmet Akgundogdu)
# Seeds OutfitPlan and WearLog.
# Run AFTER the users, reference, clothing item and outfit seeds
# (normally through seed/run_all.py).
#
# Rules (Milestone 2, section 7):
#  - plan dates: 6 months ago .. 1 month ahead, one plan per outfit and date
#  - past plans ~85% worn, ~15% cancelled; today and future = planned
#  - each worn plan -> one WearLog row per outfit item (plan_id set)
#  - ~30% of all logs are direct wears (plan_id NULL)
#  - worn_date >= purchase_date and never in the future
#  - ~15% of items have no wear in the last 3 months (for Q-06)

import os
import random
import sys
from datetime import date, timedelta

import psycopg2
from psycopg2.extras import execute_values

random.seed(42)  # same data on every run

MAX_PLANS = 4000
PAST_DAYS = 180
FUTURE_DAYS = 30
WORN_SHARE = 0.85
DIRECT_SHARE = 0.30
QUIET_SHARE = 0.15

NOTES = [None, None, None, "Work", "Dinner", "Weekend trip",
         "Meeting", "Birthday", "Casual day", "Interview"]


def load_env():
    """Read the project's .env file (DB settings) without extra packages."""
    project = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    path = os.path.join(project, ".env")
    if not os.path.exists(path):
        return
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def connect():
    load_env()
    url = os.environ.get("DATABASE_URL")
    if url:
        return psycopg2.connect(url)
    return psycopg2.connect(
        host=os.environ.get("DB_HOST", "localhost"),
        port=os.environ.get("DB_PORT", "5432"),
        dbname=os.environ.get("DB_NAME", "databee"),
        user=os.environ.get("DB_USER", "postgres"),
        password=os.environ.get("DB_PASSWORD", ""),
    )


def main():
    conn = connect()
    # "with conn" = one transaction: commit on success, rollback on error
    with conn, conn.cursor() as cur:
        cur.execute("SELECT COUNT(*) FROM OutfitPlan")
        if cur.fetchone()[0] > 0:
            print("OutfitPlan already has rows - nothing to do.")
            return

        today = date.today()

        # ---------- 1) OutfitPlan ----------
        cur.execute("SELECT outfit_id FROM Outfit ORDER BY outfit_id")
        outfit_ids = [r[0] for r in cur.fetchall()]
        if not outfit_ids:
            print("No outfits found. Run the Outfit seed (05) first.")
            sys.exit(1)

        plans = []
        for outfit_id in outfit_ids:
            n = random.choices([0, 1, 2], weights=[40, 40, 20])[0]
            # sample() gives distinct dates -> no (outfit_id, plan_date) duplicates
            for offset in random.sample(range(-PAST_DAYS, FUTURE_DAYS + 1), n):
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

        execute_values(
            cur,
            "INSERT INTO OutfitPlan (outfit_id, plan_date, status, note) VALUES %s",
            plan_rows,
            page_size=1000,
        )

        # ---------- 2) WearLog from worn plans ----------
        cur.execute("""
            INSERT INTO WearLog (item_id, worn_date, plan_id)
            SELECT oi.item_id, p.plan_date, p.plan_id
            FROM   OutfitPlan p
            JOIN   OutfitItem  oi ON oi.outfit_id = p.outfit_id
            JOIN   ClothingItem c ON c.item_id    = oi.item_id
            WHERE  p.status = 'worn'
              AND  p.plan_date <= CURRENT_DATE
              AND  (c.purchase_date IS NULL OR c.purchase_date <= p.plan_date)
            ON CONFLICT (item_id, worn_date) DO NOTHING
        """)
        plan_logs = cur.rowcount

        # ---------- 3) Direct single-item wears (plan_id NULL) ----------
        cur.execute("SELECT item_id, purchase_date FROM ClothingItem")
        items = cur.fetchall()
        direct_target = round(plan_logs * DIRECT_SHARE / (1 - DIRECT_SHARE))
        window_start = today - timedelta(days=PAST_DAYS)

        direct = set()
        tries = 0
        while items and len(direct) < direct_target and tries < direct_target * 5:
            tries += 1
            item_id, purchase_date = random.choice(items)
            low = max(window_start, purchase_date) if purchase_date else window_start
            if low > today:
                continue
            worn_date = low + timedelta(days=random.randint(0, (today - low).days))
            direct.add((item_id, worn_date))

        if direct:
            execute_values(
                cur,
                "INSERT INTO WearLog (item_id, worn_date) VALUES %s "
                "ON CONFLICT (item_id, worn_date) DO NOTHING",
                list(direct),
                page_size=1000,
            )

        # ---------- 4) ~15% of items: no wear in the last 3 months ----------
        quiet = random.sample([i[0] for i in items], int(len(items) * QUIET_SHARE))
        if quiet:
            cur.execute(
                "DELETE FROM WearLog WHERE item_id = ANY(%s) "
                "AND worn_date >= CURRENT_DATE - INTERVAL '3 months'",
                (quiet,),
            )

        cur.execute("SELECT COUNT(*) FROM OutfitPlan")
        n_plans = cur.fetchone()[0]
        cur.execute("SELECT COUNT(*) FROM WearLog")
        n_logs = cur.fetchone()[0]
        print(f"Seeded {n_plans} outfit plans and {n_logs} wear logs.")


if __name__ == "__main__":
    main()