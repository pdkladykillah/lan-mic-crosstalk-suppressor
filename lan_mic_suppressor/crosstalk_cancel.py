"""Experimental: subtract the neighbour's voice using the neighbour's own microphone.

The other PC sends its raw microphone audio (`audio_link.py`). That signal is
the neighbour's voice before it crossed the room. An adaptive filter learns
the path from that microphone to this one (direct sound plus room echo) and
subtracts the predicted bleed, the way acoustic echo cancellers remove a
loudspeaker from a microphone.

Algorithm: partitioned-block frequency-domain NLMS (overlap-save, 50 %
overlap), the structure Speex's MDF echo canceller also uses. Adaptation is
switched on from outside only while the neighbour talks and the local user
is silent, which the gate already knows (its CROSSTALK state). While both
talk the filter keeps what it learned and only subtracts, so the local
voice cannot pull the filter off.

Timing: the reference must not arrive later than the bleed it explains. The
caller therefore delays the local microphone (see AudioEngine) by more than
the network and jitter-buffer delay; the filter length covers that lead plus
the room echo.
"""

from __future__ import annotations

import numpy as np

from .constants import SILENCE_DB
from .dsp_gate import DelayLine, rms_db

BLOCK = 480  # 10 ms at 48 kHz
FS = 48_000


class CrosstalkCanceller:
    """One mono block of microphone and reference in, one cleaned block out."""

    def __init__(self, partitions: int = 25, block: int = BLOCK, step: float = 0.5) -> None:
        self.block = block
        self.partitions = partitions
        self.step = step
        self._fft = 2 * block
        bins = block + 1
        self._weights = np.zeros((partitions, bins), dtype=np.complex128)
        self._spectra = np.zeros((partitions, bins), dtype=np.complex128)  # newest first
        self._power = np.full(bins, 1e-6)
        self._long_power = np.full(bins, 1e-6)
        self._previous_ref = np.zeros(block)
        self._constrain_next = 0
        self.mic_energy = 1e-12  # smoothed, while adapting: for the ERLE read-out
        self.out_energy = 1e-12
        self._mic_avg = 0.0  # smoothed energies for the divergence check
        self._out_avg = 0.0
        self.resets = 0  # divergence resets, so the owner can restart its "learned" judgement

    @property
    def length_ms(self) -> float:
        return self.partitions * self.block / 48.0

    def reset(self) -> None:
        self._weights[:] = 0.0
        self._spectra[:] = 0.0
        self._power[:] = 1e-6
        self._long_power[:] = 1e-6
        self._previous_ref[:] = 0.0
        self.mic_energy = self.out_energy = 1e-12
        self._mic_avg = self._out_avg = 0.0

    def erle_db(self) -> float:
        """How much quieter the bleed got, measured while only the neighbour talked."""
        return 10.0 * np.log10(self.mic_energy / self.out_energy)

    def direct_path_ms(self) -> float:
        """Where the learned path peaks: how far the reference leads the microphone."""
        taps = np.concatenate([np.fft.irfft(w, n=self._fft)[: self.block] for w in self._weights])
        return float(np.argmax(np.abs(taps))) * 1000.0 / FS

    def process(self, mic: np.ndarray, ref: np.ndarray, adapt: bool) -> np.ndarray:
        n = self.block
        mic = np.asarray(mic, dtype=np.float64)
        ref = np.asarray(ref, dtype=np.float64)

        # Newest reference spectrum over the last two blocks (overlap-save).
        frame = np.concatenate([self._previous_ref, ref])
        self._previous_ref = ref.copy()
        spectrum = np.fft.rfft(frame)
        self._spectra[1:] = self._spectra[:-1]
        self._spectra[0] = spectrum

        estimate = np.fft.irfft(np.sum(self._weights * self._spectra, axis=0), n=self._fft)[n:]
        error = mic - estimate

        if adapt and np.any(ref):
            # Per-bin power of the reference history normalises the step. It
            # must rise at once when speech starts: an estimate that lagged
            # (plain smoothing) left the step far too large at every syllable
            # onset, the filter diverged and was reset 90 times in 20 s of
            # speech (build notes, 2026-12-11). It falls slowly, and a floor
            # at 1 % of the long-term power keeps quiet bins from blowing up.
            power = np.sum(np.abs(self._spectra) ** 2, axis=0)
            self._power = np.maximum(power, 0.9 * self._power)
            self._long_power = 0.995 * self._long_power + 0.005 * self._power
            error_spectrum = np.fft.rfft(np.concatenate([np.zeros(n), error]))
            denominator = self._power + 0.01 * self._long_power + 1e-10
            gradient = np.conj(self._spectra) * (error_spectrum / denominator)
            self._weights += self.step * gradient
            # Keep one partition a proper linear (not circular) filter per block,
            # round robin: the cost of the full constraint spread over time.
            p = self._constrain_next
            taps = np.fft.irfft(self._weights[p], n=self._fft)
            taps[n:] = 0.0
            self._weights[p] = np.fft.rfft(taps)
            self._constrain_next = (p + 1) % self.partitions

            self.mic_energy = 0.98 * self.mic_energy + 0.02 * float(np.dot(mic, mic))
            self.out_energy = 0.98 * self.out_energy + 0.02 * float(np.dot(error, error))

        # A filter that adds energy is wrong (diverged or misaligned): start
        # over. Judged over about 0.2 s: per block, the faint room tail after
        # each syllable made small errors look like divergence and reset the
        # filter over and over.
        self._mic_avg = 0.95 * self._mic_avg + 0.05 * float(np.dot(mic, mic))
        self._out_avg = 0.95 * self._out_avg + 0.05 * float(np.dot(error, error))
        if self._out_avg > 4.0 * self._mic_avg + 1e-9:
            self.reset()
            self.resets += 1
            return mic.astype(np.float32)
        return error.astype(np.float32)



