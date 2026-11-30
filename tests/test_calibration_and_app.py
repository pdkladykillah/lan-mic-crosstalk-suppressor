import json
import socket
import time
from dataclasses import replace

import pytest

from lan_mic_suppressor import app as app_module
from lan_mic_suppressor.app import AppController, describe_bind_error
from lan_mic_suppressor.calibration import collect_samples, compute_bleed_offset
from lan_mic_suppressor.config import AppConfig
from lan_mic_suppressor.constants import SILENCE_DB
from lan_mic_suppressor.dsp_gate import GateSnapshot, GateState
from lan_mic_suppressor.network import derive_key

# ---- calibration ----


def speech(remote_db: float, local_db: float, windows: int) -> list[tuple[float, float]]:
    """`windows` x 100 ms where each window peaks at the given levels."""
    one = [(remote_db - 15.0, local_db - 15.0)] * 9 + [(remote_db, local_db)]
    return one * windows


def test_offset_is_peer_minus_local_as_in_spec_example():
    result = compute_bleed_offset(speech(-10.0, -28.0, 30))
    assert result.ok
    assert result.bleed_offset_db == 18.0
    assert result.active_windows == 30
    assert result.peak_remote_db == -10.0


def test_silent_stretches_are_ignored():
    # Pauses: peer at -70 dB while the local mic sits on its -55 dB noise floor.
    samples = speech(-10.0, -28.0, 15) + [(-70.0, -55.0)] * 300 + speech(-12.0, -30.0, 15)
    result = compute_bleed_offset(samples)
    assert result.ok and result.bleed_offset_db == 18.0
    assert result.active_windows == 30


def test_median_resists_a_few_local_noises():
    samples = speech(-10.0, -28.0, 20) + speech(-10.0, -5.0, 3)  # local cough
    assert compute_bleed_offset(samples).bleed_offset_db == 18.0


def test_peak_alignment_tolerates_network_lag():
    # Local peak lands 3 samples after the peer's peak inside each window.
    window = [(-30.0, -50.0)] * 10
    window[2] = (-10.0, -50.0)
    window[5] = (-30.0, -28.0)
    assert compute_bleed_offset(window * 20).bleed_offset_db == 18.0


@pytest.mark.parametrize(
    "samples, fragment",
    [
        ([], "No audio"),
        ([(SILENCE_DB, -60.0)] * 500, "Nothing received"),
        (speech(-45.0, -60.0, 30), "too quiet"),
        (speech(-10.0, -28.0, 3) + [(-70.0, -55.0)] * 400, "Not enough"),
        (speech(-20.0, -10.0, 30), "Stay silent"),
    ],
)
def test_calibration_failures_explain_themselves(samples, fragment):
    result = compute_bleed_offset(samples)
    assert not result.ok and result.bleed_offset_db is None
    assert fragment in result.message


def test_offset_is_capped_at_slider_maximum():
    result = compute_bleed_offset(speech(0.0, -70.0, 30))
    assert result.ok and result.bleed_offset_db == 50.0
    assert result.capped and "maximum" in result.message
    assert not compute_bleed_offset(speech(-10.0, -28.0, 30)).capped


def test_collect_samples_rate_and_early_stop():
    snap = GateSnapshot(GateState.OPEN, -28.0, -10.0, -24.0, 1.0)
    samples = collect_samples(lambda: snap, duration_s=0.3, interval_s=0.01)
    assert 20 <= len(samples) <= 31
    assert samples[0] == (-10.0, -28.0)  # (remote, local)
    assert collect_samples(lambda: snap, duration_s=5.0, should_stop=lambda: True) == []


# ---- controller ----


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@pytest.fixture
def controller(tmp_path):
    cfg = replace(AppConfig(), local_port=free_port(), discovery_enabled=False)
    ctl = AppController(cfg, config_path=tmp_path / "config.json", bind_ip="127.0.0.1")
    yield ctl
    ctl.shutdown()


def test_typing_a_peer_ip_forgets_the_discovered_name(controller):
    controller.update(peer_ip="192.168.1.20", peer_name="LAPTOP")
    assert controller.cfg.peer_name == "LAPTOP"
    controller.update(peer_ip="192.168.1.30")
    assert controller.cfg.peer_name == ""


def test_poll_applies_tuner_proposals_only_while_auto_is_on(controller):
    controller._proposals.put({"bleed_offset_db": 20.0})
    assert controller.poll() == [("tuned", {"bleed_offset_db": 20.0})]
    assert controller.cfg.bleed_offset_db == 20.0
    controller.update(auto_tune=False)
    controller._proposals.put({"bleed_offset_db": 25.0})
    assert controller.poll() == []
    assert controller.cfg.bleed_offset_db == 20.0


