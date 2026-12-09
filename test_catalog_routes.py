import os
import unittest
from decimal import Decimal
from unittest.mock import MagicMock, call, patch

from app import create_app


class CatalogRouteTests(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, {"DEV_USER_ID": "", "DATABASE_URL": ""})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.app = create_app()
        self.app.config.update(TESTING=True, SECRET_KEY="test-secret")
        self.client = self.app.test_client()

    def login(self, role="Content Moderator", user_id=7):
        with self.client.session_transaction() as user_session:
            user_session["user_id"] = user_id
            user_session["role"] = role

    def test_catalog_management_requires_moderator(self):
        self.assertEqual(self.client.get("/catalog").status_code, 401)
        self.login(role="Registered User")
        self.assertEqual(self.client.get("/catalog").status_code, 403)

    @patch("routes.catalog.get_db_connection", return_value=MagicMock())
    @patch("routes.catalog.catalog_queries.list_active_categories", return_value=[])
    @patch("routes.catalog.catalog_queries.list_reference_records", return_value=[])
    def test_moderator_can_view_reference_data(self, list_records, _active_categories,
                                               _get_connection):
        self.login()

        response = self.client.get("/catalog")

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Reference data", response.data)
        self.assertEqual(list_records.call_count, 3)

    @patch("routes.catalog.catalog_queries.create_reference_record", return_value=42)
    @patch("routes.catalog.get_db_connection")
    def test_moderator_can_add_category(self, get_connection, create_record):
        self.login()
        context = MagicMock()
        context.__enter__.return_value = MagicMock()
        get_connection.return_value = context

        response = self.client.post(
            "/catalog/category/create",
            data={"name": "Outerwear", "parent_category_id": ""},
        )

        self.assertEqual(response.status_code, 302)
        create_record.assert_called_once_with(
            context.__enter__.return_value, "category", "Outerwear", None
        )

    @patch(
        "routes.catalog.get_wardrobe_summary",
        return_value=[
            {
                "parent_cat": None,
                "sub_cat": None,
                "brand_name": None,
                "parent_cat_is_total": 1,
                "sub_cat_is_total": 1,
                "brand_is_total": 1,
                "item_count": 0,
                "total_price": Decimal("0"),
            }
        ],
    )
    @patch("routes.catalog.get_db_connection")
    def test_q01_json_is_scoped_to_logged_in_user(self, get_connection, get_summary):
        self.login(role="Registered User", user_id=23)
        context = MagicMock()
        context.__enter__.return_value = MagicMock()
        get_connection.return_value = context

        response = self.client.get("/wardrobe/summary?format=json")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["rows"][0]["row_type"], "grand_total")

        html_response = self.client.get("/wardrobe/summary")
        self.assertEqual(html_response.status_code, 200)
        self.assertIn(b"Grand total", html_response.data)
        get_summary.assert_has_calls(
            [
                call(context.__enter__.return_value, 23),
                call(context.__enter__.return_value, 23),
            ]
        )

    @patch("routes.catalog.catalog_queries.delete_reference_record")
    @patch("routes.catalog.get_db_connection")
    def test_permanent_delete_is_admin_only(self, get_connection, delete_record):
        self.login(role="Content Moderator")

        response = self.client.post("/catalog/brand/1/delete")

        self.assertEqual(response.status_code, 403)
        delete_record.assert_not_called()


if __name__ == "__main__":
    unittest.main()
