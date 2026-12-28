"""Render a multi-flight track list as a standalone 3D terrain HTML map.

Same embedding contract as :mod:`.flightmap_html` (issue #268): the combined
flight GeoJSON sits in a ``<script type="application/json">`` block and a
vanilla MapLibre GL JS app renders it — tracks draped over Mapterhorn
terrain under a tilted camera. MapLibre, the OSM basemap, and the terrain
tiles load from the network; the flight data itself is embedded.

Tracks are draped on the terrain surface: MapLibre cannot render line
layers at an elevation (upstream request maplibre/maplibre-gl-js#644), so
altitude appears in the popups, not the geometry. The ghost view (#372)
sidesteps that limit with ``calculateCameraOptionsFromCameraLngLatAltRotation``:
geometry stays draped, but the camera itself flies the recorded poses.

Terrain source: Mapterhorn (keyless, Copernicus GLO-30 base, global
coverage). Dormant fallback if Mapterhorn ever disappears: AWS Terrarium
tiles — ``https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png``
with ``"encoding": "terrarium"`` on the raster-dem sources.
"""

from __future__ import annotations

import json
import logging
from html import escape
from pathlib import Path

from .flightmap import flights_to_geojson
from .flightmap3d_airspace_js import AIRSPACE_3D_JS
from .flightmap3d_gaze_js import GAZE_JS
from .flightmap_js import FLIGHT_POPUP_JS
from .provenance import attribution_credit, stamp
from .tiles import (
    BASEMAP_FAILED_NOTE,
    BASEMAP_TIMEOUT_MS,
    MAPLIBRE_CSS_SRI,
    MAPLIBRE_JS_SRI,
    MAPLIBRE_VERSION,
    OPENFREEMAP_ATTRIBUTION,
    OPENFREEMAP_STYLE,
)
from .track import Track

logger = logging.getLogger(__name__)

_MAPTERHORN_TILEJSON = "https://tiles.mapterhorn.com/tilejson.json"
# Single host on purpose: OSM deprecated the a/b/c subdomain round-robin.
_OSM_TILES = "https://tile.openstreetmap.org/{z}/{x}/{y}.png"

_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>3D flight map — {title}</title>
<!-- MapLibre + OSM basemap + Mapterhorn terrain load from the network; the
     flight data is embedded below, so this file is portable but not fully
     offline. -->
<link rel="stylesheet"
      href="https://unpkg.com/maplibre-gl@{maplibre}/dist/maplibre-gl.css" integrity="{css_sri}"
      crossorigin="" />
