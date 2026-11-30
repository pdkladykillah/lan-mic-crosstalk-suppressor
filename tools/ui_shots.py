"""Drive the real GUI through its states and save a screenshot of each.

Usage:  .venv\\Scripts\\python.exe tools\\ui_shots.py [--output NAME]

It uses the real microphone, a simulated peer on loopback and an output
device that makes no sound (default: "Steam Streaming Speakers"; pass
--output for another one). Screenshots go to build/ui-shots/. The script
also prints text contrast ratios, the Tab order, the result of driving the
controls with keys, and the width of the left panel in every state.

Screenshots are taken with PrintWindow, so they work while the screen is
locked or the window is covered.
"""

from __future__ import annotations

import argparse
import ctypes
import socket
import sys
import threading
import time
from ctypes import wintypes
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
OUT = ROOT / "build" / "ui-shots"

import customtkinter as ctk  # noqa: E402
from PIL import Image  # noqa: E402

from lan_mic_suppressor import gui, updater, ui_theme as T  # noqa: E402
from lan_mic_suppressor.app import AppController  # noqa: E402
from lan_mic_suppressor.audio_engine import DeviceInfo  # noqa: E402
from lan_mic_suppressor.config import AppConfig  # noqa: E402
from lan_mic_suppressor.discovery import Discovery  # noqa: E402
from lan_mic_suppressor.gui import App  # noqa: E402
from lan_mic_suppressor.network import PeerLink  # noqa: E402

user32, gdi32 = ctypes.windll.user32, ctypes.windll.gdi32
user32.GetDC.restype = wintypes.HDC
user32.GetDC.argtypes = [wintypes.HWND]
user32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
user32.PrintWindow.argtypes = [wintypes.HWND, wintypes.HDC, wintypes.UINT]
gdi32.CreateCompatibleDC.restype = wintypes.HDC
gdi32.CreateCompatibleDC.argtypes = [wintypes.HDC]
gdi32.CreateCompatibleBitmap.restype = wintypes.HBITMAP
gdi32.CreateCompatibleBitmap.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int]
gdi32.SelectObject.restype = wintypes.HGDIOBJ
gdi32.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
gdi32.GetDIBits.argtypes = [wintypes.HDC, wintypes.HBITMAP, wintypes.UINT, wintypes.UINT, ctypes.c_void_p, ctypes.c_void_p, wintypes.UINT]
gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
gdi32.DeleteDC.argtypes = [wintypes.HDC]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG), ("biHeight", wintypes.LONG),
        ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
        ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", wintypes.LONG), ("biYPelsPerMeter", wintypes.LONG),
        ("biClrUsed", wintypes.DWORD), ("biClrImportant", wintypes.DWORD),
    ]


def shot(widget, name: str) -> None:
    widget.update()
    hwnd = widget.winfo_id()
    w, h = widget.winfo_width(), widget.winfo_height()
    window_dc = user32.GetDC(hwnd)
    mem_dc = gdi32.CreateCompatibleDC(window_dc)
    bitmap = gdi32.CreateCompatibleBitmap(window_dc, w, h)
    old = gdi32.SelectObject(mem_dc, bitmap)
    ok = user32.PrintWindow(hwnd, mem_dc, 3)  # PW_CLIENTONLY | PW_RENDERFULLCONTENT
    header = BITMAPINFOHEADER(ctypes.sizeof(BITMAPINFOHEADER), w, -h, 1, 32, 0, 0, 0, 0, 0, 0)
    buffer = ctypes.create_string_buffer(w * h * 4)
    gdi32.GetDIBits(mem_dc, bitmap, 0, h, buffer, ctypes.byref(header), 0)
    gdi32.SelectObject(mem_dc, old)
    gdi32.DeleteObject(bitmap)
    gdi32.DeleteDC(mem_dc)
    user32.ReleaseDC(hwnd, window_dc)
    Image.frombuffer("RGB", (w, h), buffer, "raw", "BGRX", 0, 1).save(OUT / name)
    print(f"shot {name} {w}x{h}" + ("" if ok else "  PrintWindow FAILED"))


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def pump(app, seconds: float) -> None:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        app.update()
        time.sleep(0.004)


