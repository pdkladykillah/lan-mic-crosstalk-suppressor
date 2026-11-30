"""GUI rules that need no Tk: field validation and setup steps.

Texts come from i18n in the current language.
"""

from __future__ import annotations

import ipaddress

from .config import SHARED_KEY_MAX_LENGTH, AppConfig
from .i18n import t


def _parse_port(text: str, field_key: str) -> tuple[int | None, str]:
    text = text.strip()
    if text.isascii() and text.isdigit() and 1 <= int(text) <= 65535:
        return int(text), ""
    return None, t("form.port_invalid", field=t(field_key))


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
            return None, t("form.peer_ip_invalid")
        if peer_ip == own_ip:
            return None, t("form.own_ip")
    local, error = _parse_port(local_port, "lan.local_port")
    if local is None:
        return None, error
    peer, error = _parse_port(peer_port, "lan.peer_port")
    if peer is None:
        return None, error
    shared_key = shared_key.strip()
    if len(shared_key) > SHARED_KEY_MAX_LENGTH:
        return None, t("form.key_too_long", max=SHARED_KEY_MAX_LENGTH)
    return {"peer_ip": peer_ip, "local_port": local, "peer_port": peer, "shared_key": shared_key}, ""


def peer_ip_from_choice(text: str) -> str:
    """The Peer IP box holds either an address or a discovered "NAME (ip)" label."""
    text = text.strip()
    if text.endswith(")") and "(" in text:
        return text[text.rindex("(") + 1 : -1].strip()
    return text


def setup_steps(cfg: AppConfig, cable_found: bool) -> list[tuple[str, bool]]:
    """The one-time setup, in order, as (label, done)."""
    return [
        (t("setup.output"), cfg.output_device is not None or cable_found),
        (t("setup.peer"), bool(cfg.peer_ip)),
        (t("setup.calibrate"), cfg.calibrated or cfg.calibration_dismissed),
    ]
