"""Wires config, gate, network and audio together. Shared by the CLI and the GUI."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from .audio_engine import AudioEngine
from .config import AppConfig, save_config
from .dsp_gate import GateParams, SmartGate
from .network import PeerLink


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
        )
        self.engine = AudioEngine(self.gate, self.link)

    # ---- network ----

    def start_network(self) -> bool:
        """Open the UDP socket. On failure `network_error` says why."""
        try:
            self.link.start()
        except OSError as exc:
            self.network_error = f"Cannot open UDP port {self.cfg.local_port}: {exc}"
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
