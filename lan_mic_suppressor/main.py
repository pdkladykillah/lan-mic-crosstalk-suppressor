"""Headless entry point (milestone 1). The GUI arrives in milestone 2."""

from __future__ import annotations

import argparse
import sys
import time
from dataclasses import replace
from pathlib import Path

from . import __version__
from .audio_engine import AudioDeviceError, AudioEngine, list_devices
from .config import load_config, save_config
from .dsp_gate import GateParams, GateState, SmartGate
from .network import PeerLink, get_local_ip

_BADGES = {
    GateState.OPEN: "MIC OPEN       ",
    GateState.LOCAL_GATE: "LOCAL GATE     ",
    GateState.CROSSTALK: "CROSSTALK MUTED",
}


def _parse_args(argv):
    parser = argparse.ArgumentParser(
        prog="lan_mic_suppressor",
        description="LAN Mic Crosstalk Suppressor (headless engine)",
    )
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument("--list-devices", action="store_true", help="list audio devices and exit")
    parser.add_argument("--config", type=Path, help="path to config.json")
    parser.add_argument("--input", help="input device name (or part of it)")
    parser.add_argument("--output", help="output device name (default: 'CABLE Input')")
    parser.add_argument("--peer", help="IP address of the other PC")
    parser.add_argument("--local-port", type=int)
    parser.add_argument("--peer-port", type=int)
    parser.add_argument("--duration", type=float, default=0.0, help="stop after N seconds (0 = run until Ctrl+C)")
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


def main(argv=None) -> int:
    args = _parse_args(argv)
    if args.list_devices:
        _print_devices()
        return 0

    cfg = load_config(args.config)
    overrides = {
        "input_device": args.input,
        "output_device": args.output,
        "peer_ip": args.peer,
        "local_port": args.local_port,
        "peer_port": args.peer_port,
    }
    cfg = replace(cfg, **{k: v for k, v in overrides.items() if v is not None}).validated()
    if args.save:
        print(f"Saved config: {save_config(cfg, args.config)}")

    gate = SmartGate(GateParams.from_config(cfg))
    link = PeerLink(
        local_port=cfg.local_port,
        peer_ip=cfg.peer_ip,
        peer_port=cfg.peer_port,
        send_rate_hz=cfg.send_rate_hz,
        timeout_s=cfg.peer_timeout_s,
    )
    engine = AudioEngine(gate, link)

    _set_timer_resolution(True)
    try:
        try:
            link.start()
        except OSError as exc:
            print(f"Cannot bind UDP port {cfg.local_port}: {exc}", file=sys.stderr)
            return 2
        try:
            engine.start(cfg)
        except AudioDeviceError as exc:
            print(f"Audio error: {exc}", file=sys.stderr)
            return 2

        lat_in, lat_out = engine.latency_ms
        print(f"Input : {engine.input_name}")
        print(f"Output: {engine.output_name}")
        print(f"Latency (PortAudio): in {lat_in:.1f} ms + out {lat_out:.1f} ms + lookahead {cfg.lookahead_ms:.1f} ms")
        print(f"This PC: {get_local_ip()}:{cfg.local_port}   Peer: {cfg.peer_ip or '(not set)'}:{cfg.peer_port}")
        print("Ctrl+C to stop.")

        deadline = time.monotonic() + args.duration if args.duration > 0 else None
        while deadline is None or time.monotonic() < deadline:
            time.sleep(0.25)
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
        engine.stop()
        link.stop()
        _set_timer_resolution(False)
    print(f"Packets: sent {link.packets_sent}, received {link.packets_received}, dropped {link.packets_dropped}")
    return 0
