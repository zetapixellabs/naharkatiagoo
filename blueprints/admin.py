import re
from functools import wraps
from flask import Blueprint, render_template, redirect, url_for, flash, jsonify, request
from flask_login import login_required, current_user

from extensions import db
from models import Admin, Rider, Driver, Ride, AppSettings, ALL_VEHICLE_TYPES

PHONE_RE = re.compile(r"^[6-9]\d{9}$")

admin_bp = Blueprint("admin", __name__, url_prefix="/admin")


def admin_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not isinstance(current_user, Admin):
            flash("Please log in as an admin to view this page.", "error")
            return redirect(url_for("auth.login", role="admin"))
        return view(*args, **kwargs)

    return wrapped


@admin_bp.route("/")
@login_required
@admin_required
def dashboard():
    stats = {
        "total_riders": Rider.query.count(),
        "total_drivers": Driver.query.count(),
        "online_drivers": Driver.query.filter_by(is_online=True, is_approved=True).count(),
        "pending_drivers": Driver.query.filter_by(is_approved=False).count(),
        "rides_today": Ride.query.count(),
        "active_rides": Ride.query.filter(Ride.status.in_(["requested", "accepted", "arrived", "ongoing"])).count(),
        "completed_rides": Ride.query.filter_by(status="completed").count(),
        "cancelled_rides": Ride.query.filter_by(status="cancelled").count(),
    }
    live_rides = (
        Ride.query.filter(Ride.status.in_(["requested", "accepted", "arrived", "ongoing"]))
        .order_by(Ride.created_at.desc())
        .all()
    )
    pending_drivers = Driver.query.filter_by(is_approved=False).order_by(Driver.created_at.desc()).all()
    return render_template("admin/dashboard.html", stats=stats, live_rides=live_rides, pending_drivers=pending_drivers)


@admin_bp.route("/drivers")
@login_required
@admin_required
def drivers():
    all_drivers = Driver.query.order_by(Driver.created_at.desc()).all()
    return render_template("admin/drivers.html", drivers=all_drivers)


@admin_bp.route("/riders")
@login_required
@admin_required
def riders():
    all_riders = Rider.query.order_by(Rider.created_at.desc()).all()
    return render_template("admin/riders.html", riders=all_riders)


@admin_bp.route("/rides")
@login_required
@admin_required
def rides():
    all_rides = Ride.query.order_by(Ride.created_at.desc()).limit(200).all()
    return render_template("admin/rides.html", rides=all_rides)


@admin_bp.route("/api/driver/<int:driver_id>/approve", methods=["POST"])
@login_required
@admin_required
def approve_driver(driver_id):
    driver = Driver.query.get_or_404(driver_id)
    driver.is_approved = True
    db.session.commit()
    return jsonify({"ok": True})


@admin_bp.route("/api/driver/<int:driver_id>/toggle-block", methods=["POST"])
@login_required
@admin_required
def toggle_block_driver(driver_id):
    driver = Driver.query.get_or_404(driver_id)
    driver.is_blocked = not driver.is_blocked
    if driver.is_blocked:
        driver.is_online = False
    db.session.commit()
    return jsonify({"ok": True, "is_blocked": driver.is_blocked})


@admin_bp.route("/api/rider/<int:rider_id>/toggle-block", methods=["POST"])
@login_required
@admin_required
def toggle_block_rider(rider_id):
    rider = Rider.query.get_or_404(rider_id)
    rider.is_blocked = not rider.is_blocked
    db.session.commit()
    return jsonify({"ok": True, "is_blocked": rider.is_blocked})


@admin_bp.route("/settings")
@login_required
@admin_required
def settings():
    other_admins = Admin.query.filter(Admin.id != current_user.id).order_by(Admin.name).all()
    app_settings = AppSettings.get()
    return render_template(
        "admin/settings.html",
        other_admins=other_admins,
        app_settings=app_settings,
        all_vehicle_types=ALL_VEHICLE_TYPES,
    )


@admin_bp.route("/api/save-fare-settings", methods=["POST"])
@login_required
@admin_required
def save_fare_settings():
    """Update the live fare knobs stored in the DB."""
    try:
        base_fare = float(request.form["base_fare"])
        free_km = float(request.form["free_km"])
        per_km_rate = float(request.form["per_km_rate"])
        assert base_fare >= 0 and free_km >= 0 and per_km_rate >= 0
    except (KeyError, ValueError, AssertionError):
        flash("Invalid fare values — all must be non-negative numbers.", "error")
        return redirect(url_for("admin.settings"))

    s = AppSettings.get()
    s.base_fare = round(base_fare, 2)
    s.free_km = round(free_km, 2)
    s.per_km_rate = round(per_km_rate, 2)
    db.session.commit()
    flash("Fare settings updated successfully.", "success")
    return redirect(url_for("admin.settings"))


@admin_bp.route("/api/save-vehicle-types", methods=["POST"])
@login_required
@admin_required
def save_vehicle_types():
    """Enable / disable vehicle types. At least one must remain enabled."""
    chosen = [v for v in ALL_VEHICLE_TYPES if request.form.get(f"vtype_{v}")]
    if not chosen:
        flash("At least one vehicle type must be enabled.", "error")
        return redirect(url_for("admin.settings"))
    s = AppSettings.get()
    s.enabled_vehicle_types = ",".join(chosen)
    db.session.commit()
    flash(f"Vehicle types updated: {', '.join(chosen)} now active.", "success")
    return redirect(url_for("admin.settings"))


@admin_bp.route("/api/change-password", methods=["POST"])
@login_required
@admin_required
def change_password():
    current_pw = request.form.get("current_password", "")
    new_pw = request.form.get("new_password", "")
    confirm_pw = request.form.get("confirm_password", "")

    if not current_user.check_password(current_pw):
        flash("Your current password is incorrect.", "error")
        return redirect(url_for("admin.settings"))
    if len(new_pw) < 6:
        flash("New password must be at least 6 characters.", "error")
        return redirect(url_for("admin.settings"))
    if new_pw != confirm_pw:
        flash("New password and confirmation do not match.", "error")
        return redirect(url_for("admin.settings"))

    current_user.set_password(new_pw)
    db.session.commit()
    flash("Password updated successfully.", "success")
    return redirect(url_for("admin.settings"))


@admin_bp.route("/api/create-admin", methods=["POST"])
@login_required
@admin_required
def create_admin():
    """The ONLY way a new admin account can ever be created after the first
    one - no public registration route exists for admins. Must be done by
    an already-logged-in admin, from this panel."""
    name = request.form.get("name", "").strip()
    phone = re.sub(r"\D", "", request.form.get("phone", ""))[-10:]
    password = request.form.get("password", "")

    if not name or not PHONE_RE.match(phone) or len(password) < 6:
        flash("Please enter a valid name, 10-digit phone number, and a password (min 6 characters).", "error")
        return redirect(url_for("admin.settings"))

    if Admin.query.filter_by(phone=phone).first():
        flash("An admin with this phone number already exists.", "error")
        return redirect(url_for("admin.settings"))

    new_admin = Admin(name=name, phone=phone)
    new_admin.set_password(password)
    db.session.add(new_admin)
    db.session.commit()
    flash(f"New admin '{name}' created.", "success")
    return redirect(url_for("admin.settings"))
