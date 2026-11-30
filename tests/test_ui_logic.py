from dataclasses import replace

import pytest

from lan_mic_suppressor import i18n
from lan_mic_suppressor.config import AppConfig
from lan_mic_suppressor.ui_logic import parse_network_fields, peer_ip_from_choice, setup_steps

OWN_IP = "192.168.1.10"


@pytest.fixture(autouse=True)
def english():
    i18n.set_language("en")


def parse(peer_ip="192.168.1.20", local_port="50505", peer_port="50505", key=""):
    return parse_network_fields(peer_ip, local_port, peer_port, key, OWN_IP)


def test_valid_fields_are_normalised():
    values, error = parse(" 192.168.1.20 ", " 50505", "40000 ", "  shared  ")
    assert error == ""
    assert values == {"peer_ip": "192.168.1.20", "local_port": 50505, "peer_port": 40000, "shared_key": "shared"}


def test_empty_peer_ip_is_allowed():
    values, error = parse(peer_ip="")
    assert error == "" and values["peer_ip"] == ""


def test_loopback_is_allowed_for_testing_on_one_pc():
    assert parse(peer_ip="127.0.0.1")[1] == ""


@pytest.mark.parametrize(
    "kwargs, fragment",
    [
        ({"peer_ip": "192.168.1.999"}, "Peer IP"),
        ({"peer_ip": "my-laptop"}, "Peer IP"),
        ({"peer_ip": "fe80::1"}, "Peer IP"),
        ({"peer_ip": OWN_IP}, "this PC"),
        ({"local_port": "0"}, "first UDP port"),
        ({"local_port": "abc"}, "first UDP port"),
        ({"local_port": ""}, "first UDP port"),
        ({"peer_port": "70000"}, "second UDP port"),
        ({"peer_port": "50505.5"}, "second UDP port"),
        ({"key": "k" * 129}, "Shared Key"),
    ],
)
def test_bad_fields_name_the_field(kwargs, fragment):
    values, error = parse(**kwargs)
    assert values is None
    assert fragment in error


def test_setup_steps_follow_the_config():
    labels = [label for label, _ in setup_steps(AppConfig(), cable_found=False)]
    assert len(labels) == 3

    def done(cfg, cable_found=False):
        return [flag for _, flag in setup_steps(cfg, cable_found)]

    assert done(AppConfig()) == [False, False, False]
    assert done(AppConfig(), cable_found=True) == [True, False, False]
    assert done(replace(AppConfig(), output_device="Speakers")) == [True, False, False]
    assert done(replace(AppConfig(), peer_ip="192.168.1.20", calibrated=True), cable_found=True) == [True, True, True]


def test_skipping_calibration_completes_setup():
    cfg = replace(AppConfig(), peer_ip="192.168.1.20", calibration_dismissed=True)
    assert [done for _, done in setup_steps(cfg, cable_found=True)] == [True, True, True]


def test_peer_ip_from_choice():
    assert peer_ip_from_choice("DESKTOP-B (192.168.1.20)") == "192.168.1.20"
    assert peer_ip_from_choice(" 192.168.1.20 ") == "192.168.1.20"


def test_every_slider_has_a_hint_in_both_languages():
    for key in (
        "bleed_offset_db",
        "safety_margin_db",
        "remote_threshold_db",
        "local_threshold_db",
        "duck_gain_db",
        "hold_ms",
        "lookahead_ms",
        "suppression_mode",
        "auto_tune",
    ):
        for language in i18n.LANGUAGES:
            assert len(i18n.text(language, f"hint.{key}")) > 20
