"""Verify key M3 constraints using temporary fixtures and roll back all test data."""

import sys
import uuid
from pathlib import Path

import bcrypt

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from dotenv import load_dotenv
from psycopg2 import errors as pg_errors

load_dotenv(PROJECT_ROOT / ".env")

from db import get_db_connection  # noqa: E402


def _show_database_error(label, error, expected_constraint):
    constraint = error.diag.constraint_name
    if expected_constraint and constraint != expected_constraint:
        raise AssertionError(
            f"{label}: expected constraint {expected_constraint}, got {constraint}"
        )
    print(
        f"PASS {label}: PostgreSQL {error.__class__.__name__} "
        f"(SQLSTATE {error.pgcode}, constraint {constraint}): {error.diag.message_primary}"
    )


def _expect_error(cursor, savepoint, operation, expected_error, constraint):
    cursor.execute(f"SAVEPOINT {savepoint}")
    try:
        operation()
    except expected_error as error:
        _show_database_error(savepoint, error, constraint)
        cursor.execute(f"ROLLBACK TO SAVEPOINT {savepoint}")
        cursor.execute(f"RELEASE SAVEPOINT {savepoint}")
        return
    cursor.execute(f"ROLLBACK TO SAVEPOINT {savepoint}")
    cursor.execute(f"RELEASE SAVEPOINT {savepoint}")
    raise AssertionError(f"{savepoint}: expected {expected_error.__name__}")


def _create_fixture_item(cursor):
    suffix = uuid.uuid4().hex[:12]
    cursor.execute(
        "SELECT role_id FROM Role WHERE role_name = %s",
        ("Registered User",),
    )
    role_row = cursor.fetchone()
    if role_row is None:
        cursor.execute(
            """
            INSERT INTO Role (role_name, description)
            VALUES (%s, %s)
            RETURNING role_id
            """,
            ("Registered User", "Temporary constraint-test role."),
        )
        role_id = cursor.fetchone()[0]
    else:
        role_id = role_row[0]

    cursor.execute('SELECT user_id FROM "User" ORDER BY user_id LIMIT 1')
    user_row = cursor.fetchone()
    if user_row is None:
        username = f"m3_verify_{suffix}"
        email = f"{username}@databee.test"
        password_hash = bcrypt.hashpw(
            uuid.uuid4().hex.encode("utf-8"),
            bcrypt.gensalt(rounds=10),
        ).decode("utf-8")
        cursor.execute(
            """
            INSERT INTO "User" (role_id, username, email, password_hash)
            VALUES (%s, %s, %s, %s)
            RETURNING user_id
            """,
            (role_id, username, email, password_hash),
        )
        user_id = cursor.fetchone()[0]
    else:
        user_id = user_row[0]

    cursor.execute(
        "INSERT INTO Category (name) VALUES (%s) RETURNING category_id",
        (f"m3_fixture_{suffix}",),
    )
    category_id = cursor.fetchone()[0]
    cursor.execute(
        "INSERT INTO Color (name, hex_code) VALUES (%s, %s) RETURNING color_id",
        (f"M3 color {suffix}", "#123456"),
    )
    color_id = cursor.fetchone()[0]
    cursor.execute(
        "INSERT INTO Season (name) VALUES (%s) RETURNING season_id",
        (f"M3S{suffix}",),
    )
    season_id = cursor.fetchone()[0]
    cursor.execute(
        "INSERT INTO Occasion (name) VALUES (%s) RETURNING occasion_id",
        (f"M3 occasion {suffix}",),
    )
    occasion_id = cursor.fetchone()[0]
    cursor.execute(
        """
        INSERT INTO ClothingItem (
            user_id, category_id, color_id, season_id, occasion_id, name
        )
        VALUES (%s, %s, %s, %s, %s, %s)
        RETURNING item_id
        """,
        (
            user_id,
            category_id,
            color_id,
            season_id,
            occasion_id,
            f"M3 verification item {suffix}",
        ),
    )
    return cursor.fetchone()[0], category_id


def _verify_category_restrict(cursor, category_id):
    def delete_used_category():
        cursor.execute(
            "DELETE FROM Category WHERE category_id = %s",
            (category_id,),
        )

    _expect_error(
        cursor,
        "category_restrict_test",
        delete_used_category,
        pg_errors.ForeignKeyViolation,
        "clothingitem_category_id_fkey",
    )


