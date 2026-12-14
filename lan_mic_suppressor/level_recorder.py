"""Diagnostics: record the gate's inputs and decisions for a short while.

When the gate misbehaves on real speech, a simulation can miss what real
speech does (it did twice: block-to-block flutter, then the lookahead). This
records, per 10 ms block, exactly what the gate saw and decided: the local
level, the peer's level, the state and the gain. No audio is recorded.
`tools/replay_levels.py` runs the file through any version of the gate.

The audio callback calls `add()`: it only writes into preallocated arrays.
The GUI thread checks `done` and calls `save()`.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np

from . import __version__

BLOCKS_PER_SECOND = 100


class LevelRecorder:
    def __init__(self, seconds: float = 60.0) -> None:
        self.capacity = int(seconds * BLOCKS_PER_SECOND)
        self._data = np.zeros((self.capacity, 4), dtype=np.float32)
        self.count = 0

    @property
    def done(self) -> bool:
        return self.count >= self.capacity

    def add(self, local_db: float, remote_db: float, state: int, gain: float) -> None:
        i = self.count
        if i >= self.capacity:
            return
        row = self._data[i]
        row[0] = local_db
        row[1] = remote_db
        row[2] = state
        row[3] = gain
        self.count = i + 1

    def rows(self) -> np.ndarray:
        """(local_db, remote_db, state, gain) of the blocks recorded so far."""
        return self._data[: self.count].copy()

    def save(self, path: Path, settings: dict) -> Path:
        """CSV with the settings that matter for replaying it as comments on top."""
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        header = ["lan-mic-crosstalk-suppressor level recording, 10 ms per row", f"version={__version__}"]
        header += [f"{key}={value}" for key, value in sorted(settings.items())]
        header.append("local_db,remote_db,state,gain")
        np.savetxt(path, self._data[: self.count], fmt=["%.2f", "%.2f", "%d", "%.4f"], delimiter=",", header="\n".join(header), comments="# ")
        return path


def load_recording(path: Path) -> tuple[np.ndarray, dict]:
    """(rows, settings) of a file written by `LevelRecorder.save`."""
    settings = {}
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if not line.startswith("# "):
            break
        if "=" in line:
            key, _, value = line[2:].partition("=")
            settings[key] = value
    rows = np.loadtxt(path, delimiter=",", comments="#", ndmin=2)
    return rows, settings
