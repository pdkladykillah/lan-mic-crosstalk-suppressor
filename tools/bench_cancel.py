"""Time one CrosstalkCanceller block (10 ms of audio) on this PC.

Usage: .venv\\Scripts\\python.exe tools\\bench_cancel.py
"""

import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from lan_mic_suppressor.crosstalk_cancel import BLOCK, CrosstalkCanceller  # noqa: E402

rng = np.random.default_rng(1)
blocks = (rng.standard_normal((1200, BLOCK)) * 0.05).astype(np.float32)
refs = (rng.standard_normal((1200, BLOCK)) * 0.05).astype(np.float32)
for partitions in (20, 30, 40):
    c = CrosstalkCanceller(partitions=partitions)
    for adapt in (True, False):
        t = []
        for i in range(1200):
            s = time.perf_counter()
            c.process(blocks[i], refs[i], adapt=adapt)
            t.append((time.perf_counter() - s) * 1e6)
        t = np.array(t[100:])
        print(
            f"{partitions} partitions ({c.length_ms:.0f} ms) adapt={adapt!s:5s}: mean {t.mean():6.0f} us  "
            f"p99 {np.percentile(t, 99):6.0f} us  max {t.max():6.0f} us  ({t.mean() / 100:.1f}% of one core)"
        )
