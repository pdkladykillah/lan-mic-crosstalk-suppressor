"""Background tuning of Bleed Offset and the two thresholds.

The tuner sees the same (remote_db, local_db) pairs as the calibration, a
hundred times a second, grouped into 100 ms windows:

- Noise floors: the 10th percentile of each microphone's levels over the last
  minute. The local noise gate sits LOCAL_GATE_ABOVE_FLOOR_DB above the local
  floor; the remote trigger REMOTE_TRIGGER_ABOVE_FLOOR_DB above the peer's.
- Bleed Offset: in windows where the peer is loud and the local microphone
  hears something, `peer - local` is the bleed offset when only the peer
  talks and smaller when both talk. A high percentile of the recent values
  therefore follows the bleed-only case.

These rules and constants are a first design (2026-11-30) that has not yet
been checked against real recordings. Each value moves by at most one small
step per UPDATE_INTERVAL_S, so a wrong estimate drifts in slowly and the first
calibration gives a sensible starting point.
"""

from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass

from .constants import SILENCE_DB

WINDOW_SAMPLES = 10  # 100 ms at 100 Hz
FLOOR_PERCENTILE = 0.10
FLOOR_MIN_SAMPLES = 1000  # 10 s
FLOOR_SPAN_SAMPLES = 6000  # 60 s
LOCAL_GATE_ABOVE_FLOOR_DB = 8.0
REMOTE_TRIGGER_ABOVE_FLOOR_DB = 12.0
LOCAL_GATE_RANGE = (-80.0, -20.0)
REMOTE_TRIGGER_RANGE = (-60.0, -20.0)

BLEED_PERCENTILE = 0.75
BLEED_MIN_WINDOWS = 50  # 5 s of the peer talking
BLEED_SPAN_WINDOWS = 300  # 30 s of the peer talking
# Learn only from windows where the local microphone is loud enough to open
# the noise gate. Quieter bleed is closed by the gate anyway, and the peak of
# plain noise within a window sits a few dB above the floor (measured in
# tests/test_auto_tune.py), which a smaller margin mistook for bleed.
HEARD_ABOVE_FLOOR_DB = LOCAL_GATE_ABOVE_FLOOR_DB
BLEED_RANGE = (0.0, 50.0)

UPDATE_INTERVAL_S = 10.0
MAX_STEP = {"bleed_offset_db": 0.5, "local_threshold_db": 1.0, "remote_threshold_db": 1.0}
SLIDER_STEP = {"bleed_offset_db": 0.5, "local_threshold_db": 1.0, "remote_threshold_db": 1.0}
TUNED_KEYS = tuple(MAX_STEP)


def percentile(values, fraction: float) -> float:
    """Linear-interpolated percentile of a non-empty sequence."""
    ordered = sorted(values)
    position = (len(ordered) - 1) * fraction
    low = math.floor(position)
    high = min(low + 1, len(ordered) - 1)
    return ordered[low] + (ordered[high] - ordered[low]) * (position - low)


def _clamp(value: float, bounds: tuple[float, float]) -> float:
    return min(max(value, bounds[0]), bounds[1])


def _step_toward(current: float, target: float, max_step: float, grid: float) -> float:
    moved = current + max(-max_step, min(max_step, target - current))
    return round(moved / grid) * grid + 0.0


@dataclass(frozen=True)
class Estimates:
    local_floor_db: float | None
    remote_floor_db: float | None
    bleed_offset_db: float | None
    bleed_windows: int


class AutoTuner:
    """Feed samples with `add()`; ask for setting changes with `proposal()`."""

    def __init__(self) -> None:
        self._local = deque(maxlen=FLOOR_SPAN_SAMPLES)
        self._remote = deque(maxlen=FLOOR_SPAN_SAMPLES)
        self._window: list[tuple[float, float]] = []
        self._diffs = deque(maxlen=BLEED_SPAN_WINDOWS)
        self._last_update = -math.inf

    def reset_bleed(self) -> None:
        """Forget learned bleed windows (after a calibration set a fresh value)."""
        self._diffs.clear()

    def add(self, remote_db: float, local_db: float, remote_threshold_db: float) -> None:
        self._local.append(local_db)
        if remote_db > SILENCE_DB:  # only while the peer is online
            self._remote.append(remote_db)
        self._window.append((remote_db, local_db))
        if len(self._window) < WINDOW_SAMPLES:
            return
        remote_peak = max(r for r, _ in self._window)
        local_peak = max(l for _, l in self._window)
        self._window = []
        local_floor = self.local_floor()
        if local_floor is None or remote_peak <= remote_threshold_db:
            return
        if local_peak <= local_floor + HEARD_ABOVE_FLOOR_DB:
            return  # the bleed is below this microphone's noise: nothing to learn
        self._diffs.append(remote_peak - local_peak)

    def local_floor(self) -> float | None:
        if len(self._local) < FLOOR_MIN_SAMPLES:
            return None
        return percentile(self._local, FLOOR_PERCENTILE)

    def remote_floor(self) -> float | None:
        if len(self._remote) < FLOOR_MIN_SAMPLES:
            return None
        return percentile(self._remote, FLOOR_PERCENTILE)

    def estimates(self) -> Estimates:
        bleed = percentile(self._diffs, BLEED_PERCENTILE) if len(self._diffs) >= BLEED_MIN_WINDOWS else None
        return Estimates(self.local_floor(), self.remote_floor(), bleed, len(self._diffs))

    def targets(self) -> dict[str, float]:
        """Where each tuned setting should end up, for those with enough data."""
        est = self.estimates()
        targets = {}
        if est.local_floor_db is not None:
            targets["local_threshold_db"] = _clamp(est.local_floor_db + LOCAL_GATE_ABOVE_FLOOR_DB, LOCAL_GATE_RANGE)
        if est.remote_floor_db is not None:
            targets["remote_threshold_db"] = _clamp(est.remote_floor_db + REMOTE_TRIGGER_ABOVE_FLOOR_DB, REMOTE_TRIGGER_RANGE)
        if est.bleed_offset_db is not None:
            targets["bleed_offset_db"] = _clamp(est.bleed_offset_db, BLEED_RANGE)
        return targets

    def proposal(self, current: dict[str, float], now: float) -> dict[str, float]:
        """At most once per UPDATE_INTERVAL_S: one small step toward each target."""
        if now - self._last_update < UPDATE_INTERVAL_S:
            return {}
        self._last_update = now
        changes = {}
        for key, target in self.targets().items():
            value = _step_toward(current[key], target, MAX_STEP[key], SLIDER_STEP[key])
            if value != current[key]:
                changes[key] = value
        return changes
