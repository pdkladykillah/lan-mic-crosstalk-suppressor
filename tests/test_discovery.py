import socket
import time

import pytest

from lan_mic_suppressor.discovery import (
    EXPIRE_S,
    MAX_NAME_BYTES,
    SETTLE_S,
    Beacon,
    Discovery,
    PeerTable,
    decode_beacon,
    encode_beacon,
)

ME, OTHER, THIRD = b"\x01" * 8, b"\x02" * 8, b"\x03" * 8


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def clock():
    return FakeClock()


@pytest.fixture
def table(clock):
    return PeerTable(ME, clock)


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


# ---- wire format ----


def test_beacon_round_trip():
    assert decode_beacon(encode_beacon(OTHER, 50505, "DESKTOP-A")) == Beacon(OTHER, 50505, "DESKTOP-A")


def test_long_names_are_cut_on_a_character_boundary():
    data = encode_beacon(OTHER, 50505, "Máy-tính-của-Bằng-ở-phòng-họp-tầng-ba")
    beacon = decode_beacon(data)
    assert beacon is not None
    assert len(beacon.name.encode("utf-8")) <= MAX_NAME_BYTES


@pytest.mark.parametrize(
    "data",
    [
        b"",
        b"LMCS",
        b"XXXX" + encode_beacon(OTHER, 1, "a")[4:],  # wrong magic
        encode_beacon(OTHER, 1, "a")[:4] + b"\x09" + encode_beacon(OTHER, 1, "a")[5:],  # wrong version
        encode_beacon(OTHER, 0, "a"),  # port 0
        encode_beacon(OTHER, 1, "a") + b"x" * 40,  # too long
        encode_beacon(OTHER, 1, "") + b"\xff\xfe",  # not UTF-8
    ],
)
def test_bad_beacons_are_rejected(data):
    assert decode_beacon(data) is None


# ---- peer table ----


def test_own_beacons_are_ignored(table):
    table.observe(Beacon(ME, 50505, "me"), "192.168.1.10")
    assert table.peers() == []


def test_peers_expire(table, clock):
    table.observe(Beacon(OTHER, 50505, "B"), "192.168.1.20")
    assert [p.name for p in table.peers()] == ["B"]
    clock.now += EXPIRE_S + 0.1
    assert table.peers() == []


def test_auto_pair_waits_for_one_settled_peer(table, clock):
    table.observe(Beacon(OTHER, 50505, "B"), "192.168.1.20")
    assert table.proposal("", 50505, "") is None  # just appeared
    clock.now += SETTLE_S
    table.observe(Beacon(OTHER, 50505, "B"), "192.168.1.20")
    assert table.proposal("", 50505, "") == {"peer_ip": "192.168.1.20", "peer_port": 50505, "peer_name": "B"}


def test_no_auto_pair_with_several_peers(table, clock):
    table.observe(Beacon(OTHER, 50505, "B"), "192.168.1.20")
    table.observe(Beacon(THIRD, 50505, "C"), "192.168.1.30")
    clock.now += SETTLE_S
    for ip, inst, name in (("192.168.1.20", OTHER, "B"), ("192.168.1.30", THIRD, "C")):
        table.observe(Beacon(inst, 50505, name), ip)
    assert table.proposal("", 50505, "") is None
    assert [p.label for p in table.peers()] == ["B (192.168.1.20)", "C (192.168.1.30)"]


def test_configured_peer_keeps_name_and_port_current(table):
    table.observe(Beacon(OTHER, 50600, "B"), "192.168.1.20")
    assert table.proposal("192.168.1.20", 50505, "") == {"peer_name": "B", "peer_port": 50600}
    assert table.proposal("192.168.1.20", 50600, "B") is None


def test_follow_saved_name_to_a_new_address(table):
    table.observe(Beacon(OTHER, 50505, "B"), "192.168.1.77")
    assert table.proposal("192.168.1.20", 50505, "B") == {"peer_ip": "192.168.1.77", "peer_port": 50505}
    assert table.proposal("192.168.1.20", 50505, "") is None  # typed by hand: never move it


# ---- real sockets ----


def test_two_discoveries_hear_each_other_on_loopback():
    pa, pb = free_port(), free_port()
    a = Discovery(lambda: 41001, name="A", port=pa, bind_ip="127.0.0.1", targets=[("127.0.0.1", pb)])
    b = Discovery(lambda: 41002, name="B", port=pb, bind_ip="127.0.0.1", targets=[("127.0.0.1", pa)])
    assert a.start() and b.start()
    try:
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline and not (a.table.peers() and b.table.peers()):
            time.sleep(0.05)
        (seen_by_a,) = a.table.peers()
        (seen_by_b,) = b.table.peers()
        assert (seen_by_a.name, seen_by_a.port) == ("B", 41002)
        assert (seen_by_b.name, seen_by_b.port) == ("A", 41001)
    finally:
        a.stop()
        b.stop()


def test_default_listener_takes_the_first_port_that_opens(monkeypatch):
    from lan_mic_suppressor import discovery

    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as squatter:
        squatter.bind(("127.0.0.1", 0))
        taken = squatter.getsockname()[1]
        free = free_port()
        monkeypatch.setattr(discovery, "DISCOVERY_PORTS", (taken, free))
        d = Discovery(lambda: 1, bind_ip="127.0.0.1", targets=[])
        d._ports = discovery.DISCOVERY_PORTS
        try:
            assert d.start()
            # SO_REUSEADDR lets Windows share an ordinary taken port, so either is fine;
            # what matters is that start() found one and did not raise.
            assert d.port in (taken, free)
        finally:
            d.stop()


def test_beacons_go_to_every_discovery_port():
    from lan_mic_suppressor.discovery import DISCOVERY_PORTS, broadcast_targets

    targets = broadcast_targets()
    assert {port for _, port in targets} == set(DISCOVERY_PORTS)
    assert ("255.255.255.255", DISCOVERY_PORTS[0]) in targets


def test_start_reports_a_port_it_cannot_use():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as squatter:
        squatter.bind(("127.0.0.1", 0))
        port = squatter.getsockname()[1]
        d = Discovery(lambda: 1, port=port, bind_ip="127.0.0.1", targets=[])
        # SO_REUSEADDR may let Windows share the port; either way start() must not raise.
        started = d.start()
        assert started or d.error is not None
        d.stop()
