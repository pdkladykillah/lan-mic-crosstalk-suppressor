"""UDP peer link: exchange microphone levels with the neighbouring PC.

Threading model
---------------
audio callback --push()--> LevelMailbox --take_max()--> sender thread --UDP--> peer
peer --UDP--> receiver thread --(db, time) tuple--> audio callback via remote_db()

Nothing here that the audio callback touches takes a lock: it writes into a
preallocated ring and reads one tuple attribute (reference swaps are atomic
under the GIL).
"""

from __future__ import annotations

import hashlib
import hmac
import math
import socket
import struct
import threading
import time

from .audio_link import JitterBuffer, SendRing, decode_audio, encode_audio, is_audio_packet
from .constants import SILENCE_DB

PROTOCOL_VERSION = 1  # plain packet, exactly as in the spec
AUTH_VERSION = 2  # same body + truncated HMAC, used when a shared key is set
_PACKET = struct.Struct("<BIf")  # version:uint8, sequence:uint32, level_db:float32
PACKET_SIZE = _PACKET.size  # 9 bytes, little-endian, no padding
TAG_SIZE = 8
AUTH_PACKET_SIZE = PACKET_SIZE + TAG_SIZE  # 17 bytes
MAX_LEVEL_DB = 20.0
AUTH_MISMATCH_WINDOW_S = 1.0
_SEQ_MASK = 0xFFFFFFFF
_KEY_CONTEXT = b"lan-mic-crosstalk-suppressor/v2\x00"


def derive_key(shared_key: str) -> bytes | None:
    """Turn the text typed on both PCs into an HMAC key. Empty text means no key."""
    text = shared_key.strip()
    if not text:
        return None
    return hashlib.sha256(_KEY_CONTEXT + text.encode("utf-8")).digest()


def _tag(key: bytes, body: bytes) -> bytes:
    return hmac.new(key, body, hashlib.sha256).digest()[:TAG_SIZE]


def encode_packet(sequence: int, level_db: float, key: bytes | None = None) -> bytes:
    if key is None:
        return _PACKET.pack(PROTOCOL_VERSION, sequence & _SEQ_MASK, level_db)
    body = _PACKET.pack(AUTH_VERSION, sequence & _SEQ_MASK, level_db)
    return body + _tag(key, body)


def decode_packet(data: bytes, key: bytes | None = None) -> tuple[int, float] | None:
    """Return (sequence, level_db), or None for anything malformed or not
    signed with `key`. With a key only signed packets are accepted; without
    one only plain packets are."""
    if key is None:
        if len(data) != PACKET_SIZE:
            return None
        expected_version = PROTOCOL_VERSION
    else:
        if len(data) != AUTH_PACKET_SIZE:
            return None
        if not hmac.compare_digest(data[PACKET_SIZE:], _tag(key, data[:PACKET_SIZE])):
            return None
        expected_version = AUTH_VERSION
    version, sequence, level_db = _PACKET.unpack_from(data)
    if version != expected_version or not math.isfinite(level_db):
        return None
    return sequence, min(max(level_db, SILENCE_DB), MAX_LEVEL_DB)


def is_auth_mismatch(data: bytes, key: bytes | None) -> bool:
    """True when `data` is a well-formed packet of this protocol that was
    rejected only because the two sides disagree about the shared key."""
    if decode_packet(data, key) is not None:
        return False
    if len(data) == PACKET_SIZE and data[0] == PROTOCOL_VERSION:
        return key is not None
    return len(data) == AUTH_PACKET_SIZE and data[0] == AUTH_VERSION


def is_newer(sequence: int, last: int) -> bool:
    """Serial-number comparison that survives uint32 wrap-around."""
    diff = (sequence - last) & _SEQ_MASK
    return 0 < diff < 0x80000000


def get_local_ip() -> str:
    """Best-effort LAN address of this machine. Sends no packets."""
    probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        # connect() on UDP only selects a route; nothing goes on the wire.
        probe.connect(("10.255.255.255", 1))
        return probe.getsockname()[0]
    except OSError:
        try:
            return socket.gethostbyname(socket.gethostname())
        except OSError:
            return "127.0.0.1"
    finally:
        probe.close()


