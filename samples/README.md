# Sample Test Fixtures

This directory contains tiny sample MP4/SRT/DAT files for testing `dji-embed` functionality without needing your own drone footage.

## 📁 Available Samples

Each directory contains a complete set of test files:

### `air3/` - DJI Air 3 Format
- **Format**: HTML-style SRT with extended telemetry
- **Features**: Timestamps, counters, rich camera metadata  
- **Duration**: ~66ms (2 frames at 30fps)
- **GPS**: Stockholm, Sweden area (redacted coordinates)

### `avata2/` - DJI Avata 2 Format  
- **Format**: Legacy GPS format with BAROMETER data
- **Features**: GPS coordinates, barometer readings, home point
- **Duration**: ~133ms (4 frames at 30fps)
- **GPS**: Beijing, China area (redacted coordinates)

### `mini4pro/` - DJI Mini 3/4 Pro Format
- **Format**: Square bracket notation (most common)
- **Features**: GPS, altitude, camera settings (ISO, shutter, f-number)
- **Duration**: ~100ms (3 frames at 30fps)  
- **GPS**: Stockholm, Sweden area (redacted coordinates)

### `air3S/` - DJI Air 3S Format
- **Format**: HTML-style SRT (`FrameCnt`/`DiffTime`) with decimal `focal_len` and HLG color mode (`color_md: hlg`)
- **Features**: GPS, altitude, rich camera metadata; the MP4 also carries embedded `djmd`/`dbgi` data streams (sidecar-less telemetry)

### `Mini5PRO/` - DJI Mini 5 Pro Format
- **Format**: HTML-style SRT with decimal aperture (`fnum: 1.8`)
- **Features**: GPS, altitude, camera settings

### `neo2/` - DJI Neo 2 Format
- **Format**: HTML-style SRT with stabilization (`pp_*`) fields
- **Features**: GPS, altitude, camera metadata; MP4 also carries embedded `djmd`/`dbgi` data streams. Includes a `clip_nogps.SRT` variant for no-GPS handling.

### `mavic4pro/` - DJI Mavic 4 Pro Format
- **Format**: HTML-style SRT (`FrameCnt`/`DiffTime`, 60 fps) with a tint on the colour-temperature token (`[ct: 5574, tint: 8]`)
- **Features**: GPS, altitude, camera settings; the MP4 and `.LRF` carry embedded `djmd`/`dbgi` streams incl. gimbal angles
- **GPS**: Stockholm, Sweden area (redacted coordinates); footage courtesy of DJI Stockholm

### `mavic2pro/` - DJI Mavic 2 Pro Format
- **Format**: HTML-style SRT with the `longtitude` spelling and one `[altitude: N]`, above sea level
- **GPS**: Stockholm, Sweden area; synthetic positions and altitudes in the layout of a real file

### `air2s/` - DJI Air 2S / Mavic Air 2 Format
- **Format**: HTML-style SRT (`SrtCnt`) with one `[altitude: N]`, height above takeoff
- **GPS**: Stockholm, Sweden area; synthetic positions and altitudes in the layout of a real file

### `Avata360/` - DJI Avata 360 Format
- **Format**: HTML-style SRT (`FrameCnt`/`FrameId`) with stabilization (`pp_*`) fields
- **Features**: Footage ships as `.OSV` (360 video) + `.LRF` proxy alongside the SRT

### `photos/` - Still photos for `photomap` / `map`
- **Format**: tiny generated JPEGs with EXIF written by ExifTool (`tests/generate_photo_fixtures.py`)
- **Features**: GPS-tagged shots with EXIF thumbnails, a GPano panorama, one photo without GPS
- **`photos/phone/`**: phone-style JPEGs: an iPhone portrait (`Orientation=6`), a mirrored front-camera shot with a squashed square thumbnail, a Pixel shot below sea level in the western hemisphere, and one taken with location services off
- **`photos/heic/`**: two small iPhone-style HEIC files, one geotagged and one without location; they map as pins; a preview needs a current FFmpeg
- **GPS**: public landmarks only (synthetic)

