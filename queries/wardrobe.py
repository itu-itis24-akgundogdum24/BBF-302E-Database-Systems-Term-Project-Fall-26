from pathlib import Path


_SUMMARY_SQL_PATH = Path(__file__).with_name("wardrobe_summary.sql")


def get_wardrobe_summary(connection, user_id):
    summary_sql = _SUMMARY_SQL_PATH.read_text(encoding="utf-8")
    with connection.cursor() as cursor:
        cursor.execute(summary_sql, (user_id,))
        columns = [column.name for column in cursor.description]
        return [dict(zip(columns, row)) for row in cursor.fetchall()]
