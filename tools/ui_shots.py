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

from lan_mic_suppressor import gui, ui_theme as T  # noqa: E402
from lan_mic_suppressor.app import AppController  # noqa: E402
from lan_mic_suppressor.audio_engine import DeviceInfo  # noqa: E402
from lan_mic_suppressor.config import AppConfig  # noqa: E402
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
    return app.grid_slaves(row=3, column=0)[0].winfo_width()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default="Steam Streaming Speakers", help="silent output device to run the engine on")
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    ctk.set_appearance_mode("dark")
    report_contrast()
    widths: dict[str, int] = {}

    # ------------------------------------------------------------ first run
    controller = AppController(replace(AppConfig(), local_port=free_port()), config_path=OUT / "config-first.json", bind_ip="127.0.0.1")
    app = App(controller)
    controller.start_network()
    pump(app, 1.0)
    shot(app, "01-first-run.png")
    widths["first run"] = left_panel_width(app)
    print("window", app.winfo_width(), "x", app.winfo_height(), "| requested height", app.winfo_reqheight())

    stops = tab_order(app)
    print(f"--- Tab order: {len(stops)} stops ---")
    print(" > ".join(describe(stop) for stop in stops))

    app.toggle_engine()  # no virtual cable chosen: the explanation must appear under Output
    pump(app, 0.5)
    print("start without output:", app.device_note.cget("text"))
    shot(app, "02-start-without-output.png")

    app.peer_ip.insert(0, "192.168.1.999")
    app._on_field_edit()
    app._apply_network()
    pump(app, 0.3)
    print("bad ip:", app.peer_status.cget("text"))
    app.peer_ip.delete(0, "end")
    app.peer_ip.insert(0, app.local_ip.cget("text"))
    app._apply_network()
    print("own ip:", app.peer_status.cget("text"))
    app.peer_ip.delete(0, "end")
    app.peer_ip.insert(0, "192.168.1.20")
    app.local_port.delete(0, "end")
    app.local_port.insert(0, "port")
    app._apply_network()
    pump(app, 0.3)
    print("bad port:", app.peer_status.cget("text"), "| advanced opened:", app._lan_open)
    shot(app, "03-form-error.png")
    widths["form error"] = left_panel_width(app)
    app.quit_app()
    controller.shutdown()

    # ------------------------------------------------------------ running
    port_a, port_b = free_port(), free_port()
    cfg = replace(AppConfig(), output_device=args.output, peer_ip="127.0.0.1", local_port=port_a, peer_port=port_b)
    controller = AppController(cfg, config_path=OUT / "config-run.json", bind_ip="127.0.0.1")
    peer = PeerLink(local_port=port_b, bind_ip="127.0.0.1", peer_ip="127.0.0.1", peer_port=port_a)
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
    shot(app, "04-stopped.png")
    widths["stopped"] = left_panel_width(app)

    # focus states of the widget kinds that are not covered further down
    for index, widget in enumerate((app.start_button, app.output_menu, app.gate_enabled, app.apply_button)):
        widget._canvas.focus_force()
        pump(app, 0.15)
        shot(app, f"04{'abcd'[index]}-focus-{type(widget).__name__}.png")
    label = app._rows["bleed_offset_db"].label
    label._label.event_generate("<Enter>")  # the binding sits on the inner tk label
    pump(app, 0.8)
    tips = [w for w in label.winfo_children() if w.winfo_class() == "Toplevel"]
    print("tooltip shown:", bool(tips), "|", tips[0].winfo_children()[0].cget("text")[:50] if tips else "")
    if tips:
        shot(tips[0], "04e-tooltip.png")
    label._label.event_generate("<Leave>")
    pump(app, 0.1)
    print("tooltip hidden:", not [w for w in label.winfo_children() if w.winfo_class() == "Toplevel"])

    # keyboard: Space on Start Engine
    press(app, app.start_button._canvas, "<space>")
    pump(app, 2.0)
    print("Space on Start Engine -> running:", controller.engine.running, "| note:", app.device_note.cget("text"))
    shot(app, "05-running-peer-offline.png")
    widths["running, peer offline"] = left_panel_width(app)

    peer.start()
    level["send"] = True
    pump(app, 1.5)
    print("quiet peer:", controller.gate.snapshot.state.name, "|", app.peer_status.cget("text"))
    widths["peer online"] = left_panel_width(app)

    level["db"] = -10.0
    pump(app, 1.5)
    print("loud peer:", controller.gate.snapshot.state.name)
    shot(app, "06-crosstalk.png")

    # keyboard on the other controls
    row = app._rows["safety_margin_db"]
    before = controller.cfg.safety_margin_db
    press(app, row.slider._canvas, "<Right>")
    press(app, row.slider._canvas, "<Right>")
    print(f"Right x2 on Safety Margin: {before} -> {controller.cfg.safety_margin_db} | footer hint: {app.message.cget('text')[:60]!r}")
    shot(app, "07-slider-focused.png")
    press(app, row.slider._canvas, "<Home>")
    print("Home:", controller.cfg.safety_margin_db)
    row.set_value(before)
    app._on_slider("safety_margin_db", before)

    press(app, app.gate_enabled._canvas, "<space>")
    print("Space on Local Noise Gate -> enabled:", controller.cfg.local_gate_enabled)
    press(app, app.mode._canvas, "<Right>")
    print("Right on Suppression Mode ->", controller.cfg.suppression_mode)
    pump(app, 0.4)
    shot(app, "08-duck-mode-gate-off.png")
    press(app, app.mode._canvas, "<Left>")
    press(app, app.gate_enabled._canvas, "<space>")
    print("back to:", controller.cfg.suppression_mode, controller.cfg.local_gate_enabled)

    press(app, app._gate_toggle._canvas, "<Return>")
    press(app, app._lan_toggle._canvas, "<Return>")
    pump(app, 0.4)
    print("advanced open (gate, lan):", app._gate_open, app._lan_open)
    shot(app, "09-advanced-open.png")
    widths["advanced open"] = left_panel_width(app)

    # shared key mismatch: the peer keeps sending unsigned packets
    app.shared_key.insert(0, "office")
    app._on_field_edit()
    pump(app, 0.2)
    shot(app, "10-unapplied-edit.png")
    app._apply_network()
    pump(app, 1.0)
    print("key mismatch:", app.peer_status.cget("text"))
    shot(app, "11-key-mismatch.png")
    widths["key mismatch"] = left_panel_width(app)
    peer.set_key("office")
    pump(app, 1.0)
    print("same key:", app.peer_status.cget("text"), "| state:", controller.gate.snapshot.state.name)
    press(app, app._gate_toggle._canvas, "<Return>")
    press(app, app._lan_toggle._canvas, "<Return>")

    # calibration: idle, running, result, undo, failure
    app._open_calibration()
    pump(app, 0.6)
    dialog = app._dialog
    shot(dialog, "12-calibration-idle.png")
    dialog.event_generate("<Return>")
    pump(app, 2.0)
    shot(dialog, "13-calibration-running.png")
    pump(app, 3.6)
    print("calibration:", dialog._status.cget("text").replace("\n", " / "))
    print("calibrated flag:", controller.cfg.calibrated, "| offset:", controller.cfg.bleed_offset_db)
    shot(dialog, "14-calibration-result.png")
    dialog._undo.invoke()
    pump(app, 0.3)
    print("after undo:", controller.cfg.bleed_offset_db, controller.cfg.calibrated, "|", dialog._status.cget("text"))
    level["db"] = -70.0
    pump(app, 0.5)
    dialog._begin()
    pump(app, 5.6)
    print("calibration failure:", dialog._status.cget("text"))
    shot(dialog, "15-calibration-failed.png")
    dialog.event_generate("<Escape>")
    pump(app, 0.4)
    print("Esc closed the dialog:", not dialog.winfo_exists())

    # sizes
    app.minsize(1, 1)
    minimum = app.winfo_reqheight()
    app.geometry(f"900x{minimum}")
    pump(app, 0.6)
    shot(app, "16-min-size.png")
    app.geometry("1600x1000")
    pump(app, 1.5)
    shot(app, "17-large.png")
    app.geometry("980x720")
    pump(app, 0.4)

    # worst-case data
    long_in = [
        DeviceInfo(0, "Microphone Array (Intel® Smart Sound Technology for Digital Microphones) – Realtek(R) Audio 2", 2, 48000),
        DeviceInfo(1, "Mic", 1, 48000),
    ]
    long_out = [
        DeviceInfo(2, "Loa (Âm thanh độ nét cao Realtek) スピーカー extended driver build 3.3.1.7 beta", 2, 48000),
        DeviceInfo(3, "CABLE Input (VB-Audio Virtual Cable)", 2, 48000),
    ]
    real_list = gui.list_devices
    gui.list_devices = lambda: (long_in, long_out, 0)
    app._refresh_devices(rescan=False)
    app.input_menu.set(long_in[0].name)
    app._on_device("output_device", long_out[0].name)  # also restarts the engine and fails: device does not exist
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as squatter:
        squatter.bind(("127.0.0.1", 0))
        app.local_port.delete(0, "end")
        app.local_port.insert(0, str(squatter.getsockname()[1]))
        app._apply_network()
        pump(app, 1.0)
        print("port in use:", app.peer_status.cget("text"))
        print("device note:", app.device_note.cget("text"))
        shot(app, "18-worst-case.png")
        widths["worst case"] = left_panel_width(app)
    gui.list_devices = real_list

    print("--- left panel width per state ---")
    for name, width in widths.items():
        print(f"{width:4d}  {name}")
    print("xruns:", controller.engine.xruns, "| callback error:", controller.engine.last_error)
    level["run"] = False
    app.quit_app()
    peer.stop()
    controller.shutdown()
    print("done")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
