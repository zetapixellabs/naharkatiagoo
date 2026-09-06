# NaharkatiaGo 🚕

A ride-hailing app for **Naharkatia town, Dibrugarh District, Assam** — same working
principle as Ola/Uber, scoped to a 5 km service radius around the town center
(27°17'10.5"N 95°19'32.6"E → 27.28625°N, 95.325722°E).

Passengers request a ride → all online, approved drivers see it live → the first
driver to accept "locks" it (this is done with an atomic conditional DB update,
so the ride disappears from every other driver's screen instantly, with no
double-booking race condition) → driver marks Arrived → Start Trip → Complete
Trip → passenger rates the driver.

## Fare (fixed, non-negotiable)
- **₹10 flat** — covers boarding plus the first 1 km
- **+₹5 per km** for every km beyond that
- Example: a 5 km ride = ₹10 + (4 km × ₹5) = **₹30**
- Set in `config.py` (`BASE_FARE`, `FREE_KM`, `PER_KM_RATE`) — change the numbers there if rates ever need to move.

## Click-to-call
The passenger and driver each see the other's exact login phone number on a
"Call" button once a ride is accepted — tapping it dials straight out on a
phone. There is no in-app masking/proxy number; it's the same number they log
in with, so make sure that's a number that's actually reachable.

There's also an **Admin Control Panel** to approve new drivers, block/unblock
accounts, and watch live rides.

## Stack
- Flask + Flask-SQLAlchemy + Flask-Login
- PostgreSQL (Neon) in production, SQLite automatically for local dev
- Plain HTML/CSS/JS + Leaflet.js (OpenStreetMap tiles, no API key needed) for the map
- **Nominatim** (OpenStreetMap) for free address autocomplete/search, restricted to a box around the 5 km Naharkatia service zone
- **OSRM** (free public routing server) for the live driving-route line shown during a trip
- Live updates via lightweight polling (every 3s) — no extra infra needed to
  run for free on Render

No Google Maps API key, no billing account, and no card required anywhere
in this stack — everything above is free and keyless. (`GOOGLE_MAPS_API_KEY`
still exists as an optional config value in `config.py` in case you want to
switch to Google Maps later for higher-quality autocomplete, but it is not
required or used by default.)

## What's new since the first build
- **Pickup/Drop boxes**: tap either box to activate it, then either type an
  address (free OpenStreetMap-based suggestions within the 5 km zone) or tap
  the map to drop a pin — the box fills in with the address either way.
- **Sound alert for drivers**: a chime plays (plus a phone vibration) the
  instant a new ride request appears in a driver's feed.
- **Live driver tracking**: passengers see the driver's marker move on the
  map in real time, with a driving route drawn from the driver to
  pickup/drop (via the free OSRM routing service).
- **Turn-by-turn navigation for drivers**: a "Navigate" button opens Google
  Maps directly (app or browser) with turn-by-turn directions to the
  pickup or drop point — this is a plain web link, not the Maps API, so it
  needs no API key or billing account.
- **Admin Settings page**: change your own password, and create additional
  admin accounts — the only way new admins can ever be added.

### A note on address suggestion quality
Nominatim's free search is decent for towns, roads, and named places, but
less exhaustive than Google's for very small/obscure landmarks. For a
single town like Naharkatia this is usually a fine trade for zero cost and
zero setup friction. If you later want Google-quality suggestions, set
`GOOGLE_MAPS_API_KEY` and ask to switch the autocomplete over — the rest of
the app doesn't need to change.

## Login
Phone number + password, kept intentionally simple for v1 as requested.
Three roles, one login page with tabs: **Passenger**, **Driver**, **Admin**. (Internally the code still calls the passenger model "Rider" — same thing, just a UI label.)

**There is no shared/default admin login anymore.** Your own admin account is
created automatically the first time the app boots, from the `ADMIN_PHONE`
and `ADMIN_PASSWORD` environment variables (set these in Render before your
first deploy — see `.env.example`). If you forget to set them before first
boot, run `python create_admin.py "Your Name" <phone> <password>` once.

Once you're logged in as admin, go to **Settings** to change your password
any time, and to create additional admin accounts — that's the *only* way
new admins can be created; there is no public admin sign-up page.

New drivers self-register but stay **pending** until an admin approves them
from the Control Panel — they can't go online before that.

Optional demo accounts (run `python seed.py` once after first deploy):
- Passenger: `8000000001` / `rider123`
- Driver (pre-approved): `8000000002` / `driver123`

## Running locally

```bash
pip install -r requirements.txt
python app.py
```

Visit http://localhost:5000 — it uses a local `naharkatiago.db` SQLite file
automatically (no Postgres needed for local testing).

## Deploying for free — Render + Neon

### 1. Create the Neon database
1. Go to https://neon.tech → sign up free → **New Project**.
2. Copy the **connection string** shown (starts with `postgresql://...`,
   includes `?sslmode=require`).

### 2. Push this code to GitHub
Create a new repo and push this folder's contents to it.

### 3. Deploy to Render
1. Go to https://render.com → sign up free → **New +** → **Blueprint**.
2. Connect your GitHub repo — Render will read `render.yaml` automatically.
3. When prompted, paste your Neon connection string into the `DATABASE_URL`
   environment variable field.
4. Deploy. Render's free web service plan is enough to run this.

(No Blueprint? Create a **New Web Service** manually instead: build command
`pip install -r requirements.txt`, start command `gunicorn app:app`, and add
the `SECRET_KEY` and `DATABASE_URL` environment variables yourself.)

On first boot the app automatically creates all tables and the default admin
account — no manual migration step needed.

### 4. First admin login
Go to `https://<your-app>.onrender.com/login?role=admin`, log in with the
default admin credentials above, and:
1. Change the admin password (see note above).
2. Approve any drivers who register.

> Render's free tier spins the service down after inactivity, so the first
> request after a while will be slow (~30-50s) while it wakes up — normal for
> free hosting, not a bug.

## How the "ride disappears" mechanic works
`blueprints/driver.py::accept_ride` runs a single conditional SQL `UPDATE`:

```sql
UPDATE rides SET driver_id = :me, status = 'accepted'
WHERE id = :ride_id AND status = 'requested' AND driver_id IS NULL
```

Whichever driver's request reaches the database first wins — the database
guarantees only one `UPDATE` can match the row. Every other driver's
subsequent `available-rides` poll simply no longer includes that ride, because
its `status` is no longer `'requested'`. No websockets, message queues, or
extra services needed — just correct use of the database's own atomicity.

## Project structure

```
naharkatiago/
├── app.py              # app factory, login loader, seeds default admin
├── config.py           # service area (Naharkatia, 5km), fare rates, DB URL
├── models.py           # Rider, Driver, Admin, Ride + haversine distance helper
├── extensions.py       # db, login_manager singletons
├── seed.py             # optional demo account seeder
├── blueprints/
│   ├── auth.py          # register/login/logout for all 3 roles
│   ├── rider.py         # request ride, live status, cancel, rate
│   ├── driver.py        # go online/offline, accept, arrived/start/complete
│   └── admin.py         # control panel: approve, block, live rides
├── templates/           # Jinja2 templates (mobile-first)
├── static/css/style.css # design system - teal/amber theme
├── static/js/           # rider.js (map + booking + tracking), driver.js (feed)
├── requirements.txt
├── render.yaml          # one-click Render Blueprint
└── .env.example
```

## Next steps you may want (not built yet, by design — keeping v1 simple)
- A proper "change password" / admin settings screen
- Geocoded address search (currently pickup/drop are set by tapping the map;
  address fields are just free-text labels) — would need a geocoding API key
- Live driver-location tracking on the passenger's map during the trip
- SMS/OTP verification instead of plain password login
- Payment integration (currently fare is just calculated and displayed —
  cash-on-trip is assumed, same as most local auto/bike services)
