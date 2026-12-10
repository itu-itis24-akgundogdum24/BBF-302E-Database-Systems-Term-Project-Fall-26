import unittest
from unittest.mock import MagicMock, patch

from app import create_app


class HealthCheckTests(unittest.TestCase):
    def setUp(self):
        self.client = create_app().test_client()

    @patch("app.get_db_connection")
    def test_health_returns_ok_when_database_query_succeeds(self, get_connection):
        connection = MagicMock()
        cursor = MagicMock()
        connection_context = MagicMock()
        cursor_context = MagicMock()
        connection_context.__enter__.return_value = connection
        cursor_context.__enter__.return_value = cursor
        get_connection.return_value = connection_context
        connection.cursor.return_value = cursor_context

        response = self.client.get("/health")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json(), {"status": "ok", "database": "connected"})
        cursor.execute.assert_called_once_with("SELECT 1")

    @patch("app.get_db_connection", side_effect=RuntimeError("DATABASE_URL must be set"))
    def test_health_returns_service_unavailable_when_database_is_unavailable(
        self, get_connection
    ):
        response = self.client.get("/health")

        self.assertEqual(response.status_code, 503)
        self.assertEqual(
            response.get_json(),
            {"status": "error", "database": "unavailable"},
        )
        get_connection.assert_called_once_with()


class UsersPageTests(unittest.TestCase):
    def setUp(self):
        self.client = create_app().test_client()

    def test_old_users_page_redirects_to_admin_list(self):
        # The user list shows e-mail addresses, so it is admin-only now
        # (routes/admin.py, tested in test_auth.py).
        response = self.client.get("/users")

        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.headers["Location"].endswith("/admin/users"))


if __name__ == "__main__":
    unittest.main()
