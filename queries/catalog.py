"""Parameterized raw SQL operations for categories and brands."""


def create_category(connection, name, parent_category_id=None):
    with connection.cursor() as cursor:
        cursor.execute(
            """
            INSERT INTO category (name, parent_category_id)
            VALUES (%s, %s)
            RETURNING category_id
            """,
            (name, parent_category_id),
        )
        return cursor.fetchone()[0]


def list_categories(connection, include_inactive=False):
    with connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT category_id, parent_category_id, name, is_active, created_at
            FROM category
            WHERE (%s OR is_active = TRUE)
            ORDER BY parent_category_id NULLS FIRST, name
            """,
            (include_inactive,),
        )
        return cursor.fetchall()


def update_category(connection, category_id, name, parent_category_id=None):
    with connection.cursor() as cursor:
        cursor.execute(
            """
            UPDATE category
            SET name = %s, parent_category_id = %s
            WHERE category_id = %s
            RETURNING category_id
            """,
            (name, parent_category_id, category_id),
        )
        return cursor.fetchone()


def deactivate_category(connection, category_id):
    with connection.cursor() as cursor:
        cursor.execute(
            """
            UPDATE category
            SET is_active = FALSE
            WHERE category_id = %s AND is_active = TRUE
            RETURNING category_id
            """,
            (category_id,),
        )
        return cursor.fetchone()


def create_brand(connection, name):
    with connection.cursor() as cursor:
        cursor.execute(
            """
            INSERT INTO brand (name)
            VALUES (%s)
            RETURNING brand_id
            """,
            (name,),
        )
        return cursor.fetchone()[0]


def list_brands(connection, include_inactive=False):
    with connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT brand_id, name, is_active, created_at
            FROM brand
            WHERE (%s OR is_active = TRUE)
            ORDER BY name
            """,
            (include_inactive,),
        )
        return cursor.fetchall()


def update_brand(connection, brand_id, name):
    with connection.cursor() as cursor:
        cursor.execute(
            """
            UPDATE brand
            SET name = %s
            WHERE brand_id = %s
            RETURNING brand_id
            """,
            (name, brand_id),
        )
        return cursor.fetchone()


def deactivate_brand(connection, brand_id):
    with connection.cursor() as cursor:
        cursor.execute(
            """
            UPDATE brand
            SET is_active = FALSE
            WHERE brand_id = %s AND is_active = TRUE
            RETURNING brand_id
            """,
            (brand_id,),
        )
        return cursor.fetchone()
