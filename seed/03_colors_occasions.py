"""Seed the Color and Occasion tables from the Kaggle styles.csv file.

Responsible: Hasan Basri Ayvat
Needs: schema/03_color_occasion.sql, and seed/styles.csv (see seed/kaggle_styles.py).

* Color    <- distinct ``baseColour`` values of clothing products; the hex
              codes below were assigned by hand (Milestone 2, Section 7).
* Occasion <- distinct ``usage`` values (Casual, Formal, Sports, ...).

The script is safe to re-run: existing names are kept (ON CONFLICT DO NOTHING).

Run from the project folder:
    python seed/03_colors_occasions.py
"""

import os
import sys

from dotenv import load_dotenv

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PROJECT_ROOT)
load_dotenv(os.path.join(PROJECT_ROOT, ".env"))

from db import get_db_connection  # noqa: E402
from seed.kaggle_styles import read_styles, value_counts  # noqa: E402

# Hand-picked '#RRGGBB' code for every baseColour of the dataset.
# "Multi" (multi-coloured) has no single color, so it gets a neutral grey.
COLOR_HEX = {
    "Beige": "#F5F5DC",
    "Black": "#000000",
    "Blue": "#1F5FBF",
    "Bronze": "#CD7F32",
    "Brown": "#7B4A1E",
    "Burgundy": "#800020",
    "Charcoal": "#36454F",
    "Coffee Brown": "#6F4E37",
    "Copper": "#B87333",
    "Cream": "#FFFDD0",
    "Fluorescent Green": "#39FF14",
    "Gold": "#D4AF37",
    "Green": "#228B22",
    "Grey": "#808080",
    "Grey Melange": "#A3A3A3",
    "Khaki": "#C3B091",
    "Lavender": "#B57EDC",
    "Lime Green": "#32CD32",
    "Magenta": "#FF00FF",
    "Maroon": "#800000",
    "Mauve": "#E0B0FF",
    "Metallic": "#AAA9AD",
    "Multi": "#9E9E9E",
    "Mushroom Brown": "#A0896B",
    "Mustard": "#E1AD01",
    "Navy Blue": "#000080",
    "Nude": "#E3BC9A",
    "Off White": "#FAF9F6",
    "Olive": "#808000",
    "Orange": "#FF8C00",
    "Peach": "#FFE5B4",
    "Pink": "#FFC0CB",
    "Purple": "#800080",
    "Red": "#D32F2F",
    "Rose": "#FF007F",
    "Rust": "#B7410E",
    "Sea Green": "#2E8B57",
    "Silver": "#C0C0C0",
    "Skin": "#F1C27D",
    "Steel": "#71797E",
    "Tan": "#D2B48C",
    "Taupe": "#8B8589",
    "Teal": "#008080",
    "Turquoise Blue": "#30D5C8",
    "White": "#FFFFFF",
    "Yellow": "#FFEB3B",
}


def main():
    rows = [row for row in read_styles() if row.is_clothing]
    colour_counts = value_counts(rows, "base_colour")
    usage_counts = value_counts(rows, "usage")

    colors = sorted(name for name in colour_counts if name in COLOR_HEX)
    unknown = sorted(name for name in colour_counts if name not in COLOR_HEX)
    if unknown:
        print("Skipped colors without a hex code: " + ", ".join(unknown))
    occasions = sorted(usage_counts)

    with get_db_connection() as conn, conn.cursor() as cur:
        cur.executemany(
            """
            INSERT INTO Color (name, hex_code)
            VALUES (%s, %s)
            ON CONFLICT (name) DO NOTHING
            """,
            [(name, COLOR_HEX[name]) for name in colors],
        )
        cur.executemany(
            """
            INSERT INTO Occasion (name)
            VALUES (%s)
            ON CONFLICT (name) DO NOTHING
            """,
            [(name,) for name in occasions],
        )
        cur.execute("SELECT (SELECT COUNT(*) FROM Color), (SELECT COUNT(*) FROM Occasion)")
        color_total, occasion_total = cur.fetchone()

    print(f"Color table: {color_total} rows. Occasion table: {occasion_total} rows "
          f"({', '.join(occasions)}).")


if __name__ == "__main__":
    main()
