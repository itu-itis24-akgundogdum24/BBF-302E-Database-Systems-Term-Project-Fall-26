"""Tests for the outfit pages, the public feed and outfit moderation.

Responsible: Yusuf Yiğit Yıldırım. The repository is mocked, so no database is
needed:  python -m unittest -v test_outfits
"""

import os
import unittest
from datetime import datetime
from decimal import Decimal
from unittest.mock import patch

from psycopg2 import errors as pg_errors

from app import create_app
from repositories.outfits import OutfitRuleError

OWNER_ID = 3
OTHER_ID = 9
REGISTERED = ["manage_own_wardrobe"]
MODERATOR = ["manage_own_wardrobe", "moderate_outfits"]


def session_user(user_id=OWNER_ID, role="Registered User", permissions=REGISTERED):
    return {"user_id": user_id, "username": "tester", "role_name": role,
            "is_active": True, "permissions": permissions}


def make_outfit(**overrides):
    outfit = {
        "outfit_id": 7, "user_id": OWNER_ID, "owner": "tester", "name": "Office Monday",
        "description": None, "is_favorite": False, "is_public": False,
        "moderation_status": "visible", "moderation_note": None, "moderator": None,
        "items": [{"item_id": 357, "name": "Black shirt", "price": Decimal("199.90"),
                   "image_path": None, "category": "Apparel / Topwear",
                   "season": "Winter", "occasion": "Casual"}],
    }
    outfit.update(overrides)
    return outfit


def unique_violation(table):
    class Diag:
        table_name = table

    class Error(pg_errors.UniqueViolation):
        diag = Diag()

    return Error("test")


