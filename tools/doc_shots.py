"""Screenshots for docs/HUONG-DAN-SU-DUNG.md, saved to docs/images/.

Usage:  .venv\\Scripts\\python.exe tools\\doc_shots.py [--output NAME]

The pictures are staged so they can be published: this PC's address is a
documentation address, the device names are examples, and the other PC
("DESKTOP-B") is simulated on loopback. The engine runs on a silent output
device (--output) while the window shows VB-CABLE's name. Interface language
is Vietnamese; `--lang en` writes the same pictures in English to
docs/images/en/ for docs/USER-GUIDE.md and docs/INTRO.md.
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

from lan_mic_suppressor import gui  # noqa: E402
from lan_mic_suppressor.app import AppController  # noqa: E402
from lan_mic_suppressor.audio_engine import DeviceInfo  # noqa: E402
from lan_mic_suppressor.config import AppConfig  # noqa: E402
from lan_mic_suppressor.discovery import Discovery  # noqa: E402
from lan_mic_suppressor.gui import App  # noqa: E402
from lan_mic_suppressor.network import PeerLink  # noqa: E402

DOCS = ui_shots.ROOT / "docs" / "images"
CABLE = "CABLE Input (VB-Audio Virtual Cable)"
MIC = "Microphone (USB Audio Device)"
THIS_PC, OTHER_PC = "192.168.1.10", "192.168.1.20"


def stage(app) -> None:
    """Show what a real user sees: VB-CABLE as Output, default ports, no test-only warning."""
    from lan_mic_suppressor.i18n import t

    app.output_menu.set(CABLE)
    app._note(None)
    if app._lan_open:
        app._lan_toggle.configure(text=t("common.hide_advanced"))
    else:
        app._lan_toggle.configure(text=t("lan.show_advanced", local=50505, peer=50505, keystate=t("lan.no_key")))
    for entry in (app.local_port, app.peer_port):
        entry.delete(0, "end")
        entry.insert(0, "50505")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default="Steam Streaming Speakers", help="silent output device to run the engine on")
    parser.add_argument("--lang", choices=("vi", "en"), default="vi",
                        help="interface language; English pictures go to docs/images/en for the English docs")
    args = parser.parse_args()
    out = DOCS if args.lang == "vi" else DOCS / "en"
    out.mkdir(parents=True, exist_ok=True)
    for old in out.glob("*.png"):
        old.unlink()
    ui_shots.OUT = out
    shot, pump, free_port = ui_shots.shot, ui_shots.pump, ui_shots.free_port
    scratch = ui_shots.ROOT / "build" / "ui-shots"
    scratch.mkdir(parents=True, exist_ok=True)

    ctk.set_appearance_mode("dark")
    gui.get_local_ip = lambda: THIS_PC
    gui.list_devices = lambda: (
        [DeviceInfo(900, MIC, 1, 48000)],
        [DeviceInfo(901, CABLE, 2, 48000), DeviceInfo(902, "Speakers (Realtek(R) Audio)", 2, 48000)],
        900,
    )

    port_a, port_b, disc_a, disc_b = free_port(), free_port(), free_port(), free_port()
    cfg = replace(AppConfig(), output_device=args.output, local_port=port_a, language=args.lang)
    controller = AppController(
        cfg, config_path=scratch / "config-doc.json", bind_ip="127.0.0.1",
        discovery_port=disc_a, discovery_targets=[("127.0.0.1", disc_b)],
    )
    peer = PeerLink(local_port=port_b, bind_ip="127.0.0.1", peer_ip="127.0.0.1", peer_port=port_a)
    other_pc = Discovery(lambda: port_b, name="DESKTOP-B", port=disc_b, bind_ip="127.0.0.1", targets=[("127.0.0.1", disc_a)])
    level = {"db": -60.0, "run": True}

    def feed() -> None:
        while level["run"]:
            peer.mailbox.push(level["db"])
            time.sleep(0.005)

    app = App(controller)
    controller.start_network()
    pump(app, 1.0)
    stage(app)
    pump(app, 0.3)
    shot(app, "01-mo-lan-dau.png")  # looking for the other PC

    other_pc.start()
    pump(app, 3.5)
    app.peer_ip.set(OTHER_PC)  # show the documentation address instead of loopback
    app.toggle_engine()
    if not controller.engine.running:
        print("engine did not start:", app.device_note.cget("text"))
        return 1
    controller.engine.output_name = CABLE
    stage(app)
    peer.start()
    threading.Thread(target=feed, daemon=True).start()
    pump(app, 2.0)
    stage(app)
    print("paired with:", controller.cfg.peer_name, "|", app.peer_status.cget("text"))
    shot(app, "02-moi-hieu-chuan.png")  # connected, the strip offers calibration

    app._open_calibration()
    pump(app, 0.6)
    shot(app._dialog, "03-hieu-chuan.png")
    app._dialog.close()
    pump(app, 0.3)

    controller.update(calibrated=True)
    app._refresh_setup()
    level["db"] = -12.0
    pump(app, 1.5)
    stage(app)
    print("state:", controller.gate.snapshot.state.name)
    shot(app, "04-dang-chay.png")  # the neighbour talks, this microphone is closed

    app._toggle_settings()
    app._toggle_lan_advanced()
    stage(app)
    pump(app, 0.6)
    shot(app, "05-tat-ca-thong-so.png")
    app._toggle_settings()
    app._toggle_lan_advanced()

    # Readers run the .exe: show its Help window, where the Start menu and
    # startup options are enabled, not the "only in the .exe" note.
    from lan_mic_suppressor import updater
    updater.is_frozen = lambda: True
    app.open_help()
    pump(app, 0.8)
    shot(app._help, "06-huong-dan.png")
    app._help.destroy()

    level["run"] = False
    print("xruns:", controller.engine.xruns, "| callback error:", controller.engine.last_error)
    app.quit_app()
    peer.stop()
    other_pc.stop()
    controller.shutdown()
    print("done")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