<style>
  html, body {{ height: 100%; margin: 0; }}
  #map {{ height: 100%; }}
  .flight-popup {{ font: 13px/1.5 sans-serif; }}
  .fallback {{ font: 15px/1.6 sans-serif; margin: 2em auto; max-width: 34em; }}
  .flights-panel {{ position: absolute; top: 10px; left: 10px; z-index: 5;
                   background: #fff; border-radius: 4px; padding: 8px 12px;
                   box-shadow: 0 1px 5px rgba(0,0,0,.4);
                   font: 13px/1.8 sans-serif; max-height: 60%;
                   overflow-y: auto; max-width: min(360px, 70vw);
                   box-sizing: border-box; }}
  .flights-panel label {{ display: block; cursor: pointer; }}
  .flights-panel .panel-head {{ display: flex; justify-content: flex-end;
                               margin: -4px -6px 0 0; line-height: 1.4; }}
  .flights-panel .panel-head button {{ border: none; background: none;
                                      cursor: pointer; font: inherit;
                                      font-size: 12px; opacity: .7;
                                      padding: 2px 4px; }}
  .flights-panel.collapsed {{ padding: 4px 8px; }}
  .flights-panel.collapsed .panel-head {{ margin: 0; }}
  .flights-panel.collapsed .panel-head button {{ opacity: 1; }}
  .flights-panel.collapsed > :not(.panel-head) {{ display: none; }}
  .flights-panel hr {{ border: none; border-top: 1px solid #ddd;
                      margin: 6px 0; }}
  .panel-note {{ opacity: .7; font-size: 11px; }}
  .map-notes {{ position: absolute; top: 10px; left: 50%;
               transform: translateX(-50%); z-index: 6; display: flex;
               flex-direction: column; gap: 6px; width: max-content;
               max-width: min(420px, 50vw); }}
  .map-note {{ position: relative; background: #fffbe6;
              border: 1px solid #e0d8a8; border-radius: 4px;
              padding: 6px 28px 6px 12px; font: 13px/1.4 sans-serif; }}
  .map-note button {{ position: absolute; right: 6px; top: 4px; border: none;
                     background: none; cursor: pointer; font-size: 14px; }}
  .ghost-open {{ display: block; margin-top: 6px; cursor: pointer; }}
  /* Both bars sit above the credit line, which has to stay readable. */
  .ghost-hud {{ position: absolute; bottom: 34px; left: 50%;
               transform: translateX(-50%); z-index: 6;
               background: rgba(20,20,24,.85); color: #fff;
               border-radius: 6px; padding: 8px 14px;
               font: 13px/1.6 sans-serif; display: flex; gap: 12px;
               align-items: center; max-width: 92vw; flex-wrap: wrap; }}
  .ghost-hud button {{ border: none; background: #444; color: #fff;
                      border-radius: 4px; cursor: pointer; font-size: 14px;
                      padding: 2px 9px; }}
  .ghost-badge {{ background: #b58900; color: #fff; border-radius: 3px;
                 padding: 0 6px; font-size: 11px; }}
  .ghost-video {{ position: absolute; top: 0; left: 50%; height: 100%;
                 width: auto; transform: translateX(-50%);
                 pointer-events: none; z-index: 1;
                 transition: opacity .18s linear; }}
  #ghost-hud #ghost-blend {{ width: 110px; }}
  .playback {{ position: absolute; bottom: 34px; left: 10px; z-index: 6;
              background: #fff; border-radius: 4px; padding: 6px 10px;
              box-shadow: 0 1px 5px rgba(0,0,0,.4); display: flex;
              gap: 6px; align-items: center; flex-wrap: wrap;
              font: 13px/1.4 sans-serif; max-width: 92vw; }}
  .playback button {{ border: none; background: none; cursor: pointer;
                     font-size: 15px; padding: 0 4px; }}
  .playback input[type=range] {{ width: 140px; }}
  .playback span {{ font-variant-numeric: tabular-nums; }}
  .playback select {{ font: inherit; max-width: 160px; }}
  /* Below this the credit wraps to two lines (MapLibre folds it at 640). */
  @media (max-width: 800px) {{
    .ghost-hud, .playback {{ bottom: 54px; }}
  }}
  .gaze-pass {{ font: inherit; margin: 3px 4px 0 0; cursor: pointer;
               border: 1px solid #bbb; border-radius: 3px;
               background: #f6f6f6; padding: 1px 6px; }}
  .gaze-est {{ margin-top: 4px; opacity: .7; font-size: 11px; }}
  .gaze-skip {{ margin-top: 4px; opacity: .7; font-size: 11px; }}
{extra_css}
</style>
{pano_head}
</head>
<body>
<div id="map"></div>{pano_overlay}
<script type="application/json" id="flight-data">
{data}
</script>{airspace_block}
<script src="https://unpkg.com/maplibre-gl@{maplibre}/dist/maplibre-gl.js" integrity="{js_sri}"
        crossorigin=""></script>{pano_scripts}
<script>
{app_js}
</script>
</body>
</html>
"""

_APP_JS = """
const data = JSON.parse(document.getElementById('flight-data').textContent);
const REDACTED = data.redacted || 'none';
__SHARED_JS__

// Collect flights: draped 2D geometry only -- the third GeoJSON coordinate
// (altitude) is deliberately unused here (maplibre-gl-js#644).
const flights = [];
const allCoords = [];
// The combined map (#514) tags features by type; photos and panoramas
// go to the photo layer, everything else is a flight (untagged features
// are flightmap's own output).
const photoFeatures = [];
(data.features || []).forEach(f => {
  if (!f.geometry) return;
  const p = f.properties || {};
  if (p.type === 'photo' || p.type === 'pano') {
    photoFeatures.push(f);
    allCoords.push(f.geometry.coordinates.slice(0, 2));
    return;
  }
  const n = flights.length;   // photos skip no flight numbers (#514)
  const entry = {
    id: 'flight-' + n,
    name: p.name || `flight ${n + 1}`,
    color: PALETTE[n % PALETTE.length],
    props: p,
    shown: true,
  };
  if (f.geometry.type === 'LineString') {
    entry.geometry = { type: 'LineString',
                       coordinates: f.geometry.coordinates.map(c => [c[0], c[1]]) };
    entry.pts = f.geometry.coordinates;      // full [lon, lat, alt] triples
    entry.times = p.times_s || null;
    entry.gyaw = p.gyaw_deg || null;
    entry.gpitch = p.gpitch_deg || null;
    entry.agl = p.agl_m || null;
    entry.datum = typeof p.datum_m === 'number' ? p.datum_m : null;
    entry.vfov = p.vfov_deg || null;
    entry.hfov = p.hfov_deg || null;
    entry.media = p.media || null;
    entry.cue = p.cue_s || null;
    entry.segi = p.seg_i || null;
  } else {                                             // single-fix clip
    const c = f.geometry.coordinates;
    entry.geometry = { type: 'Point', coordinates: [c[0], c[1]] };
  }
  flights.push(entry);
  const cs = entry.geometry.type === 'LineString'
    ? entry.geometry.coordinates : [entry.geometry.coordinates];
  allCoords.push(...cs);
});

// Photo hooks (#514): the combined map's photo JS reassigns these; the
// flight-only page keeps the no-ops so the call sites need no guards.
// hits() defaults to false: a flight-only page has no photo pins to hit.
const photoHooks = { addLayers() {}, panelRows(panel) {}, hits() { return false; } };
__PHOTO_3D_JS__

function showNote(text, dismissible) {
  const note = document.createElement('div');
  note.className = 'map-note';
  note.appendChild(document.createTextNode(text));
  if (dismissible) {
    const x = document.createElement('button');
    x.textContent = '\\u00d7';
    x.setAttribute('aria-label', 'Dismiss');
    x.addEventListener('click', () => note.remove());
    note.appendChild(x);
  }
  let notes = document.querySelector('.map-notes');
  if (!notes) {
    notes = document.createElement('div');
    notes.className = 'map-notes';
    document.body.appendChild(notes);
  }
  notes.appendChild(note);
  return note;
}

// From disk the page sends no Referer and OpenStreetMap blocks its tiles
// (see tiles.py), so the basemap comes from OpenFreeMap there.
const fromDisk = location.protocol === 'file:';
let basemapNote = null;
let basemapDrawn = false;

function basemapFailed() {
  if (!basemapNote && !basemapDrawn) {
    basemapNote = showNote(__BASEMAP_FAILED_NOTE__, true);
  }
}

async function addOpenFreeMap() {
  const res = await fetch('__OFM_STYLE__');
  if (!res.ok) throw new Error('HTTP ' + res.status);
  const style = await res.json();
  // Everything already on the map belongs on top of the basemap.
  const first = map.getStyle().layers[0];
  const vector = id => (style.sources[id] || {}).type === 'vector';
  map.on('error', ev => { if (vector(ev.sourceId)) basemapFailed(); });
  map.on('sourcedata', ev => {
    if (!ev.tile || !vector(ev.sourceId)) return;
    basemapDrawn = true;
    if (basemapNote) basemapNote.remove();
  });
  map.setGlyphs(style.glyphs);
  map.setSprite(style.sprite);
  for (const [id, source] of Object.entries(style.sources)) {
    map.addSource(id, source.type === 'vector'
      ? { ...source, attribution: '__OFM_ATTRIBUTION__ | __CREDIT__' } : source);
  }
  for (const layer of style.layers) {
    // 3D buildings would hide the tracks draped on the ground.
    if (layer.type === 'fill-extrusion') continue;
    map.addLayer(layer, first && first.id);
  }
}

let map = null;
try {
  const options = {
    container: 'map',
    style: {
      version: 8,
      sources: {
        osm: { type: 'raster', tiles: ['__OSM_TILES__'], tileSize: 256,
               maxzoom: 19,
               attribution: '&copy; OpenStreetMap contributors | __CREDIT__' },
        terrain: { type: 'raster-dem', url: '__MAPTERHORN__',
                   attribution: 'Terrain &copy; Mapterhorn (Copernicus DEM)' },
        hillshade: { type: 'raster-dem', url: '__MAPTERHORN__' },
      },
      layers: [
        { id: 'osm', type: 'raster', source: 'osm' },
        { id: 'hillshade', type: 'hillshade', source: 'hillshade',
          paint: { 'hillshade-exaggeration': 0.35 } },
      ],
    },
    pitch: 60,
    maxPitch: 75,
  };
  if (allCoords.length) {
    const bounds = allCoords.reduce(
      (b, c) => b.extend(c),
      new maplibregl.LngLatBounds(allCoords[0], allCoords[0]));
    options.bounds = bounds;
    options.fitBoundsOptions = { padding: 60, pitch: 60, maxZoom: 15 };
  } else {
    options.center = [0, 20];
    options.zoom = 1.5;
  }
  if (fromDisk) {
    delete options.style.sources.osm;
    options.style.layers = options.style.layers.filter(l => l.id !== 'osm');
  }
  map = new maplibregl.Map(options);
} catch (e) {
  // No WebGL (or MapLibre failed to start): plain-HTML fallback.
  document.getElementById('map').innerHTML =
    '<p class="fallback">This 3D view needs WebGL, which this browser ' +
    'does not provide. The flat map (__FLAT_MAP__) shows the same ' +
    'flights without it.</p>';
}

if (map) {
  map.addControl(new maplibregl.NavigationControl({ visualizePitch: true }));

  map.on('error', ev => {
    // Mapterhorn unreachable -> drop to a flat (still tilted) view once.
    const src = ev.sourceId || (ev.source && ev.source.id);
    if ((src === 'terrain' || src === 'hillshade') && !terrainFailed) {
      terrainFailed = true;
      if (terrainNote) terrainNote.remove();
      map.setTerrain(null);
      if (map.getLayer('hillshade')) map.removeLayer('hillshade');
      terrainRebuilds.forEach(rebuild => rebuild());
      showNote('Terrain tiles unavailable \\u2014 showing flat view.', true);
    }
  });

  // Not 'load': that waits until every source has answered, so one slow
  // tile server would keep the whole page blank.
  map.on('style.load', () => {
    // Flat until every tile is in: the sculpture stands on the rendered
    // ground, so half a terrain would lift half the flight.
    map.setTerrain({ source: 'terrain', exaggeration: 0 });
    watchTerrain();
    flights.forEach((f, fi) => {
      map.addSource(f.id, { type: 'geojson', data: {
        type: 'Feature', geometry: f.geometry, properties: {} } });
      if (f.geometry.type === 'LineString') {
        map.addLayer({ id: f.id, type: 'line', source: f.id,
          layout: { 'line-cap': 'round', 'line-join': 'round' },
          paint: { 'line-color': f.color, 'line-width': 3 } });
      } else {
        map.addLayer({ id: f.id, type: 'circle', source: f.id,
          paint: { 'circle-color': f.color, 'circle-radius': 6 } });
      }
      map.on('click', f.id, ev => {
        // #514 I1: a drone photo sits on its own flight path by
        // construction, so a click there also lands on this line/point
        // layer; MapLibre fires both layers' click handlers independently.
        // On the flat map the pin is a DOM marker that swallows the click
        // first, so let the photo layer keep the popup here too.
        if (photoHooks.hits(ev.point)) return;
        const el = document.createElement('div');
        el.innerHTML = popupHtml(f.props);
        const popup = new maplibregl.Popup({ maxWidth: '320px' })
          .setLngLat(ev.lngLat).setDOMContent(el).addTo(map);
        if (f.pts) {
          const btn = document.createElement('button');
          btn.className = 'ghost-open';
          btn.textContent = 'View from here';
          const ll = ev.lngLat;
          btn.addEventListener('click', () => {
            popup.remove();
            ghostEnter(fi, nearestSample(f, ll));
          });
          el.appendChild(btn);
        }
      });
      map.on('mouseenter', f.id, () => {
        map.getCanvas().style.cursor = 'pointer';
      });
      map.on('mouseleave', f.id, () => {
        map.getCanvas().style.cursor = '';
      });
      addSculpture(f, fi);
    });
    photoHooks.addLayers();
    map.on('zoomend', rebuildSculpture);
    map.on('sourcedata', ev => {
      if (ev.sourceId === 'terrain' && ev.tile) terrainChanged();
    });
    buildPanel();
    mountPlayback();
    if (fromDisk) {
      // Last: the basemap goes in under everything already on the map.
      setTimeout(basemapFailed, __BASEMAP_TIMEOUT_MS__);
      addOpenFreeMap().catch(basemapFailed);
    }
  });
}

function buildPanel() {
  if (!flights.length && !photoFeatures.length) return;
  const panel = document.createElement('div');
  panel.id = 'flights-panel';
  panel.className = 'flights-panel';
  // Collapse toggle (#542): the panel is hand-built (MapLibre has no
  // layer control), and once airspace notes ride in it it is the largest
  // thing on the page -- so, like the layer control on the 2D map, it
  // can fold down to a single button. A <button>, not a checkbox: the
  // checkboxes in this panel are the flight rows, and are counted as such.
  const head = document.createElement('div');
  head.className = 'panel-head';
  const toggle = document.createElement('button');
  toggle.type = 'button';
  toggle.id = 'panel-toggle';
  const setCollapsed = (c) => {
    panel.classList.toggle('collapsed', c);
    toggle.setAttribute('aria-expanded', String(!c));
    toggle.textContent = c ? 'Layers \\u25be' : 'hide \\u25b4';
    toggle.title = c ? 'Show the layer list' : 'Hide the layer list';
  };
  toggle.addEventListener('click', () =>
    setCollapsed(!panel.classList.contains('collapsed')));
  head.appendChild(toggle);
  panel.appendChild(head);
  setCollapsed(false);
  photoHooks.panelRows(panel);
  flights.forEach(f => {
    const label = document.createElement('label');
    const box = document.createElement('input');
    box.type = 'checkbox';
    box.checked = true;
    box.addEventListener('change', () => {
      f.shown = box.checked;
      map.setLayoutProperty(f.id, 'visibility',
                            box.checked ? 'visible' : 'none');
      applySculptVisibility();
      applyGazeVisibility();
      // A lookup highlight can span several flights, so there is no cheap
      // way to tell here which of its passes still belong to a shown flight
      // -- clearing it is the simple, honest choice: it can always be
      // reopened by clicking the spot again (#378 whole-branch review, M1).
      gazeHighlight([]);
    });
    label.appendChild(box);
    const swatch = document.createElement('span');
    swatch.textContent = ' \\u25a0 ';
    swatch.style.color = f.color;
    label.appendChild(swatch);
    label.appendChild(document.createTextNode(f.name));
    panel.appendChild(label);
  });
  if (REDACTED !== 'none' && runs.length) {
    const note = document.createElement('div');
    note.className = 'panel-note';
    // The crossfade gate (mountCrossfade) withholds the same way the gaze
    // gate does, but has no HUD of its own to say so while the cockpit is
    // closed -- state it here too, same shape as the gaze note (#380
    // whole-branch review I1).
    note.textContent = flights.some(f => f.media)
      ? 'Camera gaze and video crossfade off \\u2014 positions fuzzed'
      : 'Camera gaze off \\u2014 positions fuzzed';
    panel.appendChild(note);
  }
  if (flights.some(f => f.sculptSrc)) {
    panel.appendChild(document.createElement('hr'));
    const label = document.createElement('label');
    const box = document.createElement('input');
    box.type = 'checkbox';
    box.id = 'sculpture-toggle';
    box.checked = sculpture.on;
    box.addEventListener('change', () => {
      sculpture.on = box.checked;
      applySculptVisibility();
    });
    label.appendChild(box);
    label.appendChild(document.createTextNode(' Sculpture'));
    panel.appendChild(label);
  }
  document.body.appendChild(panel);
}

// --- Ghost Camera (#372): fly the free camera to the recorded drone pose ---
const GHOST_MAX_PITCH = 100;  // spike: setMaxPitch(120) OK, pitch 100 honoured
const GHOST_EST_PITCH = -30;  // assumed down-tilt when gimbal data is absent
const GHOST_ENTER_MS = 1200, GHOST_STEP_MS = 150;
const GHOST_HANDLERS = ['dragPan', 'dragRotate', 'scrollZoom', 'keyboard',
                        'doubleClickZoom', 'touchZoomRotate'];
const ghost = { active: false, flight: null, idx: 0, saved: null,
                savedFov: null, takeoffElev: null, hud: null,
                applied: null };

function nearestSample(fl, ll) {
  const cosLat = Math.cos(ll.lat * Math.PI / 180);
  let best = 0, bestD = Infinity;
  fl.pts.forEach((c, i) => {
    const dx = (c[0] - ll.lng) * cosLat, dy = c[1] - ll.lat;
    const d = dx * dx + dy * dy;
    if (d < bestD) { bestD = d; best = i; }
  });
  return best;
}

function courseBearing(pts, i) {
  const a = pts[Math.min(i, pts.length - 2)];
  const b = pts[Math.min(i + 1, pts.length - 1)];
  const toRad = Math.PI / 180;
  const dLon = (b[0] - a[0]) * toRad;
  const la1 = a[1] * toRad, la2 = b[1] * toRad;
  const y = Math.sin(dLon) * Math.cos(la2);
  const x = Math.cos(la1) * Math.sin(la2)
          - Math.sin(la1) * Math.cos(la2) * Math.cos(dLon);
  return ((Math.atan2(y, x) * 180 / Math.PI) + 360) % 360;
}

function samplePose(fl, i) {
  const c = fl.pts[i];
  let altitude;
  const aglHere = fl.agl && fl.agl[i] != null ? fl.agl[i] : null;
  if (ghost.takeoffElev != null && aglHere != null) {
    altitude = ghost.takeoffElev + aglHere;   // terrain-consistent height
  } else {
    altitude = c[2];                          // logged absolute altitude
  }
  let bearing, gp, estimated = false;
  if (fl.gyaw && fl.gyaw[i] != null) bearing = fl.gyaw[i];
  else { bearing = courseBearing(fl.pts, i); estimated = true; }
  if (fl.gpitch && fl.gpitch[i] != null) gp = fl.gpitch[i];
  else { gp = GHOST_EST_PITCH; estimated = true; }
  const wantPitch = 90 + gp;    // gimbal -90 (nadir) -> 0, 0 (horizon) -> 90
  return {
    lngLat: [c[0], c[1]], altitude,
    bearing, pitch: Math.max(0, Math.min(wantPitch, GHOST_MAX_PITCH)),
    clamped: wantPitch > GHOST_MAX_PITCH, estimated, aglHere,
    gimbalYaw: fl.gyaw ? fl.gyaw[i] : null,
    gimbalPitch: fl.gpitch ? fl.gpitch[i] : null,
  };
}

function applyPose(pose, ms) {
  // roll=0 explicitly: MapLibre 5.24.0 emits a 'roll' key even when the arg
  // is omitted, and jumpTo/easeTo crash on setRoll(NaN).
  const opts = map.calculateCameraOptionsFromCameraLngLatAltRotation(
    pose.lngLat, pose.altitude, pose.bearing, pose.pitch, 0);
  ghost.applied = { lng: pose.lngLat[0], lat: pose.lngLat[1],
                    altitude: pose.altitude, bearing: pose.bearing,
                    pitch: pose.pitch };
  if (ms) map.easeTo(Object.assign({}, opts, { duration: ms }));
  else map.jumpTo(opts);
}

function ghostKeys(ev) {
  if (ev.key === 'Escape') { ghostExit(); ev.preventDefault(); }
  else if (ev.key === 'ArrowLeft') { ghostStep(-1); ev.preventDefault(); }
  else if (ev.key === 'ArrowRight') { ghostStep(1); ev.preventDefault(); }
  else if (ev.key === 'v' || ev.key === 'V') {
    const slider = document.getElementById('ghost-blend');
    if (cross.el && slider && !slider.disabled) {
      setBlend(cross.blend > 0.5 ? 0 : 1);
    } else if (!slider) {
      // No crossfade mounted at all (redacted positions, or no linked
      // video): say why the key does nothing instead of mutating a blend
      // nothing displays (#384).
      crossBadgeOnce(REDACTED !== 'none'
        ? 'blend unavailable \\u2014 positions are redacted'
        : 'blend unavailable \\u2014 no video linked for this flight');
    }
    // A DISABLED slider needs no badge from here: whatever disabled it
    // (broken file, no frame for this second) already posted the reason,
    // and the key must not mutate state underneath it.
    ev.preventDefault();
  }
}

// While the first DEM tiles are on their way every height is provisional:
// some tiles answer and others still read 0. Until they have all settled,
// terrainElevAt() answers null, so every consumer uses plain height above
// takeoff, and a note on the map says the heights are not final.
const TERRAIN_POLL_MS = 250;
const TERRAIN_SLOW_MS = 15000;
const REVEAL_MAX_MS = 3000;
let terrainReady = false;
let terrainFailed = false;
let terrainNote = null;

function watchTerrain() {
  terrainNote = showNote(
    'Loading terrain\\u2026 Heights are not final until it has loaded.');
  const start = performance.now();
  let settled = 0, slow = false;
  // A timer, not 'idle', which also waits for the basemap.
  const poll = () => {
    if (terrainFailed) return;
    // Twice in a row: the source counts as loaded for a moment between one
    // set of tiles arriving and the next being asked for.
    settled = map.isSourceLoaded('terrain') ? settled + 1 : 0;
    if (settled >= 2) {
      terrainReady = true;
      const reveal = hideHeights();
      map.setTerrain({ source: 'terrain', exaggeration: 1 });
      terrainRebuilds.forEach(rebuild => rebuild());
      if (ghost.active) ghostOnTerrain(20);
      reveal();
      terrainNote.remove();
      return;
    }
    if (!slow && performance.now() - start > TERRAIN_SLOW_MS) {
      slow = true;
      terrainNote.remove();
      // Dismissible: the terrain may never come. Keep polling in case it does.
      terrainNote = showNote('Terrain has not finished loading. Heights are ' +
        'measured from takeoff, as if the ground were level.', true);
    }
    setTimeout(poll, TERRAIN_POLL_MS);
  };
  setTimeout(poll, TERRAIN_POLL_MS);
}

function hideHeights() {
  // The ground rises on the next frame, but heights rebuilt for it take a
  // worker round trip: until then the old ones would tear the path apart.
  // Opacity, not visibility: a hidden layer's tiles are not rebuilt.
  const prop = 'fill-extrusion-opacity';
  const hidden = map.getStyle().layers.filter(l => l.type === 'fill-extrusion'
    && (l.id.startsWith('sculpt-') || l.id.startsWith('airspace-')));
  hidden.forEach(l => {
    map.setPaintProperty(l.id, prop + '-transition', { duration: 0 });
    map.setPaintProperty(l.id, prop, 0);
  });
  return () => {
    const start = performance.now();
    const poll = () => {
      // Never for long: moving the map also keeps the sources loading.
      if (performance.now() - start < REVEAL_MAX_MS
          && !hidden.every(l => map.isSourceLoaded(l.source))) {
        setTimeout(poll, 50);
        return;
      }
      hidden.forEach(l => map.setPaintProperty(l.id, prop, l.paint[prop]));
    };
    setTimeout(poll, 50);
  };
}

function terrainElevAt(lngLat) {
  // Gate on getTerrain(): queryTerrainElevation returns null when terrain is
  // off, but 0 (not null) when terrain is on and its tiles are still cold
  // (#372 spike round 3).
  if (!terrainReady || !(map.getTerrain && map.getTerrain())) return null;
  let e = map.queryTerrainElevation(lngLat);
  // It looks no deeper than the tiles the camera sees, and a ghost camera
  // below the surface sees none: ask for the deepest loaded tile instead.
  if (e === 0) {
    e = map.terrain.getElevationForLngLatZoom(
      maplibregl.LngLat.convert(lngLat), map.getMaxZoom());
  }
  return typeof e === 'number' ? e : null;
}

// A sample this close to takeoff height counts as "on the ground": DJI's
// rel_alt reads -0.1..0.3 m at rest, so half a metre never catches a hover.
const GROUND_AGL_M = 0.5;

function ownGroundRef(fl) {
  // The DEM elevation the flight's rel_alt is measured from (#548).
  // rel_alt is relative to the real takeoff point, NOT to wherever the
  // recording happened to start: a clip whose first sample is airborne
  // (record pressed after launch) would otherwise borrow the terrain under
  // that sample, lifting or sinking every consumer of this reference --
  // the sculpture, the ghost camera and the gaze. So prefer a sample that
  // is on the ground: the start when it qualifies, else the landing, else
  // the first ground contact anywhere; and only then fall back to sample 0,
  // flagged so the HUD can say the reference is a guess.
  const n = fl.pts.length;
  let idx = 0, estimated = true;
  if (fl.agl && n) {
    const onGround = i => fl.agl[i] != null && Math.abs(fl.agl[i]) <= GROUND_AGL_M;
    if (onGround(0)) { idx = 0; estimated = false; }
    else if (onGround(n - 1)) { idx = n - 1; estimated = false; }
    else {
      for (let i = 1; i < n - 1; i++) {
        if (onGround(i)) { idx = i; estimated = false; break; }
      }
    }
  }
  const p = fl.pts[idx];
  return { elev: terrainElevAt([p[0], p[1]]), idx: idx, estimated: estimated };
}

// Half a metre: DJI's abs_alt - rel_alt (datum_m) agrees to a decimetre
// between clips of one power cycle, while the next launch site, or the
// next day's GPS fix, is metres away (#550).
const DATUM_TOL_M = 0.5;

function groundRef(fl) {
  // A clip with no ground contact at all borrows its reference from a
  // sibling launched from the same spot (#550): matching datum_m means the
  // same takeoff point, hence the same DEM elevation under it. Closest
  // datum wins; a sibling whose own reference is itself a guess is skipped.
  const own = ownGroundRef(fl);
  if (!own.estimated || fl.datum == null) return own;
  let best = null, bestDiff = Infinity;
  flights.forEach(other => {
    if (other === fl || other.datum == null || !other.pts) return;
    const diff = Math.abs(other.datum - fl.datum);
    if (diff > DATUM_TOL_M || diff >= bestDiff) return;
    const ref = ownGroundRef(other);
    if (ref.estimated || typeof ref.elev !== 'number') return;
    best = { elev: ref.elev, idx: own.idx, estimated: false, borrowed: other.name };
    bestDiff = diff;
  });
  return best || own;
}

function takeoffElev(fl) {
  return groundRef(fl).elev;
}

function ghostOnTerrain(tries) {
  // Entered while the terrain was loading: at the logged altitude, and just
  // lifted along with the ground the camera looks at. That ground can now be
  // above the drone, and a pose worked out from there looks at a point far
  // below the surface, so start from the takeoff's ground. Jump, don't ease:
  // easeTo ignores the pose's elevation and would keep the lift.
  const fl = ghost.flight;
  const elev = takeoffElev(fl);
  if (elev) ghost.takeoffElev = elev;
  map.jumpTo({ elevation: elev || 0 });
  applyPose(samplePose(fl, ghost.idx), 0);
  if (elev || tries <= 1) return;
  // The takeoff's own tile is not in yet (or it is at sea level).
  setTimeout(() => {
    if (ghost.active && ghost.flight === fl) ghostOnTerrain(tries - 1);
  }, 250);
}

function firmGhostHeight(tries) {
  // 'idle' can park under eased transitions before late DEM tiles land
  // (the render loop stops at moveend), so poll on a timer instead:
  // firm up the takeoff height once tiles deliver it, then ease to the
  // corrected pose. A genuine sea-level 0 just keeps the initial pose.
  const fl = ghost.flight;
  const retry = () => {
    if (!ghost.active || ghost.flight !== fl) return;
    const elev = takeoffElev(fl);
    if (typeof elev === 'number' && elev !== 0) {
      if (elev !== ghost.takeoffElev) {
        ghost.takeoffElev = elev;
        applyPose(samplePose(fl, ghost.idx), GHOST_STEP_MS);
      }
    } else if (--tries > 0) {
      setTimeout(retry, 250);
    }
  };
  setTimeout(retry, 250);
}

function ghostEnter(flightIdx, sampleIdx) {
  const fl = flights[flightIdx];
  if (ghost.active || !fl || !fl.pts) return;
  ghost.active = true;
  ghost.flight = fl;
  ghost.idx = Math.max(0, Math.min(sampleIdx, fl.pts.length - 1));
  // Attach Escape/arrows before any failure-prone work: if anything below
  // throws, the user can still exit instead of a frozen handlerless map.
  window.addEventListener('keydown', ghostKeys);
  applySculptVisibility();   // a ribbon at the camera's own altitude would
                            // sit across the cockpit view
  applyGazeVisibility();
  if (!ghost.saved) {
    // Survives exit -> rapid re-enter while the exit ease still runs, so
    // a re-entry never captures a mid-transition camera as "the view to
    // restore". Cleared only when a restore actually completes.
    ghost.saved = { center: map.getCenter(), zoom: map.getZoom(),
                    pitch: map.getPitch(), bearing: map.getBearing(),
                    maxPitch: map.getMaxPitch() };
  }
  map.setMaxPitch(GHOST_MAX_PITCH);
  GHOST_HANDLERS.forEach(h => map[h] && map[h].disable());
  ghost.takeoffElev = takeoffElev(fl);
  if (ghost.takeoffElev != null && map.areTilesLoaded
      && !map.areTilesLoaded()) {
    firmGhostHeight(20);
  }
  if (fl.vfov && typeof map.setVerticalFieldOfView === 'function') {
    ghost.savedFov = map.getVerticalFieldOfView();
    map.setVerticalFieldOfView(fl.vfov);
  }
  // Riding: jump in. The cinematic ease would be overridden by the next
  // playback frame, and eases here are the moveend hazard. Only true when
  // the clock is actually driving THIS flight -- a different flight's clock
  // running must not skip the cinematic entry for nothing.
  const riding = pb.playing && pb.run === fl;
  if (riding) {
    // The click wins: seek playback to the clicked sample instead of
    // snapping the camera back to pb.t on the very next driven frame.
    pb.t = fl.times[ghost.idx];
  }
  applyPose(samplePose(fl, ghost.idx), riding ? 0 : GHOST_ENTER_MS);
  mountHud();
  mountCrossfade();
}

function ghostStep(d) {
  if (!ghost.active) return;
  // Manual control wins over the clock -- but only the clock driving THIS
  // flight; stepping in one flight's cockpit must not stop another
  // flight's playback.
  if (pb.playing && pb.run === ghost.flight) pbPause();
  const n = ghost.flight.pts.length;
  const next = Math.max(0, Math.min(ghost.idx + d, n - 1));
  if (next === ghost.idx) return;
  ghost.idx = next;
  if (pb.run === ghost.flight) {
    // Keep the clock in step with the cockpit, so the gaze patch on the
    // ground matches the second the camera is now looking from.
    // pbRender(true) SKIPS the per-frame ghost drive on purpose: that drive
    // jumpTo's to this same pose, and being instant it would beat the eased
    // step below, turning every arrow key into a hard cut. The patch is data
    // and updates now; the camera is motion and glides.
    pb.t = ghost.flight.times[next];
    pbRender(true);
  }
  applyPose(samplePose(ghost.flight, next), GHOST_STEP_MS);
  updateHud();
  renderCrossfade();
}

function ghostExit() {
  if (!ghost.active) return;
  ghost.active = false;
  window.removeEventListener('keydown', ghostKeys);
  // Keep this FOV restore ABOVE the easeTo and once('moveend') below:
  // setVerticalFieldOfView fires moveend synchronously, and a listener
  // registered first would consume it and self-restore mid-ease.
  if (ghost.savedFov != null
      && typeof map.setVerticalFieldOfView === 'function') {
    map.setVerticalFieldOfView(ghost.savedFov);
    ghost.savedFov = null;
  }
  const saved = ghost.saved;
  map.easeTo({ center: saved.center, zoom: saved.zoom, pitch: saved.pitch,
               bearing: saved.bearing, duration: GHOST_ENTER_MS });
  map.once('moveend', () => {
    // Interrupting this ease (MapLibre fires moveend for aborted eases
    // too, e.g. a rapid ghost re-entry) must not restore mid-session:
    // that would unlock the camera inside the new ghost session.
    if (ghost.active) return;
    map.setMaxPitch(saved.maxPitch);
    GHOST_HANDLERS.forEach(h => map[h] && map[h].enable());
    ghost.saved = null;
    applySculptVisibility();
    applyGazeVisibility();
  });
  unmountHud();
  unmountCrossfade();
  ghost.flight = null;
  ghost.takeoffElev = null;
}

function mountHud() {
  const hud = document.createElement('div');
  hud.id = 'ghost-hud';
  hud.className = 'ghost-hud';
  const mk = (id, text, fn) => {
    const b = document.createElement('button');
    b.id = id; b.textContent = text;
    b.addEventListener('click', fn);
    return b;
  };
  const info = document.createElement('span');
  info.id = 'ghost-info';
  const badges = document.createElement('span');
  badges.id = 'ghost-badges';
  const exit = mk('ghost-exit', '\\u00d7', ghostExit);
  exit.setAttribute('aria-label', 'Exit ghost view');
  hud.append(mk('ghost-prev', '\\u2039', () => ghostStep(-1)),
             info, badges,
             mk('ghost-next', '\\u203a', () => ghostStep(1)));
  if (hasMedia(ghost.flight)) {
    const blend = document.createElement('input');
    blend.type = 'range';
    blend.id = 'ghost-blend';
    blend.min = '0';
    blend.max = '100';
    blend.value = '0';
    blend.title = 'Blend the map into the footage';
    blend.addEventListener('input',
                           () => setBlend(Number(blend.value) / 100));
    hud.appendChild(blend);
  }
  hud.appendChild(exit);
  document.body.appendChild(hud);
  ghost.hud = hud;
  updateHud();
}

function unmountHud() {
  if (ghost.hud) { ghost.hud.remove(); ghost.hud = null; }
}

function updateHud() {
  if (!ghost.hud) return;
  const fl = ghost.flight, i = ghost.idx;
  const pose = samplePose(fl, i);
  let txt = fl.name;
  if (fl.times) {
    txt += ' \\u00b7 ' + fmtDuration(Math.round(fl.times[i])) + ' / '
         + fmtDuration(Math.round(fl.times[fl.times.length - 1]));
  }
  txt += ' \\u00b7 ' + (pose.aglHere != null
    ? pose.aglHere.toFixed(0) + ' m above takeoff'
    : fl.pts[i][2].toFixed(0) + ' m (as logged)');
  if (pose.gimbalYaw != null || pose.gimbalPitch != null) {
    const deg = v => v != null ? v.toFixed(0) + '\\u00b0' : '\\u2014';
    txt += ' \\u00b7 gimbal ' + deg(pose.gimbalYaw) + ' / '
         + deg(pose.gimbalPitch);
  }
  ghost.hud.querySelector('#ghost-info').textContent = txt;
  const badges = ghost.hud.querySelector('#ghost-badges');
  badges.textContent = '';
  const badge = t => {
    const s = document.createElement('span');
    s.className = 'ghost-badge';
    s.textContent = t;
    badges.appendChild(s);
  };
  if (pose.clamped) badge('pitch clamped to ' + GHOST_MAX_PITCH + '\\u00b0');
  if (pose.estimated) badge('estimated view \\u2014 no gimbal data');
  if (fl.agl) {
    const ref = groundRef(fl);
    if (ref.borrowed) badge('ground reference borrowed from ' + ref.borrowed);
    else if (ref.estimated) {
      badge('ground reference estimated \\u2014 clip started airborne');
    }
  }
  if (REDACTED === 'fuzz') badge('position fuzzed ~100 m');
}

// --- Flight sculpture (#375): AGL curtain + true-altitude ribbon ---
// fill-extrusion base/height are measured from the LOCAL terrain surface
// under each segment (the shader applies get_elevation(a_centroid)), but
// agl_m is height above the single TAKEOFF point -- planksFor() converts
// through terrainElevAt() so the rendered height is true ground clearance.
// A custom WebGL layer cannot be used here at all: with terrain on,
// MapLibre depth-rejects every fragment of a custom '3d' layer (spike, #375).
const SCULPT_RIBBON_M = 6;    // solid slab thickness at flight altitude
const SCULPT_PX = 3;          // target plank width, screen pixels
const SCULPT_MIN_M = 4, SCULPT_MAX_M = 60;
const sculpture = { on: true, widthM: null };

function sculptWidthM() {
  // Hold a roughly constant screen width: a fixed metre width vanishes
  // when you zoom out to see the whole flight, and becomes a slab up close.
  const mPerPx = 40075016.686 * Math.cos(map.getCenter().lat * Math.PI / 180)
               / (512 * Math.pow(2, map.getZoom()));
  return Math.max(SCULPT_MIN_M,
                  Math.min(mPerPx * SCULPT_PX, SCULPT_MAX_M));
}

function planksFor(fl, widthM) {
  // One rectangle per consecutive pair that has AGL at both ends.
  const feats = [];
  if (!fl.pts || !fl.agl) return feats;
  const half = widthM / 2;
  const tElev = takeoffElev(fl);
  for (let i = 0; i < fl.pts.length - 1; i++) {
    const a = fl.pts[i], b = fl.pts[i + 1];
    const aglA = fl.agl[i], aglB = fl.agl[i + 1];
    // A null AGL breaks the curtain: the gap length is unknown, so
    // interpolating across it would invent altitude.
    if (aglA == null || aglB == null) continue;
    const agl = (aglA + aglB) / 2;
    const lElev = tElev == null
      ? null : terrainElevAt([(a[0] + b[0]) / 2, (a[1] + b[1]) / 2]);
    // agl is height above TAKEOFF, but fill-extrusion measures from the
    // LOCAL surface under this segment. Converting through both elevations
    // puts the ribbon at the drone's true altitude, so the curtain's length
    // is real ground clearance: fly level at a rising ridge and it shortens.
    // With terrain off both are null and agl is already right, because
    // get_elevation returns 0 and the extrusion measures from sea level.
    const hgt = (tElev != null && lElev != null)
      ? (tElev + agl) - lElev : agl;
    // Non-positive: the drone is at or below the rendered surface (rooftop
    // launch, or a DEM/datum artefact near a cliff). fill-extrusion cannot
    // render below the terrain at all, so break the curtain rather than
    // invent a flat slab.
    if (hgt <= 0) continue;
    const mLat = 111320;
    const mLon = 111320 * Math.cos((a[1] + b[1]) / 2 * Math.PI / 180);
    const dx = (b[0] - a[0]) * mLon, dy = (b[1] - a[1]) * mLat;
    const len = Math.sqrt(dx * dx + dy * dy);
    if (!len) continue;                 // duplicate fix: no direction
    const ox = -dy / len * half / mLon, oy = dx / len * half / mLat;
    feats.push({
      type: 'Feature',
      // rbase is clamped here rather than in a paint expression: the
      // style spec forbids a negative fill-extrusion-base, and a hover
      // lower than the ribbon thickness would compute one.
      properties: { hgt: hgt, rbase: Math.max(0, hgt - SCULPT_RIBBON_M) },
      geometry: { type: 'Polygon', coordinates: [[
        [a[0] + ox, a[1] + oy], [b[0] + ox, b[1] + oy],
        [b[0] - ox, b[1] - oy], [a[0] - ox, a[1] - oy],
        [a[0] + ox, a[1] + oy],
      ]] },
    });
  }
  return feats;
}

function addSculpture(fl, fi) {
  // Gate on the DATA, not on this build's output: with terrain in play a
  // build can legitimately come back empty (canopy-height flight, cold
  // tiles) and a later settle must still be able to populate it. Bailing
  // here would strand the flight without a source, and with it the panel's
  // Sculpture toggle.
  if (!(fl.pts && fl.agl && fl.agl.some(v => v != null))) return;
  if (sculpture.widthM == null) sculpture.widthM = sculptWidthM();
  const feats = planksFor(fl, sculpture.widthM);
  const src = 'sculpt-' + fi;
  map.addSource(src, { type: 'geojson',
    data: { type: 'FeatureCollection', features: feats } });
  map.addLayer({ id: src + '-curtain', type: 'fill-extrusion', source: src,
    paint: { 'fill-extrusion-color': fl.color,
             'fill-extrusion-base': 0,
             'fill-extrusion-height': ['get', 'hgt'],
             'fill-extrusion-opacity': 0.35,
             // Built-in gradient darkens the sides toward the ground: the
             // fade cannot be alpha (the shader hardcodes colour alpha to
             // 1.0 and fill-extrusion-opacity is layer-level only).
             'fill-extrusion-vertical-gradient': true } });
  map.addLayer({ id: src + '-ribbon', type: 'fill-extrusion', source: src,
    paint: { 'fill-extrusion-color': fl.color,
             'fill-extrusion-base': ['get', 'rbase'],
             'fill-extrusion-height': ['get', 'hgt'],
             'fill-extrusion-opacity': 1,
             'fill-extrusion-vertical-gradient': false } });
  fl.sculptSrc = src;
}

function applySculptVisibility() {
  flights.forEach(fl => {
    if (!fl.sculptSrc) return;
    // Ghost mode hides it: a solid ribbon at the camera's own altitude
    // would sit across the cockpit view.
    const v = (sculpture.on && fl.shown && !ghost.active) ? 'visible' : 'none';
    ['-curtain', '-ribbon'].forEach(sfx => {
      const id = fl.sculptSrc + sfx;
      if (map.getLayer(id)) map.setLayoutProperty(id, 'visibility', v);
    });
  });
}

function setSculptData() {
  flights.forEach(fl => {
    if (!fl.sculptSrc) return;
    const src = map.getSource(fl.sculptSrc);
    if (src) src.setData({ type: 'FeatureCollection',
                           features: planksFor(fl, sculpture.widthM) });
  });
}

function rebuildSculpture() {
  const w = sculptWidthM();
  // Ignore trivial changes: setData on every zoom frame would churn.
  if (sculpture.widthM != null && Math.abs(w - sculpture.widthM) < 0.5) return;
  sculpture.widthM = w;
  setSculptData();
  renderGaze();
}

// --- Heights that depend on the terrain ---
// A cold DEM tile makes queryTerrainElevation answer 0, so anything built
// before its tile arrives is wrong: a segment over missing ground becomes a
// spike as tall as the ground is high. Tiles arrive in any order and coarser
// ones are later replaced, so no single reading says "done". Rebuild after
// every DEM tile instead, at most once per TERRAIN_REBUILD_MS. 'idle' cannot
// be used: it parks under the load-time fitBounds ease (#372).
const TERRAIN_REBUILD_MS = 250;
const terrainRebuilds = [() => { setSculptData(); renderGaze(); }];
let terrainTimer = null;

function terrainChanged() {
  if (terrainTimer || !terrainReady) return;   // watchTerrain() does the first
  terrainTimer = setTimeout(() => {
    terrainTimer = null;
    terrainRebuilds.forEach(rebuild => rebuild());
  }, TERRAIN_REBUILD_MS);
}

__GAZE_JS__

// --- Media crossfade (#380): blend the reconstruction into the footage ---
// The video is composited by CSS opacity only -- never drawn into a canvas,
// which would taint it and buy nothing.
const CROSSFADE_MAX_RATE = 4;     // browsers cannot decode reliably above
                                   // this; PB_SPEEDS has no value in (1, 4],
                                   // so in the shipped UI this is effectively
                                   // "riding only at 1x"
const CROSSFADE_DRIFT_S = 0.25;   // re-seek only when playback slips this far
const cross = { el: null, blend: 0, seg: -1, pending: null, href: null,
                 broken: null };

function mediaFor(fl, i) {
  // Which file, and how far into it. The offset is the point's own SRT cue:
  // cues are video-relative and the split-join never rewrites them.
  if (!fl || !fl.media || !fl.cue) return null;
  const seg = fl.segi ? fl.segi[i] : 0;
  const href = fl.media[seg];
  if (!href) return { href: null, seg: seg, t: null };
  return { href: href, seg: seg, t: fl.cue[i] };
}

// Answers "may we offer the crossfade?", not "does this flight have
// footage?" -- both call sites want the redaction answer, not the raw one.
function hasMedia(fl) {
  return REDACTED === 'none'
    && !!(fl && fl.media && fl.cue && fl.media.some(h => h));
}

function setBlend(x) {
  cross.blend = Math.max(0, Math.min(1, x));
  if (cross.el) cross.el.style.opacity = String(cross.blend);
  const s = document.getElementById('ghost-blend');
  if (s && Number(s.value) / 100 !== cross.blend) {
    s.value = String(Math.round(cross.blend * 100));
  }
}

function crossBadge(text) {
  const badges = ghost.hud && ghost.hud.querySelector('#ghost-badges');
  if (!badges) return;
  const s = document.createElement('span');
  s.className = 'ghost-badge';
  s.textContent = text;
  badges.appendChild(s);
}

function crossBadgeOnce(text) {
  // For badges posted outside the updateHud -> render cycle (the 'v' key):
  // nothing clears #ghost-badges between two presses, so an unconditional
  // append would stack duplicates.
  const badges = ghost.hud && ghost.hud.querySelector('#ghost-badges');
  if (!badges) return;
  for (const el of badges.children) {
    if (el.textContent === text) return;
  }
  crossBadge(text);
}

function mountCrossfade() {
  // Fuzzed positions are deliberately ~100 m out, so overlaying real footage
  // would invite a comparison against geometry we know is wrong. Linking is
  // still permitted (photomap allows the same pair) -- it is the blend that
  // is withheld.
  if (REDACTED !== 'none') return;
  // Cockpit-only: the slider lives in the ghost HUD, and outside the cockpit
  // there is no pose for the footage to be compared against.
  if (cross.el || !hasMedia(ghost.flight)) return;
  const v = document.createElement('video');
  v.id = 'ghost-video';
  v.className = 'ghost-video';
  v.muted = true;
  v.playsInline = true;
  v.preload = 'auto';
  v.style.opacity = '0';
  v.addEventListener('loadedmetadata', () => {
    if (cross.pending != null) {
      const t = cross.pending;
      cross.pending = null;
      seekCrossfade(t);
    }
    // The duration is only known from here on: re-render so a timecode past
    // the video's end posts its badge even while the user sits still, not
    // one step later (#384). updateHud first -- it clears #ghost-badges, so
    // rendering without it would stack a duplicate of every badge.
    if (ghost.active) { updateHud(); renderCrossfade(); }
  });
  v.addEventListener('error', () => {
    // A blank overlay reads as "the camera saw nothing here". Name the file
    // instead and take the control away -- and record it in cross.broken, so
    // the next renderCrossfade (one arrow key or one sample tick away) does
    // not straight-line undo all three the way this used to. Worded as what
    // the <video> error event actually tells us: it fires the same way for
    // a moved file, a wrong href base, a transport failure and a codec the
    // browser cannot decode -- DJI's own 4K default, H.265/HEVC, is exactly
    // that case in Firefox and on Chrome without a platform decoder -- so
    // "unavailable" would assert a cause the code cannot know (#380
    // whole-branch review I3).
    cross.broken = cross.href;
    const slider = document.getElementById('ghost-blend');
    if (slider) slider.disabled = true;
    v.style.display = 'none';
    crossBadge('could not load: ' + (cross.broken || ''));
  });
  document.getElementById('map').appendChild(v);
  cross.el = v;
  cross.seg = -1;
  cross.pending = null;
  setBlend(0);
  renderCrossfade();
}

function unmountCrossfade() {
  cross.blend = 0;
  if (!cross.el) return;
  cross.el.pause();
  // Clear the source and let the element re-check itself before removal --
  // otherwise a multi-GB MP4 the browser was mid-fetch on keeps downloading
  // after the cockpit closes (#380 whole-branch review M3).
  cross.el.removeAttribute('src');
  cross.el.load();
  cross.el.remove();
  cross.el = null;
  cross.seg = -1;
  cross.pending = null;
  cross.broken = null;
  cross.href = null;
}

function seekCrossfade(t) {
  const v = cross.el;
  if (!v || t == null) return;
  // currentTime does not stick before metadata arrives; hold it and apply
  // once the browser knows the duration.
  if (v.readyState < 1) { cross.pending = t; return; }
  if (Math.abs(v.currentTime - t) > 0.05) v.currentTime = t;
}

function renderCrossfade() {
  if (!cross.el || !ghost.active) return;
  if (!ghost.flight.vfov) {
    // Without a focal length the map's own field of view is a guess, so a
    // mismatch is not evidence the telemetry is wrong. updateHud() clears
    // #ghost-badges on every call, so this is re-added here (rather than
    // once at mount) to survive every step, not just the first frame.
    crossBadge('alignment approximate \\u2014 no focal length');
  }
  const slider = document.getElementById('ghost-blend');
  const m = mediaFor(ghost.flight, ghost.idx);
  if (!m || !m.href) {
    // A segment whose file was never resolved: hide rather than leave the
    // previous file's frame standing over a different part of the flight,
    // and say so. media[seg] is null here, so there is no filename left to
    // name -- this is the honest version of what spec #380 section 8 asks
    // for (#380 whole-branch review I2).
    cross.el.style.display = 'none';
    if (slider) slider.disabled = true;
    crossBadge('no video for this part of the flight');
    syncCrossfadePlayback();
    return;
  }
  if (m.t == null) {
    // A corrupt SRT cue reaches the viewer as a null timecode: refusing to
    // guess beats silently seeking the overlay to frame zero under a HUD
    // that reports a later second (#384).
    cross.el.style.display = 'none';
    if (slider) slider.disabled = true;
    crossBadge('no video timecode for this second');
    syncCrossfadePlayback();
    return;
  }
  if (m.seg !== cross.seg) {
    cross.seg = m.seg;
    cross.pending = m.t;
    cross.broken = null;      // a different file may load fine
    cross.href = m.href;
    // A src swap resets playback state, so the seek is re-applied from the
    // loadedmetadata handler below rather than now.
    cross.el.src = m.href;
    cross.el.load();
  } else {
    const v = cross.el;
    const drifted = v.paused
      || Math.abs(v.currentTime - m.t) > CROSSFADE_DRIFT_S;
    if (drifted) seekCrossfade(m.t);
  }
  if (cross.broken) {
    // The error handler already hid the element, disabled the slider and
    // posted the badge once. Without this the next render (one arrow key or
    // one sample tick away) would straight-line undo all three, leaving a
    // LIVE blend slider over a video that will never show a frame -- the
    // "camera saw nothing here" reading this posture exists to prevent.
    cross.el.style.display = 'none';
    if (slider) slider.disabled = true;
    crossBadge('could not load: ' + cross.broken);
    syncCrossfadePlayback();
    return;
  }
  if (cross.el.readyState >= 1 && Number.isFinite(cross.el.duration)
      && m.t > cross.el.duration + 0.05) {
    // Telemetry can outlast its own recording. The browser clamps the seek
    // to the last frame, which would freeze the overlay under an advancing
    // clock -- say what happened instead of standing on a stale frame (#384).
    cross.el.style.display = 'none';
    if (slider) slider.disabled = true;
    crossBadge('video ends at '
               + fmtDuration(Math.round(cross.el.duration))
               + ' \\u2014 no frame for this second');
    syncCrossfadePlayback();
    return;
  }
  cross.el.style.display = '';
  if (slider) slider.disabled = false;
  syncCrossfadePlayback();
}

function syncCrossfadePlayback() {
  const v = cross.el;
  if (!v || !ghost.active) return;
  const riding = pb.playing && pb.run === ghost.flight;
  if (riding && pb.speed <= CROSSFADE_MAX_RATE) {
    v.playbackRate = pb.speed;
    if (v.paused) v.play().catch(() => {});    // autoplay policy: muted, so
    return;                                    // this should not reject
  }
  // Paused, scrubbing, or faster than the decoder can follow: step instead.
  // A slideshow is honest; a decoder falling silently behind is not.
  if (!v.paused) v.pause();
}
__AIRSPACE_3D_JS__
"""


def render_3d_html(
    geojson: dict,
    title: str,
    *,
    airspace_json: dict | None = None,
    photo_js: str = "",
    extra_css: str = "",
    pano_head: str = "",
    pano_overlay: str = "",
    pano_scripts: str = "",
    extra_js: str = "",
    flat_map: str = "flightmap.html",
) -> str:
    """Render *geojson* (a flight FeatureCollection, or the combined map's
    type-tagged one) as the 3D-terrain page.

    ``airspace_json`` (#424): the overlay dict from
    :func:`~.airspace.overlay.zones_to_overlay_json`; None renders no
    overlay. ``photo_js`` fills the ``__PHOTO_3D_JS__`` splice and
    ``extra_css`` / ``pano_*`` / ``extra_js`` the matching template slots;
    all default to empty, which is the ``flightmap --3d`` page (#514).
    ``flat_map`` names the no-WebGL fallback's flat sibling page: the
    combined map (#514) passes ``"map.html"``, since its flat page isn't
    ``flightmap.html``.
    """
    # Escape "<" to "\\u003c" (a JSON Unicode escape) so JSON.parse round-trips
    # it while no literal "</script>" can break out of the data block.
    data = json.dumps(geojson).replace("<", "\\u003c")
    airspace_block = airspace_js = ""
    if airspace_json is not None:
        adata = json.dumps(airspace_json).replace("<", "\\u003c")
        airspace_block = (
            f'\n<script type="application/json" id="airspace-data">\n{adata}\n</script>'
        )
        airspace_js = AIRSPACE_3D_JS
    app_js = (
        _APP_JS.replace("__SHARED_JS__", FLIGHT_POPUP_JS)
        .replace("__GAZE_JS__", GAZE_JS)
        .replace("__PHOTO_3D_JS__", photo_js)
        .replace("__AIRSPACE_3D_JS__", airspace_js)
        .replace("__OSM_TILES__", _OSM_TILES)
        .replace("__BASEMAP_FAILED_NOTE__", json.dumps(BASEMAP_FAILED_NOTE))
        .replace("__BASEMAP_TIMEOUT_MS__", str(BASEMAP_TIMEOUT_MS))
        .replace("__OFM_STYLE__", OPENFREEMAP_STYLE)
        .replace("__OFM_ATTRIBUTION__", OPENFREEMAP_ATTRIBUTION)
        .replace("__MAPTERHORN__", _MAPTERHORN_TILEJSON)
        .replace("__CREDIT__", attribution_credit())
        .replace("__FLAT_MAP__", flat_map)
    ) + extra_js
    return stamp(
        _TEMPLATE.format(
            title=escape(title),
            maplibre=MAPLIBRE_VERSION,
            css_sri=MAPLIBRE_CSS_SRI,
            js_sri=MAPLIBRE_JS_SRI,
            data=data,
            airspace_block=airspace_block,
            app_js=app_js,
            extra_css=extra_css,
            pano_head=pano_head,
            pano_overlay=pano_overlay,
            pano_scripts=pano_scripts,
        )
    )


def flights_to_3d_html(
    tracks: list[Track],
    title: str,
    redact: str = "none",
    airspace_json: dict | None = None,
) -> str:
    """Return a complete 3D-terrain HTML flight map (draped tracks).

    ``airspace_json`` (#424): the overlay dict from
    :func:`~.airspace.overlay.zones_to_overlay_json`; None renders the
    map exactly as before.
    """
    return render_3d_html(
        flights_to_geojson(tracks, redact=redact),
        title,
        airspace_json=airspace_json,
    )


def write_flights_3d_html(
    tracks: list[Track],
    output_path: Path,
    title: str,
    redact: str = "none",
    airspace_json: dict | None = None,
) -> Path:
    """Write *tracks* as a 3D HTML map to *output_path* and return it."""
    output_path.write_text(
        flights_to_3d_html(tracks, title, redact=redact, airspace_json=airspace_json),
        encoding="utf-8",
    )
    logger.info("3D HTML flight map created: %s", output_path)
    return output_path
