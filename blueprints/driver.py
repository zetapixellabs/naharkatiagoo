from datetime import datetime
from functools import wraps
from flask import Blueprint, render_template, request, redirect, url_for, flash, jsonify, current_app
from flask_login import login_required, current_user

from extensions import db
from models import Driver, Ride, haversine_km

driver_bp = Blueprint("driver", __name__, url_prefix="/driver")


def driver_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not isinstance(current_user, Driver):
            flash("Please log in as a driver to view this page.", "error")
            return redirect(url_for("auth.login", role="driver"))
        return view(*args, **kwargs)

    return wrapped


@driver_bp.route("/")
@login_required
@driver_required
def dashboard():
    active_ride = (
        Ride.query.filter_by(driver_id=current_user.id)
        .filter(Ride.status.in_(["accepted", "arrived", "ongoing"]))
        .order_by(Ride.created_at.desc())
        .first()
    )
    recent_rides = (
        Ride.query.filter_by(driver_id=current_user.id)
        .filter(Ride.status.in_(["completed", "cancelled"]))
        .order_by(Ride.created_at.desc())
        .limit(5)
        .all()
    )
    cfg = current_app.config
    return render_template(
        "driver/dashboard.html",
        active_ride=active_ride,
        recent_rides=recent_rides,
        center_lat=cfg["SERVICE_CENTER_LAT"],
        center_lng=cfg["SERVICE_CENTER_LNG"],
        radius_km=cfg["SERVICE_RADIUS_KM"],
    )


@driver_bp.route("/api/go-online", methods=["POST"])
@login_required
@driver_required
def go_online():
    if not current_user.is_approved:
        return jsonify({"error": "Your account is awaiting admin approval. You'll be able to go online once approved."}), 403
    if current_user.is_blocked:
        return jsonify({"error": "Your account has been blocked."}), 403

    data = request.get_json(force=True)
    lat, lng = data.get("lat"), data.get("lng")
    cfg = current_app.config

    if lat is not None and lng is not None:
        dist = haversine_km(float(lat), float(lng), cfg["SERVICE_CENTER_LAT"], cfg["SERVICE_CENTER_LNG"])
        if dist is not None and dist > cfg["SERVICE_RADIUS_KM"]:
            return jsonify({"error": f"You're outside the {cfg['SERVICE_RADIUS_KM']:.0f} km Naharkatia service "
                                      f"zone ({dist:.1f} km away). Move closer to town to go online."}), 400
        current_user.current_lat = float(lat)
        current_user.current_lng = float(lng)

    current_user.is_online = True
    db.session.commit()
    return jsonify({"ok": True, "is_online": True})


@driver_bp.route("/api/go-offline", methods=["POST"])
@login_required
@driver_required
def go_offline():
    current_user.is_online = False
    db.session.commit()
    return jsonify({"ok": True, "is_online": False})


@driver_bp.route("/api/update-location", methods=["POST"])
@login_required
@driver_required
def update_location():
    """Called every few seconds by the driver's app while online, so
    passengers can see the driver's live position on their map."""
    if not current_user.is_online:
        return jsonify({"ok": False}), 400
    data = request.get_json(force=True)
    lat, lng = data.get("lat"), data.get("lng")
    if lat is None or lng is None:
        return jsonify({"error": "Missing coordinates."}), 400
    current_user.current_lat = float(lat)
    current_user.current_lng = float(lng)
    db.session.commit()
    return jsonify({"ok": True})


@driver_bp.route("/api/available-rides")
@login_required
@driver_required
def available_rides():
    """Polled every few seconds by the driver app. Only shows rides still
    waiting for a driver - the moment one driver accepts, status flips away
    from 'requested' and it vanishes from everyone else's list."""
    if not current_user.is_online or not current_user.is_approved:
        return jsonify({"rides": [], "active_ride": None})

    active_ride = (
        Ride.query.filter_by(driver_id=current_user.id)
        .filter(Ride.status.in_(["accepted", "arrived", "ongoing"]))
        .first()
    )
    if active_ride:
        return jsonify({"rides": [], "active_ride": active_ride.to_dict()})

    open_rides = (
        Ride.query.filter_by(
            status="requested",
            driver_id=None,
            vehicle_type=current_user.vehicle_type,
        )
        .order_by(Ride.created_at.asc())
        .limit(20)
        .all()
    )
    return jsonify({"rides": [r.to_dict() for r in open_rides], "active_ride": None})


