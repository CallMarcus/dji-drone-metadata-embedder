"""One-shot generator for the samples/photos/ fixtures.

Creates four small JPEGs: three GPS-tagged (two over Helsinki churches with
an embedded EXIF thumbnail, one a GPano panorama) and one without GPS.
Requires ExifTool and Pillow.

Also creates samples/photos/phone/ (#623): four small phone-style JPEGs
whose EXIF mirrors what real iPhone and Pixel files carry (portrait
Orientation, a mirrored front-camera shot with a squashed square thumbnail,
a southern/western-hemisphere fix below sea level, and one with location
services off). Images are generated, coordinates are public landmarks. This
part also needs Pillow.
Run from the repo root:  uv run python tests/generate_photo_fixtures.py

With ``--heic`` it instead creates samples/photos/heic/ (#624): two small
HEIC files shaped like an iPhone's, one geotagged and one without location.
Writing HEIC needs an HEVC encoder, which the project does not depend on, so
run that part in a throwaway environment:
    uv run --with pillow-heif python tests/generate_photo_fixtures.py --heic
"""

from __future__ import annotations

import io
import shutil
import subprocess
import sys
from pathlib import Path

from dji_metadata_embedder.utils.exiftool import exiftool_exe

_PHOTOS = Path(__file__).resolve().parents[1] / "samples" / "photos"

# name -> (lat, lon, alt) — Helsinki Cathedral and Temppeliaukio Church.
_GPS = {
    "church1.jpg": (60.170278, 24.952222, 95.3),
    "church2.jpg": (60.173047, 24.925150, 88.1),
}


# Phone-style fixtures (#623). ``stored`` is the pixel size as written
# (sensor orientation), ``thumb`` the embedded EXIF thumbnail's size, ``tags``
# the EXIF a real file of that kind carries. A real iPhone front-camera JPEG
# holds a 3:4 photo with its thumbnail squeezed into a square, hence 24x24.
_PHONE = {
    "IMG_0001_portrait.jpg": {
        "stored": (64, 48),
        "thumb": (32, 24),
        "tags": [
            "-Make=Apple",
            "-Model=iPhone 15 Pro",
            "-Orientation=6",
            "-ISO=80",
            "-ExposureTime=0.0008",
            "-FNumber=1.779999971",
            # Suomenlinna sea fortress, Helsinki.
            "-GPSLatitude=60.1454",
            "-GPSLatitudeRef=N",
            "-GPSLongitude=24.9881",
            "-GPSLongitudeRef=E",
            "-GPSAltitude=11.2",
            "-GPSAltitudeRef=0",
        ],
    },
    "IMG_0002_front_mirrored.jpg": {
        "stored": (48, 64),
        "thumb": (24, 24),
        "tags": [
            "-Make=Apple",
            "-Model=iPhone 17 Pro Max",
            "-Orientation=2",
            "-ISO=400",
            "-ExposureTime=0.04",
            "-FNumber=1.899414062",
            # Sydney Opera House: southern hemisphere.
            "-GPSLatitude=33.8568",
            "-GPSLatitudeRef=S",
            "-GPSLongitude=151.2153",
            "-GPSLongitudeRef=E",
            "-GPSAltitude=4.0",
            "-GPSAltitudeRef=0",
        ],
    },
    "PXL_20260615_123300000.jpg": {
        "stored": (64, 48),
        "thumb": (32, 24),
        "tags": [
            "-Make=Google",
            "-Model=Pixel 8",
            "-Orientation=1",
            "-ISO=50",
            "-ExposureTime=0.001",
            "-FNumber=1.68",
            # Badwater Basin, Death Valley: western hemisphere, below sea level.
            "-GPSLatitude=36.2302",
            "-GPSLatitudeRef=N",
            "-GPSLongitude=116.7672",
            "-GPSLongitudeRef=W",
            "-GPSAltitude=85.5",
            "-GPSAltitudeRef=1",
        ],
    },
    # Location services off at capture: everything but the GPS block.
    "IMG_0003_no_location.jpg": {
        "stored": (64, 48),
        "thumb": (32, 24),
        "tags": ["-Make=Apple", "-Model=iPhone 15 Pro", "-Orientation=1"],
    },
}


