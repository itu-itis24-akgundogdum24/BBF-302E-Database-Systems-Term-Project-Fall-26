"""Tests for scripts/setup_db.py. No database is needed: the connection is mocked."""

import runpy
import sys
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest import mock

import psycopg2.errors

SETUP_DB = runpy.run_path(
    str(Path(__file__).resolve().parent / "scripts" / "setup_db.py")
)


def fake_connection(fail_on=None):
    """A get_db_connection replacement that records the SQL files it runs."""
    executed = []
    cursor = mock.MagicMock()
    cursor.fetchone.return_value = (15,)

    def execute(sql):
        executed.append(sql)
        if fail_on is not None and fail_on in sql:
            raise psycopg2.errors.DuplicateTable("relation already exists")

    cursor.execute.side_effect = execute
    connection = mock.MagicMock()
    connection.cursor.return_value.__enter__.return_value = cursor

    @contextmanager
    def get_db_connection():
        yield connection

    return get_db_connection, executed


def run_main(*args, connection=None, missing=()):
    """Run main() with the given command line arguments and fakes."""
    globals_ = SETUP_DB["main"].__globals__
    patches = [
        mock.patch.object(sys, "argv", ["setup_db.py", *args]),
        mock.patch.dict(globals_, {"missing_seed_files": lambda: list(missing)}),
    ]
    if connection is not None:
        patches.append(mock.patch.dict(globals_, {"get_db_connection": connection}))
    run = mock.MagicMock(return_value=mock.Mock(returncode=0))
    patches.append(mock.patch("subprocess.run", run))
    for patch in patches:
        patch.start()
    try:
        with mock.patch("builtins.print") as printed:
            try:
                SETUP_DB["main"]()
                code = 0
            except SystemExit as exit_:
                code = exit_.code
    finally:
        for patch in reversed(patches):
            patch.stop()
    output = "\n".join(" ".join(map(str, c.args)) for c in printed.call_args_list)
    return code, output, run


class SetupDbTests(unittest.TestCase):
    def test_schema_files_exist_and_run_in_foreign_key_order(self):
        schema_dir = SETUP_DB["SCHEMA_DIR"]
        files = SETUP_DB["SCHEMA_FILES"]
        for name in (SETUP_DB["RESET_FILE"], *files):
            self.assertTrue((schema_dir / name).is_file(), name)
        # Tables must exist before the tables that reference them.
        order = [name[:2] for name in files]
        self.assertEqual(order, sorted(order))
        self.assertLess(files.index("02_category.sql"),
                        files.index("02_category_cycle_trigger.sql"))

    def test_without_reset_the_drop_script_is_not_run(self):
        connection, executed = fake_connection()
        code, output, _ = run_main(connection=connection)
        self.assertEqual(code, 0)
        self.assertEqual(len(executed), len(SETUP_DB["SCHEMA_FILES"]) + 1)
        self.assertNotIn("DROP TABLE", executed[0])
        self.assertIn("Schema ready: 15 tables.", output)

    def test_reset_runs_the_drop_script_first(self):
        connection, executed = fake_connection()
        code, _, _ = run_main("--reset", connection=connection)
        self.assertEqual(code, 0)
        self.assertIn("DROP TABLE", executed[0])
        self.assertEqual(len(executed), len(SETUP_DB["SCHEMA_FILES"]) + 2)

    def test_existing_tables_fail_with_a_reset_hint(self):
        connection, _ = fake_connection(fail_on="CREATE TABLE Role")
        code, output, _ = run_main(connection=connection)
        self.assertEqual(code, 1)
        self.assertIn("rolled back", output)
        self.assertIn("Use --reset", output)

    def test_seed_stops_before_the_database_when_a_csv_is_missing(self):
        connection = mock.MagicMock(side_effect=AssertionError("database used"))
        missing = [SETUP_DB["PROJECT_ROOT"] / "seed" / "customers.csv"]
        code, output, run = run_main("--reset", "--seed",
                                     connection=connection, missing=missing)
        self.assertEqual(code, "Nothing was changed.")
        self.assertIn("customers.csv", output)
        connection.assert_not_called()
        run.assert_not_called()

    def test_seed_runs_the_seed_runner_after_the_schema(self):
        connection, _ = fake_connection()
        code, _, run = run_main("--reset", "--seed", connection=connection)
        self.assertEqual(code, 0)
        command = run.call_args.args[0]
        self.assertTrue(command[1].endswith("run_all.py"))


if __name__ == "__main__":
    unittest.main()
