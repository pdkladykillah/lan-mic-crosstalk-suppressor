"""Simulated room for the experimental crosstalk canceller.

Usage: .venv\\Scripts\\python.exe tools\\cancel_sim.py

Two talkers, two microphones. Each microphone hears its own talker, the other
talker through a room impulse response (direct sound after `direct_ms`, then
an exponentially decaying tail), and noise. The canceller gets this PC's
microphone and the other PC's raw microphone as reference, with the reference
leading by `lead_ms` (what the engine's microphone delay arranges). Optional:
sound-card clock drift between the two PCs, with the jitter buffer's
one-sample corrections, and lost reference packets.

Speech is stood in for by coloured noise under a syllable envelope; adaptive
filters care about spectrum and timing, which this keeps.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from lan_mic_suppressor.crosstalk_cancel import BLOCK, CrosstalkCanceller  # noqa: E402

FS = 48_000


def _talker(rng: np.random.Generator, seconds: float, active: bool) -> tuple[np.ndarray, np.ndarray]:
    """(signal, per-sample activity) of one talker: syllables, gaps, phrases."""
    n = int(seconds * FS)
    if not active:
        return np.zeros(n), np.zeros(n, dtype=bool)
    env = np.zeros(n)
    i = 0
    while i < n:
        phrase_end = i + int(rng.uniform(1.0, 3.0) * FS)
        while i < min(phrase_end, n):
            length = int(rng.uniform(0.08, 0.25) * FS)
            env[i : i + length] = 10 ** (rng.uniform(-4, 4) / 20)
            i += length + int(rng.uniform(0.04, 0.16) * FS)
        i += int(rng.uniform(0.3, 1.2) * FS)
    kernel = np.hanning(int(0.01 * FS))
    env = np.convolve(env, kernel / kernel.sum(), mode="same")
    white = rng.standard_normal(n)
    # Speech-like spectrum: most energy below 1 kHz, falling about 6 dB/octave above.
    spectrum = np.fft.rfft(white)
    freqs = np.fft.rfftfreq(n, 1 / FS)
    spectrum /= np.sqrt(1.0 + (freqs / 800.0) ** 2)
    spectrum[freqs < 80] = 0.0
    voice = np.fft.irfft(spectrum, n=n)
    voice *= env
    voice *= 10 ** (-20 / 20) / np.sqrt(np.mean(voice[env > 0.1] ** 2))  # -20 dB RMS while talking
    return voice, env > 0.1


def _room(rng: np.random.Generator, direct_ms: float, loss_db: float, rt60: float, length_ms: float) -> np.ndarray:
    n = int(length_ms * FS / 1000)
    t = np.arange(n) / FS
    h = rng.standard_normal(n) * np.exp(-6.91 * t / rt60) * 0.12
    d = int(direct_ms * FS / 1000)
    h[:d] = 0.0
    h[d] += 1.0
    h *= 10 ** (-loss_db / 20) / np.sqrt(np.sum(h**2))
    return h


@dataclass(frozen=True)
class Room:
    seconds: float = 40.0
    me_talks: bool = True
    peer_talks: bool = True
    bleed_db: float = 18.0
    rt60: float = 0.3
    lead_ms: float = 15.0  # reference ahead of the (delayed) microphone
    drift_ppm: float = 0.0
    loss: float = 0.0  # share of 10 ms reference packets lost
    noise_db: float = -62.0
    seed: int = 3


@dataclass(frozen=True)
class Score:
    erle_peer_only: float  # dB the neighbour dropped while only they talked (after 10 s)
    erle_double_talk: float  # same while both talked
    my_voice_change_db: float  # level of my own voice after minus before, both talking


def _convolve(x: np.ndarray, h: np.ndarray) -> np.ndarray:
    """Linear convolution through the FFT, cut to len(x)."""
    size = 1 << int(np.ceil(np.log2(len(x) + len(h) - 1)))
    return np.fft.irfft(np.fft.rfft(x, size) * np.fft.rfft(h, size), size)[: len(x)]


def _rms_db(x: np.ndarray) -> float:
    return 10 * np.log10(np.mean(x**2) + 1e-20)


def run_room(room: Room, canceller: CrosstalkCanceller | None = None) -> Score:
    rng = np.random.default_rng(room.seed)
    me, me_on = _talker(rng, room.seconds, room.me_talks)
    peer, peer_on = _talker(rng, room.seconds, room.peer_talks)
    n = len(me)
    to_me = _room(rng, 1.5, room.bleed_db, room.rt60, 400)
    to_peer = _room(rng, 1.5, room.bleed_db, room.rt60, 400)
    bleed = _convolve(peer, to_me)
    noise = rng.standard_normal(n) * 10 ** (room.noise_db / 20)
    mic = me + bleed + noise
    ref = peer + _convolve(me, to_peer) + rng.standard_normal(n) * 10 ** (room.noise_db / 20)

    # The reference leads the delayed microphone by lead_ms.
    lead = int(room.lead_ms * FS / 1000)
    if lead >= 0:
        ref = np.concatenate([ref[lead:], np.zeros(lead)])
    else:  # reference arrives late: the filter cannot see the bleed coming
        ref = np.concatenate([np.zeros(-lead), ref[: n + lead]])

    if room.drift_ppm:
        # The other sound card runs fast; the jitter buffer drops one sample
        # whenever the error reaches one sample, so alignment stays within it.
        index = np.arange(n, dtype=np.float64)
        src = index + (index * room.drift_ppm * 1e-6) % 1.0
        ref = np.interp(src, index, ref)

    canceller = canceller or CrosstalkCanceller()
    out = np.zeros(n)
    blocks = n // BLOCK
    lost = rng.random(blocks) < room.loss
    for b in range(blocks):
        s = slice(b * BLOCK, (b + 1) * BLOCK)
        r = np.zeros(BLOCK) if lost[b] else ref[s]
        peer_only = peer_on[s].mean() > 0.5 and not me_on[s].any()
        out[s] = canceller.process(mic[s], r, adapt=peer_only)

    residual = out - me - noise  # what is left of the neighbour
    settled = np.arange(n) >= 10 * FS
    peer_only = settled & peer_on & ~me_on
    both = settled & peer_on & me_on
    my_voice_change = _rms_db((out - residual)[both]) - _rms_db((mic - bleed)[both])
    return Score(
        erle_peer_only=_rms_db(bleed[peer_only]) - _rms_db(residual[peer_only]) if peer_only.any() else 0.0,
        erle_double_talk=_rms_db(bleed[both]) - _rms_db(residual[both]) if both.any() else 0.0,
        my_voice_change_db=my_voice_change if both.any() else 0.0,
    )


CASES = {
    "room 0.3 s, reference 15 ms ahead": Room(),
    "reverberant room 0.6 s": Room(rt60=0.6),
    "clock drift 50 ppm": Room(drift_ppm=50.0),
    "2 % reference packets lost": Room(loss=0.02),
    "reference 5 ms late (delay too short)": Room(lead_ms=-5.0),
}

if __name__ == "__main__":
    for name, room in CASES.items():
        s = run_room(room)
        print(f"{name:40s} neighbour -{s.erle_peer_only:5.1f} dB alone, -{s.erle_double_talk:5.1f} dB both talking; my voice {s.my_voice_change_db:+.1f} dB")
