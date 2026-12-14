"""Simulated room for the experimental crosstalk canceller.

Usage: .venv\\Scripts\\python.exe tools\\cancel_sim.py            (canceller + real gate, as in the app)
       .venv\\Scripts\\python.exe tools\\cancel_sim.py --rooms    (canceller alone, told when the neighbour talks)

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


def _talker(
    rng: np.random.Generator, seconds: float, active: bool, flutter_db: float = 0.0
) -> tuple[np.ndarray, np.ndarray]:
    """(signal, per-sample activity) of one talker: syllables, gaps, phrases.

    `flutter_db`: random level change from one 10 ms block to the next inside
    a syllable, as real speech has (see conversation_sim); 0 keeps syllables flat.
    """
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
            if flutter_db:
                for k in range(i, min(i + length, n), BLOCK):
                    env[k : min(k + BLOCK, i + length)] *= 10 ** (rng.uniform(-flutter_db, flutter_db) / 20)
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


@dataclass(frozen=True)
class Chain:
    """The option as the app runs it: ReferencePath + the real SmartGate.

    The canceller learns only while the gate says CROSSTALK (one block late,
    as in AudioEngine), the gate sees the delayed, cleaned microphone, and the
    other PC's level arrives `level_lag_blocks` late, measured on its raw
    microphone. The reference is the other PC's raw microphone, `age_ms` old
    when read (capture + network + jitter buffer). estimate_delay runs every
    5 s, as in the app.
    """

    seconds: float = 60.0
    me_talks: bool = True
    peer_talks: bool = True
    bleed_db: float = 18.0  # room loss from each talker to the other microphone
    offset_db: float | None = None  # gate's Bleed Offset; None = calibrated (= bleed_db)
    rt60: float = 0.3
    age_ms: float = 32.0
    start_delay_ms: float = 50.0
    level_lag_blocks: int = 1
    flutter_db: float = 10.0
    noise_db: float = -62.0
    oracle: bool = False  # learn from the true "neighbour alone" instead of the gate
    reference: bool = True  # False: gate alone on the raw microphone, for comparison
    align_level: bool = False  # delay the other PC's level like the microphone (fix under test)
    seed: int = 3


@dataclass(frozen=True)
class ChainScore:
    erle_peer_only: float  # dB of the neighbour removed by the canceller alone, after 20 s
    leak: float  # share of neighbour-alone blocks the gate let through, after 20 s
    cut: float  # share of my speech blocks the gate closed while both talked, after 20 s
    learned_s: float | None  # first time the "learned" flag came on
    learned_share: float  # share of the time after 20 s with the flag on
    delay_ms: float
    measured_age_ms: float | None


class _Jitter:
    """Stands in for audio_link.JitterBuffer: hands out the delayed stream."""

    def __init__(self, signal: np.ndarray) -> None:
        self.signal = signal
        self.pos = 0

    def read(self, out: np.ndarray) -> bool:
        out[:] = self.signal[self.pos : self.pos + BLOCK]
        self.pos += BLOCK
        return True


def run_chain(chain: Chain) -> ChainScore:
    from lan_mic_suppressor.crosstalk_cancel import ReferencePath
    from lan_mic_suppressor.dsp_gate import DelayLine, GateParams, GateState, SmartGate, rms_db

    rng = np.random.default_rng(chain.seed)
    me, me_on = _talker(rng, chain.seconds, chain.me_talks, chain.flutter_db)
    peer, peer_on = _talker(rng, chain.seconds, chain.peer_talks, chain.flutter_db)
    n = len(me)
    to_me = _room(rng, 1.5, chain.bleed_db, chain.rt60, 400)
    to_peer = _room(rng, 1.5, chain.bleed_db, chain.rt60, 400)
    bleed = _convolve(peer, to_me)
    mine = me + rng.standard_normal(n) * 10 ** (chain.noise_db / 20)  # everything but the neighbour
    mic = (mine + bleed).astype(np.float32)
    peer_mic = (peer + _convolve(me, to_peer) + rng.standard_normal(n) * 10 ** (chain.noise_db / 20)).astype(np.float32)
    age = int(chain.age_ms * FS / 1000)
    jitter = _Jitter(np.concatenate([np.zeros(age, dtype=np.float32), peer_mic]))

    offset = chain.bleed_db if chain.offset_db is None else chain.offset_db
    gate = SmartGate(GateParams(bleed_offset_db=offset))
    path = ReferencePath(delay_ms=chain.start_delay_ms) if chain.reference else None
    if path is not None:
        path.max_bleed_db = GateParams().safety_margin_db - offset  # as the controller sets it
    mirror = DelayLine(path._samples(path.delay_ms)) if path else None  # delays `mine` like the path delays mic
    mine_delayed = np.zeros(BLOCK, dtype=np.float32)
    blocks = n // BLOCK
    lookahead = int(GateParams().lookahead_ms / 10)
    peer_levels = [rms_db(peer_mic[b * BLOCK : (b + 1) * BLOCK]) for b in range(blocks)]

    gains = np.zeros(blocks)
    shift = np.zeros(blocks, dtype=int)  # blocks between the input and what the gate's gain applies to
    learned = np.zeros(blocks, dtype=bool)
    first_learned = None
    residual = np.zeros(n)
    for b in range(blocks):
        s = slice(b * BLOCK, (b + 1) * BLOCK)
        if path is not None and b and b % 500 == 0:
            path.estimate_delay()
        lag = chain.level_lag_blocks
        if path is not None and chain.align_level:
            lag += int(round(path.delay_ms / 10))
        remote = peer_levels[b - lag] if b >= lag else -120.0
        block = mic[s]
        if path is not None:
            if chain.oracle:
                d = int(round(path.delay_ms / 10))
                t = slice(max(b - d, 0) * BLOCK, (max(b - d, 0) + 1) * BLOCK)
                learn = peer_on[t].mean() > 0.5 and not me_on[t].any()
            else:
                learn = gate.snapshot.state is GateState.CROSSTALK
            block = path.process(block, jitter, learn)
            if mirror.delay != path._samples(path.delay_ms):
                mirror = DelayLine(path._samples(path.delay_ms))
            mirror.process(mine[s].astype(np.float32), mine_delayed)
            residual[s] = block - mine_delayed
            learned[b] = path.learned
            if path.learned and first_learned is None:
                first_learned = b / 100.0
            shift[b] = int(round(path.delay_ms / 10)) + lookahead
        else:
            shift[b] = lookahead
        gate.process(block, remote)
        gains[b] = gate.snapshot.gain

    # Truth per block, at the time the gain actually applies to.
    peer_block = np.array([peer_on[b * BLOCK : (b + 1) * BLOCK].mean() > 0.5 for b in range(blocks)])
    me_block = np.array([me_on[b * BLOCK : (b + 1) * BLOCK].mean() > 0.5 for b in range(blocks)])
    src = np.clip(np.arange(blocks) - shift, 0, blocks - 1)
    settled = np.arange(blocks) >= 2000
    alone = settled & peer_block[src] & ~np.array([me_on[i * BLOCK : (i + 1) * BLOCK].any() for i in src])
    both = settled & peer_block[src] & me_block[src]
    erle = 0.0
    if path is not None:
        mask = np.zeros(n, dtype=bool)
        mask[: blocks * BLOCK] = np.repeat(alone, BLOCK)
        # The neighbour in the delayed microphone before cancelling, and after (residual).
        d = int(round(path.delay_ms * FS / 1000))
        before = np.concatenate([np.zeros(d), bleed[: n - d]])
        erle = _rms_db(before[mask]) - _rms_db(residual[mask]) if mask.any() else 0.0
    return ChainScore(
        erle_peer_only=erle,
        leak=float((gains[alone] > 0.5).mean()) if alone.any() else 0.0,
        cut=float((gains[both] < 0.5).mean()) if both.any() else 0.0,
        learned_s=first_learned,
        learned_share=float(learned[settled].mean()) if path is not None else 0.0,
        delay_ms=path.delay_ms if path else 0.0,
        measured_age_ms=path.measured_age_ms if path else None,
    )


CHAINS = {
    "gate alone (option off)": Chain(reference=False),
    "option on, learns from the gate": Chain(),
    "option on, learns from the truth": Chain(oracle=True),
    "option on, flat speech (old sim)": Chain(flutter_db=0.0),
    "option on, Bleed Offset 6 dB off": Chain(offset_db=12.0),
    "option on, headphones (no bleed)": Chain(bleed_db=60.0, offset_db=18.0),
}


CASES = {
    "room 0.3 s, reference 15 ms ahead": Room(),
    "reverberant room 0.6 s": Room(rt60=0.6),
    "clock drift 50 ppm": Room(drift_ppm=50.0),
    "2 % reference packets lost": Room(loss=0.02),
    "reference 5 ms late (delay too short)": Room(lead_ms=-5.0),
}

def _print_chain(name: str, s: ChainScore) -> None:
    learned = "never" if s.learned_s is None else f"{s.learned_s:5.1f} s"
    age = "-" if s.measured_age_ms is None else f"{s.measured_age_ms:.0f}"
    print(
        f"{name:36s} cancel -{s.erle_peer_only:5.1f} dB | leak {s.leak:5.1%} | cut {s.cut:5.1%} | "
        f"learned {learned} ({s.learned_share:4.0%} of time) | delay {s.delay_ms:.0f} ms, age {age}"
    )


if __name__ == "__main__":
    if "--rooms" in sys.argv:
        for name, room in CASES.items():
            s = run_room(room)
            print(f"{name:40s} neighbour -{s.erle_peer_only:5.1f} dB alone, -{s.erle_double_talk:5.1f} dB both talking; my voice {s.my_voice_change_db:+.1f} dB")
    else:
        for name, chain in CHAINS.items():
            _print_chain(name, run_chain(chain))
