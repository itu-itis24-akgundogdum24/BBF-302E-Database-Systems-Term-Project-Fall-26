import argparse
import csv
import logging
import re
import sys
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))
load_dotenv(PROJECT_ROOT / ".env")

from db import get_db_connection

LOGGER = logging.getLogger(__name__)
ALLOWED_MASTER_CATEGORIES = {"Apparel", "Footwear", "Accessories"}
SEASONS = ("Autumn", "Spring", "Summer", "Winter")
SEASON_ALIASES = {"fall": "Autumn"}
MAX_SEEDED_BRANDS = 80
GENDER_MARKERS = re.compile(
    r"\b(?:men'?s?|women'?s?|male|female|boys?|girls?|kids?|unisex)\b",
    re.IGNORECASE,
)
DEFAULT_STYLES_CSV = PROJECT_ROOT / "seed" / "styles.csv"


def extract_brand(product_display_name):
    """Extract the title prefix before the first gender marker, if present."""
    if not product_display_name:
        return None

    match = GENDER_MARKERS.search(product_display_name)
    if not match:
        return None

    brand = product_display_name[: match.start()].strip(" \t-_,")
    return brand or None


def normalize_season(season):
    season = season.strip()
    return SEASON_ALIASES.get(season.casefold(), season.title())


def load_reference_data(styles_csv):
    category_pairs = set()
    brands = {}
    source_seasons = set()
    skipped_brand_titles = 0

    with Path(styles_csv).open("r", encoding="utf-8-sig", newline="") as source:
        reader = csv.DictReader(source)
        required_columns = {
            "masterCategory",
            "subCategory",
            "season",
            "productDisplayName",
        }
        missing_columns = required_columns.difference(reader.fieldnames or ())
        if missing_columns:
            raise ValueError(
                "styles.csv is missing required columns: "
                + ", ".join(sorted(missing_columns))
            )

        for row in reader:
            master_category = (row["masterCategory"] or "").strip()
            sub_category = (row["subCategory"] or "").strip()
            if master_category in ALLOWED_MASTER_CATEGORIES:
                category_pairs.add((master_category, sub_category or None))

                brand = extract_brand(row["productDisplayName"])
                if brand:
                    key = brand.casefold()
                    if key not in brands:
                        brands[key] = [brand, 0]
                    brands[key][1] += 1
                elif row["productDisplayName"]:
                    skipped_brand_titles += 1

            season = (row["season"] or "").strip()
            if season:
                source_seasons.add(normalize_season(season))

    unknown_seasons = source_seasons.difference(SEASONS)
    if unknown_seasons:
        LOGGER.warning(
            "Ignoring unrecognized seasons: %s", ", ".join(sorted(unknown_seasons))
        )

    most_common_brands = sorted(
        brands.values(), key=lambda candidate: (-candidate[1], candidate[0].casefold())
    )[:MAX_SEEDED_BRANDS]
    return (
        category_pairs,
        [name for name, _ in most_common_brands],
        skipped_brand_titles,
    )


def seed_reference_data(styles_csv=DEFAULT_STYLES_CSV):
    category_pairs, brands, skipped_brand_titles = load_reference_data(styles_csv)

    with get_db_connection() as connection:
        with connection.cursor() as cursor:
            cursor.executemany(
                """
                INSERT INTO category (name)
                VALUES (%s)
                ON CONFLICT DO NOTHING
                """,
                [(parent,) for parent in sorted({parent for parent, _ in category_pairs})],
            )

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
                    """,
                    (child, parent),
                )

            cursor.executemany(
                """
                INSERT INTO brand (name)
                VALUES (%s)
                ON CONFLICT DO NOTHING
                """,
                [(brand,) for brand in sorted(brands, key=str.casefold)],
            )
            cursor.executemany(
                """
                INSERT INTO season (name)
                VALUES (%s)
                ON CONFLICT DO NOTHING
                """,
                [(season,) for season in SEASONS],
            )

    LOGGER.info(
        "Seeded %d category pairs and %d brands; skipped %d brand titles without "
        "a gender marker. Seasons: %s",
        len(category_pairs),
        len(brands),
        skipped_brand_titles,
        ", ".join(SEASONS),
    )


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
