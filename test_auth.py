"""Tests for login, registration, profile and admin pages (FR-1, FR-2, FR-3).

Responsible: Giray Saygı. The repository is mocked, so no database is
needed:  python -m unittest -v test_auth
"""

import os
import unittest
from datetime import datetime, timezone
from unittest.mock import patch

from psycopg2 import errors as pg_errors

from app import create_app
from repositories.users import UserRuleError

NOW = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)
ADMIN_PERMISSIONS = ["assign_roles", "delete_reference_data", "manage_own_wardrobe",
                     "manage_reference_data", "manage_users", "moderate_outfits",
                     "view_statistics"]


def session_user(user_id=3, role="Registered User", active=True, permissions=None):
    return {"user_id": user_id, "username": f"user{user_id}", "is_active": active,
            "role_name": role,
            "permissions": permissions if permissions is not None else ["manage_own_wardrobe"]}


def profile_row(user_id=3, role="Registered User"):
    return {"user_id": user_id, "username": f"user{user_id}", "email": f"u{user_id}@x.com",
            "role_name": role, "is_active": True, "created_at": NOW, "last_login_at": None}


class AuthTestCase(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, {"DEV_USER_ID": "", "DATABASE_URL": ""})
        env.start()
        self.addCleanup(env.stop)
        self.app = create_app()
        self.app.config.update(TESTING=True, SECRET_KEY="test-secret")
        self.client = self.app.test_client()

    def login_as(self, user_id=3, role="Registered User"):
        with self.client.session_transaction() as session:
            session["user_id"] = user_id
            session["role"] = role


# ---------------------------------------------------------------- login
@patch("routes.auth.user_repo.authenticate")
class LoginTests(AuthTestCase):
    def test_successful_login_fills_the_session_contract(self, authenticate):
        authenticate.return_value = ({"user_id": 7, "username": "ana",
                                      "role_name": "Content Moderator", "is_active": True}, None)
        response = self.client.post("/login", data={"login": "ana", "password": "secret123"})

        self.assertEqual(response.status_code, 302)
        with self.client.session_transaction() as session:
            self.assertEqual(session["user_id"], 7)
            self.assertEqual(session["role"], "Content Moderator")

    def test_wrong_password_and_unknown_user_get_the_same_message(self, authenticate):
        authenticate.return_value = (None, "invalid")
        response = self.client.post("/login", data={"login": "nobody", "password": "x"})

        self.assertEqual(response.status_code, 401)
        self.assertIn(b"Wrong username / e-mail or password.", response.data)
        with self.client.session_transaction() as session:
            self.assertNotIn("user_id", session)

    def test_deactivated_account_cannot_log_in(self, authenticate):
        authenticate.return_value = (None, "inactive")
        response = self.client.post("/login", data={"login": "ana", "password": "secret123"})

        self.assertEqual(response.status_code, 401)
        self.assertIn(b"deactivated", response.data)

    def test_next_parameter_cannot_redirect_to_another_site(self, authenticate):
        authenticate.return_value = ({"user_id": 7, "username": "ana",
                                      "role_name": "Registered User", "is_active": True}, None)
        response = self.client.post("/login?next=https://evil.example/",
                                    data={"login": "ana", "password": "secret123"})

        self.assertEqual(response.status_code, 302)
        self.assertNotIn("evil.example", response.headers["Location"])

    def test_sql_injection_text_is_only_a_parameter(self, authenticate):
        authenticate.return_value = (None, "invalid")
        self.client.post("/login", data={"login": "' OR 1=1 --", "password": "x"})

        authenticate.assert_called_once_with("' OR 1=1 --", "x")


# ------------------------------------------------------------- register
@patch("routes.auth.user_repo.create_user")
class RegisterTests(AuthTestCase):
    def test_valid_form_creates_the_user(self, create_user):
        response = self.client.post("/register", data={
            "username": "new_user", "email": "new@x.com",
            "password": "longenough", "confirm": "longenough"})

        self.assertEqual(response.status_code, 302)
        create_user.assert_called_once_with("new_user", "new@x.com", "longenough")

    def test_invalid_fields_are_rejected_before_the_database(self, create_user):
        response = self.client.post("/register", data={
            "username": "ab", "email": "not-an-email",
            "password": "short", "confirm": "other"})

        self.assertEqual(response.status_code, 400)
        create_user.assert_not_called()
        self.assertIn(b"3-30 characters", response.data)
        self.assertIn(b"valid e-mail", response.data)

    def test_taken_username_shows_a_message(self, create_user):
        create_user.side_effect = pg_errors.UniqueViolation()
        response = self.client.post("/register", data={
            "username": "demo_user", "email": "x@x.com",
            "password": "longenough", "confirm": "longenough"})

        self.assertEqual(response.status_code, 400)
        self.assertIn(b"already registered", response.data)


