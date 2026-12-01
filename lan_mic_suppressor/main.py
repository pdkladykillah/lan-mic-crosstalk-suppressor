"""Entry point: GUI by default, `--headless` for a console-only engine."""

from __future__ import annotations

import argparse
import sys
import threading
import time
from dataclasses import replace
from pathlib import Path

from . import __version__, updater
from .app import AppController
from .audio_engine import AudioDeviceError, list_devices
from .config import load_config
from .dsp_gate import GateState
from .network import get_local_ip
from .single_instance import SingleInstance

_BADGES = {
    GateState.OPEN: "MIC OPEN       ",
    GateState.LOCAL_GATE: "LOCAL GATE     ",
    GateState.CROSSTALK: "CROSSTALK MUTED",
}


def _parse_args(argv):
    parser = argparse.ArgumentParser(
        prog="lan_mic_suppressor",
        description="LAN Mic Crosstalk Suppressor",
    )
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument("--list-devices", action="store_true", help="list audio devices and exit")
    parser.add_argument("--headless", action="store_true", help="run in the console without the GUI")
    parser.add_argument("--config", type=Path, help="path to config.json")
    parser.add_argument("--input", help="input device name (or part of it)")
    parser.add_argument("--output", help="output device name (default: 'CABLE Input')")
    parser.add_argument("--peer", help="IP address of the other PC")
    parser.add_argument("--local-port", type=int)
    parser.add_argument("--peer-port", type=int)
    parser.add_argument("--key", help="shared key; the same text on both PCs signs the level packets")
    parser.add_argument("--bind", default="0.0.0.0", metavar="IP", help="local address to listen on (default: all interfaces)")
    parser.add_argument("--lang", choices=("auto", "vi", "en"), help="interface language")
    parser.add_argument("--background", action="store_true", help="start hidden in the tray and start the engine (used by Start with Windows)")
    parser.add_argument("--update", action="store_true", help="packaged .exe only: install a newer release if there is one, then exit")
    parser.add_argument("--duration", type=float, default=0.0, help="headless: stop after N seconds (0 = until Ctrl+C)")
    parser.add_argument("--save", action="store_true", help="write the options above into the config file")
    return parser.parse_args(argv)


def _print_devices() -> None:
    inputs, outputs, default_input = list_devices()
    print("Input devices:")
    for dev in inputs:
        mark = " (default)" if dev.index == default_input else ""
        print(f"  [{dev.index}] {dev.name}{mark}")
    print("Output devices:")
    for dev in outputs:
        print(f"  [{dev.index}] {dev.name}")


def _set_timer_resolution(enable: bool) -> None:
    """Ask Windows for 1 ms timer ticks so the 100 Hz sender keeps its pace."""
    if sys.platform != "win32":
        return
    import ctypes

    winmm = ctypes.windll.winmm
    (winmm.timeBeginPeriod if enable else winmm.timeEndPeriod)(1)


def _run_headless(controller: AppController, duration: float) -> int:
    cfg, gate, link, engine = controller.cfg, controller.gate, controller.link, controller.engine
    try:
        if not controller.start_network():
            print(controller.network_error, file=sys.stderr)
            return 2
        try:
            controller.start_engine()
        except AudioDeviceError as exc:
            print(f"Audio error: {exc}", file=sys.stderr)
            return 2

        lat_in, lat_out = engine.latency_ms
        print(f"Input : {engine.input_name}")
        print(f"Output: {engine.output_name}")
        print(f"Latency (PortAudio): in {lat_in:.1f} ms + out {lat_out:.1f} ms + lookahead {cfg.lookahead_ms:.1f} ms")
        print(f"This PC: {get_local_ip()}:{cfg.local_port}   Peer: {cfg.peer_ip or '(not set)'}:{cfg.peer_port}")
        print("Ctrl+C to stop.")

        deadline = time.monotonic() + duration if duration > 0 else None
        while deadline is None or time.monotonic() < deadline:
            time.sleep(0.25)
            for event, params in controller.poll():
                if event in ("paired", "moved"):
                    print(f"\nPeer: {params['name']} at {params['ip']}")
            snap = gate.snapshot
            peer = "online " if link.is_online() else "offline"
            print(
                f"\r{_BADGES[snap.state]} | local {snap.local_db:6.1f} dB | "
                f"peer {snap.remote_db:6.1f} dB ({peer}) | "
                f"bleed<= {snap.expected_bleed_db:6.1f} dB | xruns {engine.xruns}",
                end="",
                flush=True,
            )
            if engine.last_error:
                print(f"\nAudio callback error: {engine.last_error}", file=sys.stderr)
                return 1
    except KeyboardInterrupt:
        pass
    finally:
        print()
        controller.shutdown()
    print(f"Packets: sent {link.packets_sent}, received {link.packets_received}, dropped {link.packets_dropped}")
    return 0


def _run_update() -> int:
    if not updater.is_frozen():
        print("Running from source: update with git pull.")
        return 0
    try:
        release = updater.fetch_latest()
    except updater.UpdateError as exc:
        print(f"Could not reach GitHub: {exc}", file=sys.stderr)
        return 1
    if release is None:
        print(f"Already the latest version ({__version__}).")
        return 0
    exe = Path(sys.executable)
    print(f"Installing {release.version_text} into {exe} ...")
    try:
        updater.install(release, exe)
    except updater.UpdateError as exc:
        print(f"Update failed: {exc}", file=sys.stderr)
        return 1
    print("Done. The new version starts next time.")
    return 0


def _cleanup_after_update() -> None:
    """The previous .exe lingers as .old until its process has exited."""
    if updater.is_frozen():
        exe = Path(sys.executable)
        threading.Thread(target=updater.cleanup_old, args=(exe,), daemon=True).start()


def main(argv=None) -> int:
    args = _parse_args(argv)
    if args.list_devices:
        _print_devices()
        return 0
    _cleanup_after_update()
    if args.update:
        return _run_update()

    instance = None
    if not args.headless:
        # One window per session: a second copy would mix a second stream into
        # VB-CABLE. Bring the running copy to the front instead.
        instance = SingleInstance()
        if not instance.acquire():
            if not args.background:  # started with Windows twice: stay quiet
                instance.signal_existing()
            return 0

    cfg = load_config(args.config)
    overrides = {
        "input_device": args.input,
        "output_device": args.output,
        "peer_ip": args.peer,
        "local_port": args.local_port,
        "peer_port": args.peer_port,
        "shared_key": args.key,
        "language": args.lang,
    }
    cfg = replace(cfg, **{k: v for k, v in overrides.items() if v is not None})
    controller = AppController(cfg, config_path=args.config, bind_ip=args.bind)
    if args.save:
        print(f"Saved config: {controller.save()}")

    _set_timer_resolution(True)
    try:
        if args.headless:
            return _run_headless(controller, args.duration)
        try:
            from .gui import run_gui
        except ImportError as exc:
            print(
                f"GUI dependencies are missing ({exc}). Install them with "
                "'pip install customtkinter pystray Pillow' or run with --headless.",
                file=sys.stderr,
            )
            return 2
        return run_gui(controller, instance, background=args.background)
    finally:
        _set_timer_resolution(False)
