"""Command line interface for DJI Metadata Embedder."""

from __future__ import annotations

import json
import os
import sys
import webbrowser
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import click

from . import __version__
from .embedder import DJIMetadataEmbedder, run_doctor
from .geo import (
    DEFAULT_TILE_STYLE,
    TILE_STYLES,
    PhotomapError,
    convert_to_cot,
    convert_to_geojson,
    convert_to_html,
    convert_to_kml,
    folder_has_photos,
    parse_popup_fields,
    redact_photo_points,
    scan_flights,
    scan_photos,
    serve_directory,
    write_flights_3d_html,
    write_flights_geojson,
    write_flights_html,
    write_flights_kml,
    write_mixed_3d_html,
    write_mixed_html,
    write_photos_geojson,
    write_photos_html,
    write_photos_kml,
)
from .geo.airspace import fetch as airspace_fetch
from .geo.airspace.overlay import zones_to_overlay_json
from .geo.fcpxml import is_our_fcpxml, write_fcpxml
from .geo.flightlog import FlightLogError, merge_into_flights, parse_flight_log
from .geo.flightmap import _SRT_PATTERNS
from .geo.logfetch import LogFetchError, cache_path, fetch_log
from .geo.media import find_video_path, resolve_media
from .geo.moments import KINDS as MOMENT_KINDS
from .geo.panoedit import (
    DEFAULT_MAX_SERVE_WIDTH,
    PanoEditError,
    clean_backups,
    run_editor,
)
from .geo.record import build_records
from .geo.record_html import write_flight_record
from .geo.timeline import TimelineError, build_timeline
from .geo.videogimbal import (
    VideoGimbalReport,
    VideoGimbalUnavailable,
    schema_carries_gimbal,
)
from .metadata_check import check_metadata, media_files_in
from .mp4_telemetry import (
    _EXIFTOOL_INSTALL_HINT,
    Mp4TelemetryError,
    drop_proxy_duplicates,
    probe,
    video_globs,
)
from .progress import NullProgress, make_progress
from .telemetry_converter import (
    extract_telemetry_to_csv,
    extract_telemetry_to_gpx,
    parse_utc_offset,
    summarize_sun,
)
from .utilities import (
    check_dependencies,
    get_tool_versions,
    make_logging_nonblocking,
    setup_logging,
)
from .utils.exiftool import exiftool_available
from .utils.provision import EXIFTOOL_VERSION, provision_exiftool


# Exit codes for consistent CLI behavior
class ExitCode:
    SUCCESS = 0
    GENERAL_ERROR = 1
    DEPENDENCY_ERROR = 2
    VALIDATION_ERROR = 3
    FILE_ERROR = 4
    PARSER_ERROR = 5


def _print_version(ctx: click.Context, param: click.Parameter, value: bool) -> None:
    """Print application and toolchain versions."""
    if not value or ctx.resilient_parsing:
        return
    click.echo(f"dji-embed {__version__}")
    versions = get_tool_versions()
    for name in ("ffmpeg", "exiftool"):
        ver = versions.get(name)
        if ver:
            line = ver if ver.lower().startswith(name) else f"{name} {ver}"
        else:
            line = f"{name} not found"
        click.echo(line)
    ctx.exit(ExitCode.SUCCESS)


def _launched_from_explorer() -> bool:
    """True when this process is the sole owner of its console window.

    That is the double-click / drag-and-drop launch shape on Windows:
    Explorer spawns a fresh console holding only this process, and it
    vanishes the instant the process exits. Started from cmd/PowerShell,
    the shell also owns the console, so the count is >= 2.
    """
    if sys.platform != "win32":
        return False
    try:
        import ctypes

        process_ids = (ctypes.c_uint32 * 2)()
        count = ctypes.windll.kernel32.GetConsoleProcessList(process_ids, 2)
        return count <= 1
    except Exception:  # noqa: BLE001  # ctypes console probe: no console, or a non-standard runtime
        return False


def _dragdrop_pause() -> None:
    """Hold an Explorer-spawned console open so the message stays readable."""
    if getattr(sys, "frozen", False) and _launched_from_explorer():
        click.echo()
        click.pause("Press any key to close this window ...")


def _echo_dragdrop_hint() -> None:
    """Friendly double-click message instead of the full CLI help dump."""
    click.echo(f"dji-embed {__version__}")
    click.echo()
    click.echo(
        "To make a map of your drone footage: drag the folder that holds\n"
        "your videos or photos onto dji-embed.exe, and the map will open\n"
        "in your browser."
    )
    click.echo()
    click.echo("For everything else, open a terminal and run: dji-embed --help")


class DragDropGroup(click.Group):
    """Click group that also accepts a bare directory argument.

    Windows Explorer passes a dragged folder as ``argv[1]`` with no
    subcommand; routing that to the hidden ``dragdrop`` command is the whole
    no-command-line story of issue #264 stage 1.
    """

    def main(self, args: Sequence[str] | None = None, *pargs: Any, **extra: Any) -> Any:
        # args must be passed through untouched: click only applies its
        # Windows glob/~/env expansion when it receives args=None.
        argv = sys.argv[1:] if args is None else args
        if not argv and getattr(sys, "frozen", False) and _launched_from_explorer():
            _echo_dragdrop_hint()
            _dragdrop_pause()
            return None
        try:
            return super().main(None if args is None else list(args), *pargs, **extra)
        except SystemExit as e:
            if e.code not in (0, None):
                # Errors on a double-click launch print into a console that
                # closes instantly; hold it open (no-op elsewhere).
                _dragdrop_pause()
            raise

    def resolve_command(
        self, ctx: click.Context, args: list[str]
    ) -> tuple[str | None, click.Command | None, list[str]]:
        try:
            return super().resolve_command(ctx, args)
        except click.UsageError:
            paths = [Path(a) for a in args]
            if all(p.exists() for p in paths):
                if any(p.is_dir() for p in paths):
                    cmd = self.get_command(ctx, "dragdrop")
                    assert cmd is not None  # registered below in this module
                    return "dragdrop", cmd, args
                raise click.UsageError(
                    f"'{args[0]}' is a file. To make a map, drag the folder "
                    "that contains your footage instead."
                )
            if paths and paths[0].is_dir():
                raise click.UsageError(
                    f"'{args[0]}' is a folder, and bare-folder mapping takes "
                    "no other arguments. For options, name the command: "
                    f"dji-embed flightmap {args[0]} ... or "
                    f"dji-embed photomap {args[0]} ..."
                )
            raise


@click.group(
    cls=DragDropGroup,
    context_settings={"help_option_names": ["-h", "--help"]},
)
@click.option(
    "--version",
    is_flag=True,
    expose_value=False,
    is_eager=True,
    callback=_print_version,
    help="Show version and exit",
)
@click.option(
    "--log-json",
    is_flag=True,
    help="Output structured JSON logs for machine processing",
    envvar="DJIEMBED_LOG_JSON",
)
@click.pass_context
def main(ctx: click.Context, log_json: bool) -> None:
    """DJI Metadata Embedder - Embed drone telemetry into videos.

    Available commands:
      embed     Embed telemetry from SRT files into MP4 videos
      validate  Validate SRT/MP4/MOV pairs and report drift
      convert   Convert SRT telemetry to GPX or CSV formats
      timeline  Editor timeline (FCPXML) of a folder's clips with flight moments marked
      flightmap Map every flight in a folder (SRT logs or telemetry videos) on one map
      photomap  Map GPS-tagged still photos to an HTML/KML/GeoJSON map
      panoedit  Edit the opening view of 360° panoramas (drag, save, next)
      check     Analyze video files for embedded metadata
      doctor    Check system dependencies and configuration
    """
    ctx.ensure_object(dict)
    ctx.obj["log_json"] = log_json


@contextmanager
def _jsonl_terminal(
    progress: NullProgress, command: str, total: int | None = None
) -> Iterator[None]:
    """Enforce the contract's terminal rule around a command body.

    Emits ``start`` on entry; any exception escaping the body — Click or
    not — emits an ``error`` event before propagating, so a jsonl stream
    always ends with exactly one terminal event (the body emits ``result``
    as its last statement on success).
    """
    progress.start(command, total=total)
    try:
        yield
    except click.ClickException as e:
        progress.error(e.format_message())
        raise
    except BaseException as e:  # PermissionError, KeyboardInterrupt, bugs...
        progress.error(f"{type(e).__name__}: {e}")
        raise


# Shared by every progress-wired command (photomap/flightmap/embed/check/
# doctor/convert/validate/verify-sun/fetch-log). Contract: docs/PROGRESS_JSONL.md.
_progress_option = click.option(
    "--progress",
    "progress_mode",
    type=click.Choice(["jsonl"]),
    default=None,
    help="Emit machine-readable progress events on stdout, one JSON object "
    "per line (see docs/PROGRESS_JSONL.md). Suppresses human output on "
    "stdout; warnings and logs still go to stderr.",
)

# Shared by photomap and flightmap (#311). Keyless OpenStreetMap-data styles
# only; the choice affects the HTML basemap, other formats carry no basemap.
_tile_style_option = click.option(
    "--tile-style",
    type=click.Choice(list(TILE_STYLES), case_sensitive=False),
    default=DEFAULT_TILE_STYLE,
    show_default=True,
    help="Basemap style for the HTML map: standard OSM, Humanitarian "
    "(osm-hot), topographic (opentopomap), or cycling (cyclosm).",
)


