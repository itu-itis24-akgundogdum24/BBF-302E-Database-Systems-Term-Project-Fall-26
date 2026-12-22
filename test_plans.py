"""Tests for the outfit calendar, the wear records and the usage statistics.

Responsible: Mehmet Akgündoğdu. The repository is mocked, so no database is
needed:  python -m unittest -v test_plans
"""

import os
import unittest
from datetime import date, timedelta
from decimal import Decimal
from unittest.mock import patch

from psycopg2 import errors as pg_errors

from app import create_app

TODAY = date.today()
OUTFITS = [{"outfit_id": 1, "name": "Office Monday"}, {"outfit_id": 2, "name": "Weekend"}]
ITEMS = [{"item_id": 7, "name": "Black shirt", "purchase_date": date(2026, 1, 10)}]


def make_plan(**overrides):
    plan = {
        "plan_id": 5, "plan_date": TODAY, "status": "planned", "note": "Meeting",
        "outfit_id": 1, "outfit_name": "Office Monday", "item_count": 3, "logged_count": 0,
    }
    plan.update(overrides)
    return plan


def db_error(exc_class, constraint):
    """A psycopg2 error whose diag.constraint_name is set (it is read-only on
    the real class, so a small subclass stands in for it)."""
    class Diag:
        constraint_name = constraint

    class Error(exc_class):
        diag = Diag()

    return Error("test")


class PlansTestCase(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, {"DEV_USER_ID": "", "DATABASE_URL": ""})
        env.start()
        self.addCleanup(env.stop)

        self.app = create_app()
        self.app.config.update(TESTING=True, SECRET_KEY="test-secret")
        self.client = self.app.test_client()

    def login(self, user_id=3):
        with self.client.session_transaction() as session:
            session["user_id"] = user_id
            session["role"] = "Registered User"
            session["username"] = "tester"


@patch("routes.plans.plan_repo.list_recent_wears", return_value=[])
@patch("routes.plans.plan_repo.list_items", return_value=ITEMS)
@patch("routes.plans.plan_repo.list_outfits", return_value=OUTFITS)
@patch("routes.plans.plan_repo.list_plans")
class CalendarPageTests(PlansTestCase):
    def test_login_is_required(self, *mocks):
        response = self.client.get("/calendar")
        self.assertEqual(response.status_code, 302)
        self.assertIn("/login", response.headers["Location"])

    def test_page_lists_plans_of_the_month(self, list_plans, *mocks):
        list_plans.return_value = [make_plan(), make_plan(plan_id=6, status="worn")]
        self.login()
        response = self.client.get("/calendar")
        self.assertEqual(response.status_code, 200)
        text = response.get_data(as_text=True)
        self.assertIn("Office Monday", text)
        self.assertIn("2 plans", text)
        list_plans.assert_called_once()
        self.assertEqual(list_plans.call_args.args[0], 3)  # the session user only

    def test_bad_month_falls_back_to_this_month(self, list_plans, *mocks):
        list_plans.return_value = []
        self.login()
        response = self.client.get("/calendar?month=garbage")
        self.assertEqual(response.status_code, 200)
        first_day = list_plans.call_args.args[1]
        self.assertEqual(first_day, TODAY.replace(day=1))

    def test_month_outside_the_calendar_falls_back_to_this_month(self, list_plans, *mocks):
        list_plans.return_value = []
        self.login()
        for month in ("0001-01", "9999-12"):
            response = self.client.get(f"/calendar?month={month}")
            self.assertEqual(response.status_code, 200, month)
            self.assertEqual(list_plans.call_args.args[1], TODAY.replace(day=1))

    def test_future_plan_has_no_mark_as_worn_button(self, list_plans, *mocks):
        list_plans.return_value = [make_plan(plan_date=TODAY + timedelta(days=3))]
        self.login()
        month = (TODAY + timedelta(days=3)).strftime("%Y-%m")
        text = self.client.get(f"/calendar?month={month}").get_data(as_text=True)
        self.assertNotIn("Mark as worn", text)


