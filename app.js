/* Spirit Healer Map. Canvas units are ADT tiles (533.33 yd): lng = column, lat = row. */
(async () => {
  const MAX_NATIVE = 7;
  const PALETTE = ["#5ab4ff", "#ffb03b", "#57d38c", "#f2698a", "#b48cff", "#ffe45c", "#3fd8d4", "#ff8a4c", "#d3e0ea", "#d977d0"];
  const ABOUT = {
    release: "Colour shows which spirit healer you appear at when you die and release.",
    unstuck: "Colour shows the closest graveyard for either faction. Unconfirmed: this is the rule players report for unstuck.",
    skip: "Highlighted spots release you to a spirit healer that is not the closest one. The colour matches where you land.",
  };
  const $ = (id) => document.getElementById(id);
  let data, tileList;
  try {
    [data, tileList] = await Promise.all(["data/regions.json", "data/tiles.json"].map(async (u) => {
      const r = await fetch(u);
      if (!r.ok) throw new Error(`${u}: ${r.status}`);
      return r.json();
    }));
  } catch (e) {
    $("info").textContent = "The map data did not load. Reload the page to try again.";
    throw e;
  }
  const { sites, zones, layers, yardsPerUnit } = data;

  // --- geometry -----------------------------------------------------------
  const boxOf = (ring) => {
    let a = Infinity, b = Infinity, c = -Infinity, d = -Infinity;
    for (let i = 0; i < ring.length; i += 2) {
      a = Math.min(a, ring[i]); c = Math.max(c, ring[i]);
      b = Math.min(b, ring[i + 1]); d = Math.max(d, ring[i + 1]);
    }
    return [a, b, c, d];
  };
  const prepare = (polys) => polys.map((rings) => ({ rings, box: boxOf(rings[0]) }));
  const crossings = (ring, x, y) => {
    let inside = false;
    for (let i = 0, j = ring.length - 2; i < ring.length; j = i, i += 2) {
      const yi = ring[i + 1], yj = ring[j + 1];
      if ((yi > y) !== (yj > y) && x < ((ring[j] - ring[i]) * (y - yi)) / (yj - yi) + ring[i]) inside = !inside;
    }
    return inside;
  };
  const contains = (polys, x, y) => polys.some(({ rings, box }) =>
    x >= box[0] && x <= box[2] && y >= box[1] && y <= box[3] &&
    rings.reduce((odd, r) => odd !== crossings(r, x, y), false));

  const regions = {};
  for (const [k, list] of Object.entries(layers)) regions[k] = list.map(([site, polys]) => ({ site, polys: prepare(polys) }));
  for (const z of zones) z.polys = prepare(z.g);

  const siteAt = (layer, x, y) => {
    const hit = regions[layer].find((r) => contains(r.polys, x, y));
    return hit ? hit.site : null;
  };
  const yards = (i, x, y) => Math.hypot(sites[i].p[0] - x, sites[i].p[1] - y) * yardsPerUnit;

  // --- map ----------------------------------------------------------------
  const crs = L.extend({}, L.CRS.Simple, { transformation: new L.Transformation(4, 0, 4, 0) });
  const world = L.latLngBounds([0, 0], [46, 67]);
  const map = L.map("map", {
    crs, minZoom: 0, maxZoom: 9, zoomSnap: 0.5, zoomDelta: 1, wheelPxPerZoomLevel: 90,
    attributionControl: false, zoomControl: false,
  });
  L.control.zoom({ position: "topright" }).addTo(map);

  const EMPTY = "data:image/gif;base64,R0lGODlhAQABAAAAACH5BAEKAAEALAAAAAABAAEAAAICTAEAOw==";
  const have = new Set();
  for (const [z, cols] of Object.entries(tileList)) for (const [x, rows] of Object.entries(cols)) for (const y of rows) have.add(`${z}/${x}/${y}`);
  const Terrain = L.TileLayer.extend({
    getTileUrl(c) {
      const key = `${this._getZoomForUrl()}/${c.x}/${c.y}`;
      return have.has(key) ? `tiles/${key}.webp` : EMPTY;
    },
  });
  new Terrain("", { tileSize: 512, maxNativeZoom: MAX_NATIVE, minNativeZoom: 0, minZoom: 0, maxZoom: 9, noWrap: true, keepBuffer: 3 }).addTo(map);

  // --- overlay: one canvas redrawn after each move ------------------------
  const state = { mode: "release", faction: "A", borders: true, focus: null, probe: null };
  const layerName = (mode = state.mode) => (mode === "unstuck" ? "unstuck" : `${mode}_${state.faction}`);

  const Overlay = L.Layer.extend({
    onAdd(m) {
      this._c = L.DomUtil.create("canvas", "leaflet-zoom-animated", m.getPane("overlayPane"));
      this._c.style.pointerEvents = "none";
      m.on("moveend zoomend resize", this.draw, this);
      m.on("zoomanim", this._anim, this);
      this.draw();
    },
    _anim(e) {
      const scale = this._map.getZoomScale(e.zoom, this._zoom);
      L.DomUtil.setTransform(this._c, this._map._latLngToNewLayerPoint(this._nw, e.zoom, e.center), scale);
    },
    draw() {
      const m = this._map, size = m.getSize(), pad = size.multiplyBy(0.25).round();
      const full = size.add(pad.multiplyBy(2)), dpr = Math.min(window.devicePixelRatio || 1, 2);
      const origin = m.containerPointToLayerPoint(pad.multiplyBy(-1));
      const c = this._c;
      this._zoom = m.getZoom();
      this._nw = m.layerPointToLatLng(origin);
      L.DomUtil.setTransform(c, origin, 1);
      c.width = full.x * dpr; c.height = full.y * dpr;
      c.style.width = `${full.x}px`; c.style.height = `${full.y}px`;
      const g = c.getContext("2d"), s = 4 * 2 ** this._zoom;
      const view = [this._nw.lng, this._nw.lat, this._nw.lng + full.x / s, this._nw.lat + full.y / s];
      g.setTransform(s * dpr, 0, 0, s * dpr, -view[0] * s * dpr, -view[1] * s * dpr);
      g.lineJoin = "round";
      const trace = (polys) => {
        g.beginPath();
        for (const { rings, box } of polys) {
          if (box[2] < view[0] || box[0] > view[2] || box[3] < view[1] || box[1] > view[3]) continue;
          for (const r of rings) {
            g.moveTo(r[0], r[1]);
            for (let i = 2; i < r.length; i += 2) g.lineTo(r[i], r[i + 1]);
            g.closePath();
          }
        }
      };
      const { focus, mode } = state;
      for (const { site, polys } of regions[layerName()]) {
        const on = focus === null || focus === site;
        trace(polys);
        g.fillStyle = PALETTE[sites[site].c];
        g.globalAlpha = on ? (focus === site ? 0.5 : mode === "skip" ? 0.42 : 0.27) : 0.05;
        g.fill("evenodd");
        g.globalAlpha = on ? 0.95 : 0.15;
        g.strokeStyle = PALETTE[sites[site].c];
        g.lineWidth = (focus === site ? 2.5 : 1.4) / s;
        g.stroke();
      }
      if (state.borders) {
        g.globalAlpha = this._zoom < 3 ? 0.4 : 0.75;
        g.strokeStyle = "#fff";
        g.lineWidth = 1 / s;
        g.setLineDash([5 / s, 4 / s]);
        for (const z of zones) { trace(z.polys); g.stroke(); }
        g.setLineDash([]);
      }
      g.globalAlpha = 1;
    },
  });
  const overlay = new Overlay().addTo(map);

  // --- labels -------------------------------------------------------------
  const labels = L.layerGroup();
  for (const z of zones) {
    if (!z.r) continue;
    z.w = z.r[2] - z.r[0];
    L.marker([(z.r[1] + z.r[3]) / 2, (z.r[0] + z.r[2]) / 2], { interactive: false, keyboard: false, icon: L.divIcon({ className: "zone-label", html: "", iconSize: [0, 0] }) })
      .on("add", (e) => { e.target.getElement().textContent = z.n; }).addTo(labels);
  }
  const syncLabels = () => { map.getZoom() >= 2.5 && map.getZoom() <= 6 ? labels.addTo(map) : labels.remove(); };

  // --- healers ------------------------------------------------------------
  const NAMES = { A: "Alliance", H: "Horde" };
  const siteName = (i) => (sites[i].n === sites[i].z ? sites[i].n : `${sites[i].n}, ${sites[i].z}`);
  const markers = sites.map((s, i) => {
    const mk = L.circleMarker([s.p[1], s.p[0]], { radius: 6, weight: 2, color: "#0b1a27", fillColor: s.h ? PALETTE[s.c] : "#0b1a27", fillOpacity: 1, bubblingMouseEvents: false });
    if (!s.h) mk.setStyle({ color: PALETTE[s.c] });
    const tip = document.createElement("div");
    tip.append(Object.assign(document.createElement("b"), { textContent: siteName(i) }));
    const notes = [];
    if (!s.h) notes.push("Release point with no spirit healer recorded");
    if (s.f) notes.push(`${NAMES[s.f] || "Faction"} only`);
    if (s.a) notes.push("Not in the Classic tables: zone assumed");
    for (const n of notes) tip.append(document.createElement("br"), n);
    return mk.bindTooltip(tip, { className: "tip", direction: "top", offset: [0, -6] })
      .on("click", () => { setFocus(state.focus === i ? null : i); }).addTo(map);
  });
  const usable = (s) => state.mode === "unstuck" ? s.h : !s.f || s.f.includes(state.faction);
  const syncMarkers = () => {
    const r = Math.max(3, Math.min(9, 2 + map.getZoom()));
    markers.forEach((mk, i) => {
      const on = usable(sites[i]), dim = state.focus !== null && state.focus !== i;
      mk.setRadius(state.focus === i ? r + 3 : r).setStyle({ opacity: on ? (dim ? 0.4 : 1) : 0.25, fillOpacity: on ? (dim ? 0.4 : 1) : 0.15 });
    });
  };

  // --- probe: what happens at one spot -------------------------------------
  const trail = L.layerGroup().addTo(map);
  const el = (tag, text, cls) => { const e = document.createElement(tag); if (text) e.textContent = text; if (cls) e.className = cls; return e; };
  const describe = (x, y) => {
    const zone = zones.find((z) => contains(z.polys, x, y));
    if (!zone) return null;
    const release = siteAt(`release_${state.faction}`, x, y), closest = siteAt("unstuck", x, y);
    let at = "";
    if (zone.r) {
      const u = (100 * (x - zone.r[0])) / (zone.r[2] - zone.r[0]), v = (100 * (y - zone.r[1])) / (zone.r[3] - zone.r[1]);
      if (u >= 0 && u <= 100 && v >= 0 && v <= 100) at = `${u.toFixed(1)}, ${v.toFixed(1)}`;
    }
    return { x, y, zone, release, closest, at };
  };
  const line = (dl, term, i, d, note) => {
    const dt = el("dt", term);
    if (note) dt.append(el("small", note));
    dl.append(dt);
    const dd = el("dd");
    if (i === null) { dd.textContent = "No data"; dl.append(dd, el("dd", "", "yd")); return; }
    const dot = el("span", "", "dot");
    dot.style.background = PALETTE[sites[i].c];
    dd.append(dot, siteName(i));
    dl.append(dd, el("dd", `${Math.round(yards(i, d.x, d.y)).toLocaleString("en")} yd`, "yd"));
  };
  // In-game coordinates, with a button that copies a TomTom waypoint for them.
  const coords = (d, button) => {
    const row = el("div", "", "coords");
    row.append(el("strong", d.at || "No in-game coordinates here"));
    if (d.at && button) {
      const b = el("button", "Copy /way");
      b.type = "button";
      b.title = "Copy a TomTom waypoint command";
      b.onclick = async () => {
        const cmd = `/way #${d.zone.ui} ${d.at.replace(",", "")}`;
        try { await navigator.clipboard.writeText(cmd); b.textContent = "Copied"; } catch { b.textContent = cmd; }
      };
      row.append(b);
    }
    return row;
  };
  const showInfo = (d) => {
    const box = $("info");
    if (!d && state.focus !== null) {
      const f = state.focus, any = regions[layerName()].some((r) => r.site === f);
      const clear = el("button", "Show all");
      clear.type = "button";
      clear.onclick = () => setFocus(null);
      const what = { release: "Die anywhere in the bright area to release here.", unstuck: "This is the closest graveyard to everywhere in the bright area.", skip: "Die in the bright area to land here instead of at a closer healer." }[state.mode];
      const spot = describe(...sites[f].p);
      box.replaceChildren(el("h2", siteName(f)), ...(spot ? [coords(spot, true)] : []), el("p", any ? what : "Nothing leads here with these settings."), clear);
      return;
    }
    if (!d) {
      box.replaceChildren(el("h2", "Pick a spot"), el("p", "Click or tap the map to see where you would land. Pick a healer to see everywhere that sends you there."));
      return;
    }
    const h = el("h2", d.zone.n);
    const dl = el("dl");
    line(dl, "Release", d.release, d);
    line(dl, "Unstuck", d.closest, d, "unconfirmed");
    box.replaceChildren(h, coords(d, !!state.probe), dl);
    if (d.release !== null && d.closest !== null && sites[d.release].h && d.release !== d.closest) {
      const extra = Math.round(yards(d.release, d.x, d.y) - yards(d.closest, d.x, d.y));
      box.append(el("p", `Death skip: you land ${extra.toLocaleString("en")} yd farther away than the closest healer.`, "skip"));
    }
    if (d.release !== null && sites[d.release].a) box.append(el("p", "This healer is not in the Classic tables, so the release zone is assumed."));
    if (state.probe) {
      const b = el("button", "Unpin");
      b.type = "button";
      b.onclick = () => { state.probe = null; drawProbe(); showInfo(null); saveHash(); };
      box.append(b);
    }
  };
  const drawProbe = () => {
    trail.clearLayers();
    const d = state.probe && describe(...state.probe);
    if (!d) return;
    const to = (i, style) => i !== null && L.polyline([[d.y, d.x], [sites[i].p[1], sites[i].p[0]]], { color: "#fff", weight: 2.5, interactive: false, ...style }).addTo(trail);
    if (d.closest !== d.release) to(d.closest, { dashArray: "3 7", opacity: 0.8 });
    to(d.release, {});
    L.circleMarker([d.y, d.x], { radius: 5, color: "#fff", weight: 2, fillColor: "#d92b3a", fillOpacity: 1, interactive: false }).addTo(trail)
      .bindTooltip(d.at ? `${d.zone.n} ${d.at}` : d.zone.n, { permanent: true, className: "tip", direction: "bottom", offset: [0, 6] });
  };

  // --- controls -----------------------------------------------------------
  const refresh = () => {
    $("about").textContent = ABOUT[state.mode];
    $("factions").classList.toggle("off", state.mode === "unstuck");
    overlay.draw(); syncMarkers(); drawProbe();
    showInfo(state.probe && describe(...state.probe));
    saveHash();
  };
  function setFocus(i) {
    state.focus = i;
    if (i !== null) state.probe = null;
    refresh();
  }
  for (const r of document.querySelectorAll("input[name=mode]")) r.onchange = () => { state.mode = r.value; refresh(); };
  for (const r of document.querySelectorAll("input[name=faction]")) r.onchange = () => { state.faction = r.value; refresh(); };
  $("borders").onchange = (e) => { state.borders = e.target.checked; overlay.draw(); };
  $("fold").onclick = () => {
    const folded = $("panel").classList.toggle("folded");
    $("fold").textContent = folded ? "Show" : "Hide";
    $("fold").setAttribute("aria-expanded", String(!folded));
  };
  const inset = () => innerWidth > 640
    ? { paddingTopLeft: [336, 12], paddingBottomRight: [12, 12] }
    : { paddingTopLeft: [8, 8], paddingBottomRight: [8, Math.min($("panel").offsetHeight, innerHeight * 0.58) + 8] };
  zones.forEach((z, i) => z.r && $("goto").append(new Option(z.n, i)));
  $("goto").onchange = (e) => {
    const z = zones[e.target.value];
    if (z) map.fitBounds([[z.r[1], z.r[0]], [z.r[3], z.r[2]]], inset());
    e.target.value = "";
  };

  map.on("mousemove", (e) => { if (!state.probe) showInfo(describe(e.latlng.lng, e.latlng.lat)); });
  map.on("mouseout", () => { if (!state.probe) showInfo(null); });
  map.on("click", (e) => {
    const d = describe(e.latlng.lng, e.latlng.lat);
    state.probe = d ? [d.x, d.y] : null;
    state.focus = null;
    refresh();
  });
  // Zoomed out, the world is smaller than the window, so leave room to place it beside the panel.
  const limitPan = () => map.setMaxBounds(world.pad(map.getZoom() < 3 ? 2 : 0.4));
  map.on("zoomend", () => { limitPan(); syncLabels(); syncMarkers(); });

  // --- shareable view -----------------------------------------------------
  let ready = false;
  function saveHash() {
    if (!ready) return;
    const c = map.getCenter(), q = [state.mode, state.faction, map.getZoom(), c.lng.toFixed(3), c.lat.toFixed(3)];
    if (state.probe) q.push(state.probe[0].toFixed(3), state.probe[1].toFixed(3));
    history.replaceState(null, "", `#${q.join("/")}`);
  }
  const readHash = () => {
    const [mode, faction, ...n] = location.hash.slice(1).split("/");
    const v = n.map(Number);
    if (!(mode in ABOUT) || !(faction in NAMES) || v.length < 3 || !v.every(Number.isFinite)) return false;
    state.mode = mode; state.faction = faction;
    state.probe = v.length >= 5 && describe(v[3], v[4]) ? [v[3], v[4]] : null;
    document.querySelector(`input[name=mode][value=${mode}]`).checked = true;
    document.querySelector(`input[name=faction][value=${faction}]`).checked = true;
    map.setView([v[2], v[1]], v[0], { animate: false });
    return true;
  };
  $("about").textContent = ABOUT[state.mode]; // fill the panel first: its height decides how much map is visible
  showInfo(null);
  if (!readHash()) map.fitBounds([[1, 1], [45, 66]], { ...inset(), animate: false });
  ready = true;
  limitPan();
  map.on("moveend", saveHash);
  window.addEventListener("hashchange", () => { if (readHash()) refresh(); });
  syncLabels();
  refresh();
})();
