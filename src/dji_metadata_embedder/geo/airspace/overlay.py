"""Overlay content for the --airspace flightmap layer (#413 PR 2).

Pure: no I/O, no network. Dedupes each track's fetched zones, runs the
shipped evaluator, and emits one JSON-able dict the 2D map embeds.
Restriction classes and limits are published data for the popups — never
verdicts. All fetched zones are included (the map shows the area's
published picture); time-window relevance lives in each zone's
``applicability`` text, and entered-facts only ever come from the
evaluator's findings.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from ..track import Track
from .evaluate import evaluate
from .fetch import AirspaceData
from .model import M_PER_FT, Applicability, VerticalLimit

_MTIME_NOTE = "times derived from file modification times, not telemetry datetimes"
_LOGGED_DATE_NOTE = "times from the flight log, timezone unknown"
_PARTIAL_NOTE = "point timestamps are incomplete"


def _fmt_entry(dt: datetime | None, shift: timedelta | None) -> str | None:
    """UTC, or the logged local time when the timezone is unknown."""
    if dt is None or shift is None:
        return _fmt_utc(dt)
    return (dt + shift).strftime("%Y-%m-%d %H:%M:%S local time")


def _fmt_utc(dt: datetime | None) -> str | None:
    return dt.strftime("%Y-%m-%d %H:%M:%S UTC") if dt else None


def _fmt_limit(limit: VerticalLimit | None) -> str | None:
    return limit.label() if limit is not None else None


def _upper_numeric(
    limit: VerticalLimit | None,
) -> tuple[float | None, str | None]:
    """Published ceiling in metres + datum for the 3D volumes (#424);
    (None, None) when not stated — the 3D map renders those flat. A
    flight level is a pressure datum, not a map height: FL ceilings
    render flat too rather than faking a conversion."""
    if limit is None or limit.unit == "FL":
        return None, None
    metres = limit.value * M_PER_FT if limit.unit == "ft" else limit.value
    return metres, limit.reference


def _fmt_window(win: Applicability) -> str:
    if win.start and win.end:
        return f"{_fmt_utc(win.start)} – {_fmt_utc(win.end)}"
    if win.start:
        return f"from {_fmt_utc(win.start)}"
    if win.end:
        return f"until {_fmt_utc(win.end)}"
    return "open-ended"


def _time_note(track: Track) -> str | None:
    times = [p.utc for p in track.points if p.utc is not None]
    if len(times) != len(track.points) or not times:
        return _PARTIAL_NOTE
    if track.local_start is not None:
        return _LOGGED_DATE_NOTE
    return _MTIME_NOTE if track.utc_source == "mtime" else None


def zones_to_overlay_json(
    tracks: list[Track], airspace_per_track: list[AirspaceData]
) -> dict:
    """One embeddable dict: deduped zones + entered-facts + corner notes."""
    zone_dicts: dict[tuple[str, str], dict] = {}
    notes: list[str] = []
    covered = False
    for track, data in zip(tracks, airspace_per_track):
        if data.gap_reason is not None:
            line = f"Airspace, {track.name}: {data.gap_reason}"
            if line not in notes:
                notes.append(line)
            continue
        covered = True
        if data.source is not None:
            line = f"Airspace: {data.source.feed}, "
            if data.source.effective:
                line += f"effective {data.source.effective}, "
            line += f"fetched {data.source.fetched}"
            if line not in notes:
                notes.append(line)
            if data.source.note:
                note_line = f"Airspace note: {data.source.note}"
                if note_line not in notes:
                    notes.append(note_line)
        report = evaluate(track, data.zones)
        for zone in data.zones:
            key = (zone.source.feed, zone.identifier)
            if key not in zone_dicts:
                upper_m, upper_ref = _upper_numeric(zone.upper)
                zone_dicts[key] = {
                    "id": zone.identifier,
                    "name": zone.name,
                    "restriction": zone.restriction,
                    "lower": _fmt_limit(zone.lower),
                    "upper": _fmt_limit(zone.upper),
                    "upper_m": upper_m,
                    "upper_ref": upper_ref,
                    "applicability": [_fmt_window(w) for w in zone.applicability],
                    "polygons": zone.polygons,
                    "holes": zone.holes,
                    # Holes per polygon part (#593), only when the parser
                    # grouped them, so zone-level feeds keep their shape.
                    **(
                        {"part_holes": zone.part_holes}
                        if zone.part_holes is not None
                        else {}
                    ),
                    # Published, unevaluated text (#503) — only when the
                    # zone carries any, so undated/plain feeds keep shape.
                    **(
                        {"activation": list(zone.activation)} if zone.activation else {}
                    ),
                    **({"notes": list(zone.notes)} if zone.notes else {}),
                    **(
                        {"status": zone.not_active_reason}
                        if zone.not_active_reason
                        else {}
                    ),
                    "source": {
                        "feed": zone.source.feed,
                        "license": zone.source.license,
                        "fetched": zone.source.fetched,
                        **(
                            {"effective": zone.source.effective}
                            if zone.source.effective
                            else {}
                        ),
                    },
                    "entered": [],
                }
        note = _time_note(track)
        for finding in report.findings:
            if not finding.entered:
                continue
            key = (finding.zone.source.feed, finding.zone.identifier)
            zone_dicts[key]["entered"].append(
                {
                    "flight": track.name,
                    "entry_utc": _fmt_entry(finding.entry_utc, track.local_shift),
                    "exit_utc": _fmt_entry(finding.exit_utc, track.local_shift),
                    "max_rel_alt_m": finding.max_rel_alt_m,
                    "max_amsl_m": finding.max_amsl_m,
                    "time_note": note,
                }
            )
    return {
        "zones": list(zone_dicts.values()),
        "notes": notes,
        "covered": covered,
    }