@main.command()
@click.argument("directory", type=click.Path(exists=True, file_okay=False))
@click.option(
    "-o",
    "--output",
    type=click.Path(file_okay=False),
    help="Output directory (ignored if --overwrite)",
)
@click.option(
    "--overwrite",
    is_flag=True,
    help="Overwrite original video files in place (destination = input folder). "
    "Not with --container mkv.",
)
@click.option("--exiftool", is_flag=True, help="Also use ExifTool for GPS metadata")
@click.option("--dat", type=click.Path(exists=True), help="DAT flight log to merge")
@click.option("--dat-auto", is_flag=True, help="Auto-detect DAT logs matching videos")
@click.option(
    "--audio-sidecar",
    is_flag=True,
    help="Auto-detect a same-basename .m4a audio sidecar (e.g. DJI Neo 2) and "
    "mux it into the output (no re-encode).",
)
@click.option(
    "--redact",
    type=click.Choice(["none", "drop", "fuzz"], case_sensitive=False),
    default="none",
    show_default=True,
    help="Redact GPS coordinates",
)
@click.option(
    "--container",
    type=click.Choice(["mp4", "mkv"], case_sensitive=False),
    default="mp4",
    show_default=True,
    help="Output container. Neither one can hold DJI's djmd/dbgi data streams: "
    "keep the original file for those.",
)
@click.option(
    "--extract-home",
    is_flag=True,
    help="Opt-in: extract the HOME/launch point (operator location) into the "
    "JSON sidecar. Never written to the MP4. Subject to --redact.",
)
@_progress_option
@click.option("-v", "--verbose", is_flag=True, help="Verbose output")
@click.option("-q", "--quiet", is_flag=True, help="Suppress progress output")
def embed(
    directory: str,
    output: str | None,
    overwrite: bool,
    exiftool: bool,
    dat: str | None,
    dat_auto: bool,
    audio_sidecar: bool,
    redact: str,
    container: str,
    extract_home: bool,
    progress_mode: str | None,
    verbose: bool,
    quiet: bool,
) -> None:
    """Embed telemetry from SRT files into MP4 videos."""
    progress = make_progress(progress_mode)
    if progress.active:
        quiet = True  # stdout belongs to the JSONL events
    setup_logging(verbose, quiet)
    with _jsonl_terminal(progress, "embed"):
        if overwrite and container.lower() == "mkv":
            raise click.UsageError(
                "--overwrite can't be combined with --container mkv, because it "
                "keeps each video's own file name. Leave out --overwrite to get "
                "MKV copies in a separate folder."
            )
        deps_ok, missing = check_dependencies()
        if not deps_ok:
            raise click.ClickException(f"Missing dependencies: {', '.join(missing)}")

        embedder = DJIMetadataEmbedder(
            directory,
            output,
            overwrite=overwrite,
            dat_path=dat,
            dat_autoscan=dat_auto,
            redact=redact,
            container=container.lower(),
            extract_home=extract_home,
            audio_sidecar=audio_sidecar,
        )
        result = embedder.process_directory(
            use_exiftool=exiftool,
            on_progress=progress.advance if progress.active else None,
        )
        if progress.active:
            for message in result["warnings"] + result["errors"]:
                progress.warning(message)
            out_dir = str(Path(result["output_directory"]).resolve())
            progress.result(
                # Per-file failures keep the existing exit-0 behaviour;
                # ok=false is the machine-readable signal (see
                # docs/PROGRESS_JSONL.md).
                ok=not result["errors"],
                outputs=[out_dir],
                summary={
                    "processed": result["processed"],
                    "total": result["total_files"],
                    "warnings": len(result["warnings"]),
                    "errors": len(result["errors"]),
                    "output_directory": out_dir,
                },
            )


@main.command()
@click.argument("paths", nargs=-1, type=click.Path())
@_progress_option
@click.option("-v", "--verbose", is_flag=True, help="Verbose output")
@click.option("-q", "--quiet", is_flag=True, help="Suppress info output")
def check(
    paths: tuple[str, ...],
    progress_mode: str | None,
    verbose: bool,
    quiet: bool,
) -> None:
    """Check media files for embedded metadata."""
    progress = make_progress(progress_mode)
    if progress.active:
        quiet = True  # stdout belongs to the JSONL events
    setup_logging(verbose, quiet)
    # A directory argument stands for its top-level media files (GUI
    # M4b). Expanded before the start event so its total counts real
    # targets, not directory names.
    targets: list[str] = []
    empty_dirs: list[str] = []
    unreadable_dirs: list[str] = []
    for raw in paths:
        p = Path(raw)
        try:
            # is_dir itself raises when an ancestor denies traversal.
            is_dir = p.is_dir()
        except OSError:
            unreadable_dirs.append(raw)
            continue
        if is_dir:
            try:
                found = media_files_in(p)
            except OSError:
                unreadable_dirs.append(raw)
                continue
            if found:
                targets.extend(str(f) for f in found)
            else:
                empty_dirs.append(raw)
        else:
            targets.append(raw)
    with _jsonl_terminal(progress, "check", total=len(targets)):
        if not paths:
            raise click.ClickException("No file or directory specified")
        for directory in empty_dirs:
            progress.warning("No media files found", item=directory)
            if not progress.active:
                click.echo(f"{directory}: no media files found")
        for directory in unreadable_dirs:
            progress.warning("Not found or unreadable", item=directory)
            if not progress.active:
                click.echo(f"{directory}: not found or unreadable")
        files: dict[str, dict] = {}
        for index, target in enumerate(targets, start=1):
            progress.advance(index, len(targets), item=target)
            result = check_metadata(target)
            files[target] = result
            if not result:
                progress.warning("Not found or unreadable", item=target)
            if not progress.active:
                click.echo(f"{target}: {result}")
        progress.result(
            ok=True,
            outputs=[],
            summary={"checked": len(targets), "files": files},
        )


@main.command()
@click.argument(
    "command",
    type=click.Choice(
        ["gpx", "csv", "geojson", "kml", "html", "cot"], case_sensitive=False
    ),
)
@click.argument("input", type=click.Path(exists=True))
@click.option("-o", "--output", type=click.Path())
@click.option("-b", "--batch", is_flag=True, help="Batch process directory")
@click.option(
    "--tz-offset",
    default="auto",
    show_default=True,
    metavar="OFFSET",
    help="UTC offset for GPX/CoT timestamps, e.g. '+05:30' or '-8'. "
    "'auto' detects it from the SRT file mtime. Ignored for MP4 input "
    "(its GPSDateTime is already UTC).",
)
@click.option(
    "--redact",
    type=click.Choice(["none", "drop", "fuzz"], case_sensitive=False),
    default="none",
    show_default=True,
    help="GPS redaction, applied to the track in every format: drop removes "
    "the track (gpx/geojson/kml/html/cot) or blanks the GPS+sun columns "
    "(csv, rows kept); fuzz coarsens to ~100 m. The opt-in HOME marker is "
    "redacted the same way.",
)
@click.option(
    "--interval",
    type=float,
    default=1.0,
    show_default=True,
    help="cot only: seconds between sampled track points.",
)
@click.option(
    "--cot-type",
    default="a-n-A",
    show_default=True,
    metavar="CODE",
    help="cot only: CoT event type/affiliation code (default neutral air).",
)
@click.option(
    "--footprint",
    is_flag=True,
    help="Add camera footprint polygons (geojson/kml, redact=none only)",
)
@click.option(
    "--footprint-interval",
    type=float,
    default=2.0,
    show_default=True,
    help="Seconds between footprint samples",
)
@click.option(
    "--model",
    default=None,
    help="Drone model for the footprint FOV table (e.g. air3, mini4pro)",
)
@click.option(
    "--extract-home",
    is_flag=True,
    help="Opt-in: extract the HOME/launch point (operator location) into "
    "gpx/csv/geojson output. Subject to --redact.",
)
@_progress_option
@click.option("-v", "--verbose", is_flag=True)
@click.option("-q", "--quiet", is_flag=True)
def convert(
    command: str,
    input: str,
    output: str | None,
    batch: bool,
    tz_offset: str,
    redact: str,
    interval: float,
    cot_type: str,
    footprint: bool,
    footprint_interval: float,
    model: str | None,
    extract_home: bool,
    progress_mode: str | None,
    verbose: bool,
    quiet: bool,
) -> None:
    """Convert SRT or Autel .ass telemetry to GPX, CSV, GeoJSON, KML, CoT, or HTML.

    The html format embeds the flight data but loads Leaflet and the map tiles
    from the internet, so the produced file needs a connection to render.
    """
    progress = make_progress(progress_mode)
    if progress.active:
        quiet = True  # stdout belongs to the JSONL events
    setup_logging(verbose, quiet)
    src = Path(input)
    # Batch file count is unknown until the directory is scanned inside.
    with _jsonl_terminal(progress, "convert", total=None if batch else 1):
        try:
            offset = parse_utc_offset(tz_offset)
        except ValueError as e:
            raise click.BadParameter(str(e), param_hint="--tz-offset")

        if batch and not src.is_dir():
            raise click.ClickException("--batch requires a directory input")

        # -o pointing at an existing directory means "write <stem>.<ext> in
        # there", matching embed -o semantics (#257).
        if output is not None and Path(output).is_dir():
            suffix = ".cot.xml" if command == "cot" else f".{command}"
            output = str(Path(output) / (src.stem + suffix))

        def run_one(srt: Path, out: str | None) -> Path:
            def warn(message: str) -> None:
                progress.warning(message, item=srt.name)
                if not progress.active:
                    click.echo(f"{srt.name}: {message}", err=True)

            if command == "gpx":
                return extract_telemetry_to_gpx(
                    srt,
                    out,
                    tz_offset=offset,
                    extract_home=extract_home,
                    redact=redact,
                    warn=warn,
                )
            elif command == "csv":
                return extract_telemetry_to_csv(
                    srt,
                    out,
                    tz_offset=offset,
                    extract_home=extract_home,
                    redact=redact,
                    warn=warn,
                )
            elif command == "geojson":
                return convert_to_geojson(
                    srt,
                    out,
                    redact=redact,
                    footprint=footprint,
                    footprint_interval=footprint_interval,
                    model=model,
                    extract_home=extract_home,
                )
            elif command == "kml":
                return convert_to_kml(
                    srt,
                    out,
                    redact=redact,
                    footprint=footprint,
                    footprint_interval=footprint_interval,
                    model=model,
                )
            elif command == "cot":
                return convert_to_cot(
                    srt,
                    out,
                    redact=redact,
                    tz_offset=offset,
                    interval=interval,
                    cot_type=cot_type,
                )
            else:  # html
                return convert_to_html(srt, out, redact=redact)

        outputs: list[Path] = []
        skipped = 0
        if batch:
            patterns = (*_SRT_PATTERNS, *video_globs())
            seen: set[Path] = set()
            targets: list[Path] = []
            for pattern in patterns:
                for path in src.glob(pattern):
                    if path not in seen:
                        seen.add(path)
                        targets.append(path)
            targets = drop_proxy_duplicates(targets)
            for index, path in enumerate(targets, start=1):
                progress.advance(index, len(targets), item=path.name)
                try:
                    outputs.append(run_one(path, None))
                except Mp4TelemetryError as e:
                    skipped += 1
                    progress.warning(str(e), item=path.name)
                    if not progress.active:
                        click.echo(f"Skipping {path.name}: {e}", err=True)
        else:
            progress.advance(1, 1, item=src.name)
            try:
                outputs.append(run_one(src, output))
            except Mp4TelemetryError as e:
                raise click.ClickException(str(e))
        progress.result(
            ok=True,
            outputs=[str(p.resolve()) for p in outputs],
            summary={
                "converted": len(outputs),
                "skipped": skipped,
                "format": command,
            },
        )


