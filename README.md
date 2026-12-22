# DataBee - Personal Wardrobe & Outfit Planner

The application uses Flask and PostgreSQL. Database access is implemented with
parameterized raw SQL through `psycopg2`; the project does not use an ORM.

## Local setup

1. Create and activate a virtual environment:

   ```powershell
   python -m venv .venv
   .venv\Scripts\Activate.ps1
   ```

2. Install dependencies and create your local environment file:

   ```powershell
   pip install -r requirements.txt
   Copy-Item .env.example .env
   ```

3. Edit `.env` with your PostgreSQL connection URL and a private Flask secret
   key. For example, generate a secret with:

   ```powershell
   python -c "import secrets; print(secrets.token_hex(32))"
   ```

4. Start the application:

   ```powershell
   python app.py
   ```

The `GET /health` endpoint returns HTTP 200 when PostgreSQL is reachable and
HTTP 503 when the database connection check fails.

## Database setup

1. Create the database once (pgAdmin or terminal):

   ```powershell
   psql -U postgres -c "CREATE DATABASE databee;"
   ```

2. Create the tables. The quickest way is one command; it runs every schema
   file below in order inside **one transaction** (if a file fails, nothing is
   created) and does not need `psql` on the PATH:

   ```powershell
   python scripts/setup_db.py                  # empty database
   python scripts/setup_db.py --reset          # drop all DataBee tables first (deletes data)
   python scripts/setup_db.py --reset --seed   # ... then load the sample data (step 3)
   ```

   `--seed` first checks that `seed/styles.csv` and `seed/customers.csv`
   exist and stops without changing anything if one is missing.

   The same files can also be run by hand **in number order**. Each file
   creates the tables of one team member; later files reference tables
   created by earlier ones:

   ```powershell
   psql -U postgres -d databee -f schema/01_role_user.sql
   psql -U postgres -d databee -f schema/02_category.sql
   psql -U postgres -d databee -f schema/02_category_cycle_trigger.sql
   psql -U postgres -d databee -f schema/02_brand.sql
   psql -U postgres -d databee -f schema/02_season.sql
   psql -U postgres -d databee -f schema/03_color_occasion.sql
   psql -U postgres -d databee -f schema/04_clothing_item.sql
   psql -U postgres -d databee -f schema/05_outfit.sql
   psql -U postgres -d databee -f schema/06_plan_wearlog.sql
   psql -U postgres -d databee -f schema/07_role_permissions.sql
   psql -U postgres -d databee -f schema/08_wearlog_rules.sql
   ```

   `USER` is a reserved word in PostgreSQL, so the user table is the quoted
   identifier `"User"`. Foreign keys to it must be written as
   `REFERENCES "User"(user_id)`.

   `schema/00_drop_all.sql` is a destructive reset script: it drops all
   project tables and their trigger functions. Do not run it
   against a database whose data you need to keep.

3. Load sample data (run from the project root, after all schema files):

   ```powershell
   python seed/run_all.py
   ```

   The runner populates the sample tables in foreign-key order and prints
   their final row counts. The user seed needs `seed/customers.csv` (see
   "Users, roles and permissions" below). It creates 200 users from real,
   anonymized H&M customer records and three demo accounts (`demo_admin`,
   `demo_moderator`, `demo_user`) with the password `DataBee123!`.

   The seeds use fixed random seeds, so every fresh
   `python scripts/setup_db.py --reset --seed` gives the same counts
   (about 1.5 minutes):

   | Table | Rows | Table | Rows |
   |-------|-----:|-------|-----:|
   | Role | 3 | Color | 46 |
   | "User" | 203 | Occasion | 7 |
   | Permission | 7 | ClothingItem | 8,327 |
   | RolePermission | 11 | Outfit | 480 |
   | RoleAssignment | 209 | OutfitItem | 1,372 |
   | Category | 34 | OutfitPlan | 397 |
   | Brand | 80 | WearLog | 982 |
   | Season | 4 | **Total** | **12,162** |

## Pages

