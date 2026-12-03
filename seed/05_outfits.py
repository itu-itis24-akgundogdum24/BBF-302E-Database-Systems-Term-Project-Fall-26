# 05_outfits.py  (Yusuf Yigit Yildirim)
# Creates sample outfits from each user's own clothing items.
# Needs: users (01) and clothing items (04) already loaded.
# Run from the project folder:  python seed/05_outfits.py

import os
import random
import sys

from dotenv import load_dotenv

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from db import get_db_connection  # noqa: E402

load_dotenv()
random.seed(42)  # same data every time

OUTFITS_PER_USER = 3
ITEMS_PER_OUTFIT = 3
NAMES = ["Office Monday", "Weekend Walk", "Dinner Night", "Gym Day", "Rainy Day", "Summer Trip"]

with get_db_connection() as conn:  # commits at the end, rolls back on any error
    cur = conn.cursor()

    # Start clean (OutfitItem rows are deleted automatically by CASCADE)
    cur.execute("DELETE FROM Outfit")

    # Every user's clothing items
    cur.execute("SELECT user_id, item_id FROM ClothingItem ORDER BY user_id, item_id")
    items_by_user = {}
    for user_id, item_id in cur.fetchall():
        items_by_user.setdefault(user_id, []).append(item_id)

    outfit_count = 0
    for user_id, items in items_by_user.items():
        if len(items) < ITEMS_PER_OUTFIT:
            continue  # not enough clothes for an outfit

        for name in random.sample(NAMES, OUTFITS_PER_USER):
            cur.execute(
                """INSERT INTO Outfit (user_id, name, is_favorite, is_public)
                   VALUES (%s, %s, %s, %s) RETURNING outfit_id""",
                (user_id, name, random.random() < 0.2, random.random() < 0.3),
            )
            outfit_id = cur.fetchone()[0]

            chosen = random.sample(items, ITEMS_PER_OUTFIT)
            for order, item_id in enumerate(chosen, start=1):
                cur.execute(
                    "INSERT INTO OutfitItem (outfit_id, item_id, display_order) VALUES (%s, %s, %s)",
                    (outfit_id, item_id, order),
                )
            outfit_count += 1

print(f"Inserted {outfit_count} outfits.")
