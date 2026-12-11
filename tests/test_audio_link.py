import socket
import time

import numpy as np
import pytest

from lan_mic_suppressor.audio_link import (
    BLOCK,
    JitterBuffer,
    SendRing,
    decode_audio,
    encode_audio,
    is_audio_packet,
)
from lan_mic_suppressor.network import PeerLink, derive_key, encode_packet

KEY = derive_key("secret")


def ramp(start=0.0):
    return (np.arange(BLOCK, dtype=np.float32) / BLOCK * 0.5 + start).astype(np.float32)


# ---- wire format ----


@pytest.mark.parametrize("key", [None, KEY])
def test_audio_round_trip(key):
    block = ramp() - 0.25
    data = encode_audio(7, block, key)
    assert len(data) == 7 + 2 * BLOCK + (8 if key else 0)
    sequence, samples = decode_audio(data, key)
    assert sequence == 7
    assert np.allclose(samples, block, atol=1 / 16384)


def test_audio_packets_are_told_apart_from_level_packets():
    assert is_audio_packet(encode_audio(1, ramp()))
    assert is_audio_packet(encode_audio(1, ramp(), KEY))
    assert not is_audio_packet(encode_packet(1, -10.0))
    assert not is_audio_packet(encode_packet(1, -10.0, KEY))


def test_audio_needs_the_right_key_and_length():
    signed = encode_audio(1, ramp(), KEY)
    assert decode_audio(signed, derive_key("other")) is None
    assert decode_audio(signed) is None
    assert decode_audio(encode_audio(1, ramp()), KEY) is None
    tampered = bytearray(signed)
    tampered[20] ^= 1
    assert decode_audio(bytes(tampered), KEY) is None
    assert decode_audio(encode_audio(1, ramp())[:-2]) is None


# ---- rings ----


def test_send_ring_drops_when_full():
    ring = SendRing(slots=2)
    for i in range(3):
        ring.push(np.full(BLOCK, i, dtype=np.float32))
    assert ring.pop()[0] == 0
    assert ring.pop()[0] == 1
    assert ring.pop() is None


def test_jitter_buffer_waits_for_its_target_then_plays_in_order():
    jb = JitterBuffer(target=2 * BLOCK)
    out = np.zeros(BLOCK, dtype=np.float32)
    jb.put(0, np.full(BLOCK, 0.1, dtype=np.float32))
    assert not jb.read(out) and not out.any()  # below the target: wait
    jb.put(1, np.full(BLOCK, 0.2, dtype=np.float32))
    assert jb.read(out) and np.allclose(out, 0.1)  # one block in, one out, as in real use
    jb.put(2, np.full(BLOCK, 0.3, dtype=np.float32))
    assert jb.read(out) and np.allclose(out, 0.2)


def test_lost_packets_are_silence_and_marked_unusable():
    jb = JitterBuffer(target=BLOCK)
    out = np.zeros(BLOCK, dtype=np.float32)
    jb.put(0, np.full(BLOCK, 0.1, dtype=np.float32))
    assert jb.read(out) and np.allclose(out, 0.1)
    jb.put(2, np.full(BLOCK, 0.3, dtype=np.float32))  # 1 was lost: silence takes its place
    jb.put(1, np.full(BLOCK, 0.9, dtype=np.float32))  # arrives late: ignored
    assert jb.lost == 1
    assert not jb.read(out)  # the gap: not to be trusted or learned from
    assert np.count_nonzero(out) <= 1  # silence (one sample may come from the next block)
    jb.put(3, np.full(BLOCK, 0.4, dtype=np.float32))  # the stream goes on
    assert jb.read(out) and np.median(out) == pytest.approx(0.3, abs=1e-3)


def test_drift_is_absorbed_one_sample_at_a_time():
    jb = JitterBuffer(target=2 * BLOCK)
    out = np.zeros(BLOCK, dtype=np.float32)
    # The sender's sound card is 0.1 % fast (ten times a bad real one): every
    # 1000 blocks it sends one extra. One sample per block can absorb 0.2 %.
    sequence = 0
    for i in range(1, 6001):
        jb.put(sequence, np.zeros(BLOCK, dtype=np.float32))
        sequence += 1
        if i % 1000 == 0:
            jb.put(sequence, np.zeros(BLOCK, dtype=np.float32))
            sequence += 1
        jb.read(out)
        assert jb.fill < 3 * BLOCK + 2  # never runs away
    assert jb.adjustments > 0 and jb.resyncs == 0


def test_underrun_waits_for_the_target_again():
    jb = JitterBuffer(target=BLOCK)
    out = np.zeros(BLOCK, dtype=np.float32)
    jb.put(0, np.full(BLOCK, 0.1, dtype=np.float32))
    assert jb.read(out)
    assert not jb.read(out)
    assert jb.underruns == 1


# ---- over real sockets ----


def free_port():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_two_links_exchange_audio_only_while_sending_is_on():
    a = PeerLink(local_port=0, bind_ip="127.0.0.1", shared_key="k")
    b = PeerLink(local_port=0, bind_ip="127.0.0.1", shared_key="k")
    a.start()
    b.start()
    try:
        a.set_peer("127.0.0.1", b.local_port)
        b.set_peer("127.0.0.1", a.local_port)
        a.audio_out.push(ramp())
        time.sleep(0.05)
        assert b.audio_received == 0  # a's option is off: nothing goes out
        a.send_audio = True
        deadline = time.monotonic() + 1.0
        while time.monotonic() < deadline and b.audio_received < 5:
            a.audio_out.push(ramp())
            time.sleep(0.01)
        assert b.audio_received >= 5 and b.receiving_audio()
        assert b.jitter.fill >= BLOCK
    finally:
        a.stop()
        b.stop()


def test_audio_from_another_host_is_ignored():
    link = PeerLink(peer_ip="192.168.1.20")
    assert not link.handle_audio(encode_audio(1, ramp()), "192.168.1.99", 0.0)
    assert link.handle_audio(encode_audio(1, ramp()), "192.168.1.20", 0.0)