| Route | Description |
|-------|-------------|
| `GET /health` | Database connection check (200 / 503) |
| `GET /` | Wardrobe when logged in, otherwise the login page |
| `GET, POST /register` | Create an account (Registered User + first RoleAssignment, one transaction) |
| `GET, POST /login`, `POST /logout` | Log in with username or e-mail; log out |
| `GET /profile` | Own profile and role history; `POST /profile/email`, `/profile/password`, `/profile/delete` |
| `GET /admin/users` | Admin: users with search, role and status filters, paging |
| `GET /admin/users/<id>` | Admin: user detail, role history; `POST .../role`, `.../active`, `GET, POST .../delete` |
| `GET /admin/stats` | Admin: Q-07 role statistics and the permission matrix |
| `GET /items` | The logged-in user's wardrobe with filters, sorting and paging (Q-02) |
| `GET, POST /items/new` | Add a clothing item with an optional photo |
| `GET /items/<id>` | Item details |
| `GET, POST /items/<id>/edit` | Edit an item / replace or remove its photo |
| `GET, POST /items/<id>/delete` | Confirm and delete an item (lists the outfits that contain it) |
| `GET, POST /colors` | Color palette with usage statistics (Q-08); moderators add, edit and deactivate colors, admins delete unused ones |
| `GET /catalog` | Category, Brand and Season management (`manage_reference_data`: moderators and admins); `POST /catalog/<resource>/create`, `.../<id>/update`, `.../<id>/active`; `.../<id>/delete` needs `delete_reference_data` (admins) |
| `GET /wardrobe/summary` | Logged-in user's Q-01 wardrobe summary (HTML); `?format=json` returns JSON |
| `GET /outfits` | The logged-in user's outfits (`?favorites=1` for favorites only) |
| `GET, POST /outfits/new` | Create an outfit and its items in one transaction |
| `GET /outfits/<id>` | Outfit details; `GET, POST .../edit`, `GET, POST .../delete`, `POST .../favorite`, `POST .../visibility` |
| `GET /outfits/public` | Public outfit feed (Q-04); hidden outfits are not listed |
| `GET /items/<id>/outfits` | The user's outfits that contain an item (Q-03) |
| `POST /outfits/<id>/moderate` | Moderator: hide, remove or restore an outfit (`moderate_outfits`) |

## Project layout

| Path | Contents |
|------|----------|
| `schema/` | `CREATE TABLE` files, numbered in foreign-key order |
| `queries/` | Raw SQL for CRUD operations and the complex queries (Q-01 ... Q-08) |
| `repositories/` | Data-access functions (parameterized raw SQL) used by the routes |
| `seed/` | Sample-data scripts |
| `templates/` | Jinja templates |

## Wardrobe items and color palette (Hasan Basri Ayvat)

| File | Contents |
|------|----------|
| `schema/03_color_occasion.sql`, `schema/04_clothing_item.sql` | Color, Occasion and ClothingItem tables |
| `seed/kaggle_styles.py` | Shared helper that reads and cleans the Kaggle `styles.csv` (anyone can import it) |
| `seed/03_colors_occasions.py` | Color (from `baseColour`, hand-picked hex codes) and Occasion (from `usage`) |
| `seed/04_clothing_items.py` | About 8,500 sampled items; `demo_user` gets 1,000 items as the NFR-3 stress test |
| `repositories/clothing_items.py`, `repositories/colors.py` | Parameterized raw SQL used by the pages |
| `routes/items.py`, `templates/items/` | The `/items` and `/colors` pages (Flask blueprint) |
| `crud/hasan_crud.sql` | ClothingItem / Color / Occasion CRUD with example values |
| `queries/q02_wardrobe_search.sql`, `queries/q08_color_usage.sql` | Q-02 and Q-08 |

