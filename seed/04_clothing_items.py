"""Seed ClothingItem with products sampled from the Kaggle styles.csv file.

Responsible: Hasan Basri Ayvat
Needs, in this order:
  * "User" rows               (seed/seed_users.py)
  * Category, Brand, Season   (Mehmet Ali's reference-data seed)
  * Color, Occasion           (seed/03_colors_occasions.py)
  * seed/styles.csv           (see seed/kaggle_styles.py)

How the data is made (Milestone 2, Section 7):
  * name = productDisplayName; category, color, season and occasion are
    found through FK lookups; the brand is the longest Brand name the
    product name starts with (NULL if none matches, which is allowed).
  * Products whose season, usage or color is missing are not sampled,
    because those foreign keys are mandatory.
  * Every user gets items of one gender profile (Men or Women, plus Unisex),
    mostly 20-60 items; one stress-test user gets 1,000 items (NFR-3).
  * size, price (category-based ranges) and purchase_date (last 3 years)
    are generated. image_path points to the product photo inside
    static/uploads/items/; if seed/images/ exists, the photos of the
    sampled products are copied there.
  * Each user's items are inserted inside a SAVEPOINT: if a row is rejected,
    only that user's items are rolled back and the error is printed.
  * A fixed random seed makes the data the same on every machine. The
    script starts with TRUNCATE ... RESTART IDENTITY CASCADE, so it can be
    re-run. CASCADE also empties OutfitItem and WearLog, so run the outfit
    and wear-log seeds after this one (seed/run_all.py does that).

Run from the project folder:
    python seed/04_clothing_items.py
"""

import os
import random
import re
import shutil
import sys
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal

import psycopg2
from dotenv import load_dotenv
from psycopg2.extras import execute_values

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PROJECT_ROOT)
load_dotenv(os.path.join(PROJECT_ROOT, ".env"))

from db import get_db_connection  # noqa: E402
from seed.kaggle_styles import DEFAULT_IMAGES_DIR, read_styles  # noqa: E402

SEED = 302
STRESS_TEST_USERNAME = "demo_user"   # holds 1,000 items for the NFR-3 demo
STRESS_TEST_ITEMS = 1000
TYPICAL_ITEMS = (20, 60)
SMALL_WARDROBE_ITEMS = (0, 19)       # "mostly 20-60": about 10% own fewer
SMALL_WARDROBE_SHARE = 0.10
PURCHASE_WINDOW_DAYS = 3 * 365

IMAGE_SUBDIR = "uploads/items"       # inside the Flask static folder
STATIC_IMAGE_DIR = os.path.join(PROJECT_ROOT, "static", *IMAGE_SUBDIR.split("/"))
DATASET_PHOTO_NAME = re.compile(r"^\d+\.jpg$")

# Each profile may own products of these Kaggle genders.
GENDER_PROFILES = {"Men": ("Men", "Unisex"), "Women": ("Women", "Unisex")}

# Price ranges per Kaggle subCategory (whole currency units).
PRICE_RANGES = {
    "Topwear": (150, 1500), "Bottomwear": (250, 2000), "Dress": (400, 3000),
    "Innerwear": (50, 400), "Loungewear and Nightwear": (150, 900),
    "Saree": (500, 4000), "Apparel Set": (400, 2500), "Socks": (30, 150),
    "Shoes": (600, 5000), "Sandal": (300, 2000), "Flip Flops": (100, 600),
    "Watches": (500, 8000), "Bags": (300, 4000), "Belts": (150, 900),
    "Wallets": (150, 1200), "Jewellery": (100, 3000), "Eyewear": (300, 3500),
    "Headwear": (100, 600), "Scarves": (100, 800), "Ties": (100, 600),
}
DEFAULT_PRICE_RANGE = (100, 1500)

LETTER_SIZES = ("XS", "S", "M", "L", "XL", "XXL")
LETTER_WEIGHTS = (5, 20, 30, 25, 15, 5)
WAIST_ARTICLES = {"Jeans", "Trousers"}
FREE_SIZE_SUBCATEGORIES = {"Saree"}
WAIST_SIZES = {"Men": range(28, 41, 2), "Women": range(24, 35, 2)}
SHOE_SIZES = {"Men": range(40, 47), "Women": range(36, 42)}


