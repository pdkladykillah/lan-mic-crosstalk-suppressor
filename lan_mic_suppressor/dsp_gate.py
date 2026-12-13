"""Differential Smart Gate (spec section 4).

`decide()` is the stateless rule from section 4.2. `SmartGate` adds what makes
it usable on real audio: hold timers, click-free gain ramps and a lookahead
delay line. Everything runs block-vectorised in numpy with preallocated
buffers, so the audio callback does no per-sample Python work.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from enum import IntEnum
from typing import NamedTuple

import numpy as np

from .constants import RMS_EPSILON, SILENCE_DB


class GateState(IntEnum):
    OPEN = 0  # MIC OPEN
    LOCAL_GATE = 1  # closed by the local noise gate
    CROSSTALK = 2  # CROSSTALK MUTED


class GateSnapshot(NamedTuple):
    """Latest block's values, for meters. Replaced atomically each block."""

    state: GateState
    local_db: float
    remote_db: float
    expected_bleed_db: float
    gain: float


@dataclass(frozen=True)
class GateParams:
    sample_rate: int = 48000
    bleed_offset_db: float = 18.0
    safety_margin_db: float = 4.0
    remote_threshold_db: float = -35.0
    local_gate_enabled: bool = True
    local_threshold_db: float = -45.0
    suppression_gain: float = 0.0  # linear; 0.0 = full mute
    attack_ms: float = 3.0
    hold_ms: float = 150.0
    release_ms: float = 50.0
    local_hold_ms: float = 200.0
    lookahead_ms: float = 10.0
    # How far back the local level is remembered when deciding whether the
    # peer's level is just this PC's own voice heard by the peer's mic. Must
    # cover the send interval plus the network: the peer's report arrives
    # 10-30 ms after the sound.
    own_echo_ms: float = 100.0
    # Local level must exceed the expected bleed by this much to count as
    # the local user talking (ends a crosstalk hold, opens fast). Trade-off
    # measured with tools/conversation_sim.py (2026-12-11, 5 seeds): with 0,
    # bleed flickering around a Bleed Offset set 4 dB too high leaked 95 % of
    # the time; with 6, a local user 6 dB quieter than the peer lost 14 % of
    # their speech. 2 dB: 70 % and 0.5 %.
    speech_evidence_db: float = 2.0
    # The expected bleed that local speech must beat uses the peer's loudest
    # level over this window, not its current one. Bleed jumps from block to
    # block with the peer's syllables, and the peer's level reaches this PC
    # later than its bleed; against the current level those jumps looked like
    # local speech and opened the gate: 25 % of the peer leaked with real-
    # looking speech in tools/conversation_sim.py (reported 2026-12-13 after
    # 0.5.0; v0.4.0 leaked 2 %).
    peer_window_ms: float = 60.0
    # Consecutive blocks of local-speech evidence needed. A bleed spike is a
    # single block; a syllable lasts. See tools/conversation_sim.py.
    speech_evidence_blocks: int = 2

    @classmethod
    def from_config(cls, cfg) -> "GateParams":
        if cfg.suppression_mode == "duck":
            suppression_gain = 10.0 ** (cfg.duck_gain_db / 20.0)
        else:
            suppression_gain = 0.0
        return cls(
            sample_rate=cfg.sample_rate,
            bleed_offset_db=cfg.bleed_offset_db,
            safety_margin_db=cfg.safety_margin_db,
            remote_threshold_db=cfg.remote_threshold_db,
            local_gate_enabled=cfg.local_gate_enabled,
            local_threshold_db=cfg.local_threshold_db,
            suppression_gain=suppression_gain,
            attack_ms=cfg.attack_ms,
            hold_ms=cfg.hold_ms,
            release_ms=cfg.release_ms,
            local_hold_ms=cfg.local_hold_ms,
            lookahead_ms=cfg.lookahead_ms,
        )


def rms_db(block: np.ndarray) -> float:
    """L_dB = 20 * log10(RMS + epsilon)."""
    n = block.shape[0]
    if n == 0:
        return SILENCE_DB
    mean_square = float(np.dot(block, block)) / n
    return 20.0 * math.log10(math.sqrt(mean_square) + RMS_EPSILON)


def expected_bleed_db(remote_db: float, params: GateParams) -> float:
    """Level the peer's voice should reach on the local mic, plus margin."""
    return remote_db - params.bleed_offset_db + params.safety_margin_db


