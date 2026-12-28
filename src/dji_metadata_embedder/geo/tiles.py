"""Keyless basemap styles shared by the HTML map writers (#311).

Each style pins a Leaflet tile URL template, the provider's required
attribution, and its maximum zoom. Keyless community providers only — no
API-key plumbing. All are OpenStreetMap-data styles, so the map reads the
same, just drawn differently.

OpenStreetMap's own tile server requires a Referer and answers requests
without one with an "Access blocked" picture (https://osm.wiki/Blocked).
Browsers never send a Referer from a page opened from disk, and no page
setting changes that, so there the ``osm`` style draws OpenFreeMap instead:
keyless vector tiles of the same data that need no Referer. A page served
over HTTP keeps OpenStreetMap.
"""

from __future__ import annotations

import json
from dataclasses import dataclass

from .provenance import attribution_credit

# Pinned MapLibre GL JS release + Subresource Integrity hashes (UMD build;
# v6+ is ESM-only and cannot be pinned as a single script tag).
MAPLIBRE_VERSION = "5.24.0"
MAPLIBRE_CSS_SRI = "sha256-qx5w1Z7EBGW65+cDDaLzzPKBM/1QLmK9WY7vut/XpzI="
MAPLIBRE_JS_SRI = "sha256-RamwepGJzlYFTGIKlHzPQeKR5YyV6bYVM7dAqqZe5cs="

# Draws a MapLibre map as a Leaflet layer.
_MAPLIBRE_LEAFLET_VERSION = "0.1.4"
_MAPLIBRE_LEAFLET_SRI = "sha256-Hmz4yz61/ZCYeaob82o4P7UGyaWy27+rq85lopTdH8s="

OPENFREEMAP_STYLE = "https://tiles.openfreemap.org/styles/liberty"
OPENFREEMAP_ATTRIBUTION = (
    '<a href="https://openfreemap.org">OpenFreeMap</a> '
    '&copy; <a href="https://www.openmaptiles.org/">OpenMapTiles</a>, '
    "data &copy; OpenStreetMap contributors"
)
# OpenFreeMap promises no uptime, so a map opened from disk says what to do
# when it can't draw a background.
BASEMAP_FAILED_NOTE = (
    "The background map could not load. Check your internet connection, or "
    "open this map from the DJI Metadata Embedder app or with "
    "\u201cdji-embed serve\u201d to use another background."
)
# A server that never answers raises no error, so the note also shows after
# this long without a tile. It goes away if one arrives later.
BASEMAP_TIMEOUT_MS = 10000


@dataclass(frozen=True)
class TileStyle:
    """One basemap: Leaflet URL template + provider attribution + max zoom."""

    url: str
    max_zoom: int
    attribution: str


TILE_STYLES: dict[str, TileStyle] = {
    "osm": TileStyle(
        url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png",
        max_zoom=19,
        attribution="&copy; OpenStreetMap contributors",
    ),
    "osm-hot": TileStyle(
        url="https://{s}.tile.openstreetmap.fr/hot/{z}/{x}/{y}.png",
        max_zoom=19,
        attribution=(
            "&copy; OpenStreetMap contributors, style &copy; Humanitarian "
            "OpenStreetMap Team, hosted by OpenStreetMap France"
        ),
    ),
    "opentopomap": TileStyle(
        url="https://{s}.tile.opentopomap.org/{z}/{x}/{y}.png",
        max_zoom=17,
        attribution=(
            "map data &copy; OpenStreetMap contributors, SRTM | style "
            "&copy; OpenTopoMap (CC-BY-SA)"
        ),
    ),
    "cyclosm": TileStyle(
        url="https://{s}.tile-cyclosm.openstreetmap.fr/cyclosm/{z}/{x}/{y}.png",
        max_zoom=20,
        attribution=(
            "&copy; OpenStreetMap contributors, style CyclOSM, hosted by "
            "OpenStreetMap France"
        ),
    ),
}

DEFAULT_TILE_STYLE = "osm"


