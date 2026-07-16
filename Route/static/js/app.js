/* RouteAI frontend — talks only to our own Flask API (/api/*), which in
   turn is powered entirely by the custom dataset + graph algorithms.
   No Google Maps / Mapbox / HERE / TomTom script or API key is used —
   only Leaflet + OpenStreetMap tiles for the base map canvas. */

const state = {
  locations: [],
  preference: "fastest",
  stopCount: 0,
  map: null,
  routeLayer: null,
  altLayers: [],
  markerLayer: null,
};

const el = (id) => document.getElementById(id);

// ---------------------------------------------------------------------
// Map setup
// ---------------------------------------------------------------------
function initMap() {
  state.map = L.map("map", { zoomControl: false }).setView([19.09, 72.90], 12);
  L.control.zoom({ position: "bottomright" }).addTo(state.map);

  L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
    attribution: "&copy; OpenStreetMap contributors",
    maxZoom: 19,
  }).addTo(state.map);

  state.routeLayer = L.layerGroup().addTo(state.map);
  state.markerLayer = L.layerGroup().addTo(state.map);
}

// ---------------------------------------------------------------------
// Load locations & populate dropdowns
// ---------------------------------------------------------------------
async function loadLocations() {
  const res = await fetch("/api/locations");
  state.locations = await res.json();

  populateSelect(el("start"));
  populateSelect(el("destination"));

  // Draw all intersections faintly on the map for context
  state.locations.forEach((loc) => {
    L.circleMarker([loc.lat, loc.lon], {
      radius: loc.type === "landmark" ? 4 : 2.5,
      color: loc.type === "landmark" ? "#8B7CF6" : "#B9C4C2",
      fillColor: loc.type === "landmark" ? "#8B7CF6" : "#B9C4C2",
      fillOpacity: 0.8,
      weight: 1,
    }).bindTooltip(loc.name, { direction: "top", opacity: 0.85 })
      .addTo(state.markerLayer);
  });

  setStatus(`Network ready — ${state.locations.length} locations`, "ok");

  // sensible defaults
  if (state.locations.length > 1) {
    el("start").value = state.locations[0].id;
    el("destination").value = state.locations[state.locations.length - 1].id;
  }
}

function populateSelect(selectEl) {
  selectEl.innerHTML = "";
  const sorted = [...state.locations].sort((a, b) => a.name.localeCompare(b.name));
  sorted.forEach((loc) => {
    const opt = document.createElement("option");
    opt.value = loc.id;
    opt.textContent = loc.name;
    selectEl.appendChild(opt);
  });
}

function setStatus(text, kind) {
  const pill = el("status-pill");
  pill.textContent = text;
  pill.className = "status-pill " + (kind || "");
}

// ---------------------------------------------------------------------
// Stops UI
// ---------------------------------------------------------------------
function addStopRow() {
  state.stopCount += 1;
  const id = `stop-${state.stopCount}`;
  const row = document.createElement("div");
  row.className = "stop-row";
  row.dataset.id = id;

  const select = document.createElement("select");
  select.id = id;
  populateSelect(select);
  row.appendChild(select);

  const removeBtn = document.createElement("button");
  removeBtn.type = "button";
  removeBtn.className = "stop-remove";
  removeBtn.textContent = "×";
  removeBtn.onclick = () => row.remove();
  row.appendChild(removeBtn);

  el("stops-list").appendChild(row);
}

// ---------------------------------------------------------------------
// Preference toggle
// ---------------------------------------------------------------------
function initPreferenceToggle() {
  const buttons = document.querySelectorAll("#preference-toggle .seg");
  buttons.forEach((btn) => {
    btn.addEventListener("click", () => {
      buttons.forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      state.preference = btn.dataset.value;
    });
  });
}

