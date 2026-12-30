# External Tool Versions

`dji-embed` relies on two external programs: FFmpeg writes the video files,
and ExifTool reads photo metadata and the telemetry stored inside videos.
This page lists the versions the project ships and the oldest ones it can use.

## Which version do I need?

| Tool | Shipped version | Oldest version |
|------|-----------------|----------------|
| FFmpeg | 9.0.2 | 4.4 for embedding; a current release for HEIC previews (9.0 is tested) |
| ExifTool | 13.69 | 11.00 for `.SRT` work; 13.05 for telemetry inside MP4 files, and newer for some drones (see below) |

The oldest versions are not retested for each release. If something goes wrong
with an old tool, update it first.

The Windows installer bundles the shipped versions. The one-line Windows
install downloads the same ones and checks them against pinned SHA-256 values.
On macOS and Linux, FFmpeg comes from your package manager.

To see what you have:

```bash
dji-embed --version    # versions of dji-embed, FFmpeg and ExifTool
dji-embed doctor       # full check, including which drones your ExifTool can read
```

## FFmpeg

**Shipped version: 9.0.2** (the "essentials" build from gyan.dev)

- **Windows**: bundled with the installer, or download it from
  <https://www.gyan.dev/ffmpeg/builds/>
- **macOS**: `brew install ffmpeg`
- **Linux**: `apt install ffmpeg` or equivalent

You don't need to match the shipped version for embedding: it copies the video
and audio streams without re-encoding them. Previews of HEIC photos are the
exception. Old FFmpeg releases can't put the tiles of an iPhone photo together,
so the map shows the pin without a picture.

## ExifTool

**Shipped version: 13.69**

- **Any OS (recommended)**: `dji-embed doctor --install exiftool` downloads the
  shipped version, checks it against a pinned SHA-256 value and installs it for
  your user only
- **Windows**: bundled with the installer, or see
  <https://exiftool.org/install.html#Windows>
- **macOS**: `brew install exiftool`
- **Linux**: `apt install libimage-exiftool-perl` or equivalent, which is often
  too old for the drones below

Drones that store telemetry inside the video need a recent ExifTool:

| Drone | Oldest ExifTool |
|-------|-----------------|
| Neo | 13.35 |
| Air 3S | 13.39 |
| Mini 5 Pro | 13.52 |
| Mavic 4 Pro | 13.59 |
| Neo 2 | 13.60 |
| Lito X1, Mavic 3 Cine (untested) | 13.60 |

Ubuntu 24.04 packages ExifTool 12.76. It recognises the telemetry in DJI
videos but reads **no GPS** from it, so run
`dji-embed doctor --install exiftool` there.

## Docker

The `Dockerfile` installs FFmpeg and ExifTool from the base image's Debian
packages and pins neither. Check what an image contains with:

```bash
docker run --rm <your-image> --version
```

## Compatibility

| dji-embed | FFmpeg | ExifTool | Status |
|-----------|--------|----------|--------|
| 2.23.0    | 9.0.2  | 13.69    | Shipped and recommended |
| 2.23.0    | 4.4 or newer | 13.05 or newer | Supported, with the per-drone limits above |
| 2.23.0    | 4.4 or newer | 11.00 to 13.04 | `.SRT` work only |

## What `--version` prints

With the shipped tools on Windows, the output looks like this:

```
dji-embed 2.23.0
ffmpeg 9.0.2-essentials_build-www.gyan.dev
exiftool 13.69
```

A tool that shows as "not available" isn't installed or isn't on your `PATH`.
See [Troubleshooting](troubleshooting.md).

## For maintainers: where the pins live

This page repeats the pins, so change it whenever you change one of them.

- **FFmpeg**: `FFMPEG_VERSION` in `.github/workflows/release-installer.yml` and
  `$FFmpegVersion` in `tools/bootstrap.ps1`, each with its SHA-256 value
- **ExifTool**: `EXIFTOOL_VERSION` in
  `src/dji_metadata_embedder/utils/provision.py` and the same version in
  `tools/bootstrap.ps1`, each with its SHA-256 values. Once a new pin is on
  `master`, the "Mirror ExifTool" workflow copies the files to a pre-release
  named `exiftool-X.Y`. Released versions of `dji-embed` download from there, so
  never delete one of those pre-releases
- **Per-drone ExifTool versions**: `EXIFTOOL_FLOORS` in
  `src/dji_metadata_embedder/utils/exiftool.py`
