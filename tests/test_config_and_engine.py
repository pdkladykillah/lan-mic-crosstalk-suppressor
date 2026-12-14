import json
from dataclasses import replace

import numpy as np
import pytest

from lan_mic_suppressor.audio_engine import (
    AudioDeviceError,
    AudioEngine,
    DeviceInfo,
    find_device,
    is_virtual_cable,
    pick_input,
    pick_output,
)
from lan_mic_suppressor.config import AppConfig, load_config, save_config
from lan_mic_suppressor.dsp_gate import GateParams, GateState, SmartGate
from lan_mic_suppressor.network import PeerLink

# ---- config ----


def test_save_and_load_round_trip(tmp_path):
    path = tmp_path / "nested" / "config.json"
    cfg = replace(AppConfig(), peer_ip="192.168.1.20", bleed_offset_db=22.5, suppression_mode="duck")
    save_config(cfg, path)
    assert load_config(path) == cfg
    assert not path.with_suffix(".json.tmp").exists()


def test_missing_or_corrupt_file_gives_defaults(tmp_path):
    assert load_config(tmp_path / "nope.json") == AppConfig()
    bad = tmp_path / "bad.json"
    bad.write_text("{not json", encoding="utf-8")
    assert load_config(bad) == AppConfig()
    bad.write_text("[1, 2]", encoding="utf-8")
    assert load_config(bad) == AppConfig()


def test_load_clamps_and_ignores_unknown_keys(tmp_path):
    path = tmp_path / "config.json"
    path.write_text(
        json.dumps(
            {
                "bleed_offset_db": 999,
                "safety_margin_db": "loud",
                "local_port": 70000,
                "suppression_mode": "explode",
                "local_gate_enabled": "yes",
                "block_size": 256.0,
                "future_option": 1,
            }
        ),
        encoding="utf-8",
    )
    cfg = load_config(path)
    defaults = AppConfig()
    assert cfg.bleed_offset_db == 50.0
    assert cfg.safety_margin_db == defaults.safety_margin_db
    assert cfg.local_port == 65535
    assert cfg.suppression_mode == "mute"
    assert cfg.local_gate_enabled is True
    assert cfg.block_size == 256 and isinstance(cfg.block_size, int)


def test_shared_key_and_calibrated_flag_are_validated(tmp_path):
    path = tmp_path / "config.json"
    path.write_text(json.dumps({"shared_key": "  " + "k" * 300, "calibrated": "yes"}), encoding="utf-8")
    cfg = load_config(path)
    assert cfg.shared_key == "k" * 128  # trimmed and bounded
    assert cfg.calibrated is False
    path.write_text(json.dumps({"shared_key": 42, "calibrated": True}), encoding="utf-8")
    cfg = load_config(path)
    assert cfg.shared_key == "" and cfg.calibrated is True


def test_gate_params_from_config():
    mute = GateParams.from_config(AppConfig())
    assert mute.suppression_gain == 0.0
    duck = GateParams.from_config(replace(AppConfig(), suppression_mode="duck", duck_gain_db=-20.0))
    assert duck.suppression_gain == pytest.approx(0.1)


# ---- device selection ----

OUTPUTS = [
    DeviceInfo(1, "Speakers (Realtek(R) Audio)", 2, 48000.0),
    DeviceInfo(2, "CABLE Input (VB-Audio Virtual Cable)", 2, 48000.0),
]
INPUTS = [
    DeviceInfo(3, "Microphone (USB)", 1, 48000.0),
    DeviceInfo(4, "Microphone Array", 2, 48000.0),
]


def test_find_device_exact_then_substring():
    assert find_device(OUTPUTS, "Speakers (Realtek(R) Audio)").index == 1
    assert find_device(OUTPUTS, "cable input").index == 2
    assert find_device(OUTPUTS, "nothing") is None


def test_output_defaults_to_virtual_cable_and_never_to_speakers():
    assert pick_output(OUTPUTS, None).index == 2
    assert pick_output(OUTPUTS, "Realtek").index == 1  # explicit choice is honoured
    with pytest.raises(AudioDeviceError, match="VB-CABLE"):
        pick_output(OUTPUTS[:1], None)
    with pytest.raises(AudioDeviceError, match="not found"):
        pick_output(OUTPUTS, "Missing")


def test_is_virtual_cable():
    assert is_virtual_cable("CABLE Input (VB-Audio Virtual Cable)")
    assert is_virtual_cable("cable input 16ch")
    assert not is_virtual_cable("Speakers (Realtek(R) Audio)")
    assert not is_virtual_cable(None)


