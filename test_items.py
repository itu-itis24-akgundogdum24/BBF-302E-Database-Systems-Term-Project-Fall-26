"""Tests for the wardrobe pages, the color palette page and the Kaggle helper.

Responsible: Hasan Basri Ayvat. The repositories are mocked, so no database
is needed:  python -m unittest -v test_items
"""

import io
import os
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

from psycopg2 import errors as pg_errors

from app import create_app
from seed.kaggle_styles import normalize_season, read_styles

OPTIONS = {
    "category_id": [{"id": 5, "label": "Apparel / Topwear", "is_parent": False}],
    "brand_id": [{"id": 7, "label": "Nike"}],
    "color_id": [{"id": 2, "label": "Black", "hex_code": "#000000"}],
    "season_id": [{"id": 3, "label": "Summer"}],
    "occasion_id": [{"id": 1, "label": "Casual"}],
}
VALID_FORM = {
    "name": "  Black   T-shirt ", "category_id": "5", "brand_id": "", "color_id": "2",
    "season_id": "3", "occasion_id": "1", "size": "M",
    "purchase_date": "2026-01-10", "price": "199,90",
}
REGISTERED = ["manage_own_wardrobe"]
MODERATOR = REGISTERED + ["moderate_outfits", "manage_reference_data"]
ADMIN = MODERATOR + ["delete_reference_data", "manage_users", "assign_roles",
                     "view_statistics"]
PERMISSIONS = {"Registered User": REGISTERED, "Content Moderator": MODERATOR, "Admin": ADMIN}
PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


def make_item(**overrides):
    item = {
        "item_id": 10, "user_id": 3, "name": "Black T-shirt", "size": "M",
        "purchase_date": date(2026, 1, 10), "price": Decimal("199.90"),
        "image_path": None,
        "created_at": datetime(2026, 2, 1, tzinfo=timezone.utc),
        "updated_at": datetime(2026, 2, 1, tzinfo=timezone.utc),
        "category_id": 5, "brand_id": None, "color_id": 2, "season_id": 3, "occasion_id": 1,
        "category": "Apparel / Topwear", "brand": None, "color": "Black",
        "hex_code": "#000000", "season": "Summer", "occasion": "Casual",
    }
    item.update(overrides)
    return item


class PagesTestCase(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, {"DATABASE_URL": ""})
        env.start()
        self.addCleanup(env.stop)

        self.app = create_app()
        self.app.config.update(TESTING=True, SECRET_KEY="test-secret")
        static_dir = tempfile.TemporaryDirectory()
        self.addCleanup(static_dir.cleanup)
        self.app.static_folder = static_dir.name
        self.client = self.app.test_client()

        user_patch = patch("routes.auth.user_repo.get_session_user", return_value=None)
        self.get_session_user = user_patch.start()
        self.addCleanup(user_patch.stop)

    def login(self, user_id=3, role="Registered User", permissions=None):
        self.get_session_user.return_value = {
            "user_id": user_id, "username": "tester", "role_name": role, "is_active": True,
            "permissions": PERMISSIONS[role] if permissions is None else permissions,
        }
        with self.client.session_transaction() as session:
            session["user_id"] = user_id
            session["role"] = role


