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
