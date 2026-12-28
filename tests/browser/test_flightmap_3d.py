"""3D flightmap (issue #268) behaviour in a real headless Chromium.

The map boots over MapLibre, lists flights in the ``#flights-panel``
checkbox panel, and degrades to the flat-view ``.map-note`` banner when its
terrain source errors. The harness (see ``conftest.py``) aborts every
non-unpkg, non-image external request, so the Mapterhorn TileJSON fetch is
always blocked here — that deterministically exercises the terrain-failure
path on every run, it is not a workaround.
"""

from datetime import datetime, timedelta

import pytest

pytest.importorskip("playwright")

from playwright.sync_api import expect

from dji_metadata_embedder.geo.flightmap3d_html import flights_to_3d_html
from dji_metadata_embedder.geo.track import Track, TrackPoint

pytestmark = pytest.mark.browser


def _flight(name: str, lat: float, lon: float, points: int) -> Track:
    t0 = datetime(2026, 6, 15, 12, 0, 0)
    return Track(
        name=name,
        points=[
            TrackPoint(
                lat=lat,
                lon=lon + i * 0.0006,
                alt=100.0 + i,
                timestamp=f"00:00:{i:02d},000",
                utc=t0 + timedelta(seconds=i * 10.0),
            )
            for i in range(points)
        ],
    )


def test_3d_map_boots_and_lists_flights(serve_map, page):
    html = flights_to_3d_html(
        [_flight("DJI_0001", 10.0, 20.0, 5), _flight("DJI_0002", 11.0, 21.0, 5)],
        "trip",
    )
    serve_map(html)
    expect(page.locator("#flights-panel")).to_be_visible(timeout=15000)
    assert page.locator("#flights-panel input[type=checkbox]").count() == 2
    assert page.locator("#map canvas").count() >= 1


def test_layer_panel_folds_to_one_button_and_reopens(serve_map, page):
    # #542: the hand-built panel is the largest thing on the page once
    # airspace notes ride in it; like Leaflet's control on the 2D map it
    # must be able to fold down to a single button, and come back.
    html = flights_to_3d_html(
        [_flight("DJI_0001", 10.0, 20.0, 5), _flight("DJI_0002", 11.0, 21.0, 5)],
        "trip",
    )
    serve_map(html)
    panel = page.locator("#flights-panel")
    toggle = page.locator("#panel-toggle")
    rows = page.locator("#flights-panel input[type=checkbox]")
    expect(panel).to_be_visible(timeout=15000)
    expect(toggle).to_have_attribute("aria-expanded", "true")
    expect(rows.first).to_be_visible()
    open_width = panel.bounding_box()["width"]

    toggle.click()
    expect(toggle).to_have_attribute("aria-expanded", "false")
    expect(toggle).to_have_text("Layers \u25be")
    expect(rows.first).to_be_hidden()
    assert rows.count() == 2  # hidden, never removed
    assert panel.bounding_box()["width"] < open_width

    toggle.click()
    expect(toggle).to_have_attribute("aria-expanded", "true")
    expect(rows.first).to_be_visible()
    expect(rows.nth(1)).to_be_visible()


def test_3d_terrain_failure_shows_flat_view_banner(serve_map, page):
    html = flights_to_3d_html([_flight("DJI_0001", 10.0, 20.0, 5)], "trip")
    serve_map(html)
    expect(page.locator(".map-note")).to_contain_text(
        "Terrain tiles unavailable", timeout=15000
    )


def test_3d_toggle_hides_a_flight(serve_map, page):
    html = flights_to_3d_html(
        [_flight("DJI_0001", 10.0, 20.0, 5), _flight("DJI_0002", 11.0, 21.0, 5)],
        "trip",
    )
    serve_map(html)
    expect(page.locator("#flights-panel")).to_be_visible(timeout=15000)
    page.locator("#flights-panel input[type=checkbox]").first.uncheck()
    assert (
        page.evaluate("() => map.getLayoutProperty('flight-0', 'visibility')") == "none"
    )


def test_terrain_stub_gives_real_elevation(serve_map, page):
    html = flights_to_3d_html([_flight("DJI_0001", 10.0, 20.0, 5)], "trip")
    serve_map(html, terrain_stub=100.0)
    # queryTerrainElevation returns 0 (not null) until DEM tiles are live
    # (spike round 3), so poll for the stub's height directly.
    page.wait_for_function(
        "() => typeof map !== 'undefined' && map && map.queryTerrainElevation"
        " && Math.abs(map.queryTerrainElevation([20.0, 10.0]) - 100) < 2",
        timeout=20000,
    )
    # Terrain did not fail: the loading note goes and no banner replaces it.
    expect(page.locator(".map-note")).to_have_count(0, timeout=10000)
