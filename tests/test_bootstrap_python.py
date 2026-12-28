"""The Windows bootstrap must only pick a Python that can install the package."""

from __future__ import annotations

import re
import shutil
import subprocess
import tomllib
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[1]
_BOOTSTRAP = _ROOT / "tools" / "bootstrap.ps1"
_POWERSHELL = shutil.which("powershell")


def _floor() -> str:
    """The lowest Python pip accepts, from ``requires-python``."""
    pyproject = tomllib.loads((_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    requires = pyproject["project"]["requires-python"]
    match = re.fullmatch(r">=(\d+\.\d+)", requires)
    assert match, f"unexpected requires-python: {requires}"
    return match.group(1)


def _script() -> str:
    return _BOOTSTRAP.read_text(encoding="utf-8")


def test_minimum_matches_the_package() -> None:
    match = re.search(r"^\$MinPython = '([^']+)'", _script(), re.MULTILINE)
    assert match, "$MinPython not found in bootstrap.ps1"
    assert match.group(1) == _floor()


def test_no_candidate_path_is_older_than_the_minimum() -> None:
    floor_minor = int(_floor().split(".")[1])
    # "...\Python312\python.exe": the digits after the 3 are the minor version.
    minors = [int(m) for m in re.findall(r"\\Python3(\d+)\\python\.exe", _script())]
    assert minors
    assert min(minors) >= floor_minor


@pytest.mark.skipif(_POWERSHELL is None, reason="needs Windows PowerShell")
@pytest.mark.parametrize(
    ("version", "accepted"),
    [("3.9", False), ("3.10", False), ("3.11", True), ("3.14", True)],
)
def test_version_check(tmp_path: Path, version: str, accepted: bool) -> None:
    """Run the script's own check against a stand-in that reports *version*."""
    fake = tmp_path / "fake_python.ps1"
    fake.write_text(f"Write-Output '{version}'\nexit 0\n", encoding="utf-8-sig")
    harness = tmp_path / "harness.ps1"
    harness.write_text(
        f"""
$ErrorActionPreference = 'Stop'
$ast = [System.Management.Automation.Language.Parser]::ParseFile(
    '{_BOOTSTRAP}', [ref]$null, [ref]$null)
$ast.EndBlock.Statements | Where-Object {{
    $_ -is [System.Management.Automation.Language.FunctionDefinitionAst] -or
    $_.Extent.Text -like '$MinPython = *' }} |
    ForEach-Object {{ . ([scriptblock]::Create($_.Extent.Text)) }}
$test = Test-PythonExecutable '{fake}'
Write-Output "RESULT=$($test.working)"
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
    out = proc.stdout + proc.stderr
    assert f"RESULT={accepted}" in out, out
    assert ("too old" in out) is not accepted, out
