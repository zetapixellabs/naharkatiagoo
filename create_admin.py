"""
One-off helper to create (or reset the password of) an admin account
directly from the command line / Render Shell, in case you didn't set
ADMIN_PHONE / ADMIN_PASSWORD before first boot.

Usage:
    python create_admin.py "Your Name" 9435000000 your-new-password

After this, always use the in-app Admin -> Settings page to create any
further admin accounts - never share this script's credentials publicly.
"""
import sys
from app import create_app
from extensions import db
from models import Admin

if len(sys.argv) != 4:
    print("Usage: python create_admin.py \"Full Name\" <10-digit-phone> <password>")
    sys.exit(1)

name, phone, password = sys.argv[1], sys.argv[2], sys.argv[3]

app = create_app()
with app.app_context():
    admin = Admin.query.filter_by(phone=phone).first()
    if admin:
        admin.set_password(password)
        db.session.commit()
        print(f"Password updated for existing admin {phone}.")
    else:
        admin = Admin(name=name, phone=phone)
        admin.set_password(password)
        db.session.add(admin)
        db.session.commit()
        print(f"Created new admin: {phone}")
