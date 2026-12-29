"""Evaluator tests (#413): pure geometry + windows + dwell maxima."""

from datetime import datetime

from dji_metadata_embedder.geo.airspace import (
    Applicability,
    SourceInfo,
    VerticalLimit,
    Zone,
)
from dji_metadata_embedder.geo.airspace.evaluate import evaluate, point_in_ring
from dji_metadata_embedder.geo.track import Track, TrackPoint

SRC = SourceInfo(
    feed="test",
    url="u",
    fetched="2026-07-30T12:00:00Z",
    license="CC0",
    caveat="informational",
)
SQUARE = [(6.0, 49.0), (6.2, 49.0), (6.2, 49.2), (6.0, 49.2), (6.0, 49.0)]


def _zone(**over):
    base = {
        "identifier": "Z1",
        "name": "Zone 1",
        "restriction": "REQ_AUTHORISATION",
        "lower": VerticalLimit(0, "m", "AGL"),
        "upper": VerticalLimit(120, "m", "AGL"),
        "applicability": [],
        "polygons": [SQUARE],
        "source": SRC,
        "native": {},
    }
    base.update(over)
    return Zone(**base)


def _pt(lat, lon, minute, rel=50.0, alt=300.0):
    return TrackPoint(
        lat=lat,
        lon=lon,
        alt=alt,
        timestamp="c",
        utc=datetime(2026, 7, 30, 12, minute),
        rel_alt=rel,
    )


def test_point_in_ring_basics():
    assert point_in_ring(6.1, 49.1, SQUARE)
    assert not point_in_ring(6.3, 49.1, SQUARE)


def test_an_entered_zone_carries_entry_exit_and_dwell_maxima():
    track = Track(
        name="t",
        points=[
            _pt(48.9, 6.1, 0, rel=10, alt=250),  # outside
            _pt(49.1, 6.1, 1, rel=80, alt=330),  # inside
            _pt(49.15, 6.1, 2, rel=95, alt=345),  # inside, the maxima
            _pt(49.3, 6.1, 3, rel=120, alt=370),  # outside again (higher, ignored)
        ],
    )
    report = evaluate(track, [_zone()], surface_heights_m=[12.0, 81.0, 96.5, 130.0])
    f = report.findings[0]
    assert f.entered
    assert f.entry_utc == datetime(2026, 7, 30, 12, 1)
    assert f.exit_utc == datetime(2026, 7, 30, 12, 2)
    assert f.max_rel_alt_m == 95
    assert f.max_surface_m == 96.5
    assert f.max_amsl_m == 345


def test_a_missed_zone_reports_not_entered():
    track = Track(name="t", points=[_pt(48.5, 5.0, 0)])
    f = evaluate(track, [_zone()], surface_heights_m=None).findings[0]
    assert not f.entered and f.entry_utc is None and f.max_surface_m is None


def test_zones_outside_the_flight_window_land_in_not_applicable():
    later = _zone(
        identifier="Z2",
        applicability=[
            Applicability(datetime(2026, 8, 1, 6), datetime(2026, 8, 1, 18), False)
        ],
    )
    track = Track(name="t", points=[_pt(49.1, 6.1, 0)])
    report = evaluate(track, [_zone(), later], surface_heights_m=None)
    assert [f.zone.identifier for f in report.findings] == ["Z1"]
    assert [z.identifier for z in report.not_applicable] == ["Z2"]


def test_a_window_overlapping_the_flight_stays_applicable():
    overlapping = _zone(
        applicability=[
            Applicability(datetime(2026, 7, 30, 11), datetime(2026, 7, 30, 13), False)
        ]
    )
    track = Track(name="t", points=[_pt(49.1, 6.1, 0)])
    assert evaluate(track, [overlapping], surface_heights_m=None).findings


def test_missing_point_utc_keeps_timed_zones_visible():
    timed = _zone(
        applicability=[Applicability(datetime(2030, 1, 1), datetime(2030, 1, 2), False)]
    )
    p = TrackPoint(lat=49.1, lon=6.1, alt=300, timestamp="c", utc=None)
    report = evaluate(Track(name="t", points=[p]), [timed], surface_heights_m=None)
    assert report.findings  # shown, never hidden, when time is uncertain