def test_calibration_resets_the_bleed_learner(controller):
    controller.tuner._diffs.extend([10.0] * 60)
    controller.apply_calibration(22.0, calibrated=True)
    assert controller.cfg.bleed_offset_db == 22.0 and controller.cfg.calibrated
    assert controller.tuner.estimates().bleed_windows == 0


def test_controllers_pair_through_discovery(tmp_path):
    """Two controllers on loopback find each other and pair without a typed IP."""
    ports = [free_port(), free_port()]
    disc = [free_port(), free_port()]
    controllers = []
    for i in range(2):
        cfg = replace(AppConfig(), local_port=ports[i])
        controllers.append(
            AppController(
                cfg,
                config_path=tmp_path / f"c{i}.json",
                bind_ip="127.0.0.1",
                discovery_port=disc[i],
                discovery_targets=[("127.0.0.1", disc[1 - i])],
            )
        )
    try:
        for ctl in controllers:
            assert ctl.start_network()
        deadline = time.monotonic() + 6.0
        events = [[], []]
        while time.monotonic() < deadline and not all(events):
            for i, ctl in enumerate(controllers):
                events[i] += ctl.poll()
            time.sleep(0.1)
        for i, ctl in enumerate(controllers):
            assert events[i] and events[i][0][0] == "paired"
            assert ctl.cfg.peer_ip == "127.0.0.1"
            assert ctl.cfg.peer_port == ports[1 - i]
            assert ctl.cfg.peer_name  # this PC's name, announced by the other controller
    finally:
        for ctl in controllers:
            ctl.shutdown()


def test_update_applies_gate_params_live(controller):
    controller.update(bleed_offset_db=30.0, suppression_mode="duck", duck_gain_db=-20.0)
    params = controller.gate._params
    assert params.bleed_offset_db == 30.0
    assert params.suppression_gain == pytest.approx(0.1)
    assert controller.dirty


def test_update_clamps_and_ignores_no_ops(controller):
    controller.update(bleed_offset_db=AppConfig().bleed_offset_db)
    assert not controller.dirty
    controller.update(bleed_offset_db=999.0)
    assert controller.cfg.bleed_offset_db == 50.0


def test_update_peer_and_rebind_local_port(controller):
    assert controller.start_network()
    controller.update(peer_ip="127.0.0.1", peer_port=40001)
    assert controller.link._peer == ("127.0.0.1", 40001)

    new_port = free_port()
    controller.update(local_port=new_port)
    assert controller.network_error is None
    assert controller.link.local_port == new_port


def test_port_in_use_is_reported_not_raised(controller):
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as squatter:
        squatter.bind(("127.0.0.1", 0))
        controller.update(local_port=squatter.getsockname()[1])
        port = squatter.getsockname()[1]
        assert not controller.start_network(fallback=False)
        # Says what happened and what to do, without the raw OS error text.
        assert f"UDP port {port} is already in use" in controller.network_error
        assert "UDP ports" in controller.network_error
        assert "WinError" not in controller.network_error


def test_blocked_port_at_start_falls_back_and_says_so(tmp_path, monkeypatch):
    fallback = free_port()
    monkeypatch.setattr(app_module, "FALLBACK_LEVEL_PORTS", (fallback,))
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as squatter:
        squatter.bind(("127.0.0.1", 0))
        taken = squatter.getsockname()[1]
        cfg = replace(AppConfig(), local_port=taken, discovery_enabled=False)
        ctl = AppController(cfg, config_path=tmp_path / "c.json", bind_ip="127.0.0.1")
        try:
            assert ctl.start_network()
            assert ctl.network_error is None
            assert ctl.cfg.local_port == fallback == ctl.link.local_port
            assert ctl.poll() == [("port_changed", {"old": taken, "new": fallback})]
        finally:
            ctl.shutdown()


def test_other_bind_errors_keep_the_os_reason():
    message = describe_bind_error(50505, OSError(99999, "Something odd"))
    assert message == "Cannot open UDP port 50505: Something odd"


def test_update_changes_shared_key(controller):
    assert controller.link._key is None
    controller.update(shared_key="  hello  ")
    assert controller.cfg.shared_key == "hello"
    assert controller.link._key == derive_key("hello")
    controller.update(shared_key="")
    assert controller.link._key is None


def test_controller_starts_with_the_saved_key(tmp_path):
    cfg = replace(AppConfig(), local_port=free_port(), shared_key="k", discovery_enabled=False)
    ctl = AppController(cfg, config_path=tmp_path / "config.json", bind_ip="127.0.0.1")
    assert ctl.link._key == derive_key("k")
    ctl.shutdown()


def test_save_and_shutdown_persist_config(controller):
    controller.update(peer_ip="192.168.1.20")
    path = controller.save()
    assert json.loads(path.read_text(encoding="utf-8"))["peer_ip"] == "192.168.1.20"
    assert not controller.dirty

    controller.update(hold_ms=300.0)
    controller.shutdown()
    assert json.loads(path.read_text(encoding="utf-8"))["hold_ms"] == 300.0
