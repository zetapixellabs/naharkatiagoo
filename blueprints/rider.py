from datetime import datetime
from flask import Blueprint, render_template, request, redirect, url_for, flash, jsonify, current_app
from flask_login import login_required, current_user

from extensions import db
from models import Rider, Driver, Ride, haversine_km, calculate_fare, AppSettings, ALL_VEHICLE_TYPES

rider_bp = Blueprint("rider", __name__, url_prefix="/rider")


def rider_required(view):
    from functools import wraps

    @wraps(view)
    def wrapped(*args, **kwargs):
        if not isinstance(current_user, Rider):
            flash("Please log in as a rider to view this page.", "error")
            return redirect(url_for("auth.login", role="rider"))
        return view(*args, **kwargs)

    return wrapped


@rider_bp.route("/")
@login_required
@rider_required
def dashboard():
    active_ride = (
        Ride.query.filter_by(rider_id=current_user.id)
        .filter(Ride.status.in_(["requested", "accepted", "arrived", "ongoing"]))
        .order_by(Ride.created_at.desc())
        .first()
    )
    recent_rides = (
        Ride.query.filter_by(rider_id=current_user.id)
        .filter(Ride.status.in_(["completed", "cancelled"]))
        .order_by(Ride.created_at.desc())
        .limit(5)
        .all()
    )
    cfg = current_app.config
    s = AppSettings.get()
    # Count online, approved, unblocked drivers for the "no drivers" banner
    online_driver_count = Driver.query.filter_by(
        is_online=True, is_approved=True, is_blocked=False
    ).count()
    return render_template(
        "rider/dashboard.html",
        active_ride=active_ride,
        recent_rides=recent_rides,
        center_lat=cfg["SERVICE_CENTER_LAT"],
        center_lng=cfg["SERVICE_CENTER_LNG"],
        radius_km=cfg["SERVICE_RADIUS_KM"],
        base_fare=s.base_fare,
        free_km=s.free_km,
        per_km_rate=s.per_km_rate,
        all_vehicle_types=ALL_VEHICLE_TYPES,
        enabled_vehicle_types=s.enabled_types_list,
        online_driver_count=online_driver_count,
    )


@rider_bp.route("/api/request-ride", methods=["POST"])
@login_required
@rider_required
def request_ride():
    data = request.get_json(force=True)
    cfg = current_app.config
    s = AppSettings.get()

    try:
        pickup_lat = float(data["pickup_lat"])
        pickup_lng = float(data["pickup_lng"])
        drop_lat = float(data["drop_lat"])
        drop_lng = float(data["drop_lng"])
    except (KeyError, TypeError, ValueError):
        return jsonify({"error": "Invalid pickup/drop coordinates."}), 400

    # Validate requested vehicle type
    vehicle_type = data.get("vehicle_type", "Auto")
    enabled = s.enabled_types_list
    if vehicle_type not in enabled:
        return jsonify({"error": f"{vehicle_type} rides are not available right now."}), 400

    dist_from_center = haversine_km(pickup_lat, pickup_lng, cfg["SERVICE_CENTER_LAT"], cfg["SERVICE_CENTER_LNG"])
    if dist_from_center is None or dist_from_center > cfg["SERVICE_RADIUS_KM"]:
        return jsonify({"error": f"Sorry, {cfg['APP_NAME']} currently only operates within "
                                  f"{cfg['SERVICE_RADIUS_KM']:.0f} km of Naharkatia town center."}), 400

    existing = (
        Ride.query.filter_by(rider_id=current_user.id)
        .filter(Ride.status.in_(["requested", "accepted", "arrived", "ongoing"]))
        .first()
    )
    if existing:
        return jsonify({"error": "You already have an active ride."}), 400

    # Check that at least one driver of the requested type is online
    online_count = Driver.query.filter_by(
        is_online=True, is_approved=True, is_blocked=False, vehicle_type=vehicle_type
    ).count()
    if online_count == 0:
        return jsonify({
            "error": f"No {vehicle_type} drivers are online right now. Please try again in a few minutes.",
            "no_drivers": True,
        }), 503

    trip_km = haversine_km(pickup_lat, pickup_lng, drop_lat, drop_lng) or 0.0
    fare = calculate_fare(trip_km, s.base_fare, s.per_km_rate, s.free_km)

    ride = Ride(
        rider_id=current_user.id,
        pickup_lat=pickup_lat, pickup_lng=pickup_lng,
        pickup_address=data.get("pickup_address", "")[:255],
        drop_lat=drop_lat, drop_lng=drop_lng,
        drop_address=data.get("drop_address", "")[:255],
        distance_km=trip_km,
        fare=round(fare, 2),
        status="requested",
        vehicle_type=vehicle_type,
    )
    db.session.add(ride)
    db.session.commit()
    return jsonify({"ride": ride.to_dict()})


@rider_bp.route("/api/ride/<int:ride_id>")
@login_required
@rider_required
def ride_status(ride_id):
    ride = Ride.query.filter_by(id=ride_id, rider_id=current_user.id).first_or_404()
    return jsonify({"ride": ride.to_dict()})


@rider_bp.route("/api/ride/<int:ride_id>/cancel", methods=["POST"])
@login_required
@rider_required
def cancel_ride(ride_id):
    ride = Ride.query.filter_by(id=ride_id, rider_id=current_user.id).first_or_404()
    if ride.status not in ("requested", "accepted", "arrived"):
        return jsonify({"error": "This ride can no longer be cancelled."}), 400
    ride.status = "cancelled"
    ride.cancelled_at = datetime.utcnow()
    ride.cancelled_by = "rider"
    db.session.commit()
    return jsonify({"ride": ride.to_dict()})


@rider_bp.route("/api/ride/<int:ride_id>/rate", methods=["POST"])
@login_required
@rider_required
def rate_ride(ride_id):
    ride = Ride.query.filter_by(id=ride_id, rider_id=current_user.id).first_or_404()
    if ride.status != "completed" or ride.rider_rating_given is not None or not ride.driver:
        return jsonify({"error": "This ride cannot be rated."}), 400

    stars = request.get_json(force=True).get("stars")
    try:
        stars = int(stars)
        assert 1 <= stars <= 5
    except (TypeError, ValueError, AssertionError):
        return jsonify({"error": "Rating must be between 1 and 5."}), 400

    ride.rider_rating_given = stars
    ride.driver.rating_total = (ride.driver.rating_total or 0) + stars
    ride.driver.rating_count = (ride.driver.rating_count or 0) + 1
    db.session.commit()
    return jsonify({"ok": True})


@rider_bp.route("/history")
@login_required
@rider_required
def history():
    rides = Ride.query.filter_by(rider_id=current_user.id).order_by(Ride.created_at.desc()).all()
    return render_template("rider/history.html", rides=rides)
