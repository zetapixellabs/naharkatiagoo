import math
from datetime import datetime
from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash

from extensions import db


def haversine_km(lat1, lng1, lat2, lng2):
    """Great-circle distance in kilometers between two lat/lng points."""
    if None in (lat1, lng1, lat2, lng2):
        return None
    R = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lng2 - lng1)
    a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dlambda / 2) ** 2
    return 2 * R * math.asin(math.sqrt(a))


def calculate_fare(distance_km, base_fare, per_km_rate, free_km=1.0):
    """Fixed fare: base_fare covers boarding plus the first `free_km`,
    every km after that is charged at per_km_rate. Flat and non-negotiable."""
    distance_km = distance_km or 0.0
    if distance_km <= free_km:
        return round(base_fare, 2)
    extra_km = distance_km - free_km
    return round(base_fare + extra_km * per_km_rate, 2)


class RolePrefixedMixin:
    """Gives each account type its own login identity space even though
    they all log in with a phone number + password."""
    pass


class Rider(UserMixin, db.Model):
    __tablename__ = "riders"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    phone = db.Column(db.String(15), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    is_blocked = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    rides = db.relationship("Ride", backref="rider", lazy="dynamic")

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

    def get_id(self):
        return f"rider-{self.id}"


class Driver(UserMixin, db.Model):
    __tablename__ = "drivers"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    phone = db.Column(db.String(15), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    vehicle_type = db.Column(db.String(30), default="Bike")   # Bike / Auto / Car
    vehicle_name = db.Column(db.String(60), default="")       # e.g. "Hero Splendor", "Bajaj RE Auto"
    vehicle_number = db.Column(db.String(20), default="")

    is_online = db.Column(db.Boolean, default=False)
    is_approved = db.Column(db.Boolean, default=False)   # admin must approve new drivers
    is_blocked = db.Column(db.Boolean, default=False)

    current_lat = db.Column(db.Float, nullable=True)
    current_lng = db.Column(db.Float, nullable=True)

    rating_total = db.Column(db.Float, default=0.0)
    rating_count = db.Column(db.Integer, default=0)

    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    rides = db.relationship("Ride", backref="driver", lazy="dynamic")

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

    def get_id(self):
        return f"driver-{self.id}"

    @property
    def rating(self):
        if self.rating_count == 0:
            return 5.0
        return round(self.rating_total / self.rating_count, 1)


class Admin(UserMixin, db.Model):
    __tablename__ = "admins"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    phone = db.Column(db.String(15), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

    def get_id(self):
        return f"admin-{self.id}"


RIDE_STATUSES = ("requested", "accepted", "arrived", "ongoing", "completed", "cancelled")

# ---- All vehicle types the platform can ever support ----
ALL_VEHICLE_TYPES = ["Auto", "Bike", "Car"]


class AppSettings(db.Model):
    """Single-row table that stores operator-configurable settings so the
    admin can change fares and vehicle-type availability from the control
    panel without redeploying the app.

    Always use AppSettings.get() — it creates the row on first access if it
    doesn't exist yet, seeding defaults from Flask's Config object.
    """
    __tablename__ = "app_settings"
    id = db.Column(db.Integer, primary_key=True)

    # Fare knobs (mirrors Config values as the live, editable copy)
    base_fare = db.Column(db.Float, default=10.0)
    free_km = db.Column(db.Float, default=1.0)
    per_km_rate = db.Column(db.Float, default=5.0)

    # Which vehicle types are open for business (comma-separated, e.g. "Auto")
    # Unlocked types appear as bookable options on the rider screen.
    # Locked types are visible but greyed-out/disabled.
    enabled_vehicle_types = db.Column(db.String(100), default="Auto")

    @staticmethod
    def get():
        from flask import current_app
        row = AppSettings.query.first()
        if row is None:
            cfg = current_app.config
            row = AppSettings(
                base_fare=cfg.get("BASE_FARE", 10.0),
                free_km=cfg.get("FREE_KM", 1.0),
                per_km_rate=cfg.get("PER_KM_RATE", 5.0),
                enabled_vehicle_types="Auto",
            )
            db.session.add(row)
            db.session.commit()
        return row

    @property
    def enabled_types_list(self):
        return [v.strip() for v in (self.enabled_vehicle_types or "").split(",") if v.strip()]


class Ride(db.Model):
    __tablename__ = "rides"
    id = db.Column(db.Integer, primary_key=True)

    rider_id = db.Column(db.Integer, db.ForeignKey("riders.id"), nullable=False)
    driver_id = db.Column(db.Integer, db.ForeignKey("drivers.id"), nullable=True)

    pickup_lat = db.Column(db.Float, nullable=False)
    pickup_lng = db.Column(db.Float, nullable=False)
    pickup_address = db.Column(db.String(255), default="")

    drop_lat = db.Column(db.Float, nullable=False)
    drop_lng = db.Column(db.Float, nullable=False)
    drop_address = db.Column(db.String(255), default="")

    vehicle_type = db.Column(db.String(30), default="Auto")   # Auto / Bike / Car

    distance_km = db.Column(db.Float, default=0.0)
    fare = db.Column(db.Float, default=0.0)

    status = db.Column(db.String(20), default="requested", index=True)

    rider_rating_given = db.Column(db.Integer, nullable=True)

    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    accepted_at = db.Column(db.DateTime, nullable=True)
    arrived_at = db.Column(db.DateTime, nullable=True)
    started_at = db.Column(db.DateTime, nullable=True)
    completed_at = db.Column(db.DateTime, nullable=True)
    cancelled_at = db.Column(db.DateTime, nullable=True)
    cancelled_by = db.Column(db.String(10), nullable=True)  # 'rider' / 'driver' / 'admin'

    def to_dict(self):
        return {
            "id": self.id,
            "status": self.status,
            "vehicle_type": self.vehicle_type or "Auto",
            "cancelled_by": self.cancelled_by,
            "pickup_address": self.pickup_address,
            "pickup_lat": self.pickup_lat,
            "pickup_lng": self.pickup_lng,
            "drop_address": self.drop_address,
            "drop_lat": self.drop_lat,
            "drop_lng": self.drop_lng,
            "distance_km": round(self.distance_km or 0, 2),
            "fare": round(self.fare or 0, 2),
            "created_at": self.created_at.strftime("%H:%M:%S") if self.created_at else None,
            "rider_name": self.rider.name if self.rider else None,
            "rider_phone": self.rider.phone if self.rider else None,
            "driver_name": self.driver.name if self.driver else None,
            "driver_phone": self.driver.phone if self.driver else None,
            "driver_vehicle_type": self.driver.vehicle_type if self.driver else None,
            "driver_vehicle_name": self.driver.vehicle_name if self.driver else None,
            "driver_vehicle_number": self.driver.vehicle_number if self.driver else None,
            "driver_vehicle": (
                f"{self.driver.vehicle_type} · {self.driver.vehicle_name} · {self.driver.vehicle_number}"
                if self.driver else None
            ),
            "driver_lat": self.driver.current_lat if self.driver else None,
            "driver_lng": self.driver.current_lng if self.driver else None,
        }
