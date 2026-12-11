"""Whole-conversation behaviour of the gate, on the simulated two-person room
in tools/conversation_sim.py (10 ms blocks, syllables and gaps, 20 ms network
lag). Reported 2026-12-11: "when both PCs talk at once the mic keeps cutting
out". Before the fix the simulation cut 58 % of the local speech when both
talked and 14 % when only the local user talked.
"""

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


def test_double_talk_lets_little_of_the_peer_through():
    # In my gaps the mic only hears the peer, so it should close again.
    assert run_scene(SCENES["both talk"], P).leaked < 0.10
