import os

import psycopg2
from dotenv import load_dotenv
from flask import Flask, jsonify, redirect, url_for

from db import get_db_connection
from routes.admin import admin_bp
from routes.auth import auth_bp
from routes.catalog import catalog_bp
from routes.items import items_bp
from routes.plans import plans_bp
from routes.outfits import outfits_bp

load_dotenv()


def create_app():
    app = Flask(__name__)
    app.config["SECRET_KEY"] = os.getenv("FLASK_SECRET_KEY")

    @app.get("/health")
    def health():
        try:
            with get_db_connection() as connection:
                with connection.cursor() as cursor:
                    cursor.execute("SELECT 1")
                    cursor.fetchone()
        except (psycopg2.Error, RuntimeError):
            app.logger.exception("Database health check failed")
            return jsonify(status="error", database="unavailable"), 503

        return jsonify(status="ok", database="connected")

    @app.get("/users")
    def users():
        # Old Milestone 2 demo page; the user list is now admin-only.
        return redirect(url_for("admin.users"))

    # Login, registration, profile and the shared login helpers (Giray):
    # routes/auth.py. Admin user management and statistics: routes/admin.py
    app.register_blueprint(auth_bp)
    app.register_blueprint(admin_bp)

    # Wardrobe items and color palette (Hasan): routes/items.py
    app.register_blueprint(items_bp)
    app.register_blueprint(catalog_bp)

<<<<<<< HEAD
    # Outfit calendar, wear records and usage statistics (Mehmet Akgündoğdu): routes/plans.py
    app.register_blueprint(plans_bp)
=======
    # Outfits, public feed and outfit moderation (Yusuf): routes/outfits.py
    app.register_blueprint(outfits_bp)
>>>>>>> origin/main

    return app


app = create_app()


if __name__ == "__main__":
    debug = os.getenv("FLASK_DEBUG", "false").lower() == "true"
    app.run(debug=debug)
