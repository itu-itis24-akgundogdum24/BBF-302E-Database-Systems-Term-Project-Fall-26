import tempfile
import unittest
from pathlib import Path

from seed.load_reference_data import (
    extract_brand,
    load_reference_data,
    normalize_season,
)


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
        csv_content = (
            "masterCategory,subCategory,season,productDisplayName\n"
            "Apparel,Topwear,Fall,Nike Men Blue Shirt\n"
            "Footwear,Shoes,Winter,Nike Men Running Shoe\n"
            "Personal Care,Fragrance,Summer,Brand Women Perfume\n"
        )
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "styles.csv"
            path.write_text(csv_content, encoding="utf-8")

            categories, brands, skipped = load_reference_data(path)

        self.assertEqual(
            categories,
            {("Apparel", "Topwear"), ("Footwear", "Shoes")},
        )
        self.assertEqual(brands, ["Nike"])
        self.assertEqual(skipped, 0)

    def test_brand_seed_is_limited_to_the_planned_eighty_brands(self):
        rows = "".join(
            f"Apparel,Topwear,Summer,Brand{index:02} Men Shirt\n"
            for index in range(81)
        )
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "styles.csv"
            path.write_text(
                "masterCategory,subCategory,season,productDisplayName\n" + rows,
                encoding="utf-8",
            )

            _, brands, _ = load_reference_data(path)

        self.assertEqual(len(brands), 80)


if __name__ == "__main__":
    unittest.main()
