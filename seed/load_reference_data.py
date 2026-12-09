import argparse
import logging
import re
import sys
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))
load_dotenv(PROJECT_ROOT / ".env")

from db import get_db_connection
from seed.kaggle_loader import load_styles  # noqa: E402

LOGGER = logging.getLogger(__name__)
GENDER_MARKERS = re.compile(
    r"\b(?:men'?s?|women'?s?|male|female|boys?|girls?|kids?|unisex)\b",
    re.IGNORECASE,
)
DEFAULT_STYLES_CSV = PROJECT_ROOT / "seed" / "styles.csv"
CURATED_BRANDS = (
    "Nike", "Puma", "ADIDAS", "United Colors of Benetton", "Catwalk",
    "Fastrack", "Gini and Jony", "Wrangler", "Lino Perros", "Baggit",
    "Fabindia", "Myntra", "Fila", "French Connection", "Jealous 21", "Arrow",
    "Lotto", "Lee", "Murcia", "W", "Flying Machine", "Wildcraft", "Mark Taylor",
    "Basics", "Rocia", "Scullers", "Locomotive", "Peter England", "Femella",
    "Fossil", "Indigo Nation", "Proline", "Doodle", "U.S. Polo Assn.",
    "Mother Earth", "Red Tape", "Reid & Taylor", "Lucera", "Spykar", "Reebok",
    "Q&Q", "Tantra", "Chromozome", "Timberland", "John Miller", "Vishudh",
    "Aurelia", "Numero Uno", "Highlander", "Carlton London", "Levis", "Hanes",
    "Probase", "Aneri", "Playboy", "Maxima", "Vans", "Kiara", "Titan",
    "Converse", "Clarks", "Franco Leone", "John Players", "Park Avenue",
    "Classic Polo", "UCB", "Skechers", "Disney", "Elle", "HM",
    "ADIDAS Originals", "Enroute", "Lee Cooper", "SDL by Sweet Dreams", "Facit",
    "Shree", "Timex", "Inkfruit", "s.Oliver", "Diva",
)
_CURATED_BRANDS_BY_CASEFOLD = {
    brand.casefold(): brand for brand in CURATED_BRANDS
}


def extract_brand(product_display_name):
    """Extract the title prefix before the first gender marker, if present."""
    if not isinstance(product_display_name, str) or not product_display_name:
        return None

    match = GENDER_MARKERS.search(product_display_name)
    if not match:
        return None

    brand = product_display_name[: match.start()].strip(" \t-_,")
    return brand or None


def load_reference_data(styles_csv):
    category_pairs = set()
    brands = {}
    skipped_brand_titles = 0

    frame = load_styles(styles_csv)
    for row in frame.itertuples(index=False):
        master_category = getattr(row, "masterCategory")
        sub_category = getattr(row, "subCategory")
        category_pairs.add((master_category, None))
        if isinstance(sub_category, str) and sub_category:
            category_pairs.add((master_category, sub_category))

        extracted = extract_brand(getattr(row, "productDisplayName"))
        brand = _CURATED_BRANDS_BY_CASEFOLD.get(extracted.casefold()) if extracted else None
        if brand:
            brands[brand] = brands.get(brand, 0) + 1
        elif isinstance(getattr(row, "productDisplayName"), str):
            skipped_brand_titles += 1

    return (
        category_pairs,
        sorted(brands, key=str.casefold),
        skipped_brand_titles,
    )


def seed_reference_data(styles_csv=DEFAULT_STYLES_CSV):
    category_pairs, brands, skipped_brand_titles = load_reference_data(styles_csv)
    master_categories = sorted({parent for parent, _ in category_pairs})
    inserted = {"Category": 0, "Brand": 0, "Season": 0}

    with get_db_connection() as connection:
        with connection.cursor() as cursor:
            for parent in master_categories:
                cursor.execute(
                    """
                    INSERT INTO category (name)
                    VALUES (%s)
                    ON CONFLICT DO NOTHING
                    RETURNING category_id
                    """,
                    (parent,),
                )
                inserted["Category"] += cursor.fetchone() is not None

            for parent, child in sorted(
                (pair for pair in category_pairs if pair[1] is not None)
            ):
                cursor.execute(
                    """
                    INSERT INTO category (name, parent_category_id)
                    SELECT %s, parent.category_id
                    FROM category AS parent
                    WHERE parent.name = %s AND parent.parent_category_id IS NULL
                    ON CONFLICT DO NOTHING
                    RETURNING category_id
                    """,
                    (child, parent),
                )
                inserted["Category"] += cursor.fetchone() is not None

            for brand in brands:
                cursor.execute(
                    """
                    INSERT INTO brand (name)
                    VALUES (%s)
                    ON CONFLICT DO NOTHING
                    RETURNING brand_id
                    """,
                    (brand,),
                )
                inserted["Brand"] += cursor.fetchone() is not None

            for season in ("Spring", "Summer", "Autumn", "Winter"):
                cursor.execute(
                    """
                    INSERT INTO season (name)
                    VALUES (%s)
                    ON CONFLICT DO NOTHING
                    RETURNING season_id
                    """,
                    (season,),
                )
                inserted["Season"] += cursor.fetchone() is not None

    LOGGER.info(
        "Inserted Category=%d, Brand=%d, Season=%d; skipped %d titles without "
        "a curated brand match.",
        inserted["Category"],
        inserted["Brand"],
        inserted["Season"],
        skipped_brand_titles,
    )
    return inserted


def main():
    parser = argparse.ArgumentParser(
        description="Load Category, Brand, and Season reference data from styles.csv."
    )
    parser.add_argument(
        "styles_csv",
        nargs="?",
        type=Path,
        default=DEFAULT_STYLES_CSV,
        help="Path to Kaggle styles.csv (defaults to seed/styles.csv)",
    )
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    if not args.styles_csv.is_file():
        parser.error("styles_csv must point to an existing file")
    seed_reference_data(args.styles_csv)


if __name__ == "__main__":
    main()
