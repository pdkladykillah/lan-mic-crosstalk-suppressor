"""Measure how long SmartGate.process() takes per block.

Usage: python tools/bench_gate.py
"""

import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from lan_mic_suppressor.dsp_gate import GateParams, SmartGate  # noqa: E402

FS = 48000
BLOCK = 480
BLOCKS = 20000


def main() -> None:
    gate = SmartGate(GateParams())
    rng = np.random.default_rng(0)
    quiet = (rng.standard_normal(BLOCK) * 0.03).astype(np.float32)
    gate.process(quiet, -120.0)

    durations = np.empty(BLOCKS)
    for i in range(BLOCKS):
        # Toggle the peer every 50 blocks so ramps (the slow path) are exercised.
        remote_db = -10.0 if (i // 50) % 2 else -120.0
        start = time.perf_counter()
        gate.process(quiet, remote_db)
        durations[i] = time.perf_counter() - start

    block_s = BLOCK / FS
    mean, p99, worst = durations.mean(), np.percentile(durations, 99), durations.max()
    print(f"block = {BLOCK} samples ({block_s * 1e3:.0f} ms), {BLOCKS} blocks")
    print(f"mean  {mean * 1e6:7.1f} us  ({mean / block_s * 100:.3f}% of one core)")
    print(f"p99   {p99 * 1e6:7.1f} us")
    print(f"max   {worst * 1e6:7.1f} us")


if __name__ == "__main__":
    main()
