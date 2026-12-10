"""Seed "User" and RoleAssignment from real, anonymized customer records.

Responsible: Giray Saygı
Source: Kaggle, "H&M Personalized Fashion Recommendations" competition,
file customers.csv (about 1.37 million anonymized H&M customers):
https://www.kaggle.com/competitions/h-and-m-personalized-fashion-recommendations/data
Put the file at seed/customers.csv (ignored by Git), or set HM_CUSTOMERS_CSV.

How the data is made (Milestone 3, Section 4):
  * 200 customers who have an age are sampled with a fixed random seed,
    so every team member gets the same users.
  * username / e-mail come from the real (hashed) customer_id:
    hm_<first 10 characters>, hm_<...>@customers.hm.example.
    The dataset has no names or e-mail addresses (privacy), and
    .example is a domain reserved for examples.
  * is_active comes from club_member_status: ACTIVE -> TRUE,
    PRE-CREATE / LEFT CLUB -> FALSE.
  * The dataset has no sign-up date, so created_at is derived from the
    customer_id (a fixed day in the last two years).
  * Passwords are random and unknown; only the three demo accounts below
    have a known password, for the demo.
  * Every user gets an initial RoleAssignment row; the admin and the
    moderators also get a second row ("promoted by demo_admin"), so the
    role history is not empty.
  * The script starts with TRUNCATE "User" RESTART IDENTITY CASCADE, so it
    can be re-run; CASCADE also empties every table that references users,
    so run the other seeds after this one (seed/run_all.py does that).

Run from the project folder:
    python seed/seed_users.py
"""

import csv
import os
import random
import secrets
import sys
from datetime import datetime, timedelta, timezone

import bcrypt
from dotenv import load_dotenv

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PROJECT_ROOT)
load_dotenv(os.path.join(PROJECT_ROOT, ".env"))

from db import get_db_connection  # noqa: E402

SEED = 302
SAMPLE_SIZE = 200
ADMINS_IN_SAMPLE = 1
MODERATORS_IN_SAMPLE = 4
DEFAULT_CSV = os.path.join(PROJECT_ROOT, "seed", "customers.csv")

# Fixed demo accounts. Their ids are 1, 2, 3 (other seeds and DEV_USER_ID
# rely on that), so they are inserted first.
DEMO_PASSWORD = "DataBee123!"
DEMO_ACCOUNTS = [
    ("demo_admin", "demo_admin@databee.test", "Admin"),
    ("demo_moderator", "demo_moderator@databee.test", "Content Moderator"),
    ("demo_user", "demo_user@databee.test", "Registered User"),
]


def bcrypt_hash(password):
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt(10)).decode("utf-8")


def read_sample(path, size, rng):
    """Reservoir-sample `size` usable customers without loading the whole file."""
    sample, seen = [], 0
    with open(path, newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        missing = {"customer_id", "club_member_status", "age"} - set(reader.fieldnames or [])
        if missing:
            sys.exit(f"{path} is not the H&M customers.csv (missing: {', '.join(sorted(missing))}).")
        for row in reader:
            customer_id = (row.get("customer_id") or "").strip().lower()
            age = (row.get("age") or "").strip()
            if len(customer_id) < 10 or not age.replace(".", "", 1).isdigit():
                continue
            if not 16 <= float(age) <= 99:
                continue
            record = (customer_id, (row.get("club_member_status") or "").strip().upper())
            seen += 1
            if len(sample) < size:
                sample.append(record)
            else:
                j = rng.randrange(seen)
                if j < size:
                    sample[j] = record
    if len(sample) < size:
        sys.exit(f"Only {len(sample)} usable customers in {path}; {size} are needed.")
    return sorted(sample)


def created_at_for(customer_id, now):
    days = int(customer_id[:6], 16) % 730 + 30   # 1 to 25 months ago
    return now - timedelta(days=days, minutes=int(customer_id[6:10], 16) % 1440)


def main():
    path = os.getenv("HM_CUSTOMERS_CSV") or DEFAULT_CSV
    if not os.path.exists(path):
        sys.exit(
            f"{path} not found.\nDownload customers.csv from "
            "https://www.kaggle.com/competitions/h-and-m-personalized-fashion-recommendations/data "
            "and put it at seed/customers.csv."
        )
    rng = random.Random(SEED)
    now = datetime.now(timezone.utc)
    customers = read_sample(path, SAMPLE_SIZE, rng)

    # (username, email, password_hash, role, is_active, created_at)
    rows = [(u, e, bcrypt_hash(DEMO_PASSWORD), role, True, now - timedelta(days=800))
            for u, e, role in DEMO_ACCOUNTS]
    active_seen = 0
    for customer_id, status in customers:
        is_active = status == "ACTIVE"
        role = "Registered User"
        if is_active and active_seen < ADMINS_IN_SAMPLE + MODERATORS_IN_SAMPLE:
            role = "Admin" if active_seen < ADMINS_IN_SAMPLE else "Content Moderator"
            active_seen += 1
        username = f"hm_{customer_id[:10]}"
        rows.append((username, f"{username}@customers.hm.example",
                     bcrypt_hash(secrets.token_urlsafe(16)), role, is_active,
                     created_at_for(customer_id, now)))

    with get_db_connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT role_name, role_id FROM Role")
        role_ids = dict(cur.fetchall())
        cur.execute('TRUNCATE "User" RESTART IDENTITY CASCADE')

        demo_admin_id = None
        for username, email, pw_hash, role, is_active, created_at in rows:
            cur.execute(
                """
                INSERT INTO "User" (username, email, password_hash, role_id,
                                    is_active, created_at, updated_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                RETURNING user_id
                """,
                (username, email, pw_hash, role_ids[role], is_active, created_at, created_at),
            )
            user_id = cur.fetchone()[0]
            if username == "demo_admin":
                demo_admin_id = user_id

            if role == "Registered User" or username == "demo_admin":
                cur.execute(
                    """
                    INSERT INTO RoleAssignment (user_id, role_id, assigned_by, assigned_at, reason)
                    VALUES (%s, %s, NULL, %s, 'Initial role')
                    """,
                    (user_id, role_ids[role], created_at),
                )
            else:
                promoted_at = created_at + timedelta(days=14)
                cur.execute(
                    """
                    INSERT INTO RoleAssignment (user_id, role_id, assigned_by, assigned_at,
                                                revoked_at, reason)
                    VALUES (%s, %s, NULL, %s, %s, 'Initial role')
                    """,
                    (user_id, role_ids["Registered User"], created_at, promoted_at),
                )
                cur.execute(
                    """
                    INSERT INTO RoleAssignment (user_id, role_id, assigned_by, assigned_at, reason)
                    VALUES (%s, %s, %s, %s, 'Promoted by admin')
                    """,
                    (user_id, role_ids[role], demo_admin_id, promoted_at),
                )

        cur.execute(
            """
            SELECT r.role_name, COUNT(*), COUNT(*) FILTER (WHERE u.is_active)
            FROM "User" u JOIN Role r ON r.role_id = u.role_id
            GROUP BY r.role_id, r.role_name ORDER BY r.role_id
            """
        )
        summary = cur.fetchall()

    for role, total, active in summary:
        print(f"{role:<18} {total:>4} users ({active} active)")
    print(f"Demo accounts demo_admin / demo_moderator / demo_user, password: {DEMO_PASSWORD}")


if __name__ == "__main__":
    main()
