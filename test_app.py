import unittest
from datetime import datetime, timezone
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

    @patch("app.user_repo.list_users")
    def test_users_page_lists_users_from_database(self, list_users):
        list_users.return_value = [
            {
                "user_id": 1,
                "username": "demo_user",
                "email": "demo_user@databee.test",
                "role_name": "Registered User",
                "is_active": True,
                "created_at": datetime(2026, 12, 1, tzinfo=timezone.utc),
                "last_login_at": None,
            }
        ]

        response = self.client.get("/users")

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"demo_user", response.data)
        self.assertIn(b"Registered User", response.data)
        list_users.assert_called_once_with(limit=50)

    @patch("app.user_repo.list_users", side_effect=RuntimeError("DATABASE_URL must be set"))
    def test_users_page_returns_service_unavailable_without_database(self, list_users):
        response = self.client.get("/users")

        self.assertEqual(response.status_code, 503)


if __name__ == "__main__":
    unittest.main()