@patch("routes.items.item_repo.list_reference_options", return_value=OPTIONS)
class WardrobePageTests(PagesTestCase):
    def test_pages_require_login(self, _options):
        response = self.client.get("/items")
        # The login page exists now (routes/auth.py): redirect there.
        self.assertEqual(response.status_code, 302)
        self.assertIn("/login?next=/items", response.headers["Location"])

    @patch("routes.items.item_repo.search_items")
    def test_wardrobe_passes_filters_to_q02(self, search_items, _options):
        search_items.return_value = ([make_item()], 30, Decimal("4500.00"))
        self.login()

        response = self.client.get("/items?color_id=2&name=shirt&sort=price_desc&page=2")

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Black T-shirt", response.data)
        self.assertIn(b"Page 2 of 2", response.data)
        search_items.assert_called_once_with(
            3,
            {"category_id": None, "brand_id": None, "color_id": 2, "season_id": None,
             "occasion_id": None, "name": "shirt"},
            sort="price_desc", page=2,
        )

    @patch("routes.items.item_repo.search_items", return_value=([], 0, None))
    def test_unknown_sort_falls_back_to_name(self, search_items, _options):
        self.login()
        self.client.get("/items?sort=1;DROP TABLE x")
        self.assertEqual(search_items.call_args.kwargs["sort"], "name")

    @patch("routes.items.item_repo.search_items", return_value=([], 0, None))
    def test_huge_page_number_is_capped(self, search_items, _options):
        self.login()
        response = self.client.get("/items?page=100000000000000000000")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(search_items.call_args.kwargs["page"], 100_000)

    @patch("routes.items.item_repo.search_items")
    def test_paging_links_only_keep_known_filters(self, search_items, _options):
        search_items.return_value = ([make_item()], 50, Decimal("1.00"))
        self.login()

        response = self.client.get("/items?color_id=2&_external=1&evil=x")

        html = response.get_data(as_text=True)
        self.assertIn('href="/items?page=2&amp;color_id=2"', html)
        self.assertNotIn("http://localhost", html)
        self.assertNotIn("evil", html)

    @patch("routes.items.item_repo.create_item")
    def test_create_rejects_nan_and_infinite_prices(self, create_item, _options):
        self.login()
        for price in ("NaN", "Infinity", "abc"):
            response = self.client.post("/items/new", data=dict(VALID_FORM, price=price))
            self.assertEqual(response.status_code, 422, price)
            self.assertIn(b"Enter a number", response.data)
        create_item.assert_not_called()

    @patch("routes.items.item_repo.create_item", return_value=42)
    def test_create_item_with_photo(self, create_item, _options):
        self.login()
        form = dict(VALID_FORM, photo=(io.BytesIO(PNG_BYTES), "shirt.PNG"))

        response = self.client.post("/items/new", data=form,
                                    content_type="multipart/form-data")

        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.headers["Location"].endswith("/items/42"))
        user_id, data = create_item.call_args.args
        self.assertEqual(user_id, 3)
        self.assertEqual(data["name"], "Black T-shirt")
        self.assertEqual(data["price"], Decimal("199.90"))
        self.assertIsNone(data["brand_id"])
        self.assertTrue(data["image_path"].startswith("uploads/items/"))
        self.assertTrue(data["image_path"].endswith(".png"))
        self.assertTrue((Path(self.app.static_folder) / data["image_path"]).exists())

    @patch("routes.items.item_repo.create_item")
    def test_create_rejects_future_date_and_bad_values(self, create_item, _options):
        self.login()
        tomorrow = (date.today() + timedelta(days=1)).isoformat()
        form = dict(VALID_FORM, purchase_date=tomorrow, price="-3", color_id="99")

        response = self.client.post("/items/new", data=form)

        self.assertEqual(response.status_code, 422)
        self.assertIn(b"Purchase date cannot be in the future.", response.data)
        self.assertIn(b"Price cannot be negative.", response.data)
        self.assertIn(b"Choose a valid color.", response.data)
        create_item.assert_not_called()

    @patch("routes.items.item_repo.create_item")
    def test_create_rejects_file_that_is_not_an_image(self, create_item, _options):
        self.login()
        form = dict(VALID_FORM, photo=(io.BytesIO(b"<?php echo 1; ?>"), "photo.jpg"))

        response = self.client.post("/items/new", data=form,
                                    content_type="multipart/form-data")

        self.assertEqual(response.status_code, 422)
        self.assertIn(b"not a valid JPG, PNG or WEBP image", response.data)
        create_item.assert_not_called()

    @patch("routes.items.item_repo.update_item")
    @patch("routes.items.item_repo.get_item", return_value=make_item(user_id=99))
    def test_other_users_item_is_forbidden(self, _get_item, update_item, _options):
        self.login()
        self.assertEqual(self.client.get("/items/10").status_code, 403)
        self.assertEqual(self.client.post("/items/10/edit", data=VALID_FORM).status_code, 403)
        update_item.assert_not_called()

    @patch("routes.items.item_repo.get_item", return_value=None)
    def test_missing_item_is_not_found(self, _get_item, _options):
        self.login()
        self.assertEqual(self.client.get("/items/12345").status_code, 404)

    @patch("routes.items.item_repo.update_item", return_value=True)
    @patch("routes.items.item_repo.get_item", return_value=make_item())
    def test_edit_item_updates_own_item(self, _get_item, update_item, _options):
        self.login()
        response = self.client.post("/items/10/edit", data=dict(VALID_FORM, size="L"))

        self.assertEqual(response.status_code, 302)
        item_id, user_id, data = update_item.call_args.args
        self.assertEqual((item_id, user_id, data["size"]), (10, 3, "L"))

    @patch("routes.items.item_repo.image_in_use", return_value=False)
    @patch("routes.items.item_repo.delete_item")
    @patch("routes.items.item_repo.get_item")
    def test_delete_item_removes_unused_photo(self, get_item, delete_item, _in_use, _options):
        photo = Path(self.app.static_folder) / "uploads" / "items" / "abc.png"
        photo.parent.mkdir(parents=True)
        photo.write_bytes(PNG_BYTES)
        get_item.return_value = make_item(image_path="uploads/items/abc.png")
        delete_item.return_value = {"item_id": 10, "image_path": "uploads/items/abc.png"}
        self.login()

        response = self.client.post("/items/10/delete")

        self.assertEqual(response.status_code, 302)
        delete_item.assert_called_once_with(10, 3)
        self.assertFalse(photo.exists())


