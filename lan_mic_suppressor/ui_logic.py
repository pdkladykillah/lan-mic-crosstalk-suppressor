"""GUI rules that need no Tk: field validation, setup steps, help texts."""

from __future__ import annotations

import ipaddress

from .config import SHARED_KEY_MAX_LENGTH, AppConfig

# Shown as a tooltip on hover and in the footer when the control has keyboard focus.
HINTS = {
    "bleed_offset_db": (
        "How much louder the other person is on their own microphone than on yours. "
        "Auto Calibrate measures it."
    ),
    "safety_margin_db": (
        "Added on top of the expected bleed. Raise it if their voice still leaks through; "
        "lower it if you are cut off when both of you talk."
    ),
    "remote_threshold_db": (
        "The other person must be louder than this before their voice can count as bleed."
    ),
    "local_threshold_db": (
        "Ordinary noise gate: your microphone closes while you are quieter than this."
    ),
    "suppression_mode": (
        "Full Mute silences your microphone while it only hears the other person. "
        "Ducking turns it down instead."
    ),
    "duck_gain_db": "How far Ducking turns your microphone down. Used only in Ducking mode.",
    "hold_ms": (
        "Keeps the microphone closed this long after the bleed ends, to cover room echo."
    ),
    "lookahead_ms": (
        "Delays your audio so the gate closes before the bleed gets through. "
        "Adds the same amount of latency."
    ),
}


def _parse_port(text: str, field: str) -> tuple[int | None, str]:
    text = text.strip()
    if text.isascii() and text.isdigit() and 1 <= int(text) <= 65535:
        return int(text), ""
    return None, f"{field} must be a number from 1 to 65535."


def parse_network_fields(
    peer_ip: str,
    local_port: str,
    peer_port: str,
    shared_key: str,
    own_ip: str,
) -> tuple[dict | None, str]:
    """Validate the LAN form. Returns (values, "") or (None, what to fix)."""
    peer_ip = peer_ip.strip()
    if peer_ip:
        try:
            ipaddress.IPv4Address(peer_ip)
        except ValueError:
            return None, "Peer IP must be an IPv4 address such as 192.168.1.20."
        if peer_ip == own_ip:
            return None, "That is the address of this PC. Enter the address shown on the other PC."
    local, error = _parse_port(local_port, "Local Port")
    if local is None:
        return None, error
    peer, error = _parse_port(peer_port, "Peer Port")
    if peer is None:
        return None, error
    shared_key = shared_key.strip()
    if len(shared_key) > SHARED_KEY_MAX_LENGTH:
        return None, f"Shared Key can be at most {SHARED_KEY_MAX_LENGTH} characters."
    return {"peer_ip": peer_ip, "local_port": local, "peer_port": peer, "shared_key": shared_key}, ""


def setup_steps(cfg: AppConfig, cable_found: bool) -> list[tuple[str, bool]]:
    """The one-time setup, in order, as (label, done)."""
    return [
        ("Choose the Output", cfg.output_device is not None or cable_found),
        ("Enter the Peer IP", bool(cfg.peer_ip)),
        ("Run Auto Calibrate", cfg.calibrated),
    ]