Data: download the Kaggle
[Fashion Product Images (Small)](https://www.kaggle.com/datasets/paramaggarwal/fashion-product-images-small)
dataset, put `styles.csv` at `seed/styles.csv` and (optionally) the `images/`
folder at `seed/images/`. Both are ignored by Git. Then run the seed scripts
in order; Category, Brand, and Season must be loaded before ClothingItem.

## Category, Brand and Season (Mehmet Ali Türkoğlu)

The `schema/02_category.sql`, `schema/02_brand.sql`, and `schema/02_season.sql`
files define the reference tables. They must be created after Role/User and
before ClothingItem. PostgreSQL 15 or newer is required for the Category
constraint `UNIQUE NULLS NOT DISTINCT`.

The shared `seed/kaggle_loader.py` pandas loader skips malformed CSV records,
keeps Apparel, Footwear and Accessories, removes rows missing season, usage or
base colour, and normalizes Fall to Autumn. `seed/load_reference_data.py`
loads those top-level categories and subcategories, curated brand matches,
and Spring, Summer, Autumn and Winter using idempotent parameterized raw SQL.
It can be rerun safely.

`schema/02_category_cycle_trigger.sql` installs the recursive-CTE cycle
protection after Category exists. It is safe to re-run and can be applied to an
already initialized database without recreating or dropping Category.

Parameterized Category, Brand and Season CRUD helpers are in
`queries/catalog.py`; moderators can add, edit and activate/deactivate values,
while permanent deletion is restricted to Admin. `routes/catalog.py` checks the
permission codes `manage_reference_data` and `delete_reference_data` from
`RolePermission` with the shared `permission_required` decorator. Category parent names are
listed with a self-join, and the database trigger rejects multi-level cycles.
Q-01 is in `queries/wardrobe_summary.sql` and is executed by
`queries.wardrobe.get_wardrobe_summary(connection, user_id)`.
For one-shot execution in a SQL editor, use `queries/wardrobe_summary_demo.sql`
after ClothingItem and its reference tables have been created and seeded.
Change the selected `user_id` in that file to an existing user's ID.

```powershell
python seed/run_all.py
```

The seed runner invokes the scripts in foreign-key order and reports each
table's row count and net change. The ClothingItem seed truncates ClothingItem
with `CASCADE`, so a rerun replaces wardrobe items and clears dependent
OutfitItem/WearLog data before rebuilding them. Review this effect before
running it on data you want to preserve. Apply `schema/06_plan_wearlog.sql`
after `schema/05_outfit.sql` before running the plan/wear-log seed. The full
pipeline creates about 8,300 clothing items; this is a sampled dataset, not the
approximately 35,000-row target mentioned in the original data plan.

After applying the Category trigger, verify the M3 constraints. The verifier
creates any required sample fixture inside its transaction and rolls it all
back, so it also works before the normal seed pipeline:

```powershell
python scripts/verify_constraints_m3.py
```

The item seed copies the photos of the sampled products to
`static/uploads/items/`; uploaded photos are stored there too (also ignored by
Git). Without `seed/images/` the pages show a "No photo" placeholder.

Login: log in at `/login` (for example `demo_user` / `DataBee123!`). The
pages read `session["user_id"]` and `session["role"]` (role name), which the
login page sets.

## Users, roles and permissions (Giray Saygı)

| File | Contents |
|------|----------|
| `schema/01_role_user.sql` | Role and "User" |
| `schema/07_role_permissions.sql` | Permission, RolePermission (Role M:N Permission) and RoleAssignment (role history: who assigned which role, when and why) |
| `repositories/users.py` | Parameterized raw SQL for users, roles, permissions and Q-07 |
| `routes/auth.py`, `templates/auth/` | Register, login, logout, profile; the shared `login_required` / `permission_required` decorators and the `templates/base.html` menu |
| `routes/admin.py`, `templates/admin/` | User management and statistics pages |
| `seed/seed_users.py` | Users from the H&M customer records + their role history |
| `queries/user_crud.sql`, `queries/q07_role_statistics.sql` | CRUD examples, constraint tests and Q-07 |

Other blueprints can protect a page with
`from routes.auth import login_required, permission_required` and
`@permission_required("moderate_outfits")`. Permission codes are in
`schema/07_role_permissions.sql`.

CSRF protection: every POST form must contain `{{ csrf_field() }}` right
after its `<form ...>` tag. `routes/auth.py` keeps one random token per
session and rejects any POST/PUT/PATCH/DELETE without it (HTTP 400) before
the view runs (only the query that loads the logged-in user runs earlier). JavaScript requests can send the token in the
`X-CSRF-Token` header (`{{ csrf_token() }}` gives the value). The route tests
run with `app.testing`, which turns the check off; `test_csrf.py` turns it
on and also checks that no POST form in `templates/` is missing the field.

Data: sign in to Kaggle, open the
[H&M Personalized Fashion Recommendations](https://www.kaggle.com/competitions/h-and-m-personalized-fashion-recommendations/data)
competition, accept its rules, download only `customers.csv` and put it at
`seed/customers.csv` (ignored by Git).

Rules enforced on role changes: nobody can change their own role
(`roleassignment_not_self_ck`), a user has one active role
(`roleassignment_one_active_uq`), and the last active admin cannot be
demoted, deactivated or deleted (checked inside the transaction with
`SELECT ... FOR UPDATE`).

## Outfit calendar and wear records (Mehmet Akgündoğdu)

| File | Contents |
|------|----------|
| `schema/06_plan_wearlog.sql` | OutfitPlan and WearLog tables |
| `schema/08_wearlog_rules.sql` | Rules that need more than a column constraint: a future plan cannot be `worn`, a wear record cannot be in the future (`CHECK`), and an item cannot be worn before its purchase date (trigger `wearlog_not_before_purchase`) |
| `repositories/plans.py` | Parameterized raw SQL for plans, wear records, Q-05 and Q-06 |
| `routes/plans.py`, `templates/plans/` | `/calendar` (plan, edit, cancel, delete, mark as worn, record a wear) and `/stats/usage` |
| `seed/06_plan_wearlog.py` | About 500 plans and 1,500 wear records for the seeded outfits |
| `crud/mehmet_akgundogdu_crud.sql`, `queries/q05_wear_stats.sql`, `queries/q06_unworn_items.sql` | The same statements with example values, runnable in `psql` |
| `scripts/verify_plan_wearlog_m3.py`, `test_plans.py` | Constraint evidence (rolled back) and route tests |

A plan can only be created for, or moved to, today or a later day
(`routes/plans.py`, HTTP 422 otherwise); an open plan whose day has passed
can still be edited on its own date, marked as worn, cancelled or deleted.

Marking a plan as worn runs in one transaction: the plan becomes `worn`, then
one WearLog row per outfit item is inserted with `ON CONFLICT (item_id,
worn_date) DO NOTHING`. Deleting a plan or an outfit keeps the wear records
(`WearLog.plan_id` becomes NULL). Run `python scripts/verify_plan_wearlog_m3.py`
to see every rule being enforced; it rolls back all of its test rows.
## Outfits (Yusuf Yiğit Yıldırım)

| File | Contents |
|------|----------|
| `schema/05_outfit.sql` | Outfit and OutfitItem (Outfit M:N ClothingItem), the public feed index and a deferred trigger that deletes an outfit when its last item is deleted |
| `seed/05_outfits.py` | Rule-based outfits from real items: top + bottom or a dress, plus shoes, all with the same season and occasion; a few public outfits are hidden by `demo_moderator` |
| `repositories/outfits.py` | Parameterized raw SQL for outfits, Q-03 and Q-04 |
| `routes/outfits.py`, `templates/outfits/` | Outfit pages, public feed and moderation |
| `crud/yusuf_crud.sql`, `queries/q03_outfits_with_item.sql`, `queries/q04_public_outfits.sql` | CRUD and query examples for psql |
| `test_outfits.py` | Route tests for the outfit pages, public feed and moderation |

Creating or editing an outfit is one transaction: the Outfit row and all OutfitItem rows are saved together. If an item belongs to another user, the same item is sent twice (OutfitItem primary key) or the outfit name is already used, the whole transaction is rolled back and the form shows the error. An outfit without items is rejected.

## Tests

```powershell
python -m unittest -v
```

For direct `psql` demonstrations, connect to the database and run
`\i queries/category_active_list.sql` for a category listing or
`\i queries/catalog_crud_demo.sql` for Category and Brand CRUD. The CRUD demo
rolls back its transaction so it leaves no test rows behind.
