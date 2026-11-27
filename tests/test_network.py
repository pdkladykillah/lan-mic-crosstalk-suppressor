import struct
import time

import pytest

from lan_mic_suppressor.constants import SILENCE_DB
from lan_mic_suppressor.network import (
    AUTH_PACKET_SIZE,
    PACKET_SIZE,
    LevelMailbox,
    PeerLink,
    decode_packet,
    derive_key,
    encode_packet,
    is_auth_mismatch,
    is_newer,
)

PEER = "192.168.1.20"


class FakeClock:
    def __init__(self) -> None:
        self.now = 100.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def clock():
    return FakeClock()


@pytest.fixture
def link(clock):
    return PeerLink(peer_ip=PEER, timeout_s=0.2, clock=clock)


# ---- wire format ----


def test_packet_is_9_bytes_and_round_trips():
    data = encode_packet(123456, -12.5)
    assert PACKET_SIZE == 9 and len(data) == 9
    assert data[0] == 1  # version
    assert decode_packet(data) == (123456, -12.5)


@pytest.mark.parametrize(
    "data",
    [
        b"",
        b"\x01" * 8,
        b"\x01" * 10,
        struct.pack("<BIf", 2, 1, -10.0),  # unknown version
        struct.pack("<BIf", 1, 1, float("nan")),
        struct.pack("<BIf", 1, 1, float("inf")),
    ],
)
def test_decode_rejects_malformed(data):
    assert decode_packet(data) is None


def test_decode_clamps_level():
    assert decode_packet(encode_packet(1, -500.0)) == (1, SILENCE_DB)
    assert decode_packet(encode_packet(1, 500.0)) == (1, 20.0)


def test_is_newer_handles_wraparound():
    assert is_newer(6, 5)
    assert not is_newer(5, 5)
    assert not is_newer(4, 5)
    assert is_newer(0, 0xFFFFFFFF)
    assert not is_newer(0xFFFFFFFF, 0)


# ---- authenticated packets (shared key) ----


def test_derive_key():
    assert derive_key("") is None and derive_key("   ") is None
    key = derive_key("correct horse")
    assert isinstance(key, bytes) and len(key) == 32
    assert derive_key("  correct horse ") == key  # surrounding spaces are a typing accident
    assert derive_key("Correct horse") != key


def test_v2_round_trip():
    key = derive_key("secret")
    data = encode_packet(7, -12.5, key)
    assert AUTH_PACKET_SIZE == 17 and len(data) == 17
    assert data[0] == 2  # version
    assert decode_packet(data, key) == (7, -12.5)


def test_v2_rejects_wrong_key_and_tampering():
    key = derive_key("secret")
    data = encode_packet(7, -12.5, key)
    assert decode_packet(data, derive_key("other")) is None
    louder = bytearray(data)
    louder[5:9] = struct.pack("<f", 0.0)  # attacker rewrites the level
    assert decode_packet(bytes(louder), key) is None
    bad_tag = bytearray(data)
    bad_tag[-1] ^= 0x01
    assert decode_packet(bytes(bad_tag), key) is None


def test_modes_do_not_mix():
    key = derive_key("secret")
    assert decode_packet(encode_packet(1, -10.0), key) is None  # plain packet, key expected
    assert decode_packet(encode_packet(1, -10.0, key)) is None  # signed packet, no key here
    assert is_auth_mismatch(encode_packet(1, -10.0), key)
    assert is_auth_mismatch(encode_packet(1, -10.0, key), None)
    assert is_auth_mismatch(encode_packet(1, -10.0, key), derive_key("other"))
    assert not is_auth_mismatch(encode_packet(1, -10.0, key), key)
    assert not is_auth_mismatch(b"garbage", key)


def test_link_counts_auth_mismatch(clock):
    link = PeerLink(peer_ip=PEER, timeout_s=0.2, shared_key="a", clock=clock)
    wrong = derive_key("b")
    for seq in range(3):
        assert not link.handle_datagram(encode_packet(seq, 0.0, wrong), PEER, clock.now)
    assert not link.is_online() and link.remote_db() == SILENCE_DB
    assert link.packets_rejected_auth == 3
    assert link.auth_mismatch()
    clock.now += 2.0
    assert not link.auth_mismatch()

    # Packets from another host never count: they are not the configured peer.
    link.handle_datagram(encode_packet(9, 0.0, wrong), "192.168.1.99", clock.now)
    assert link.packets_rejected_auth == 3

    link.set_key("b")
    assert link.handle_datagram(encode_packet(10, -15.0, wrong), PEER, clock.now)
    assert link.remote_db() == -15.0


