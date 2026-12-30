# Troubleshooting

Comprehensive solutions to issues encountered when running `dji-embed`, organized by category.

---

## 🚀 Quick Diagnostics

**Start here if you're having issues:**

```bash
# Run system diagnostics
dji-embed doctor

# Check your files  
dji-embed check /path/to/your/files

# Validate video/subtitle sync
dji-embed validate /path/to/your/files
```

---

## 📦 Installation Issues

### "ffmpeg is not recognized"

The program requires FFmpeg to be installed and available on your `PATH`.

**Verify Installation:**
```bash
ffmpeg -version  # Single dash - correct
ffmpeg --version # Double dash - will show error
```

**Solutions by Platform:**

**Windows:**
```powershell
# Use the bootstrap installer (recommended)
iwr -useb https://raw.githubusercontent.com/CallMarcus/dji-drone-metadata-embedder/master/tools/bootstrap.ps1 | iex

# Or manual install from gyan.dev
# Download from https://www.gyan.dev/ffmpeg/builds/
# Add the 'bin' folder to your PATH
```

**macOS:**
```bash
# Using Homebrew
brew install ffmpeg

# Using MacPorts  
sudo port install ffmpeg
```

**Linux:**
```bash
# Ubuntu/Debian
sudo apt update && sudo apt install ffmpeg

# RHEL/CentOS/Fedora
sudo dnf install ffmpeg
```

### "exiftool is not recognized"

ExifTool is optional but needed for the `--exiftool` flag.

**Windows:**
```powershell
# Bootstrap installer includes ExifTool
iwr -useb https://raw.githubusercontent.com/CallMarcus/dji-drone-metadata-embedder/master/tools/bootstrap.ps1 | iex
```

