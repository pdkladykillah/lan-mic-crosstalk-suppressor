"""Run a level recording (Help > Record levels) through the gate of any version.

Usage:
    .venv\\Scripts\\python.exe tools\\replay_levels.py RECORDING.csv [REV ...]

REV is a git revision such as v0.4.0 (default: v0.4.0 and the working tree).
For each, prints how much of the time the gate was closed, closed while the
peer was loud, and open while only bleed was likely (local at or below the
expected bleed of the recorded Bleed Offset), with the recording's own
decisions for comparison.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from lan_mic_suppressor import dsp_gate  # noqa: E402
from lan_mic_suppressor.level_recorder import load_recording  # noqa: E402

GATE_FIELDS = (
    "bleed_offset_db", "safety_margin_db", "remote_threshold_db", "local_threshold_db",
    "hold_ms", "release_ms", "attack_ms", "local_hold_ms", "lookahead_ms",
)


def _gate_module(rev: str | None):
    if rev is None:
        return dsp_gate
    src = subprocess.run(["git", "-C", str(ROOT), "show", f"{rev}:lan_mic_suppressor/dsp_gate.py"], capture_output=True, text=True, check=True).stdout
    namespace: dict = {}
    exec(compile(src.replace("from .constants import", "from lan_mic_suppressor.constants import"), f"dsp_gate@{rev}", "exec"), namespace)  # this repository's own history
    return type("GateModule", (), namespace)


def replay(rows: np.ndarray, settings: dict, rev: str | None) -> np.ndarray:
    module = _gate_module(rev)
    fields = {k: float(settings[k]) for k in GATE_FIELDS if k in settings}
    fields["local_gate_enabled"] = settings.get("local_gate_enabled", "True") == "True"
    fields = {k: v for k, v in fields.items() if k in module.GateParams.__dataclass_fields__}
    gate = module.SmartGate(module.GateParams(**fields))
    gains = np.empty(len(rows))
    for i, (local_db, remote_db, _state, _gain) in enumerate(rows):
        gate.process(np.full(480, 10 ** (local_db / 20), dtype=np.float32), float(remote_db))
        gains[i] = gate.snapshot.gain
    return gains


def summary(label: str, gains: np.ndarray, rows: np.ndarray, settings: dict) -> str:
    local, remote = rows[:, 0], rows[:, 1]
    offset = float(settings.get("bleed_offset_db", 18))
    margin = float(settings.get("safety_margin_db", 4))
    threshold = float(settings.get("remote_threshold_db", -35))
    peer_loud = remote > threshold
    bleed_like = peer_loud & (local <= remote - offset + margin)
    closed = gains < 0.5
    return (
        f"{label:14s} closed {closed.mean() * 100:5.1f} % of the time | peer loud: closed {closed[peer_loud].mean() * 100 if peer_loud.any() else 0:5.1f} % | "
        f"looks like bleed only: open {(~closed[bleed_like]).mean() * 100 if bleed_like.any() else 0:5.1f} %"
    )


def main() -> int:
    path = Path(sys.argv[1])
    revs = sys.argv[2:] or ["v0.4.0", None]
    rows, settings = load_recording(path)
    print(f"{path.name}: {len(rows) / 100:.0f} s, recorded by version {settings.get('version', '?')}")
    print(summary("as recorded", rows[:, 3], rows, settings))
    for rev in revs:
        print(summary(rev or "working tree", replay(rows, settings, rev), rows, settings))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
