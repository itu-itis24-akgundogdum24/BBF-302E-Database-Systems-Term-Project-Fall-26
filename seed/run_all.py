"""Run available seed modules in foreign-key order and report table totals."""

import subprocess
import sys
from pathlib import Path

from dotenv import load_dotenv
from psycopg2 import sql

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))
load_dotenv(PROJECT_ROOT / ".env")

from db import get_db_connection  # noqa: E402

SEED_SCRIPTS = (
    "seed_users.py",             # Role -> User
    "load_reference_data.py",    # Category, Brand, Season
    "03_colors_occasions.py",    # Color, Occasion
    "04_clothing_items.py",      # ClothingItem
    "05_outfits.py",             # Outfit, OutfitItem
    "06_plan_wearlog.py",        # OutfitPlan, WearLog
)

# (display name, PostgreSQL relation name, SQL identifier)
TABLES = (
    ("Role", "role", "role"),
    ('"User"', '"User"', "User"),
    ("Permission", "permission", "permission"),
    ("RolePermission", "rolepermission", "rolepermission"),
    ("RoleAssignment", "roleassignment", "roleassignment"),
    ("Category", "category", "category"),
    ("Brand", "brand", "brand"),
    ("Season", "season", "season"),
    ("Color", "color", "color"),
    ("Occasion", "occasion", "occasion"),
    ("ClothingItem", "clothingitem", "clothingitem"),
    ("Outfit", "outfit", "outfit"),
    ("OutfitItem", "outfititem", "outfititem"),
    ("OutfitPlan", "outfitplan", "outfitplan"),
    ("WearLog", "wearlog", "wearlog"),
)


def table_counts():
    counts = {}
    with get_db_connection() as connection, connection.cursor() as cursor:
        for label, relation, identifier in TABLES:
            cursor.execute("SELECT to_regclass(%s)", (relation,))
            if cursor.fetchone()[0] is None:
                counts[label] = None
                continue
            query = sql.SQL("SELECT COUNT(*) FROM {}").format(
                sql.Identifier(identifier)
            )
            cursor.execute(query)
            counts[label] = cursor.fetchone()[0]
    return counts


def main():
    before = table_counts()

    for script_name in SEED_SCRIPTS:
        script_path = Path(__file__).resolve().parent / script_name
        if not script_path.is_file():
            print(f"Skipped {script_name}: module is not present in this branch.")
            continue

        print(f"\nRunning {script_name} ...", flush=True)
        result = subprocess.run(
            [sys.executable, str(script_path)],
            cwd=PROJECT_ROOT,
            check=False,
        )
        if result.returncode:
            raise SystemExit(f"Stopped: {script_name} failed ({result.returncode}).")

    after = table_counts()
    print("\nSeed table row counts:")
    for label, _, _ in TABLES:
        current = after[label]
        if current is None:
            print(f"  {label}: table is not installed")
        elif before[label] is None:
            print(f"  {label}: {current} rows (was not installed before this run)")
        else:
            delta = current - before[label]
            print(f"  {label}: {current} rows (net change {delta:+d})")
    print("\nAvailable seed scripts finished.")


if __name__ == "__main__":
    main()
