"""Bleed Offset calibration (spec section 6.5).

While the peer talks loudly and the local user stays silent, sample
(peer level, local level) pairs for a few seconds. The offset is the median
of `peer peak - local peak` over the short windows in which the peer was
actually loud.
"""

from __future__ import annotations

import statistics
import time
from dataclasses import dataclass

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
    message: str
    bleed_offset_db: float | None = None
    active_windows: int = 0
    peak_remote_db: float = SILENCE_DB
    capped: bool = False  # the measured difference was above the slider maximum


def compute_bleed_offset(
    samples: list[tuple[float, float]],
    remote_threshold_db: float = -35.0,
    window: int = WINDOW_SAMPLES,
) -> CalibrationResult:
    """`samples` is a list of (remote_db, local_db) taken at a fixed interval."""
    windows = []
    for start in range(0, len(samples) - window + 1, window):
        chunk = samples[start : start + window]
        windows.append((max(r for r, _ in chunk), max(l for _, l in chunk)))
    if not windows:
        return CalibrationResult(False, "No audio was captured. Is the engine running?")

    peak_remote = max(r for r, _ in windows)
    if peak_remote <= SILENCE_DB:
        return CalibrationResult(False, "Nothing received from the peer. Is it connected and running?")
    if peak_remote <= remote_threshold_db:
        return CalibrationResult(
            False,
            f"The peer was too quiet (peak {peak_remote:.0f} dB, needs more than "
            f"{remote_threshold_db:.0f} dB). Ask them to speak loudly.",
            peak_remote_db=peak_remote,
        )

    floor = max(remote_threshold_db, peak_remote - ACTIVE_RANGE_DB)
    diffs = [r - l for r, l in windows if r > floor]
    if len(diffs) < MIN_ACTIVE_WINDOWS:
        return CalibrationResult(
            False,
            "Not enough loud speech from the peer. Ask them to keep talking for the whole 5 seconds.",
            active_windows=len(diffs),
            peak_remote_db=peak_remote,
        )

    offset = statistics.median(diffs)
    if offset <= 0.0:
        return CalibrationResult(
            False,
            "This microphone was as loud as the peer's. Stay silent during calibration and try again.",
            active_windows=len(diffs),
            peak_remote_db=peak_remote,
        )
    capped = offset > MAX_OFFSET_DB
    offset = min(round(offset * 2.0) / 2.0, MAX_OFFSET_DB)  # 0.5 dB steps, like the slider
    message = f"Bleed Offset set to {offset:.1f} dB."
    if capped:
        message = (
            f"Bleed Offset set to {offset:.1f} dB, the maximum. This microphone heard almost "
            "nothing of the peer: check that it is the right input and not muted."
        )
    return CalibrationResult(
        True,
        message,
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