def load_lookups(cur):
    """Read every reference table once and return {name: id} dictionaries."""
    cur.execute(
        """
        SELECT c.category_id, c.name, p.name
        FROM Category c
        LEFT JOIN Category p ON p.category_id = c.parent_category_id
        """
    )
    categories = {}
    for category_id, name, parent_name in cur.fetchall():
        # Top-level rows are stored as (name, None), subcategories as (parent, name).
        key = (name, None) if parent_name is None else (parent_name, name)
        categories[key] = category_id

    cur.execute("SELECT brand_id, name FROM Brand")
    # Longest names first, so "Puma Kids" would win over "Puma".
    brands = sorted(((name.casefold(), brand_id) for brand_id, name in cur.fetchall()),
                    key=lambda brand: -len(brand[0]))

    def name_map(sql):
        cur.execute(sql)
        return {name: row_id for row_id, name in cur.fetchall()}

    lookups = {
        "categories": categories,
        "brands": brands,
        "seasons": name_map("SELECT season_id, name FROM Season"),
        "colors": name_map("SELECT color_id, name FROM Color"),
        "occasions": name_map("SELECT occasion_id, name FROM Occasion"),
    }
    cur.execute('SELECT user_id, username, created_at FROM "User" ORDER BY user_id')
    lookups["users"] = cur.fetchall()
    return lookups


def check_lookups(lookups):
    missing = []
    if not lookups["users"]:
        missing.append('"User" (run seed/seed_users.py)')
    if not lookups["categories"] or not lookups["seasons"]:
        missing.append("Category / Season (run the reference-data seed)")
    if not lookups["colors"] or not lookups["occasions"]:
        missing.append("Color / Occasion (run seed/03_colors_occasions.py)")
    if missing:
        sys.exit("Cannot seed ClothingItem, these tables are empty: " + "; ".join(missing))
    if not lookups["brands"]:
        print("Warning: Brand is empty, every item will be unbranded.")


def find_brand_id(display_name, brands):
    """Brand whose name is the first word(s) of the product name, or None."""
    lowered = display_name.casefold()
    for brand_name, brand_id in brands:
        if lowered.startswith(brand_name):
            rest = lowered[len(brand_name):]
            if not rest or not rest[0].isalnum():
                return brand_id
    return None


def build_pools(lookups):
    """Products that can be sampled, grouped by gender profile."""
    pools = {profile: [] for profile in GENDER_PROFILES}
    for row in read_styles():
        if not row.is_clothing or row.display_name is None:
            continue
        category_id = (lookups["categories"].get((row.master_category, row.sub_category))
                       or lookups["categories"].get((row.master_category, None)))
        season_id = lookups["seasons"].get(row.season)
        color_id = lookups["colors"].get(row.base_colour)
        occasion_id = lookups["occasions"].get(row.usage)
        if None in (category_id, season_id, color_id, occasion_id):
            continue  # a mandatory foreign key would be missing

        product = {
            "row": row,
            "category_id": category_id,
            "brand_id": find_brand_id(row.display_name, lookups["brands"]),
            "color_id": color_id,
            "season_id": season_id,
            "occasion_id": occasion_id,
        }
        for profile, genders in GENDER_PROFILES.items():
            if row.gender in genders:
                pools[profile].append(product)
    return pools


def generate_size(row, profile):
    if row.master_category == "Footwear":
        return str(random.choice(SHOE_SIZES[profile]))
    if row.master_category == "Apparel":
        if row.sub_category in FREE_SIZE_SUBCATEGORIES:
            return None
        if row.article_type in WAIST_ARTICLES:
            return str(random.choice(WAIST_SIZES[profile]))
        return random.choices(LETTER_SIZES, LETTER_WEIGHTS)[0]
    if row.sub_category == "Belts":
        return random.choice(("S", "M", "L", "XL"))
    return None  # bags, watches, jewellery, ... have no size


def generate_price(row):
    low, high = PRICE_RANGES.get(row.sub_category, DEFAULT_PRICE_RANGE)
    # Shop-like prices such as 349.99
    return Decimal(round(random.randint(low, high), -1)) - Decimal("0.01")


def item_count_for(username):
    if username == STRESS_TEST_USERNAME:
        return STRESS_TEST_ITEMS
    if random.random() < SMALL_WARDROBE_SHARE:
        return random.randint(*SMALL_WARDROBE_ITEMS)
    return random.randint(*TYPICAL_ITEMS)


