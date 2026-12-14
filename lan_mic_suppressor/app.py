"""Wires config, gate, network, discovery and tuning together. Shared by the CLI and the GUI.

Threads: the audio callback, the level sender/receiver, the discovery
sender/receiver and the tuner all run on their own. None of them changes the
settings. They post proposals that `poll()` applies, and `poll()` is called
from one thread only (the Tk tick, or the headless loop).
"""

from __future__ import annotations

import errno
import queue
import threading
import time
from dataclasses import replace
from pathlib import Path

from . import i18n
from .audio_engine import REFERENCE_BLOCK, AudioEngine
from .auto_tune import TUNED_KEYS, AutoTuner
from .config import AppConfig, save_config
from .crosstalk_cancel import FS, ReferencePath
from .level_recorder import LevelRecorder
from . import troubleshoot
from .audio_engine import is_virtual_cable
from .discovery import Discovery, SeenPeer
from .dsp_gate import GateParams, SmartGate
from .network import PeerLink

_WSAEACCES = 10013
_WSAEADDRINUSE = 10048
TUNER_SAMPLE_S = 0.01
TUNER_PROPOSE_S = 1.0
REFERENCE_CHECK_S = 5.0  # how often the experimental option re-measures the reference's age
# Tried in order when the configured level port cannot be opened at start-up
# (taken, or reserved by Windows; see discovery.DISCOVERY_PORTS). The peer
# learns the new port from the discovery beacon.
FALLBACK_LEVEL_PORTS = (45505, 47505)


def bind_error_code(port: int, exc: OSError) -> tuple[str, dict]:
    """(i18n key, params) of a sentence a user can act on, instead of the raw OS error."""
    if exc.errno in (errno.EADDRINUSE, _WSAEADDRINUSE):
        return "net.port_in_use", {"port": port}
    if exc.errno in (errno.EACCES, _WSAEACCES):
        return "net.port_denied", {"port": port}
    return "net.port_error", {"port": port, "reason": exc.strerror or str(exc)}


def describe_bind_error(port: int, exc: OSError) -> str:
    code, params = bind_error_code(port, exc)
    return i18n.text("en", code, **params)


