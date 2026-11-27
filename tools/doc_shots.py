"""Screenshots for docs/HUONG-DAN-SU-DUNG.md, saved to docs/images/.

Usage:  .venv\\Scripts\\python.exe tools\\doc_shots.py [--output NAME]

The pictures are staged so they can be published: the LAN address is a
documentation address, the peer is simulated on loopback, and the engine runs
on a silent output device (--output) while the window shows VB-CABLE's name.
"""

from __future__ import annotations

import argparse
import sys
import threading
import time
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ui_shots  # noqa: E402  (also puts the project root on sys.path)

import customtkinter as ctk  # noqa: E402

from lan_mic_suppressor import audio_engine, gui  # noqa: E402
from lan_mic_suppressor.app import AppController  # noqa: E402
from lan_mic_suppressor.audio_engine import DeviceInfo  # noqa: E402
from lan_mic_suppressor.config import AppConfig  # noqa: E402
from lan_mic_suppressor.gui import App  # noqa: E402
from lan_mic_suppressor.network import PeerLink  # noqa: E402

DOCS = ui_shots.ROOT / "docs" / "images"
CABLE = "CABLE Input (VB-Audio Virtual Cable)"
MIC = "Microphone (USB Audio Device)"
THIS_PC, OTHER_PC = "192.168.1.10", "192.168.1.20"


def show_peer_address(app) -> None:
    """Display the documentation address instead of the loopback one in use."""
    app.peer_ip.delete(0, "end")
    app.peer_ip.insert(0, OTHER_PC)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default="Steam Streaming Speakers", help="silent output device to run the engine on")
    args = parser.parse_args()
    DOCS.mkdir(parents=True, exist_ok=True)
    ui_shots.OUT = DOCS
    shot, pump = ui_shots.shot, ui_shots.pump
    scratch = ui_shots.ROOT / "build" / "ui-shots"
    scratch.mkdir(parents=True, exist_ok=True)

    ctk.set_appearance_mode("dark")
    gui.get_local_ip = lambda: THIS_PC
    gui.list_devices = lambda: (
        [DeviceInfo(900, MIC, 1, 48000)],
        [DeviceInfo(901, CABLE, 2, 48000), DeviceInfo(902, "Speakers (Realtek(R) Audio)", 2, 48000)],
        900,
    )

    # 1. First start on a PC that has VB-CABLE: Output is chosen, Peer IP is next.
    controller = AppController(AppConfig(), config_path=scratch / "config-doc-first.json", bind_ip="127.0.0.1")
    app = App(controller)
    controller.start_network()
    pump(app, 1.0)
    shot(app, "01-lan-dau.png")
    app.quit_app()
    controller.shutdown()

    # 2. Normal use: engine running, the peer talking, this microphone closed.
    cfg = replace(AppConfig(), output_device=args.output, peer_ip="127.0.0.2", calibrated=True)
    controller = AppController(cfg, config_path=scratch / "config-doc-run.json", bind_ip="127.0.0.1")
    peer = PeerLink(local_port=cfg.peer_port, bind_ip="127.0.0.2", peer_ip="127.0.0.1", peer_port=cfg.local_port)
    level = {"db": -12.0, "run": True}

    def feed() -> None:
        while level["run"]:
            peer.mailbox.push(level["db"])
            time.sleep(0.005)

    app = App(controller)
    controller.start_network()
    peer.start()
    threading.Thread(target=feed, daemon=True).start()
    app.toggle_engine()
    if not controller.engine.running:
        print("engine did not start:", app.device_note.cget("text"))
        return 1
    controller.engine.output_name = CABLE
    app.output_menu.set(CABLE)
    app.input_menu.set(MIC)
    app._note_output()
    show_peer_address(app)
    pump(app, 2.0)
    print("state:", controller.gate.snapshot.state.name, "|", app.peer_status.cget("text"))
    shot(app, "02-dang-chay.png")

    # 3. Advanced rows of both panels.
    app._toggle_gate_advanced()
    app._toggle_lan_advanced()
    pump(app, 0.5)
    shot(app, "03-advanced.png")
    app._toggle_gate_advanced()
    app._toggle_lan_advanced()

    # 4. The calibration wizard.
    app._open_calibration()
    pump(app, 0.6)
    shot(app._dialog, "04-calibrate.png")
    app._dialog.close()
    pump(app, 0.3)

    level["run"] = False
    print("xruns:", controller.engine.xruns, "| callback error:", controller.engine.last_error)
    app.quit_app()
    peer.stop()
    controller.shutdown()
    print("done")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