def _parse_moments(
    ctx: click.Context, param: click.Parameter, value: str
) -> frozenset[str]:
    kinds = frozenset(k.strip().lower() for k in value.split(",") if k.strip())
    unknown = sorted(kinds - MOMENT_KINDS)
    if not kinds or unknown:
        choices = ", ".join(sorted(MOMENT_KINDS))
        detail = f" (unknown: {', '.join(unknown)})" if unknown else ""
        raise click.BadParameter(f"choose from {choices}{detail}")
    return kinds


def _timeline_output(folder: Path, output: str | None) -> Path:
    """Resolve -o and refuse to overwrite a timeline we did not write."""
    default_name = (folder.resolve().name or "timeline") + ".fcpxml"
    if output is None:
        out = folder / default_name
    elif Path(output).is_dir():
        out = Path(output) / default_name
    else:
        out = Path(output)
    if out.suffix.lower() != ".fcpxml":
        raise click.BadParameter(
            "the output must be an .fcpxml file", param_hint="-o/--output"
        )
    if not out.parent.is_dir():  # say so now, not after reading every clip
        raise click.BadParameter(
            f"the folder {out.parent} does not exist", param_hint="-o/--output"
        )
    if out.exists() and not is_our_fcpxml(out):
        raise click.UsageError(
            f"{out} exists and was not written by dji-embed (it may be a timeline "
            "you exported from your editor). Choose another name with -o."
        )
    return out


@main.command()
@click.argument("folder", type=click.Path(exists=True, file_okay=False, dir_okay=True))
@click.option(
    "-o",
    "--output",
    type=click.Path(),
    help="Output .fcpxml file or directory (default: <folder>/<folder-name>.fcpxml).",
)
@click.option(
    "--moments",
    "kinds",
    default="steady,reveal,rise",
    show_default=True,
    callback=_parse_moments,
    help="Which moments to mark: steady, reveal (reveals, tilts and pans), rise.",
)
@click.option(
    "--no-video-gimbal",
    is_flag=True,
    help="Don't read gimbal angles from the video when the SRT lacks them. "
    "Saves roughly 15 seconds per GB of video; reveals, tilts and pans are "
    "then skipped on those clips.",
)
@_progress_option
@click.option("-v", "--verbose", is_flag=True)
@click.option("-q", "--quiet", is_flag=True)
def timeline(
    folder: str,
    output: str | None,
    kinds: frozenset[str],
    no_video_gimbal: bool,
    progress_mode: str | None,
    verbose: bool,
    quiet: bool,
) -> None:
    """Build an editor timeline (FCPXML) of a folder's clips with flight moments marked.

    Clips are laid end to end in recording order. Steady stretches, gimbal
    reveals, tilts and pans, and altitude rises become markers. Opens in
    DaVinci Resolve and other FCPXML editors. Your clips are only read.
    """
    progress = make_progress(progress_mode)
    if progress.active:
        quiet = True  # stdout belongs to the JSONL events
    setup_logging(verbose, quiet)
    src = Path(folder)
    with _jsonl_terminal(progress, "timeline"):
        out = _timeline_output(src, output)

        def warn(message: str, item: str | None = None) -> None:
            progress.warning(message, item=item)
            if not progress.active:
                click.echo(f"{item}: {message}" if item else message, err=True)

        try:
            result = build_timeline(
                src,
                kinds=kinds,
                video_gimbal=not no_video_gimbal,
                progress=progress.advance,
                warn=warn,
            )
        except TimelineError as e:
            raise click.ClickException(str(e))
        try:
            write_fcpxml(result.clips, src.resolve().name or "timeline", out)
        except OSError as e:
            raise click.ClickException(f"Could not write {out}: {e}")
        counts = result.marker_counts()
        if not quiet:
            click.echo(f"Timeline written: {out}")
            found = ", ".join(f"{n} {kind}" for kind, n in counts.items() if n)
            click.echo(f"{len(result.clips)} clips, {found or 'no moments found'}")
        progress.result(
            ok=True,
            outputs=[str(out.resolve())],
            summary={
                "clips": len(result.clips) + result.omitted,
                "placed": len(result.clips),
                "omitted": result.omitted,
                "markers": counts,
                "gimbal": result.gimbal,
                "slowmo_clips": result.slowmo_clips,
            },
        )


@main.command()
@click.argument("directory", type=click.Path(exists=True, file_okay=False))
@click.option(
    "-o",
    "--output",
    type=click.Path(dir_okay=False),
    help="Output file; used as the base name when --format all",
)
@click.option(
    "-f",
    "--format",
    "fmt",
    type=click.Choice(["html", "kml", "geojson", "all"], case_sensitive=False),
    default="html",
    show_default=True,
    help="Map output format",
)
@click.option("-r", "--recursive", is_flag=True, help="Scan subdirectories too")
@click.option("--title", default=None, help="Map title (default: directory name)")
@click.option(
    "--link-originals",
    is_flag=True,
    help="HTML popups link the thumbnail/filename to the original photo file "
    "(resolves while the map stays next to the photos)",
)
@click.option(
    "--link-base",
    default=None,
    metavar="PREFIX",
    help="Folder or URL prefix for --link-originals hrefs, for when the "
    "originals do not sit beside the HTML (e.g. photos/ or "
    "https://example.com/photos/)",
)
@click.option(
    "--popup-fields",
    default=None,
    metavar="LIST",
    help="Limit what the HTML popups show: 'none' or a comma list of "
    "name, timestamp, camera, altitude, credit (default: all of them). "
    "Excluded details are left out of the HTML file entirely; the "
    "original photos are untouched. Other formats are unchanged.",
)
@click.option(
    "--redact",
    type=click.Choice(["none", "fuzz"], case_sensitive=False),
    default="none",
    show_default=True,
    help="GPS redaction: fuzz coarsens every photo location to ~100 m "
    "before writing (all formats). Linked/attached original files still "
    "carry exact GPS in their EXIF.",
)
@click.option(
    "--serve",
    "serve_map",
    is_flag=True,
    help="After writing the map, serve its folder at a private local address "
    "(http://127.0.0.1, this computer only) and open the browser. "
    "Implies --link-originals. Needed for the 360° viewer, which "
    "browsers block when the map is opened straight from disk. "
    "With -v, each HTTP request is logged.",
)
@click.option(
    "--pano-view-thumbs",
    "pano_view_thumbs",
    is_flag=True,
    help="Render square popup thumbnails at each panorama's saved opening "
    "view (GPano initial-view tags; set them with 'dji-embed "
    "panoedit'). Panoramas without a saved view keep the 2:1 strip.",
)
@_tile_style_option
@_progress_option
@click.option("-v", "--verbose", is_flag=True, help="Verbose output")
@click.option("-q", "--quiet", is_flag=True, help="Suppress info output")
def photomap(
    directory: str,
    output: str | None,
    fmt: str,
    recursive: bool,
    title: str | None,
    link_originals: bool,
    link_base: str | None,
    popup_fields: str | None,
    redact: str,
    serve_map: bool,
    pano_view_thumbs: bool,
    tile_style: str,
    progress_mode: str | None,
    verbose: bool,
    quiet: bool,
) -> None:
    """Map GPS-tagged still photos (JPG/JPEG/DNG/HEIC) as HTML, KML, or GeoJSON.

    Scans DIRECTORY with ExifTool, drops a pin per geotagged photo, and embeds
    each photo's EXIF thumbnail in the html/kml popups. The html map clusters
    nearby pins and loads Leaflet and OpenStreetMap tiles from the internet.
    Requires ExifTool (see 'dji-embed doctor'). GPano 360° panoramas open in
    an embedded viewer when --link-originals is set. Use --serve to view the
    map over local HTTP — required for the 360° viewer, which browsers block
    on maps opened straight from disk.
    """
    progress = make_progress(progress_mode)
    if progress.active:
        quiet = True  # stdout belongs to the JSONL events
        if serve_map:
            raise click.UsageError(
                "--serve cannot be combined with --progress jsonl (serving "
                "blocks; open the written HTML yourself instead)"
            )
    setup_logging(verbose, quiet)
    if serve_map:
        if fmt.lower() not in ("html", "all"):
            raise click.UsageError(
                "--serve requires the HTML map (use -f html or -f all)"
            )
        if link_base is not None:
            click.echo(
                "Note: --serve serves the map's own folder; --link-base "
                "links may not resolve through it",
                err=True,
            )
        link_originals = True
    if link_base is not None and not link_originals:
        raise click.UsageError("--link-base requires --link-originals")
    # --popup-fields (issue #296): parsed up front so a typo fails before the
    # (potentially long) ExifTool scan. None = default, popups show everything.
    popup_field_set: frozenset[str] | None = None
    if popup_fields is not None:
        try:
            popup_field_set = parse_popup_fields(popup_fields)
        except ValueError as e:
            raise click.BadParameter(str(e), param_hint="'--popup-fields'")
        if fmt.lower() not in ("html", "all"):
            click.echo(
                "Note: --popup-fields only affects HTML output; "
                f"{fmt.lower()} is unchanged",
                err=True,
            )
    if link_originals and fmt.lower() not in ("html", "all"):
        click.echo(
            "Note: --link-originals only affects HTML output; "
            f"{fmt.lower()} is unchanged",
            err=True,
        )
    # None = no links (default, self-contained map); "" = originals beside the
    # HTML; otherwise the user-supplied prefix.
    html_link_base = (link_base or "") if link_originals else None
    src = Path(directory)
    with _jsonl_terminal(progress, "photomap"):
        try:
            points, skipped = scan_photos(src, recursive=recursive)
        except PhotomapError as e:
            raise click.ClickException(str(e))
        if redact.lower() == "fuzz":
            points = redact_photo_points(points, "fuzz")
            if link_originals:
                click.echo(
                    "Note: --redact fuzz coarsens the map coordinates, but the "
                    "linked original photos still carry exact GPS in their EXIF",
                    err=True,
                )
        total = len(points) + len(skipped)
        if total == 0:
            raise click.ClickException(
                f"No photos (JPG/JPEG/DNG/HEIC) found in {src}"
                + ("" if recursive else " (use -r to scan subdirectories)")
            )
        if not points:
            raise click.ClickException(
                f"None of the {total} photos in {src} carry GPS coordinates"
            )
        if pano_view_thumbs:
            # Imported here, not at module load: panorender needs Pillow
            # (the [terrain] extra) and a base install must keep working
            # when the flag is never used (v2.7.0 shipped this import at
            # the top and broke every bare pip install).
            from .geo.panorender import (
                PanorenderUnavailable,
                apply_view_thumbnails,
            )

            try:
                replaced = apply_view_thumbnails(points, src)
            except PanorenderUnavailable as e:
                raise click.ClickException(str(e))
            if replaced and not quiet:
                click.echo(
                    f"Rendered {replaced} opening-view thumbnail"
                    f"{'s' if replaced != 1 else ''}"
                )
        for name in skipped:
            progress.warning("No GPS data", item=name)
            if verbose:
                click.echo(f"Skipped (no GPS): {name}", err=True)
        if not quiet:
            if skipped:
                click.echo(
                    f"Mapped {len(points)} of {total} photos; "
                    f"{len(skipped)} had no GPS data (use -v to list them)"
                )
            else:
                click.echo(
                    f"Mapped {len(points)} photo{'s' if len(points) != 1 else ''}"
                )
        map_title = title or src.resolve().name
        if fmt.lower() == "all":
            base = Path(output) if output else src / "photomap.html"
            targets = [
                (f, base.with_suffix(f".{f}")) for f in ("html", "kml", "geojson")
            ]
        else:
            f = fmt.lower()
            out = Path(output) if output else src / f"photomap.{f}"
            targets = [(f, out)]
        for f, out in targets:
            try:
                if f == "html":
                    write_photos_html(
                        points,
                        out,
                        map_title,
                        link_base=html_link_base,
                        popup_fields=popup_field_set,
                        tile_style=tile_style.lower(),
                    )
                elif f == "kml":
                    write_photos_kml(points, out, map_title)
                else:
                    write_photos_geojson(points, out)
            except OSError as e:
                raise click.ClickException(f"Could not write {out}: {e}")
        progress.result(
            ok=True,
            outputs=[str(out.resolve()) for _f, out in targets],
            summary={"photos": len(points), "skipped": len(skipped)},
        )
    if serve_map:
        html_out = next(out for f, out in targets if f == "html")
        serve_directory(
            html_out.parent,
            html_out.name,
            quiet=quiet,
            log_requests=verbose,
        )


