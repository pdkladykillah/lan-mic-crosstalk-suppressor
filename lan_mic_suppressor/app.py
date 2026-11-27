"""Wires config, gate, network and audio together. Shared by the CLI and the GUI."""

from __future__ import annotations

import errno
from dataclasses import replace
from pathlib import Path

from .audio_engine import AudioEngine
from .config import AppConfig, save_config
from .dsp_gate import GateParams, SmartGate
from .network import PeerLink

_WSAEACCES = 10013
_WSAEADDRINUSE = 10048


def describe_bind_error(port: int, exc: OSError) -> str:
    """One sentence a user can act on, instead of the raw OS error."""
    if exc.errno in (errno.EADDRINUSE, _WSAEADDRINUSE):
        return (
            f"UDP port {port} is already in use (is this app already running?). "
            "Enter another Local Port and press Apply."
        )
    if exc.errno in (errno.EACCES, _WSAEACCES):
        return f"Windows refused access to UDP port {port}. Enter another Local Port and press Apply."
    return f"Cannot open UDP port {port}: {exc.strerror or exc}"


class AppController:
    def __init__(
        self,
        cfg: AppConfig,
        config_path: Path | None = None,
        bind_ip: str = "0.0.0.0",
    ) -> None:
        self.cfg = cfg.validated()
        self.config_path = config_path
        self.dirty = False
        self.network_error: str | None = None

        self.gate = SmartGate(GateParams.from_config(self.cfg))
        self.link = PeerLink(
            local_port=self.cfg.local_port,
            peer_ip=self.cfg.peer_ip,
            peer_port=self.cfg.peer_port,
            send_rate_hz=self.cfg.send_rate_hz,
            timeout_s=self.cfg.peer_timeout_s,
            bind_ip=bind_ip,
            shared_key=self.cfg.shared_key,
        )
        self.engine = AudioEngine(self.gate, self.link)

    # ---- network ----

    def start_network(self) -> bool:
        """Open the UDP socket. On failure `network_error` says why."""
        try:
            self.link.start()
        except OSError as exc:
            self.network_error = describe_bind_error(self.cfg.local_port, exc)
            return False
        self.network_error = None
        return True

    # ---- audio ----

    def start_engine(self) -> None:
        """Raises AudioDeviceError if the devices cannot be opened."""
        self.engine.start(self.cfg)

    def stop_engine(self) -> None:
        self.engine.stop()

    # ---- settings ----

    def update(self, **changes) -> None:
        """Change settings. Gate and peer settings apply immediately; audio
        device, sample rate and block size apply at the next engine start."""
        old = self.cfg
        cfg = replace(old, **changes).validated()
        if cfg == old:
            return
        self.cfg = cfg
        self.dirty = True
        self.gate.set_params(GateParams.from_config(cfg))
        if (cfg.peer_ip, cfg.peer_port) != (old.peer_ip, old.peer_port):
            self.link.set_peer(cfg.peer_ip, cfg.peer_port)
        if cfg.shared_key != old.shared_key:
            self.link.set_key(cfg.shared_key)
        if cfg.local_port != old.local_port:
            self.link.stop()
            self.link.set_local_port(cfg.local_port)
            self.start_network()

    def save(self) -> Path:
        path = save_config(self.cfg, self.config_path)
        self.dirty = False
        return path

    def shutdown(self) -> None:
        self.engine.stop()
        self.link.stop()
        if self.dirty:
            try:
                self.save()
            except OSError:
                pass
