"""Maps opened from disk (file://) must not ask OpenStreetMap for tiles.

Browsers send no Referer from a file:// page, and OpenStreetMap answers such
requests with an "Access blocked" picture. From disk the maps draw OpenFreeMap
instead; served over HTTP they keep OpenStreetMap.
"""

import re
from datetime import datetime, timedelta
from urllib.parse import urlsplit

import pytest

pytest.importorskip("playwright")

from playwright.sync_api import expect

from dji_metadata_embedder.geo.flightmap3d_html import flights_to_3d_html
from dji_metadata_embedder.geo.flightmap_html import flights_to_html
from dji_metadata_embedder.geo.html_viewer import track_to_html
from dji_metadata_embedder.geo.track import Track, TrackPoint

from .conftest import _STUB_PNG, _fetch_asset

pytestmark = pytest.mark.browser

_OSM_HOST = "tile.openstreetmap.org"
_STYLE = {
    "version": 8,
    "glyphs": "https://tiles.openfreemap.org/fonts/{fontstack}/{range}.pbf",
    "sprite": "https://tiles.openfreemap.org/sprites/ofm",
    "sources": {
        "openmaptiles": {
            "type": "vector",
            "url": "https://tiles.openfreemap.org/planet",
        }
    },
    "layers": [
        {"id": "background", "type": "background"},
        {
            "id": "water",
            "type": "fill",
            "source": "openmaptiles",
            "source-layer": "water",
        },
        {
            "id": "building-3d",
            "type": "fill-extrusion",
            "source": "openmaptiles",
            "source-layer": "building",
        },
    ],
}
_TILEJSON = {
    "tilejson": "3.0.0",
    "tiles": ["https://tiles.openfreemap.org/planet/{z}/{x}/{y}.pbf"],
    "minzoom": 0,
    "maxzoom": 14,
    "vector_layers": [{"id": "water", "fields": {}}, {"id": "building", "fields": {}}],
}
# Every library the pages can load, from their own integrity declarations.
_ASSET_RE = re.compile(
    r'"(https://unpkg\.com/[^"]+)"[,\s]+(?:integrity=)?"(sha256-[^"]+)"'
)


def _track() -> Track:
    t0 = datetime(2026, 6, 15, 12, 0, 0)
    return Track(
        name="DJI_0001",
        points=[
            TrackPoint(
                lat=10.0,
                lon=20.0 + i * 0.0006,
                alt=100.0 + i,
                timestamp=f"00:00:{i:02d},000",
                utc=t0 + timedelta(seconds=i * 10.0),
            )
            for i in range(5)
        ],
    )


_FLAT_MAPS = {
    "flightmap": lambda: flights_to_html([_track()], "trip"),
    "convert-html": lambda: track_to_html(_track()),
}


@pytest.fixture
def open_from_disk(page, tmp_path):
    """Open an HTML string as a file:// page; return the URLs it requests."""

    def _open(
        html: str, *, style_status: int | None = 200, tile_status: int | None = 200
    ) -> list[str]:
        path = tmp_path / "map.html"
        path.write_text(html, encoding="utf-8")
        assets = {u: _fetch_asset(u, sri) for u, sri in _ASSET_RE.findall(html)}
        requested: list[str] = []
        cors = {"Access-Control-Allow-Origin": "*"}

        def route(r):
            url = r.request.url
            if url.startswith("file:"):
                return r.continue_()
            requested.append(url)
            if url in assets:
                ctype = "text/css" if url.endswith(".css") else "text/javascript"
                return r.fulfill(
                    body=assets[url].read_bytes(), content_type=ctype, headers=cors
                )
            if url.endswith("/styles/liberty"):
                if style_status is None:
                    return None  # never answered
                return r.fulfill(status=style_status, json=_STYLE, headers=cors)
            if url.endswith("/planet"):
                return r.fulfill(json=_TILEJSON, headers=cors)
            if url.endswith("/sprites/ofm.json"):
                return r.fulfill(json={}, headers=cors)
            if url.endswith(".pbf"):  # an empty vector tile is a valid one
                if tile_status is None:
                    return None
                return r.fulfill(status=tile_status, body=b"", headers=cors)
            if url.endswith(".png"):
                return r.fulfill(body=_STUB_PNG, content_type="image/png", headers=cors)
            return r.abort()

        page.route("**/*", route)
        page.goto(path.as_uri())
        return requested

    return _open


def _is_osm_tile(url: str) -> bool:
    # The 2D maps ask a., b. and c., the 3D map the bare host.
    host = urlsplit(url).hostname or ""
    return host in {_OSM_HOST, *(f"{s}.{_OSM_HOST}" for s in "abc")}


def _asks_osm(urls: list[str]) -> bool:
    return any(_is_osm_tile(u) for u in urls)


@pytest.mark.parametrize("make", _FLAT_MAPS.values(), ids=_FLAT_MAPS.keys())
def test_flat_map_from_disk_draws_openfreemap(open_from_disk, page, make):
    requested = open_from_disk(make())
    expect(page.locator(".leaflet-gl-layer canvas")).to_be_visible(timeout=15000)
    credit = page.locator(".leaflet-control-attribution")
    expect(credit).to_contain_text("OpenFreeMap")
    expect(credit).to_contain_text("OpenStreetMap contributors")
    expect(credit).to_contain_text("dji-embed")
    assert page.evaluate("map.getMaxZoom()") == 19
    assert page.locator(".leaflet-overlay-pane path").count() >= 1
    assert not _asks_osm(requested)
    expect(page.locator(".basemap-note")).to_have_count(0)