def test_link_with_matching_keys_over_loopback():
    a = PeerLink(local_port=0, bind_ip="127.0.0.1", shared_key="same key")
    b = PeerLink(local_port=0, bind_ip="127.0.0.1", shared_key="same key")
    c = PeerLink(local_port=0, bind_ip="127.0.0.1")  # no key: must not be believed
    for link in (a, b, c):
        link.start()
    try:
        a.set_peer("127.0.0.1", b.local_port)
        b.set_peer("127.0.0.1", a.local_port)
        c.set_peer("127.0.0.1", a.local_port)
        deadline = time.monotonic() + 0.4
        while time.monotonic() < deadline:
            a.mailbox.push(-11.0)
            b.mailbox.push(-22.0)
            c.mailbox.push(0.0)
            time.sleep(0.005)
        assert a.is_online() and b.is_online()
        assert a.remote_db() == -22.0 and b.remote_db() == -11.0
        assert not c.is_online()  # c hears signed packets it cannot verify
    finally:
        for link in (a, b, c):
            link.stop()


# ---- mailbox ----


def test_mailbox_returns_peak_since_last_take():
    box = LevelMailbox(size=8)
    assert box.take_max() is None
    for level in (-40.0, -10.0, -30.0):
        box.push(level)
    assert box.take_max() == -10.0
    assert box.take_max() is None
    box.push(-50.0)
    assert box.take_max() == -50.0


def test_mailbox_overflow_keeps_newest():
    box = LevelMailbox(size=4)
    box.push(0.0)  # will be overwritten
    for level in (-40.0, -41.0, -42.0, -43.0):
        box.push(level)
    assert box.take_max() == -40.0


# ---- receive logic ----


def test_remote_level_and_timeout(link, clock):
    assert link.remote_db() == SILENCE_DB and not link.is_online()

    assert link.handle_datagram(encode_packet(1, -12.0), PEER, clock.now)
    assert link.remote_db() == -12.0 and link.is_online()

    clock.now += 0.19
    assert link.remote_db() == -12.0  # just inside the timeout: still valid
    clock.now += 0.02
    assert link.remote_db() == SILENCE_DB and not link.is_online()


def test_out_of_order_and_duplicate_packets_are_dropped(link, clock):
    assert link.handle_datagram(encode_packet(10, -10.0), PEER, clock.now)
    assert not link.handle_datagram(encode_packet(9, -50.0), PEER, clock.now)
    assert not link.handle_datagram(encode_packet(10, -50.0), PEER, clock.now)
    assert link.remote_db() == -10.0
    assert link.handle_datagram(encode_packet(11, -20.0), PEER, clock.now)
    assert link.remote_db() == -20.0
    assert (link.packets_received, link.packets_dropped) == (2, 2)


def test_packets_from_other_hosts_are_ignored(link, clock):
    assert not link.handle_datagram(encode_packet(1, 0.0), "192.168.1.99", clock.now)
    assert link.remote_db() == SILENCE_DB


def test_peer_restart_is_accepted_after_timeout(link, clock):
    link.handle_datagram(encode_packet(50_000, -10.0), PEER, clock.now)
    clock.now += 0.05
    assert not link.handle_datagram(encode_packet(0, -30.0), PEER, clock.now)  # looks stale
    clock.now += 0.3  # peer was away longer than the timeout
    assert link.handle_datagram(encode_packet(1, -30.0), PEER, clock.now)
    assert link.remote_db() == -30.0


# ---- real sockets on loopback ----


def test_two_links_exchange_levels_over_udp():
    a = PeerLink(local_port=0, bind_ip="127.0.0.1", send_rate_hz=100.0)
    b = PeerLink(local_port=0, bind_ip="127.0.0.1", send_rate_hz=100.0)
    a.start()
    b.start()
    try:
        a.set_peer("127.0.0.1", b.local_port)
        b.set_peer("127.0.0.1", a.local_port)

        deadline = time.monotonic() + 0.5
        while time.monotonic() < deadline:
            a.mailbox.push(-11.0)
            b.mailbox.push(-22.0)
            time.sleep(0.005)

        assert b.is_online() and a.is_online()
        assert b.remote_db() == -11.0
        assert a.remote_db() == -22.0
        assert a.packets_sent >= 25  # 100 Hz for 0.5 s, with generous slack

        time.sleep(0.3)  # a stops producing levels -> b must fail safe
        assert not b.is_online()
        assert b.remote_db() == SILENCE_DB
    finally:
        a.stop()
        b.stop()


def test_sending_to_a_closed_port_does_not_kill_the_receiver():
    a = PeerLink(local_port=0, bind_ip="127.0.0.1", send_rate_hz=100.0)
    b = PeerLink(local_port=0, bind_ip="127.0.0.1", send_rate_hz=100.0)
    a.start()
    b.start()
    try:
        b_port = b.local_port
        b.stop()  # port now closed: on Windows a's recvfrom() sees ConnectionResetError
        a.set_peer("127.0.0.1", b_port)
        for _ in range(20):
            a.mailbox.push(-10.0)
            time.sleep(0.005)

        b = PeerLink(local_port=b_port, bind_ip="127.0.0.1", send_rate_hz=100.0)
        b.start()
        b.set_peer("127.0.0.1", a.local_port)
        deadline = time.monotonic() + 0.3
        while time.monotonic() < deadline:
            b.mailbox.push(-33.0)
            time.sleep(0.005)
        assert a.remote_db() == -33.0  # a's receiver thread survived
    finally:
        a.stop()
        b.stop()
