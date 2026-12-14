from dataclasses import replace

import numpy as np
import pytest

from lan_mic_suppressor import troubleshoot as tr
from lan_mic_suppressor.config import AppConfig
from lan_mic_suppressor.dsp_gate import GateState

CFG = replace(AppConfig(), bleed_offset_db=18.0, remote_threshold_db=-35.0, local_threshold_db=-45.0)
BLOCKS = int(tr.TOTAL_SECONDS * tr.BLOCKS_PER_SECOND)
PEER = slice(0, int(tr.PEER_SECONDS * tr.BLOCKS_PER_SECOND))
ME = slice(int((tr.PEER_SECONDS + tr.SWITCH_SECONDS) * tr.BLOCKS_PER_SECOND), BLOCKS)


def recording(*, peer_db=-20.0, bleed_db=18.0, peer_gain=0.0, me_db=-15.0, me_gain=1.0, me_state=GateState.OPEN):
    """Rows (local, remote, state, gain): the peer talks alone, then me, with syllables and gaps."""
    rows = np.zeros((BLOCKS, 4), dtype=np.float32)
    rows[:, 0] = -70.0  # quiet room
    rows[:, 1] = -70.0
    rows[:, 2] = GateState.LOCAL_GATE
    rows[:, 3] = 0.0
    talking = (np.arange(BLOCKS) // 20) % 3 != 2  # 200 ms on, 100 ms gap
    peer = np.zeros(BLOCKS, dtype=bool)
    peer[PEER] = talking[PEER]
    rows[peer, 1] = peer_db
    rows[peer, 0] = peer_db - bleed_db
    rows[peer, 2] = GateState.CROSSTALK
    rows[peer, 3] = peer_gain
    me = np.zeros(BLOCKS, dtype=bool)
    me[ME] = talking[ME]
    rows[me, 0] = me_db
    rows[me, 1] = me_db - 25.0  # the other PC hears me faintly
    rows[me, 2] = me_state
    rows[me, 3] = me_gain
    return rows


def keys(findings):
    return [f.key for f in findings]


def test_a_working_gate_passes_both_steps():
    findings = tr.analyse(recording(), CFG, xruns=0)
    assert keys(findings) == ["trouble.peer_blocked", "trouble.me_passes"]
    assert all(f.ok for f in findings)


def test_leak_with_a_wrong_bleed_offset_offers_the_measured_one():
    cfg = replace(CFG, bleed_offset_db=30.0)
    findings = tr.analyse(recording(bleed_db=12.0, peer_gain=1.0), cfg, xruns=0)
    first = findings[0]
    assert first.key == "trouble.peer_leaks_offset" and not first.ok
    assert first.fix.changes == {"bleed_offset_db": pytest.approx(12.0), "calibrated": True}


def test_leak_with_the_right_offset_offers_a_larger_margin():
    findings = tr.analyse(recording(peer_gain=1.0), CFG, xruns=0)
    assert findings[0].key == "trouble.peer_leaks"
    assert findings[0].fix.changes == {"safety_margin_db": CFG.safety_margin_db + tr.MARGIN_STEP_DB}


def test_nothing_from_the_other_person_cannot_be_judged():
    findings = tr.analyse(recording(peer_db=-50.0), CFG, xruns=0)
    assert findings[0].key == "trouble.peer_not_heard" and findings[0].fix is None


def test_my_voice_taken_for_bleed():
    rows = recording(me_gain=0.0, me_state=GateState.CROSSTALK)
    findings = tr.analyse(rows, replace(CFG, bleed_offset_db=30.0), xruns=0)
    me = findings[-1]
    assert me.key == "trouble.me_cut_crosstalk"
    assert me.fix is not None and me.fix.changes["bleed_offset_db"] == pytest.approx(18.0)


def test_my_voice_cut_by_the_noise_gate_lowers_it_and_stops_auto_tuning():
    cfg = replace(CFG, local_threshold_db=-14.0, auto_tune=True)
    findings = tr.analyse(recording(me_gain=0.0, me_state=GateState.LOCAL_GATE), cfg, xruns=0)
    me = findings[-1]
    assert me.key == "trouble.me_cut_threshold"
    assert me.fix.changes == {"local_threshold_db": -25.0, "auto_tune": False}


def test_a_silent_microphone_is_reported():
    findings = tr.analyse(recording(me_db=-70.0), CFG, xruns=0)
    assert findings[-1].key == "trouble.me_not_heard"


def test_dropouts_are_reported():
    assert keys(tr.analyse(recording(), CFG, xruns=12))[-1] == "trouble.xruns"


@pytest.mark.parametrize(
    "state, key",
    [
        (dict(running=False), "trouble.engine_stopped"),
        (dict(online=False), "trouble.peer_offline"),
        (dict(auth_mismatch=True), "trouble.key_mismatch"),
    ],
)
def test_connection_problems_stop_the_check(state, key):
    args = dict(running=True, online=True, auth_mismatch=False, output_is_cable=True, reference=None, reference_give_up_s=60.0)
    result = tr.check_connection(**{**args, **state})
    assert result.stop and keys(result.findings) == [key]


def test_connection_reports_output_and_the_experimental_option():
    reference = dict(receiving=True, learned=False, learned_s=90.0, erle_db=1.0)
    result = tr.check_connection(
        running=True, online=True, auth_mismatch=False, output_is_cable=False, reference=reference, reference_give_up_s=60.0
    )
    assert not result.stop
    assert keys(result.findings) == ["trouble.connected", "trouble.output_not_cable", "trouble.reference_not_learned"]
    assert result.findings[-1].fix.changes == {"reference_cancel": False}


def test_controller_runs_the_check_without_saving_it_as_a_level_recording(tmp_path, monkeypatch):
    from pathlib import Path

    from lan_mic_suppressor.app import AppController

    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    ctl = AppController(replace(AppConfig(), discovery_enabled=False), config_path=tmp_path / "c.json")
    monkeypatch.setattr(type(ctl.engine), "running", property(lambda self: True))
    assert ctl.start_troubleshoot()
    assert not ctl.start_level_recording()  # one recording at a time
    probe = ctl.engine.recorder
    for row in recording():
        probe.add(*row)
    assert ctl.poll() == []  # not saved as a "levels" file
    findings, path = ctl.finish_troubleshoot()
    assert keys(findings) == ["trouble.peer_blocked", "trouble.me_passes"]
    assert path is not None and Path(path).name.startswith("check-") and Path(path).exists()
    assert ctl.engine.recorder is None and ctl.troubleshoot_progress() is None

    ctl.apply_fix({"bleed_offset_db": 12.5, "calibrated": True})
    assert ctl.cfg.bleed_offset_db == 12.5 and ctl.cfg.calibrated
    ctl.apply_fix({"local_threshold_db": -50.0, "auto_tune": False})
    assert ctl.cfg.local_threshold_db == -50.0 and not ctl.cfg.auto_tune