class ColorPaletteTests(PagesTestCase):
    COLORS = [
        {"color_id": 1, "name": "Black", "hex_code": "#000000", "is_active": True,
         "item_count": 120, "user_count": 80, "item_share_pct": Decimal("100.0")},
        {"color_id": 2, "name": "Mauve", "hex_code": "#E0B0FF", "is_active": True,
         "item_count": 0, "user_count": 0, "item_share_pct": Decimal("0.0")},
    ]

    def test_palette_is_only_for_moderators(self):
        self.login(role="Registered User")
        self.assertEqual(self.client.get("/colors").status_code, 403)

    @patch("routes.items.color_repo.list_color_usage")
    def test_palette_shows_q08_usage(self, list_color_usage):
        list_color_usage.return_value = self.COLORS
        self.login(role="Content Moderator")

        response = self.client.get("/colors")

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Mauve", response.data)
        self.assertIn(b"unused", response.data)
        self.assertNotIn(b">Delete<", response.data)  # only admins delete

    @patch("routes.items.color_repo.create_color")
    @patch("routes.items.color_repo.list_color_usage", return_value=[])
    def test_add_color_validates_hex_code(self, _usage, create_color):
        self.login(role="Content Moderator")
        response = self.client.post("/colors", data={"name": "Sky", "hex_code": "blue"})
        self.assertEqual(response.status_code, 422)
        create_color.assert_not_called()

    @patch("routes.items.color_repo.list_color_usage")
    @patch("routes.items.color_repo.delete_color",
           side_effect=pg_errors.ForeignKeyViolation("in use"))
    @patch("routes.items.color_repo.get_color",
           return_value={"color_id": 1, "name": "Black", "hex_code": "#000000", "is_active": True})
    def test_color_in_use_cannot_be_deleted(self, _get, _delete, list_color_usage):
        list_color_usage.return_value = self.COLORS
        self.login(role="Admin")

        response = self.client.post("/colors/1/delete", follow_redirects=True)

        self.assertEqual(response.status_code, 200)
        self.assertIn("is still used by clothing items", response.get_data(as_text=True))

    @patch("routes.items.color_repo.delete_color")
    def test_moderator_cannot_delete_colors(self, delete_color):
        self.login(role="Content Moderator")
        self.assertEqual(self.client.post("/colors/1/delete").status_code, 403)
        delete_color.assert_not_called()

    @patch("routes.items.color_repo.list_color_usage")
    def test_access_follows_permissions_not_role_names(self, list_color_usage):
        list_color_usage.return_value = self.COLORS
        self.login(role="Content Moderator", permissions=REGISTERED)
        self.assertEqual(self.client.get("/colors").status_code, 403)

        self.login(role="Registered User",
                   permissions=REGISTERED + ["manage_reference_data", "delete_reference_data"])
        response = self.client.get("/colors")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b">Delete<", response.data)
        self.assertIn(b">Color palette</a>", response.data)


class KaggleStylesTests(unittest.TestCase):
    def test_reads_rows_and_repairs_unquoted_commas(self):
        csv_text = (
            "id,gender,masterCategory,subCategory,articleType,baseColour,season,year,usage,"
            "productDisplayName\n"
            "15970,Men,Apparel,Topwear,Shirts,Navy Blue,Fall,2011,Casual,"
            "Turtle Check Men Navy Blue Shirt\n"
            "39386,Men,Apparel,Bottomwear,Jeans,Blue,Summer,2012,NA,"
            "Peter England Men Party Blue Jeans, Slim Fit, Dark\n"
            "bad,Men,Apparel,Topwear,Shirts,Blue,Summer,2012,Casual,No id\n"
            "1,Women,Personal Care,Lips,Lipstick,Red,,2012,Casual,Lakme Lipstick\n"
        )
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "styles.csv"
            path.write_text(csv_text, encoding="utf-8")
            rows = list(read_styles(path))

        self.assertEqual([row.product_id for row in rows], [15970, 39386, 1])
        self.assertEqual(rows[0].season, "Autumn")
        self.assertEqual(rows[0].image_name, "15970.jpg")
        self.assertIsNone(rows[1].usage)
        self.assertEqual(rows[1].display_name,
                         "Peter England Men Party Blue Jeans, Slim Fit, Dark")
        self.assertTrue(rows[0].is_clothing)
        self.assertFalse(rows[2].is_clothing)
        self.assertIsNone(rows[2].season)

    def test_normalize_season(self):
        self.assertEqual(normalize_season(" fall "), "Autumn")
        self.assertEqual(normalize_season("winter"), "Winter")
        self.assertIsNone(normalize_season("Monsoon"))

    def test_missing_file_explains_where_to_download(self):
        with self.assertRaises(FileNotFoundError) as context:
            list(read_styles("/nonexistent/styles.csv"))
        self.assertIn("kaggle.com", str(context.exception))


if __name__ == "__main__":
    unittest.main()
