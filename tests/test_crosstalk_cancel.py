import numpy as np
import pytest

from lan_mic_suppressor.crosstalk_cancel import BLOCK, CrosstalkCanceller, ReferencePath
from tools import cancel_sim

FS = 48_000


def _energy_db(x):
    return 10 * np.log10(np.mean(np.asarray(x, dtype=np.float64) ** 2) + 1e-20)


def test_learns_a_fixed_path_from_white_noise():
    rng = np.random.default_rng(0)
    h = np.zeros(int(0.1 * FS))
    h[700] = 0.1
    h[2000] = -0.05
    ref = rng.standard_normal(5 * FS) * 0.1
    mic = cancel_sim._convolve(ref, h)
    c = CrosstalkCanceller(partitions=20)
    out = np.concatenate([c.process(mic[i : i + BLOCK], ref[i : i + BLOCK], adapt=True) for i in range(0, len(mic), BLOCK)])
    last = slice(4 * FS, 5 * FS)
    assert _energy_db(mic[last]) - _energy_db(out[last]) > 30.0
    assert c.direct_path_ms() == pytest.approx(700 / 48, abs=0.1)


def test_frozen_filter_does_not_learn():
    rng = np.random.default_rng(1)
    c = CrosstalkCanceller(partitions=4)
    for _ in range(50):
        block = rng.standard_normal(BLOCK)
        c.process(block, block, adapt=False)
    assert not np.any(c._weights)


@pytest.mark.parametrize(
    "name, alone, both",
    [
        ("room 0.3 s, reference 15 ms ahead", 15.0, 12.0),
        ("reverberant room 0.6 s", 14.0, 12.0),
        ("clock drift 50 ppm", 10.0, 10.0),
        ("2 % reference packets lost", 10.0, 10.0),
    ],
)
def test_simulated_room(name, alone, both):
    score = cancel_sim.run_room(cancel_sim.CASES[name])
    assert score.erle_peer_only > alone
    assert score.erle_double_talk > both
    assert abs(score.my_voice_change_db) < 0.5  # my own voice is left alone


def test_unrelated_reference_never_makes_things_louder():
    rng = np.random.default_rng(2)
    c = CrosstalkCanceller(partitions=10)
    mic = rng.standard_normal(3 * FS) * 0.05
    ref = rng.standard_normal(3 * FS) * 0.5
    out = np.concatenate([c.process(mic[i : i + BLOCK], ref[i : i + BLOCK], adapt=True) for i in range(0, len(mic), BLOCK)])
    assert _energy_db(out) < _energy_db(mic) + 1.0


class Feed:
    """Stands in for the JitterBuffer: hands out a prepared reference."""

    def __init__(self, signal):
        self.signal = signal
        self.pos = 0

    def read(self, out):
        out[:] = self.signal[self.pos : self.pos + out.size]
        self.pos += out.size
        return True


def test_reference_path_increases_a_delay_that_is_too_short():
    rng = np.random.default_rng(3)
    seconds = 40
    # Speech-like: its correlated neighbouring samples are what puts the
    # learned peak at the first taps when the reference is late.
    ref = cancel_sim._talker(rng, seconds, True)[0]
    # The reference arrives 60 ms after the bleed it explains has reached this
    # microphone; the path starts with only 20 ms of microphone delay, so the
    # filter would need the future until the delay grows past 60 ms.
    late = int(0.060 * FS)
    mic = np.concatenate([ref[late:], np.zeros(late)]) * 0.1
    path = ReferencePath(delay_ms=20.0, partitions=20)
    feed = Feed(np.concatenate([ref, np.zeros(BLOCK)]))
    measured = None
    for n, i in enumerate(range(0, len(mic) - BLOCK, BLOCK)):
        path.process(mic[i : i + BLOCK].astype(np.float32), feed, adapt=True)
        if n % 500 == 499:  # the app measures every 5 s, off the audio thread
            measured = path.estimate_delay() or measured
    assert measured is not None and measured[0] == pytest.approx(60.0, abs=1.0)
    assert path.delay_ms == pytest.approx(70.0, abs=1.0)  # age + 10 ms margin
    assert path.canceller.erle_db() > 10.0  # and then it cancels
    assert path.learned  # which the window shows as "learned"


