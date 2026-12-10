import csv
import runpy
import tempfile
import unittest
from pathlib import Path

from seed.kaggle_styles import COLUMNS, normalize_season
from seed.load_reference_data import (
    CURATED_BRANDS,
    extract_brand,
    load_reference_data,
)
from seed.kaggle_loader import load_styles

CLOTHING_SEED = runpy.run_path(
    str(Path(__file__).resolve().parent / "seed" / "04_clothing_items.py")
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
            {
                ("Apparel", None),
                ("Apparel", "Topwear"),
                ("Footwear", None),
                ("Footwear", "Shoes"),
            },
        )
        self.assertEqual(brands, ["Nike"])
        self.assertEqual(skipped, 0)

    def test_loader_skips_bad_and_incomplete_rows_and_normalizes_fall(self):
        rows = [
            [1, "Men", "Apparel", "Topwear", "Shirt", "Blue", "Fall",
             2012, "Casual", "Nike Men Blue Shirt"],
            [2, "Men", "Apparel", "Topwear", "Shirt", "Black", "",
             2012, "Casual", "Nike Men Black Shirt"],
            [3, "Men", "Apparel", "Topwear", "Shirt", "Black", "Winter",
             2012, "", "Nike Men Black Shirt"],
            [4, "Men", "Apparel", "Topwear", "Shirt", "", "Winter",
             2012, "Casual", "Nike Men Black Shirt"],
            [5, "Women", "Personal Care", "Fragrance", "Perfume", "Red",
             "Summer", 2012, "Casual", "Other Women Perfume"],
        ]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "styles.csv"
            write_styles_csv(path, rows[:4])
            with path.open("a", encoding="utf-8", newline="") as output:
                output.write('"malformed,row\n')
                csv.writer(output).writerow(rows[4])

            frame = load_styles(path)

        self.assertEqual(len(frame), 1)
        self.assertEqual(frame.iloc[0]["season"], "Autumn")
        self.assertEqual(frame.iloc[0]["masterCategory"], "Apparel")

    def test_reference_seed_only_matches_curated_brands(self):
        rows = [
            [index, "Men", "Apparel", "Topwear", "Shirt", "Blue", "Summer",
             2012, "Casual", f"{brand} Men Shirt"]
            for index, brand in enumerate(CURATED_BRANDS, start=1)
        ]
        rows.append(
            [
                1000, "Men", "Apparel", "Topwear", "Shirt", "Blue", "Summer",
                2012, "Casual", "Unlisted Label Men Shirt",
            ]
        )
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "styles.csv"
            write_styles_csv(path, rows)

            _, brands, _ = load_reference_data(path)

        self.assertEqual(set(brands), set(CURATED_BRANDS))

    def test_clothing_seed_omits_image_path_when_dataset_images_are_missing(self):
        image_path_for = CLOTHING_SEED["image_path_for"]

        class DatasetRow:
            image_name = "123.jpg"

            def image_file(self):
                return Path("missing-dataset-image.jpg")

        self.assertIsNone(image_path_for(DatasetRow(), images_available=False))
        self.assertIsNone(image_path_for(DatasetRow(), images_available=True))


if __name__ == "__main__":
    unittest.main()
