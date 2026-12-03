import unittest
from unittest.mock import MagicMock

from queries.catalog import (
    create_brand,
    create_category,
    deactivate_brand,
    deactivate_category,
    list_brands,
    list_categories,
    update_brand,
    update_category,
)


class CatalogQueryTests(unittest.TestCase):
    def setUp(self):
        self.connection = MagicMock()
        self.cursor = MagicMock()
        self.context = MagicMock()
        self.context.__enter__.return_value = self.cursor
        self.connection.cursor.return_value = self.context

    def test_create_category_uses_parameterized_values(self):
        self.cursor.fetchone.return_value = (42,)

        category_id = create_category(self.connection, "Shirts", 3)

        self.assertEqual(category_id, 42)
        sql, params = self.cursor.execute.call_args.args
        self.assertIn("VALUES (%s, %s)", sql)
        self.assertEqual(params, ("Shirts", 3))

    def test_list_categories_and_brands_parameterize_inactive_filter(self):
        list_categories(self.connection, include_inactive=True)
        category_sql, category_params = self.cursor.execute.call_args.args
        self.assertIn("WHERE (%s OR is_active = TRUE)", category_sql)
        self.assertEqual(category_params, (True,))

        list_brands(self.connection, include_inactive=False)
        brand_sql, brand_params = self.cursor.execute.call_args.args
        self.assertIn("WHERE (%s OR is_active = TRUE)", brand_sql)
        self.assertEqual(brand_params, (False,))

    def test_category_update_uses_parameterized_values(self):
        self.cursor.fetchone.return_value = (7,)

        result = update_category(self.connection, 7, "Tops", 3)

        self.assertEqual(result, (7,))
        sql, params = self.cursor.execute.call_args.args
        self.assertIn("UPDATE category", sql)
        self.assertEqual(params, ("Tops", 3, 7))

    def test_brand_create_and_update_use_parameterized_values(self):
        self.cursor.fetchone.side_effect = [(12,), (12,)]

        brand_id = create_brand(self.connection, "Example")
        updated = update_brand(self.connection, brand_id, "Updated Example")

        self.assertEqual(brand_id, 12)
        self.assertEqual(updated, (12,))
        create_sql, create_params = self.cursor.execute.call_args_list[0].args
        update_sql, update_params = self.cursor.execute.call_args_list[1].args
        self.assertIn("VALUES (%s)", create_sql)
        self.assertEqual(create_params, ("Example",))
        self.assertIn("UPDATE brand", update_sql)
        self.assertEqual(update_params, ("Updated Example", 12))

    def test_deactivation_uses_soft_delete(self):
        deactivate_category(self.connection, 7)

        sql, params = self.cursor.execute.call_args.args
        self.assertIn("SET is_active = FALSE", sql)
        self.assertNotIn("DELETE FROM", sql.upper())
        self.assertEqual(params, (7,))

    def test_brand_deactivation_uses_soft_delete(self):
        deactivate_brand(self.connection, 9)

        sql, params = self.cursor.execute.call_args.args
        self.assertIn("SET is_active = FALSE", sql)
        self.assertEqual(params, (9,))


if __name__ == "__main__":
    unittest.main()