class LevelMailbox:
    """Single-writer / single-reader level queue with no locks.

    The audio callback pushes one level per block. The sender takes the
    maximum of everything pushed since its previous send, so a loud block is
    not lost when the send rate is lower than the block rate.
    """

    def __init__(self, size: int = 64) -> None:
        self._ring = [SILENCE_DB] * size
        self._size = size
        self._written = 0
        self._read = 0

    def push(self, level_db: float) -> None:
        self._ring[self._written % self._size] = level_db
        self._written += 1

    def take_max(self) -> float | None:
        """Loudest level since the last call, or None if nothing new."""
        written = self._written
        pending = min(written - self._read, self._size)
        if pending <= 0:
            return None
        self._read = written
        ring, size = self._ring, self._size
        return max(ring[(written - 1 - i) % size] for i in range(pending))


class PeerLink:
    """Sends local levels to the peer and tracks the peer's latest level."""

    def __init__(
        self,
        local_port: int = 50505,
        peer_ip: str = "",
        peer_port: int = 50505,
        send_rate_hz: float = 100.0,
        timeout_s: float = 0.2,
        bind_ip: str = "0.0.0.0",
        shared_key: str = "",
        clock=time.monotonic,
    ) -> None:
        self.mailbox = LevelMailbox()
        self.packets_sent = 0
        self.packets_received = 0
        self.packets_dropped = 0
        self.packets_rejected_auth = 0
        # Experimental raw-audio exchange (audio_link.py), used only while the
        # "cancel with the other PC's audio" option is on.
        self.audio_out = SendRing()
        self.jitter = JitterBuffer()
        self.send_audio = False
        self.audio_sent = 0
        self.audio_received = 0
        self._audio_at = -math.inf
        self._audio_seq = 0
        self._key = derive_key(shared_key)
        self._auth_rejected_at = -math.inf

        self._bind = (bind_ip, local_port)
        self._peer: tuple[str, int] | None = None
        self._interval = 1.0 / send_rate_hz
        self._timeout = timeout_s
        self._clock = clock

        self._remote: tuple[float, float] = (SILENCE_DB, -math.inf)  # (db, received_at)
        self._last_seq: int | None = None
        self._seq = 0

        self._sock: socket.socket | None = None
        self._stop = threading.Event()
        self._threads: list[threading.Thread] = []
        self.set_peer(peer_ip, peer_port)

    # ---- state read by the audio callback / GUI (lock-free) ----

    def remote_db(self, now: float | None = None) -> float:
        """Peer level in dB; SILENCE_DB once the peer has timed out (fail-safe)."""
        level_db, received_at = self._remote
        if now is None:
            now = self._clock()
        return level_db if now - received_at <= self._timeout else SILENCE_DB

    def is_online(self, now: float | None = None) -> bool:
        if now is None:
            now = self._clock()
        return now - self._remote[1] <= self._timeout

    def receiving_audio(self, now: float | None = None) -> bool:
        """The peer's raw audio arrived within the last 0.3 s."""
        if now is None:
            now = self._clock()
        return now - self._audio_at <= 0.3

    def auth_mismatch(self, now: float | None = None) -> bool:
        """True while the peer is sending packets that fail the shared-key check."""
        if now is None:
            now = self._clock()
        return now - self._auth_rejected_at <= AUTH_MISMATCH_WINDOW_S

    # ---- control ----

    @property
    def local_port(self) -> int:
        """Actual bound port (differs from the requested one when that was 0)."""
        return self._sock.getsockname()[1] if self._sock else self._bind[1]

    def set_local_port(self, port: int) -> None:
        """Takes effect at the next start()."""
        self._bind = (self._bind[0], port)

    def set_peer(self, peer_ip: str, peer_port: int) -> None:
        self._peer = (peer_ip, peer_port) if peer_ip else None
        self._last_seq = None
        self.jitter.reset()

    def set_key(self, shared_key: str) -> None:
        """Change the shared key. Applies to the next packet in both directions."""
        self._key = derive_key(shared_key)
        self._last_seq = None
        self._auth_rejected_at = -math.inf

    def start(self) -> None:
        if self._sock is not None:
            return
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.bind(self._bind)
        except OSError:
            sock.close()
            raise
        sock.settimeout(0.1)
        self._sock = sock
        self._stop.clear()
        self._threads = [
            threading.Thread(target=self._send_loop, name="lmcs-send", daemon=True),
            threading.Thread(target=self._recv_loop, name="lmcs-recv", daemon=True),
            threading.Thread(target=self._audio_send_loop, name="lmcs-audio-send", daemon=True),
        ]
        for thread in self._threads:
            thread.start()

    def stop(self) -> None:
        if self._sock is None:
            return
        self._stop.set()
        for thread in self._threads:
            thread.join(timeout=1.0)
        self._sock.close()
        self._sock = None
        self._threads = []
        self._remote = (SILENCE_DB, -math.inf)

    # ---- packet handling (socket-free, unit-testable) ----

    def handle_datagram(self, data: bytes, source_ip: str, now: float) -> bool:
        """Process one received datagram. Returns True if it was accepted."""
        peer = self._peer
        if peer is not None and source_ip != peer[0]:
            self.packets_dropped += 1
            return False
        key = self._key
        packet = decode_packet(data, key)
        if packet is None:
            self.packets_dropped += 1
            if peer is not None and is_auth_mismatch(data, key):
                self.packets_rejected_auth += 1
                self._auth_rejected_at = now
            return False
        sequence, level_db = packet
        # After a timeout the peer may have restarted with sequence 0, so any
        # sequence number is accepted again.
        timed_out = now - self._remote[1] > self._timeout
        if self._last_seq is not None and not timed_out and not is_newer(sequence, self._last_seq):
            self.packets_dropped += 1
            return False
        self._last_seq = sequence
        self._remote = (level_db, now)
        self.packets_received += 1
        return True

    def handle_audio(self, data: bytes, source_ip: str, now: float) -> bool:
        """Process one received audio datagram. Returns True if it was accepted."""
        peer = self._peer
        if peer is None or source_ip != peer[0]:
            return False
        packet = decode_audio(data, self._key)
        if packet is None:
            return False
        sequence, samples = packet
        self.jitter.put(sequence, samples)
        self._audio_at = now
        self.audio_received += 1
        return True

    # ---- threads ----

    def _audio_send_loop(self) -> None:
        """Sends the blocks the audio callback queued, while sending is on.

        Polls every 2 ms instead of waiting on an event, because setting an
        event takes a lock, and the audio callback must not."""
        sock = self._sock
        while not self._stop.is_set():
            block = self.audio_out.pop()
            if block is None:
                time.sleep(0.002)
                continue
            peer = self._peer
            if not self.send_audio or peer is None:
                continue
            try:
                sock.sendto(encode_audio(self._audio_seq, block, self._key), peer)
                self._audio_seq = (self._audio_seq + 1) & _SEQ_MASK
                self.audio_sent += 1
            except OSError:
                pass  # same policy as the level sender

    def _send_loop(self) -> None:
        sock = self._sock
        next_send = time.perf_counter()
        while not self._stop.is_set():
            level_db = self.mailbox.take_max()
            peer = self._peer
            if level_db is not None and peer is not None:
                try:
                    sock.sendto(encode_packet(self._seq, level_db, self._key), peer)
                    self._seq = (self._seq + 1) & _SEQ_MASK
                    self.packets_sent += 1
                except OSError:
                    pass  # network down / bad address: keep trying, audio must go on
            next_send += self._interval
            delay = next_send - time.perf_counter()
            if delay > 0:
                time.sleep(delay)
            else:
                next_send = time.perf_counter()  # fell behind; do not burst

    def _recv_loop(self) -> None:
        sock = self._sock
        while not self._stop.is_set():
            try:
                data, addr = sock.recvfrom(2048)
            except TimeoutError:
                continue
            except OSError:
                # Windows raises ConnectionResetError here when an earlier
                # sendto() hit a closed port (peer app not running), and
                # WSAEMSGSIZE for oversized datagrams. Neither is fatal.
                if self._stop.is_set():
                    break
                continue
            if is_audio_packet(data):
                self.handle_audio(data, addr[0], self._clock())
            else:
                self.handle_datagram(data, addr[0], self._clock())
