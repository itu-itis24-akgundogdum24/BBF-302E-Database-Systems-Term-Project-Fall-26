"""Seed the "User" table with realistic sample accounts (Section 7, Milestone 2).

Creates 200 generated users (1 Admin, 4 Content Moderators, 195 Registered
Users) plus three fixed demo accounts, one per role. Roles themselves are
inserted by schema/01_role_user.sql.

Run from the project root, after the schema files:
    python -m seed.seed_users
"""

import random
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import bcrypt
from dotenv import load_dotenv
from faker import Faker

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))
load_dotenv(PROJECT_ROOT / ".env")

from db import get_db_connection  # noqa: E402  (needs DATABASE_URL loaded)

SEED = 302
DEMO_PASSWORD = "DataBee123!"
DEMO_ACCOUNTS = [
    ("demo_admin", "demo_admin@databee.test", "Admin"),
    ("demo_moderator", "demo_moderator@databee.test", "Content Moderator"),
    ("demo_user", "demo_user@databee.test", "Registered User"),
]
GENERATED_ROLES = ["Admin"] * 1 + ["Content Moderator"] * 4 + ["Registered User"] * 195


def bcrypt_hash(password):
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt(10)).decode("utf-8")


def main():
    fake = Faker()
    Faker.seed(SEED)
    random.seed(SEED)
    now = datetime.now(timezone.utc)

    rows = []
    for username, email, role in DEMO_ACCOUNTS:
        rows.append((username, email, bcrypt_hash(DEMO_PASSWORD), role, True, now))

    used_usernames = {r[0] for r in rows}
    for role in GENERATED_ROLES:
        username = fake.unique.user_name()[:30]
        while len(username) < 3 or username in used_usernames:
            username = fake.unique.user_name()[:30]
        used_usernames.add(username)
        email = f"{username}@{fake.free_email_domain()}"
        created_at = now - timedelta(days=random.randint(0, 730),
                                     minutes=random.randint(0, 1439))
        is_active = random.random() > 0.03  # about 3% deactivated accounts
        rows.append((username, email, bcrypt_hash(fake.password(length=12)),
                     role, is_active, created_at))

    with get_db_connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT role_name, role_id FROM Role")
        role_ids = dict(cur.fetchall())
        for username, email, pw_hash, role, is_active, created_at in rows:
            cur.execute(
                """
                INSERT INTO "User" (username, email, password_hash, role_id,
                                    is_active, created_at, updated_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT DO NOTHING
                """,
                (username, email, pw_hash, role_ids[role], is_active,
                 created_at, created_at),
            )
        cur.execute('SELECT COUNT(*) FROM "User"')
        total = cur.fetchone()[0]

    print(f'"User" table now has {total} rows. '
          f"Demo password for demo_* accounts: {DEMO_PASSWORD}")


if __name__ == "__main__":
    main()