DECIMATE = 4  # delay estimation runs at 12 kHz: plenty for speech, 16x cheaper
HISTORY_S = 2.0
MIN_LEARN_BLOCKS = 50  # 0.5 s of the neighbour alone before a measurement counts


def gcc_phat_lag(mic: np.ndarray, ref: np.ndarray, max_lead: int, max_lag: int) -> tuple[int, float]:
    """Lag (samples) at which `ref` best matches `mic`, and how clear the match is.

    Positive lag: the reference is late (the bleed reached the microphone
    first). Searched from -max_lead to +max_lag. The confidence is the peak
    of the phase-transform correlation over its median absolute value; noise
    and unrelated signals stay in single digits.
    """
    n = len(mic)
    size = 1 << int(np.ceil(np.log2(2 * n)))
    cross = np.fft.rfft(ref, size) * np.conj(np.fft.rfft(mic, size))
    cross /= np.abs(cross) + 1e-12
    corr = np.fft.irfft(cross, size)
    window = np.concatenate([corr[-max_lead:], corr[: max_lag + 1]]) if max_lead else corr[: max_lag + 1]
    lags = np.arange(-max_lead, max_lag + 1)
    best = int(np.argmax(np.abs(window)))
    confidence = float(np.abs(window[best]) / (np.median(np.abs(window)) + 1e-12))
    return int(lags[best]), confidence


