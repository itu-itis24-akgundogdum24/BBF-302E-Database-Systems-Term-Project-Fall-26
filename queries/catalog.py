"""Parameterized raw SQL operations for categories and brands."""

_REFERENCE_TABLES = {
    "category": ("category", "category_id", 50),
    "brand": ("brand", "brand_id", 80),
    "season": ("season", "season_id", 20),
}


def _reference_resource(resource):
    try:
        return _REFERENCE_TABLES[resource]
    except KeyError as error:
        raise ValueError(f"Unsupported reference-data resource: {resource}") from error


def _rows_as_dicts(cursor):
    columns = [column.name for column in cursor.description]
    return [dict(zip(columns, row)) for row in cursor.fetchall()]


def list_reference_records(connection, resource, active_only=False):
    """List a full reference table; category rows include their parent name."""
    table, id_column, _ = _reference_resource(resource)
    if resource == "category":
        query = """
            SELECT c.category_id, c.parent_category_id, c.name,
                   p.name AS parent_name, c.is_active, c.created_at
            FROM category AS c
            LEFT JOIN category AS p ON p.category_id = c.parent_category_id
        """
        order_by = "ORDER BY p.name NULLS FIRST, c.name"
    elif resource == "brand":
        query = """
            SELECT brand_id, name, is_active, created_at
            FROM brand
        """
        order_by = "ORDER BY name"
    else:
        query = """
            SELECT season_id, name, is_active
            FROM season
        """
        order_by = "ORDER BY name"

    active_filter = "WHERE is_active = TRUE" if active_only and resource != "category" else ""
    if active_only and resource == "category":
        active_filter = "WHERE c.is_active = TRUE"

    with connection.cursor() as cursor:
        cursor.execute(f"{query} {active_filter} {order_by}")
        return _rows_as_dicts(cursor)


def list_active_categories(connection):
    return list_reference_records(connection, "category", active_only=True)


def list_active_brands(connection):
    return list_reference_records(connection, "brand", active_only=True)


def list_active_seasons(connection):
    return list_reference_records(connection, "season", active_only=True)


def create_reference_record(connection, resource, name, parent_category_id=None):
    """Create one allow-listed reference record and return its generated id."""
    table, id_column, _ = _reference_resource(resource)
    with connection.cursor() as cursor:
        if resource == "category":
            cursor.execute(
                """
                INSERT INTO category (name, parent_category_id)
                VALUES (%s, %s)
                RETURNING category_id
                """,
                (name, parent_category_id),
            )
        else:
            cursor.execute(
                f"INSERT INTO {table} (name) VALUES (%s) RETURNING {id_column}",
                (name,),
            )
        row = cursor.fetchone()
        return row[0] if row else None


def update_reference_record(
    connection, resource, record_id, name, parent_category_id=None
):
    table, id_column, _ = _reference_resource(resource)
    with connection.cursor() as cursor:
        if resource == "category":
            cursor.execute(
                """
                UPDATE category
                SET name = %s, parent_category_id = %s
                WHERE category_id = %s
                RETURNING category_id
                """,
                (name, parent_category_id, record_id),
            )
        else:
            cursor.execute(
                f"UPDATE {table} SET name = %s "
                f"WHERE {id_column} = %s RETURNING {id_column}",
                (name, record_id),
            )
        return cursor.fetchone()


def set_reference_active(connection, resource, record_id, is_active):
    table, id_column, _ = _reference_resource(resource)
    with connection.cursor() as cursor:
        cursor.execute(
            f"UPDATE {table} SET is_active = %s "
            f"WHERE {id_column} = %s RETURNING {id_column}",
            (is_active, record_id),
        )
        return cursor.fetchone()


def delete_reference_record(connection, resource, record_id):
    table, id_column, _ = _reference_resource(resource)
    with connection.cursor() as cursor:
        cursor.execute(
            f"DELETE FROM {table} WHERE {id_column} = %s RETURNING {id_column}",
            (record_id,),
        )
        return cursor.fetchone()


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