def _verify_category_checks(cursor, category_id):
    def set_self_parent():
        cursor.execute(
            "UPDATE Category SET parent_category_id = %s WHERE category_id = %s",
            (category_id, category_id),
        )

    _expect_error(
        cursor,
        "category_self_parent_test",
        set_self_parent,
        pg_errors.CheckViolation,
        "category_not_own_parent",
    )

    fixture_savepoint = "category_cycle_fixture"
    cursor.execute(f"SAVEPOINT {fixture_savepoint}")
    suffix = uuid.uuid4().hex[:12]
    cursor.execute(
        "INSERT INTO Category (name) VALUES (%s) RETURNING category_id",
        (f"m3_cycle_a_{suffix}",),
    )
    category_a = cursor.fetchone()[0]
    cursor.execute(
        """
        INSERT INTO Category (name, parent_category_id)
        VALUES (%s, %s)
        RETURNING category_id
        """,
        (f"m3_cycle_b_{suffix}", category_a),
    )
    category_b = cursor.fetchone()[0]

    def create_two_node_cycle():
        cursor.execute(
            "UPDATE Category SET parent_category_id = %s WHERE category_id = %s",
            (category_b, category_a),
        )

    _expect_error(
        cursor,
        "category_cycle_test",
        create_two_node_cycle,
        pg_errors.CheckViolation,
        "category_no_hierarchy_cycle",
    )
    cursor.execute(f"ROLLBACK TO SAVEPOINT {fixture_savepoint}")
    cursor.execute(f"RELEASE SAVEPOINT {fixture_savepoint}")


def _insert_test_brand(cursor, suffix):
    cursor.execute(
        "INSERT INTO Brand (name) VALUES (%s) RETURNING brand_id",
        (f"M3 Verify {suffix}",),
    )
    return cursor.fetchone()[0]


def _verify_brand_set_null(cursor, item_id):
    cursor.execute("SAVEPOINT brand_set_null_test")
    brand_id = _insert_test_brand(cursor, uuid.uuid4().hex[:12])
    cursor.execute(
        "UPDATE ClothingItem SET brand_id = %s WHERE item_id = %s",
        (brand_id, item_id),
    )
    cursor.execute("DELETE FROM Brand WHERE brand_id = %s", (brand_id,))
    cursor.execute(
        "SELECT brand_id FROM ClothingItem WHERE item_id = %s",
        (item_id,),
    )
    actual_brand_id = cursor.fetchone()[0]
    if actual_brand_id is not None:
        raise AssertionError("ON DELETE SET NULL did not clear ClothingItem.brand_id")
    print("PASS brand_set_null_test: DELETE succeeded; ClothingItem.brand_id is NULL.")
    cursor.execute("ROLLBACK TO SAVEPOINT brand_set_null_test")
    cursor.execute("RELEASE SAVEPOINT brand_set_null_test")


def _verify_deactivated_dropdown(cursor, item_id):
    cursor.execute("SAVEPOINT inactive_dropdown_test")
    brand_id = _insert_test_brand(cursor, uuid.uuid4().hex[:12])
    cursor.execute(
        "UPDATE ClothingItem SET brand_id = %s WHERE item_id = %s",
        (brand_id, item_id),
    )
    cursor.execute("UPDATE Brand SET is_active = FALSE WHERE brand_id = %s", (brand_id,))
    cursor.execute(
        "SELECT brand_id FROM Brand WHERE brand_id = %s AND is_active = TRUE",
        (brand_id,),
    )
    dropdown_record = cursor.fetchone()
    cursor.execute(
        "SELECT brand_id FROM ClothingItem WHERE item_id = %s",
        (item_id,),
    )
    retained_brand_id = cursor.fetchone()[0]
    if dropdown_record is not None or retained_brand_id != brand_id:
        raise AssertionError(
            "Inactive brand should be absent from active choices and retained by the item."
        )
    print(
        "PASS inactive_dropdown_test: inactive brand is absent from the active "
        "dropdown query; existing ClothingItem.brand_id is retained."
    )
    cursor.execute("ROLLBACK TO SAVEPOINT inactive_dropdown_test")
    cursor.execute("RELEASE SAVEPOINT inactive_dropdown_test")


def _verify_brand_unique(cursor):
    savepoint = "brand_unique_test"
    cursor.execute(f"SAVEPOINT {savepoint}")
    name = f"M3 Duplicate {uuid.uuid4().hex}"
    cursor.execute("INSERT INTO Brand (name) VALUES (%s)", (name,))

    def insert_duplicate():
        cursor.execute("INSERT INTO Brand (name) VALUES (%s)", (name,))

    _expect_error(
        cursor,
        savepoint,
        insert_duplicate,
        pg_errors.UniqueViolation,
        "brand_name_key",
    )


def main():
    with get_db_connection() as connection:
        try:
            with connection.cursor() as cursor:
                item_id, category_id = _create_fixture_item(cursor)
                _verify_category_restrict(cursor, category_id)
                _verify_category_checks(cursor, category_id)
                _verify_brand_set_null(cursor, item_id)
                _verify_deactivated_dropdown(cursor, item_id)
                _verify_brand_unique(cursor)
        finally:
            connection.rollback()
    print("All verification transactions were rolled back; no test rows remain.")


if __name__ == "__main__":
    main()
