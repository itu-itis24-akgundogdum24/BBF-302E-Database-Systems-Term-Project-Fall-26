import csv
import tempfile
import unittest
from pathlib import Path

from seed.kaggle_styles import COLUMNS
from seed.load_reference_data import (
    extract_brand,
    load_reference_data,
    normalize_season,
)


def write_styles_csv(path, rows):
    with path.open("w", encoding="utf-8", newline="") as output:
        writer = csv.writer(output)
        writer.writerow(COLUMNS)
        writer.writerows(rows)


class ReferenceDataSeedTests(unittest.TestCase):
    def test_extract_brand_uses_prefix_before_gender_marker(self):
        self.assertEqual(
            extract_brand("Peter England Men Party Blue Slim Fit Shirt"),
            "Peter England",
        )
        self.assertEqual(
            extract_brand("Inkfruit Mens Chain Reaction T-shirt"), "Inkfruit"
        )
        self.assertEqual(extract_brand("Fabindia Women's Blue Dress"), "Fabindia")
        self.assertIsNone(extract_brand("Printed Floral Top"))
        self.assertEqual(normalize_season("Fall"), "Autumn")

    def test_load_reference_data_filters_categories_and_normalizes_seasons(self):
        rows = [
            [
                1, "Men", "Apparel", "Topwear", "Shirt", "Blue", "Fall",
                2012, "Casual", "Nike Men Blue Shirt",
            ],
            [
                2, "Men", "Footwear", "Shoes", "Shoe", "Black", "Winter",
                2012, "Casual", "Nike Men Running Shoe",
            ],
            [
                3, "Women", "Personal Care", "Fragrance", "Perfume", "Red",
                "Summer", 2012, "Casual", "Brand Women Perfume",
            ],
        ]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "styles.csv"
            write_styles_csv(path, rows)

            categories, brands, skipped = load_reference_data(path)

        self.assertEqual(
            categories,
            {("Apparel", "Topwear"), ("Footwear", "Shoes")},
        )
        self.assertEqual(brands, ["Nike"])
        self.assertEqual(skipped, 0)

    def test_brand_seed_is_limited_to_the_planned_eighty_brands(self):
        rows = [
            [
                index,
                "Men",
                "Apparel",
                "Topwear",
                "Shirt",
                "Blue",
                "Summer",
                2012,
                "Casual",
                f"Brand{index:02} Men Shirt",
            ]
            for index in range(81)
        ]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "styles.csv"
            write_styles_csv(path, rows)

            _, brands, _ = load_reference_data(path)

        self.assertEqual(len(brands), 80)


if __name__ == "__main__":
    unittest.main()