**Manual Install:**
- Download from [exiftool.org](https://exiftool.org/)
- Rename executable to `exiftool.exe` 
- Add to your `PATH`

### "Could not download ExifTool from any mirror"

Version 2.22.1 and older download ExifTool from SourceForge, which removes older
ExifTool versions. Once theirs is gone, `dji-embed doctor --install exiftool`
and the app's **Install ExifTool** button stop working in those versions. Later
versions use a copy that this project keeps.

**Fix:** update `dji-embed` or the desktop app, or install ExifTool yourself: see
[External tool versions](external-tool-versions.md#exiftool). An ExifTool that is
already installed keeps working.

### "Could not find ...exiftool_files/perl5*.dll"

The `exiftool_files` directory wasn't copied alongside `exiftool.exe`.

**Fix:**
```bash
# Delete incomplete installation
rm -rf ~/AppData/Local/dji-embed/bin  # Windows
rm -rf ~/.local/bin/dji-embed         # Linux/macOS

# Re-run bootstrap installer
iwr -useb https://raw.githubusercontent.com/CallMarcus/dji-drone-metadata-embedder/master/tools/bootstrap.ps1 | iex
```

### "Telemetry stream present but no GPS decoded" / ExifTool too old

Your ExifTool predates the decoder for that model (e.g. Ubuntu 24.04 ships
12.76; Air 3S needs ≥ 13.39, Mini 5 Pro ≥ 13.52, Neo 2 ≥ 13.60). Fix:

    dji-embed doctor --install exiftool

This downloads the pinned, checksum-verified release into a per-user tools
directory and `dji-embed` uses it automatically. `dji-embed doctor` shows the
resolved version and a `timed-metadata decode:` verdict. Use `--force` to
reinstall; `DJIEMBED_EXIFTOOL_PATH` overrides everything.

### "python was not found"

**Windows:**
```cmd
# Use 'py' instead of 'python'
py -m pip install dji-drone-metadata-embedder
dji-embed --help

# Or install Python from python.org
```

### "Command not found: dji-embed"

The package installed, but its scripts folder isn't on your `PATH`. Either
reinstall into your user directory or let `pipx` manage it:

```bash
python -m pip install --user dji-drone-metadata-embedder
# or
pipx install dji-drone-metadata-embedder
```

### I updated, but `dji-embed --version` still shows the old version

Almost always two different Pythons on the same machine (python.org,
Microsoft Store, winget, Homebrew...): the `dji-embed` on your PATH belongs
to one interpreter, while plain `pip` belongs to another. `pip install
dji-drone-metadata-embedder` then reports "requirement already satisfied"
in the wrong environment — and without `--upgrade` it never updates anyway.

**Shortcut:** `dji-embed doctor --online` checks PyPI for the latest release
and prints the exact upgrade command for the interpreter that owns *your*
`dji-embed` (the literal `python.exe -m pip ...` path, `pipx upgrade`, or
the winget/EXE route) — no PATH archaeology needed. The check is opt-in and
only ever runs from `doctor`; see the
[command reference](cli-reference.md#dji-embed-doctor-system-diagnostics)
for details and the `DJIEMBED_NO_UPDATE_CHECK=1` opt-out.

**Diagnose** — find which interpreter owns the `dji-embed` that runs:

```powershell
# Windows (PowerShell)
Get-Command dji-embed | Format-List Source
# e.g. C:\...\Python313\Scripts\dji-embed.exe
#      → owned by C:\...\Python313\python.exe
```

```bash
# macOS/Linux
command -v dji-embed
# e.g. ~/.local/bin/dji-embed — its first line names the owning python
head -1 "$(command -v dji-embed)"
```

**Fix** — upgrade with that interpreter, not with bare `pip`:

```powershell
# Windows: use the python.exe next to the Scripts folder found above
& "C:\...\Python313\python.exe" -m pip install --upgrade dji-drone-metadata-embedder
dji-embed --version
```

```bash
# macOS/Linux
/path/to/that/python -m pip install --upgrade dji-drone-metadata-embedder

# pipx installs avoid this whole problem — one isolated env per app:
pipx upgrade dji-drone-metadata-embedder
```

The standalone Windows EXE and winget installs are separate from pip:
update those by downloading the new EXE from the GitHub release, or with
`winget upgrade CallMarcus.DJIMetadataEmbedder`.

### Permission Errors

**Solutions:**
```bash
# Use different output directory
dji-embed embed /drone/footage -o ~/Desktop/processed

# Run with elevated privileges (Windows)
# Right-click PowerShell → "Run as Administrator"

# Fix permissions (Linux/macOS)
sudo chmod -R 755 /path/to/output/directory
```

### My antivirus blocked the EXE

Some security tools may flag downloaded executables. Releases from
v1.23.0 onwards are Authenticode code-signed (publisher: "Open Source
Developer, Marcus Westermark" — check the file's **Properties → Digital
Signatures** tab), which reduces these warnings over time as the
certificate accrues reputation. Verify the download source and allow
the file if you trust it, or contact your administrator. Releases
before v1.23.0 are unsigned.

---

## 🎥 File Format Issues

### No MP4/SRT Pairs Found

**Check File Naming:**
```bash
# Correct naming patterns:
DJI_0001.MP4 + DJI_0001.SRT
DJI_0001.mp4 + DJI_0001.srt  
DJI_20240301_142355_001.MP4 + DJI_20240301_142355_001.SRT

# Verify your files
ls /drone/footage/
dji-embed check /drone/footage/
```

**Common Naming Issues:**
- Missing leading zeros: `DJI_1.MP4` → `DJI_0001.MP4`
- Case mismatch: `DJI_0001.mp4` + `DJI_0001.SRT` ✅ (works)
- Wrong extensions: `.mov`, `.mkv` → Convert to `.mp4`
- Spaces in names: `DJI 0001.MP4` → `DJI_0001.MP4`

### Avata 360 `.OSV` / `.LRF` Files

DJI Avata 360 footage is delivered as `.OSV` (the 360 video) plus a matching
`.LRF` low-res proxy instead of `.MP4`. Both are MP4-family containers, so the
embedder discovers and processes them like any `.mp4`, pairing each with the
shared `DJI_..._D.SRT`.

- Both the `.OSV` and the `.LRF` are processed, producing
  `..._metadata.OSV` and `..._metadata.LRF`. If you only want the full-quality
  360 output, keep the `_metadata.OSV` file and discard the `.LRF` outputs.
- The 360 projection metadata inside the `.OSV` is preserved by the stream-copy
  mux but is not parsed by this tool; only the SRT telemetry is read.

### Timeline clips show as offline in Resolve

The `.fcpxml` from `dji-embed timeline` points at your clips by their full
path. If you moved or renamed the folder, or built the timeline inside WSL
(paths start with `/mnt/c/`) and opened it in Windows Resolve, relink the
media in Resolve or rebuild the timeline from where the clips now live,
from Windows.

### No reveal, tilt or pan markers on a clip

These need gimbal angles. Mini 5 Pro, Neo and Avata 2 don't record them,
Neo 2 video telemetry decodes without them, and `--no-video-gimbal`
skips reading them from Air 3S and later videos. The command's warnings
name each clip this affects.

### "exists and was not written by dji-embed"

`dji-embed timeline` won't replace an `.fcpxml` it didn't write, because
it may be a timeline you exported from your editor. Choose another output
name with `-o`.

### Codec Compatibility Issues

**Problem:** "Unsupported video codec" or encoding failures

**Check Video Codec:**
```bash
ffprobe -v quiet -show_streams /path/to/video.mp4

# Look for:
# codec_name=h264    # ✅ Supported
# codec_name=h265    # ⚠️ May have issues  
# codec_name=prores  # ❌ Unsupported for embedding
```

**Solutions:**
```bash
# Convert to H.264 if needed
ffmpeg -i input.mp4 -c:v libx264 -c:a aac -crf 18 output.mp4

# Then process with dji-embed
dji-embed embed /path/to/converted/
```

**Supported Codecs:**
- ✅ **H.264/AVC**: Primary support, all features
- ⚠️ **H.265/HEVC**: Basic support, may have embedding issues
- ❌ **ProRes/DNxHD**: Not supported for metadata embedding
- ❌ **VP9/AV1**: Not supported

### DJI Data Streams (`djmd` / `dbgi`)

Newer DJI models (Air 3S, Neo, etc.) embed proprietary timed-metadata streams
— `djmd` (gyro/IMU/orientation) and `dbgi` (debug info) — inside the source
MP4. FFmpeg can't write these streams to MP4 or MKV, so `embed` **leaves them
out** of its copy whichever `--container` you pick. The video, audio, and
telemetry subtitle are unaffected.

**Keep the original file** if you want the raw data: it is the only place that
has it. `embed` warns per affected file, and `check` reports the streams'
presence as `embedded_telemetry`. With `--overwrite` the original *is* the
output, so the raw data is lost for good; prefer the default separate-output
mode for these models.

Earlier versions recommended `--container mkv` for keeping these streams, but
FFmpeg refuses to put them in an MKV, so no file was written. MKV output now
has the same video, audio and telemetry as MP4.

---

## 📊 DJI Model-Specific Issues

### Mini 3/4 Pro Issues

**Format:** `[latitude: 59.123456] [longitude: 18.123456]`

**Common Problems:**
```bash
# Missing GPS data in newer firmware
# Check SRT content:
head -20 DJI_0001.SRT

# Should contain GPS coordinates, not just camera settings
```

**Solutions:**
- Enable "Subtitle" in DJI Fly app settings
- Update to latest DJI Fly app version
- Check that GPS was acquired before takeoff

### Air 3 Issues  

**Format:** HTML-style with extended data

**Common Problems:**
- HTML tags interfering with parsing
- Extended telemetry causing slow processing

**Solutions:**
```bash
# Use lenient parsing mode (default in v1.1.0+)
dji-embed embed /footage --verbose

# Check format detection
dji-embed validate /footage --format json
```

### Avata 2 Issues

**Format:** `GPS(lat,lon,alt)` with BAROMETER data

**Common Problems:**
- Legacy format not recognized
- Mixed GPS and barometer altitude readings

**Solutions:**
```bash
# Verify format detection
dji-embed check DJI_0001.SRT

# Should show: "✅ Legacy GPS format detected"
```

### Mavic 3 Enterprise Issues

**Format:** Extended format with RTK data

**Common Problems:**
- RTK precision causing coordinate overflow
- Professional features not recognized

**Solutions:**
```bash
# Use professional workflow
dji-embed embed /footage --exiftool --dat-auto

# Check for extended features
dji-embed validate /footage --drift-threshold 0.1
```

---

## ⏰ Timing & Synchronization Issues

### VFR (Variable Frame Rate) Drift

**Problem:** Video and subtitle timing gets progressively out of sync

**Symptoms:**
```bash
# Run validation to detect drift
dji-embed validate /footage

# Look for warnings like:
# "Duration mismatch: SRT=180.5s, MP4=181.2s (diff=0.7s)"
# "Inconsistent frame intervals detected"
```

**Causes:**
- DJI drones record VFR video (variable frame rate)
- SRT assumes constant 30fps
- Long flights accumulate timing drift

**Solutions:**
```bash
# Check video frame rate pattern
ffprobe -v quiet -show_streams video.mp4 | grep -E "(r_frame_rate|avg_frame_rate)"

# There is no built-in timing offset. For severe drift, normalise the
# frame rate with ffmpeg first, then re-run the embed:
ffmpeg -i input.mp4 -r 30 -c:v libx264 -crf 18 output.mp4
```

### Frame Rate Mismatches

**Common Frame Rates:**
- ✅ **30fps**: Standard, best compatibility
- ⚠️ **24fps**: Cinema mode, may cause drift
- ⚠️ **60fps**: High frame rate, subtitle timing issues
- ❌ **Variable**: Causes progressive drift

**Fix Frame Rate Issues:**
```bash
# Check current frame rate
ffprobe -v quiet -show_streams video.mp4 | grep r_frame_rate

# Convert to constant 30fps
ffmpeg -i input.mp4 -r 30 -c:v libx264 -preset medium -crf 20 output.mp4
```

### Long Flight Drift

**Problem:** Timing drift increases over long flights (>10 minutes)

**Solutions:**
1. **Split long flights:**
   ```bash
   # Split video at 10-minute intervals
   ffmpeg -i long_flight.mp4 -c copy -t 600 part1.mp4
   ffmpeg -i long_flight.mp4 -c copy -ss 600 -t 600 part2.mp4
   
   # Split corresponding SRT files manually
   # Process each part separately
   ```

2. **Process each segment separately:**
   ```bash
   # Embed each split part on its own; shorter clips accumulate less drift
   dji-embed embed part1/
   dji-embed embed part2/
   ```

### Wrong or Missing UTC Times in GPX/CSV Exports

**Problem:** `convert` warns "Timezone auto-detection failed", or exported UTC
times are hours off

**Background:** DJI SRT timestamps are local wall-clock time with no timezone.
With the default `--tz-offset auto`, the local→UTC offset is recovered from the
SRT file's modification time, which only works when the mtime still marks the
recording time.

**Causes:**
- Extracting a zip usually resets the mtime to the extraction time. When the
  detected offset is one no timezone uses (outside UTC−12..UTC+14, or something
  like −06:30), detection refuses and prints a warning. The points in a GPX
  file then carry no time, and the CSV has only the time within the clip.
- A file saved some time after the flight shifts the detected offset by that
  much. 30 minutes late is usually caught by the same check. A whole hour is not,
  because the result looks like a neighbouring timezone.
- Cloud transfers (Drive, Dropbox, messaging apps) often rewrite mtimes too.

**Solution:** pass the offset explicitly:
```bash
# Footage recorded at UTC+2 (e.g. central Europe in summer)
dji-embed convert gpx clip.SRT --tz-offset +2
```

**Known limitation — footage from another timezone:** zip timestamps are
timezone-naive local times. A zip created in UTC−5 and extracted in UTC+2 with
timestamps preserved yields a *plausible-looking* wrong offset that no sanity
check can catch. For footage received from someone in another timezone, always
pass `--tz-offset` with the **pilot's** offset.

---

## 📈 Performance Issues

### Slow Processing

**Symptoms:** Processing takes much longer than expected

**Diagnosis:**
```bash
# Enable verbose logging
dji-embed embed /footage --verbose

# Monitor system resources while processing
```

**Common Causes & Solutions:**

1. **Large video files:**
   ```bash
   # Process to faster storage
   dji-embed embed /footage -o /tmp/fast_output
   
   # Reduce console output
   dji-embed embed /footage --quiet
   ```

2. **Network storage:**
   ```bash
   # Copy files locally first
   cp -r /network/footage /local/temp/
   dji-embed embed /local/temp/ -o /local/output/
   ```

3. **Insufficient RAM:**
   ```bash
   # Process files individually instead of batch
   for file in *.mp4; do
     dji-embed embed "$file" --quiet
   done
   ```

### Memory Issues

**Error:** "Memory error" or system freezing

**Solutions:**
```bash
# Check available memory
free -h  # Linux
Get-ComputerInfo | Select TotalPhysicalMemory, AvailablePhysicalMemory  # Windows

# Process smaller batches
find /footage -name "*.mp4" | head -5 | xargs -I {} dji-embed embed {}
```

---

## 🔍 Data Quality Issues

### Missing GPS Data

**Problem:** No GPS coordinates in output JSON files

**Diagnosis:**
```bash
# Check SRT content
head -50 DJI_0001.SRT

# Should contain GPS coordinates like:
# [latitude: 59.123456] [longitude: 18.123456]
# or GPS(59.123456,18.123456,150.5)
```

**Solutions:**
1. **Enable GPS logging in DJI Fly:**
   - Settings → Camera → Subtitles → Enable
   - Ensure GPS lock before takeoff
   - Wait for "GPS Ready" status

2. **Check SRT format:**
   ```bash
   # Validate SRT format
   dji-embed validate /footage --format json
   
   # Look for format_detected field
   ```

### Altitude Discrepancies  

**Problem:** Altitude readings don't match expectations

**Understanding DJI Altitudes:**
- **Relative Altitude (`rel_alt`)**: Height above takeoff point
- **Absolute Altitude (`abs_alt`)**: Height above sea level
- **Barometric**: Based on air pressure (can drift)
- **GPS**: Based on GPS elevation (less accurate)

**Check Altitude Sources:**
```bash
# Review JSON output
cat processed/DJI_0001_telemetry.json | jq '.max_altitude'

# Compare with SRT data
grep -E "(rel_alt|abs_alt)" DJI_0001.SRT | head -5
```

### Camera Settings Missing

**Problem:** No camera metadata (ISO, shutter speed, f-number)

**Solutions:**
```bash
# Ensure extended metadata extraction
dji-embed embed /footage --exiftool

# Check SRT format supports camera data
grep -E "(iso|shutter|fnum)" DJI_0001.SRT | head -3
```

---

## 🗺️ Map & Panorama Issues

### My phone photo has no pin

`photomap` and `map` place any geotagged JPEG or HEIC, phone shots included. When
a phone photo is missing from the map, run with `-v` to see whether it was
skipped as "no GPS". The usual causes:

- **Location services were off for the camera** when the photo was taken.
  The file has no coordinates and nothing can add them afterwards.
- **The photo went through a messaging app.** WhatsApp, Messenger, Signal
  and most social apps strip the location on purpose. Copy the photo off
  the phone directly (cable, AirDrop, a cloud drive) instead.
- **It was shared with location removed.** The iPhone share sheet has an
  *Options → Location* switch that removes it from the copy.

A HEIC photo that shows "No preview available for this HEIC photo" where
the thumbnail would be was read fine, but could not be decoded for a
preview. That takes a current FFmpeg (9.0 is tested; `dji-embed doctor`
shows which copy and version is found) and Pillow. The Windows installer
ships both; on macOS and pip installs, update FFmpeg and add Pillow with
`pip install "dji-drone-metadata-embedder[terrain]"`. Shooting JPEG
(Settings → Camera → Formats → *Most Compatible*) sidesteps it.

### My phone photo has a pin but no picture

Many Android cameras save JPEGs without an embedded thumbnail. The map
then builds a preview from the photo itself, which needs Pillow: it is in
the desktop app and the packaged builds, and a pip install gets it with
`pip install "dji-drone-metadata-embedder[terrain]"`.

### Map Shows "403 Access blocked" Tiles

**Problem:** A saved map shows OpenStreetMap's "Access blocked" picture instead
of a background map

**Cause:** OpenStreetMap refuses tile requests that don't say which site they
come from. Browsers leave that out for a file opened from disk, and some
privacy extensions and website settings remove it too.

**Solutions:**
- If the map was made by an older version, make it again. Maps now use
  another background when opened from disk
  ([details](geospatial.md#maps-opened-from-disk)).
- Or open the existing file through the local server:
  `dji-embed serve /path/to/folder --page flightmap.html`.
- On your own website, send the header
  `Referrer-Policy: strict-origin-when-cross-origin`.

### 360° Panoramas Open as Flat Images

**Problem:** Clicking a panorama on a `photomap` map shows a stretched flat
photo instead of the interactive 360° viewer

**Cause:** The map was opened by double-clicking the HTML file. Browsers
block the viewer's image access on `file://` pages, so it silently falls
back to a plain image. The map needs to come from a local web server.

**Solutions:**
```bash
# Build and serve in one step (opens your browser)
dji-embed photomap /path/to/photos --link-originals --serve

# Or serve an already-built map folder later
dji-embed serve /path/to/photos
```

The server binds to a private local address on your machine only — nothing
is uploaded. The desktop app's *Flight map* / *Photo map* modes do this
automatically.

Panoramas need their GPano metadata intact to be detected — see
[Maps & Panoramas](geospatial.md) before resizing or re-exporting them, as
most editors silently strip it.

### A panorama stays black, or "the file could not be accessed"

**Problem:** In the 360° views editor (`panoedit`) the first panorama opens
but later ones stay black, sometimes with *"The file
http://127.0.0.1:.../img/1 could not be accessed"*. The same panoramas may
also refuse to open from a photomap. Which image works can change from one
try to the next.

**Cause:** The file is almost certainly fine — that message is the viewer's
wording for *any* failure to load, including running out of graphics
memory. Very large equirectangular panoramas (8000 px wide and up) are
uploaded to the GPU as one enormous texture, and older cards run out of
video memory as viewers are opened and closed, even when their advertised
maximum texture size is far larger. That is why the failure looks random.

**Solutions:**

- The editor already serves panoramas wider than 6000 px downscaled. If it
  still fails, lower the ceiling further:
  ```bash
  dji-embed panoedit /path/to/panoramas --max-width 4000
  ```
  Your files are not modified — only the copy sent to the viewer is
  smaller, and the heading, pitch and field of view you save are the same
  at any resolution.
- Downscaling needs Pillow. If the editor reports that it is missing:
  ```bash
  pip install "dji-drone-metadata-embedder[terrain]"
  # pipx install: pipx inject dji-drone-metadata-embedder pillow
  ```
- For panoramas on a **published** map, resize the copies you publish
  (`--max-width` only affects the editor). The popup's *open original*
  link always works, since it is a plain image, not a WebGL texture.

### Saving a 360° view hangs, and the Save button stops responding

**Problem:** In the 360° views editor, Save says *Saving…* and never
finishes; the button stays greyed out.

**Cause:** Writing the tags rewrites the whole JPEG and copies the
original to `<name>_original`. On a spinning disk, or with real-time
antivirus scanning both files, that can take a long time — or wedge on a
file lock.

**What happens now:** ExifTool is given 60 seconds per save, the page a
little longer. If the time runs out you get a message instead of a dead
button — it names how long the save actually ran and which ExifTool
version ran it, so a screenshot of it is already a useful report. The
terminal logs how long every save took (saves over 10 seconds are logged
as warnings) — quote that number if you report it. Opening the folder is
bounded the same way, scaled to how many panoramas are in it, so a
stalled scan reports itself instead of hanging before the editor ever
appears.

**Finding the numbers in the desktop app:** the app keeps everything its
helpers print — including the per-save timing lines — in a small log at
`%APPDATA%\DjiEmbed\helper.log` (on macOS
`~/Library/Application Support/DjiEmbed/helper.log`). You can also run the
same editor from a terminal, where the timing lines appear live:

```bash
dji-embed panoedit "C:\path\to\panoramas"
```

**Narrowing down the cause:** each of these isolates one suspect —

- One save with the folder copied to a **different physical drive**: fast
  there means the original drive is the problem.
- One save with the folder **excluded from real-time antivirus
  scanning**: fast now means the scanner was the problem.
- Fast from the terminal but not the app would point back at the app —
  report that, it is not expected.

**Solutions:**

- Retry: a save that lost a race with a scanner usually works second time.
- Exclude your photo folder from real-time antivirus scanning, or copy the
  panoramas to a local SSD before editing.
- If a save was interrupted, look for `<name>_original` and
  `<name>_exiftool_tmp` beside the file — your image is in one of them.

### Maps open in the browser instead of inside the app

The inline map preview uses **Microsoft Edge WebView2**, which ships
preinstalled on Windows 11 and later. On machines without it (typically
older Windows 10 installs), the app quietly falls back to opening maps in
your default browser — every map feature works there too. To get the
inline preview, install the
[WebView2 runtime](https://developer.microsoft.com/en-us/microsoft-edge/webview2/).

---

## 🐛 Advanced Troubleshooting

### Debug Mode

**Enable maximum logging:**
```bash
# Full debug output
dji-embed embed /footage --verbose --log-json > debug.log 2>&1

# Review debug log
less debug.log
```

### File Corruption

**Check file integrity:**
```bash
# Test video file
ffmpeg -v error -i video.mp4 -f null - 2>error.log
cat error.log

# Test SRT encoding
file -bi DJI_0001.SRT
# Should show: text/plain; charset=utf-8
```

### Edge Cases

**Very old DJI models:**
```bash
# Try legacy format detection
dji-embed validate /footage --format json | jq '.format_detected'

# Manual format verification
head -100 DJI_0001.SRT | grep -E "(GPS|latitude|longitude)"
```

**Mixed recording sessions:**
```bash
# Process different formats separately  
find /footage -name "*Mini*" -exec dji-embed embed {} \;
find /footage -name "*Mavic*" -exec dji-embed embed {} \;
```

---

## 📞 Getting More Help

### Before Asking for Help

1. **Run diagnostics:**
   ```bash
   dji-embed doctor > diagnostics.txt
   dji-embed validate /footage --format json > validation.txt
   ```

2. **Check versions:**
   ```bash
   dji-embed --version
   ffmpeg -version | head -1
   exiftool -ver 2>/dev/null || echo "ExifTool not found"
   ```

3. **Copy a sample without your position.** Please don't attach a whole `.SRT`
   file: issues are public, and it holds the exact path of the flight and often
   the place you took off from. `--redact` doesn't help here, because it cleans
   the files `dji-embed` creates, not the `.SRT` itself. Instead:
   - Open the `.SRT` in a text editor and copy one or two blocks from the middle
     of the flight: the number, the time line and all the text below it.
   - Replace every digit after the decimal point in the coordinates with 0, in
     `GPS(...)`, `HOME(...)` and anywhere else they appear. For example,
     `GPS(39.906217,116.391305,69.800)` becomes
     `GPS(39.000000,116.000000,69.800)`.
   - Leave the rest as it is, because the layout matters too.

### Support Channels

- **GitHub Issues**: [Report bugs and feature requests](https://github.com/CallMarcus/dji-drone-metadata-embedder/issues)
- **Documentation**: Check [decision table](decision-table.md) and [recipes](recipes.md)
- **Community**: Share experiences and solutions with other users

### Information to Include

When reporting issues, include:
- Output of `dji-embed doctor`
- Your operating system and version  
- DJI drone model and firmware version
- One or two SRT blocks with the coordinates blanked, as described above
- Complete error messages
- What you expected vs. what happened

---

*Still having issues? Check the [decision table](decision-table.md) for guidance on which path to take, or review the [recipes](recipes.md) for complete workflows.*
