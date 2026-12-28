"""Per-clip slow-motion factor: playback seconds per real second.

SRT cues and djmd ``SampleTime`` run on playback time, which is where an
editor sees a frame; physics (speeds, turn rates, minimum durations) has to
run on real time. Per-sample clocks are unusable for that on real footage
(Air 3S 8x clip, verified 2026-10-11): SRT datetimes stall in a ~33 Hz
staircase under 240 Hz blocks, and djmd ``GPSDateTime`` is ExifTool's
``CreateDate + SampleTime`` approximation, i.e. playback time again. Only
whole-clip spans are trustworthy, so the factor is one scalar per clip: from
djmd ``TimeStamp`` when every sample has it, otherwise from the SRT
datetime span. A clock set mid-clip (Neo 2, some time after the first GPS
fix) puts a jump in that span, so the step holding the jump is left out.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from itertools import pairwise
from statistics import median

from ..utilities import TelemetrySample
from .track import _cue_seconds

# DJI slow-motion ratios (120 fps and 240 fps into 30 fps playback, etc.).
DJI_RATIOS = (1.0, 2.0, 4.0, 8.0)
SNAP_TOLERANCE = 0.05  # relative: a measured 7.8 snaps to 8
MIN_REAL_SPAN_S = 2.0  # below this the ratio is mostly measurement error
FACTOR_MIN = 0.05  # outside [FACTOR_MIN, FACTOR_MAX]: time-lapse, hyperlapse
FACTOR_MAX = 16.0  # or a broken clock; detection is skipped for the clip
SLOWMO_THRESHOLD = 1.5
# A clock step is a jump when it misses the expected step by more than this.
# The second limit scales with the clock's own tick, so a coarse clock or a
# time-lapse (seconds between frames) doesn't read as one jump after another.
JUMP_MIN_S = 0.25
JUMP_TICKS = 3.0


@dataclass(frozen=True)
class ClockReport:
    factor: float  # playback seconds per real second; 1.0 when unknown
    source: str  # "timestamp", "datetime" or "none"
    in_range: bool  # False: skip moment detection for this clip

    @property
    def is_slowmo(self) -> bool:
        return self.factor > SLOWMO_THRESHOLD


def _running_spans(clock: Sequence[tuple[float, float]]) -> tuple[float, float]:
    """Playback and real seconds covered while the clock ran undisturbed.

    ``clock`` holds (cue, real) pairs in recording order. Steps where the real
    clock jumps, and steps where the cue goes back, count towards neither span.
    """
    steps = [(c1 - c0, r1 - r0) for (c0, r0), (c1, r1) in pairwise(clock)]
    ticks = [abs(real) for _, real in steps if real]
    paces = [real / cue for cue, real in steps if cue > 0]
    if not ticks or not paces:
        return 0.0, 0.0
    slack = max(JUMP_MIN_S, JUMP_TICKS * median(ticks))
    # A gap in the samples (GPS dropout) moves both clocks: allow real time up
    # to playback time, or more when the whole clip runs faster (time-lapse).
    pace = max(1.0, median(paces))
    kept = [
        (cue, real)
        for cue, real in steps
        if cue >= 0 and -slack <= real <= cue * pace + slack
    ]
    return sum(cue for cue, _ in kept), sum(real for _, real in kept)


def slowmo_factor(
    samples: Sequence[TelemetrySample], *, use_datetimes: bool
) -> ClockReport:
    """Measure the clip's playback/real time ratio.

    ``use_datetimes`` must be False for djmd-sourced samples: their ``dt`` is
    ExifTool's playback-time approximation and would always read 1.0.
    """
    timed = [(c, s) for s in samples if (c := _cue_seconds(s.cue)) is not None]
    if len(timed) < 2:
        return ClockReport(1.0, "none", True)
    clock: list[tuple[float, float]] = []
    source = "none"
    reals = [(c, s.real_s) for c, s in timed if s.real_s is not None]
    dts = [(c, s.dt) for c, s in timed if s.dt is not None]
    if len(reals) == len(timed):
        clock, source = reals, "timestamp"
    elif use_datetimes and len(dts) == len(timed):
        first = dts[0][1]
        clock = [(c, (dt - first).total_seconds()) for c, dt in dts]
        source = "datetime"
    if not clock:
        return ClockReport(1.0, "none", True)
    cue_span, real_span = _running_spans(clock)
    if real_span < MIN_REAL_SPAN_S or cue_span <= 0:
        return ClockReport(1.0, "none", True)
    factor = cue_span / real_span
    for ratio in DJI_RATIOS:
        if abs(factor - ratio) <= SNAP_TOLERANCE * ratio:
            factor = ratio
            break
    return ClockReport(factor, source, FACTOR_MIN <= factor <= FACTOR_MAX)
