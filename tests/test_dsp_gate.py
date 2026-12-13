import math
from dataclasses import replace

import numpy as np
import pytest

from lan_mic_suppressor.constants import SILENCE_DB
from lan_mic_suppressor.dsp_gate import (
    DelayLine,
    GateParams,
    GateState,
    SmartGate,
    decide,
    expected_bleed_db,
    rms_db,
    smoothing_coeff,
)

FS = 48000
N = 480  # 10 ms
# bleed 18, margin 4: a peer at -10 dB is expected to bleed in at <= -24 dB
P = GateParams(lookahead_ms=0.0)


def tone(db: float, n: int = N) -> np.ndarray:
    """Constant block whose RMS is exactly `db`."""
    return np.full(n, 10.0 ** (db / 20.0), dtype=np.float32)


def run(gate: SmartGate, local_db: float, remote_db: float, ms: float) -> np.ndarray:
    blocks = [gate.process(tone(local_db), remote_db).copy() for _ in range(int(ms / 10))]
    return np.concatenate(blocks)


# ---- decide(): spec section 4.2 ----


def test_expected_bleed_matches_spec_example():
    assert expected_bleed_db(-10.0, P) == pytest.approx(-24.0)


@pytest.mark.parametrize(
    "local_db, remote_db, expected",
    [
        (-28.0, -10.0, GateState.CROSSTALK),  # spec example: bleed only
        (-24.0, -10.0, GateState.CROSSTALK),  # boundary is inclusive (<=)
        (-23.9, -10.0, GateState.OPEN),  # double-talk
        (-15.0, -10.0, GateState.OPEN),  # double-talk
        (-60.0, -50.0, GateState.LOCAL_GATE),  # peer quiet, local below gate
        (-40.0, -50.0, GateState.OPEN),  # peer quiet, local speaking
        (-60.0, -35.0, GateState.LOCAL_GATE),  # peer exactly at threshold: not "loud"
        (-60.0, SILENCE_DB, GateState.LOCAL_GATE),  # peer offline
    ],
)
def test_decide(local_db, remote_db, expected):
    assert decide(local_db, remote_db, P) is expected


def test_peer_level_explained_by_my_own_voice_is_not_the_peer_talking():
    # I just said something at -14 dB; the peer's mic hears me about 18 dB
    # quieter and reports -32 dB a few blocks later, when I am already silent.
    assert decide(-62.0, -32.0, P) is GateState.CROSSTALK  # without my recent level
    assert decide(-62.0, -32.0, P, recent_local_db=-14.0) is GateState.LOCAL_GATE
    # A genuinely loud peer is still the peer, whatever I said before.
    assert decide(-40.0, -10.0, P, recent_local_db=-14.0) is GateState.CROSSTALK


def test_my_speech_breaks_the_crosstalk_hold():
    gate = SmartGate(P)
    run(gate, -40.0, -10.0, 30)  # bleed only: closed, hold armed
    assert gate.snapshot.state is GateState.CROSSTALK
    run(gate, -15.0, -10.0, 10)  # I start talking while the peer talks
    assert gate.snapshot.state is GateState.CROSSTALK  # one block could be a bleed spike
    out = run(gate, -15.0, -10.0, 10)
    assert gate.snapshot.state is GateState.OPEN
    assert abs(out[-1]) > 0.9 * 10 ** (-15 / 20)  # opened on the second block, fast


def test_a_single_bleed_spike_does_not_open_the_gate():
    gate = SmartGate(P)
    run(gate, -40.0, -10.0, 30)
    run(gate, -15.0, -10.0, 10)  # one block 25 dB up: a spike, not a syllable
    run(gate, -40.0, -10.0, 10)
    assert gate.snapshot.state is GateState.CROSSTALK


def test_gate_closes_one_lookahead_after_my_speech_ends():
    gate = SmartGate(GateParams(lookahead_ms=10.0))
    run(gate, -40.0, -10.0, 30)
    run(gate, -15.0, -10.0, 50)  # I talk over the peer
    assert gate.snapshot.state is GateState.OPEN
    run(gate, -40.0, -10.0, 10)  # first block after my syllable: its audio is still mine
    assert gate.snapshot.state is GateState.OPEN
    run(gate, -40.0, -10.0, 10)
    assert gate.snapshot.state is GateState.CROSSTALK