@patch("routes.plans.plan_repo.list_recent_wears", return_value=[])
@patch("routes.plans.plan_repo.list_items", return_value=ITEMS)
@patch("routes.plans.plan_repo.list_outfits", return_value=OUTFITS)
@patch("routes.plans.plan_repo.list_plans", return_value=[])
class CreatePlanTests(PlansTestCase):
    def post(self, **fields):
        data = {"outfit_id": "1", "plan_date": TODAY.isoformat(), "note": "Meeting"}
        data.update(fields)
        return self.client.post("/calendar/plans", data=data)

    @patch("routes.plans.plan_repo.create_plan", return_value=9)
    def test_valid_plan_is_saved_and_redirects(self, create_plan, *mocks):
        self.login()
        response = self.post()
        self.assertEqual(response.status_code, 302)
        create_plan.assert_called_once_with(3, 1, TODAY, "Meeting")

    @patch("routes.plans.plan_repo.create_plan")
    def test_invalid_date_is_422_and_nothing_is_saved(self, create_plan, *mocks):
        self.login()
        for text in ("not-a-date", "9999-12-31"):
            response = self.post(plan_date=text)
            self.assertEqual(response.status_code, 422, text)
            self.assertIn("Enter a valid date", response.get_data(as_text=True))
        create_plan.assert_not_called()

    @patch("routes.plans.plan_repo.create_plan")
    def test_past_date_is_422_and_nothing_is_saved(self, create_plan, *mocks):
        self.login()
        response = self.post(plan_date=(TODAY - timedelta(days=1)).isoformat())
        self.assertEqual(response.status_code, 422)
        self.assertIn("cannot be planned for a past date", response.get_data(as_text=True))
        create_plan.assert_not_called()

    def test_date_picker_starts_today(self, *mocks):
        self.login()
        text = self.client.get("/calendar").get_data(as_text=True)
        self.assertIn(f'name="plan_date" required min="{TODAY.isoformat()}"', text)

    @patch("routes.plans.plan_repo.create_plan")
    def test_missing_outfit_is_422(self, create_plan, *mocks):
        self.login()
        response = self.post(outfit_id="")
        self.assertEqual(response.status_code, 422)
        create_plan.assert_not_called()

    @patch("routes.plans.plan_repo.create_plan")
    def test_too_long_note_is_422(self, create_plan, *mocks):
        self.login()
        self.assertEqual(self.post(note="x" * 256).status_code, 422)
        create_plan.assert_not_called()

    @patch("routes.plans.plan_repo.create_plan",
           side_effect=db_error(pg_errors.UniqueViolation, "outfitplan_outfit_id_plan_date_key"))
    def test_duplicate_outfit_on_the_same_date_is_422(self, create_plan, *mocks):
        self.login()
        response = self.post()
        self.assertEqual(response.status_code, 422)
        self.assertIn("already planned for that date", response.get_data(as_text=True))

    @patch("routes.plans.plan_repo.create_plan", return_value=None)
    def test_outfit_of_another_user_is_403(self, create_plan, *mocks):
        self.login()
        self.assertEqual(self.post().status_code, 403)


class PlanActionTests(PlansTestCase):
    @patch("routes.plans.plan_repo.get_plan", return_value=None)
    def test_unknown_or_foreign_plan_is_404(self, get_plan):
        self.login()
        for action in ("cancel", "delete", "worn"):
            response = self.client.post(f"/calendar/plans/5/{action}")
            self.assertEqual(response.status_code, 404, action)
        self.assertEqual(self.client.get("/calendar/plans/5/edit").status_code, 404)

    @patch("routes.plans.plan_repo.get_plan", return_value=make_plan())
    @patch("routes.plans.plan_repo.mark_plan_worn",
           return_value={"ok": True, "logged": 2, "items": 3})
    def test_mark_worn_reports_skipped_items(self, mark_plan_worn, get_plan):
        self.login()
        response = self.client.post("/calendar/plans/5/worn", follow_redirects=False)
        self.assertEqual(response.status_code, 302)
        mark_plan_worn.assert_called_once_with(3, 5)
        with self.client.session_transaction() as session:
            messages = [text for _, text in session["_flashes"]]
        self.assertIn("2 wear record(s) created", messages[0])
        self.assertIn("1 item(s) were skipped", messages[0])

    @patch("routes.plans.plan_repo.get_plan", return_value=make_plan(plan_date=TODAY + timedelta(days=2)))
    @patch("routes.plans.plan_repo.mark_plan_worn", return_value={"ok": False, "reason": "future"})
    def test_future_plan_cannot_be_marked_as_worn(self, mark_plan_worn, get_plan):
        self.login()
        self.client.post("/calendar/plans/5/worn")
        with self.client.session_transaction() as session:
            category, text = session["_flashes"][0]
        self.assertEqual(category, "error")
        self.assertIn("future", text)

    @patch("routes.plans.plan_repo.get_plan", return_value=make_plan())
    @patch("routes.plans.plan_repo.cancel_plan", return_value=True)
    @patch("routes.plans.plan_repo.delete_plan", return_value=True)
    def test_cancel_and_delete_use_the_session_user(self, delete_plan, cancel_plan, get_plan):
        self.login(user_id=8)
        self.client.post("/calendar/plans/5/cancel")
        self.client.post("/calendar/plans/5/delete")
        cancel_plan.assert_called_once_with(8, 5)
        delete_plan.assert_called_once_with(8, 5)

    @patch("routes.plans.plan_repo.get_plan", return_value=make_plan(status="worn"))
    @patch("routes.plans.plan_repo.update_plan")
    def test_worn_plan_cannot_be_edited(self, update_plan, get_plan):
        self.login()
        response = self.client.post("/calendar/plans/5/edit", data={
            "outfit_id": "1", "plan_date": TODAY.isoformat()})
        self.assertEqual(response.status_code, 302)
        update_plan.assert_not_called()

    @patch("routes.plans.plan_repo.list_outfits", return_value=OUTFITS)
    @patch("routes.plans.plan_repo.get_plan", return_value=make_plan())
    @patch("routes.plans.plan_repo.update_plan")
    def test_plan_cannot_be_moved_to_a_past_date(self, update_plan, get_plan, list_outfits):
        self.login()
        response = self.client.post("/calendar/plans/5/edit", data={
            "outfit_id": "1", "plan_date": (TODAY - timedelta(days=1)).isoformat()})
        self.assertEqual(response.status_code, 422)
        self.assertIn("cannot be planned for a past date", response.get_data(as_text=True))
        update_plan.assert_not_called()

    @patch("routes.plans.plan_repo.get_plan",
           return_value=make_plan(plan_date=TODAY - timedelta(days=4)))
    @patch("routes.plans.plan_repo.update_plan", return_value=5)
    def test_open_past_plan_may_keep_its_date(self, update_plan, get_plan):
        self.login()
        past = TODAY - timedelta(days=4)
        response = self.client.post("/calendar/plans/5/edit", data={
            "outfit_id": "2", "plan_date": past.isoformat(), "note": "Fixed"})
        self.assertEqual(response.status_code, 302)
        update_plan.assert_called_once_with(3, 5, 2, past, "Fixed")