def test_a_zero_dwell_maximum_is_not_overwritten_by_a_lower_negative_value():
    # regression: `max(x or float("-inf"), ...)` treats a true 0.0 max as
    # falsy and lets a later, lower value overwrite it.
    track = Track(
        name="t",
        points=[
            _pt(49.1, 6.1, 0, rel=0.0, alt=0.0),
            _pt(49.1, 6.1, 1, rel=-5.0, alt=-5.0),
        ],
    )
    report = evaluate(track, [_zone()], surface_heights_m=[0.0, -5.0])
    f = report.findings[0]
    assert f.max_rel_alt_m == 0.0
    assert f.max_surface_m == 0.0
    assert f.max_amsl_m == 0.0


def test_reentering_a_zone_reports_one_spanning_entry_exit_window():
    track = Track(
        name="t",
        points=[
            _pt(49.1, 6.1, 0, rel=10, alt=300),  # enters
            _pt(49.1, 6.1, 1, rel=20, alt=310),  # still inside
            _pt(48.5, 5.0, 2, rel=999, alt=999),  # outside (higher, excluded)
            _pt(49.1, 6.1, 4, rel=30, alt=320),  # re-enters
        ],
    )
    report = evaluate(track, [_zone()], surface_heights_m=None)
    f = report.findings[0]
    assert f.entry_utc == datetime(2026, 7, 30, 12, 0)
    assert f.exit_utc == datetime(2026, 7, 30, 12, 4)
    assert f.max_rel_alt_m == 30
    assert f.max_amsl_m == 320


def test_mismatched_surface_heights_length_raises():
    track = Track(name="t", points=[_pt(49.1, 6.1, 0), _pt(49.1, 6.1, 1)])
    try:
        evaluate(track, [_zone()], surface_heights_m=[1.0])
        assert False, "expected ValueError"
    except ValueError as e:
        assert "1" in str(e) and "2" in str(e)


# #422: the parsers keep interior rings (holes) in Zone.holes; a point in
# any exterior ring counts unless a hole subtracts it. Plain even-odd
# parity across a flat ring list was rejected in review: it under-reports
# for overlapping same-limit volumes, the direction a record must never
# fail in.
HOLE = [(6.05, 49.05), (6.15, 49.05), (6.15, 49.15), (6.05, 49.15), (6.05, 49.05)]


def test_a_point_inside_an_interior_ring_is_not_entered():
    donut = _zone(polygons=[SQUARE], holes=[HOLE])
    track = Track(name="t", points=[_pt(49.1, 6.1, 0)])  # inside the hole
    report = evaluate(track, [donut], surface_heights_m=None)
    assert not report.findings[0].entered


def test_a_point_between_outer_ring_and_hole_is_entered():
    donut = _zone(polygons=[SQUARE], holes=[HOLE])
    track = Track(name="t", points=[_pt(49.175, 6.1, 0)])  # the donut band
    report = evaluate(track, [donut], surface_heights_m=None)
    assert report.findings[0].entered


def test_two_disjoint_polygons_both_count_as_the_zone():
    second = [(7.0, 50.0), (7.2, 50.0), (7.2, 50.2), (7.0, 50.2), (7.0, 50.0)]
    z = _zone(polygons=[SQUARE, second])
    track = Track(name="t", points=[_pt(50.1, 7.1, 0)])  # in the second only
    assert evaluate(track, [z], surface_heights_m=None).findings[0].entered


def test_a_point_inside_two_overlapping_volumes_is_entered():
    # Review regression pin: a zone published as overlapping same-limit
    # volumes must not cancel itself out for a point in the overlap.
    overlapping = [(6.1, 49.1), (6.3, 49.1), (6.3, 49.3), (6.1, 49.3), (6.1, 49.1)]
    z = _zone(polygons=[SQUARE, overlapping])
    track = Track(name="t", points=[_pt(49.15, 6.15, 0)])  # in both
    assert evaluate(track, [z], surface_heights_m=None).findings[0].entered


def test_a_duplicated_exterior_ring_still_counts():
    z = _zone(polygons=[SQUARE, SQUARE])  # a feed repeating geometry
    track = Track(name="t", points=[_pt(49.1, 6.1, 0)])
    assert evaluate(track, [z], surface_heights_m=None).findings[0].entered