def _pano_jpeg(size: tuple[int, int]) -> bytes:
    """A generated equirectangular scene: blue sky, green ground, and eight
    numbered posts on the horizon, so turning the view is easy to see."""
    from PIL import Image, ImageDraw

    width, height = size
    im = Image.new("RGB", size, (120, 170, 220))
    draw = ImageDraw.Draw(im)
    draw.rectangle((0, height // 2, width, height), fill=(90, 130, 80))
    for i in range(8):
        x = (2 * i + 1) * width // 16
        half = max(width // 100, 1)
        draw.rectangle(
            (x - half, height * 3 // 8, x + half, height * 5 // 8),
            fill=(200, 60, 40) if i % 2 else (250, 200, 60),
        )
        draw.text((x - 3, height * 5 // 8 + 4), str(i + 1), fill=(255, 255, 255))
    buf = io.BytesIO()
    im.save(buf, format="JPEG", quality=80)
    return buf.getvalue()


def _two_tone_jpeg(size: tuple[int, int]) -> bytes:
    """A generated JPEG, left half red and right half blue, so a test or a
    human can tell which way round it is being displayed."""
    from PIL import Image

    width, height = size
    im = Image.new("RGB", size, (220, 30, 30))
    im.paste((30, 30, 220), (width // 2, 0, width, height))
    buf = io.BytesIO()
    im.save(buf, format="JPEG", quality=60)
    return buf.getvalue()


def _write_phone_fixtures(exiftool: str) -> None:
    phone = _PHOTOS / "phone"
    phone.mkdir(parents=True, exist_ok=True)
    thumb = phone / "_thumb.jpg"
    try:
        for name, spec in _PHONE.items():
            target = phone / name
            target.write_bytes(_two_tone_jpeg(spec["stored"]))
            thumb.write_bytes(_two_tone_jpeg(spec["thumb"]))
            subprocess.run(
                [
                    exiftool,
                    "-overwrite_original",
                    "-n",
                    "-DateTimeOriginal=2026:06:15 12:33:00",
                    f"-ExifImageWidth={spec['stored'][0]}",
                    f"-ExifImageHeight={spec['stored'][1]}",
                    *spec["tags"],
                    f"-ThumbnailImage<={thumb}",
                    str(target),
                ],
                check=True,
            )
    finally:
        thumb.unlink(missing_ok=True)


# HEIC fixtures (#624). Same tags a real iPhone HEIC carries; ExifTool reads
# them like a JPEG's but finds no thumbnail to extract.
_HEIC = {
    "IMG_0042.HEIC": [
        "-Make=Apple",
        "-Model=iPhone 17 Pro Max",
        "-Orientation=6",
        "-ISO=125",
        "-ExposureTime=0.005",
        "-FNumber=1.779999971",
        # Suomenlinna sea fortress, Helsinki.
        "-GPSLatitude=60.1454",
        "-GPSLatitudeRef=N",
        "-GPSLongitude=24.9881",
        "-GPSLongitudeRef=E",
        "-GPSAltitude=11.2",
        "-GPSAltitudeRef=0",
    ],
    # Location services off at capture.
    "IMG_0043_no_location.HEIC": ["-Make=Apple", "-Model=iPhone 17 Pro Max"],
}


def _write_heic_fixtures(exiftool: str) -> None:
    try:
        from pillow_heif import register_heif_opener
    except ImportError:
        sys.exit(
            "pillow-heif required for --heic: uv run --with pillow-heif "
            "python tests/generate_photo_fixtures.py --heic"
        )
    from PIL import Image

    register_heif_opener()
    heic = _PHOTOS / "heic"
    heic.mkdir(parents=True, exist_ok=True)
    for name, tags in _HEIC.items():
        target = heic / name
        with Image.open(io.BytesIO(_two_tone_jpeg((64, 48)))) as im:
            im.save(target, format="HEIF", quality=40)
        subprocess.run(
            [
                exiftool,
                "-overwrite_original",
                "-n",
                "-DateTimeOriginal=2026:06:15 12:34:00",
                *tags,
                str(target),
            ],
            check=True,
        )
    for p in sorted(heic.iterdir()):
        print(f"{p} ({p.stat().st_size} bytes)")


def main() -> None:
    exiftool = exiftool_exe()
    if shutil.which(exiftool) is None and not Path(exiftool).is_file():
        sys.exit("ExifTool required to regenerate fixtures — see https://exiftool.org")
    if "--heic" in sys.argv[1:]:
        _write_heic_fixtures(exiftool)
        return
    _PHOTOS.mkdir(parents=True, exist_ok=True)
    blob = _two_tone_jpeg((64, 48))
    thumb = _PHOTOS / "_thumb.jpg"
    thumb.write_bytes(_two_tone_jpeg((32, 24)))
    pano_thumb = _PHOTOS / "_pano_thumb.jpg"
    pano_thumb.write_bytes(_pano_jpeg((160, 80)))
    try:
        for name in (*_GPS, "no_gps.jpg"):
            (_PHOTOS / name).write_bytes(blob)
        # A real 2:1 picture: the 360° viewer has to be able to open it.
        (_PHOTOS / "pano.jpg").write_bytes(_pano_jpeg((1024, 512)))
        for name, (lat, lon, alt) in _GPS.items():
            subprocess.run(
                [
                    exiftool,
                    "-overwrite_original",
                    "-n",
                    f"-GPSLatitude={lat}",
                    "-GPSLatitudeRef=N",
                    f"-GPSLongitude={lon}",
                    "-GPSLongitudeRef=E",
                    f"-GPSAltitude={alt}",
                    "-GPSAltitudeRef=0",
                    "-DateTimeOriginal=2026:06:15 12:30:45",
                    "-Make=DJI",
                    "-Model=FC8482",
                    "-ISO=100",
                    "-ExposureTime=0.001",
                    "-FNumber=1.7",
                    f"-ThumbnailImage<={thumb}",
                    str(_PHOTOS / name),
                ],
                check=True,
            )
        # GPano equirectangular panorama (Senate Square) — exercises the
        # photomap 360-viewer detection (#271).
        subprocess.run(
            [
                exiftool,
                "-overwrite_original",
                "-n",
                "-GPSLatitude=60.168600",
                "-GPSLatitudeRef=N",
                "-GPSLongitude=24.953900",
                "-GPSLongitudeRef=E",
                "-GPSAltitude=12.0",
                "-GPSAltitudeRef=0",
                "-DateTimeOriginal=2026:06:15 12:32:00",
                "-Make=DJI",
                "-Model=FC8482",
                "-XMP-GPano:ProjectionType=equirectangular",
                "-XMP-GPano:UsePanoramaViewer=true",
                f"-ThumbnailImage<={pano_thumb}",
                str(_PHOTOS / "pano.jpg"),
            ],
            check=True,
        )
        subprocess.run(
            [
                exiftool,
                "-overwrite_original",
                "-DateTimeOriginal=2026:06:15 12:31:00",
                "-Make=DJI",
                "-Model=FC8482",
                str(_PHOTOS / "no_gps.jpg"),
            ],
            check=True,
        )
    finally:
        thumb.unlink(missing_ok=True)
        pano_thumb.unlink(missing_ok=True)
    _write_phone_fixtures(exiftool)
    for p in sorted(_PHOTOS.rglob("*.jpg")):
        print(f"{p} ({p.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