class AppController:
    def __init__(
        self,
        cfg: AppConfig,
        config_path: Path | None = None,
        bind_ip: str = "0.0.0.0",
        discovery_port: int | None = None,
        discovery_targets: list[tuple[str, int]] | None = None,
    ) -> None:
        self.cfg = cfg.validated()
        self.config_path = config_path
        self.dirty = False
        self.network_error: str | None = None  # English, for the CLI
        self.network_error_code: tuple[str, dict] | None = None  # for the GUI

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
        self.discovery = Discovery(lambda: self.link.local_port, port=discovery_port, bind_ip=bind_ip, targets=discovery_targets)
        self.tuner = AutoTuner()
        self._probe: LevelRecorder | None = None  # the troubleshooting recording, not saved as "levels"
        self._probe_xruns = 0
        self._proposals: "queue.Queue[dict]" = queue.Queue()
        self._events: list[tuple[str, dict]] = []
        self._tuner_stop = threading.Event()
        self._tuner_thread: threading.Thread | None = None
        self._apply_reference()

    # ---- network ----

    def start_network(self, fallback: bool = True) -> bool:
        """Open the UDP sockets. On failure `network_error` says why.

        With `fallback`, a level port that is taken or reserved is replaced by
        the first of FALLBACK_LEVEL_PORTS that opens, and a ("port_changed",
        {old, new}) event is queued for `poll()`. Ports the user just typed
        are not replaced (`update` passes fallback=False).
        """
        try:
            self.link.start()
        except OSError as exc:
            first_error = exc
            new_port = self._try_fallback_ports() if fallback else None
            if new_port is None:
                self.network_error_code = bind_error_code(self.cfg.local_port, first_error)
                self.network_error = describe_bind_error(self.cfg.local_port, first_error)
                return False
            self._events.append(("port_changed", {"old": self.cfg.local_port, "new": new_port}))
            self.cfg = replace(self.cfg, local_port=new_port)
            self.dirty = True
        self.network_error = None
        self.network_error_code = None
        if self.cfg.discovery_enabled:
            self.discovery.start()  # failure only disables auto-discovery
        return True

    def _try_fallback_ports(self) -> int | None:
        for port in FALLBACK_LEVEL_PORTS:
            if port == self.cfg.local_port:
                continue
            self.link.set_local_port(port)
            try:
                self.link.start()
            except OSError:
                continue
            return port
        self.link.set_local_port(self.cfg.local_port)
        return None

    def discovered_peers(self) -> list[SeenPeer]:
        return self.discovery.table.peers() if self.discovery.running else []

    # ---- audio ----

    def start_engine(self) -> None:
        """Raises AudioDeviceError if the devices cannot be opened."""
        self.engine.start(self.cfg)
        self._start_tuner()

    def stop_engine(self) -> None:
        self._stop_tuner()
        self.engine.stop()

    # ---- automatic tuning ----

    def _start_tuner(self) -> None:
        if self._tuner_thread is not None and self._tuner_thread.is_alive():
            return
        self._tuner_stop.clear()
        self._tuner_thread = threading.Thread(target=self._tuner_loop, name="lmcs-tuner", daemon=True)
        self._tuner_thread.start()

    def _stop_tuner(self) -> None:
        self._tuner_stop.set()
        if self._tuner_thread is not None:
            self._tuner_thread.join(timeout=1.0)
            self._tuner_thread = None

    def _tuner_loop(self) -> None:
        next_sample = time.perf_counter()
        next_proposal = next_sample + TUNER_PROPOSE_S
        next_reference_check = next_sample + REFERENCE_CHECK_S
        while not self._tuner_stop.is_set():
            path = self.engine.reference
            if path is not None and self.engine.running and time.perf_counter() >= next_reference_check:
                next_reference_check = time.perf_counter() + REFERENCE_CHECK_S
                path.estimate_delay()  # measures the reference's age; the audio thread applies it
            cfg = self.cfg
            if cfg.auto_tune and self.engine.running:
                snap = self.gate.snapshot
                self.tuner.add(snap.remote_db, snap.local_db, cfg.remote_threshold_db)
                now = time.perf_counter()
                if now >= next_proposal:
                    next_proposal = now + TUNER_PROPOSE_S
                    changes = self.tuner.proposal({key: getattr(cfg, key) for key in TUNED_KEYS}, time.monotonic())
                    if changes:
                        self._proposals.put(changes)
            next_sample += TUNER_SAMPLE_S
            delay = next_sample - time.perf_counter()
            if delay > 0:
                self._tuner_stop.wait(delay)
            else:
                next_sample = time.perf_counter()

    # ---- applying what the background threads found ----

    def poll(self) -> list[tuple[str, dict]]:
        """Apply pending proposals. Returns events for the user interface:
        ("tuned", changes), ("paired", {name, ip}), ("moved", {name, ip}),
        ("port_changed", {old, new})."""
        events, self._events = self._events, []
        finished = self._finish_recording()
        if finished is not None:
            events.append(finished)
        while True:
            try:
                changes = self._proposals.get_nowait()
            except queue.Empty:
                break
            if self.cfg.auto_tune:
                self.update(**changes)
                events.append(("tuned", changes))
        path = self.engine.reference
        if path is not None and path.delay_ms != self.cfg.reference_delay_ms:
            # Start from the corrected microphone delay next time.
            self.update(reference_delay_ms=path.delay_ms)
        if self.cfg.discovery_enabled and self.discovery.running:
            cfg = self.cfg
            proposal = self.discovery.table.proposal(cfg.peer_ip, cfg.peer_port, cfg.peer_name)
            if proposal:
                had_peer = bool(cfg.peer_ip)
                self.update(**proposal)
                if "peer_ip" in proposal:
                    name = proposal.get("peer_name") or self.cfg.peer_name
                    events.append(("moved" if had_peer else "paired", {"name": name, "ip": proposal["peer_ip"]}))
        return events

    # ---- experimental reference cancellation ----

    def reference_supported(self, cfg: AppConfig | None = None) -> bool:
        cfg = cfg or self.cfg
        return cfg.sample_rate == FS and cfg.block_size == REFERENCE_BLOCK

    def _apply_reference(self) -> None:
        """Swap the canceller in or out to match the settings (atomic for the callback)."""
        cfg = self.cfg
        wanted = cfg.reference_cancel and self.reference_supported(cfg)
        if wanted and self.engine.reference is None:
            self.link.jitter.reset()
            path = ReferencePath(delay_ms=cfg.reference_delay_ms)
            path.max_bleed_db = cfg.safety_margin_db - cfg.bleed_offset_db
            self.engine.reference = path
        elif not wanted:
            self.engine.reference = None
        self.link.send_audio = wanted

    def reference_status(self) -> dict | None:
        """For the GUI; None while the option is off."""
        path = self.engine.reference
        if path is None:
            return None
        return {
            "receiving": self.link.receiving_audio() and path.receiving,
            "learned_s": path.adapted_blocks / 100.0,
            "erle_db": path.canceller.erle_db(),
            "delay_ms": path.delay_ms,
            "measured_age_ms": path.measured_age_ms,
            "learned": path.learned,
        }

    # ---- diagnostics ----

    def start_level_recording(self, seconds: float = 60.0) -> bool:
        """Record what the gate sees for `seconds`; poll() reports the saved file."""
        if not self.engine.running or self.engine.recorder is not None:
            return False
        self.engine.recorder = LevelRecorder(seconds)
        return True

    def recording_progress(self) -> float | None:
        recorder = self.engine.recorder
        return None if recorder is None else recorder.count / recorder.capacity

    def _finish_recording(self) -> tuple[str, dict] | None:
        recorder = self.engine.recorder
        if recorder is None or recorder is self._probe:
            return None
        if recorder.count < recorder.capacity and self.engine.running:
            return None
        self.engine.recorder = None
        if recorder.count == 0:
            return None
        try:
            path = self._save_recording(recorder, "levels")
        except OSError as exc:
            return "recording_failed", {"reason": exc.strerror or str(exc)}
        return "recording_saved", {"path": str(path)}

    def _save_recording(self, recorder: LevelRecorder, prefix: str) -> Path:
        cfg = self.cfg
        settings = {key: getattr(cfg, key) for key in (
            "bleed_offset_db", "safety_margin_db", "remote_threshold_db", "local_gate_enabled", "local_threshold_db",
            "hold_ms", "release_ms", "attack_ms", "local_hold_ms", "lookahead_ms", "auto_tune", "reference_cancel",
            "suppression_mode", "block_size", "sample_rate",
        )}
        folder = Path.home() / "Documents" / "LanMicSuppressor"
        path = folder / time.strftime(f"{prefix}-%Y%m%d-%H%M%S.csv")
        return recorder.save(path, settings)

    # ---- troubleshooting (troubleshoot.py) ----

    def troubleshoot_connection(self) -> troubleshoot.StepResult:
        """Step 1: what can be judged at once."""
        return troubleshoot.check_connection(
            running=self.engine.running,
            online=self.link.is_online(),
            auth_mismatch=self.link.auth_mismatch(),
            output_is_cable=bool(self.cfg.output_device) and is_virtual_cable(self.cfg.output_device),
            reference=self.reference_status(),
            reference_give_up_s=troubleshoot.REFERENCE_GIVE_UP_S,
        )

    def start_troubleshoot(self) -> bool:
        """Steps 2 and 3: record what the gate sees while each person talks alone."""
        if not self.engine.running or self.engine.recorder is not None:
            return False
        self._probe = LevelRecorder(troubleshoot.TOTAL_SECONDS)
        self._probe_xruns = self.engine.xruns
        self.engine.recorder = self._probe
        return True

    def troubleshoot_progress(self) -> float | None:
        probe = self._probe
        return None if probe is None else probe.count / probe.capacity

    def cancel_troubleshoot(self) -> None:
        if self._probe is not None and self.engine.recorder is self._probe:
            self.engine.recorder = None
        self._probe = None

    def finish_troubleshoot(self) -> tuple[list[troubleshoot.Finding], str | None] | None:
        """None until the recording is full; then the findings and the saved file (None if it failed)."""
        probe = self._probe
        if probe is None or (not probe.done and self.engine.running):
            return None
        self.cancel_troubleshoot()
        findings = troubleshoot.analyse(probe.rows(), self.cfg, self.engine.xruns - self._probe_xruns)
        try:
            path = str(self._save_recording(probe, "check"))
        except OSError:
            path = None
        return findings, path

    def apply_fix(self, changes: dict) -> None:
        changes = dict(changes)
        if "bleed_offset_db" in changes:
            self.apply_calibration(changes.pop("bleed_offset_db"), calibrated=changes.pop("calibrated", True))
        if changes:
            self.update(**changes)

    def apply_calibration(self, offset: float, calibrated: bool) -> None:
        self.update(bleed_offset_db=offset, calibrated=calibrated)
        self.tuner.reset_bleed()  # start learning again from the measured value

    # ---- settings ----

    def update(self, **changes) -> None:
        """Change settings. Gate and network settings apply immediately; audio
        device, sample rate and block size apply at the next engine start."""
        old = self.cfg
        if "peer_ip" in changes and changes["peer_ip"] != old.peer_ip and "peer_name" not in changes:
            changes["peer_name"] = ""  # typed by hand: stop following the old name
        cfg = replace(old, **changes).validated()
        if cfg == old:
            return
        self.cfg = cfg
        self.dirty = True
        self.gate.set_params(GateParams.from_config(cfg))
        path = self.engine.reference
        if path is not None:
            # The canceller learns only while the microphone is no louder than
            # the gate's expected bleed; a float swap, atomic for the callback.
            path.max_bleed_db = cfg.safety_margin_db - cfg.bleed_offset_db
        if (cfg.peer_ip, cfg.peer_port) != (old.peer_ip, old.peer_port):
            self.link.set_peer(cfg.peer_ip, cfg.peer_port)
        if cfg.shared_key != old.shared_key:
            self.link.set_key(cfg.shared_key)
        if (cfg.reference_cancel, cfg.sample_rate, cfg.block_size) != (old.reference_cancel, old.sample_rate, old.block_size):
            self._apply_reference()
        if cfg.local_port != old.local_port:
            self.discovery.stop()
            self.link.stop()
            self.link.set_local_port(cfg.local_port)
            self.start_network(fallback=False)
        elif cfg.discovery_enabled != old.discovery_enabled:
            if cfg.discovery_enabled and self.link.local_port and self.network_error is None:
                self.discovery.start()
            else:
                self.discovery.stop()

    def save(self) -> Path:
        path = save_config(self.cfg, self.config_path)
        self.dirty = False
        return path

    def shutdown(self) -> None:
        self.stop_engine()
        self.discovery.stop()
        self.link.stop()
        if self.dirty:
            try:
                self.save()
            except OSError:
                pass