def _hint_gimbal_from_video(tracks: list, src: Path) -> None:
    """Say once when 3D flights lack gimbal attitude their videos could supply.

    Only when ExifTool is present: without it there is nothing to probe and
    no honest way to know what the videos hold. The probe reads the moov
    atom alone (0.14 s on a 4 GB Air 3S clip), so it is cheap enough to run
    per gimbal-less flight (#546). A djmd track alone does not qualify: the
    schema it names must be one that carries gimbal attitude (Mini 5 Pro
    streams, say, hold position only).
    """
    if not exiftool_available():
        return
    carrying = 0
    for track in tracks:
        if any(
            p.gimbal_yaw is not None or p.gimbal_pitch is not None for p in track.points
        ):
            continue
        for name in track.segments or [track.name]:
            video = find_video_path(src, name)
            if video is None:
                continue
            try:
                if schema_carries_gimbal(probe(video)):
                    carrying += 1
                    break
            except Mp4TelemetryError:
                continue
    if carrying:
        click.echo(
            f"Note: {carrying} flight{'s' if carrying != 1 else ''} "
            f"{'have' if carrying != 1 else 'has'} no gimbal attitude in the "
            "SRT but the video carries it; add --gimbal-from-video to read "
            "it (opens every video, roughly 15 seconds per gigabyte)",
            err=True,
        )


def _unread_videos_note(names: list[str]) -> str:
    """One stderr note for videos without an .SRT that went unread because
    ExifTool is missing."""
    n = len(names)
    return (
        f"Note: {n} video{'s' if n != 1 else ''} without an .SRT "
        f"{'were' if n != 1 else 'was'} not read because ExifTool is "
        "missing. " + _EXIFTOOL_INSTALL_HINT
    )


