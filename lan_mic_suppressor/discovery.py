"""Find the other PC on the LAN without typing its address.

Every running app broadcasts a small beacon once a second on UDP port 50506:
magic `LMCS`, version, the UDP port it receives levels on, a random instance
id (to ignore its own beacons) and the PC's name. The level protocol on port
50505 is unchanged.

`PeerTable` holds what was heard and decides, given the current settings,
whether to pair automatically. It is pure logic with an injectable clock.
"""

from __future__ import annotations

import ipaddress
import os
import socket
import struct
import threading
import time
from dataclasses import dataclass

# Windows can reserve ranges of ports for Hyper-V/WSL; on the development PC
# 50488-50587 was reserved (2026-11-30), so binding 50506 failed with
# WSAEACCES. Each app listens on the first of these ports it can open and
# sends its beacon to all of them. The first two lie below Windows' dynamic
# range (49152-65535), where such reservations are made.
DISCOVERY_PORTS = (45506, 47506, 50506)
DISCOVERY_PORT = DISCOVERY_PORTS[0]
BEACON_VERSION = 1
_MAGIC = b"LMCS"
_HEAD = struct.Struct("<4sBH8s")  # magic, version, level port, instance id
MAX_NAME_BYTES = 32
BEACON_INTERVAL_S = 1.0
EXPIRE_S = 3.0
SETTLE_S = 2.0  # one peer must be seen this long before pairing with it


@dataclass(frozen=True)
class Beacon:
    instance: bytes
    level_port: int
    name: str


@dataclass
class SeenPeer:
    ip: str
    name: str
    port: int
    first_seen: float
    last_seen: float

    @property
    def label(self) -> str:
        return f"{self.name} ({self.ip})"


def _truncate_utf8(text: str, limit: int) -> bytes:
    data = text.encode("utf-8")[:limit]
    return data.decode("utf-8", errors="ignore").encode("utf-8")  # never cut a character in half


def encode_beacon(instance: bytes, level_port: int, name: str) -> bytes:
    return _HEAD.pack(_MAGIC, BEACON_VERSION, level_port, instance) + _truncate_utf8(name, MAX_NAME_BYTES)


def decode_beacon(data: bytes) -> Beacon | None:
    if not _HEAD.size <= len(data) <= _HEAD.size + MAX_NAME_BYTES:
        return None
    magic, version, port, instance = _HEAD.unpack_from(data)
    if magic != _MAGIC or version != BEACON_VERSION or port == 0:
        return None
    try:
        name = data[_HEAD.size :].decode("utf-8").strip()
    except UnicodeDecodeError:
        return None
    return Beacon(instance, port, name or "?")


class PeerTable:
    """PCs heard recently. Thread-safe: the receiver writes, the GUI reads."""

    def __init__(self, own_instance: bytes, clock=time.monotonic) -> None:
        self._own = own_instance
        self._clock = clock
        self._peers: dict[str, SeenPeer] = {}
        self._lock = threading.Lock()

    def observe(self, beacon: Beacon, ip: str, now: float | None = None) -> None:
        if beacon.instance == self._own:
            return
        now = self._clock() if now is None else now
        with self._lock:
            seen = self._peers.get(ip)
            if seen is None or seen.name != beacon.name:
                self._peers[ip] = SeenPeer(ip, beacon.name, beacon.level_port, now, now)
            else:
                seen.port = beacon.level_port
                seen.last_seen = now

    def peers(self, now: float | None = None) -> list[SeenPeer]:
        now = self._clock() if now is None else now
        with self._lock:
            for ip in [ip for ip, p in self._peers.items() if now - p.last_seen > EXPIRE_S]:
                del self._peers[ip]
            return sorted(self._peers.values(), key=lambda p: (p.name.lower(), p.ip))

    def proposal(self, peer_ip: str, peer_port: int, peer_name: str, now: float | None = None) -> dict | None:
        """Settings to change so that we talk to the right PC, or None.

        - No peer set and exactly one PC heard for SETTLE_S: pair with it.
        - The configured PC is heard: keep its name and level port current.
        - The configured PC is silent but its name is heard at a new address
          (DHCP gave it another one): follow it.
        """
        now = self._clock() if now is None else now
        live = self.peers(now)
        if not peer_ip:
            if len(live) == 1 and now - live[0].first_seen >= SETTLE_S:
                only = live[0]
                return {"peer_ip": only.ip, "peer_port": only.port, "peer_name": only.name}
            return None
        current = next((p for p in live if p.ip == peer_ip), None)
        if current is not None:
            changes = {}
            if current.name != peer_name:
                changes["peer_name"] = current.name
            if current.port != peer_port:
                changes["peer_port"] = current.port
            return changes or None
        if peer_name:
            same_name = [p for p in live if p.name == peer_name]
            if len(same_name) == 1:
                return {"peer_ip": same_name[0].ip, "peer_port": same_name[0].port}
        return None


