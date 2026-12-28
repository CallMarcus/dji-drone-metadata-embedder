"""Every download leaves the certificate check to Windows on Windows (#616)."""

import io
import re
import sys
import urllib.request
from pathlib import Path

import pytest

import dji_metadata_embedder
from dji_metadata_embedder.geo import logfetch, record, terrain
from dji_metadata_embedder.geo.airspace import fetch as airspace_fetch
from dji_metadata_embedder.utils import provision, tls, update_check

PACKAGE = Path(dji_metadata_embedder.__file__).parent


def _context(monkeypatch, system):
    """The TLS context ``tls.urlopen`` hands to urllib on ``system``."""
    seen = []

    def fake_urlopen(request, timeout, context=None):
        seen.append(context)
        return io.BytesIO(b"ok")

    monkeypatch.setattr(tls.platform, "system", lambda: system)
    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    with tls.urlopen("https://example.invalid", timeout=5) as response:
        assert response.read() == b"ok"
    return seen[0]


@pytest.mark.skipif(sys.platform != "win32", reason="needs the Windows verifier")
def test_windows_verifies_through_windows(monkeypatch):
    import truststore

    assert isinstance(_context(monkeypatch, "Windows"), truststore.SSLContext)


@pytest.mark.parametrize("system", ["Linux", "Darwin"])
def test_default_tls_elsewhere(monkeypatch, system):
    assert _context(monkeypatch, system) is None


@pytest.mark.parametrize(
    "module", [airspace_fetch, logfetch, provision, record, terrain, update_check]
)
def test_download_modules_use_the_shared_urlopen(module):
    assert module.urlopen is tls.urlopen


def test_no_module_calls_urllib_directly():
    # A plain ``import urlopen`` or ``request.urlopen(`` skips the Windows check.
    direct = re.compile(
        r"from urllib\.request import[^\n]*\burlopen\b|request\.urlopen\("
    )
    offenders = [
        path.relative_to(PACKAGE).as_posix()
        for path in PACKAGE.rglob("*.py")
        if path.name != "tls.py" and direct.search(path.read_text(encoding="utf-8"))
    ]
    assert offenders == []