def image_path_for(row, images_available):
    """Photo path of the product. When seed/images/ exists, products whose
    photo is missing from the dataset get NULL instead of a broken path."""
    if images_available and not row.image_file().exists():
        return None
    return f"{IMAGE_SUBDIR}/{row.image_name}"


def make_rows(user_id, user_created_at, products, profile, today, now):
    images_available = os.path.isdir(DEFAULT_IMAGES_DIR)
    rows = []
    for product in products:
        row = product["row"]
        purchase_date = today - timedelta(days=random.randint(0, PURCHASE_WINDOW_DAYS))
        # The item is added to the app after both the purchase and the sign-up.
        start = max(user_created_at, datetime.combine(purchase_date, time(9), timezone.utc))
        start = min(start, now)
        created_at = start + (now - start) * random.random()
        rows.append((
            user_id, product["category_id"], product["brand_id"], product["color_id"],
            product["season_id"], product["occasion_id"], row.display_name[:100],
            generate_size(row, profile), purchase_date, generate_price(row),
            image_path_for(row, images_available), created_at, created_at,
        ))
    return rows


def copy_images(product_ids):
    """Copy the photos of the sampled products into static/uploads/items/.

    Dataset photos (named <product id>.jpg) left over from an earlier run are
    removed. Photos uploaded through the app have random names and are kept.
    """
    if not os.path.isdir(DEFAULT_IMAGES_DIR):
        print(f"No {DEFAULT_IMAGES_DIR} folder: photos were not copied "
              "(the pages show a placeholder instead).")
        return
    os.makedirs(STATIC_IMAGE_DIR, exist_ok=True)
    wanted = {f"{product_id}.jpg" for product_id in product_ids}
    removed = 0
    for name in os.listdir(STATIC_IMAGE_DIR):
        if name not in wanted and DATASET_PHOTO_NAME.match(name):
            os.remove(os.path.join(STATIC_IMAGE_DIR, name))
            removed += 1
    if removed:
        print(f"Removed {removed} dataset photos that are no longer used.")
    copied = missing = 0
    for product_id in sorted(product_ids):
        source = os.path.join(DEFAULT_IMAGES_DIR, f"{product_id}.jpg")
        target = os.path.join(STATIC_IMAGE_DIR, f"{product_id}.jpg")
        if os.path.exists(target):
            continue
        if os.path.exists(source):
            shutil.copyfile(source, target)
            copied += 1
        else:
            missing += 1
    print(f"Copied {copied} photos to static/{IMAGE_SUBDIR}/ ({missing} not in the dataset).")


def main():
    random.seed(SEED)
    today = date.today()
    now = datetime.now(timezone.utc)

    with get_db_connection() as conn, conn.cursor() as cur:
        lookups = load_lookups(cur)
        check_lookups(lookups)
        pools = build_pools(lookups)
        for profile, pool in pools.items():
            if not pool:
                sys.exit(f"No usable {profile} products in styles.csv.")

        cur.execute("TRUNCATE ClothingItem RESTART IDENTITY CASCADE")

        inserted = owners = failed_users = 0
        used_products = set()
        for user_id, username, user_created_at in lookups["users"]:
            profile = random.choice(tuple(GENDER_PROFILES))
            pool = pools[profile]
            products = random.sample(pool, min(item_count_for(username), len(pool)))
            if not products:
                continue
            rows = make_rows(user_id, user_created_at, products, profile, today, now)

            cur.execute("SAVEPOINT user_items")
            try:
                execute_values(
                    cur,
                    """
                    INSERT INTO ClothingItem (user_id, category_id, brand_id, color_id,
                                              season_id, occasion_id, name, size,
                                              purchase_date, price, image_path,
                                              created_at, updated_at)
                    VALUES %s
                    """,
                    rows,
                    page_size=500,
                )
            except psycopg2.Error as error:
                cur.execute("ROLLBACK TO SAVEPOINT user_items")
                failed_users += 1
                print(f"Skipped the items of {username}: {error.pgerror or error}")
                continue
            cur.execute("RELEASE SAVEPOINT user_items")
            inserted += len(rows)
            owners += 1
            used_products.update(product["row"].product_id for product in products)

    print(f"Inserted {inserted} clothing items for {owners} users "
          f"({failed_users} users skipped because of errors).")
    copy_images(used_products)


if __name__ == "__main__":
    main()