def tile_layer_js(style: str) -> str:
    """Return the JS that adds the *style* basemap to the Leaflet ``map``.

    For ``osm`` the page picks its basemap when it opens: OpenFreeMap from
    disk, OpenStreetMap otherwise (see the module docstring).

    The values are trusted module constants (URL template and attribution
    HTML), embedded verbatim into the page's app script; ``json.dumps``
    provides the JS string quoting. Unknown *style* raises ``KeyError`` —
    the CLI restricts choices to :data:`TILE_STYLES` before this runs.
    """
    ts = TILE_STYLES[style]
    # The generator credit joins the provider's line at render time so the
    # TILE_STYLES data stays purely the providers' required attribution.
    attribution = f"{ts.attribution} | {attribution_credit()}"
    layer = (
        f"L.tileLayer({json.dumps(ts.url)}, {{\n"
        f"  maxZoom: {ts.max_zoom},\n"
        f"  attribution: {json.dumps(attribution)}\n"
        "}).addTo(map);"
    )
    if style != "osm":
        return layer
    return (
        "if (location.protocol === 'file:') {\n"
        f"{_openfreemap_js(ts.max_zoom)}"
        "} else {\n"
        f"{layer}\n"
        "}"
    )


def _openfreemap_js(max_zoom: int) -> str:
    """JS that loads MapLibre and adds OpenFreeMap as a Leaflet layer.

    The libraries load only here, so a served map doesn't fetch them. If
    anything fails, the page keeps its content on a plain background and shows
    :data:`BASEMAP_FAILED_NOTE` until a tile does arrive. The map
    needs its own maximum zoom: no tile layer is there to supply it when the
    page fits its view.
    """
    base = f"https://unpkg.com/maplibre-gl@{MAPLIBRE_VERSION}/dist/maplibre-gl"
    plugin = (
        "https://unpkg.com/@maplibre/maplibre-gl-leaflet"
        f"@{_MAPLIBRE_LEAFLET_VERSION}/leaflet-maplibre-gl.js"
    )
    attribution = f"{OPENFREEMAP_ATTRIBUTION} | {attribution_credit()}"
    return f"""\
  map.setMaxZoom({max_zoom});
  const loadAsset = (tag, urlProp, url, integrity) =>
    new Promise((resolve, reject) => {{
      const el = document.createElement(tag);
      el.integrity = integrity;
      el.crossOrigin = '';
      if (tag === 'link') el.rel = 'stylesheet';
      el.onload = resolve;
      el.onerror = () => reject(new Error('could not load ' + url));
      el[urlProp] = url;
      document.head.appendChild(el);
    }});
  let note = null;
  let drawn = false;
  const failed = err => {{
    console.warn('No basemap:', err);
    if (note || drawn) return;
    note = document.createElement('div');
    note.className = 'basemap-note';
    note.setAttribute('role', 'status');
    note.style.cssText = 'position:absolute;top:10px;left:50%;' +
      'transform:translateX(-50%);z-index:1000;background:#fffbe6;' +
      'color:#222;border:1px solid #e0d8a8;border-radius:4px;' +
      'padding:6px 28px 6px 12px;font:13px/1.4 sans-serif;' +
      'width:max-content;max-width:min(420px,50vw);box-sizing:border-box';
    note.textContent = {json.dumps(BASEMAP_FAILED_NOTE)};
    const close = document.createElement('button');
    close.textContent = '\u00d7';
    close.setAttribute('aria-label', 'Dismiss');
    close.style.cssText = 'position:absolute;right:6px;top:4px;border:none;' +
      'background:none;cursor:pointer;font-size:14px';
    close.addEventListener('click', () => note.remove());
    note.appendChild(close);
    document.body.appendChild(note);
  }};
  setTimeout(() => failed(new Error('no answer yet')), {BASEMAP_TIMEOUT_MS});
  loadAsset('link', 'href', "{base}.css", "{MAPLIBRE_CSS_SRI}")
    .then(() => loadAsset('script', 'src', "{base}.js", "{MAPLIBRE_JS_SRI}"))
    .then(() => loadAsset('script', 'src', "{plugin}", "{_MAPLIBRE_LEAFLET_SRI}"))
    .then(() => fetch("{OPENFREEMAP_STYLE}"))
    .then(res => {{
      if (!res.ok) throw new Error('HTTP ' + res.status);
      return res.json();
    }})
    .then(style => {{
      const layer = L.maplibreGL({{
        style,
        attributionControl: {{ customAttribution: {json.dumps(attribution)} }}
      }}).addTo(map);
      const vector = id => (style.sources[id] || {{}}).type === 'vector';
      const gl = layer.getMaplibreMap();
      gl.on('error', ev => {{ if (vector(ev.sourceId)) failed(ev.error); }});
      gl.on('sourcedata', ev => {{
        if (!ev.tile || !vector(ev.sourceId)) return;
        drawn = true;
        if (note) note.remove();
      }});
    }})
    .catch(failed);
"""
