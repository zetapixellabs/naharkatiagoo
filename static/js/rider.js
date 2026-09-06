(function () {
  const cfg = window.NGO;

  const STATUS_LABELS = {
    requested: "Looking for a nearby driver…",
    accepted: "Driver is on the way",
    arrived: "Driver has arrived",
    ongoing: "Trip in progress",
    completed: "Trip completed",
    cancelled: "Ride cancelled",
  };

  function haversine(lat1, lng1, lat2, lng2) {
    const R = 6371;
    const toRad = (d) => (d * Math.PI) / 180;
    const dLat = toRad(lat2 - lat1);
    const dLng = toRad(lng2 - lng1);
    const a =
      Math.sin(dLat / 2) ** 2 +
      Math.cos(toRad(lat1)) * Math.cos(toRad(lat2)) * Math.sin(dLng / 2) ** 2;
    return 2 * R * Math.asin(Math.sqrt(a));
  }

  // ---------------- Free geocoding helpers (OpenStreetMap Nominatim) ----------------
  function nominatimBox() {
    // Rough bounding box around the service circle, used to bias/limit search results.
    const kmPerDegLat = 111.0;
    const kmPerDegLng = 111.0 * Math.cos((cfg.centerLat * Math.PI) / 180);
    const dLat = cfg.radiusKm / kmPerDegLat;
    const dLng = cfg.radiusKm / kmPerDegLng;
    const left = cfg.centerLng - dLng, right = cfg.centerLng + dLng;
    const top = cfg.centerLat + dLat, bottom = cfg.centerLat - dLat;
    return `${left},${top},${right},${bottom}`;
  }

  function searchPlaces(query, cb) {
    if (!query || query.trim().length < 2) return cb([]);
    const url = `https://nominatim.openstreetmap.org/search?format=json&q=${encodeURIComponent(query)}` +
      `&viewbox=${nominatimBox()}&bounded=1&countrycodes=in&limit=5&addressdetails=0`;
    fetch(url, { headers: { Accept: "application/json" } })
      .then((r) => r.json())
      .then((results) => cb(results || []))
      .catch(() => cb([]));
  }

  function reverseGeocode(lat, lng, cb) {
    const url = `https://nominatim.openstreetmap.org/reverse?format=json&lat=${lat}&lon=${lng}&zoom=18`;
    fetch(url, { headers: { Accept: "application/json" } })
      .then((r) => r.json())
      .then((data) => cb(data && data.display_name ? data.display_name : `${lat.toFixed(5)}, ${lng.toFixed(5)}`))
      .catch(() => cb(`${lat.toFixed(5)}, ${lng.toFixed(5)}`));
  }

  function wireAutocomplete(input, suggestionsEl, onPick) {
    let debounceTimer = null;
    input.addEventListener("input", () => {
      clearTimeout(debounceTimer);
      const q = input.value;
      debounceTimer = setTimeout(() => {
        searchPlaces(q, (results) => {
          if (!results.length) {
            suggestionsEl.innerHTML = "";
            suggestionsEl.style.display = "none";
            return;
          }
          suggestionsEl.innerHTML = results
            .map((r, i) => `<div class="pin-suggestion" data-i="${i}">${r.display_name}</div>`)
            .join("");
          suggestionsEl.style.display = "block";
          suggestionsEl.querySelectorAll(".pin-suggestion").forEach((el) => {
            el.addEventListener("click", () => {
              const r = results[el.dataset.i];
              onPick(parseFloat(r.lat), parseFloat(r.lon), r.display_name);
              suggestionsEl.innerHTML = "";
              suggestionsEl.style.display = "none";
            });
          });
        });
      }, 400); // debounce so we don't hammer the free Nominatim server
    });
    document.addEventListener("click", (e) => {
      if (e.target !== input && !suggestionsEl.contains(e.target)) {
        suggestionsEl.style.display = "none";
      }
    });
  }

  // ---------------- Booking screen ----------------
  if (!cfg.hasActiveRide && document.getElementById("map")) {
    const map = L.map("map").setView([cfg.centerLat, cfg.centerLng], 14);
    L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
      attribution: "&copy; OpenStreetMap contributors",
      maxZoom: 18,
    }).addTo(map);

    L.circle([cfg.centerLat, cfg.centerLng], {
      radius: cfg.radiusKm * 1000,
      color: "#0b6e5e",
      fillColor: "#0b6e5e",
      fillOpacity: 0.06,
      weight: 1.5,
    }).addTo(map);

    let pickup = null, drop = null;
    let pickupMarker = null, dropMarker = null;
    let mode = "pickup";

    const pickupField = document.getElementById("field-pickup");
    const dropField = document.getElementById("field-drop");
    const pickupInput = document.getElementById("pickup_address");
    const dropInput = document.getElementById("drop_address");
    const pickupSuggestions = document.getElementById("pickup-suggestions");
    const dropSuggestions = document.getElementById("drop-suggestions");
    const requestBtn = document.getElementById("request-ride-btn");
    const fareEl = document.getElementById("fare-estimate");
    const errEl = document.getElementById("request-error");

    function setMode(m) {
      mode = m;
      pickupField.classList.toggle("active", m === "pickup");
      dropField.classList.toggle("active", m === "drop");
    }
    pickupField.addEventListener("click", () => setMode("pickup"));
    dropField.addEventListener("click", () => setMode("drop"));
    setMode("pickup");

    function pinDivIcon(color, letter) {
      return L.divIcon({
        html: `<div class="ngo-pin" style="background:${color}"><span>${letter}</span></div>`,
        className: "", iconSize: [28, 28], iconAnchor: [14, 28],
      });
    }

    function placePin(kind, lat, lng, label) {
      if (kind === "pickup") {
        pickup = { lat, lng };
        if (pickupMarker) map.removeLayer(pickupMarker);
        pickupMarker = L.marker([lat, lng], { icon: pinDivIcon("#0b6e5e", "P") }).addTo(map);
        if (label !== undefined) pickupInput.value = label;
      } else {
        drop = { lat, lng };
        if (dropMarker) map.removeLayer(dropMarker);
        dropMarker = L.marker([lat, lng], { icon: pinDivIcon("#d4901f", "D") }).addTo(map);
        if (label !== undefined) dropInput.value = label;
      }
      refreshEstimate();
    }

    function estimateFare(km) {
      if (km <= cfg.freeKm) return cfg.baseFare;
      return cfg.baseFare + (km - cfg.freeKm) * cfg.perKmRate;
    }

    function refreshEstimate() {
      if (pickup && drop) {
        const km = haversine(pickup.lat, pickup.lng, drop.lat, drop.lng);
        const fare = estimateFare(km);
        fareEl.textContent = `Approx. ${km.toFixed(1)} km · Estimated fare ₹${fare.toFixed(0)}`;
        requestBtn.disabled = false;
        requestBtn.textContent = "Request Ride";
      } else {
        requestBtn.disabled = true;
        requestBtn.textContent = "Set pickup and drop first";
        fareEl.textContent = "";
      }
    }

    map.on("click", (e) => {
      const { lat, lng } = e.latlng;
      const kind = mode;
      placePin(kind, lat, lng);
      reverseGeocode(lat, lng, (label) => {
        if (kind === "pickup") pickupInput.value = label;
        else dropInput.value = label;
      });
      if (kind === "pickup") setMode("drop");
    });

    wireAutocomplete(pickupInput, pickupSuggestions, (lat, lng, label) => {
      placePin("pickup", lat, lng, label);
      map.panTo([lat, lng]);
      setMode("drop");
    });
    wireAutocomplete(dropInput, dropSuggestions, (lat, lng, label) => {
      placePin("drop", lat, lng, label);
      map.panTo([lat, lng]);
    });

    document.getElementById("use-location").addEventListener("click", () => {
      if (!navigator.geolocation) return;
      navigator.geolocation.getCurrentPosition((pos) => {
        const lat = pos.coords.latitude, lng = pos.coords.longitude;
        placePin("pickup", lat, lng);
        reverseGeocode(lat, lng, (label) => { pickupInput.value = label; });
        map.setView([lat, lng], 15);
        setMode("drop");
      });
    });

    // ---- Vehicle type selection ----
    let selectedVehicleType = cfg.enabledVehicleTypes && cfg.enabledVehicleTypes.length
      ? cfg.enabledVehicleTypes[0] : "Auto";

    const vtBtns = document.querySelectorAll(".vehicle-type-btn:not(.locked)");
    vtBtns.forEach((btn) => {
      btn.addEventListener("click", () => {
        vtBtns.forEach((b) => b.classList.remove("selected"));
        btn.classList.add("selected");
        selectedVehicleType = btn.dataset.vtype;
      });
    });

    requestBtn.addEventListener("click", () => {
      errEl.style.display = "none";
      requestBtn.disabled = true;
      requestBtn.textContent = "Requesting…";
      fetch("/rider/api/request-ride", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          pickup_lat: pickup.lat, pickup_lng: pickup.lng,
          drop_lat: drop.lat, drop_lng: drop.lng,
          pickup_address: pickupInput.value,
          drop_address: dropInput.value,
          vehicle_type: selectedVehicleType,
        }),
      })
        .then((r) => r.json().then((body) => ({ ok: r.ok, body })))
        .then(({ ok, body }) => {
          if (!ok) {
            errEl.textContent = body.error || "Could not request ride.";
            errEl.style.display = "block";
            requestBtn.disabled = false;
            requestBtn.textContent = "Request Ride";
            return;
          }
          window.location.reload();
        });
    });
  }

  // ---------------- Active ride tracking ----------------
  const activeCard = document.getElementById("active-ride-card");
  if (activeCard) {
    const rideId = cfg.activeRideId;
    const detailsEl = document.getElementById("ride-details");
    const badgeEl = document.getElementById("ride-status-badge");

    let activeMap = null, pickupMarker = null, dropMarker = null, driverMarker = null;
    let routeLine = null, lastRouteFor = null;

    const mapEl = document.getElementById("active-map");
    if (mapEl) {
      const initial = cfg.activeRide;
      activeMap = L.map("active-map").setView([initial.pickup_lat, initial.pickup_lng], 15);
      L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
        attribution: "&copy; OpenStreetMap contributors",
        maxZoom: 18,
      }).addTo(activeMap);
      pickupMarker = L.marker([initial.pickup_lat, initial.pickup_lng]).addTo(activeMap).bindPopup("Pickup");
      dropMarker = L.marker([initial.drop_lat, initial.drop_lng]).addTo(activeMap).bindPopup("Drop");
      const bounds = L.latLngBounds([
        [initial.pickup_lat, initial.pickup_lng],
        [initial.drop_lat, initial.drop_lng],
      ]);
      activeMap.fitBounds(bounds, { padding: [40, 40] });
    }

    const driverIcon = L.divIcon({
      html: '<div class="driver-dot">🛵</div>',
      className: "",
      iconSize: [34, 34],
      iconAnchor: [17, 17],
    });

    function drawRoute(fromLat, fromLng, toLat, toLng, leg) {
      // Free OSRM public routing server - fetched once per leg (not every
      // 3s poll) to be a good citizen of the shared free service.
      const url = `https://router.project-osrm.org/route/v1/driving/${fromLng},${fromLat};${toLng},${toLat}?overview=full&geometries=geojson`;
      fetch(url)
        .then((r) => r.json())
        .then((data) => {
          if (!data.routes || !data.routes[0]) return;
          const coords = data.routes[0].geometry.coordinates.map(([lng, lat]) => [lat, lng]);
          if (routeLine) activeMap.removeLayer(routeLine);
          routeLine = L.polyline(coords, { color: "#0b6e5e", weight: 4 }).addTo(activeMap);
        })
        .catch(() => {});
      lastRouteFor = leg;
    }

    function updateDriverMarker(ride) {
      if (!activeMap || !ride.driver_lat || !ride.driver_lng) return;
      const pos = [ride.driver_lat, ride.driver_lng];
      if (driverMarker) {
        driverMarker.setLatLng(pos);
      } else {
        driverMarker = L.marker(pos, { icon: driverIcon }).addTo(activeMap).bindPopup(ride.driver_name || "Driver");
      }

      const leg = ["accepted", "arrived"].includes(ride.status) ? "to_pickup" : "to_drop";
      if (lastRouteFor !== leg + ride.status) {
        const dest = leg === "to_pickup"
          ? [ride.pickup_lat, ride.pickup_lng]
          : [ride.drop_lat, ride.drop_lng];
        drawRoute(ride.driver_lat, ride.driver_lng, dest[0], dest[1], leg + ride.status);
      }
    }

    function render(ride) {
      badgeEl.textContent = ride.status;
      badgeEl.className = "badge badge-" + ride.status;
      updateDriverMarker(ride);

      let statusLine = STATUS_LABELS[ride.status] || "";
      if (ride.status === "cancelled" && ride.cancelled_by === "driver") {
        statusLine = "Your driver had to cancel — finding you another ride…";
      } else if (ride.status === "cancelled" && ride.cancelled_by === "rider") {
        statusLine = "You cancelled this ride.";
      }
      let html = `<p class="muted">${statusLine}</p>`;
      html += `<div class="ride-row"><div>
        <div class="ride-addr">${ride.pickup_address || "Pickup"} → ${ride.drop_address || "Drop"}</div>
        <div class="ride-sub">${ride.distance_km} km</div>
      </div><div class="fare">₹${ride.fare}</div></div>`;

      if (ride.driver_name) {
        html += `<div class="person-card">
          <div class="person-avatar">🛵</div>
          <div class="person-info">
            <strong>${ride.driver_name}</strong>
            <div class="muted">${ride.driver_vehicle_type || ""} · ${ride.driver_vehicle_name || ""} · ${ride.driver_vehicle_number || ""}</div>
          </div>
          <a class="btn-call" href="tel:${ride.driver_phone}">📞 Call</a>
        </div>`;
      }

      if (["requested", "accepted"].includes(ride.status)) {
        html += `<button class="btn btn-danger" id="cancel-btn">Cancel ride</button>`;
      }

      if (ride.status === "completed") {
        html += `<div id="rate-block">
          <label>Rate your driver</label>
          <div class="stars" id="stars">
            ${[1, 2, 3, 4, 5].map((n) => `<span data-n="${n}">★</span>`).join("")}
          </div>
        </div>`;
      }

      detailsEl.innerHTML = html;

      const cancelBtn = document.getElementById("cancel-btn");
      if (cancelBtn) {
        cancelBtn.addEventListener("click", async () => {
          const confirmed = await window.NGOUI.confirm({
            icon: "🚕",
            title: "Cancel this ride?",
            message: "If a driver has already accepted, they'll be notified right away.",
            confirmText: "Yes, cancel ride",
            cancelText: "Keep ride",
            danger: true,
          });
          if (!confirmed) return;
          cancelBtn.disabled = true;
          cancelBtn.textContent = "Cancelling…";
          fetch(`/rider/api/ride/${rideId}/cancel`, { method: "POST" })
            .then((r) => r.json().then((body) => ({ ok: r.ok, body })))
            .then(({ ok, body }) => {
              if (!ok) {
                window.NGOUI.toast(body.error || "Could not cancel ride.", "error");
                cancelBtn.disabled = false;
                cancelBtn.textContent = "Cancel ride";
                return;
              }
              window.location.reload();
            });
        });
      }

      const starsEl = document.getElementById("stars");
      if (starsEl) {
        starsEl.querySelectorAll("span").forEach((span) => {
          span.addEventListener("click", () => {
            const n = parseInt(span.dataset.n, 10);
            fetch(`/rider/api/ride/${rideId}/rate`, {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ stars: n }),
            }).then(() => {
              starsEl.querySelectorAll("span").forEach((s, i) => {
                s.classList.toggle("active", i < n);
              });
              starsEl.style.pointerEvents = "none";
            });
          });
        });
      }
    }

    function poll() {
      fetch(`/rider/api/ride/${rideId}`)
        .then((r) => r.json())
        .then((data) => {
          render(data.ride);
          if (["requested", "accepted", "arrived", "ongoing"].includes(data.ride.status)) {
            setTimeout(poll, 3000);
          } else if (data.ride.status === "cancelled" && data.ride.cancelled_by === "driver") {
            // The driver bailed on an accepted ride - the backend has already
            // opened a fresh request for us behind the scenes, so refresh
            // shortly to land on it instead of leaving the passenger stuck
            // looking at a dead "cancelled" screen.
            window.NGOUI.toast("Your driver cancelled — rebooking you automatically…");
            setTimeout(() => window.location.reload(), 2200);
          }
        });
    }
    poll();
  }
})();
