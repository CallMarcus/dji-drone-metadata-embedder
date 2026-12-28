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
    anything fails, the flights still show on a plain background. The map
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
  loadAsset('link', 'href', "{base}.css", "{MAPLIBRE_CSS_SRI}")
    .then(() => loadAsset('script', 'src', "{base}.js", "{MAPLIBRE_JS_SRI}"))
    .then(() => loadAsset('script', 'src', "{plugin}", "{_MAPLIBRE_LEAFLET_SRI}"))
    .then(() => L.maplibreGL({{
      style: "{OPENFREEMAP_STYLE}",
      attributionControl: {{ customAttribution: {json.dumps(attribution)} }}
    }}).addTo(map))
    .catch(err => console.warn('No basemap:', err));
"""
