import os
from datetime import timedelta

basedir = os.path.abspath(os.path.dirname(__file__))


class Config:
    SECRET_KEY = os.environ.get("SECRET_KEY", "dev-secret-change-this-in-production")

    # Neon gives a postgres:// URL sometimes - SQLAlchemy 1.4+/2.x wants postgresql://
    _db_url = os.environ.get("DATABASE_URL", "")
    if _db_url.startswith("postgres://"):
        _db_url = _db_url.replace("postgres://", "postgresql://", 1)

    SQLALCHEMY_DATABASE_URI = _db_url or f"sqlite:///{os.path.join(basedir, 'naharkatiago.db')}"
    SQLALCHEMY_ENGINE_OPTIONS = {"pool_pre_ping": True}
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    PERMANENT_SESSION_LIFETIME = timedelta(days=7)

    # ---- Service area: Naharkatia town, Dibrugarh district, Assam ----
    # 27°17'10.5"N 95°19'32.6"E
    SERVICE_CENTER_LAT = 27.28625
    SERVICE_CENTER_LNG = 95.325722
    SERVICE_RADIUS_KM = 5.0

    # ---- Fixed fare model (flat, non-negotiable, as set by the operator) ----
    # First FREE_KM (boarding + up to 1 km) is a flat BASE_FARE.
    # Every km after that is charged at PER_KM_RATE.
    BASE_FARE = 10.0          # covers boarding + up to FREE_KM
    FREE_KM = 1.0             # distance already covered by BASE_FARE
    PER_KM_RATE = 5.0         # per km charge beyond FREE_KM
    MINIMUM_FARE = BASE_FARE  # a ride can never cost less than the base fare

    APP_NAME = "NaharkatiaGo"

    # ---- Google Maps (Places Autocomplete + Directions + live map) ----
    GOOGLE_MAPS_API_KEY = os.environ.get("GOOGLE_MAPS_API_KEY", "")

    # ---- First admin account (created once, on first boot, from env vars) ----
    # No hardcoded default credentials - set these in your Render/hosting
    # environment variables before first deploy. If left blank, no admin
    # account is auto-created and you must create one via `python seed.py`
    # or the create_admin.py helper.
    ADMIN_PHONE = os.environ.get("ADMIN_PHONE", "")
    ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "")
    ADMIN_NAME = os.environ.get("ADMIN_NAME", "Admin")