def peer_is_talking(remote_db: float, params: GateParams, recent_local_db: float | None = None) -> bool:
    """The peer is loud, and louder than this PC's own voice can make the peer's mic.

    The peer's mic also hears the local user, about `bleed_offset_db` quieter,
    and that level arrives here 10-30 ms late. Without the second check the
    end of each local syllable looked like "peer loud, local silent", i.e.
    crosstalk, and the gate muted the local user (measured with
    tools/conversation_sim.py, 2026-12-11). The bleed is assumed to be about
    the same in both directions; the safety margin absorbs the difference.
    """
    if remote_db <= params.remote_threshold_db:
        return False
    if recent_local_db is None:
        return True
    return remote_db > recent_local_db - params.bleed_offset_db + params.safety_margin_db


def decide(
    local_db: float,
    remote_db: float,
    params: GateParams,
    recent_local_db: float | None = None,
) -> GateState:
    """Spec section 4.2, plus the own-voice check of `peer_is_talking`."""
    if peer_is_talking(remote_db, params, recent_local_db):
        if local_db <= expected_bleed_db(remote_db, params):
            return GateState.CROSSTALK
        return GateState.OPEN  # double-talk: local user is speaking too
    if params.local_gate_enabled and local_db < params.local_threshold_db:
        return GateState.LOCAL_GATE
    return GateState.OPEN


def smoothing_coeff(time_ms: float, sample_rate: int) -> float:
    """One-pole coefficient that covers 90% of a gain step in `time_ms`."""
    if time_ms <= 0.0:
        return 0.0
    return 10.0 ** (-1.0 / (time_ms * 1e-3 * sample_rate))


class DelayLine:
    """Fixed delay of `delay` samples for arbitrary block sizes."""

    def __init__(self, delay: int) -> None:
        self.delay = delay
        self._history = np.zeros(delay, dtype=np.float32)

    def process(self, block: np.ndarray, out: np.ndarray) -> None:
        """Write the delayed signal into `out` (must not alias `block`)."""
        delay = self.delay
        n = block.shape[0]
        if delay == 0:
            out[:] = block
            return
        history = self._history
        if n >= delay:
            out[:delay] = history
            out[delay:] = block[: n - delay]
            history[:] = block[n - delay :]
        else:
            out[:] = history[:n]
            history[: delay - n] = history[n:]
            history[delay - n :] = block


_TARGET_REACHED = 1e-4  # -80 dB: below this the ramp snaps to its target


