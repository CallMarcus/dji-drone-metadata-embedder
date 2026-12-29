"""The Windows bootstrap must refuse FFmpeg/ExifTool downloads it can't verify."""

from __future__ import annotations

import hashlib
import re
import shutil
import subprocess
import threading
from collections.abc import Iterator
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from dji_metadata_embedder.utils import provision

_ROOT = Path(__file__).resolve().parents[1]
_BOOTSTRAP = _ROOT / "tools" / "bootstrap.ps1"
_POWERSHELL = shutil.which("powershell")


def _ps_value(name: str) -> str:
    match = re.search(
        rf"^\${name} = '([^']+)'", _BOOTSTRAP.read_text(encoding="utf-8"), re.MULTILINE
    )
    assert match, f"${name} not found in bootstrap.ps1"
    return match.group(1)


def test_exiftool_pin_matches_the_cli() -> None:
    version = _ps_value("ExifToolVersion")
    assert version == provision.EXIFTOOL_VERSION
    assert (
        _ps_value("ExifToolSha256")
        == provision.EXIFTOOL_SHA256[f"exiftool-{version}_64.zip"]
    )


def test_exiftool_comes_from_our_own_copy_first() -> None:
    # SourceForge drops old versions (#640). Same order as the CLI's mirrors.
    script = _BOOTSTRAP.read_text(encoding="utf-8")
    block = re.search(
        r"^\$ExifToolUrls = @\((.*?)^\)", script, re.MULTILINE | re.DOTALL
    )
    assert block, "$ExifToolUrls not found in bootstrap.ps1"
    version = _ps_value("ExifToolVersion")
    urls = [
        url.replace("$ExifToolVersion", version).replace("${ExifToolVersion}", version)
        for url in re.findall(r'"([^"]+)"', block.group(1))
    ]
    artifact = f"exiftool-{version}_64.zip"
    assert urls == [
        provision._MIRRORS[0].format(artifact=artifact),
        f"https://sourceforge.net/projects/exiftool/files/{artifact}/download",
    ]


def test_ffmpeg_pin_matches_the_installer() -> None:
    workflow = (_ROOT / ".github/workflows/release-installer.yml").read_text(
        encoding="utf-8"
    )
    for ps_name, env_name in (
        ("FFmpegVersion", "FFMPEG_VERSION"),
        ("FFmpegSha256", "FFMPEG_SHA256"),
    ):
        match = re.search(rf"^\s+{env_name}: '([^']+)'", workflow, re.MULTILINE)
        assert match
        assert _ps_value(ps_name) == match.group(1)


class _QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args: object) -> None:
        pass


@pytest.fixture
def mirror(tmp_path: Path) -> Iterator[tuple[Path, str]]:
    root = tmp_path / "mirror"
    root.mkdir()
    server = ThreadingHTTPServer(
        ("127.0.0.1", 0), partial(_QuietHandler, directory=str(root))
    )
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield root, f"http://127.0.0.1:{server.server_port}"
    server.shutdown()
    server.server_close()


def _install_tool(tmp_path: Path, urls: list[str], sha256: str) -> tuple[str, Path]:
    """Run the script's own Install-Tool; its extract step copies the download."""
    extracted = tmp_path / "extracted.bin"
    url_list = ", ".join(f"'{url}'" for url in urls)
    harness = tmp_path / "harness.ps1"
    harness.write_text(
        f"""
$ErrorActionPreference = 'Stop'
$env:TEMP = '{tmp_path}'
$ast = [System.Management.Automation.Language.Parser]::ParseFile(
    '{_BOOTSTRAP}', [ref]$null, [ref]$null)
$ast.FindAll({{ param($n)
    $n -is [System.Management.Automation.Language.FunctionDefinitionAst] }}, $false) |
    ForEach-Object {{ . ([scriptblock]::Create($_.Extent.Text)) }}
$ok = Install-Tool 'Demo' @({url_list}) '{sha256}' {{
    param($zipFile, $tempDir)
    Copy-Item $zipFile '{extracted}'
}}
Write-Output "RESULT=$ok"
""",
        encoding="utf-8-sig",
    )
    assert _POWERSHELL is not None
    proc = subprocess.run(
        [
            _POWERSHELL,
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(harness),
        ],
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    return proc.stdout + proc.stderr, extracted


needs_powershell = pytest.mark.skipif(
    _POWERSHELL is None, reason="needs Windows PowerShell"
)


@needs_powershell
def test_verified_download_is_installed(
    tmp_path: Path, mirror: tuple[Path, str]
) -> None:
    root, base = mirror
    (root / "good.zip").write_bytes(b"good")
    out, extracted = _install_tool(
        tmp_path, [f"{base}/good.zip"], hashlib.sha256(b"good").hexdigest()
    )
    assert "RESULT=True" in out, out
    assert extracted.read_bytes() == b"good"


@needs_powershell
def test_tampered_download_is_never_unpacked(
    tmp_path: Path, mirror: tuple[Path, str]
) -> None:
    root, base = mirror
    (root / "bad.zip").write_bytes(b"tampered")
    out, extracted = _install_tool(
        tmp_path, [f"{base}/bad.zip"], hashlib.sha256(b"good").hexdigest()
    )
    assert "RESULT=False" in out, out
    assert "Checksum mismatch" in out, out
    assert not extracted.exists()
    assert not list(tmp_path.glob("*.download"))


@needs_powershell
def test_tampered_mirror_falls_through_to_the_next(
    tmp_path: Path, mirror: tuple[Path, str]
) -> None:
    root, base = mirror
    (root / "bad.zip").write_bytes(b"tampered")
    (root / "good.zip").write_bytes(b"good")
    out, extracted = _install_tool(
        tmp_path,
        [f"{base}/bad.zip", f"{base}/good.zip"],
        hashlib.sha256(b"good").hexdigest(),
    )
    assert "RESULT=True" in out, out
    assert extracted.read_bytes() == b"good"