## 🧪 Testing Commands

### Basic Processing
```bash
# Process Air 3 samples
dji-embed embed samples/air3/

# Process all samples
dji-embed embed samples/ -o test_output/
```

### Validate Samples
```bash  
# Check what metadata is detected
dji-embed check samples/air3/

# Validate timing and file structure
dji-embed validate samples/
```

### Export GPS Tracks
```bash
# Create GPX files
dji-embed convert gpx samples/air3/clip.SRT
dji-embed convert gpx samples/ --batch

# Create CSV files  
dji-embed convert csv samples/mini4pro/clip.SRT -o flight_data.csv
```

### System Diagnostics
```bash
# Verify your installation works
dji-embed doctor

# Test with sample files
dji-embed embed samples/mini4pro/ --verbose
```

## 🗂️ File Structure

Each sample directory contains:
- `clip.mp4` - Minimal valid MP4 file (150 bytes)
- `clip.SRT` - Real DJI telemetry subtitle file  
- `clip.DAT` - Minimal DAT flight log file (45 bytes)
- `processed/` - Output directory (created after processing)

## 🔒 Privacy & Redaction Testing

These samples use redacted GPS coordinates that are safe for public distribution:
- **Stockholm area**: `59.xxxx, 18.xxxx`  
- **Beijing area**: `39.xxxx, 116.xxxx`

Test privacy features:
```bash
# Remove GPS data completely
dji-embed embed samples/ --redact drop -o safe_output/

# Fuzzy GPS coordinates  
dji-embed embed samples/ --redact fuzz -o fuzzy_output/
```

## 📊 Expected Results

After processing, you should see:
- `*_metadata.mp4` - Original video with embedded telemetry
- `*_telemetry.json` - Flight summary with GPS track and statistics
- Subtitle tracks embedded for compatible players

**Air 3 JSON example:**
```json
{
  "total_duration": 0.066,
  "total_distance": 0.0,
  "max_altitude": 105.1,
  "min_altitude": 105.0,
  "telemetry_points": 2,
  "has_camera_settings": true,
  "format_detected": "html_extended"
}
```

## 🐛 Troubleshooting

If processing fails:
1. Run `dji-embed doctor` to check dependencies
2. Verify file permissions: `ls -la samples/air3/`  
3. Check for detailed errors: `dji-embed embed samples/air3/ --verbose`

**Common Issues:**
- "FFmpeg not found" → Install FFmpeg first
- "No MP4/SRT pairs found" → Check file naming matches `clip.mp4` + `clip.SRT`
- "Permission denied" → Ensure write access to output directory

## 🎯 Integration Testing

These samples are perfect for:
- **CI/CD pipelines** - Automated testing without large files
- **Installation verification** - Quick smoke tests
- **Development** - Test parser changes across formats  
- **Documentation examples** - Show expected behavior
- **Bug reproduction** - Minimal test cases

## 📝 Creating Your Own

A sample is public once it is committed, so it must not hold a real position.
Don't copy lines straight from your `.SRT`: they hold the exact path of the
flight. `--redact` doesn't help here, because it cleans the files `dji-embed`
creates, not the `.SRT` itself.

1. Create `samples/<model>/clip.SRT` in a text editor and paste two or three
   blocks from the middle of a flight.
2. Before you commit, replace every position with a made-up one, in `GPS(...)`,
   `HOME(...)`, `[latitude: ...]`, `[longitude: ...]` and anywhere else it
   appears. Replace the altitudes too. The other samples use Stockholm, around
   `59.33, 18.07`.
3. Keep the layout exactly as the drone wrote it: spaces, spelling, the order of
   the fields and the number of decimals. That is what the tests check.
4. Leave the video out. Real footage is never committed.

To share a sample in an issue instead, see
[Sharing a sample safely](../CONTRIBUTING.md#sharing-a-sample-safely).

---

*These samples demonstrate all major DJI telemetry formats while remaining tiny and privacy-safe for public distribution.*