def test_flat_map_from_disk_survives_a_missing_library(open_from_disk, page):
    # The flight must show even when the basemap's libraries can't load.
    html = flights_to_html([_track()], "trip").replace("maplibre-gl@", "missing@")
    html = re.sub(r"https://unpkg\.com/missing@[^\"]+", "https://unpkg.invalid/x", html)
    open_from_disk(html)
    expect(page.locator(".basemap-note")).to_contain_text("dji-embed serve")
    assert page.locator(".leaflet-overlay-pane path").count() >= 1


@pytest.mark.parametrize("fault", [{"style_status": 503}, {"tile_status": 403}])
def test_flat_map_from_disk_says_when_openfreemap_refuses(open_from_disk, page, fault):
    open_from_disk(flights_to_html([_track()], "trip"), **fault)
    note = page.locator(".basemap-note")
    expect(note).to_contain_text("dji-embed serve", timeout=15000)
    assert page.locator(".leaflet-overlay-pane path").count() >= 1
    note.get_by_role("button", name="Dismiss").click()
    expect(note).to_have_count(0)


def test_3d_map_from_disk_draws_openfreemap_under_the_flight(open_from_disk, page):
    requested = open_from_disk(flights_to_3d_html([_track()], "trip"))
    page.wait_for_function(
        "map.getLayer('water') && map.getStyle().layers.at(-1).id !== 'water'",
        timeout=15000,
    )
    ids = page.evaluate("map.getStyle().layers.map(l => l.id)")
    assert ids[:2] == ["background", "water"]
    assert "building-3d" not in ids  # would hide the draped track
    credit = page.locator(".maplibregl-ctrl-attrib")
    expect(credit).to_contain_text("OpenFreeMap")
    expect(page.locator(".map-note", has_text="dji-embed serve")).to_have_count(0)
    assert not _asks_osm(requested)


@pytest.mark.parametrize(
    ("make", "note", "flight"),
    [
        (flights_to_html, ".basemap-note", "!!document.querySelector('path')"),
        (
            flights_to_3d_html,
            ".map-note",
            "!!(map.getLayer && map.getLayer('flight-0'))",
        ),
    ],
    ids=["flat", "3d"],
)
@pytest.mark.parametrize("silent", ["style_status", "tile_status"])
def test_unanswered_openfreemap_holds_nothing_up(
    open_from_disk, page, make, note, flight, silent
):
    # A server that accepts the request and never answers raises no error.
    open_from_disk(make([_track()], "trip"), **{silent: None})
    page.wait_for_function(flight, polling=100, timeout=9000)
    expect(page.locator(note, has_text="dji-embed serve")).to_be_visible(timeout=15000)


@pytest.mark.parametrize("fault", [{"style_status": 503}, {"tile_status": 403}])
def test_3d_map_from_disk_says_when_openfreemap_refuses(open_from_disk, page, fault):
    open_from_disk(flights_to_3d_html([_track()], "trip"), **fault)
    expect(page.locator(".map-note", has_text="dji-embed serve")).to_be_visible(
        timeout=15000
    )
    expect(page.locator("#flights-panel")).to_be_visible(timeout=15000)


@pytest.mark.parametrize(
    "make",
    [
        lambda: flights_to_html([_track()], "trip"),
        lambda: flights_to_3d_html([_track()], "trip"),
    ],
    ids=["flat", "3d"],
)
def test_served_map_keeps_openstreetmap(serve_map, page, make):
    requested: list[str] = []
    page.on("request", lambda r: requested.append(r.url))
    with page.expect_request(lambda r: _is_osm_tile(r.url)):
        serve_map(make())
    assert not any(urlsplit(u).hostname == "tiles.openfreemap.org" for u in requested)


_LONG_CREDIT = (
    "OpenFreeMap \u00a9 OpenMapTiles, data \u00a9 OpenStreetMap contributors | "
    "dji-embed | Terrain \u00a9 Mapterhorn (Copernicus DEM)"
)


@pytest.mark.parametrize("width", [700, 1260])
@pytest.mark.parametrize(
    ("make", "inner"),
    [
        (flights_to_html, ".leaflet-control-attribution"),
        (flights_to_3d_html, ".maplibregl-ctrl-attrib-inner"),
    ],
    ids=["flat", "3d"],
)
def test_playback_bar_never_covers_the_credit(open_from_disk, page, make, inner, width):
    # Attribution is a condition of using the maps. The harness has no terrain
    # credit, so write the full line the real 3D page shows.
    page.set_viewport_size({"width": width, "height": 700})
    open_from_disk(make([_track()], "trip"))
    expect(page.locator(inner)).to_contain_text("OpenFreeMap", timeout=15000)
    page.locator(inner).evaluate(
        "(el, text) => { el.textContent = text; }", _LONG_CREDIT
    )
    credit = page.locator(inner).bounding_box()
    bar = page.locator(".playback").bounding_box()
    apart = (
        bar["x"] + bar["width"] <= credit["x"]
        or bar["y"] + bar["height"] <= credit["y"]
    )
    assert apart, (bar, credit)
