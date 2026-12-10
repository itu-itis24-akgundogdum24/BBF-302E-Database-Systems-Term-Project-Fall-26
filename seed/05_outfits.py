"""Seed Outfit and OutfitItem with rule-based outfits from real wardrobe items.

Responsible: Yusuf Yiğit Yıldırım
Needs "User" (seed_users.py) and ClothingItem (04_clothing_items.py).

Rule: an outfit is (top + bottom) or a dress, plus shoes, and all of its
items have the same season and occasion (Kaggle season / usage).
Run from the project folder:  python seed/05_outfits.py
"""

import os
import random
import sys
from collections import defaultdict

from dotenv import load_dotenv
from psycopg2.extras import execute_values

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PROJECT_ROOT)
load_dotenv(os.path.join(PROJECT_ROOT, ".env"))

from db import get_db_connection  # noqa: E402

SEED = 302
MAX_OUTFITS_PER_USER = 5
FAVORITE_SHARE = 0.25
PUBLIC_SHARE = 0.35
HIDDEN_PUBLIC_OUTFITS = 3
MODERATOR_USERNAME = "demo_moderator"

# Kaggle subcategories (Category rows under Apparel / Footwear) -> outfit role.
ROLES = {
    ("Apparel", "Topwear"): "top",
    ("Apparel", "Bottomwear"): "bottom",
    ("Apparel", "Dress"): "dress",
    ("Footwear", "Shoes"): "shoes",
    ("Footwear", "Sandal"): "shoes",
    ("Footwear", "Flip Flops"): "shoes",
}


def load_items(cur):
    cur.execute(
        """
        SELECT ci.user_id, ci.item_id, p.name, c.name, s.name, o.name
        FROM ClothingItem ci
        JOIN Category c ON c.category_id = ci.category_id
        JOIN Category p ON p.category_id = c.parent_category_id
        JOIN Season s   ON s.season_id   = ci.season_id
        JOIN Occasion o ON o.occasion_id = ci.occasion_id
        ORDER BY ci.user_id, ci.item_id
        """
    )
    groups = defaultdict(lambda: defaultdict(list))
    for user_id, item_id, parent, category, season, occasion in cur.fetchall():
        role = ROLES.get((parent, category))
        if role:
            groups[user_id][(season, occasion)].append((role, item_id))
    return groups


def build_outfits(groups):
    """[(user_id, name, [item ids]), ...] following the outfit rule."""
    outfits = []
    for user_id, by_style in groups.items():
        candidates = []
        for (season, occasion), items in sorted(by_style.items()):
            pool = defaultdict(list)
            for role, item_id in items:
                pool[role].append(item_id)
            if not pool["shoes"]:
                continue
            for _ in range(3):
                if pool["dress"] and (random.random() < 0.5 or not (pool["top"] and pool["bottom"])):
                    body = [random.choice(pool["dress"])]
                elif pool["top"] and pool["bottom"]:
                    body = [random.choice(pool["top"]), random.choice(pool["bottom"])]
                else:
                    break
                candidates.append((season, occasion, tuple(body + [random.choice(pool["shoes"])])))

        seen, count = set(), defaultdict(int)
        random.shuffle(candidates)
        for season, occasion, item_ids in candidates:
            if item_ids in seen or len(seen) >= MAX_OUTFITS_PER_USER:
                continue
            seen.add(item_ids)
            count[(season, occasion)] += 1
            name = f"{season} {occasion} look {count[(season, occasion)]}"
            outfits.append((user_id, name, list(item_ids)))
    return outfits


def main():
    random.seed(SEED)
    with get_db_connection() as conn, conn.cursor() as cur:
        groups = load_items(cur)
        if not groups:
            sys.exit("No usable clothing items. Run seed/04_clothing_items.py first.")

        # OutfitItem and OutfitPlan rows are removed by ON DELETE CASCADE.
        cur.execute("DELETE FROM Outfit")
        cur.execute("ALTER TABLE Outfit ALTER COLUMN outfit_id RESTART WITH 1")

        outfit_items = []
        outfits = build_outfits(groups)
        for user_id, name, item_ids in outfits:
            cur.execute(
                """
                INSERT INTO Outfit (user_id, name, is_favorite, is_public)
                VALUES (%s, %s, %s, %s)
                RETURNING outfit_id
                """,
                (user_id, name, random.random() < FAVORITE_SHARE,
                 random.random() < PUBLIC_SHARE),
            )
            outfit_id = cur.fetchone()[0]
            outfit_items += [(outfit_id, item_id, order)
                             for order, item_id in enumerate(item_ids, start=1)]

        execute_values(
            cur,
            "INSERT INTO OutfitItem (outfit_id, item_id, display_order) VALUES %s",
            outfit_items, page_size=1000,
        )

        cur.execute(
            """
            UPDATE Outfit
            SET moderation_status = 'hidden', moderated_at = now(),
                moderated_by = (SELECT user_id FROM "User" WHERE username = %s),
                moderation_note = 'Sample moderation: hidden from the public feed'
            WHERE outfit_id IN (SELECT outfit_id FROM Outfit WHERE is_public
                                ORDER BY outfit_id LIMIT %s)
            """,
            (MODERATOR_USERNAME, HIDDEN_PUBLIC_OUTFITS),
        )

    print(f"Inserted {len(outfits)} outfits with {len(outfit_items)} outfit items.")


if __name__ == "__main__":
    main()