def test_a_publisher_declared_inactive_zone_lands_in_not_applicable():
    # #562: Droneguide evaluates activity for the flight window server-side;
    # a zone it marks inactive is reported, labelled, not entered.
    z = _zone(
        not_active_reason="not active during the flight window (publisher's evaluation)"
    )
    track = Track(name="t", points=[_pt(49.1, 6.1, 0), _pt(49.1, 6.1, 5)])
    report = evaluate(track, [z])
    assert report.findings == []
    assert [x.identifier for x in report.not_applicable] == ["Z1"]


def test_track_window_is_public_and_needs_every_point_timed():
    from dji_metadata_embedder.geo.airspace.evaluate import track_window

    timed = Track(name="t", points=[_pt(49.1, 6.1, 0), _pt(49.1, 6.1, 5)])
    assert track_window(timed) == (
        datetime(2026, 7, 30, 12, 0),
        datetime(2026, 7, 30, 12, 5),
    )
    untimed = Track(
        name="t",
        points=[
            _pt(49.1, 6.1, 0),
            TrackPoint(lat=49.1, lon=6.1, alt=300, timestamp="c"),
        ],
    )
    assert track_window(untimed) is None


def test_not_applicable_lists_only_zones_the_flight_was_inside():
    # #562: a country-wide feed can carry hundreds of zones that were not in
    # force during the flight; "not applicable" is a statement about THIS
    # flight, so only zones the track actually entered are listed.
    far_square = [(7.0, 50.0), (7.2, 50.0), (7.2, 50.2), (7.0, 50.2), (7.0, 50.0)]
    timed_out_far = _zone(
        identifier="FAR",
        polygons=[far_square],
        applicability=[
            Applicability(datetime(2026, 8, 1, 6), datetime(2026, 8, 1, 18), False)
        ],
    )
    inactive_far = _zone(
        identifier="FAR2",
        polygons=[far_square],
        not_active_reason="not active (publisher's evaluation)",
    )
    inactive_here = _zone(
        identifier="HERE", not_active_reason="not active (publisher's evaluation)"
    )
    track = Track(name="t", points=[_pt(49.1, 6.1, 0), _pt(49.1, 6.1, 5)])
    report = evaluate(track, [timed_out_far, inactive_far, inactive_here])
    assert report.findings == []
    assert [z.identifier for z in report.not_applicable] == ["HERE"]


# #593: holes per polygon part. Part A is the square with HOLE cut out of
# it; part B is an island lying inside A's hole. With part_holes, A's hole
# cuts only A, so B still counts.
ISLAND = [(6.09, 49.09), (6.11, 49.09), (6.11, 49.11), (6.09, 49.11), (6.09, 49.09)]


def _entered(zone, lat, lon):
    track = Track(name="t", points=[_pt(lat, lon, 0)])
    return evaluate(track, [zone], surface_heights_m=None).findings[0].entered


def test_part_holes_cut_only_their_own_part():
    z = _zone(polygons=[SQUARE, ISLAND], holes=[HOLE], part_holes=[[HOLE], []])
    assert _entered(z, 49.1, 6.1)  # on the island B
    assert not _entered(z, 49.06, 6.06)  # in A's hole, off the island
    assert _entered(z, 49.175, 6.1)  # in A, clear of the hole


def test_without_part_holes_every_hole_cuts_every_part():
    # The zone-level contract (part_holes=None) a feed gets when it never
    # groups: A's hole also cuts the island, so a point on B is missed.
    # That is wrong for islands, which is why multi-part feeds with holes
    # must set part_holes; this test pins the older contract as documented.
    z = _zone(polygons=[SQUARE, ISLAND], holes=[HOLE])
    assert z.part_holes is None
    assert not _entered(z, 49.1, 6.1)  # the island is under-reported
    assert not _entered(z, 49.06, 6.06)
    assert _entered(z, 49.175, 6.1)


def _reference_inside(lon, lat, zone):
    """The pre-prefilter rule: plain ray casts, no bounding boxes."""
    if zone.part_holes is not None:
        return any(
            point_in_ring(lon, lat, ring)
            and not any(point_in_ring(lon, lat, h) for h in holes)
            for ring, holes in zip(zone.polygons, zone.part_holes)
        )
    if not any(point_in_ring(lon, lat, ring) for ring in zone.polygons):
        return False
    return not any(point_in_ring(lon, lat, h) for h in zone.holes)