@driver_bp.route("/api/ride/<int:ride_id>/accept", methods=["POST"])
@login_required
@driver_required
def accept_ride(ride_id):
    if not current_user.is_online or not current_user.is_approved or current_user.is_blocked:
        return jsonify({"error": "You must be online and approved to accept rides."}), 403

    already_active = (
        Ride.query.filter_by(driver_id=current_user.id)
        .filter(Ride.status.in_(["accepted", "arrived", "ongoing"]))
        .first()
    )
    if already_active:
        return jsonify({"error": "You already have an active ride."}), 400

    # Atomic conditional update: only succeeds if the ride is still
    # unclaimed. This is what makes the ride "disappear" everywhere else
    # the instant one driver accepts it - no other driver's UPDATE can win.
    result = db.session.execute(
        db.update(Ride)
        .where(Ride.id == ride_id, Ride.status == "requested", Ride.driver_id.is_(None))
        .values(driver_id=current_user.id, status="accepted", accepted_at=datetime.utcnow())
    )
    db.session.commit()

    if result.rowcount == 0:
        return jsonify({"error": "This ride was just accepted by another driver."}), 409

    ride = db.session.get(Ride, ride_id)
    return jsonify({"ride": ride.to_dict()})


def _advance(ride_id, expected_status, new_status, timestamp_field):
    ride = Ride.query.filter_by(id=ride_id, driver_id=current_user.id).first_or_404()
    if ride.status != expected_status:
        return None, jsonify({"error": f"Ride is not in '{expected_status}' state."}), 400
    ride.status = new_status
    setattr(ride, timestamp_field, datetime.utcnow())
    db.session.commit()
    return ride, None, None


@driver_bp.route("/api/ride/<int:ride_id>/arrived", methods=["POST"])
@login_required
@driver_required
def mark_arrived(ride_id):
    ride, err, code = _advance(ride_id, "accepted", "arrived", "arrived_at")
    if err:
        return err, code
    return jsonify({"ride": ride.to_dict()})


@driver_bp.route("/api/ride/<int:ride_id>/start", methods=["POST"])
@login_required
@driver_required
def start_ride(ride_id):
    ride, err, code = _advance(ride_id, "arrived", "ongoing", "started_at")
    if err:
        return err, code
    return jsonify({"ride": ride.to_dict()})


@driver_bp.route("/api/ride/<int:ride_id>/complete", methods=["POST"])
@login_required
@driver_required
def complete_ride(ride_id):
    ride, err, code = _advance(ride_id, "ongoing", "completed", "completed_at")
    if err:
        return err, code
    return jsonify({"ride": ride.to_dict()})


@driver_bp.route("/api/ride/<int:ride_id>/cancel", methods=["POST"])
@login_required
@driver_required
def driver_cancel_ride(ride_id):
    ride = Ride.query.filter_by(id=ride_id, driver_id=current_user.id).first_or_404()
    if ride.status not in ("accepted", "arrived"):
        return jsonify({"error": "This ride can no longer be cancelled."}), 400

    # Previously this silently reset the same ride row back to "requested"
    # and stripped the driver off it - so it just vanished from the
    # driver's own history with no record it was ever cancelled, and the
    # passenger's screen would flicker back to "Looking for a driver..."
    # with no explanation of what happened.
    #
    # Now: the original ride is properly closed out as cancelled-by-driver
    # (so it shows correctly in driver/admin history), and a fresh
    # "requested" ride is opened for the same passenger with the same
    # pickup/drop/fare, so they're seamlessly re-queued for another driver
    # without having to re-enter anything.
    now = datetime.utcnow()
    ride.status = "cancelled"
    ride.cancelled_at = now
    ride.cancelled_by = "driver"

    rebooked = Ride(
        rider_id=ride.rider_id,
        pickup_lat=ride.pickup_lat, pickup_lng=ride.pickup_lng, pickup_address=ride.pickup_address,
        drop_lat=ride.drop_lat, drop_lng=ride.drop_lng, drop_address=ride.drop_address,
        distance_km=ride.distance_km, fare=ride.fare,
        status="requested",
    )
    db.session.add(rebooked)
    db.session.commit()
    return jsonify({"ok": True, "ride": ride.to_dict(), "rebooked_ride_id": rebooked.id})


@driver_bp.route("/history")
@login_required
@driver_required
def history():
    rides = Ride.query.filter_by(driver_id=current_user.id).order_by(Ride.created_at.desc()).all()
    return render_template("driver/history.html", rides=rides)
