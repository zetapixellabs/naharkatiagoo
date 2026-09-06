from flask import Flask
from config import Config
from extensions import db, login_manager
from models import Rider, Driver, Admin, AppSettings


def create_app():
    app = Flask(__name__)
    app.config.from_object(Config)

    db.init_app(app)
    login_manager.init_app(app)

    @login_manager.user_loader
    def load_user(user_id):
        try:
            role, raw_id = user_id.split("-", 1)
            raw_id = int(raw_id)
        except (ValueError, AttributeError):
            return None
        model = {"rider": Rider, "driver": Driver, "admin": Admin}.get(role)
        return model.query.get(raw_id) if model else None

    from blueprints.auth import auth_bp
    from blueprints.rider import rider_bp
    from blueprints.driver import driver_bp
    from blueprints.admin import admin_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(rider_bp)
    app.register_blueprint(driver_bp)
    app.register_blueprint(admin_bp)

    @app.context_processor
    def inject_globals():
        return {
            "app_name": app.config["APP_NAME"],
            "google_maps_key": app.config.get("GOOGLE_MAPS_API_KEY", ""),
        }

    with app.app_context():
        db.create_all()          # creates any brand-new tables (e.g. app_settings)
        _run_migrations()        # safely adds new columns to existing tables
        _ensure_default_admin()
        AppSettings.get()        # seeds default fare row if not present yet

    return app


def _run_migrations():
    """Add new columns to existing tables without dropping any data.

    Uses 'IF NOT EXISTS' (Postgres) / catches OperationalError (SQLite) so
    it is safe to run on every boot — it's a no-op once the column exists.
    This replaces the need for Alembic for simple additive migrations.
    """
    from sqlalchemy import text, inspect

    engine = db.engine
    is_pg = engine.dialect.name == "postgresql"

    def _add_col_if_missing(table, column, col_type):
        """Add column to table if it doesn't already exist."""
        insp = inspect(engine)
        existing = [c["name"] for c in insp.get_columns(table)]
        if column in existing:
            return
        # Column is missing — add it
        with engine.connect() as conn:
            conn.execute(text(f'ALTER TABLE {table} ADD COLUMN {column} {col_type}'))
            conn.commit()

    # rides.vehicle_type  (added in v2)
    _add_col_if_missing("rides", "vehicle_type", "VARCHAR(30) DEFAULT 'Auto'")


def _ensure_default_admin():
    """Creates the first admin account on first boot, but ONLY from
    ADMIN_PHONE / ADMIN_PASSWORD environment variables - there is no
    hardcoded default anymore. Set those two env vars before your first
    deploy (see .env.example). If they're not set, no admin account is
    created automatically; use `python seed.py` or create_admin.py instead.
    Once at least one admin exists, new admins can only be created from
    inside the admin panel (Settings -> Create admin), never publicly."""
    from flask import current_app

    if Admin.query.count() > 0:
        return

    phone = current_app.config.get("ADMIN_PHONE", "").strip()
    password = current_app.config.get("ADMIN_PASSWORD", "").strip()
    if not phone or not password:
        return

    admin = Admin(name=current_app.config.get("ADMIN_NAME", "Admin"), phone=phone)
    admin.set_password(password)
    db.session.add(admin)
    db.session.commit()


app = create_app()

if __name__ == "__main__":
    app.run(debug=True, host="0.0.0.0", port=5000)