def broadcast_targets(ports=DISCOVERY_PORTS) -> list[tuple[str, int]]:
    """Limited broadcast plus the /24 broadcast of each local IPv4 address, on every port.

    Windows sends 255.255.255.255 out of one interface only, so the directed
    broadcasts reach the LAN on PCs with several adapters. The /24 mask is an
    assumption that fits home and small office networks.
    """
    addresses = {"255.255.255.255"}
    try:
        local = {info[4][0] for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)}
    except OSError:
        local = set()
    for address in local:
        ip = ipaddress.IPv4Address(address)
        if ip.is_loopback or ip.is_link_local:
            continue
        addresses.add(str(ipaddress.IPv4Network(f"{address}/24", strict=False).broadcast_address))
    return sorted((address, port) for address in addresses for port in ports)


class Discovery:
    """Beacon sender and receiver threads around a PeerTable."""

    def __init__(
        self,
        level_port,
        name: str | None = None,
        port: int | None = None,
        bind_ip: str = "0.0.0.0",
        targets: list[tuple[str, int]] | None = None,
        clock=time.monotonic,
    ) -> None:
        """`level_port` is a function returning the port this PC receives levels on.
        `port` pins one listening port (tests); by default the first of
        DISCOVERY_PORTS that opens is used."""
        self.instance = os.urandom(8)
        self.table = PeerTable(self.instance, clock)
        self.error: OSError | None = None
        self._level_port = level_port
        self._name = (name or socket.gethostname() or "PC")[:64]
        self._ports = (port,) if port is not None else DISCOVERY_PORTS
        self._bind = (bind_ip, self._ports[0])
        self._targets = targets
        self._sock: socket.socket | None = None
        self._stop = threading.Event()
        self._threads: list[threading.Thread] = []

    @property
    def running(self) -> bool:
        return self._sock is not None

    @property
    def port(self) -> int:
        return self._sock.getsockname()[1] if self._sock else self._bind[1]

    def start(self) -> bool:
        if self._sock is not None:
            return True
        sock = None
        for port in self._ports:
            candidate = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            try:
                candidate.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                candidate.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
                candidate.bind((self._bind[0], port))
            except OSError as exc:
                candidate.close()
                self.error = exc
                continue
            sock = candidate
            self._bind = (self._bind[0], port)
            break
        if sock is None:
            return False
        sock.settimeout(0.2)
        self.error = None
        self._sock = sock
        self._stop.clear()
        self._threads = [
            threading.Thread(target=self._send_loop, name="lmcs-beacon-send", daemon=True),
            threading.Thread(target=self._recv_loop, name="lmcs-beacon-recv", daemon=True),
        ]
        for thread in self._threads:
            thread.start()
        return True

    def stop(self) -> None:
        if self._sock is None:
            return
        self._stop.set()
        for thread in self._threads:
            thread.join(timeout=1.5)
        self._sock.close()
        self._sock = None
        self._threads = []

    def _send_loop(self) -> None:
        sock = self._sock
        targets = self._targets if self._targets is not None else broadcast_targets()
        while not self._stop.is_set():
            beacon = encode_beacon(self.instance, self._level_port(), self._name)
            for target in targets:
                try:
                    sock.sendto(beacon, target)
                except OSError:
                    pass  # adapter down or broadcast not allowed: try again next second
            self._stop.wait(BEACON_INTERVAL_S)

    def _recv_loop(self) -> None:
        sock = self._sock
        while not self._stop.is_set():
            try:
                data, addr = sock.recvfrom(128)
            except TimeoutError:
                continue
            except OSError:
                if self._stop.is_set():
                    break
                continue
            beacon = decode_beacon(data)
            if beacon is not None:
                self.table.observe(beacon, addr[0])
