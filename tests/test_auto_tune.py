import random

import pytest

from lan_mic_suppressor.auto_tune import (
    BLEED_MIN_WINDOWS,
    FLOOR_MIN_SAMPLES,
    UPDATE_INTERVAL_S,
    WINDOW_SAMPLES,
    AutoTuner,
    percentile,
)

THRESHOLD = -35.0
CURRENT = {"bleed_offset_db": 18.0, "local_threshold_db": -45.0, "remote_threshold_db": -35.0}


def quiet(tuner, seconds, local_floor=-62.0, remote_floor=-65.0, rng=None):
    rng = rng or random.Random(1)
    for _ in range(int(seconds * 100)):
        tuner.add(remote_floor + rng.uniform(-2, 2), local_floor + rng.uniform(-2, 2), THRESHOLD)


def speech(tuner, windows, bleed_db, double_talk=0.0, local_floor=-62.0, rng=None):
    """Peer talking at about -15 dB. In `double_talk` of the windows the local
    user talks too, so the local level is well above the bleed. A microphone
    never reads below its own noise floor."""
    rng = rng or random.Random(2)
    for _ in range(windows):
        remote = -15.0 + rng.uniform(-3, 3)
        if rng.random() < double_talk:
            local = remote - bleed_db + rng.uniform(8, 20)
        else:
            local = remote - bleed_db + rng.gauss(0, 1.0)
        for i in range(WINDOW_SAMPLES):
            noise = local_floor + rng.uniform(-2, 2)
            tuner.add(remote - (0 if i == 5 else 6), max(local - (0 if i == 5 else 6), noise), THRESHOLD)


def test_percentile():
    assert percentile([1, 2, 3, 4, 5], 0.5) == 3
    assert percentile([0, 10], 0.75) == 7.5


def test_needs_data_before_proposing():
    tuner = AutoTuner()
    assert tuner.proposal(CURRENT, now=0.0) == {}
    quiet(tuner, FLOOR_MIN_SAMPLES / 100 - 1)
    assert tuner.local_floor() is None


def test_noise_floors_set_both_thresholds():
    tuner = AutoTuner()
    quiet(tuner, 20)
    est = tuner.estimates()
    assert est.local_floor_db == pytest.approx(-63.6, abs=0.5)
    targets = tuner.targets()
    assert targets["local_threshold_db"] == pytest.approx(est.local_floor_db + 8.0)
    assert targets["remote_threshold_db"] == pytest.approx(est.remote_floor_db + 12.0)
    assert "bleed_offset_db" not in targets  # the peer never talked


def test_thresholds_are_clamped():
    tuner = AutoTuner()
    quiet(tuner, 20, local_floor=-20.0, remote_floor=-95.0)
    targets = tuner.targets()
    assert targets["local_threshold_db"] == -20.0
    assert targets["remote_threshold_db"] == -60.0


@pytest.mark.parametrize("double_talk, tolerance", [(0.0, 1.0), (0.3, 1.5)])
def test_bleed_estimate(double_talk, tolerance):
    tuner = AutoTuner()
    quiet(tuner, 15)
    speech(tuner, 300, bleed_db=18.0, double_talk=double_talk)
    est = tuner.estimates()
    assert est.bleed_windows >= BLEED_MIN_WINDOWS
    assert est.bleed_offset_db == pytest.approx(18.0, abs=tolerance)


def test_bleed_below_the_noise_floor_teaches_nothing():
    tuner = AutoTuner()
    quiet(tuner, 15)
    speech(tuner, 200, bleed_db=60.0)  # -15 - 60 = -75 dB, under the -62 dB floor
    assert tuner.estimates().bleed_windows == 0


def test_steps_are_small_and_rate_limited():
    tuner = AutoTuner()
    quiet(tuner, 15)
    speech(tuner, 300, bleed_db=25.0)
    first = tuner.proposal(CURRENT, now=100.0)
    assert first["bleed_offset_db"] == 18.5  # one 0.5 dB step toward ~25
    assert abs(first["local_threshold_db"] - CURRENT["local_threshold_db"]) <= 1.0
    assert tuner.proposal({**CURRENT, **first}, now=100.0 + UPDATE_INTERVAL_S - 1) == {}
    second = tuner.proposal({**CURRENT, **first}, now=100.0 + UPDATE_INTERVAL_S)
    assert second["bleed_offset_db"] == 19.0


def test_reset_bleed():
    tuner = AutoTuner()
    quiet(tuner, 15)
    speech(tuner, 100, bleed_db=18.0)
    tuner.reset_bleed()
    assert tuner.estimates().bleed_offset_db is None