@main.command()
@click.argument("directory", type=click.Path(exists=True, file_okay=False))
@click.option(
    "-o",
    "--output",
    type=click.Path(dir_okay=False),
    help="Output file; used as the base name when --format all",
)
@click.option(
    "-f",
    "--format",
    "fmt",
    type=click.Choice(
        ["html", "kml", "geojson", "record", "all"], case_sensitive=False
    ),
    default="html",
    show_default=True,
    help="Map output format. 'record' (also written by 'all') writes a "
    "printable flight record; building it fetches airspace data from "
    "official feeds (FAA / ED-269) and terrain tiles from Mapterhorn. "
    "These fetches — and --airspace's — are the command's only network "
    "access; responses are cached beside the output.",
)
@click.option(
    "--airspace-refresh",
    is_flag=True,
    help="Refetch airspace data past the cache (-f record or --airspace).",
)
@click.option(
    "--airspace",
    is_flag=True,
    help="Overlay official airspace zones (FAA UAS Facility Maps / ED-269) "
    "on the HTML map, flat or --3d — announced, cached network fetches, "
    "exactly like -f record. Zones draw in one neutral style (in 3D, "
    "published ceilings become translucent volumes); the map states "
    "facts and makes no determination.",
)
@click.option("-r", "--recursive", is_flag=True, help="Scan subdirectories too")
@click.option("--title", default=None, help="Map title (default: directory name)")
@click.option(
    "--redact",
    type=click.Choice(["none", "fuzz"], case_sensitive=False),
    default="none",
    show_default=True,
    help="GPS redaction: fuzz coarsens every flight to ~100 m before writing",
)
@click.option(
    "--join-gap",
    type=float,
    default=15.0,
    show_default=True,
    metavar="SECONDS",
    help="Chain size-split recordings (DJI starts a new file at the 4 GB "
    "limit) into one flight when the next file's telemetry starts within "
    "SECONDS and resumes where the previous file ended. 0 disables joining.",
)
@click.option(
    "--tz-offset",
    default="auto",
    show_default=True,
    metavar="OFFSET",
    help="UTC offset of the SRT timestamps, e.g. '+05:30' or '-8'. 'auto' "
    "detects it from each file's mtime; pass it explicitly when the files "
    "were copied through zip/cloud transfers that rewrote the mtimes.",
)
@click.option(
    "--3d",
    "three_d",
    is_flag=True,
    help="Write a 3D terrain map (MapLibre GL, draped tracks) instead of "
    "the flat map. HTML only; defaults to flightmap-3d.html so the 2D "
    "map is never overwritten.",
)
@click.option(
    "--link-originals",
    is_flag=True,
    help="Embed a link to each flight's source video, enabling the 3D map's "
    "video crossfade. Originals still carry exact GPS in their own "
    "metadata even when --redact fuzz coarsens the map.",
)
@click.option(
    "--link-base",
    default=None,
    metavar="PREFIX",
    help="Folder or URL prefix for --link-originals hrefs, for when the "
    "videos do not sit beside the map.",
)
@click.option(
    "--flight-log",
    "flight_logs",
    multiple=True,
    type=click.Path(exists=True, dir_okay=False),
    metavar="CSV",
    help="Flight-log CSV export (Airdata, Flight Reader, ...) whose gimbal "
    "pitch/yaw is merged into the matching flight by timestamp — for "
    "drones whose SRT carries no gimbal data, this upgrades the 3D "
    "map's estimated camera footprints to measurements. Repeat for "
    "several flights. Enable the UTC timestamp and the gimbal "
    "pitch/yaw fields in the decoder's export settings.",
)
@click.option(
    "--gimbal-from-video",
    is_flag=True,
    help="Read gimbal pitch/yaw from each flight's MP4 timed metadata when "
    "the SRT carries none (Air 3S and newer), upgrading the 3D map's "
    "estimated camera footprints to measurements. Needs ExifTool "
    "(dji-embed doctor --install exiftool) and opens every video, "
    "roughly 15 seconds per gigabyte. SRT values are never overwritten.",
)
@_tile_style_option
@_progress_option
@click.option("-v", "--verbose", is_flag=True, help="Verbose output")
@click.option("-q", "--quiet", is_flag=True, help="Suppress info output")
def flightmap(
    directory: str,
    output: str | None,
    fmt: str,
    airspace_refresh: bool,
    airspace: bool,
    recursive: bool,
    title: str | None,
    redact: str,
    join_gap: float,
    tz_offset: str,
    three_d: bool,
    link_originals: bool,
    link_base: str | None,
    flight_logs: tuple[str, ...],
    gimbal_from_video: bool,
    tile_style: str,
    progress_mode: str | None,
    verbose: bool,
    quiet: bool,
) -> None:
    """Map every flight in a folder on one combined map.

    Reads the .SRT and Autel .ass telemetry sidecars (fast) and, for videos
    that have no sidecar, the telemetry track inside the MP4/MOV itself (DJI
    djmd/dbgi on the Air 3S, Mini 5 Pro and others; Parrot Anafi), opened
    only for those files via ExifTool. Each flight is its own coloured track
    with a
    summary popup, as HTML, KML, or GeoJSON. Recordings split at the 4 GB
    file limit are chained back into one flight (see --join-gap).
    """
    progress = make_progress(progress_mode)
    if progress.active:
        quiet = True  # stdout belongs to the JSONL events
    setup_logging(verbose, quiet)
    with _jsonl_terminal(progress, "flightmap"):
        try:
            offset = parse_utc_offset(tz_offset)
        except ValueError as e:
            raise click.BadParameter(str(e), param_hint="--tz-offset")
        if three_d and fmt.lower() != "html":
            raise click.UsageError(
                "--3d renders only HTML; drop --format " + fmt.lower()
            )
        if three_d and tile_style.lower() != DEFAULT_TILE_STYLE:
            progress.warning("--tile-style is ignored with --3d")
            click.echo("Note: --tile-style is ignored with --3d", err=True)
        if link_base is not None and not link_originals:
            raise click.UsageError("--link-base requires --link-originals")
        if link_originals and redact != "none":
            # photomap permits this pair and warns; flightmap matches it rather
            # than diverging on the same flag. The viewer disables the blend.
            click.echo(
                "Note: linked originals still carry exact GPS in their own "
                "metadata; the map's crossfade is disabled under --redact.",
                err=True,
            )
        if link_originals and (
            fmt.lower() == "all" or (fmt.lower() == "html" and not three_d)
        ):
            # The crossfade that --link-originals exists for is 3D-only, but
            # flights_to_geojson (shared with GeoJSON output, where the same
            # arrays are the intended deliverable) has no way to know which
            # HTML it is embedding into -- the flat 2D map gets the same
            # media/cue_s/seg_i arrays with nothing that reads them, dead
            # weight in a template this codebase otherwise guards the size
            # of. photomap warns in the analogous case; match it (#380
            # whole-branch review M2).
            click.echo(
                "Note: --link-originals only benefits the 3D map (--3d); "
                "the flat HTML map embeds the same media data with nothing "
                "that reads it.",
                err=True,
            )
        wants_record = fmt.lower() in ("record", "all")
        if fmt.lower() == "record" and redact.lower() != "none":
            raise click.UsageError(
                "a flight record must not be built from redacted "
                "coordinates; drop --redact or choose another format"
            )
        skip_record_for_redact = fmt.lower() == "all" and redact.lower() != "none"
        if airspace:
            if redact.lower() != "none":
                raise click.UsageError(
                    "airspace features need exact coordinates; drop --redact "
                    "or --airspace"
                )
            if fmt.lower() not in ("html", "all"):
                raise click.UsageError(
                    "--airspace overlays the HTML maps (use -f html or all); "
                    "the flight record already includes airspace"
                )
        if airspace_refresh and not (
            airspace or (wants_record and not skip_record_for_redact)
        ):
            click.echo(
                "Note: --airspace-refresh does nothing without -f record or --airspace",
                err=True,
            )
        src = Path(directory)
        if gimbal_from_video and not exiftool_available():
            raise click.ClickException(
                "--gimbal-from-video needs ExifTool. " + _EXIFTOOL_INSTALL_HINT
            )
        video_reports: list[VideoGimbalReport] = []
        unread_videos: list[str] = []
        try:
            tracks, skipped = scan_flights(
                src,
                recursive=recursive,
                redact=redact.lower(),
                join_gap=join_gap,
                tz_offset=offset,
                on_file=progress.advance if progress.active else None,
                gimbal_from_video=gimbal_from_video,
                on_video_gimbal=video_reports.append,
                on_unread_videos=unread_videos.extend,
            )
        except VideoGimbalUnavailable as e:
            raise click.ClickException(str(e))
        total = len(tracks) + len(skipped)
        if total == 0:
            if unread_videos:
                raise click.ClickException(
                    f"No .SRT telemetry files in {src}; the only videos there "
                    "were not read because ExifTool is missing. "
                    + _EXIFTOOL_INSTALL_HINT
                )
            raise click.ClickException(
                "No .SRT/.ASS telemetry files or telemetry-carrying videos "
                f"found in {src}"
                + ("" if recursive else " (use -r to scan subdirectories)")
            )
        if not tracks:
            raise click.ClickException(
                f"None of the {total} telemetry files in {src} contain GPS telemetry"
            )
        if unread_videos:
            click.echo(_unread_videos_note(unread_videos), err=True)
        for name in skipped:
            progress.warning("No GPS telemetry", item=name)
            if verbose:
                click.echo(f"Skipped (no GPS telemetry): {name}", err=True)
        for log_path in flight_logs:
            try:
                log = parse_flight_log(log_path)
            except FlightLogError as e:
                raise click.ClickException(str(e))
            report, matched = merge_into_flights(tracks, log)
            if report.merged and matched is not None:
                if report.mode == "utc":
                    join = "exact UTC join"
                else:
                    assert report.offset is not None
                    total_min = int(report.offset.total_seconds() // 60)
                    join = (
                        f"derived UTC offset {total_min // 60:+03d}:"
                        f"{abs(total_min) % 60:02d} — enable the UTC "
                        "timestamp in the export for an exact join"
                    )
                if not quiet:
                    click.echo(
                        f"Flight log {log.name}: gimbal attitude for "
                        f"{report.matched} of {len(matched.points)} points "
                        f"on {matched.name} ({join})"
                    )
            else:
                reason = report.reason or "no alignment found"
                progress.warning(
                    f"Flight log {log.name} did not match any flight: {reason}"
                )
                click.echo(
                    f"Note: flight log {log.name} did not match any flight: {reason}",
                    err=True,
                )
        if gimbal_from_video:
            enriched = [r for r in video_reports if r.matched]
            for r in enriched:
                if not quiet:
                    click.echo(
                        f"Gimbal from video: {r.matched} of {r.total} samples "
                        f"on {r.name} ({r.seconds:.1f} s)"
                    )
            if verbose:
                for r in video_reports:
                    if not r.matched:
                        click.echo(
                            f"Gimbal from video skipped for {r.name}: {r.reason}",
                            err=True,
                        )
            if not quiet:
                click.echo(
                    f"Gimbal from video: {len(enriched)} flight"
                    f"{'s' if len(enriched) != 1 else ''} of "
                    f"{len(video_reports)} enriched"
                )
        elif three_d:
            _hint_gimbal_from_video(tracks, src)
        joined = [t for t in tracks if t.segments]
        files_joined = sum(len(t.segments or []) for t in joined)
        if not quiet:
            if skipped:
                click.echo(
                    f"Mapped {len(tracks)} of {total} flights; "
                    f"{len(skipped)} had no GPS telemetry (use -v to list them)"
                )
            else:
                click.echo(
                    f"Mapped {len(tracks)} flight{'s' if len(tracks) != 1 else ''}"
                )
            if joined:
                click.echo(
                    f"Joined {files_joined} files into "
                    f"{len(joined)} flight{'s' if len(joined) != 1 else ''}"
                )
        map_title = title or src.resolve().name
        if fmt.lower() == "all":
            base = Path(output) if output else src / "flightmap.html"
            targets = [
                (f, base.with_suffix(f".{f}")) for f in ("html", "kml", "geojson")
            ]
            if skip_record_for_redact:
                click.echo(
                    "Note: the flight record is skipped under --redact — "
                    "records must carry exact coordinates",
                    err=True,
                )
            else:
                targets.append(("record", base.parent / "flight-record.html"))
        else:
            f = fmt.lower()
            default_name = (
                "flightmap-3d.html"
                if three_d
                else "flight-record.html"
                if f == "record"
                else f"flightmap.{f}"
            )
            out = Path(output) if output else src / default_name
            targets = [(f, out)]
        if link_originals:
            resolve_media(tracks, src, link_base)
        overlay_json = None
        if airspace:
            html_out = next(o for f2, o in targets if f2 == "html")
            # transport is read off the module at call time (fetch_zones's own
            # default binds urlopen at def time, which would dodge monkeypatching
            # — same trap record.build_records documents).
            per_track = [
                airspace_fetch.fetch_zones(
                    t,
                    html_out.parent / "airspace-cache",
                    refresh=airspace_refresh,
                    transport=airspace_fetch.urlopen,
                    announce=lambda m: click.echo(m, err=True),
                )
                for t in tracks
            ]
            overlay_json = zones_to_overlay_json(tracks, per_track)
            for t, d in zip(tracks, per_track):
                if d.gap_reason:
                    click.echo(f"Note: {t.name}: {d.gap_reason}", err=True)
        for f, out in targets:
            try:
                if f == "html":
                    if three_d:
                        write_flights_3d_html(
                            tracks,
                            out,
                            map_title,
                            redact=redact.lower(),
                            airspace_json=overlay_json,
                        )
                    else:
                        write_flights_html(
                            tracks,
                            out,
                            map_title,
                            tile_style=tile_style.lower(),
                            redact=redact.lower(),
                            airspace_json=overlay_json,
                        )
                elif f == "kml":
                    write_flights_kml(tracks, out, map_title)
                elif f == "record":
                    records = build_records(
                        tracks,
                        cache_dir=out.parent / "airspace-cache",
                        # The overlay loop above already refreshed this
                        # same cache in this run — a second refresh pass
                        # would refetch the feed it just wrote (#424).
                        # Terrain tiles have no refresh notion, so nothing
                        # else is suppressed.
                        refresh=airspace_refresh and not airspace,
                        announce=lambda m: click.echo(m, err=True),
                    )
                    write_flight_record(records, out, map_title)
                    for rec in records:
                        if rec.airspace.gap_reason:
                            click.echo(
                                f"Note: {rec.name}: {rec.airspace.gap_reason}",
                                err=True,
                            )
                else:
                    write_flights_geojson(tracks, out, redact=redact.lower())
            except OSError as e:
                raise click.ClickException(f"Could not write {out}: {e}")
        progress.result(
            ok=True,
            outputs=[str(out.resolve()) for _f, out in targets],
            summary={
                "flights": len(tracks),
                "skipped": len(skipped),
                "joined_files": files_joined,
            },
        )


# Verbatim from the #390 spec — the fact, with the deletion claim
# attributed. Do not reword without amending the spec.
_FETCH_CONSENT = (
    "This uploads your entire flight log to Flight Reader to decrypt it.\n"
    "Your exact coordinates — and everything else the log records — leave\n"
    "your computer (they state uploads are deleted immediately after\n"
    "processing)."
)


@main.command(name="fetch-log")
@click.argument(
    "records",
    nargs=-1,
    required=True,
    type=click.Path(exists=True, dir_okay=False),
)
@click.option(
    "--yes",
    is_flag=True,
    help="Skip the upload consent prompt. Required with --progress jsonl, "
    "where nothing can be prompted, so whatever drives the CLI must "
    "obtain consent first (the desktop app does not offer fetch-log).",
)
@_progress_option
@click.option("-v", "--verbose", is_flag=True, help="Verbose output")
@click.option("-q", "--quiet", is_flag=True, help="Suppress info output")
def fetch_log_cmd(
    records: tuple[str, ...],
    yes: bool,
    progress_mode: str | None,
    verbose: bool,
    quiet: bool,
) -> None:
    """Decrypt TXT flight records via the Flight Reader API (opt-in).

    Uploads each record to flightreader.com with YOUR OWN API key
    (FLIGHTREADER_API_KEY) and writes the decoded CSV beside it as
    NAME.flightreader.csv, ready for 'flightmap --flight-log'. A record
    whose CSV already exists is never uploaded again — delete the CSV to
    refetch. See the flight-log how-to for what is transmitted.
    """
    progress = make_progress(progress_mode)
    if progress.active:
        quiet = True
    setup_logging(verbose, quiet)
    with _jsonl_terminal(progress, "fetch-log"):
        paths = [Path(r) for r in records]
        pending: list[Path] = []
        outputs: list[Path] = []
        cached = 0
        for p in paths:
            cached_csv = cache_path(p)
            if cached_csv.exists():
                outputs.append(cached_csv)
                cached += 1
                if not progress.active:
                    click.echo(
                        f"{cached_csv.name} already exists — nothing "
                        "uploaded (delete it to refetch)."
                    )
            else:
                pending.append(p)
        if not pending:
            progress.result(
                ok=True,
                outputs=[str(o.resolve()) for o in outputs],
                summary={"fetched": 0, "cached": cached, "failed": 0},
            )
            return
        if progress.active and not yes:
            raise click.UsageError(
                "--progress jsonl cannot answer the consent prompt; "
                "pass --yes after obtaining consent in your own UI"
            )
        if not yes:
            click.echo(_FETCH_CONSENT)
            if not click.confirm("Proceed?", default=False):
                click.echo("Nothing sent.")
                return
        key = os.environ.get("FLIGHTREADER_API_KEY")
        if not key:
            if progress.active:
                raise click.ClickException(
                    "FLIGHTREADER_API_KEY is not set — the jsonl contract "
                    "has no key prompt; export the variable"
                )
            key = click.prompt("Flight Reader API key", hide_input=True)
        failures = 0
        for p in pending:
            try:
                out = fetch_log(p, key)
            except LogFetchError as e:
                failures += 1
                progress.warning(str(e), item=p.name)
                if not progress.active:
                    click.echo(f"Error: {e}", err=True)
            else:
                outputs.append(out)
                if not progress.active:
                    click.echo(f"Wrote {out.name}")
        if failures:
            raise click.ClickException(f"{failures} of {len(pending)} records failed")
        progress.result(
            ok=True,
            outputs=[str(o.resolve()) for o in outputs],
            summary={
                "fetched": len(pending),
                "cached": cached,
                "failed": failures,
            },
        )


@main.command()
@click.argument("directory", type=click.Path(exists=True, file_okay=False))
@click.option(
    "--page",
    default="photomap.html",
    show_default=True,
    metavar="FILE",
    help="Map file to open, relative to DIRECTORY.",
)
@click.option(
    "--no-browser",
    is_flag=True,
    help="Do not open the browser; just print the URL and serve.",
)
@click.option(
    "--url-only",
    is_flag=True,
    help="Print the bare URL as the first output line — a stable contract "
    "for wrapper apps that parse it.",
)
@click.option(
    "--exit-with-stdin",
    is_flag=True,
    help="Stop serving when stdin closes, tying the server's lifetime to "
    "the app that started it.",
)
@click.option("-v", "--verbose", is_flag=True, help="Log each HTTP request")
@click.option("-q", "--quiet", is_flag=True, help="Suppress info output")
def serve(
    directory: str,
    page: str,
    no_browser: bool,
    url_only: bool,
    exit_with_stdin: bool,
    verbose: bool,
    quiet: bool,
) -> None:
    """Serve a generated map folder at a private local address (this computer only).

    Maps open fine straight from disk except the 360° panorama viewer,
    which browsers block on file:// pages; serving over local HTTP
    (http://127.0.0.1, loopback only) unblocks it. Serves DIRECTORY until
    Ctrl+C. Equivalent to the server behind 'photomap --serve', without
    rebuilding the map first.
    """
    setup_logging(verbose, quiet)
    src = Path(directory)
    if not (src / page).is_file():
        raise click.ClickException(
            f"{page} not found in {src} — run 'dji-embed photomap' or "
            "'dji-embed flightmap' first, or point --page at the map file"
        )
    serve_directory(
        src,
        page,
        quiet=quiet,
        log_requests=verbose,
        open_browser=not no_browser,
        bare_url=url_only,
        stop_on_stdin_eof=exit_with_stdin,
    )


@main.command(name="map")
@click.argument("directory", type=click.Path(exists=True, file_okay=False))
@click.option(
    "-o",
    "--output",
    type=click.Path(dir_okay=False),
    help="Output HTML file (default: map.html inside the folder)",
)
@click.option(
    "--redact",
    type=click.Choice(["none", "fuzz"], case_sensitive=False),
    default="none",
    show_default=True,
    help="GPS redaction: fuzz coarsens every photo and flight to ~100 m "
    "before writing. Original files still carry exact GPS.",
)
@click.option(
    "--serve",
    "serve_map",
    is_flag=True,
    help="After writing the map, serve its folder at a private local address "
    "(http://127.0.0.1, this computer only) and open the browser. "
    "Links each pin to its original photo and enables the 360° viewer, "
    "which browsers block on maps opened straight from disk.",
)
@click.option(
    "--3d",
    "three_d",
    is_flag=True,
    help="Render over 3D terrain (MapLibre + Mapterhorn) instead of the flat "
    "map; writes map-3d.html. Needs WebGL and a network connection for the "
    "terrain tiles. With --serve, flight videos also play inside the 3D "
    "cockpit view.",
)
@_progress_option
@click.option("-v", "--verbose", is_flag=True, help="Verbose output")
@click.option("-q", "--quiet", is_flag=True, help="Suppress info output")
def map_cmd(
    directory: str,
    output: str | None,
    redact: str,
    serve_map: bool,
    three_d: bool,
    progress_mode: str | None,
    verbose: bool,
    quiet: bool,
) -> None:
    """One map of everything in a folder: photos, panoramas, and flights.

    The simple mode (#322): scans DIRECTORY and all its subfolders for
    geotagged photos (JPG/JPEG/DNG/HEIC, read with ExifTool) and flights, from
    .SRT flight logs or from the telemetry inside sidecar-less DJI and Parrot
    videos, and writes one HTML map — clustered photo and 360°
    panorama pins plus a coloured track per flight, each type and flight
    toggleable, with playback built in. Recordings split at the 4 GB
    limit are chained back into single flights. Deliberately few options:
    use photomap or flightmap for control over formats, popups, links,
    or basemaps.

    --3d renders the same map over real terrain, with everything flightmap's
    3D view offers (cockpit view, sculpture, gaze, playback).
    """
    progress = make_progress(progress_mode)
    if progress.active:
        quiet = True  # stdout belongs to the JSONL events
        if serve_map:
            raise click.UsageError(
                "--serve cannot be combined with --progress jsonl (serving "
                "blocks; open the written HTML yourself instead)"
            )
    setup_logging(verbose, quiet)
    src = Path(directory)
    # --serve implies linked originals, exactly like photomap: the links are
    # what the 360° viewer opens, and they resolve because the map's own
    # folder is what gets served.
    link_base = "" if serve_map else None
    with _jsonl_terminal(progress, "map"):
        # A photo-less tree skips ExifTool for photos; the flight scan below
        # still needs it only for videos without an .SRT, and says so when
        # it is missing.
        if folder_has_photos(src):
            try:
                points, photo_skipped = scan_photos(src, recursive=True)
            except PhotomapError as e:
                raise click.ClickException(str(e))
        else:
            points, photo_skipped = [], []
        if redact.lower() == "fuzz":
            points = redact_photo_points(points, "fuzz")
        unread_videos: list[str] = []
        tracks, srt_skipped = scan_flights(
            src,
            recursive=True,
            redact=redact.lower(),
            on_file=progress.advance if progress.active else None,
            on_unread_videos=unread_videos.extend,
        )
        if not points and not tracks:
            found = len(photo_skipped) + len(srt_skipped)
            if found:
                raise click.ClickException(
                    f"Nothing to map in {src}: {found} file"
                    f"{'s' if found != 1 else ''} found, none with GPS data"
                )
            if unread_videos:
                raise click.ClickException(
                    f"Nothing to map in {src}: no photos (JPG/JPEG/DNG/HEIC), no "
                    ".SRT flight logs, and the videos there were not read "
                    "because ExifTool is missing. " + _EXIFTOOL_INSTALL_HINT
                )
            raise click.ClickException(
                f"Nothing to map in {src}: no photos (JPG/JPEG/DNG/HEIC), no .SRT "
                "flight logs and no telemetry-carrying videos found"
            )
        if unread_videos:
            click.echo(_unread_videos_note(unread_videos), err=True)
        for name in photo_skipped:
            progress.warning("No GPS data", item=name)
            if verbose:
                click.echo(f"Skipped (no GPS): {name}", err=True)
        for name in srt_skipped:
            progress.warning("No GPS telemetry", item=name)
            if verbose:
                click.echo(f"Skipped (no GPS telemetry): {name}", err=True)
        # Opening-view thumbnails render automatically when Pillow is present
        # (photomap's opt-in --pano-view-thumbs is this mode's default); a
        # bare install keeps the 2:1 strips — presentation-only degradation,
        # never an error. Imported here, not at module load, for the same
        # reason as photomap's: a base install must keep working.
        if any(p.is_pano and p.pano_yaw is not None for p in points):
            from .geo.panorender import (
                PanorenderUnavailable,
                apply_view_thumbnails,
            )

            try:
                replaced = apply_view_thumbnails(points, src)
            except PanorenderUnavailable:
                replaced = 0
                if not quiet:
                    click.echo(
                        "Note: opening-view thumbnails need Pillow (the "
                        "[terrain] extra); panoramas keep their full-strip "
                        "thumbnails",
                        err=True,
                    )
            if replaced and not quiet:
                click.echo(
                    f"Rendered {replaced} opening-view thumbnail"
                    f"{'s' if replaced != 1 else ''}"
                )
        if serve_map and redact.lower() == "fuzz":
            click.echo(
                "Note: --redact fuzz coarsens the map coordinates, but the "
                "linked original photos still carry exact GPS in their EXIF",
                err=True,
            )
        if not quiet:
            parts = []
            if points:
                more = f" ({len(photo_skipped)} without GPS)" if photo_skipped else ""
                parts.append(
                    f"{len(points)} photo{'s' if len(points) != 1 else ''}{more}"
                )
            if tracks:
                more = f" ({len(srt_skipped)} without telemetry)" if srt_skipped else ""
                parts.append(
                    f"{len(tracks)} flight{'s' if len(tracks) != 1 else ''}{more}"
                )
            click.echo("Mapped " + " and ".join(parts))
        out = (
            Path(output) if output else src / ("map-3d.html" if three_d else "map.html")
        )
        if serve_map and out.resolve().parent != src.resolve():
            click.echo(
                "Note: --serve serves the map's own folder; with -o outside "
                "the scanned folder, photo links and the 360° viewer may "
                "not resolve",
                err=True,
            )
        # --serve is the map's only "link originals" switch: the served
        # folder is where the videos live, so the crossfade can find them
        # (#514). Unserved pages get no video links.
        if three_d and serve_map:
            resolve_media(tracks, src, "")
        writer = write_mixed_3d_html if three_d else write_mixed_html
        try:
            writer(
                points,
                tracks,
                out,
                src.resolve().name,
                link_base=link_base,
                redact=redact.lower(),
            )
        except OSError as e:
            raise click.ClickException(f"Could not write {out}: {e}")
        progress.result(
            ok=True,
            outputs=[str(out.resolve())],
            summary={
                "photos": len(points),
                "flights": len(tracks),
                "skipped": len(photo_skipped) + len(srt_skipped),
            },
        )
    if serve_map:
        serve_directory(out.parent, out.name, quiet=quiet, log_requests=verbose)


@main.command()
@click.argument("directory", type=click.Path(exists=True, file_okay=False))
@click.option(
    "-r", "--recursive", is_flag=True, help="Include panoramas in subfolders."
)
@click.option(
    "--port",
    type=int,
    default=0,
    show_default="random",
    help="Local port to serve the editor on.",
)
@click.option(
    "--no-browser",
    is_flag=True,
    help="Do not open the browser; just print the URL and serve.",
)
@click.option(
    "--url-only",
    is_flag=True,
    help="Print the bare URL as the first output line — a stable contract "
    "for wrapper apps that parse it.",
)
@click.option(
    "--exit-with-stdin",
    is_flag=True,
    help="Stop serving when stdin closes, tying the server's lifetime to "
    "the app that started it.",
)
@click.option(
    "--max-width",
    type=click.IntRange(min=0),
    default=DEFAULT_MAX_SERVE_WIDTH,
    show_default=True,
    metavar="PIXELS",
    help="Show panoramas wider than this downscaled to it (0 serves every "
    "file at full size; values below 512 are raised to 512). Older "
    "graphics hardware fails to display very large panoramas; the "
    "files themselves are never modified.",
)
@click.option(
    "--no-backup",
    is_flag=True,
    help="Write views straight into the files instead of keeping a "
    "<name>_original copy beside each edited panorama. The tags are "
    "re-editable and never touch the image data, but without backups "
    "a save that goes wrong cannot be undone.",
)
@click.option(
    "--clean-backups",
    "clean",
    is_flag=True,
    help="Delete the <name>_original copies left by earlier edits — only "
    "where the edited file still exists beside them — then exit "
    "without opening the editor. Honours -r/--recursive.",
)
def panoedit(
    directory: str,
    recursive: bool,
    port: int,
    no_browser: bool,
    url_only: bool,
    exit_with_stdin: bool,
    max_width: int,
    no_backup: bool,
    clean: bool,
) -> None:
    """Edit the opening view of 360° panoramas in DIRECTORY (#440).

    Opens a local editor (http://127.0.0.1, loopback only): drag and zoom
    each panorama to the view it should open with, then Save writes the
    GPano initial-view tags (InitialViewHeadingDegrees / Pitch /
    InitialHorizontalFOVDegrees) into the file via ExifTool and advances
    to the next one. Each original is kept beside the file as
    ``<name>_original`` unless --no-backup is given; --clean-backups
    deletes the copies once the edits are confirmed (#492). The photomap
    360° viewer and Google Photos both honor the saved view. Map output
    never references the ``_original`` files, so they never need
    uploading anywhere.

    Panoramas wider than --max-width are shown downscaled (#471): very
    large equirects fail to render on older graphics hardware, and the
    saved view is resolution-independent, so the smaller copy costs
    nothing but detail on screen.
    """
    # Every other command configures logging; without it panoedit's own
    # INFO lines — including how long each save took, which the page tells
    # the user to come here for — went nowhere (#475).
    setup_logging(verbose=False, quiet=False)
    if clean:
        deleted, freed = clean_backups(Path(directory), recursive=recursive)
        if deleted:
            click.echo(
                f"Removed {len(deleted)} backup "
                f"cop{'ies' if len(deleted) != 1 else 'y'} "
                f"({freed / 1_000_000:.1f} MB freed)."
            )
        else:
            click.echo("No backup copies to remove.")
        return
    # The GUI redirects this command's stderr to a pipe it may never read.
    # A full pipe turns the next log write into a kernel-level block — one
    # of those sat inside the save lock and froze every later save (#490).
    # Queue the handler I/O so a request thread can never block on stderr.
    make_logging_nonblocking()
    try:
        run_editor(
            Path(directory),
            recursive=recursive,
            port=port,
            open_browser=not no_browser,
            bare_url=url_only,
            stop_on_stdin_eof=exit_with_stdin,
            max_width=max_width,
            backup=not no_backup,
        )
    except PanoEditError as exc:
        raise click.ClickException(str(exc)) from exc


@main.command(hidden=True)
@click.argument(
    "paths",
    nargs=-1,
    required=True,
    type=click.Path(exists=True),
)
@click.pass_context
def dragdrop(ctx: click.Context, paths: tuple[str, ...]) -> None:
    """Map folders dropped onto the EXE and open the results in the browser.

    This runs when dji-embed is invoked with bare path arguments (the shape
    Windows Explorer produces for drag-and-drop): flightmap over each
    folder's .SRT logs and, when the folder holds stills, photomap too —
    both recursive — then every written HTML map opens in the default
    browser. Files in the selection are skipped with a note.
    """
    setup_logging(verbose=False, quiet=False)
    unmapped: list[str] = []
    for target in paths:
        src = Path(target)
        if not src.is_dir():
            click.echo(
                f"Skipping {src.name}: drag folders to map, not single files",
                err=True,
            )
            continue
        maps: list[Path] = []
        flight_out = src / "flightmap.html"
        try:
            ctx.invoke(
                flightmap,
                directory=target,
                recursive=True,
                output=str(flight_out),
            )
            maps.append(flight_out)
        except click.ClickException as e:
            click.echo(f"No flight map for {src}: {e.message}", err=True)
        if folder_has_photos(src):
            photo_out = src / "photomap.html"
            try:
                ctx.invoke(
                    photomap,
                    directory=target,
                    recursive=True,
                    output=str(photo_out),
                )
                maps.append(photo_out)
            except click.ClickException as e:
                click.echo(f"No photo map for {src}: {e.message}", err=True)
        for out in maps:
            webbrowser.open(out.resolve().as_uri())
        if not maps:
            unmapped.append(str(src))
    if unmapped:
        click.echo(
            "Nothing to map: no DJI .SRT flight logs or geotagged photos "
            f"found in {', '.join(unmapped)}",
            err=True,
        )
        sys.exit(ExitCode.GENERAL_ERROR)


def _doctor_summary() -> dict:
    """Structured equivalent of run_doctor's report for --progress jsonl."""
    from .utils import exiftool as exiftool_utils
    from .utils import ffmpeg as ffmpeg_utils
    from .utils.system_info import get_system_summary

    deps_ok, missing = check_dependencies()
    tools: dict = {
        "ffmpeg": {"present": "ffmpeg" not in missing},
        "exiftool": {"present": "exiftool" not in missing},
    }
    if tools["ffmpeg"]["present"]:
        version = ffmpeg_utils.ffmpeg_version()
        if version:
            tools["ffmpeg"].update(version=version, path=ffmpeg_utils.ffmpeg_exe())
    if tools["exiftool"]["present"]:
        version = exiftool_utils.exiftool_version()
        if version:
            tools["exiftool"].update(
                version=version,
                source=exiftool_utils.exiftool_source(),
                path=str(exiftool_utils.exiftool_exe()),
                decode=exiftool_utils.describe_decode_capability(version),
            )
    return {"ok": deps_ok, "tools": tools, "system": get_system_summary()}


@main.command()
@click.option("-v", "--verbose", is_flag=True, help="Verbose output")
@click.option("-q", "--quiet", is_flag=True, help="Suppress info output")
@click.option(
    "--install",
    "install_tool",
    type=click.Choice(["exiftool"]),
    help="Download a pinned, checksum-verified copy of the tool into the "
    "per-user tools directory (no admin rights needed), then run the checks.",
)
@click.option(
    "--force",
    is_flag=True,
    help="With --install: reinstall even when already provisioned.",
)
@click.option(
    "--online/--offline",
    "online",
    default=None,
    help="Enable/disable the online update check (PyPI + ExifTool pin) for "
    "this run and remember the choice. Default: remembered choice, asked "
    "once on interactive terminals. DJIEMBED_NO_UPDATE_CHECK=1 hard-disables.",
)
@_progress_option
@click.pass_context
def doctor(
    ctx: click.Context,
    verbose: bool,
    quiet: bool,
    install_tool: str | None,
    force: bool,
    online: bool | None,
    progress_mode: str | None,
) -> None:
    """Show system information and verify dependencies."""
    log_json = ctx.obj.get("log_json", False)
    progress = make_progress(progress_mode)
    if progress.active:
        quiet = True  # stdout belongs to the JSONL events
    setup_logging(verbose, quiet, log_json)

    if progress.active:
        # Machine consumers get a structured report. The online update
        # check never runs here as a side effect and nobody is prompted:
        # only the explicit --online flag goes online (the flag is the
        # consent, #319), and the remembered choice is reported so a GUI
        # can ask doctor's one-time question itself.
        from .utils import update_check

        with _jsonl_terminal(progress, "doctor"):
            if install_tool == "exiftool":
                exe = provision_exiftool(force=force)
                click.echo(f"ExifTool {EXIFTOOL_VERSION} installed: {exe}", err=True)
            summary = _doctor_summary()
            summary["update_check"] = update_check.machine_report(online)
            for tool, info in summary["tools"].items():
                if not info["present"]:
                    progress.warning("Not found", item=tool)
            progress.result(ok=summary["ok"], outputs=[], summary=summary)
        sys.exit(ExitCode.SUCCESS)

    try:
        if install_tool == "exiftool":
            exe = provision_exiftool(force=force)
            click.echo(f"ExifTool {EXIFTOOL_VERSION} installed: {exe}")
        run_doctor(online=online)
        if log_json:
            click.echo(json.dumps({"status": "success"}))
        sys.exit(ExitCode.SUCCESS)
    except Exception as e:  # noqa: BLE001  # CLI boundary: any failure becomes a message and an exit code
        error_msg = f"Doctor check failed: {e}"
        if log_json:
            click.echo(json.dumps({"error": "doctor_failed", "message": error_msg}))
        else:
            click.echo(f"Error: {error_msg}", err=True)
        sys.exit(ExitCode.GENERAL_ERROR)


# New validate command for M3 milestone
@main.command()
@click.argument("directory", type=click.Path(exists=True, file_okay=False))
@click.option(
    "--drift-threshold",
    type=float,
    default=1.0,
    help="Drift threshold in seconds for warnings",
)
@click.option(
    "--format",
    type=click.Choice(["text", "json"], case_sensitive=False),
    default="text",
    help="Output format for drift report",
)
@_progress_option
@click.option("-v", "--verbose", is_flag=True, help="Verbose output")
@click.option("-q", "--quiet", is_flag=True, help="Suppress info output")
@click.pass_context
def validate(
    ctx: click.Context,
    directory: str,
    drift_threshold: float,
    format: str,
    progress_mode: str | None,
    verbose: bool,
    quiet: bool,
) -> None:
    """Validate SRT/MP4/MOV pairs and generate drift analysis report."""
    if progress_mode and format.lower() == "json":
        raise click.UsageError(
            "--format json cannot be combined with --progress jsonl (the "
            "result event's summary already carries the full report)"
        )
    progress = make_progress(progress_mode)
    if progress.active:
        quiet = True  # stdout belongs to the JSONL events
    log_json = ctx.obj.get("log_json", False)
    setup_logging(verbose, quiet, log_json)

    if progress.active:
        with _jsonl_terminal(progress, "validate"):
            from .core.validator import validate_directory

            validation_result = validate_directory(
                Path(directory), drift_threshold=drift_threshold
            )
            # Findings are a report, not a command failure: one warning per
            # issue, full report in the summary, exit 0 (text mode keeps
            # ExitCode.VALIDATION_ERROR for scripts).
            for issue in validation_result.get("issues", []):
                progress.warning(issue)
            progress.result(ok=True, outputs=[], summary=validation_result)
        return

    try:
        from .core.validator import validate_directory

        validation_result = validate_directory(
            Path(directory), drift_threshold=drift_threshold
        )

        if format == "json" or log_json:
            click.echo(json.dumps(validation_result))
        else:
            # Text format output
            click.echo(f"Validation Report for: {directory}")
            click.echo(f"Files processed: {validation_result.get('total_files', 0)}")
            click.echo(f"Valid pairs: {validation_result.get('valid_pairs', 0)}")
            click.echo(f"Issues found: {len(validation_result.get('issues', []))}")

            # ASCII marker: legacy Windows consoles (cp1252/cp437) cannot
            # encode emoji, and the resulting UnicodeEncodeError would be
            # swallowed below and rebranded "Validation failed" (#477).
            for issue in validation_result.get("issues", []):
                click.echo(f"  [!] {issue}")

        # Exit with appropriate code
        if validation_result.get("issues"):
            sys.exit(ExitCode.VALIDATION_ERROR)
        else:
            sys.exit(ExitCode.SUCCESS)

    except Exception as e:  # noqa: BLE001  # CLI boundary: any failure becomes a message and an exit code
        error_msg = f"Validation failed: {e}"
        if log_json:
            click.echo(json.dumps({"error": "validation_failed", "message": error_msg}))
        else:
            click.echo(f"Error: {error_msg}", err=True)
        sys.exit(ExitCode.GENERAL_ERROR)


@main.command(name="verify-sun")
@click.argument("srt", type=click.Path(exists=True, dir_okay=False))
@click.option(
    "--tz-offset",
    default="auto",
    show_default=True,
    metavar="OFFSET",
    help="UTC offset for the SRT timestamps, e.g. '+05:30' or '-8'. "
    "'auto' detects it from the SRT file mtime.",
)
@click.option(
    "--format",
    "fmt",
    type=click.Choice(["text", "json"], case_sensitive=False),
    default="text",
    show_default=True,
    help="Output format",
)
@_progress_option
@click.option("-v", "--verbose", is_flag=True, help="Verbose output")
@click.option("-q", "--quiet", is_flag=True, help="Suppress info output")
@click.pass_context
def verify_sun(
    ctx: click.Context,
    srt: str,
    tz_offset: str,
    fmt: str,
    progress_mode: str | None,
    verbose: bool,
    quiet: bool,
) -> None:
    """Summarise the sun's position over a clip for shadow cross-checking.

    Computes solar azimuth/elevation for each GPS point so analysts can compare
    shadow direction/length in the footage against the astronomical sun.
    """
    if progress_mode and fmt.lower() == "json":
        raise click.UsageError(
            "--format json cannot be combined with --progress jsonl (the "
            "result event's summary already carries the full report)"
        )
    progress = make_progress(progress_mode)
    if progress.active:
        quiet = True  # stdout belongs to the JSONL events
    log_json = ctx.obj.get("log_json", False)
    setup_logging(verbose, quiet, log_json)

    if progress.active:
        with _jsonl_terminal(progress, "verify-sun"):
            try:
                offset = parse_utc_offset(tz_offset)
            except ValueError as e:
                raise click.BadParameter(str(e), param_hint="--tz-offset")
            sun_summary = summarize_sun(Path(srt), tz_offset=offset)
            # Flags (night, very_low_sun, sun_not_computable) are findings
            # about the footage, not command failures: warn and stay ok.
            for flag in sun_summary["flags"]:
                progress.warning(flag)
            progress.result(ok=True, outputs=[], summary=sun_summary)
        return

    try:
        offset = parse_utc_offset(tz_offset)
    except ValueError as e:
        raise click.BadParameter(str(e), param_hint="--tz-offset")

    try:
        summary = summarize_sun(Path(srt), tz_offset=offset)
    except Exception as e:  # noqa: BLE001  # CLI boundary: any failure becomes a message and an exit code
        msg = f"verify-sun failed: {e}"
        if log_json:
            click.echo(json.dumps({"error": "verify_sun_failed", "message": msg}))
        else:
            click.echo(f"Error: {msg}", err=True)
        sys.exit(ExitCode.GENERAL_ERROR)

    if fmt == "json" or log_json:
        click.echo(json.dumps(summary))
    else:
        click.echo(f"Sun verification for: {summary['file']}")
        click.echo(
            f"GPS points: {summary['points']}  "
            f"(sun computed: {summary['sun_computed']})"
        )
        if summary["sun_computed"]:
            click.echo(f"UTC span: {summary['utc_start']} -> {summary['utc_end']}")
            click.echo(
                f"Sun elevation: {summary['elevation_min']} -> "
                f"{summary['elevation_max']} deg (min/max)"
            )
            click.echo(
                f"Sun azimuth: {summary['azimuth_start']} -> "
                f"{summary['azimuth_end']} deg (start/end)"
            )
        for flag in summary["flags"]:
            click.echo(f"  WARNING: {flag}")

    sys.exit(ExitCode.SUCCESS)


if __name__ == "__main__":  # pragma: no cover
    main()
