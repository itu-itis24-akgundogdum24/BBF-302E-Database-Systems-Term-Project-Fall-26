"""Create the whole DataBee schema with one command (and optionally seed it).

Responsible: Mehmet Ali Türkoğlu (shared infrastructure)

Runs the files in schema/ in foreign-key order through db.get_db_connection(),
so psql does not have to be on the PATH. All schema files run in ONE
transaction: PostgreSQL DDL is transactional, so if any file fails, nothing
is created and the database stays as it was.

Usage (from the project folder, after DATABASE_URL is set in .env):
    python scripts/setup_db.py                  create the tables in an empty database
    python scripts/setup_db.py --reset          drop every DataBee table first (destructive)
    python scripts/setup_db.py --reset --seed   ... and then run seed/run_all.py

--seed checks the Kaggle files first and stops before touching the
database if one is missing.
"""

import argparse
import subprocess
import sys
from pathlib import Path

import psycopg2
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))
load_dotenv(PROJECT_ROOT / ".env")

from db import get_db_connection  # noqa: E402

SCHEMA_DIR = PROJECT_ROOT / "schema"
RESET_FILE = "00_drop_all.sql"
SCHEMA_FILES = (
    "01_role_user.sql",                # Role, "User"
    "02_category.sql",                 # Category
    "02_category_cycle_trigger.sql",   # Category cycle trigger
    "02_brand.sql",                    # Brand
    "02_season.sql",                   # Season
    "03_color_occasion.sql",           # Color, Occasion
    "04_clothing_item.sql",            # ClothingItem
    "05_outfit.sql",                   # Outfit, OutfitItem, empty-outfit trigger
    "06_plan_wearlog.sql",             # OutfitPlan, WearLog
    "07_role_permissions.sql",         # Permission, RolePermission, RoleAssignment
    "08_wearlog_rules.sql",            # date CHECKs and purchase-date trigger
)
SEED_FILES = (
    PROJECT_ROOT / "seed" / "styles.csv",      # Kaggle Fashion Product Images (Small)
    PROJECT_ROOT / "seed" / "customers.csv",   # Kaggle H&M customers.csv
)


def missing_seed_files():
    return [path for path in SEED_FILES if not path.is_file()]


def apply_schema(reset):
    files = ([RESET_FILE] if reset else []) + list(SCHEMA_FILES)
    with get_db_connection() as connection:
        with connection.cursor() as cursor:
            for name in files:
                print(f"  {name}")
                cursor.execute((SCHEMA_DIR / name).read_text(encoding="utf-8"))
            cursor.execute(
                "SELECT count(*) FROM information_schema.tables "
                "WHERE table_schema = 'public' AND table_type = 'BASE TABLE'"
            )
            return cursor.fetchone()[0]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--reset", action="store_true",
                        help="drop all DataBee tables first (deletes all data)")
    parser.add_argument("--seed", action="store_true",
                        help="run seed/run_all.py after the schema is created")
    args = parser.parse_args()

    if args.seed and missing_seed_files():
        for path in missing_seed_files():
            print(f"Missing {path.relative_to(PROJECT_ROOT)} (see README, 'Database setup').")
        sys.exit("Nothing was changed.")

    print("Applying schema files in one transaction:")
    try:
        table_count = apply_schema(args.reset)
    except psycopg2.Error as error:
        print(f"\nSchema setup failed and was rolled back:\n{error}")
        if not args.reset and isinstance(error, psycopg2.errors.DuplicateTable):
            print("The tables already exist. Use --reset to recreate them.")
        sys.exit(1)
    print(f"Schema ready: {table_count} tables.")

    if args.seed:
        # Flush first: when the output goes to a file or a pipe, Python
        # buffers it, and the seed script's lines would appear before ours.
        print("\nLoading sample data (seed/run_all.py):", flush=True)
        result = subprocess.run([sys.executable, str(PROJECT_ROOT / "seed" / "run_all.py")],
                                cwd=PROJECT_ROOT, check=False)
        sys.exit(result.returncode)


if __name__ == "__main__":
    main()
