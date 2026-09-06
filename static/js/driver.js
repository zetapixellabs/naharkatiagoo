(function () {
  const toggle = document.getElementById("online-toggle");
  if (!toggle) return; // pending/blocked drivers see no controls

  const onlineLabel = document.getElementById("online-label");
  const locError = document.getElementById("location-error");
  const feedCard = document.getElementById("ride-feed-card");
  const feedEl = document.getElementById("ride-feed");
  const activeCard = document.getElementById("active-ride-card");
  const activeBadge = document.getElementById("active-badge");
  const activeDetails = document.getElementById("active-ride-details");

  let pollTimer = null;
  let watchId = null;
  let lastLocationSent = 0;
  let knownRideIds = new Set();
  let audioCtx = null;

  let activeMap = null, driverMapMarker = null, pickupMapMarker = null;

  // ---------------- New-ride alarm ----------------
  // Synthesized chime (no audio file needed) + vibration, so it works the
  // instant this loads with zero extra assets to host.
  function playAlarm() {
    try {
      audioCtx = audioCtx || new (window.AudioContext || window.webkitAudioContext)();
      const now = audioCtx.currentTime;
      [0, 0.32, 0.64].forEach((offset, i) => {
        const osc = audioCtx.createOscillator();
        const gain = audioCtx.createGain();
        osc.type = "sine";
        osc.frequency.setValueAtTime(i % 2 === 0 ? 880 : 1046.5, now + offset);
        gain.gain.setValueAtTime(0.0001, now + offset);
        gain.gain.exponentialRampToValueAtTime(0.35, now + offset + 0.02);
        gain.gain.exponentialRampToValueAtTime(0.0001, now + offset + 0.28);
        osc.connect(gain).connect(audioCtx.destination);
        osc.start(now + offset);
        osc.stop(now + offset + 0.3);
      });
    } catch (e) { /* Web Audio unsupported - fail silently */ }
    if (navigator.vibrate) navigator.vibrate([200, 100, 200, 100, 200]);
  }

  // ---------------- Location tracking ----------------
  function startLocationWatch() {
    stopLocationWatch();
    if (!navigator.geolocation) return;
    watchId = navigator.geolocation.watchPosition(
      (pos) => {
        const now = Date.now();
        if (now - lastLocationSent < 4000) return; // throttle uploads to ~4s
        lastLocationSent = now;
        const loc = { lat: pos.coords.latitude, lng: pos.coords.longitude };
        fetch("/driver/api/update-location", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(loc),
        });
        if (driverMapMarker) driverMapMarker.setLatLng([loc.lat, loc.lng]);
      },
      () => {},
      { enableHighAccuracy: true, maximumAge: 3000, timeout: 8000 }
    );
  }

  function stopLocationWatch() {
    if (watchId !== null && navigator.geolocation) navigator.geolocation.clearWatch(watchId);
    watchId = null;
  }

  function getLocationOnce() {
    return new Promise((resolve) => {
      if (!navigator.geolocation) return resolve(null);
      navigator.geolocation.getCurrentPosition(
        (pos) => resolve({ lat: pos.coords.latitude, lng: pos.coords.longitude }),
        () => resolve(null)
      );
    });
  }

  function setOnlineUI(isOnline) {
    onlineLabel.textContent = isOnline ? "You're online and visible to passengers" : "You're currently offline";
    feedCard.style.display = isOnline ? "block" : "none";
    if (isOnline) {
      poll();
      startLocationWatch();
    } else {
      clearTimeout(pollTimer);
      stopLocationWatch();
      activeCard.style.display = "none";
      knownRideIds.clear();
    }
  }

  toggle.addEventListener("change", async () => {
    locError.style.display = "none";
    if (toggle.checked) {
      // Unlocks audio playback on some mobile browsers, which require a
      // user gesture before any sound can play - this click is that gesture.
      try {
        audioCtx = audioCtx || new (window.AudioContext || window.webkitAudioContext)();
        if (audioCtx.state === "suspended") audioCtx.resume();
      } catch (e) {}

      const loc = await getLocationOnce();
      const res = await fetch("/driver/api/go-online", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(loc || {}),
      });
      const body = await res.json();
      if (!res.ok) {
        toggle.checked = false;
        locError.textContent = body.error || "Could not go online.";
        locError.style.display = "block";
        return;
      }
      setOnlineUI(true);
    } else {
      await fetch("/driver/api/go-offline", { method: "POST" });
      setOnlineUI(false);
    }
  });

  function renderFeed(rides) {
    const incomingIds = new Set(rides.map((r) => r.id));
    const isFirstLoadThisSession = knownRideIds.size === 0 && !feedEl.dataset.everLoaded;
    const hasNewRide = rides.some((r) => !knownRideIds.has(r.id));
    feedEl.dataset.everLoaded = "1";

    if (hasNewRide && !isFirstLoadThisSession) playAlarm();
    knownRideIds = incomingIds;

    if (!rides.length) {
      feedEl.innerHTML = '<div class="empty">Waiting for ride requests…</div>';
      return;
    }
    feedEl.innerHTML = rides
      .map(
        (r, i) => `
      <div class="ride-row ${i === 0 && hasNewRide ? "ride-alert" : ""}" data-id="${r.id}">
        <div>
          <div class="ride-addr">${r.pickup_address || "Pickup"} → ${r.drop_address || "Drop"}</div>
          <div class="ride-sub">${r.distance_km} km &middot; requested ${r.created_at}</div>
        </div>
        <div style="text-align:right;">
          <div class="fare">₹${r.fare}</div>
          <button class="btn btn-primary btn-block-sm accept-btn" data-id="${r.id}">Accept</button>
        </div>
      </div>`
      )
      .join("");

    feedEl.querySelectorAll(".accept-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        btn.disabled = true;
        btn.textContent = "Accepting…";
        fetch(`/driver/api/ride/${btn.dataset.id}/accept`, { method: "POST" })
          .then((r) => r.json().then((body) => ({ ok: r.ok, body })))
          .then(({ ok, body }) => {
            if (!ok) {
              window.NGOUI.toast(body.error || "Could not accept ride.", "error");
              btn.disabled = false;
              btn.textContent = "Accept";
              poll();
              return;
            }
            poll();
          });
      });
    });
  }

  const ACTIVE_ACTIONS = {
    accepted: { next: "arrived", label: "Mark arrived at pickup" },
    arrived: { next: "start", label: "Start trip" },
    ongoing: { next: "complete", label: "Complete trip" },
  };

  function navigateUrl(ride) {
    // Deep-links into the Google Maps app (or maps.google.com in browser)
    // for real turn-by-turn navigation. This is a plain web link, not the
    // Maps API - it needs no API key and no billing account at all.
    const dest = ["accepted", "arrived"].includes(ride.status)
      ? `${ride.pickup_lat},${ride.pickup_lng}`
      : `${ride.drop_lat},${ride.drop_lng}`;
    return `https://www.google.com/maps/dir/?api=1&destination=${dest}&travelmode=driving`;
  }

  function ensureActiveMap(ride) {
    const mapEl = document.getElementById("active-map");
    if (!mapEl) return;
    const pickupPos = [ride.pickup_lat, ride.pickup_lng];
    if (!activeMap) {
      activeMap = L.map(mapEl).setView(pickupPos, 14);
      L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
        attribution: "&copy; OpenStreetMap contributors",
        maxZoom: 18,
      }).addTo(activeMap);
    }
    if (!pickupMapMarker) {
      pickupMapMarker = L.marker(pickupPos).addTo(activeMap).bindPopup("Pickup");
    }
    if (ride.driver_lat && ride.driver_lng) {
      const pos = [ride.driver_lat, ride.driver_lng];
      if (!driverMapMarker) {
        driverMapMarker = L.circleMarker(pos, {
          radius: 8, color: "#fff", weight: 2, fillColor: "#0b6e5e", fillOpacity: 1,
        }).addTo(activeMap);
      } else {
        driverMapMarker.setLatLng(pos);
      }
    }
  }

  function renderActive(ride) {
    activeBadge.textContent = ride.status;
    activeBadge.className = "badge badge-" + ride.status;
    ensureActiveMap(ride);

    let html = `<div class="ride-row"><div>
        <div class="ride-addr">${ride.pickup_address || "Pickup"} → ${ride.drop_address || "Drop"}</div>
        <div class="ride-sub">${ride.distance_km} km</div>
      </div><div class="fare">₹${ride.fare}</div></div>`;
    html += `<div class="person-card">
      <div class="person-avatar">🙋</div>
      <div class="person-info">
        <strong>${ride.rider_name}</strong>
        <div class="muted">Passenger</div>
      </div>
      <a class="btn-call" href="tel:${ride.rider_phone}">📞 Call</a>
    </div>`;

    html += `<a class="btn-navigate" href="${navigateUrl(ride)}" target="_blank" rel="noopener">🧭 Navigate to ${["accepted", "arrived"].includes(ride.status) ? "pickup" : "drop"}</a>`;

    const action = ACTIVE_ACTIONS[ride.status];
    if (action) {
      html += `<button class="btn btn-primary" id="advance-btn" data-action="${action.next}">${action.label}</button>`;
    }
    if (["accepted", "arrived"].includes(ride.status)) {
      html += `<button class="btn btn-danger" id="cancel-active-btn">Cancel this ride</button>`;
    }

    activeDetails.innerHTML = html;

    const advanceBtn = document.getElementById("advance-btn");
    if (advanceBtn) {
      advanceBtn.addEventListener("click", () => {
        advanceBtn.disabled = true;
        fetch(`/driver/api/ride/${ride.id}/${advanceBtn.dataset.action}`, { method: "POST" })
          .then((r) => r.json())
          .then(() => poll());
      });
    }
    const cancelBtn = document.getElementById("cancel-active-btn");
    if (cancelBtn) {
      cancelBtn.addEventListener("click", async () => {
        // This used to fire the cancel API on a single tap with no
        // confirmation at all - far too easy to hit by accident mid-ride.
        // Now the driver has to explicitly confirm, and the cancellation
        // is properly recorded rather than silently unwinding the ride.
        const confirmed = await window.NGOUI.confirm({
          icon: "🚫",
          title: "Cancel this ride?",
          message: "The passenger will be automatically re-queued for another driver. This will be recorded on your account.",
          confirmText: "Yes, cancel ride",
          cancelText: "Go back",
          danger: true,
        });
        if (!confirmed) return;
        cancelBtn.disabled = true;
        cancelBtn.textContent = "Cancelling…";
        fetch(`/driver/api/ride/${ride.id}/cancel`, { method: "POST" })
          .then((r) => r.json().then((body) => ({ ok: r.ok, body })))
          .then(({ ok, body }) => {
            if (!ok) {
              window.NGOUI.toast(body.error || "Could not cancel ride.", "error");
              cancelBtn.disabled = false;
              cancelBtn.textContent = "Cancel this ride";
              return;
            }
            window.NGOUI.toast("Ride cancelled.");
            poll();
          });
      });
    }
  }

  function poll() {
    clearTimeout(pollTimer);
    fetch("/driver/api/available-rides")
      .then((r) => r.json())
      .then((data) => {
        if (data.active_ride) {
          feedCard.style.display = "none";
          activeCard.style.display = "block";
          renderActive(data.active_ride);
        } else {
          feedCard.style.display = "block";
          activeCard.style.display = "none";
          activeMap = null; driverMapMarker = null; pickupMapMarker = null; // reset for next ride
          renderFeed(data.rides);
        }
        if (toggle.checked) pollTimer = setTimeout(poll, 3000);
      });
  }

  if (toggle.checked) setOnlineUI(true);
})();
