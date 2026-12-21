"""Tests for the connection pool helper in db.py (NFR-5, NFR-10).

The real SimpleConnectionPool is used; only psycopg2.connect is mocked, so no
PostgreSQL server is needed.
"""

import threading
import time
import unittest
from unittest.mock import MagicMock, patch

import db


class ConnectionPoolTests(unittest.TestCase):
    def setUp(self):
        for patcher in (
            patch.dict("os.environ", {"DATABASE_URL": "postgresql://test"}),
            patch("psycopg2.connect", side_effect=self.new_connection),
            patch.object(db, "_pool", None),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.connections = []

    def new_connection(self, *args, **kwargs):
        connection = MagicMock(closed=0)
        self.connections.append(connection)
        return connection

    def test_50_simultaneous_requests_share_10_connections(self):
        users = 50
        start = threading.Barrier(users)
        lock = threading.Lock()
        active = most_active = 0
        errors = []

        def request():
            nonlocal active, most_active
            start.wait()
            try:
                with db.get_db_connection():
                    with lock:
                        active += 1
                        most_active = max(most_active, active)
                    time.sleep(0.01)
                    with lock:
                        active -= 1
            except Exception as error:
                errors.append(error)

        threads = [threading.Thread(target=request, daemon=True) for _ in range(users)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=10)

        self.assertFalse(any(thread.is_alive() for thread in threads))
        self.assertEqual(errors, [])
        self.assertLessEqual(most_active, db.MAX_CONNECTIONS)

    def test_failed_blocks_roll_back_and_free_their_slot(self):
        # More failures than slots: a leaked slot would make this block hang.
        for _ in range(db.MAX_CONNECTIONS + 1):
            with self.assertRaises(ValueError):
                with db.get_db_connection():
                    raise ValueError("query failed")

        self.assertTrue(db._free_slots.acquire(blocking=False))
        db._free_slots.release()
        self.assertTrue(self.connections[0].rollback.called)
        self.connections[0].commit.assert_not_called()


if __name__ == "__main__":
    unittest.main()