def test_the_bounding_box_prefilter_never_changes_an_answer():
    import random
    from pathlib import Path

    from dji_metadata_embedder.geo.airspace.dipul import parse_dipul
    from dji_metadata_embedder.geo.airspace.ed318 import parse_ed318
    from dji_metadata_embedder.geo.airspace.enaire import parse_enaire
    from dji_metadata_embedder.geo.airspace.evaluate import _inside, _prepare

    fixtures = Path(__file__).parent.parent / "samples" / "airspace"
    zones = (
        parse_dipul((fixtures / "dipul-de.json").read_bytes(), SRC)
        + parse_ed318((fixtures / "ed318-ie.json").read_bytes(), SRC)
        + parse_ed318((fixtures / "ed318-se.json").read_bytes(), SRC)
        + parse_enaire((fixtures / "enaire-es.json").read_bytes(), SRC)
        + [
            _zone(polygons=[SQUARE, ISLAND], holes=[HOLE], part_holes=[[HOLE], []]),
            _zone(polygons=[SQUARE, ISLAND], holes=[HOLE]),
        ]
    )
    rng = random.Random(593)
    inside_hits = 0
    for zone in zones:
        prep = _prepare(zone)
        coords = [c for ring in zone.polygons for c in ring]
        lo_lon = min(c[0] for c in coords)
        hi_lon = max(c[0] for c in coords)
        lo_lat = min(c[1] for c in coords)
        hi_lat = max(c[1] for c in coords)
        pad_lon = (hi_lon - lo_lon) * 0.2 + 1e-4
        pad_lat = (hi_lat - lo_lat) * 0.2 + 1e-4
        # Random points over (and around) the zone, plus its own vertices,
        # where the box edges and the ray cast meet.
        points = [
            (
                rng.uniform(lo_lon - pad_lon, hi_lon + pad_lon),
                rng.uniform(lo_lat - pad_lat, hi_lat + pad_lat),
            )
            for _ in range(300)
        ] + coords[:50]
        for lon, lat in points:
            p = _pt(lat, lon, 0)
            got = _inside(p, zone, prep)
            assert got == _reference_inside(lon, lat, zone), (zone.identifier, lon, lat)
            inside_hits += got
    assert inside_hits > 100  # the sample really exercised the inside branch


def _unknown_timezone_track():
    """Logged 15 August, 12:00 to 12:05 local time, but saved in December:
    the point UTCs hold the file's saved time (#713)."""
    pts = [_pt(49.1, 6.1, 0), _pt(49.1, 6.1, 5)]
    for p, minute in zip(pts, (0, 5)):
        p.utc = datetime(2026, 12, 20, 15, minute)
    return Track(
        name="t",
        points=pts,
        utc_source="mtime",
        local_start=datetime(2026, 8, 15, 12, 0),
    )


def test_unknown_timezone_window_covers_every_offset_in_use():
    # Local 12:00 is 22:00 UTC the day before at +14:00, midnight UTC at -12:00.
    from dji_metadata_embedder.geo.airspace.evaluate import track_window

    assert track_window(_unknown_timezone_track()) == (
        datetime(2026, 8, 14, 22, 0),
        datetime(2026, 8, 16, 0, 5),
    )


def test_unknown_timezone_checks_zones_against_the_logged_date():
    flight_day = _zone(
        identifier="AUG",
        applicability=[
            Applicability(datetime(2026, 8, 15, 6), datetime(2026, 8, 15, 18))
        ],
    )
    saved_day = _zone(
        identifier="DEC",
        applicability=[
            Applicability(datetime(2026, 12, 20, 6), datetime(2026, 12, 20, 18))
        ],
    )
    report = evaluate(_unknown_timezone_track(), [flight_day, saved_day])
    assert [f.zone.identifier for f in report.findings if f.entered] == ["AUG"]
    assert [z.identifier for z in report.not_applicable] == ["DEC"]


def test_a_log_without_a_date_keeps_the_file_time_window():
    from dji_metadata_embedder.geo.airspace.evaluate import track_window

    track = _unknown_timezone_track()
    track.local_start = None
    assert track_window(track) == (
        datetime(2026, 12, 20, 15, 0),
        datetime(2026, 12, 20, 15, 5),
    )
