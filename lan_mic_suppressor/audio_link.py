"""Experimental: the other PC's raw microphone audio over the LAN.

Used only while "cancel with the other PC's audio" is ticked. Each 10 ms
block of the raw microphone (before any processing) travels as one UDP
datagram on the same socket as the level packets:

    version:u8 (3, or 4 with a shared key) | sequence:u32 | samples:u16 |
    PCM int16 little-endian * samples | [8-byte HMAC-SHA256 tag with a key]

Uncompressed 48 kHz mono is about 97 KB/s per direction: far above the 10 KB/s
budget of the level protocol, still small for a LAN. Versions of the app
without this feature drop these datagrams as malformed level packets.

Threading: the audio callback pushes blocks into `SendRing` and reads the
peer's audio from `JitterBuffer`; the network threads do the rest. Both are
single-producer/single-consumer rings with growing counters, no locks.
"""

from __future__ import annotations

import hashlib
import hmac
import struct

import numpy as np

AUDIO_VERSION = 3
AUDIO_AUTH_VERSION = 4
_HEADER = struct.Struct("<BIH")
TAG_SIZE = 8
BLOCK = 480
MAX_SAMPLES = 960  # keeps a datagram under a typical 1500-byte MTU
_SEQ_MASK = 0xFFFFFFFF


def _tag(key: bytes, body: bytes) -> bytes:
    return hmac.new(key, body, hashlib.sha256).digest()[:TAG_SIZE]


def encode_audio(sequence: int, samples: np.ndarray, key: bytes | None = None) -> bytes:
    pcm = np.clip(np.asarray(samples, dtype=np.float32) * 32767.0, -32768.0, 32767.0).astype("<i2")
    version = AUDIO_VERSION if key is None else AUDIO_AUTH_VERSION
    body = _HEADER.pack(version, sequence & _SEQ_MASK, pcm.size) + pcm.tobytes()
    return body if key is None else body + _tag(key, body)


def is_audio_packet(data: bytes) -> bool:
    return len(data) > _HEADER.size and data[0] in (AUDIO_VERSION, AUDIO_AUTH_VERSION)


def decode_audio(data: bytes, key: bytes | None = None) -> tuple[int, np.ndarray] | None:
    """(sequence, float32 samples) or None for anything malformed or unsigned."""
    if len(data) < _HEADER.size:
        return None
    version, sequence, count = _HEADER.unpack_from(data)
    expected = AUDIO_VERSION if key is None else AUDIO_AUTH_VERSION
    if version != expected or not 0 < count <= MAX_SAMPLES:
        return None
    end = _HEADER.size + 2 * count
    if len(data) != end + (0 if key is None else TAG_SIZE):
        return None
    if key is not None and not hmac.compare_digest(data[end:], _tag(key, data[:end])):
        return None
    pcm = np.frombuffer(data, dtype="<i2", count=count, offset=_HEADER.size)
    return sequence, pcm.astype(np.float32) / 32768.0


class SendRing:
    """Audio callback -> sender thread, whole blocks."""

    def __init__(self, slots: int = 32, block: int = BLOCK) -> None:
        self._data = np.zeros((slots, block), dtype=np.float32)
        self._slots = slots
        self._written = 0
        self._read = 0

    def push(self, block: np.ndarray) -> None:
        if self._written - self._read >= self._slots:
            return  # sender stalled: drop rather than block the callback
        self._data[self._written % self._slots] = block
        self._written += 1

    def pop(self) -> np.ndarray | None:
        if self._read >= self._written:
            return None
        block = self._data[self._read % self._slots].copy()
        self._read += 1
        return block


class JitterBuffer:
    """Network thread -> audio callback, samples, with clock-drift correction.

    The two PCs' sound cards run at slightly different rates, so the buffer
    slowly fills or drains. The reader keeps it near `target` samples by
    skipping or repeating one sample at a time, which moves the reference by
    at most one sample against the microphone: the adaptive filter follows
    that without starting over. Lost packets become silence; a gap the
    reader runs into is reported so the canceller neither adapts on it nor
    trusts it.
    """

    def __init__(self, target: int = 960, capacity: int = 24000) -> None:
        self.target = target
        self._capacity = capacity
        self._data = np.zeros(capacity, dtype=np.float32)
        self._valid = np.zeros(capacity, dtype=bool)
        self._written = 0  # samples, monotonically growing
        self._read = 0
        self._last_seq: int | None = None
        self._started = False
        self.packets = 0
        self.lost = 0
        self.underruns = 0
        self.resyncs = 0
        self.adjustments = 0

    @property
    def fill(self) -> int:
        return self._written - self._read

    def reset(self) -> None:
        self._read = self._written
        self._last_seq = None
        self._started = False

    def put(self, sequence: int, samples: np.ndarray) -> None:
        """Network thread side."""
        if self._last_seq is not None:
            gap = (sequence - self._last_seq) & _SEQ_MASK
            if gap == 0 or gap >= 0x80000000:
                return  # duplicate or late: its place has been played already
            missing = min(gap - 1, 10)  # longer gaps: the stream restarted
            for _ in range(missing):
                self._write(np.zeros(samples.size, dtype=np.float32), valid=False)
            self.lost += missing
        self._last_seq = sequence
        self._write(samples, valid=True)
        self.packets += 1

    def _write(self, samples: np.ndarray, valid: bool) -> None:
        n = samples.size
        start = self._written % self._capacity
        end = start + n
        if end <= self._capacity:
            self._data[start:end] = samples
            self._valid[start:end] = valid
        else:
            first = self._capacity - start
            self._data[start:] = samples[:first]
            self._data[: n - first] = samples[first:]
            self._valid[start:] = valid
            self._valid[: n - first] = valid
        self._written += n

    def read(self, out: np.ndarray) -> bool:
        """Audio callback side: fill `out`; False when it holds no usable audio."""
        n = out.size
        fill = self.fill
        if not self._started:
            if fill < self.target:
                out.fill(0.0)
                return False
            self._started = True
        if fill > self._capacity - 4 * n or fill > 6 * self.target:
            self._read = self._written - self.target  # far behind: jump back to the target
            self.resyncs += 1
            fill = self.target
        if fill < n:
            out.fill(0.0)
            self.underruns += 1
            self._started = False  # wait for the buffer to refill to the target
            return False
        advance = n
        if fill > self.target + n // 2:
            advance = n + 1  # skip one sample
            self.adjustments += 1
        elif fill < self.target - n // 2:
            advance = n - 1  # repeat one sample
            self.adjustments += 1
        positions = (self._read + np.round(np.arange(n) * (advance / n)).astype(np.int64)) % self._capacity
        out[:] = self._data[positions]
        usable = bool(self._valid[positions].all())
        self._read += advance
        return usable