class SmartGate:
    """Stateful gate. `process()` is called from the audio callback only."""

    def __init__(self, params: GateParams | None = None) -> None:
        self._params = params or GateParams()
        self._applied: GateParams | None = None
        self._block = 0
        self._out = np.zeros(0, dtype=np.float32)
        self._ramp = np.zeros(0, dtype=np.float32)
        self._pow_fast = self._ramp
        self._pow_slow = self._ramp
        self._delay = DelayLine(0)
        self._hold_samples = 0
        self._local_hold_samples = 0
        self._recent = [SILENCE_DB]  # local levels of the last own_echo_ms, ring buffer
        self._recent_pos = 0
        self._hold_remote_db = SILENCE_DB  # loudest peer level of the crosstalk being held
        self._recent_remote = [SILENCE_DB]  # peer levels of the last peer_window_ms, ring buffer
        self._recent_remote_pos = 0
        self._evidence_run = 0  # consecutive blocks that looked like local speech
        self._speech_tail = 0  # samples the gate stays open after local speech
        self._tail_samples = 0

        self._state = GateState.OPEN
        self._gain = 1.0
        self._fast = True
        self._crosstalk_hold = 0
        self._local_hold = 0
        self.snapshot = GateSnapshot(GateState.OPEN, SILENCE_DB, SILENCE_DB, SILENCE_DB, 1.0)

    def set_params(self, params: GateParams) -> None:
        """Thread-safe: a single reference swap, picked up at the next block."""
        self._params = params

    def _configure(self, params: GateParams, n: int) -> None:
        """Rebuild derived tables. Runs only when params or block size change."""
        fs = params.sample_rate
        delay = int(round(params.lookahead_ms * 1e-3 * fs))
        if delay != self._delay.delay:
            self._delay = DelayLine(delay)
        if n != self._block:
            self._out = np.zeros(n, dtype=np.float32)
            self._ramp = np.zeros(n, dtype=np.float32)
        steps = np.arange(1, n + 1, dtype=np.float64)
        self._pow_fast = (smoothing_coeff(params.attack_ms, fs) ** steps).astype(np.float32)
        self._pow_slow = (smoothing_coeff(params.release_ms, fs) ** steps).astype(np.float32)
        self._hold_samples = int(params.hold_ms * 1e-3 * fs)
        self._local_hold_samples = int(params.local_hold_ms * 1e-3 * fs)
        self._tail_samples = delay
        blocks = max(1, math.ceil(params.own_echo_ms * 1e-3 * fs / n))
        if blocks != len(self._recent):
            self._recent = [SILENCE_DB] * blocks
            self._recent_pos = 0
        peer_blocks = max(1, math.ceil(params.peer_window_ms * 1e-3 * fs / n))
        if peer_blocks != len(self._recent_remote):
            self._recent_remote = [SILENCE_DB] * peer_blocks
            self._recent_remote_pos = 0
        self._applied = params
        self._block = n

    def _remember(self, local_db: float) -> float:
        """Store this block's level; return the loudest of the echo window."""
        recent = self._recent
        recent[self._recent_pos] = local_db
        self._recent_pos = (self._recent_pos + 1) % len(recent)
        return max(recent)

    def _next_state(self, raw: GateState, local_speech: bool, n: int) -> GateState:
        if local_speech:
            self._speech_tail = self._tail_samples
        elif raw is GateState.CROSSTALK and self._speech_tail > 0 and self._state is GateState.OPEN:
            # The gain lands on audio `lookahead` older than this decision, so
            # closing now would cut the end of the syllable just spoken.
            # Close one lookahead later.
            self._speech_tail -= n
            return GateState.OPEN
        if raw is GateState.CROSSTALK:
            self._crosstalk_hold = self._hold_samples
            self._local_hold = 0
            return GateState.CROSSTALK
        if self._crosstalk_hold > 0 and not local_speech:
            # Stay closed while the room echo of the peer dies away. This
            # also covers level flutter around the threshold. Local speech
            # louder than anything the peer could cause here ends the hold:
            # holding through it cut the start of syllables during
            # double-talk.
            self._crosstalk_hold -= n
            return GateState.CROSSTALK
        self._crosstalk_hold = 0
        if raw is GateState.OPEN:
            self._local_hold = self._local_hold_samples
            return GateState.OPEN
        if self._local_hold > 0:
            # Keep the noise gate open across short gaps between syllables.
            self._local_hold -= n
            return GateState.OPEN
        return GateState.LOCAL_GATE

    def process(self, block: np.ndarray, remote_db: float) -> np.ndarray:
        """Gate one mono float32 block.

        Returns an internal buffer that is overwritten by the next call.
        The level is measured on the undelayed input while the gain is applied
        to the delayed signal; that offset is the lookahead.
        """
        params = self._params
        n = block.shape[0]
        if params is not self._applied or n != self._block:
            self._configure(params, n)

        local_db = rms_db(block)
        recent_local = self._remember(local_db)
        ring = self._recent_remote
        ring[self._recent_remote_pos] = remote_db
        self._recent_remote_pos = (self._recent_remote_pos + 1) % len(ring)
        raw = decide(local_db, remote_db, params, recent_local)
        if raw is GateState.CROSSTALK:
            # The room echo of this crosstalk stays below its direct bleed.
            self._hold_remote_db = remote_db if self._crosstalk_hold <= 0 else max(self._hold_remote_db, remote_db)
        # While the peer talks, compare with its loudest recent level (see
        # peer_window_ms). Once it has stopped, also with the crosstalk being
        # held, whose room echo may still be arriving.
        loudest_peer = max(ring)
        if self._crosstalk_hold > 0 and not peer_is_talking(remote_db, params, recent_local):
            loudest_peer = max(loudest_peer, self._hold_remote_db)
        evidence = raw is GateState.OPEN and local_db > expected_bleed_db(loudest_peer, params) + params.speech_evidence_db
        self._evidence_run = self._evidence_run + 1 if evidence else 0
        local_speech = self._evidence_run >= params.speech_evidence_blocks
        state = self._next_state(raw, local_speech, n)
        if state is not self._state:
            # Fast when closing on crosstalk and whenever the gate opens for
            # local speech; slow (release) when it closes for silence.
            self._fast = state is GateState.CROSSTALK or (
                state is GateState.OPEN and (self._state is GateState.LOCAL_GATE or local_speech)
            )
            self._state = state

        if state is GateState.OPEN:
            target = 1.0
        elif state is GateState.CROSSTALK:
            target = params.suppression_gain
        else:
            target = 0.0

        out = self._out
        self._delay.process(block, out)

        gain = self._gain
        if gain == target:
            if target == 0.0:
                out.fill(0.0)
            elif target != 1.0:
                np.multiply(out, target, out=out)
        else:
            # Closed form of g[k] = target + (g[k-1] - target) * coeff.
            ramp = self._ramp
            np.multiply(self._pow_fast if self._fast else self._pow_slow, gain - target, out=ramp)
            ramp += target
            np.multiply(out, ramp, out=out)
            end = float(ramp[-1])
            self._gain = target if abs(end - target) < _TARGET_REACHED else end

        self.snapshot = GateSnapshot(
            state, local_db, remote_db, expected_bleed_db(remote_db, params), self._gain
        )
        return out