def test_input_defaults_to_system_default():
    assert pick_input(INPUTS, None, 4).index == 4
    assert pick_input(INPUTS, None, None).index == 3
    assert pick_input(INPUTS, "usb", 4).index == 3
    with pytest.raises(AudioDeviceError):
        pick_input([], None, None)


# ---- audio callback, driven by hand (no sound card needed) ----


def test_callback_gates_audio_and_publishes_level():
    link = PeerLink(peer_ip="192.168.1.20")
    engine = AudioEngine(SmartGate(GateParams(lookahead_ms=0.0)), link)
    engine._out_channels = 2

    amplitude = 10.0 ** (-28.0 / 20.0)
    indata = np.full((480, 1), amplitude, dtype=np.float32)
    outdata = np.empty((480, 2), dtype=np.float32)

    # Peer offline -> audio passes through to both channels.
    engine._callback(indata, outdata, 480, None, None)
    np.testing.assert_array_equal(outdata[:, 0], indata[:, 0])
    np.testing.assert_array_equal(outdata[:, 1], indata[:, 0])
    assert link.mailbox.take_max() == pytest.approx(-28.0, abs=0.01)

    # Peer shouting -> muted within a few blocks.
    from lan_mic_suppressor.network import encode_packet
    import time

    for seq in range(5):
        link.handle_datagram(encode_packet(seq, -10.0), "192.168.1.20", time.monotonic())
        engine._callback(indata, outdata, 480, None, None)
    assert engine._gate.snapshot.state is GateState.CROSSTALK
    assert np.all(outdata == 0.0)
    assert engine.xruns == 0 and engine.last_error is None


def test_callback_with_the_reference_option():
    from lan_mic_suppressor.crosstalk_cancel import ReferencePath

    link = PeerLink(peer_ip="192.168.1.20")
    engine = AudioEngine(SmartGate(GateParams(lookahead_ms=0.0)), link)
    engine.reference = ReferencePath(delay_ms=50.0, partitions=4)
    amplitude = 10.0 ** (-28.0 / 20.0)
    indata = np.full((480, 1), amplitude, dtype=np.float32)
    outdata = np.empty((480, 1), dtype=np.float32)

    engine._callback(indata, outdata, 480, None, None)
    sent = link.audio_out.pop()
    np.testing.assert_array_equal(sent, indata[:, 0])  # the raw block goes to the peer
    # The level for the peer is the raw, undelayed one, not the gate's delayed copy.
    assert link.mailbox.take_max() == pytest.approx(-28.0, abs=0.01)
    assert not outdata.any()  # the first 50 ms are the microphone delay
    assert engine.last_error is None

    # A block size the canceller does not support bypasses it.
    small = np.full((256, 1), amplitude, dtype=np.float32)
    engine._callback(small, np.empty((256, 1), dtype=np.float32), 256, None, None)
    assert link.audio_out.pop() is None and engine.last_error is None


def test_controller_switches_the_reference_option(tmp_path):
    from lan_mic_suppressor.app import AppController

    ctl = AppController(replace(AppConfig(), discovery_enabled=False), config_path=tmp_path / "c.json")
    assert ctl.engine.reference is None and not ctl.link.send_audio and ctl.reference_status() is None
    ctl.update(reference_cancel=True)
    assert ctl.engine.reference is not None and ctl.link.send_audio
    status = ctl.reference_status()
    assert status["receiving"] is False and status["delay_ms"] == 50.0 and status["learned"] is False
    # The canceller learns only below the gate's expected bleed: margin - offset.
    assert ctl.engine.reference.max_bleed_db == ctl.cfg.safety_margin_db - ctl.cfg.bleed_offset_db
    ctl.update(bleed_offset_db=24.0)
    assert ctl.engine.reference.max_bleed_db == ctl.cfg.safety_margin_db - 24.0
    ctl.update(block_size=256)  # unsupported block size: switched off
    assert ctl.engine.reference is None and not ctl.link.send_audio
    ctl.update(block_size=480, reference_cancel=False)
    assert ctl.engine.reference is None


def test_callback_survives_an_exception():
    class Broken:
        snapshot = None

        def process(self, *_):
            raise ValueError("boom")

    engine = AudioEngine(Broken())
    outdata = np.ones((480, 1), dtype=np.float32)
    engine._callback(np.zeros((480, 1), dtype=np.float32), outdata, 480, None, "overflow")
    assert np.all(outdata == 0.0)
    assert "boom" in engine.last_error
    assert engine.xruns == 1