@patch("routes.plans.plan_repo.list_recent_wears", return_value=[])
@patch("routes.plans.plan_repo.list_items", return_value=ITEMS)
@patch("routes.plans.plan_repo.list_outfits", return_value=OUTFITS)
@patch("routes.plans.plan_repo.list_plans", return_value=[])
class WearRecordTests(PlansTestCase):
    ITEM = {"item_id": 7, "name": "Black shirt", "purchase_date": date(2026, 1, 10)}

    def post(self, **fields):
        data = {"item_id": "7", "worn_date": TODAY.isoformat()}
        data.update(fields)
        return self.client.post("/calendar/wear", data=data)

    @patch("routes.plans.plan_repo.get_item_for_wear", return_value=ITEM)
    @patch("routes.plans.plan_repo.record_wear", return_value=11)
    def test_valid_wear_is_saved(self, record_wear, get_item, *mocks):
        self.login()
        self.assertEqual(self.post().status_code, 302)
        record_wear.assert_called_once_with(3, 7, TODAY)

    @patch("routes.plans.plan_repo.get_item_for_wear", return_value=ITEM)
    @patch("routes.plans.plan_repo.record_wear")
    def test_future_date_is_422(self, record_wear, get_item, *mocks):
        self.login()
        response = self.post(worn_date=(TODAY + timedelta(days=1)).isoformat())
        self.assertEqual(response.status_code, 422)
        self.assertIn("cannot be in the future", response.get_data(as_text=True))
        record_wear.assert_not_called()

    @patch("routes.plans.plan_repo.get_item_for_wear", return_value=ITEM)
    @patch("routes.plans.plan_repo.record_wear")
    def test_date_before_purchase_is_422(self, record_wear, get_item, *mocks):
        self.login()
        response = self.post(worn_date="2026-01-09")
        self.assertEqual(response.status_code, 422)
        self.assertIn("before its purchase date", response.get_data(as_text=True))
        record_wear.assert_not_called()

    @patch("routes.plans.plan_repo.get_item_for_wear", return_value=ITEM)
    @patch("routes.plans.plan_repo.record_wear",
           side_effect=db_error(pg_errors.UniqueViolation, "wearlog_item_id_worn_date_key"))
    def test_same_item_twice_on_one_day_is_422(self, record_wear, get_item, *mocks):
        self.login()
        response = self.post()
        self.assertEqual(response.status_code, 422)
        self.assertIn("already recorded as worn", response.get_data(as_text=True))

    @patch("routes.plans.plan_repo.get_item_for_wear", return_value=None)
    def test_item_of_another_user_is_403(self, get_item, *mocks):
        self.login()
        self.assertEqual(self.post().status_code, 403)

    @patch("routes.plans.plan_repo.delete_wear", return_value=False)
    def test_removing_a_foreign_record_is_404(self, delete_wear, *mocks):
        self.login()
        self.assertEqual(self.client.post("/calendar/wear/4/delete").status_code, 404)


class UsageStatsTests(PlansTestCase):
    @patch("routes.plans.plan_repo.unworn_items",
           return_value=([{"item_id": 2, "name": "Old coat", "price": Decimal("900.00"),
                           "last_worn": None}], 1))
    @patch("routes.plans.plan_repo.wear_stats")
    def test_page_shows_q05_and_q06(self, wear_stats, unworn_items):
        wear_stats.side_effect = lambda user_id, order, limit=5: [{
            "item_id": 1, "name": f"{order} worn shirt", "price": Decimal("300.00"),
            "wear_count": 3, "cost_per_wear": Decimal("100.00")}]
        self.login()
        response = self.client.get("/stats/usage")
        text = response.get_data(as_text=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn("most worn shirt", text)
        self.assertIn("least worn shirt", text)
        self.assertIn("100.00", text)
        self.assertIn("Never worn", text)

    def test_login_is_required(self):
        self.assertEqual(self.client.get("/stats/usage").status_code, 302)


if __name__ == "__main__":
    unittest.main()
