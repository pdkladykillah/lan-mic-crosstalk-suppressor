"""Guided troubleshooting: find out why the gate does not do its job.

The user presses Help -> "Troubleshoot" on one PC. Three steps:

1. Connection, at once: engine running, peer online, Shared Key, output
   device, the experimental option.
2. The other person talks alone (`PEER_SECONDS`) while the user is silent.
3. The user talks alone (`ME_SECONDS`) while the other person is silent.

Because the dialog tells each person when to talk, the analysis knows who
talks in each step; during normal use it would have to guess, and guessing
is what went wrong in 0.4.1-0.5.0. Steps 2 and 3 are one LevelRecorder
running in the audio callback (exact per-block levels, state and gain), with
a short pause between them so people can swap. The first second of each step
is skipped: people start talking late.

Each finding names the cause and, where a setting can fix it, a `Fix` the
dialog offers as a button. The warning thresholds (LEAK_WARN, CUT_WARN, ...)
are a first guess (2026-12-14) that real recordings have not yet checked.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from .calibration import compute_bleed_offset
from .config import AppConfig, _RANGES
from .dsp_gate import GateState

PEER_SECONDS = 10.0
SWITCH_SECONDS = 2.0
ME_SECONDS = 10.0
SKIP_SECONDS = 1.0
BLOCKS_PER_SECOND = 100
TOTAL_SECONDS = PEER_SECONDS + SWITCH_SECONDS + ME_SECONDS

MIN_ACTIVE_S = 1.0  # less speech than this in a step: the step cannot be judged
LEAK_WARN = 0.10  # share of the other person's speech let through
CUT_WARN = 0.10  # share of your speech cut
OFFSET_WARN_DB = 3.0  # measured Bleed Offset this far from the setting: offer to set it
MARGIN_STEP_DB = 3.0
THRESHOLD_BELOW_SPEECH_DB = 10.0  # a fixed local threshold goes this far under your speech
THRESHOLD_ABOVE_FLOOR_DB = 6.0
XRUN_WARN = 5
REFERENCE_GIVE_UP_S = 60.0  # the experimental option learned this long without success: not helping


@dataclass(frozen=True)
class Fix:
    """A setting change the dialog can apply with one button."""

    label: str  # i18n key of the button
    changes: dict  # AppConfig fields to set
    params: dict = field(default_factory=dict)  # for the button label


@dataclass(frozen=True)
class Finding:
    ok: bool
    key: str  # i18n key of the text
    params: dict = field(default_factory=dict)
    fix: Fix | None = None


@dataclass(frozen=True)
class StepResult:
    findings: list[Finding]
    stop: bool = False  # nothing after this step can work


def _f(value: float) -> str:
    return f"{value:.0f}"


def _clamp(name: str, value: float) -> float:
    low, high = _RANGES[name]
    return min(max(value, low), high)


def check_connection(
    *,
    running: bool,
    online: bool,
    auth_mismatch: bool,
    output_is_cable: bool,
    reference: dict | None,
    reference_give_up_s: float,
) -> StepResult:
    """Step 1, from the controller's state at the moment."""
    if not running:
        return StepResult([Finding(False, "trouble.engine_stopped")], stop=True)
    if auth_mismatch:
        return StepResult([Finding(False, "trouble.key_mismatch")], stop=True)
    if not online:
        return StepResult([Finding(False, "trouble.peer_offline")], stop=True)
    findings = [Finding(True, "trouble.connected")]
    findings.append(Finding(output_is_cable, "trouble.output_cable" if output_is_cable else "trouble.output_not_cable"))
    if reference is not None:
        if not reference["receiving"]:
            findings.append(Finding(False, "trouble.reference_no_audio", fix=Fix("trouble.fix_untick", {"reference_cancel": False})))
        elif reference["learned"]:
            findings.append(Finding(True, "trouble.reference_learned", {"erle": _f(reference["erle_db"])}))
        elif reference["learned_s"] >= reference_give_up_s:
            findings.append(
                Finding(False, "trouble.reference_not_learned", {"seconds": _f(reference["learned_s"])},
                        fix=Fix("trouble.fix_untick", {"reference_cancel": False}))
            )
    return StepResult(findings)


def _rows_of(rows: np.ndarray, start_s: float, seconds: float) -> np.ndarray:
    start = int((start_s + SKIP_SECONDS) * BLOCKS_PER_SECOND)
    end = int((start_s + seconds) * BLOCKS_PER_SECOND)
    return rows[start:end]


def peer_rows(rows: np.ndarray) -> np.ndarray:
    return _rows_of(rows, 0.0, PEER_SECONDS)


def me_rows(rows: np.ndarray) -> np.ndarray:
    return _rows_of(rows, PEER_SECONDS + SWITCH_SECONDS, ME_SECONDS)


