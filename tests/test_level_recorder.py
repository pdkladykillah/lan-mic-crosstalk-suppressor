import subprocess
import sys
from dataclasses import replace
from pathlib import Path

import numpy as np

from lan_mic_suppressor.audio_engine import AudioEngine
from lan_mic_suppressor.config import AppConfig
from lan_mic_suppressor.dsp_gate import GateParams, SmartGate
from lan_mic_suppressor.level_recorder import LevelRecorder, load_recording

ROOT = Path(__file__).resolve().parent.parent


def test_recorder_fills_then_stops_and_round_trips(tmp_path):
    rec = LevelRecorder(seconds=0.03)
    for i in range(5):
        rec.add(-30.0 - i, -10.0, 2, 0.0)
    assert rec.done and rec.count == 3
    path = rec.save(tmp_path / "levels.csv", {"bleed_offset_db": 18.0, "local_gate_enabled": True})
    rows, settings = load_recording(path)
    assert rows.shape == (3, 4)
    assert rows[0].tolist() == [-30.0, -10.0, 2.0, 0.0]
    assert settings["bleed_offset_db"] == "18.0" and "version" in settings


def test_callback_feeds_the_recorder():
    engine = AudioEngine(SmartGate(GateParams(lookahead_ms=0.0)))
    engine.recorder = LevelRecorder(seconds=1.0)
    block = np.full((480, 1), 10 ** (-30 / 20), dtype=np.float32)
    engine._callback(block, np.empty((480, 1), dtype=np.float32), 480, None, None)
    assert engine.recorder.count == 1
    assert abs(engine.recorder._data[0, 0] - -30.0) < 0.01


def test_controller_saves_a_finished_recording(tmp_path, monkeypatch):
    from lan_mic_suppressor.app import AppController

    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    ctl = AppController(replace(AppConfig(), discovery_enabled=False), config_path=tmp_path / "c.json")
    assert not ctl.start_level_recording()  # engine not running
    ctl.engine.recorder = LevelRecorder(seconds=0.01)
    ctl.engine.recorder.add(-30.0, -10.0, 2, 0.0)
    events = ctl.poll()
    assert events[0][0] == "recording_saved"
    saved = Path(events[0][1]["path"])
    assert saved.is_file() and saved.parent == tmp_path / "Documents" / "LanMicSuppressor"
    assert ctl.engine.recorder is None


def test_replay_tool_runs_on_a_recording(tmp_path):
    rec = LevelRecorder(seconds=2.0)
    for i in range(200):
        rec.add(-36.0 if i % 20 < 12 else -62.0, -18.0 if i % 20 < 12 else -65.0, 0, 1.0)
    path = rec.save(tmp_path / "levels.csv", {"bleed_offset_db": 18.0, "safety_margin_db": 4.0, "lookahead_ms": 10.0})
    out = subprocess.run([sys.executable, str(ROOT / "tools" / "replay_levels.py"), str(path), "v0.4.0"], capture_output=True, text=True, cwd=ROOT)
    assert out.returncode == 0, out.stderr
    assert "v0.4.0" in out.stdout and "looks like bleed only" in out.stdout
