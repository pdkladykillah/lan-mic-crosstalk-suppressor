"""Whole-conversation behaviour of the gate, on the simulated two-person room
in tools/conversation_sim.py (10 ms blocks, syllables and gaps, 20 ms network
lag). Reported 2026-12-11: "when both PCs talk at once the mic keeps cutting
out". Before the fix the simulation cut 58 % of the local speech when both
talked and 14 % when only the local user talked.
"""

from dataclasses import replace

import pytest

from lan_mic_suppressor.dsp_gate import GateParams
from tools.conversation_sim import SCENES, run_scene

P = GateParams()


@pytest.mark.parametrize("name", ["both talk", "both talk, I am 6 dB quieter"])
def test_double_talk_keeps_my_speech(name):
    r = run_scene(SCENES[name], P)
    assert r.chopped < 0.05, f"{r.chopped:.1%} of my speech was cut"
    assert r.syllables_hit < 0.15, f"{r.syllables_hit:.1%} of my syllables were cut"


def test_my_own_voice_coming_back_from_the_peer_does_not_mute_me():
    r = run_scene(SCENES["only I talk"], P)
    assert r.chopped == 0.0
    assert r.syllables_hit == 0.0


def test_bleed_is_still_blocked_when_only_the_peer_talks():
    assert run_scene(SCENES["only the peer talks"], P).leaked < 0.03


FLUTTER = {"flutter_db": 10.0}  # real speech: the level jumps from one 10 ms block to the next


def test_fluttering_bleed_is_still_blocked():
    # Reported 2026-12-13 after 0.5.0: "the filtering does nothing any more".
    # Bleed spikes above the expected level were taken for local speech and
    # opened the gate: 25 % of the peer leaked in this scene (v0.4.0: 2 %).
    r = run_scene(replace(SCENES["only the peer talks"], **FLUTTER), P)
    assert r.leaked < 0.05, f"{r.leaked:.1%} of the peer leaked"


def test_fluttering_double_talk_keeps_my_speech():
    r = run_scene(replace(SCENES["both talk"], **FLUTTER), P)
    assert r.chopped < 0.10, f"{r.chopped:.1%} of my speech was cut"


def test_fluttering_only_me_is_never_cut():
    assert run_scene(replace(SCENES["only I talk"], **FLUTTER), P).chopped == 0.0


def test_double_talk_lets_little_of_the_peer_through():
    # In my gaps the mic only hears the peer, so it should close again.
    assert run_scene(SCENES["both talk"], P).leaked < 0.10
