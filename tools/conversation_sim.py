"""Two people talking next to each other, at the level of 10 ms blocks.

Used by tests/test_conversation.py and runnable as a report:

    .venv\\Scripts\\python.exe tools\\conversation_sim.py

Model (all levels in dB of block RMS):
- Each person talks in syllables of 80-250 ms separated by gaps of 40-160 ms,
  in phrases of 1-3 s with pauses of 0.3-1.2 s. Syllable level varies by
  +-4 dB around the person's speaking level.
- Each microphone hears its own person, the other person `bleed_db` quieter,
  and its own noise floor; the three add as power.
- This PC learns the peer's level `network_blocks` blocks late (send interval
  plus network), as the real UDP link does.

The model is a stand-in for real recordings: it reproduces the timing
structure of speech (syllables and gaps), not its spectrum.
"""

from __future__ import annotations

import random
import sys
from dataclasses import dataclass
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from lan_mic_suppressor.dsp_gate import GateParams, SmartGate  # noqa: E402

BLOCK = 480  # 10 ms at 48 kHz
QUIET = -200.0  # "no sound" before adding the noise floor


def _speech(rng: random.Random, blocks: int, level_db: float, flutter_db: float = 0.0) -> np.ndarray:
    """Per-block level of one talker who talks the whole time (with natural gaps).

    `flutter_db`: random change of the level from one 10 ms block to the next
    inside a syllable, as real speech has; 0 keeps each syllable flat.
    """
    out = np.full(blocks, QUIET)
    i = 0
    while i < blocks:
        phrase_end = i + rng.randint(100, 300)
        while i < min(phrase_end, blocks):
            syllable = rng.randint(8, 25)
            out[i : i + syllable] = level_db + rng.uniform(-4.0, 4.0)
            if flutter_db:
                out[i : i + syllable] += np.array([rng.uniform(-flutter_db, flutter_db) for _ in range(len(out[i : i + syllable]))])
            i += syllable + rng.randint(4, 16)
        i += rng.randint(30, 120)  # pause between phrases
    return out


def _add_db(*levels: np.ndarray) -> np.ndarray:
    return 10.0 * np.log10(sum(10.0 ** (level / 10.0) for level in levels))


@dataclass(frozen=True)
class Scene:
    seconds: float = 60.0
    me_talks: bool = True
    peer_talks: bool = True
    me_db: float = -18.0
    peer_db: float = -18.0
    bleed_db: float = 18.0  # how much quieter the peer is on my mic
    peer_hears_me_db: float | None = None  # the other direction; None = same as bleed_db
    noise_db: float = -62.0
    network_blocks: int = 2
    flutter_db: float = 0.0  # block-to-block level change inside syllables
    seed: int = 7


@dataclass(frozen=True)
class Result:
    chopped: float  # share of my speech blocks with gain < 0.5
    syllables_hit: float  # share of my syllables with at least one closed block
    leaked: float  # share of peer-only blocks with gain >= 0.5


def _runs(mask: np.ndarray) -> list[tuple[int, int]]:
    """(start, end) of each run of True values."""
    edges = np.diff(np.concatenate([[0], mask.astype(np.int8), [0]]))
    return list(zip(np.flatnonzero(edges == 1), np.flatnonzero(edges == -1)))


def run_scene(scene: Scene, params: GateParams, gate_factory=SmartGate) -> Result:
    rng = random.Random(scene.seed)
    blocks = int(scene.seconds * 100)
    me = _speech(rng, blocks, scene.me_db, scene.flutter_db) if scene.me_talks else np.full(blocks, QUIET)
    peer = _speech(rng, blocks, scene.peer_db, scene.flutter_db) if scene.peer_talks else np.full(blocks, QUIET)
    noise = np.full(blocks, scene.noise_db)
    my_mic = _add_db(me, peer - scene.bleed_db, noise)
    back = scene.bleed_db if scene.peer_hears_me_db is None else scene.peer_hears_me_db
    peer_mic = _add_db(peer, me - back, noise)
    remote = np.concatenate([np.full(scene.network_blocks, -120.0), peer_mic[: blocks - scene.network_blocks]])

    # The gate measures each block undelayed and applies its gain to audio
    # `lookahead` blocks older, as in the app (Lookahead, default 10 ms).
    # Up to 2026-12-13 this ran with no lookahead, which made every rule that
    # needs more than one block of evidence look worse than it is.
    lookahead = int(round(params.lookahead_ms / 10.0))
    gate = gate_factory(params)
    gains = np.empty(blocks)
    for i in range(blocks):
        block = np.full(BLOCK, 10.0 ** (my_mic[i] / 20.0), dtype=np.float32)
        gate.process(block, float(remote[i]))
        gains[i] = gate.snapshot.gain
    if lookahead:
        gains = np.concatenate([gains[lookahead:], np.full(lookahead, gains[-1])])  # gain that block i of audio got

    speaking = me > QUIET
    peer_only = (peer > QUIET) & ~speaking
    open_ = gains >= 0.5
    syllables = _runs(speaking)
    hit = sum(1 for start, end in syllables if not open_[start:end].all())
    return Result(
        chopped=float(np.mean(~open_[speaking])) if speaking.any() else 0.0,
        syllables_hit=hit / len(syllables) if syllables else 0.0,
        leaked=float(np.mean(open_[peer_only])) if peer_only.any() else 0.0,
    )


SCENES = {
    "both talk": Scene(),
    "both talk, I am 6 dB quieter": Scene(me_db=-24.0),
    "only the peer talks": Scene(me_talks=False),
    "only I talk": Scene(peer_talks=False),
}


def report(params: GateParams, gate_factory=SmartGate, label: str = "") -> None:
    print(f"--- {label or 'current gate'} ---")
    for name, scene in SCENES.items():
        r = run_scene(scene, params, gate_factory)
        print(f"{name:30s} my speech cut {r.chopped * 100:5.1f} %  syllables hit {r.syllables_hit * 100:5.1f} %  peer leaked {r.leaked * 100:5.1f} %")


if __name__ == "__main__":
    report(GateParams())
    report(GateParams(hold_ms=0.0), label="same gate, Hold Time 0")