// ---------------------------------------------------------------------
// Route request
// ---------------------------------------------------------------------
async function findRoute(e) {
  e.preventDefault();

  const start = el("start").value;
  const destination = el("destination").value;
  const stops = Array.from(document.querySelectorAll(".stop-row select"))
    .map((s) => s.value)
    .filter(Boolean);

  const departureVal = el("departure").value; // "HH:MM"
  const departureHour = departureVal ? parseInt(departureVal.split(":")[0], 10) : null;

  const payload = {
    start,
    destination,
    stops,
    preference: state.preference,
    optimize_stops: el("optimize-stops").checked,
    avoid_traffic: el("avoid-traffic").checked,
    avoid_construction: el("avoid-construction").checked,
    departure_hour: departureHour,
    alternatives: stops.length === 0,
  };

  const btn = el("find-route-btn");
  btn.disabled = true;
  btn.querySelector("span").textContent = "Calculating…";
  setStatus("Computing route…", "");

  try {
    const res = await fetch("/api/route", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const data = await res.json();

    if (!res.ok) {
      setStatus(data.error || "No route found", "err");
      el("route-panel").classList.add("hidden");
      el("empty-state").classList.remove("hidden");
      return;
    }

    renderRoute(data);
    setStatus("Route ready", "ok");
  } catch (err) {
    console.error(err);
    setStatus("Request failed", "err");
  } finally {
    btn.disabled = false;
    btn.querySelector("span").textContent = "Find Best Route";
  }
}

// ---------------------------------------------------------------------
// Rendering
// ---------------------------------------------------------------------
function renderRoute(data) {
  const best = data.best_route;
  el("empty-state").classList.add("hidden");

  drawRouteOnMap(best, data.alternatives || []);
  renderRoutePanel(best, data.alternatives || []);
}

function pathToLatLngs(path, nodeCoords) {
  return path.map((nid) => {
    const c = nodeCoords[nid];
    return [c.lat, c.lon];
  });
}

function drawRouteOnMap(best, alternatives) {
  state.routeLayer.clearLayers();

  // Alternatives first (drawn underneath, muted)
  alternatives.slice(1).forEach((alt) => {
    if (!alt.path) return;
    const coords = alt.path.map((nid) => {
      const loc = state.locations.find((l) => l.id === nid);
      return loc ? [loc.lat, loc.lon] : null;
    }).filter(Boolean);
    L.polyline(coords, {
      color: "#8B7CF6", weight: 4, opacity: 0.35, dashArray: "2 8",
    }).addTo(state.routeLayer);
  });

  // Best route
  const coords = best.path.map((nid) => {
    const loc = state.locations.find((l) => l.id === nid);
    return loc ? [loc.lat, loc.lon] : null;
  }).filter(Boolean);

  const line = L.polyline(coords, {
    color: "#48E0B0", weight: 5, opacity: 0.95, lineJoin: "round",
  }).addTo(state.routeLayer);

  // Start / end markers
  const startLoc = state.locations.find((l) => l.id === best.path[0]);
  const endLoc = state.locations.find((l) => l.id === best.path[best.path.length - 1]);

  if (startLoc) {
    L.circleMarker([startLoc.lat, startLoc.lon], {
      radius: 7, color: "#48E0B0", fillColor: "#48E0B0", fillOpacity: 1, weight: 2,
    }).bindPopup(`<b>Start</b><br>${startLoc.name}`).addTo(state.routeLayer);
  }
  if (endLoc) {
    L.circleMarker([endLoc.lat, endLoc.lon], {
      radius: 7, color: "#FF6B6B", fillColor: "#FF6B6B", fillOpacity: 1, weight: 2,
    }).bindPopup(`<b>Destination</b><br>${endLoc.name}`).addTo(state.routeLayer);
  }

  // Intermediate waypoints, if any
  if (best.waypoint_order && best.waypoint_order.length > 2) {
    best.waypoint_order.slice(1, -1).forEach((nid, i) => {
      const loc = state.locations.find((l) => l.id === nid);
      if (!loc) return;
      L.circleMarker([loc.lat, loc.lon], {
        radius: 6, color: "#FFB84C", fillColor: "#FFB84C", fillOpacity: 1, weight: 2,
      }).bindPopup(`<b>Stop ${i + 1}</b><br>${loc.name}`).addTo(state.routeLayer);
    });
  }

  state.map.fitBounds(line.getBounds(), { padding: [60, 60] });
}

function renderRoutePanel(best, alternatives) {
  const panel = el("route-panel");
  panel.classList.remove("hidden");
  panel.innerHTML = "";

  // --- Summary card -----------------------------------------------------
  const summary = document.createElement("div");
  summary.className = "route-summary-card";
  summary.innerHTML = `
    <div class="route-summary-top">
      <span class="label">Best Route</span>
      <span class="score-badge">${best.efficiency_score ?? "—"}<span style="color:var(--text-faint); font-weight:400;">/100</span></span>
    </div>
    <div class="stat-grid">
      <div class="stat">
        <div class="num">${best.total_distance_km}<span class="unit">km</span></div>
        <div class="lbl">Distance</div>
      </div>
      <div class="stat">
        <div class="num">${Math.round(best.total_time_min)}<span class="unit">min</span></div>
        <div class="lbl">Est. travel time</div>
      </div>
      <div class="stat">
        <div class="num">${best.num_turns}</div>
        <div class="lbl">Turns / intersections</div>
      </div>
      <div class="stat">
        <div class="num" style="font-size:15px;">${best.eta || "—"}</div>
        <div class="lbl">Estimated arrival</div>
      </div>
    </div>
  `;
  panel.appendChild(summary);

  // --- Waypoint order (multi-stop) --------------------------------------
  if (best.waypoint_names && best.waypoint_names.length > 2) {
    const wp = document.createElement("div");
    wp.className = "route-summary-card";
    wp.innerHTML = `<div class="route-summary-top"><span class="label">Optimized Stop Order</span></div>
      <div style="font-size:13px; line-height:1.7;">${best.waypoint_names.map((n, i) =>
        `<span style="font-family:var(--font-mono); color:var(--text-faint);">${i + 1}.</span> ${n}`
      ).join("<br>")}</div>`;
    panel.appendChild(wp);
  }

  // --- Turn-by-turn trace ------------------------------------------------
  const traceCard = document.createElement("div");
  traceCard.className = "route-summary-card";
  const traceHtml = best.segments.map((seg) => {
    let flag = "";
    if (seg.traffic_level === "High") flag = `<span class="flag high">Heavy traffic</span>`;
    else if (seg.traffic_level === "Moderate") flag = `<span class="flag moderate">Moderate</span>`;
    if (seg.road_status === "Under Construction") flag += `<span class="flag construction">Construction</span>`;
    return `<div class="trace-step">
      <div class="seg-road">${seg.from_name} → ${seg.to_name} ${flag}</div>
      <div class="seg-meta">${seg.road_id} · ${seg.distance_km} km · ${seg.travel_time_min} min · ${seg.road_type}</div>
    </div>`;
  }).join("");
  traceCard.innerHTML = `<div class="route-summary-top"><span class="label">Turn-by-turn</span></div>
    <div class="trace">${traceHtml}</div>`;
  panel.appendChild(traceCard);

  // --- Alternatives --------------------------------------------------
  if (alternatives.length > 1) {
    const altCard = document.createElement("div");
    altCard.className = "alt-routes";
    altCard.innerHTML = `<div class="section-label">Alternative Routes</div>`;
    alternatives.slice(1).forEach((alt) => {
      const row = document.createElement("div");
      row.className = "alt-row";
      row.innerHTML = `<span>Score ${alt.efficiency_score}</span>
        <span class="alt-time">${Math.round(alt.total_time_min)} min</span>
        <span class="alt-dist">${alt.total_distance_km} km</span>`;
      altCard.appendChild(row);
    });
    panel.appendChild(altCard);
  }

  // --- Actions ------------------------------------------------------
  const actions = document.createElement("div");
  actions.className = "panel-actions";
  actions.innerHTML = `
    <button type="button" class="btn-ghost" id="download-csv">Download CSV</button>
    <button type="button" class="btn-ghost" id="print-route">Export / Print</button>
  `;
  panel.appendChild(actions);

  el("download-csv").onclick = () => { window.location.href = "/api/route/csv"; };
  el("print-route").onclick = () => window.print();
}

// ---------------------------------------------------------------------
// Init
// ---------------------------------------------------------------------
document.addEventListener("DOMContentLoaded", () => {
  initMap();
  initPreferenceToggle();
  loadLocations();

  el("add-stop").addEventListener("click", addStopRow);
  el("route-form").addEventListener("submit", findRoute);
});
