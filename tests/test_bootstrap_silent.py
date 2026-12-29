"""``bootstrap.ps1 -Silent`` must finish without anyone at the keyboard."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[1]
_BOOTSTRAP = _ROOT / "tools" / "bootstrap.ps1"
_POWERSHELL = shutil.which("powershell")


@pytest.mark.skipif(_POWERSHELL is None, reason="needs Windows PowerShell")
@pytest.mark.parametrize(
    ("silent", "no_launch", "asks"),
    [
        (False, False, ["doctor", "close"]),
        (False, True, ["close"]),
        (True, False, []),
        (True, True, []),
    ],
)
def test_silent_never_asks(
    tmp_path: Path, silent: bool, no_launch: bool, asks: list[str]
) -> None:
    """Run the script's own closing steps with stand-ins for what waits.

    ``dji-embed doctor`` counts as asking: in a console its first run waits for
    an answer about the online update check.
    """
    harness = tmp_path / "harness.ps1"
    harness.write_text(
        f"""
$ErrorActionPreference = 'Stop'
$Silent = ${str(silent).lower()}
$NoLaunch = ${str(no_launch).lower()}
$djiEmbedWorking = $true
$binDir = '{tmp_path}'
function Log($Msg) {{ }}
function LogInfo($Msg) {{ }}
function dji-embed {{ Write-Output "ASKED=$args" }}
function Read-Host {{ Write-Output 'ASKED=close' }}
$ast = [System.Management.Automation.Language.Parser]::ParseFile(
    '{_BOOTSTRAP}', [ref]$null, [ref]$null)
$closing = @($ast.EndBlock.Statements | Where-Object {{
    $_ -is [System.Management.Automation.Language.IfStatementAst] -and
    $_.Extent.Text -match 'dji-embed doctor\\r?\\n|Read-Host' }})
Write-Output "STEPS=$($closing.Count)"
$closing | ForEach-Object {{ . ([scriptblock]::Create($_.Extent.Text)) }}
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
    assert "STEPS=2" in out, out
    asked = [line for line in out.splitlines() if line.startswith("ASKED=")]
    assert asked == [f"ASKED={what}" for what in asks], out
