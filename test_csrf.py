"""Tests for the app-wide CSRF protection (NFR-1).

Responsible: Giray Saygı. No database is needed: the repository calls are
mocked.  python -m unittest -v test_csrf
"""

import os
import re
import unittest
from pathlib import Path
from unittest.mock import patch

from app import create_app

TEMPLATE_DIR = Path(__file__).resolve().parent / "templates"
TOKEN_RE = re.compile(r'name="csrf_token" value="([^"]+)"')


class CsrfTestCase(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, {"DEV_USER_ID": "", "DATABASE_URL": ""})
        env.start()
        self.addCleanup(env.stop)
        self.app = create_app()
        # The other test files keep CSRF off (app.testing); here it is forced on.
        self.app.config.update(TESTING=True, SECRET_KEY="test-secret", CSRF_ENABLED=True)
        self.client = self.app.test_client()

    def token_from_login_page(self):
        page = self.client.get("/login").get_data(as_text=True)
        match = TOKEN_RE.search(page)
        self.assertIsNotNone(match, "login form has no csrf_token field")
        return match.group(1)


@patch("routes.auth.user_repo.authenticate")
class CsrfCheckTests(CsrfTestCase):
    def test_post_without_token_is_rejected_before_the_view_runs(self, authenticate):
        response = self.client.post("/login", data={"login": "ana", "password": "secret123"})

        self.assertEqual(response.status_code, 400)
        self.assertIn("expired", response.get_data(as_text=True))
        authenticate.assert_not_called()

    def test_post_with_wrong_token_is_rejected(self, authenticate):
        self.token_from_login_page()
        response = self.client.post("/login", data={"login": "ana", "password": "secret123",
                                                    "csrf_token": "forged"})

        self.assertEqual(response.status_code, 400)
        authenticate.assert_not_called()

    def test_post_with_the_session_token_reaches_the_view(self, authenticate):
        authenticate.return_value = ({"user_id": 7, "username": "ana",
                                      "role_name": "Registered User", "is_active": True}, None)
        token = self.token_from_login_page()
        response = self.client.post("/login", data={"login": "ana", "password": "secret123",
                                                    "csrf_token": token})

        self.assertEqual(response.status_code, 302)
        authenticate.assert_called_once()

    def test_token_in_header_is_accepted(self, authenticate):
        authenticate.return_value = (None, "invalid")
        token = self.token_from_login_page()
        response = self.client.post("/login", data={"login": "ana", "password": "wrong-pass"},
                                    headers={"X-CSRF-Token": token})

        self.assertEqual(response.status_code, 401)   # wrong password, but not a CSRF error
        authenticate.assert_called_once()

    def test_get_requests_are_not_checked(self, authenticate):
        self.assertEqual(self.client.get("/login").status_code, 200)

    def test_logout_without_token_keeps_the_user_logged_in(self, authenticate):
        with self.client.session_transaction() as session:
            session["user_id"] = 3
            session["role"] = "Registered User"
        with patch("routes.auth.user_repo.get_session_user", return_value={
                "user_id": 3, "username": "user3", "is_active": True,
                "role_name": "Registered User", "permissions": ["manage_own_wardrobe"]}):
            response = self.client.post("/logout")

        self.assertEqual(response.status_code, 400)
        with self.client.session_transaction() as session:
            self.assertEqual(session.get("user_id"), 3)


class CsrfTemplateTests(unittest.TestCase):
    def test_every_post_form_contains_the_csrf_field(self):
        form_tag = re.compile(r"<form\b[^>]*>", re.IGNORECASE | re.DOTALL)
        missing = []
        for path in sorted(TEMPLATE_DIR.rglob("*.html")):
            text = path.read_text(encoding="utf-8")
            for match in form_tag.finditer(text):
                if not re.search(r'method\s*=\s*["\']post["\']', match.group(0), re.IGNORECASE):
                    continue
                following = text[match.end():match.end() + 40]
                if "csrf_field()" not in following:
                    missing.append(f"{path.relative_to(TEMPLATE_DIR)}:{text.count(chr(10), 0, match.start()) + 1}")
        self.assertEqual(missing, [], "POST forms without {{ csrf_field() }}")


if __name__ == "__main__":
    unittest.main()
