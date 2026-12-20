"""Route tests for the reference-data pages (FR-4) and the Q-01 summary (FR-5).

Responsible: Mehmet Ali Türkoğlu. The session user and the database are
mocked, so no PostgreSQL server is needed:
    python -m unittest -v test_catalog_routes

Access is decided by the permission codes that routes/auth.py reads from
RolePermission, exactly as in schema/07_role_permissions.sql.
"""

import os
import unittest
from decimal import Decimal
from unittest.mock import MagicMock, call, patch

from psycopg2 import errors as pg_errors

from app import create_app

REGISTERED = ["manage_own_wardrobe"]
MODERATOR = ["manage_own_wardrobe", "moderate_outfits", "manage_reference_data"]
ADMIN = ["manage_own_wardrobe", "moderate_outfits", "manage_reference_data",
         "delete_reference_data", "manage_users", "assign_roles", "view_statistics"]


def session_user(user_id=7, role="Content Moderator", permissions=MODERATOR):
    return {"user_id": user_id, "username": "tester", "role_name": role,
            "is_active": True, "permissions": permissions}


def constraint_error(error_class, constraint):
    class Diag:
        constraint_name = constraint

    class Error(error_class):
        diag = Diag()

    return Error("test")


def rollup_row(parent, sub, brand, flags, count, price):
    return {
        "parent_cat": parent, "sub_cat": sub, "brand_name": brand,
        "parent_cat_is_total": flags[0], "sub_cat_is_total": flags[1],
        "brand_is_total": flags[2], "item_count": count, "total_price": Decimal(price),
    }


# A small Q-01 result in the order PostgreSQL returns it.
SUMMARY_ROWS = [
    rollup_row("Apparel", "Topwear", "Nike", (0, 0, 0), 2, "700.50"),
    rollup_row("Apparel", "Topwear", "Puma", (0, 0, 0), 1, "300.00"),
    rollup_row("Apparel", "Topwear", None, (0, 0, 1), 3, "1000.50"),
    rollup_row("Apparel", None, None, (0, 1, 1), 3, "1000.50"),
    rollup_row("Footwear", None, None, (0, 1, 1), 1, "250.00"),
    rollup_row(None, None, None, (1, 1, 1), 4, "1250.50"),
]


