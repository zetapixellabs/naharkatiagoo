"""
Run this once after deployment if you want ready-made demo rider/driver
accounts to test with:

    python seed.py

Your OWN admin account is created separately and automatically on first boot
from the ADMIN_PHONE / ADMIN_PASSWORD environment variables (see
.env.example) - there is no shared/default admin login anymore. If you
forgot to set those env vars before first boot, run create_admin.py instead.
"""
from app import create_app
from extensions import db
from models import Rider, Driver

app = create_app()

with app.app_context():
    if not Rider.query.filter_by(phone="8000000001").first():
        demo_rider = Rider(name="Demo Rider", phone="8000000001")
        demo_rider.set_password("rider123")
        db.session.add(demo_rider)
        print("Created demo rider: 8000000001 / rider123")

    if not Driver.query.filter_by(phone="8000000002").first():
        demo_driver = Driver(
            name="Demo Driver", phone="8000000002",
            vehicle_type="Auto", vehicle_name="Bajaj RE Auto", vehicle_number="AS06-AB-1234",
            is_approved=True,
            current_lat=27.28625, current_lng=95.325722,
        )
        demo_driver.set_password("driver123")
        db.session.add(demo_driver)
        print("Created demo driver (pre-approved): 8000000002 / driver123")

    db.session.commit()
    print("Seeding complete.")