def analyse_peer_alone(rows: np.ndarray, cfg: AppConfig) -> tuple[list[Finding], float | None]:
    """Step 2. `rows`: (local_db, remote_db, state, gain) per block.
    Returns the findings and the measured Bleed Offset (None if unknown)."""
    local, remote, gain = rows[:, 0], rows[:, 1], rows[:, 3]
    active = remote > cfg.remote_threshold_db
    if active.sum() < MIN_ACTIVE_S * BLOCKS_PER_SECOND:
        peak = float(remote.max()) if len(remote) else -120.0
        return [Finding(False, "trouble.peer_not_heard", {"peak": _f(peak), "threshold": _f(cfg.remote_threshold_db)})], None

    measured = compute_bleed_offset(list(zip(remote.tolist(), local.tolist())), cfg.remote_threshold_db)
    offset = measured.bleed_offset_db if measured.ok else None
    leak = float((gain[active] > 0.5).mean())
    findings: list[Finding] = []
    if leak <= LEAK_WARN:
        findings.append(Finding(True, "trouble.peer_blocked", {"leak": _f(leak * 100)}))
    elif offset is not None and abs(offset - cfg.bleed_offset_db) >= OFFSET_WARN_DB:
        findings.append(
            Finding(False, "trouble.peer_leaks_offset",
                    {"leak": _f(leak * 100), "current": f"{cfg.bleed_offset_db:.1f}", "measured": f"{offset:.1f}"},
                    fix=Fix("trouble.fix_offset", {"bleed_offset_db": offset, "calibrated": True}, {"value": f"{offset:.1f}"}))
        )
    else:
        margin = _clamp("safety_margin_db", cfg.safety_margin_db + MARGIN_STEP_DB)
        fix = None
        if margin > cfg.safety_margin_db:
            fix = Fix("trouble.fix_margin", {"safety_margin_db": margin}, {"value": f"{margin:.0f}"})
        findings.append(Finding(False, "trouble.peer_leaks", {"leak": _f(leak * 100)}, fix=fix))
    return findings, offset


def analyse_me_alone(rows: np.ndarray, cfg: AppConfig, measured_offset: float | None) -> list[Finding]:
    """Step 3: the user talks alone."""
    local, state, gain = rows[:, 0], rows[:, 2], rows[:, 3]
    if len(local) == 0:
        return [Finding(False, "trouble.me_not_heard", {"peak": "-120"})]
    floor = float(np.percentile(local, 10))
    speech_level = float(np.percentile(local, 90))
    # Your speech: clearly above this step's own noise floor.
    talking = local > max(floor + THRESHOLD_ABOVE_FLOOR_DB, -70.0)
    if talking.sum() < MIN_ACTIVE_S * BLOCKS_PER_SECOND:
        return [Finding(False, "trouble.me_not_heard", {"peak": _f(float(local.max()))})]

    cut_blocks = talking & (gain < 0.5)
    cut = float(cut_blocks.sum() / talking.sum())
    if cut <= CUT_WARN:
        return [Finding(True, "trouble.me_passes", {"cut": _f(cut * 100)})]

    by_crosstalk = float((state[cut_blocks] == GateState.CROSSTALK).mean())
    if by_crosstalk >= 0.5:
        # The gate took you for the other person's bleed.
        if measured_offset is not None and measured_offset < cfg.bleed_offset_db - OFFSET_WARN_DB:
            fix = Fix("trouble.fix_offset", {"bleed_offset_db": measured_offset, "calibrated": True}, {"value": f"{measured_offset:.1f}"})
        else:
            fix = None
        return [Finding(False, "trouble.me_cut_crosstalk", {"cut": _f(cut * 100)}, fix=fix)]

    # Closed by the local noise gate: the threshold sits too close to your voice.
    wanted = _clamp("local_threshold_db", round(max(speech_level - THRESHOLD_BELOW_SPEECH_DB, floor + THRESHOLD_ABOVE_FLOOR_DB)))
    fix = None
    if cfg.local_gate_enabled and wanted < cfg.local_threshold_db:
        changes = {"local_threshold_db": wanted}
        if cfg.auto_tune:
            changes["auto_tune"] = False  # or the tuner moves it back
        fix = Fix("trouble.fix_threshold", changes, {"value": _f(wanted)})
    return [Finding(False, "trouble.me_cut_threshold",
                    {"cut": _f(cut * 100), "threshold": _f(cfg.local_threshold_db), "speech": _f(speech_level)}, fix=fix)]


def analyse(rows: np.ndarray, cfg: AppConfig, xruns: int) -> list[Finding]:
    """Steps 2 and 3 from the whole recording."""
    findings, offset = analyse_peer_alone(peer_rows(rows), cfg)
    findings += analyse_me_alone(me_rows(rows), cfg, offset)
    if xruns >= XRUN_WARN:
        findings.append(Finding(False, "trouble.xruns", {"count": xruns}))
    return findings
