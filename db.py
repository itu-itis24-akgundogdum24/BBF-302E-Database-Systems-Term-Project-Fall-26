import os
import threading
from contextlib import contextmanager

from psycopg2.pool import SimpleConnectionPool

MAX_CONNECTIONS = 10

_pool = None
_pool_lock = threading.Lock()
# An empty SimpleConnectionPool raises PoolError at once. The semaphore makes
# extra requests wait for a free connection instead (NFR-10). Do not open a
# second get_db_connection() block inside another one: it would use two slots.
_free_slots = threading.BoundedSemaphore(MAX_CONNECTIONS)


def _get_pool():
    global _pool

    if _pool is None:
        with _pool_lock:
            if _pool is None:
                database_url = os.getenv("DATABASE_URL")
                if not database_url:
                    raise RuntimeError("DATABASE_URL must be set")
                _pool = SimpleConnectionPool(
                    minconn=1,
                    maxconn=MAX_CONNECTIONS,
                    dsn=database_url,
                )

    return _pool


@contextmanager
def get_db_connection():
    pool = _get_pool()
    with _free_slots:
        with _pool_lock:
            connection = pool.getconn()

        try:
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            with _pool_lock:
                pool.putconn(connection)
