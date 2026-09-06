import re
from flask import Blueprint, render_template, request, redirect, url_for, flash, current_app
from flask_login import login_user, logout_user, login_required, current_user

from extensions import db
from models import Rider, Driver, Admin, haversine_km

auth_bp = Blueprint("auth", __name__)

PHONE_RE = re.compile(r"^[6-9]\d{9}$")  # simple 10-digit Indian mobile pattern


def _clean_phone(raw):
    return re.sub(r"\D", "", raw or "")[-10:]


@auth_bp.route("/")
def landing():
    if current_user.is_authenticated:
        return redirect(_home_for(current_user))
    return render_template("landing.html")


def _home_for(user):
    if isinstance(user, Rider):
        return url_for("rider.dashboard")
    if isinstance(user, Driver):
        return url_for("driver.dashboard")
    if isinstance(user, Admin):
        return url_for("admin.dashboard")
    return url_for("auth.landing")


@auth_bp.route("/register/rider", methods=["GET", "POST"])
def register_rider():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        phone = _clean_phone(request.form.get("phone"))
        password = request.form.get("password", "")

        if not name or not PHONE_RE.match(phone) or len(password) < 4:
            flash("Please enter a valid name, 10-digit phone number, and a password (min 4 characters).", "error")
            return render_template("auth/register_rider.html")

        if Rider.query.filter_by(phone=phone).first():
            flash("An account with this phone number already exists. Please log in.", "error")
            return render_template("auth/register_rider.html")

        rider = Rider(name=name, phone=phone)
        rider.set_password(password)
        db.session.add(rider)
        db.session.commit()
        login_user(rider)
        flash(f"Welcome to {current_app.config['APP_NAME']}, {name}!", "success")
        return redirect(url_for("rider.dashboard"))

    return render_template("auth/register_rider.html")


@auth_bp.route("/register/driver", methods=["GET", "POST"])
def register_driver():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        phone = _clean_phone(request.form.get("phone"))
        password = request.form.get("password", "")
        vehicle_type = request.form.get("vehicle_type", "Bike")
        vehicle_name = request.form.get("vehicle_name", "").strip()
        vehicle_number = request.form.get("vehicle_number", "").strip().upper()

        if not name or not PHONE_RE.match(phone) or len(password) < 4 or not vehicle_number or not vehicle_name:
            flash("Please fill in all fields correctly (10-digit phone, password min 4 characters).", "error")
            return render_template("auth/register_driver.html")

        if Driver.query.filter_by(phone=phone).first():
            flash("An account with this phone number already exists. Please log in.", "error")
            return render_template("auth/register_driver.html")

        driver = Driver(
            name=name, phone=phone, vehicle_type=vehicle_type,
            vehicle_name=vehicle_name, vehicle_number=vehicle_number, is_approved=False,
        )
        driver.set_password(password)
        db.session.add(driver)
        db.session.commit()
        login_user(driver)
        flash("Registration submitted! An admin needs to approve your account before you can go online.", "success")
        return redirect(url_for("driver.dashboard"))

    return render_template("auth/register_driver.html")


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        role = request.form.get("role", "rider")
        phone = _clean_phone(request.form.get("phone"))
        password = request.form.get("password", "")

        model = {"rider": Rider, "driver": Driver, "admin": Admin}.get(role)
        account = model.query.filter_by(phone=phone).first() if model else None

        if not account or not account.check_password(password):
            flash("Invalid phone number or password.", "error")
            return render_template("auth/login.html", role=role)

        if getattr(account, "is_blocked", False):
            flash("This account has been blocked. Please contact support.", "error")
            return render_template("auth/login.html", role=role)

        login_user(account, remember=True)
        return redirect(_home_for(account))

    role = request.args.get("role", "rider")
    return render_template("auth/login.html", role=role)


@auth_bp.route("/logout")
@login_required
def logout():
    logout_user()
    flash("You have been logged out.", "success")
    return redirect(url_for("auth.landing"))


@auth_bp.route("/service-area-check")
def service_area_check():
    """Small JSON helper used by the frontend to warn users outside the 5km zone."""
    lat = request.args.get("lat", type=float)
    lng = request.args.get("lng", type=float)
    cfg = current_app.config
    dist = haversine_km(lat, lng, cfg["SERVICE_CENTER_LAT"], cfg["SERVICE_CENTER_LNG"])
    in_zone = dist is not None and dist <= cfg["SERVICE_RADIUS_KM"]
    return {"in_service_area": bool(in_zone), "distance_km": round(dist, 2) if dist is not None else None}