def test_hold_still_covers_the_room_echo_after_the_peer_stops():
    gate = SmartGate(P)
    run(gate, -30.0, -10.0, 30)  # bleed only
    run(gate, -38.0, -60.0, 100)  # peer stopped; echo above the noise gate
    assert gate.snapshot.state is GateState.CROSSTALK


def test_decide_local_gate_disabled():
    params = replace(P, local_gate_enabled=False)
    assert decide(-90.0, SILENCE_DB, params) is GateState.OPEN
    assert decide(-28.0, -10.0, params) is GateState.CROSSTALK


# ---- level + building blocks ----


def test_rms_db():
    sine = np.sin(2 * np.pi * 1000 * np.arange(FS) / FS).astype(np.float32)
    assert rms_db(sine) == pytest.approx(-3.01, abs=0.01)
    assert rms_db(np.zeros(N, dtype=np.float32)) == pytest.approx(-140.0)
    assert rms_db(tone(-30.0)) == pytest.approx(-30.0, abs=0.01)


def test_smoothing_coeff_reaches_90_percent_in_given_time():
    coeff = smoothing_coeff(3.0, FS)
    samples = int(3.0e-3 * FS)
    assert coeff**samples == pytest.approx(0.1, rel=1e-6)
    assert smoothing_coeff(0.0, FS) == 0.0


@pytest.mark.parametrize("delay, block", [(0, 64), (100, 480), (480, 480), (700, 256), (5, 1)])
def test_delay_line_is_a_pure_shift(delay, block):
    rng = np.random.default_rng(1)
    signal = rng.standard_normal(block * 10).astype(np.float32)
    line = DelayLine(delay)
    out = np.empty(block, dtype=np.float32)
    produced = []
    for start in range(0, len(signal), block):
        line.process(signal[start : start + block], out)
        produced.append(out.copy())
    produced = np.concatenate(produced)
    expected = np.concatenate([np.zeros(delay, dtype=np.float32), signal])[: len(signal)]
    np.testing.assert_array_equal(produced, expected)


# ---- SmartGate ----


def test_passthrough_is_bit_exact_when_peer_offline_and_gate_disabled():
    gate = SmartGate(replace(P, local_gate_enabled=False))
    rng = np.random.default_rng(2)
    for _ in range(20):
        block = (rng.standard_normal(N) * 0.01).astype(np.float32)
        np.testing.assert_array_equal(gate.process(block, SILENCE_DB), block)
    assert gate.snapshot.state is GateState.OPEN


def test_crosstalk_closes_within_attack_time_without_a_click():
    gate = SmartGate(P)
    amplitude = 10.0 ** (-28.0 / 20.0)
    gain = gate.process(tone(-28.0), -10.0) / amplitude  # first block after the shout starts

    assert gate.snapshot.state is GateState.CROSSTALK
    assert gain[int(3e-3 * FS)] <= 0.1 + 1e-3  # 90% closed after attack_ms
    assert gain[-1] < 0.001
    assert np.all(np.diff(gain) <= 0)  # monotonic
    # largest jump between neighbouring samples is the one-pole step, not 1.0
    assert 1.0 - gain[0] == pytest.approx(1.0 - smoothing_coeff(3.0, FS), rel=1e-3)
    assert np.max(np.abs(np.diff(gain))) < 0.02

    run(gate, -28.0, -10.0, 10)  # ramp tail: -80 dB takes 4 x attack_ms = 12 ms
    out = run(gate, -28.0, -10.0, 50)
    assert np.all(out == 0.0)  # full mute once the ramp has finished


