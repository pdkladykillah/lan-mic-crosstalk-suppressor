import sys
import threading
import uuid

import pytest

from lan_mic_suppressor.single_instance import SingleInstance

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="named mutex and event are Windows only")


def unique_name() -> str:
    return f"LanMicTest-{uuid.uuid4().hex}"


def test_second_copy_is_refused_and_wakes_the_first():
    name = unique_name()
    first = SingleInstance(name)
    shown = threading.Event()
    assert first.acquire()
    first.listen(shown.set)
    try:
        second = SingleInstance(name)
        assert not second.acquire()
        assert second.signal_existing()
        assert shown.wait(2.0)
    finally:
        first.release()


def test_each_signal_wakes_the_listener_again():
    name = unique_name()
    first = SingleInstance(name)
    calls = []
    woke = threading.Semaphore(0)
    assert first.acquire()
    first.listen(lambda: (calls.append(1), woke.release()))
    try:
        for _ in range(3):
            assert SingleInstance(name).signal_existing()
            assert woke.acquire(timeout=2.0)
        assert len(calls) == 3
    finally:
        first.release()


def test_release_lets_the_next_copy_run():
    name = unique_name()
    first = SingleInstance(name)
    assert first.acquire()
    first.listen(lambda: None)
    first.release()
    second = SingleInstance(name)
    assert second.acquire()
    second.release()


def test_nothing_to_signal_when_no_copy_runs():
    assert not SingleInstance(unique_name()).signal_existing()