def test_reference_path_does_not_grow_the_delay_without_a_reason():
    # Unrelated reference (e.g. headphones, nothing leaks): nothing to cancel,
    # and that alone must not add latency.
    rng = np.random.default_rng(4)
    mic = (rng.standard_normal(30 * FS) * 0.01).astype(np.float32)
    path = ReferencePath(delay_ms=50.0, partitions=20)
    feed = Feed(cancel_sim._talker(rng, 31, True)[0])
    for n, i in enumerate(range(0, len(mic) - BLOCK, BLOCK)):
        path.process(mic[i : i + BLOCK], feed, adapt=True)
        if n % 500 == 499:
            result = path.estimate_delay()
            if result is not None:
                assert result[1] < ReferencePath.MIN_CONFIDENCE  # no clear match
    assert path.delay_ms == 50.0 and path.delay_changes == 0
    assert not path.learned


def test_reference_path_does_not_learn_while_the_microphone_is_louder_than_bleed():
    # The gate's CROSSTALK state lags behind the local voice by a few blocks;
    # the path's own level check keeps those blocks out of the filter.
    rng = np.random.default_rng(5)
    ref = rng.standard_normal(3 * FS).astype(np.float32) * 0.1  # -20 dBFS
    mic = rng.standard_normal(3 * FS).astype(np.float32) * 0.1  # as loud: the local voice
    path = ReferencePath(delay_ms=20.0, partitions=4)
    feed = Feed(np.concatenate([ref, np.zeros(BLOCK, dtype=np.float32)]))
    for i in range(0, len(mic) - BLOCK, BLOCK):
        path.process(mic[i : i + BLOCK], feed, adapt=True)
    assert not np.any(path.canceller._weights)
    # Only the first 2 blocks, while the 20 ms delay line still outputs silence.
    assert path.adapted_blocks == 2 and path.blocked_blocks > 250


def test_a_single_clear_delay_measurement_is_not_enough():
    path = ReferencePath(delay_ms=50.0)
    path._history_blocks = 10_000
    path._learn_blocks = 1_000
    rng = np.random.default_rng(6)
    signal = rng.standard_normal(path._mic_history.size).astype(np.float32)
    path._mic_history[:] = signal
    path._ref_history[:] = signal  # a clear match at lag 0: age = 50 ms
    path.estimate_delay()
    assert path.measured_age_ms is None and path._requested_ms is None
    path._learn_blocks = 1_000
    path.estimate_delay()  # the same age again: now it counts
    assert path.measured_age_ms == pytest.approx(50.0) and path._requested_ms == pytest.approx(60.0)


@pytest.mark.parametrize(
    "name, cancel_db, learned",
    [
        ("option on, learns from the gate", 12.0, True),
        ("option on, flat speech (old sim)", 12.0, True),
        ("option on, headphones (no bleed)", None, False),
    ],
)
def test_option_learns_from_the_real_gate(name, cancel_db, learned):
    chain = cancel_sim.CHAINS[name]
    score = cancel_sim.run_chain(chain)
    gate_alone = cancel_sim.run_chain(cancel_sim.Chain(reference=False, bleed_db=chain.bleed_db, offset_db=chain.offset_db))
    assert (score.learned_s is not None) is learned
    if cancel_db is not None:
        assert score.erle_peer_only > cancel_db
        assert score.measured_age_ms == pytest.approx(chain.age_ms, abs=2.0)
    else:
        assert score.delay_ms == chain.start_delay_ms  # no latency added for nothing
    assert score.leak <= gate_alone.leak + 0.02  # never much worse than the option off