class OutfitsTestCase(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, {"DEV_USER_ID": "", "DATABASE_URL": ""})
        env.start()
        self.addCleanup(env.stop)
        self.app = create_app()
        self.app.config.update(TESTING=True, SECRET_KEY="test-secret")
        self.client = self.app.test_client()
        self.user_patch = patch("routes.auth.user_repo.get_session_user",
                                return_value=session_user())
        self.get_user = self.user_patch.start()
        self.addCleanup(self.user_patch.stop)
        for name, value in (("list_wardrobe_choices", []), ("count_plans", 0)):
            p = patch(f"routes.outfits.outfit_repo.{name}", return_value=value)
            p.start()
            self.addCleanup(p.stop)

    def login(self, **user):
        self.get_user.return_value = session_user(**user)
        with self.client.session_transaction() as session:
            session["user_id"] = self.get_user.return_value["user_id"]

    def test_list_requires_login(self):
        response = self.client.get("/outfits")
        self.assertEqual(response.status_code, 302)
        self.assertIn("/login", response.headers["Location"])

    @patch("routes.outfits.outfit_repo.list_user_outfits")
    def test_list_shows_own_outfits_and_favorites_filter(self, list_outfits):
        list_outfits.return_value = [{
            "outfit_id": 7, "name": "Office Monday", "is_favorite": True, "is_public": False,
            "moderation_status": "visible", "created_at": datetime(2026, 12, 1),
            "item_count": 2, "items": "Black shirt, Jeans",
            "previews": ["uploads/items/357.jpg", None]}]
        self.login()
        response = self.client.get("/outfits?favorites=1")
        self.assertEqual(response.status_code, 200)
        page = response.get_data(as_text=True)
        self.assertIn("Office Monday", page)
        self.assertIn("/static/uploads/items/357.jpg", page)
        self.assertEqual(page.count('class="thumb"'), 1)
        self.assertEqual(page.count('class="thumb nophoto"'), 1)
        list_outfits.assert_called_once_with(OWNER_ID, favorites_only=True)

    @patch("routes.outfits.outfit_repo.create_outfit")
    def test_create_needs_name_and_items(self, create):
        self.login()
        response = self.client.post("/outfits/new", data={"name": "  "})
        self.assertEqual(response.status_code, 422)
        page = response.get_data(as_text=True)
        self.assertIn("Name is required.", page)
        self.assertIn("Choose at least one item for the outfit.", page)
        create.assert_not_called()

    @patch("routes.outfits.outfit_repo.create_outfit", return_value=12)
    def test_create_saves_outfit_and_items(self, create):
        self.login()
        response = self.client.post("/outfits/new", data={
            "name": " Office   Monday ", "is_public": "1", "item_ids": ["357", "358"]})
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.headers["Location"].endswith("/outfits/12"))
        user_id, data, item_ids = create.call_args.args
        self.assertEqual(user_id, OWNER_ID)
        self.assertEqual(data["name"], "Office Monday")
        self.assertTrue(data["is_public"])
        self.assertFalse(data["is_favorite"])
        self.assertEqual(item_ids, [357, 358])

    @patch("routes.outfits.outfit_repo.create_outfit")
    def test_create_rejects_too_many_items(self, create):
        self.login()
        response = self.client.post("/outfits/new", data={
            "name": "Big", "item_ids": [str(i) for i in range(1, 22)]})
        self.assertEqual(response.status_code, 422)
        self.assertIn("at most 20 items", response.get_data(as_text=True))
        create.assert_not_called()

    @patch("routes.outfits.outfit_repo.create_outfit",
           side_effect=OutfitRuleError("One of the selected items does not belong to you."))
    def test_create_with_foreign_item_is_rolled_back(self, create):
        self.login()
        response = self.client.post("/outfits/new", data={"name": "X", "item_ids": ["1"]})
        self.assertEqual(response.status_code, 422)
        self.assertIn("does not belong to you", response.get_data(as_text=True))

    @patch("routes.outfits.outfit_repo.create_outfit",
           side_effect=unique_violation("outfit"))
    def test_create_duplicate_name(self, create):
        self.login()
        response = self.client.post("/outfits/new", data={"name": "Office", "item_ids": ["1"]})
        self.assertEqual(response.status_code, 422)
        self.assertIn("You already have an outfit named", response.get_data(as_text=True))

    @patch("routes.outfits.outfit_repo.get_outfit")
    def test_private_outfit_of_another_user_is_hidden(self, get_outfit):
        get_outfit.return_value = make_outfit(user_id=OTHER_ID)
        self.login()
        self.assertEqual(self.client.get("/outfits/7").status_code, 404)

    @patch("routes.outfits.outfit_repo.get_outfit")
    def test_public_outfit_and_moderator_access(self, get_outfit):
        get_outfit.return_value = make_outfit(user_id=OTHER_ID, is_public=True)
        self.login()
        self.assertEqual(self.client.get("/outfits/7").status_code, 200)

        get_outfit.return_value = make_outfit(user_id=OTHER_ID)
        self.login(user_id=2, role="Content Moderator", permissions=MODERATOR)
        response = self.client.get("/outfits/7")
        self.assertEqual(response.status_code, 200)
        self.assertIn("Moderation note", response.get_data(as_text=True))

    @patch("routes.outfits.outfit_repo.update_outfit")
    @patch("routes.outfits.outfit_repo.get_outfit")
    def test_edit_of_another_users_outfit_is_forbidden(self, get_outfit, update):
        get_outfit.return_value = make_outfit(user_id=OTHER_ID)
        self.login()
        response = self.client.post("/outfits/7/edit", data={"name": "X", "item_ids": ["1"]})
        self.assertEqual(response.status_code, 403)
        update.assert_not_called()

    @patch("routes.outfits.outfit_repo.get_outfit", return_value=make_outfit())
    def test_edit_page_explains_effect_on_plans(self, get_outfit):
        self.login()
        with patch("routes.outfits.outfit_repo.count_plans", return_value=2):
            response = self.client.get("/outfits/7/edit")
        page = response.get_data(as_text=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn("used in 2 calendar plans", page)
        self.assertIn("keep the items that were actually worn", page)

    @patch("routes.outfits.outfit_repo.update_outfit", return_value=True)
    @patch("routes.outfits.outfit_repo.get_outfit", return_value=make_outfit())
    def test_edit_saves_changes(self, get_outfit, update):
        self.login()
        response = self.client.post("/outfits/7/edit",
                                    data={"name": "Office", "item_ids": ["357"]})
        self.assertEqual(response.status_code, 302)
        update.assert_called_once()
        self.assertEqual(update.call_args.args[:2], (7, OWNER_ID))

    @patch("routes.outfits.outfit_repo.delete_outfit", return_value=True)
    @patch("routes.outfits.outfit_repo.get_outfit", return_value=make_outfit())
    def test_delete_confirmation_and_delete(self, get_outfit, delete):
        self.login()
        with patch("routes.outfits.outfit_repo.count_plans", return_value=1):
            page = self.client.get("/outfits/7/delete").get_data(as_text=True)
        self.assertIn("1 calendar plan", page)
        response = self.client.post("/outfits/7/delete")
        self.assertEqual(response.status_code, 302)
        delete.assert_called_once_with(7, OWNER_ID)

    @patch("routes.outfits.outfit_repo.set_flag", return_value=True)
    @patch("routes.outfits.outfit_repo.get_outfit", return_value=make_outfit(is_favorite=True))
    def test_favorite_toggle(self, get_outfit, set_flag):
        self.login()
        self.client.post("/outfits/7/favorite")
        set_flag.assert_called_once_with(7, OWNER_ID, "is_favorite", False)

    @patch("routes.outfits.outfit_repo.public_outfits")
    def test_public_feed_paging(self, public_outfits):
        public_outfits.return_value = ([{
            "outfit_id": 7, "name": "Office Monday", "owner": "tester", "item_count": 2,
            "total_price": Decimal("399.80"), "created_at": datetime(2026, 12, 1),
            "previews": ["uploads/items/357.jpg", "uploads/items/358.png", None]}], 41)
        self.login()
        response = self.client.get("/outfits/public?page=abc")
        self.assertEqual(response.status_code, 200)
        public_outfits.assert_called_once_with(page=1)
        page = response.get_data(as_text=True)
        self.assertIn("Page 1 of 3", page)
        self.assertIn("/static/uploads/items/358.png", page)
        self.assertEqual(page.count('class="thumb nophoto"'), 1)

    @patch("routes.outfits.outfit_repo.get_outfit")
    def test_detail_shows_item_photos_and_placeholder(self, get_outfit):
        second = dict(make_outfit()["items"][0], item_id=358, name="Jeans", image_path=None)
        first = dict(make_outfit()["items"][0], image_path="uploads/items/357.jpg")
        get_outfit.return_value = make_outfit(items=[first, second])
        self.login()
        page = self.client.get("/outfits/7").get_data(as_text=True)
        self.assertIn("/static/uploads/items/357.jpg", page)
        self.assertEqual(page.count('class="thumb nophoto"'), 1)

    @patch("repositories.outfits.get_db_connection")
    def test_list_queries_fetch_first_photos_in_display_order(self, get_conn):
        from repositories import outfits as repo
        cur = get_conn.return_value.__enter__.return_value.cursor.return_value.__enter__.return_value
        cur.fetchall.return_value = []
        repo.list_user_outfits(OWNER_ID)
        sql, params = cur.execute.call_args.args
        self.assertIn("ARRAY_AGG(ci.image_path ORDER BY oi.display_order))[1:%s]", sql)
        self.assertEqual(params, (repo.PREVIEW_COUNT, OWNER_ID, False))
        repo.public_outfits(page=2)
        sql, params = cur.execute.call_args.args
        self.assertIn("ARRAY_AGG(ci.image_path ORDER BY oi.display_order))[1:%s]", sql)
        self.assertEqual(params, (repo.PREVIEW_COUNT, repo.PUBLIC_PAGE_SIZE, repo.PUBLIC_PAGE_SIZE))

    @patch("routes.outfits.outfit_repo.moderate_outfit", return_value=True)
    def test_moderation_rules(self, moderate):
        self.login()
        self.assertEqual(self.client.post("/outfits/7/moderate",
                                          data={"status": "hidden"}).status_code, 403)
        self.login(user_id=2, role="Content Moderator", permissions=MODERATOR)
        self.assertEqual(self.client.post("/outfits/7/moderate",
                                          data={"status": "deleted"}).status_code, 400)
        response = self.client.post("/outfits/7/moderate",
                                    data={"status": "hidden", "note": "Offensive name"})
        self.assertEqual(response.status_code, 302)
        moderate.assert_called_once_with(7, 2, "hidden", "Offensive name")

    @patch("routes.outfits.outfit_repo.outfits_with_item")
    @patch("routes.outfits.item_repo.get_item")
    def test_outfits_of_an_item_only_for_its_owner(self, get_item, outfits_with_item):
        get_item.return_value = {"item_id": 357, "user_id": OTHER_ID, "name": "Black shirt"}
        self.login()
        self.assertEqual(self.client.get("/items/357/outfits").status_code, 403)
        outfits_with_item.assert_not_called()


if __name__ == "__main__":
    unittest.main()
