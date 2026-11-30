"""Bleed Offset calibration (spec section 6.5).

While the peer talks loudly and the local user stays silent, sample
(peer level, local level) pairs for a few seconds. The offset is the median
of `peer peak - local peak` over the short windows in which the peer was
actually loud.
"""

from __future__ import annotations

import statistics
import time
from dataclasses import dataclass, field

from . import i18n
from .constants import SILENCE_DB

CALIBRATION_SECONDS = 5.0
SAMPLE_INTERVAL_S = 0.01

# Peaks are compared per window rather than per sample because the peer's
# level arrives over the network a few milliseconds out of step with the
# sound arriving through the air.
WINDOW_SAMPLES = 10  # 100 ms at the default interval
ACTIVE_RANGE_DB = 20.0  # windows this far below the loudest one count as silence
MIN_ACTIVE_WINDOWS = 5
MAX_OFFSET_DB = 50.0


@dataclass(frozen=True)
class CalibrationResult:
    ok: bool
    code: str  # i18n key; `message` is the English text
    params: dict = field(default_factory=dict)
    bleed_offset_db: float | None = None
    active_windows: int = 0
    peak_remote_db: float = SILENCE_DB
    capped: bool = False  # the measured difference was above the slider maximum

    @property
    def message(self) -> str:
        return i18n.text("en", self.code, **self.params)


def windows_of(samples: list[tuple[float, float]], window: int = WINDOW_SAMPLES) -> list[tuple[float, float]]:
    """Per-window (peak remote, peak local) of (remote_db, local_db) samples."""
    windows = []
    for start in range(0, len(samples) - window + 1, window):
        chunk = samples[start : start + window]
        windows.append((max(r for r, _ in chunk), max(l for _, l in chunk)))
    return windows


def compute_bleed_offset(
    samples: list[tuple[float, float]],
    remote_threshold_db: float = -35.0,
    window: int = WINDOW_SAMPLES,
) -> CalibrationResult:
    """`samples` is a list of (remote_db, local_db) taken at a fixed interval."""
    windows = windows_of(samples, window)
    if not windows:
        return CalibrationResult(False, "calib.no_audio")

    peak_remote = max(r for r, _ in windows)
    if peak_remote <= SILENCE_DB:
        return CalibrationResult(False, "calib.nothing_received")
    if peak_remote <= remote_threshold_db:
        return CalibrationResult(
            False,
            "calib.too_quiet",
            {"peak": f"{peak_remote:.0f}", "threshold": f"{remote_threshold_db:.0f}"},
            peak_remote_db=peak_remote,
        )

    floor = max(remote_threshold_db, peak_remote - ACTIVE_RANGE_DB)
    diffs = [r - l for r, l in windows if r > floor]
    if len(diffs) < MIN_ACTIVE_WINDOWS:
        return CalibrationResult(False, "calib.not_enough", active_windows=len(diffs), peak_remote_db=peak_remote)

    offset = statistics.median(diffs)
    if offset <= 0.0:
        return CalibrationResult(False, "calib.stay_silent", active_windows=len(diffs), peak_remote_db=peak_remote)
    capped = offset > MAX_OFFSET_DB
    offset = min(round(offset * 2.0) / 2.0, MAX_OFFSET_DB)  # 0.5 dB steps, like the slider
    return CalibrationResult(
        True,
        "calib.ok_capped" if capped else "calib.ok",
        {"offset": f"{offset:.1f}"},
        bleed_offset_db=offset,
        active_windows=len(diffs),
        peak_remote_db=peak_remote,
        capped=capped,
    )


def collect_samples(
    get_snapshot,
    duration_s: float = CALIBRATION_SECONDS,
    interval_s: float = SAMPLE_INTERVAL_S,
    should_stop=lambda: False,
) -> list[tuple[float, float]]:
    """Poll `get_snapshot()` (a GateSnapshot) at a fixed rate. Blocking: run in a thread."""
    samples = []
    start = time.perf_counter()
    next_sample = start
    while not should_stop():
        now = time.perf_counter()
        if now - start >= duration_s:
            break
        snap = get_snapshot()
        samples.append((snap.remote_db, snap.local_db))
        next_sample += interval_s
        delay = next_sample - time.perf_counter()
        if delay > 0:
            time.sleep(delay)
    return samples