def test_gain_is_continuous_across_block_boundaries():
    gate = SmartGate(replace(P, attack_ms=20.0))
    amplitude = 10.0 ** (-28.0 / 20.0)
    gain = run(gate, -28.0, -10.0, 40) / amplitude
    coeff = smoothing_coeff(20.0, FS)
    np.testing.assert_allclose(gain[: 2 * N], coeff ** np.arange(1, 2 * N + 1), rtol=1e-3, atol=1e-5)


def test_duck_mode_settles_at_suppression_gain():
    duck = 10.0 ** (-30.0 / 20.0)
    gate = SmartGate(replace(P, suppression_gain=duck))
    out = run(gate, -28.0, -10.0, 100)
    assert out[-1] / 10.0 ** (-28.0 / 20.0) == pytest.approx(duck, rel=1e-3)


def test_double_talk_keeps_mic_open():
    gate = SmartGate(P)
    out = run(gate, -15.0, -10.0, 100)
    assert gate.snapshot.state is GateState.OPEN
    np.testing.assert_array_equal(out, np.concatenate([tone(-15.0)] * 10))


def test_hold_then_release_after_peer_goes_quiet():
    gate = SmartGate(P)  # hold 150 ms, release 50 ms
    run(gate, -28.0, -10.0, 50)

    # Peer stops; the room tail on the local mic (-40 dB) is above the local gate.
    run(gate, -40.0, SILENCE_DB, 140)
    assert gate.snapshot.state is GateState.CROSSTALK
    assert gate.snapshot.gain == 0.0

    run(gate, -40.0, SILENCE_DB, 20)
    assert gate.snapshot.state is GateState.OPEN
    assert 0.0 < gate.snapshot.gain < 1.0  # releasing, not jumping

    run(gate, -40.0, SILENCE_DB, 250)  # -80 dB from target takes 4 x release_ms
    assert gate.snapshot.gain == 1.0


def test_local_gate_closes_after_hold_and_reopens_fast():
    gate = SmartGate(P)  # local hold 200 ms
    run(gate, -20.0, SILENCE_DB, 50)
    assert gate.snapshot.state is GateState.OPEN

    run(gate, -70.0, SILENCE_DB, 190)
    assert gate.snapshot.state is GateState.OPEN  # still inside the hold
    run(gate, -70.0, SILENCE_DB, 300)  # 10 ms of hold left + 4 x release_ms to close
    assert gate.snapshot.state is GateState.LOCAL_GATE
    assert gate.snapshot.gain == 0.0

    amplitude = 10.0 ** (-20.0 / 20.0)
    gain = gate.process(tone(-20.0), SILENCE_DB) / amplitude
    assert gate.snapshot.state is GateState.OPEN
    assert gain[int(3e-3 * FS)] >= 0.9 - 1e-3  # opens with the fast (attack) time


def test_lookahead_delays_audio_but_not_the_decision():
    lookahead = 5.0
    delay = int(lookahead * 1e-3 * FS)
    gate = SmartGate(replace(P, lookahead_ms=lookahead, local_gate_enabled=False))

    quiet = tone(-28.0)
    gate.process(quiet, SILENCE_DB)
    amplitude = 10.0 ** (-28.0 / 20.0)
    gain = gate.process(quiet, -10.0) / amplitude  # shout starts in this block

    # Audio that entered `delay` samples before the shout is already attenuated.
    assert gate.snapshot.state is GateState.CROSSTALK
    assert gain[0] < 1.0
    # Audio captured at the moment of the decision comes out 5 ms into the
    # 3 ms attack ramp: 10 ** (-5 / 3) = 0.0215.
    assert gain[delay] == pytest.approx(10.0 ** (-5.0 / 3.0), rel=0.02)


def test_params_and_block_size_can_change_while_running():
    gate = SmartGate(P)
    run(gate, -28.0, -10.0, 50)
    gate.set_params(replace(P, bleed_offset_db=40.0))  # expected bleed now -46 dB
    out = gate.process(tone(-28.0, 256), -10.0)
    assert out.shape == (256,)
    run(gate, -28.0, -10.0, 400)
    assert gate.snapshot.state is GateState.OPEN
    assert math.isclose(gate.snapshot.expected_bleed_db, -46.0)