class CatalogRouteTests(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, {"DEV_USER_ID": "", "DATABASE_URL": ""})
        env.start()
        self.addCleanup(env.stop)
        self.app = create_app()
        self.app.config.update(TESTING=True, SECRET_KEY="test-secret")
        self.client = self.app.test_client()

        user_patch = patch("routes.auth.user_repo.get_session_user",
                           return_value=session_user())
        self.get_user = user_patch.start()
        self.addCleanup(user_patch.stop)

        connection_patch = patch("routes.catalog.get_db_connection")
        get_connection = connection_patch.start()
        self.addCleanup(connection_patch.stop)
        self.connection = MagicMock()
        get_connection.return_value.__enter__.return_value = self.connection

    def login(self, **user):
        self.get_user.return_value = session_user(**user)
        with self.client.session_transaction() as session:
            session["user_id"] = self.get_user.return_value["user_id"]

    def login_registered(self):
        self.login(user_id=23, role="Registered User", permissions=REGISTERED)

    def login_admin(self):
        self.login(user_id=1, role="Admin", permissions=ADMIN)

    # ------------------------------------------------------------ access
    def test_guest_is_sent_to_login(self):
        for url in ("/catalog", "/wardrobe/summary"):
            response = self.client.get(url)
            self.assertEqual(response.status_code, 302, url)
            self.assertIn("/login", response.headers["Location"])

    @patch("routes.catalog.catalog_queries.create_reference_record")
    def test_registered_user_gets_403(self, create_record):
        self.login_registered()

        self.assertEqual(self.client.get("/catalog").status_code, 403)
        response = self.client.post("/catalog/brand/create", data={"name": "Zara"})

        self.assertEqual(response.status_code, 403)
        create_record.assert_not_called()

    @patch("routes.catalog.catalog_queries.list_active_categories", return_value=[])
    @patch("routes.catalog.catalog_queries.list_reference_records")
    def test_moderator_sees_reference_data_without_delete(self, list_records, _active):
        list_records.return_value = [{"brand_id": 5, "category_id": 5, "season_id": 5,
                                      "name": "Nike", "parent_category_id": None,
                                      "parent_name": None, "is_active": True}]
        self.login()

        response = self.client.get("/catalog")

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Reference data", response.data)
        self.assertNotIn(b"Delete</button>", response.data)
        self.assertEqual(list_records.call_count, 3)

    @patch("routes.catalog.catalog_queries.list_active_categories", return_value=[])
    @patch("routes.catalog.catalog_queries.list_reference_records")
    def test_admin_sees_delete_buttons(self, list_records, _active):
        list_records.return_value = [{"brand_id": 5, "category_id": 5, "season_id": 5,
                                      "name": "Nike", "parent_category_id": None,
                                      "parent_name": None, "is_active": True}]
        self.login_admin()

        response = self.client.get("/catalog")

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Delete</button>", response.data)

    def test_menu_link_follows_the_permission(self):
        with patch("routes.catalog.get_wardrobe_summary", return_value=[]):
            self.login_registered()
            page = self.client.get("/wardrobe/summary").data
            self.assertNotIn(b">Reference data</a>", page)

            self.login()
            page = self.client.get("/wardrobe/summary").data
            self.assertIn(b">Reference data</a>", page)

    # ------------------------------------------------------------ create / update
    @patch("routes.catalog.catalog_queries.create_reference_record", return_value=42)
    def test_moderator_can_add_category(self, create_record):
        self.login()

        response = self.client.post(
            "/catalog/category/create",
            data={"name": "  Outer   wear ", "parent_category_id": "2"},
        )

        self.assertEqual(response.status_code, 302)
        create_record.assert_called_once_with(self.connection, "category", "Outer wear", 2)

    @patch("routes.catalog.catalog_queries.create_reference_record")
    def test_empty_name_is_rejected_before_sql(self, create_record):
        self.login()

        response = self.client.post("/catalog/brand/create", data={"name": "   "},
                                    follow_redirects=True)

        self.assertIn(b"A name is required.", response.data)
        create_record.assert_not_called()

    @patch("routes.catalog.catalog_queries.create_reference_record",
           side_effect=constraint_error(pg_errors.UniqueViolation, "brand_name_key"))
    def test_duplicate_name_shows_a_message(self, _create_record):
        self.login()

        response = self.client.post("/catalog/brand/create", data={"name": "Nike"},
                                    follow_redirects=True)

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"already in use", response.data)

    @patch("routes.catalog.catalog_queries.update_reference_record",
           side_effect=constraint_error(pg_errors.CheckViolation,
                                        "category_no_hierarchy_cycle"))
    def test_category_cycle_is_explained(self, _update_record):
        self.login()

        response = self.client.post("/catalog/category/1/update",
                                    data={"name": "Apparel", "parent_category_id": "4"},
                                    follow_redirects=True)

        self.assertIn(b"cannot be moved below itself", response.data)

    def test_unknown_resource_is_404(self):
        self.login()

        response = self.client.post("/catalog/color/create", data={"name": "Red"})

        self.assertEqual(response.status_code, 404)

    @patch("routes.catalog.catalog_queries.set_reference_active", return_value=(3,))
    def test_moderator_can_deactivate(self, set_active):
        self.login()

        response = self.client.post("/catalog/season/3/active", data={"is_active": "false"})

        self.assertEqual(response.status_code, 302)
        set_active.assert_called_once_with(self.connection, "season", 3, False)

    # ------------------------------------------------------------ delete
    @patch("routes.catalog.catalog_queries.delete_reference_record")
    def test_moderator_cannot_delete(self, delete_record):
        self.login()

        response = self.client.post("/catalog/brand/1/delete")

        self.assertEqual(response.status_code, 403)
        delete_record.assert_not_called()

    @patch("routes.catalog.catalog_queries.delete_reference_record", return_value=(1,))
    def test_admin_can_delete(self, delete_record):
        self.login_admin()

        response = self.client.post("/catalog/brand/1/delete")

        self.assertEqual(response.status_code, 302)
        delete_record.assert_called_once_with(self.connection, "brand", 1)

    @patch("routes.catalog.catalog_queries.delete_reference_record",
           side_effect=pg_errors.ForeignKeyViolation("in use"))
    def test_used_category_cannot_be_deleted(self, _delete_record):
        self.login_admin()

        response = self.client.post("/catalog/category/2/delete", follow_redirects=True)

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"still referenced", response.data)

    # ------------------------------------------------------------ Q-01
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
    def test_q01_is_scoped_to_logged_in_user(self, get_summary):
        self.login_registered()

        response = self.client.get("/wardrobe/summary?format=json")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["rows"][0]["row_type"], "grand_total")

        html_response = self.client.get("/wardrobe/summary")
        self.assertEqual(html_response.status_code, 200)
        self.assertIn(b"Your wardrobe is empty", html_response.data)
        get_summary.assert_has_calls([call(self.connection, 23), call(self.connection, 23)])

    @patch("routes.catalog.get_wardrobe_summary")
    def test_q01_page_groups_rows_by_category_and_keeps_raw_rollup(self, get_summary):
        get_summary.return_value = SUMMARY_ROWS
        self.login_registered()

        page = self.client.get("/wardrobe/summary").data.decode()

        self.assertIn("Apparel", page)
        self.assertIn("Topwear", page)
        self.assertIn("1,250.50", page)          # grand total, thousands separator
        self.assertIn("Show the raw query result (6 rows", page)
        self.assertIn("Grand total", page)
        # Apparel (1,000.50) is worth more than Footwear (250.00), so it comes first.
        self.assertLess(page.index("<h2>Apparel"), page.index("<h2>Footwear"))


if __name__ == "__main__":
    unittest.main()