def contrast(fg: str, bg: str) -> float:
    def luminance(color: str) -> float:
        channels = (int(color[i : i + 2], 16) / 255 for i in (1, 3, 5))
        r, g, b = (c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in channels)
        return 0.2126 * r + 0.7152 * g + 0.0722 * b

    hi, lo = sorted((luminance(fg), luminance(bg)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def report_contrast() -> None:
    print("--- contrast (text needs 4.5, large text and graphics 3.0) ---")
    for name in ("TEXT", "TEXT_DIM", "GREEN_TEXT", "ORANGE_TEXT", "RED_TEXT", "YELLOW"):
        color = getattr(T, name)
        print(f"{name:12s} on PANEL {contrast(color, T.PANEL):5.2f}   on WINDOW {contrast(color, T.WINDOW):5.2f}")
    for name in ("START", "ACCENT", "GRAY"):
        print(f"white on {name:7s} {contrast('#ffffff', getattr(T, name)):5.2f}")
    for name in ("GREEN", "ORANGE"):
        print(f"white 24 px on badge {name:7s} {contrast('#ffffff', getattr(T, name)):5.2f}")
    print(f"FOCUS ring on PANEL {contrast(T.FOCUS, T.PANEL):5.2f}")


def describe(widget) -> str:
    """Name a tab stop by its owning customtkinter widget."""
    owner = widget.master if type(widget).__name__ in ("CTkCanvas", "Entry") else widget
    text = ""
    for option in ("text",):
        try:
            text = str(owner.cget(option))
        except Exception:
            pass
    return f"{type(owner).__name__}{'(' + text[:22] + ')' if text else ''}"


def tab_order(app) -> list:
    stops, widget = [], app
    for _ in range(60):
        widget = widget.tk_focusNext()
        if widget is None or widget in stops:
            break
        stops.append(widget)
    return stops


def press(app, canvas, key: str) -> None:
    canvas.focus_force()
    app.update()
    canvas.event_generate(key)
    app.update()


def left_panel_width(app) -> int:
    return app.grid_slaves(row=4, column=0)[0].winfo_width()


def height(app) -> int:
    scaling = ctk.ScalingTracker.get_window_scaling(app)
    return round(app.winfo_height() / scaling)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default="Steam Streaming Speakers", help="silent output device to run the engine on")
    parser.add_argument("--lang", default="vi", choices=("vi", "en"), help="interface language for the captures")
    parser.add_argument("--out", type=Path, help="folder for the screenshots (default build/ui-shots)")
    args = parser.parse_args()
    global OUT
    if args.out:
        OUT = args.out
    OUT.mkdir(parents=True, exist_ok=True)
    ctk.set_appearance_mode("dark")
    report_contrast()
    widths: dict[str, int] = {}
    heights: dict[str, int] = {}

    # ------------------------------------------------------------ first run, Vietnamese
    cfg = replace(AppConfig(), local_port=free_port(), language=args.lang, discovery_enabled=False)
    controller = AppController(cfg, config_path=OUT / "config-first.json", bind_ip="127.0.0.1")
    app = App(controller)
    controller.start_network()
    pump(app, 1.0)
    shot(app, "01-vi-first-run.png")
    widths["first run"] = left_panel_width(app)
    heights["first run"] = height(app)

    stops = tab_order(app)
    print(f"--- Tab order: {len(stops)} stops ---")
    print(" > ".join(describe(stop) for stop in stops))

    app.toggle_engine()  # no virtual cable chosen: the explanation must appear under Output
    pump(app, 0.5)
    print("start without output:", app.device_note.cget("text"))
    shot(app, "02-vi-start-without-output.png")

    app.peer_ip.set("192.168.1.999")
    app._on_field_edit()
    app._apply_network()
    print("bad ip:", app.peer_status.cget("text"))
    app.peer_ip.set("192.168.1.20")
    app.local_port.delete(0, "end")
    app.local_port.insert(0, "port")
    app._apply_network()
    pump(app, 0.3)
    print("bad port:", app.peer_status.cget("text"), "| advanced opened:", app._lan_open)
    shot(app, "03-vi-form-error.png")
    widths["form error"] = left_panel_width(app)
    app.quit_app()
    controller.shutdown()

    # ------------------------------------------------------------ discovery, running, auto tuning
    port_a, port_b = free_port(), free_port()
    disc_a, disc_b = free_port(), free_port()
    cfg = replace(AppConfig(), output_device=args.output, local_port=port_a, language=args.lang)
    controller = AppController(
        cfg, config_path=OUT / "config-run.json", bind_ip="127.0.0.1",
        discovery_port=disc_a, discovery_targets=[("127.0.0.1", disc_b)],
    )
    peer = PeerLink(local_port=port_b, bind_ip="127.0.0.1", peer_ip="127.0.0.1", peer_port=port_a)
    other_pc = Discovery(lambda: port_b, name="DESKTOP-B", port=disc_b, bind_ip="127.0.0.1", targets=[("127.0.0.1", disc_a)])
    level = {"db": -70.0, "run": True, "send": False}

    def feed() -> None:
        while level["run"]:
            if level["send"]:
                peer.mailbox.push(level["db"])
            time.sleep(0.005)

    threading.Thread(target=feed, daemon=True).start()
    app = App(controller)
    controller.start_network()
    pump(app, 0.6)
    print("searching:", app.peer_status.cget("text"))
    shot(app, "04-vi-searching.png")
    other_pc.start()
    pump(app, 3.5)
    print("auto pair:", controller.cfg.peer_ip, controller.cfg.peer_name, "|", app.message.cget("text"))
    shot(app, "05-vi-paired.png")

    for index, widget in enumerate((app.start_button, app.auto_switch, app.language, app.help_button)):
        widget._canvas.focus_force()
        pump(app, 0.15)
        shot(app, f"05{'abcd'[index]}-focus-{type(widget).__name__}.png")

    press(app, app.start_button._canvas, "<space>")
    peer.start()
    level["send"] = True
    pump(app, 2.0)
    print("Space on Start -> running:", controller.engine.running, "|", app.peer_status.cget("text"))
    print("setup strip offers calibration:", app._calibrate_now.winfo_ismapped(), app._skip_button.winfo_ismapped())
    shot(app, "06-vi-running-invite-calibration.png")
    heights["running"] = height(app)

    level["db"] = -10.0
    pump(app, 1.5)
    print("loud peer:", controller.gate.snapshot.state.name)
    shot(app, "07-vi-crosstalk.png")

    print("settings open before Return:", app._settings_open)
    press(app, app._settings_toggle._canvas, "<Return>")
    pump(app, 0.5)
    print("settings open after Return:", app._settings_open)
    print("settings open; tuned sliders managed:", [app._rows[k]._managed for k in ("bleed_offset_db", "remote_threshold_db", "local_threshold_db")])
    shot(app, "08-vi-settings-auto.png")
    heights["settings open"] = height(app)

    press(app, app.auto_switch._canvas, "<space>")
    pump(app, 0.3)
    print("auto off ->", controller.cfg.auto_tune, "| bleed slider enabled:", app._rows["bleed_offset_db"]._enabled)
    row = app._rows["safety_margin_db"]
    before = controller.cfg.safety_margin_db
    press(app, row.slider._canvas, "<Right>")
    print(f"Right on Biên an toàn: {before} -> {controller.cfg.safety_margin_db} | hint: {app.message.cget('text')[:50]!r}")
    shot(app, "09-vi-settings-manual.png")
    row.set_value(before)
    app._on_slider("safety_margin_db", before)
    press(app, app.auto_switch._canvas, "<space>")

    press(app, app._lan_toggle._canvas, "<Return>")
    pump(app, 0.4)
    shot(app, "10-vi-all-open.png")
    heights["everything open"] = height(app)
    press(app, app._lan_toggle._canvas, "<Return>")
    press(app, app._settings_toggle._canvas, "<Return>")

    # tuner proposal arriving through poll()
    controller._proposals.put({"bleed_offset_db": 19.5})
    pump(app, 0.3)
    print("tuned value shown:", app._rows["bleed_offset_db"].readout.cget("text"))

    # English
    press(app, app.language._canvas, "<Right>")
    pump(app, 0.6)
    print("language ->", controller.cfg.language, "| badge:", app.badge.cget("text"), "| start:", app.start_button.cget("text"))
    shot(app, "11-en-crosstalk.png")
    press(app, app.language._canvas, "<Left>")
    pump(app, 0.4)
    print("language back ->", controller.cfg.language, "| badge:", app.badge.cget("text"))

    # update banner, both languages (release object injected, nothing downloaded)
    fake = updater.Release((9, 9, 9), "v9.9.9", "https://example.invalid/a", "https://example.invalid/b", "https://example.invalid")
    app._on_update_checked(fake, None)
    pump(app, 0.3)
    shot(app, "12-vi-update-banner.png")
    heights["update banner"] = height(app)
    app._handle_background_event("update-failed", "update.verify_failed", "checksum mismatch")
    pump(app, 0.2)
    print("update failure text:", app._update_text.cget("text"))
    app._dismiss_update()

    # help window
    app.open_help()
    pump(app, 0.8)
    shot(app._help, "13-vi-help.png")
    app._help._check_now()
    pump(app, 0.2)
    print("help check (from source):", app._help._status.cget("text"))
    app._help.event_generate("<Escape>")
    pump(app, 0.3)

    # calibration: invite button opens the dialog; run it; undo
    app._calibrate_now.invoke()
    pump(app, 0.6)
    dialog = app._dialog
    shot(dialog, "14-vi-calibrate.png")
    dialog.event_generate("<Return>")
    pump(app, 5.6)
    print("calibration:", dialog._status.cget("text").replace("\n", " / "))
    shot(dialog, "15-vi-calibrate-result.png")
    print("calibrated:", controller.cfg.calibrated, "| setup strip visible:", app._setup_frame.winfo_ismapped())
    dialog.event_generate("<Escape>")
    pump(app, 0.4)

    # key mismatch
    app._toggle_lan_advanced()
    app.shared_key.insert(0, "office")
    app._apply_network()
    level["db"] = -40.0
    pump(app, 1.2)
    print("key mismatch:", app.peer_status.cget("text"))
    shot(app, "16-vi-key-mismatch.png")
    widths["key mismatch"] = left_panel_width(app)
    peer.set_key("office")
    pump(app, 1.0)
    print("same key:", app.peer_status.cget("text"))
    app._toggle_lan_advanced()

    # worst case: long device names and a port already in use
    long_in = [DeviceInfo(0, "Microphone Array (Intel® Smart Sound Technology for Digital Microphones) – Realtek(R) Audio 2", 2, 48000)]
    long_out = [
        DeviceInfo(2, "Loa (Âm thanh độ nét cao Realtek) スピーカー extended driver build 3.3.1.7 beta", 2, 48000),
        DeviceInfo(3, "CABLE Input (VB-Audio Virtual Cable)", 2, 48000),
    ]
    real_list = gui.list_devices
    gui.list_devices = lambda: (long_in, long_out, 0)
    app._refresh_devices(rescan=False)
    app._on_device("output_device", long_out[0].name)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as squatter:
        squatter.bind(("127.0.0.1", 0))
        app.local_port.delete(0, "end")
        app.local_port.insert(0, str(squatter.getsockname()[1]))
        app._apply_network()
        pump(app, 1.0)
        print("port in use:", app.peer_status.cget("text"))
        print("device note:", app.device_note.cget("text"))
        shot(app, "17-vi-worst-case.png")
        widths["worst case"] = left_panel_width(app)
        heights["worst case"] = height(app)
    gui.list_devices = real_list

    print("--- left panel width per state ---")
    for name, width in widths.items():
        print(f"{width:4d}  {name}")
    print("--- window height per state (logical px) ---")
    for name, value in heights.items():
        print(f"{value:4d}  {name}")
    print("xruns:", controller.engine.xruns, "| callback error:", controller.engine.last_error)
    level["run"] = False
    app.quit_app()
    peer.stop()
    other_pc.stop()
    controller.shutdown()
    print("done")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