# --------------------------------------------------- session re-checks
@patch("routes.auth.user_repo.get_session_user")
class SessionTests(AuthTestCase):
    def test_deactivated_user_is_logged_out_on_the_next_request(self, get_session_user):
        get_session_user.return_value = session_user(active=False)
        self.login_as(3)

        response = self.client.get("/profile")

        self.assertEqual(response.status_code, 302)
        self.assertIn("/login", response.headers["Location"])
        with self.client.session_transaction() as session:
            self.assertNotIn("user_id", session)

    @patch("routes.auth.user_repo.get_role_history", return_value=[])
    @patch("routes.auth.user_repo.get_user")
    def test_role_changed_by_an_admin_is_used_at_once(self, get_user, _history,
                                                       get_session_user):
        get_session_user.return_value = session_user(role="Content Moderator")
        get_user.return_value = profile_row(role="Content Moderator")
        self.login_as(3, role="Registered User")

        self.client.get("/profile")

        with self.client.session_transaction() as session:
            self.assertEqual(session["role"], "Content Moderator")

    def test_logout_clears_the_session(self, get_session_user):
        get_session_user.return_value = session_user()
        self.login_as(3)

        self.client.post("/logout")

        with self.client.session_transaction() as session:
            self.assertNotIn("user_id", session)


# ---------------------------------------------------------------- admin
@patch("routes.auth.user_repo.get_session_user")
class AdminTests(AuthTestCase):
    def test_admin_pages_need_login(self, _get_session_user):
        response = self.client.get("/admin/users")
        self.assertEqual(response.status_code, 302)
        self.assertIn("/login", response.headers["Location"])

    def test_registered_user_gets_403(self, get_session_user):
        get_session_user.return_value = session_user()
        self.login_as(3)

        self.assertEqual(self.client.get("/admin/users").status_code, 403)
        self.assertEqual(self.client.get("/admin/stats").status_code, 403)

    def test_moderator_cannot_manage_users(self, get_session_user):
        get_session_user.return_value = session_user(
            2, "Content Moderator",
            permissions=["manage_own_wardrobe", "manage_reference_data", "moderate_outfits"])
        self.login_as(2, "Content Moderator")

        self.assertEqual(self.client.get("/admin/users").status_code, 403)

    @patch("routes.admin.user_repo.list_users")
    def test_admin_sees_the_user_list_with_filters(self, list_users, get_session_user):
        get_session_user.return_value = session_user(1, "Admin", permissions=ADMIN_PERMISSIONS)
        list_users.return_value = [dict(profile_row(9), total_count=1)]
        self.login_as(1, "Admin")

        response = self.client.get("/admin/users?q=user&role=Admin&active=no&page=0")

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"user9", response.data)
        list_users.assert_called_once_with(limit=50, offset=0, search="user",
                                           role_name="Admin", is_active=False)

    @patch("routes.admin.user_repo.list_users", return_value=[])
    def test_unknown_role_filter_is_ignored(self, list_users, get_session_user):
        get_session_user.return_value = session_user(1, "Admin", permissions=ADMIN_PERMISSIONS)
        self.login_as(1, "Admin")

        self.client.get("/admin/users?role=Admin';DROP TABLE x")

        self.assertIsNone(list_users.call_args.kwargs["role_name"])

    @patch("routes.admin.user_repo.change_role")
    def test_business_rule_errors_are_shown_not_crashed(self, change_role, get_session_user):
        get_session_user.return_value = session_user(1, "Admin", permissions=ADMIN_PERMISSIONS)
        change_role.side_effect = UserRuleError("The last active admin cannot be demoted.")
        self.login_as(1, "Admin")

        response = self.client.post("/admin/users/4/role", data={"role": "Registered User"},
                                    follow_redirects=False)

        self.assertEqual(response.status_code, 302)
        change_role.assert_called_once_with(4, "Registered User", 1, "")
        with self.client.session_transaction() as session:
            self.assertIn("last active admin", str(session["_flashes"]))

    @patch("routes.admin.user_repo.delete_user")
    def test_admin_cannot_delete_own_account_here(self, delete_user, get_session_user):
        get_session_user.return_value = session_user(1, "Admin", permissions=ADMIN_PERMISSIONS)
        self.login_as(1, "Admin")

        self.client.post("/admin/users/1/delete")

        delete_user.assert_not_called()


# -------------------------------------------------------------- profile
@patch("routes.auth.user_repo.get_session_user", return_value=session_user())
class ProfileTests(AuthTestCase):
    @patch("routes.auth.user_repo.delete_user")
    @patch("routes.auth.user_repo.verify_password", return_value=False)
    def test_wrong_password_does_not_delete_the_account(self, _verify, delete_user, _su):
        self.login_as(3)
        self.client.post("/profile/delete", data={"password": "wrong"})
        delete_user.assert_not_called()

    @patch("routes.auth.user_repo.update_password")
    @patch("routes.auth.user_repo.verify_password", return_value=True)
    def test_new_passwords_must_match(self, _verify, update_password, _su):
        self.login_as(3)
        self.client.post("/profile/password", data={
            "current_password": "old-password", "new_password": "new-password-1",
            "confirm": "new-password-2"})
        update_password.assert_not_called()


if __name__ == "__main__":
    unittest.main()
