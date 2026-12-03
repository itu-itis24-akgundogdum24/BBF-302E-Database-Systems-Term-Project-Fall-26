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

## Project layout

| Path | Contents |
|------|----------|
| `schema/` | `CREATE TABLE` files, numbered in foreign-key order |
| `queries/` | Raw SQL for CRUD operations and the complex queries (Q-01 ... Q-08) |
| `repositories/` | Data-access functions (parameterized raw SQL) used by the routes |
| `seed/` | Sample-data scripts |
| `templates/` | Jinja templates |

## Tests

```powershell
python -m unittest -v
```
