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

2. Run the schema files **in number order**. Each file creates the tables of
   one team member; later files reference tables created by earlier ones:

   ```powershell
   psql -U postgres -d databee -f schema/01_role_user.sql
   # then 02_..., 03_..., as they are added
   ```

   `USER` is a reserved word in PostgreSQL, so the user table is the quoted
   identifier `"User"`. Foreign keys to it must be written as
   `REFERENCES "User"(user_id)`.

3. Load sample data (run from the project root, after the schema files):

   ```powershell
   python -m seed.seed_users
   ```

   This creates 200 generated accounts and three demo accounts
   (`demo_admin`, `demo_moderator`, `demo_user`) with the password
   `DataBee123!`.

## Pages

| Route | Description |
|-------|-------------|
| `GET /health` | Database connection check (200 / 503) |
| `GET /users` | Latest 50 users with their roles (`"User" JOIN Role`, raw SQL) |
| `GET /items` | The logged-in user's wardrobe with filters, sorting and paging (Q-02) |
| `GET, POST /items/new` | Add a clothing item with an optional photo |
| `GET /items/<id>` | Item details |
| `GET, POST /items/<id>/edit` | Edit an item / replace or remove its photo |
| `GET, POST /items/<id>/delete` | Confirm and delete an item (lists the outfits that contain it) |
| `GET, POST /colors` | Color palette with usage statistics (Q-08); moderators add, edit and deactivate colors, admins delete unused ones |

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

The reference-data seed uses the shared `seed/kaggle_styles.py` reader. It
loads Apparel, Footwear, Accessories and their subcategories, up to 80 common
brands, and the four standard seasons (mapping Fall to Autumn). It can be
rerun safely.

Parameterized Category and Brand CRUD helpers are in `queries/catalog.py`;
deactivation uses `is_active = FALSE`. Q-01 is in
`queries/wardrobe_summary.sql` and is executed by
`queries.wardrobe.get_wardrobe_summary(connection, user_id)`.

```powershell
python seed/run_all.py
```

The item seed copies the photos of the sampled products to
`static/uploads/items/`; uploaded photos are stored there too (also ignored by
Git). Without `seed/images/` the pages show a "No photo" placeholder.

Login: the pages read `session["user_id"]` and `session["role"]` (role name),
which the login page will set. Until it exists, add `DEV_USER_ID=3` to `.env`
(3 = `demo_user`, 2 = `demo_moderator`, 1 = `demo_admin`) and run with
`FLASK_DEBUG=true` to act as that user. The shortcut is ignored when debug
mode is off.

## Tests

```powershell
python -m unittest -v
```

For direct `psql` demonstrations, connect to the database and run
`\i queries/category_active_list.sql` for a category listing or
`\i queries/catalog_crud_demo.sql` for Category and Brand CRUD. The CRUD demo
rolls back its transaction so it leaves no test rows behind.
