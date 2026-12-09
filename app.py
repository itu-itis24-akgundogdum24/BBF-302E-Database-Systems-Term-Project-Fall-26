import os

import psycopg2
from dotenv import load_dotenv
from flask import Flask, jsonify, render_template

from db import get_db_connection
from repositories import users as user_repo
from routes.items import items_bp
from routes.catalog import catalog_bp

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
        # First page that reads data with raw SQL ("User" JOIN Role).
        try:
            rows = user_repo.list_users(limit=50)
        except (psycopg2.Error, RuntimeError):
            app.logger.exception("Could not load users")
            return "Database unavailable", 503
        return render_template("users.html", users=rows)

    # Wardrobe items and color palette (Hasan): routes/items.py
    app.register_blueprint(items_bp)
    app.register_blueprint(catalog_bp)

    return app


app = create_app()


if __name__ == "__main__":
    debug = os.getenv("FLASK_DEBUG", "false").lower() == "true"
    app.run(debug=debug)