class ReferencePath:
    """Delays the local microphone, reads the peer's audio and cancels it.

    The delay must exceed the age of the reference (network, jitter buffer,
    the peer's capture) or the filter would need the future. The age is
    measured, not guessed: `estimate_delay()` (run off the audio thread)
    correlates the undelayed microphone with the reference over the last
    two seconds and asks for age + `MARGIN_MS`. A filter that only "sees"
    a late reference learns nothing useful, and the same happens when no
    bleed exists (headphones), so the filter itself cannot tell which case
    it is in (measured 2026-12-11); the correlation can, by the clarity of
    its peak. Without a clear peak the delay stays as it is.
    """

    MIN_DELAY_MS = 20.0
    MAX_DELAY_MS = 150.0
    MARGIN_MS = 10.0
    MIN_CONFIDENCE = 12.0
    MIN_CHANGE_MS = 5.0
    AGREE_MS = 2.0  # two measurements this close count as the same age
    # "Learned" for the user: the delay was measured, the filter adapted for
    # LEARNED_MIN_BLOCKS since its last reset and removes at least
    # LEARNED_ERLE_DB of the neighbour; it stops counting as learned below
    # UNLEARNED_ERLE_DB (hysteresis, the read-out moves with each syllable).
    LEARNED_MIN_BLOCKS = 300
    REF_WINDOW_BLOCKS = 6  # the reference's loudest level over 60 ms explains the bleed
    REF_ACTIVE_DB = -35.0  # the neighbour counts as talking above this reference level
    LEARNED_ERLE_DB = 6.0
    UNLEARNED_ERLE_DB = 3.0

    def __init__(self, delay_ms: float = 50.0, partitions: int = 30) -> None:
        self.canceller = CrosstalkCanceller(partitions=partitions)
        self.delay_ms = float(delay_ms)
        self._delay = DelayLine(self._samples(self.delay_ms))
        self._mic = np.zeros(BLOCK, dtype=np.float32)
        self._ref = np.zeros(BLOCK, dtype=np.float32)
        self._silence = np.zeros(BLOCK, dtype=np.float32)
        self.receiving = False
        self.adapted_blocks = 0
        self.delay_changes = 0
        self.measured_age_ms: float | None = None
        self.learned = False
        self._seen_resets = 0
        # Learning also needs the delayed microphone to be no louder than the
        # reference can explain (gate's Bleed Offset - margin). The gate's own
        # CROSSTALK state lags: its hold and the 2-block speech evidence let a
        # few blocks of the local voice through, and an NLMS filter that
        # adapts on them learns the local voice (measured 2026-12-13).
        self.max_bleed_db = -14.0  # set by the engine from GateParams
        self._ref_levels = [SILENCE_DB] * self.REF_WINDOW_BLOCKS
        self._ref_pos = 0
        self.blocked_blocks = 0  # gate said learn, the level check said no
        self._requested_ms: float | None = None
        self._candidate_ms: float | None = None
        size = int(HISTORY_S * FS / DECIMATE)
        self._mic_history = np.zeros(size, dtype=np.float32)
        self._ref_history = np.zeros(size, dtype=np.float32)
        self._history_pos = 0
        self._history_blocks = 0
        self._learn_blocks = 0  # neighbour-alone blocks since the last measurement

    @staticmethod
    def _samples(ms: float) -> int:
        return int(round(ms * FS / 1000.0))

    def _set_delay(self, ms: float) -> None:
        ms = min(max(ms, self.MIN_DELAY_MS), self.MAX_DELAY_MS)
        if ms == self.delay_ms:
            return
        self.delay_ms = ms
        self._delay = DelayLine(self._samples(ms))
        self.canceller.reset()
        self.adapted_blocks = 0
        self.learned = False
        self.delay_changes += 1

    def process(self, mic: np.ndarray, jitter, adapt: bool) -> np.ndarray:
        """Audio thread. `jitter` is the audio_link.JitterBuffer with the peer's audio."""
        requested = self._requested_ms
        if requested is not None:
            self._requested_ms = None
            self._set_delay(requested)
        self._delay.process(mic, self._mic)
        self.receiving = jitter.read(self._ref)
        ref = self._ref if self.receiving else self._silence
        levels = self._ref_levels
        levels[self._ref_pos] = rms_db(ref)
        self._ref_pos = (self._ref_pos + 1) % len(levels)
        learn = adapt and self.receiving
        if learn:
            ref_db = max(levels)
            learn = ref_db >= self.REF_ACTIVE_DB and rms_db(self._mic) <= ref_db + self.max_bleed_db
            if not learn:
                self.blocked_blocks += 1
        self._remember(self._mic, ref, learn)
        canceller = self.canceller
        out = canceller.process(self._mic, ref, learn)
        if canceller.resets != self._seen_resets:
            self._seen_resets = canceller.resets
            self.adapted_blocks = 0
            self.learned = False
        elif learn:
            self.adapted_blocks += 1
            self._judge_learned()
        return out

    def _judge_learned(self) -> None:
        if self.adapted_blocks < self.LEARNED_MIN_BLOCKS or self.measured_age_ms is None:
            return
        erle = self.canceller.erle_db()
        if self.learned:
            self.learned = erle >= self.UNLEARNED_ERLE_DB
        else:
            self.learned = erle >= self.LEARNED_ERLE_DB

    def _remember(self, mic: np.ndarray, ref: np.ndarray, learn: bool) -> None:
        """Keep the delayed microphone and the reference for `estimate_delay`,
        but only blocks in which the neighbour talks alone: the local voice
        (in the microphone, and faintly in the reference) hid the match
        during double-talk (measured 2026-12-11). Other blocks are kept as
        silence so time stays continuous."""
        step = BLOCK // DECIMATE
        start = self._history_pos
        if learn:
            self._mic_history[start : start + step] = np.asarray(mic).reshape(step, DECIMATE).mean(axis=1)
            self._ref_history[start : start + step] = np.asarray(ref).reshape(step, DECIMATE).mean(axis=1)
            self._learn_blocks += 1
        else:
            self._mic_history[start : start + step] = 0.0
            self._ref_history[start : start + step] = 0.0
        self._history_pos = (start + step) % len(self._mic_history)
        self._history_blocks += 1

    def estimate_delay(self) -> tuple[float, float] | None:
        """Not on the audio thread. Measures the reference's age and, if the
        measurement is clear, asks the audio thread for a new delay.
        Returns (age_ms, confidence), or None before two seconds of audio."""
        if self._history_blocks * BLOCK < HISTORY_S * FS or self._learn_blocks < MIN_LEARN_BLOCKS:
            return None
        pos = self._history_pos
        mic = np.roll(self._mic_history, -pos).astype(np.float64)
        ref = np.roll(self._ref_history, -pos).astype(np.float64)
        if not ref.any() or not mic.any():
            return None
        rate = FS / DECIMATE
        delay = self.delay_ms
        # lag > 0: the reference is still late for the delayed microphone.
        lag, confidence = gcc_phat_lag(mic, ref, max_lead=int(0.1 * rate), max_lag=int(self.MAX_DELAY_MS / 1000 * rate))
        age_ms = delay + lag * 1000.0 / rate
        # Two clear measurements in a row must agree: with real bleed the age
        # repeats to within a sample; without bleed (headphones) a clear-looking
        # peak still turns up now and then, at a different lag each time, and
        # once set the microphone delay to 146 ms (simulated 2026-12-13).
        candidate = self._candidate_ms
        self._candidate_ms = age_ms if confidence >= self.MIN_CONFIDENCE else None
        if candidate is not None and self._candidate_ms is not None and abs(age_ms - candidate) <= self.AGREE_MS:
            self.measured_age_ms = age_ms
            wanted = min(max(age_ms + self.MARGIN_MS, self.MIN_DELAY_MS), self.MAX_DELAY_MS)
            if abs(wanted - delay) >= self.MIN_CHANGE_MS:
                self._requested_ms = wanted
        self._learn_blocks = 0
        return age_ms, confidence
