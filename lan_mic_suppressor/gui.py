"""customtkinter front end.

The GUI never touches audio data. It polls `gate.snapshot` and a few counters
about 30 times a second and pushes setting changes through AppController.
"""

from __future__ import annotations

import ipaddress
import queue
import threading
import time

import customtkinter as ctk

from .app import AppController
from .audio_engine import VIRTUAL_CABLE_HINT, AudioDeviceError, list_devices, rescan_devices
from .calibration import CALIBRATION_SECONDS, collect_samples, compute_bleed_offset
from .dsp_gate import GateState
from .network import get_local_ip

APP_TITLE = "LAN Mic Crosstalk Suppressor"
TICK_MS = 33  # ~30 FPS while visible
HIDDEN_TICK_MS = 250  # in the tray: only watch for commands
METER_MIN_DB = -80.0
METER_DECAY_DB_PER_S = 60.0

WINDOW = "#16181c"
PANEL = "#23262d"
TRACK = "#101216"
TEXT_DIM = "#8b93a1"
GREEN = "#2e9d5b"
ORANGE = "#d9642b"
GRAY = "#5c6370"
RED = "#e05555"
BLUE = "#4c8dd6"
YELLOW = "#e0b341"
WHITE = "#d7dae0"

BADGES = {
    GateState.OPEN: ("MIC OPEN", GREEN),
    GateState.LOCAL_GATE: ("LOCAL GATE", GRAY),
    GateState.CROSSTALK: ("CROSSTALK MUTED", ORANGE),
}
STOPPED_BADGE = ("ENGINE STOPPED", "#3a3f4b")
NO_DEVICE = "(no devices)"
SELECT_OUTPUT = "Select output (VB-CABLE not found)"

# key, label, min, max, step, unit  (ranges from spec section 6.4)
SLIDERS = {
    "bleed_offset_db": ("Bleed Offset", 0.0, 50.0, 0.5, "dB"),
    "safety_margin_db": ("Safety Margin", -10.0, 15.0, 0.5, "dB"),
    "remote_threshold_db": ("Remote Trigger Threshold", -60.0, 0.0, 1.0, "dB"),
    "local_threshold_db": ("Local Noise Gate", -80.0, 0.0, 1.0, "dB"),
    "duck_gain_db": ("Ducking Level", -60.0, -6.0, 1.0, "dB"),
    "hold_ms": ("Hold Time", 0.0, 500.0, 10.0, "ms"),
    "lookahead_ms": ("Lookahead", 0.0, 30.0, 1.0, "ms"),
}
MODE_LABELS = {"mute": "Full Mute", "duck": "Ducking"}


class VuMeter(ctk.CTkCanvas):
    """Horizontal dB bar with named vertical marker lines."""

    BAR_HEIGHT = 20

    def __init__(self, master, markers: dict[str, str], bar_color: str) -> None:
        super().__init__(master, height=self.BAR_HEIGHT + 16, highlightthickness=0, bg=PANEL)
        self._level = METER_MIN_DB
        self._marker_values: dict[str, float | None] = {name: None for name in markers}
        self._track = self.create_rectangle(0, 0, 0, 0, fill=TRACK, width=0)
        self._ticks = [
            (db, self.create_line(0, 0, 0, 0, fill="#3a3f4b"), self.create_text(0, 0, text=f"{db}", fill=TEXT_DIM, font=("Segoe UI", 8)))
            for db in (-60, -40, -20)
        ]
        self._bar = self.create_rectangle(0, 0, 0, 0, fill=bar_color, width=0)
        self._markers = {
            name: self.create_line(0, 0, 0, 0, fill=color, width=2, state="hidden")
            for name, color in markers.items()
        }
        self.bind("<Configure>", lambda _event: self._layout())

    def _x(self, db: float) -> float:
        fraction = (min(max(db, METER_MIN_DB), 0.0) - METER_MIN_DB) / -METER_MIN_DB
        return fraction * self.winfo_width()

    def _layout(self) -> None:
        self.coords(self._track, 0, 0, self.winfo_width(), self.BAR_HEIGHT)
        for db, line, text in self._ticks:
            x = self._x(db)
            self.coords(line, x, 0, x, self.BAR_HEIGHT)
            self.coords(text, x, self.BAR_HEIGHT + 8)
        self._draw()

    def _draw(self) -> None:
        self.coords(self._bar, 0, 3, self._x(self._level), self.BAR_HEIGHT - 3)
        for name, item in self._markers.items():
            value = self._marker_values[name]
            if value is None or value <= METER_MIN_DB:
                self.itemconfigure(item, state="hidden")
            else:
                x = self._x(value)
                self.coords(item, x, 0, x, self.BAR_HEIGHT)
                self.itemconfigure(item, state="normal")

    def set(self, level_db: float, **markers: float | None) -> None:
        self._level = level_db
        self._marker_values.update(markers)
        self._draw()

    def set_color(self, color: str) -> None:
        self.itemconfigure(self._bar, fill=color)


class CalibrationDialog(ctk.CTkToplevel):
    """Spec section 6.5: 5-second Bleed Offset wizard."""

    def __init__(self, app: "App") -> None:
        super().__init__(app, fg_color=WINDOW)
        self._app = app
        self._thread: threading.Thread | None = None
        self._samples: list[tuple[float, float]] = []
        self._cancel = False
        self._started_at = 0.0

        self.title("Auto Calibrate Bleed")
        self.geometry("460x290")
        self.resizable(False, False)
        self.transient(app)
        self.protocol("WM_DELETE_WINDOW", self._close)

        ctk.CTkLabel(
            self,
            justify="left",
            wraplength=410,
            text=(
                "1. Stay silent at this PC.\n"
                "2. Ask the person next to you to talk loudly (or shout) into "
                "their microphone for 5 seconds.\n"
                "3. Press Start just before they begin.\n\n"
                "The app compares how loud they are on their microphone with how "
                "loud they are on yours, and sets Bleed Offset to the difference."
            ),
        ).pack(padx=24, pady=(22, 12), anchor="w")
        self._progress = ctk.CTkProgressBar(self)
        self._progress.set(0.0)
        self._progress.pack(fill="x", padx=24, pady=4)
        self._status = ctk.CTkLabel(self, text="", wraplength=410, justify="left")
        self._status.pack(padx=24, pady=8, anchor="w")

        buttons = ctk.CTkFrame(self, fg_color="transparent")
        buttons.pack(side="bottom", fill="x", padx=24, pady=(0, 18))
        ctk.CTkButton(buttons, text="Close", width=90, fg_color=GRAY, hover_color="#4b515c", command=self._close).pack(side="right")
        self._start = ctk.CTkButton(buttons, text="Start (5 s)", width=120, command=self._begin)
        self._start.pack(side="right", padx=8)

        # A CTkToplevel is not viewable immediately; grabbing too early fails.
        self.after(200, self._focus)

    def _focus(self) -> None:
        self.lift()
        self.focus_force()
        self.grab_set()

    def _say(self, text: str, color: str = WHITE) -> None:
        self._status.configure(text=text, text_color=color)

    def _begin(self) -> None:
        controller = self._app.c
        if not controller.engine.running:
            self._say("Start the engine first.", RED)
            return
        if not controller.link.is_online():
            self._say("The peer is offline. Start the app and the engine on the other PC.", RED)
            return
        self._cancel = False
        self._start.configure(state="disabled")
        self._started_at = time.monotonic()
        gate = controller.gate
        self._thread = threading.Thread(target=self._collect, args=(gate,), daemon=True)
        self._thread.start()
        self._poll()

    def _collect(self, gate) -> None:
        self._samples = collect_samples(lambda: gate.snapshot, should_stop=lambda: self._cancel)

    def _poll(self) -> None:
        if self._cancel:
            return
        if self._thread is not None and self._thread.is_alive():
            elapsed = time.monotonic() - self._started_at
            self._progress.set(min(elapsed / CALIBRATION_SECONDS, 1.0))
            self._say(f"Listening... {max(CALIBRATION_SECONDS - elapsed, 0.0):.0f} s left. Stay silent.")
            self.after(50, self._poll)
            return
        self._progress.set(1.0)
        result = compute_bleed_offset(self._samples, self._app.c.cfg.remote_threshold_db)
        if result.ok:
            self._app.set_slider("bleed_offset_db", result.bleed_offset_db)
            self._say(
                f"{result.message} Peer peaked at {result.peak_remote_db:.0f} dB "
                f"({result.active_windows} loud segments).",
                GREEN,
            )
        else:
            self._say(result.message, RED)
        self._start.configure(state="normal", text="Run again")

    def _close(self) -> None:
        self._cancel = True
        self.grab_release()
        self.destroy()


class App(ctk.CTk):
    def __init__(self, controller: AppController) -> None:
        super().__init__(fg_color=WINDOW)
        self.c = controller
        self.events: "queue.Queue[str]" = queue.Queue()  # commands from the tray thread
        self.tray = None

        self._sliders: dict[str, tuple] = {}
        self._save_job = None
        self._closing = False
        self._engine_wanted = False
        self._badge = None
        self._local_shown = METER_MIN_DB
        self._remote_shown = METER_MIN_DB
        self._last_tick = time.monotonic()
        self._slow_counter = 0
        self._dialog: CalibrationDialog | None = None

        self.title(APP_TITLE)
        self.geometry("980x710")
        self.minsize(900, 690)
        self.grid_columnconfigure(0, weight=2)
        self.grid_columnconfigure(1, weight=3)
        self.grid_rowconfigure(2, weight=1)

        self._build_header()
        self._build_meters()
        self._build_left()
        self._build_controls()
        self._build_footer()

        self.protocol("WM_DELETE_WINDOW", self.on_close)
        self._refresh_devices(rescan=False)
        self._set_badge(None)
        self.after(TICK_MS, self._tick)

    # ------------------------------------------------------------ layout

    def _panel(self, row: int, column: int, columnspan: int = 1) -> ctk.CTkFrame:
        frame = ctk.CTkFrame(self, fg_color=PANEL, corner_radius=10)
        frame.grid(row=row, column=column, columnspan=columnspan, sticky="nsew", padx=10, pady=6)
        return frame

    @staticmethod
    def _heading(parent, text: str) -> ctk.CTkLabel:
        return ctk.CTkLabel(parent, text=text.upper(), text_color=TEXT_DIM, font=ctk.CTkFont(size=11, weight="bold"), anchor="w")

    def _build_header(self) -> None:
        frame = ctk.CTkFrame(self, fg_color="transparent")
        frame.grid(row=0, column=0, columnspan=2, sticky="ew", padx=10, pady=(12, 4))
        frame.grid_columnconfigure(0, weight=1)
        self.badge = ctk.CTkLabel(frame, text="", height=54, corner_radius=10, text_color="white", font=ctk.CTkFont(size=24, weight="bold"))
        self.badge.grid(row=0, column=0, sticky="ew", padx=(0, 10))
        self.start_button = ctk.CTkButton(frame, text="Start Engine", width=170, height=54, font=ctk.CTkFont(size=15, weight="bold"), command=self.toggle_engine)
        self.start_button.grid(row=0, column=1)

    def _build_meters(self) -> None:
        frame = self._panel(1, 0, columnspan=2)
        frame.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(frame, text="Local Mic", width=90, anchor="w").grid(row=0, column=0, padx=(14, 6), pady=(12, 0), sticky="w")
        self.local_meter = VuMeter(frame, {"gate": WHITE, "bleed": YELLOW}, GREEN)
        self.local_meter.grid(row=0, column=1, sticky="ew", pady=(12, 0))
        self.local_value = ctk.CTkLabel(frame, text="", width=80, anchor="e", font=ctk.CTkFont(family="Consolas", size=13))
        self.local_value.grid(row=0, column=2, padx=(6, 14), pady=(12, 0))

        ctk.CTkLabel(frame, text="Remote Peer", width=90, anchor="w").grid(row=1, column=0, padx=(14, 6), pady=(6, 0), sticky="w")
        self.remote_meter = VuMeter(frame, {"trigger": YELLOW}, BLUE)
        self.remote_meter.grid(row=1, column=1, sticky="ew", pady=(6, 0))
        self.remote_value = ctk.CTkLabel(frame, text="", width=80, anchor="e", font=ctk.CTkFont(family="Consolas", size=13))
        self.remote_value.grid(row=1, column=2, padx=(6, 14), pady=(6, 0))

        legend = ctk.CTkFrame(frame, fg_color="transparent")
        legend.grid(row=2, column=1, sticky="w", pady=(0, 8))
        for text, color in (("| local gate threshold", WHITE), ("| expected bleed / remote trigger", YELLOW)):
            ctk.CTkLabel(legend, text=text, text_color=color, font=ctk.CTkFont(size=11)).pack(side="left", padx=(0, 18))

    def _build_left(self) -> None:
        frame = self._panel(2, 0)
        frame.grid_columnconfigure(1, weight=1)
        cfg = self.c.cfg

        self._heading(frame, "Audio devices").grid(row=0, column=0, columnspan=2, sticky="w", padx=14, pady=(12, 2))
        ctk.CTkLabel(frame, text="Input", anchor="w").grid(row=1, column=0, sticky="w", padx=(14, 8), pady=4)
        self.input_menu = ctk.CTkOptionMenu(frame, values=[NO_DEVICE], dynamic_resizing=False, command=lambda name: self._on_device("input_device", name))
        self.input_menu.grid(row=1, column=1, sticky="ew", padx=(0, 14), pady=4)
        ctk.CTkLabel(frame, text="Output", anchor="w").grid(row=2, column=0, sticky="w", padx=(14, 8), pady=4)
        self.output_menu = ctk.CTkOptionMenu(frame, values=[NO_DEVICE], dynamic_resizing=False, command=lambda name: self._on_device("output_device", name))
        self.output_menu.grid(row=2, column=1, sticky="ew", padx=(0, 14), pady=4)
        ctk.CTkButton(frame, text="Refresh Devices", height=26, fg_color=GRAY, hover_color="#4b515c", command=lambda: self._refresh_devices(rescan=True)).grid(row=3, column=1, sticky="e", padx=(0, 14), pady=(2, 8))

        self._heading(frame, "LAN").grid(row=4, column=0, columnspan=2, sticky="w", padx=14, pady=(10, 2))
        ctk.CTkLabel(frame, text="This PC", anchor="w").grid(row=5, column=0, sticky="w", padx=(14, 8), pady=4)
        self.local_ip = ctk.CTkLabel(frame, text=get_local_ip(), anchor="w", font=ctk.CTkFont(family="Consolas", size=14, weight="bold"))
        self.local_ip.grid(row=5, column=1, sticky="w", pady=4)

        self.peer_ip = self._entry(frame, 6, "Peer IP", cfg.peer_ip, "192.168.1.20")
        self.local_port = self._entry(frame, 7, "Local Port", str(cfg.local_port), "50505")
        self.peer_port = self._entry(frame, 8, "Peer Port", str(cfg.peer_port), "50505")
        ctk.CTkButton(frame, text="Apply", height=26, width=90, command=self._apply_network).grid(row=9, column=1, sticky="e", padx=(0, 14), pady=(2, 6))
        self.peer_status = ctk.CTkLabel(frame, text="", anchor="w", wraplength=300, justify="left")
        self.peer_status.grid(row=10, column=0, columnspan=2, sticky="w", padx=14, pady=(2, 12))

    def _entry(self, parent, row: int, label: str, value: str, placeholder: str) -> ctk.CTkEntry:
        ctk.CTkLabel(parent, text=label, anchor="w").grid(row=row, column=0, sticky="w", padx=(14, 8), pady=4)
        entry = ctk.CTkEntry(parent, placeholder_text=placeholder)
        if value:
            entry.insert(0, value)
        entry.grid(row=row, column=1, sticky="ew", padx=(0, 14), pady=4)
        entry.bind("<Return>", lambda _event: self._apply_network())
        return entry

    def _build_controls(self) -> None:
        frame = self._panel(2, 1)
        frame.grid_columnconfigure(1, weight=1)
        cfg = self.c.cfg
        self._heading(frame, "Gate").grid(row=0, column=0, columnspan=3, sticky="w", padx=14, pady=(12, 2))

        self._slider(frame, 1, "bleed_offset_db")
        ctk.CTkButton(frame, text="Auto Calibrate Bleed", height=26, command=self._open_calibration).grid(row=2, column=1, sticky="w", padx=4, pady=(0, 8))
        self._slider(frame, 3, "safety_margin_db")
        self._slider(frame, 4, "remote_threshold_db")

        self.gate_enabled = ctk.CTkCheckBox(frame, text=SLIDERS["local_threshold_db"][0], command=self._on_gate_toggle)
        if cfg.local_gate_enabled:
            self.gate_enabled.select()
        self.gate_enabled.grid(row=5, column=0, sticky="w", padx=(14, 8), pady=5)
        self._slider(frame, 5, "local_threshold_db", with_label=False)

        ctk.CTkLabel(frame, text="Suppression Mode", anchor="w").grid(row=6, column=0, sticky="w", padx=(14, 8), pady=5)
        self.mode = ctk.CTkSegmentedButton(frame, values=list(MODE_LABELS.values()), command=self._on_mode)
        self.mode.set(MODE_LABELS[cfg.suppression_mode])
        self.mode.grid(row=6, column=1, sticky="w", padx=4, pady=5)
        self._slider(frame, 7, "duck_gain_db")
        self._slider(frame, 8, "hold_ms")
        self._slider(frame, 9, "lookahead_ms")
        self._sync_enabled_states()

    def _slider(self, parent, row: int, key: str, with_label: bool = True) -> None:
        label, lo, hi, step, unit = SLIDERS[key]
        fmt = "{:.1f} {}" if step < 1 else "{:.0f} {}"
        if with_label:
            ctk.CTkLabel(parent, text=label, anchor="w").grid(row=row, column=0, sticky="w", padx=(14, 8), pady=5)
        value_label = ctk.CTkLabel(parent, width=76, anchor="e", font=ctk.CTkFont(family="Consolas", size=13))
        value_label.grid(row=row, column=2, padx=(4, 14))

        def on_change(raw: float) -> None:
            value = round(raw / step) * step + 0.0  # "+ 0.0" turns -0.0 into 0.0
            value_label.configure(text=fmt.format(value, unit))
            self.c.update(**{key: value})
            self._schedule_save()

        slider = ctk.CTkSlider(parent, from_=lo, to=hi, number_of_steps=round((hi - lo) / step), command=on_change)
        current = getattr(self.c.cfg, key)
        slider.set(current)
        value_label.configure(text=fmt.format(current, unit))
        slider.grid(row=row, column=1, sticky="ew", padx=4)
        self._sliders[key] = (slider, value_label, fmt, unit)

    def _build_footer(self) -> None:
        frame = ctk.CTkFrame(self, fg_color="transparent")
        frame.grid(row=3, column=0, columnspan=2, sticky="ew", padx=14, pady=(2, 10))
        frame.grid_columnconfigure(0, weight=1)
        self.message = ctk.CTkLabel(frame, text="", anchor="w", text_color=TEXT_DIM)
        self.message.grid(row=0, column=0, sticky="w")
        self.stats = ctk.CTkLabel(frame, text="", anchor="e", text_color=TEXT_DIM, font=ctk.CTkFont(family="Consolas", size=12))
        self.stats.grid(row=0, column=1, sticky="e", padx=(16, 0))

    # ------------------------------------------------------------ actions

    def say(self, text: str, error: bool = False) -> None:
        self.message.configure(text=text, text_color=RED if error else TEXT_DIM)

    def set_slider(self, key: str, value: float) -> None:
        """Set a slider from code (calibration) and apply it."""
        slider, value_label, fmt, unit = self._sliders[key]
        slider.set(value)
        value_label.configure(text=fmt.format(value, unit))
        self.c.update(**{key: value})
        self._schedule_save()

    def _schedule_save(self) -> None:
        if self._save_job is not None:
            self.after_cancel(self._save_job)
        self._save_job = self.after(1000, self._save)

    def _save(self) -> None:
        self._save_job = None
        if not self.c.dirty:
            return
        try:
            self.c.save()
        except OSError as exc:
            self.say(f"Cannot save settings: {exc}", error=True)

    def _sync_enabled_states(self) -> None:
        cfg = self.c.cfg
        self._sliders["local_threshold_db"][0].configure(state="normal" if cfg.local_gate_enabled else "disabled")
        self._sliders["duck_gain_db"][0].configure(state="normal" if cfg.suppression_mode == "duck" else "disabled")

    def _on_gate_toggle(self) -> None:
        self.c.update(local_gate_enabled=bool(self.gate_enabled.get()))
        self._sync_enabled_states()
        self._schedule_save()

    def _on_mode(self, label: str) -> None:
        mode = next(key for key, text in MODE_LABELS.items() if text == label)
        self.c.update(suppression_mode=mode)
        self._sync_enabled_states()
        self._schedule_save()

    def _refresh_devices(self, rescan: bool) -> None:
        was_running = self.c.engine.running
        try:
            if rescan:
                self.c.stop_engine()
                rescan_devices()
            inputs, outputs, default_input = list_devices()
        except Exception as exc:  # PortAudio missing or broken driver
            self.say(f"Cannot list audio devices: {exc}", error=True)
            return
        cfg = self.c.cfg

        in_names = [dev.name for dev in inputs] or [NO_DEVICE]
        default_name = next((dev.name for dev in inputs if dev.index == default_input), in_names[0])
        self.input_menu.configure(values=in_names)
        self.input_menu.set(cfg.input_device or default_name)

        out_names = [dev.name for dev in outputs] or [NO_DEVICE]
        cable = next((name for name in out_names if VIRTUAL_CABLE_HINT.lower() in name.lower()), SELECT_OUTPUT)
        self.output_menu.configure(values=out_names)
        self.output_menu.set(cfg.output_device or cable)

        if rescan:
            self.say(f"Found {len(inputs)} input and {len(outputs)} output devices.")
            if was_running:
                self._start_engine()

    def _on_device(self, key: str, name: str) -> None:
        if name in (NO_DEVICE, SELECT_OUTPUT):
            return
        self.c.update(**{key: name})
        self._schedule_save()
        if self.c.engine.running:
            self.c.stop_engine()
            self._start_engine()

    def _apply_network(self) -> None:
        peer_ip = self.peer_ip.get().strip()
        try:
            if peer_ip:
                ipaddress.IPv4Address(peer_ip)
            ports = [int(self.local_port.get()), int(self.peer_port.get())]
            if not all(1 <= port <= 65535 for port in ports):
                raise ValueError
        except ValueError:
            self.say("Peer IP must look like 192.168.1.20 and ports must be 1-65535.", error=True)
            return
        self.c.update(peer_ip=peer_ip, local_port=ports[0], peer_port=ports[1])
        self._schedule_save()
        self.say("Network settings applied.")

    def _open_calibration(self) -> None:
        if self._dialog is not None and self._dialog.winfo_exists():
            self._dialog.lift()
            return
        self._dialog = CalibrationDialog(self)

    def _start_engine(self) -> None:
        try:
            self.c.start_engine()
        except AudioDeviceError as exc:
            self._engine_wanted = False
            self.say(str(exc), error=True)
            return
        self._engine_wanted = True
        self.say("Engine running.")

    def toggle_engine(self) -> None:
        if self.c.engine.running:
            self._engine_wanted = False
            self.c.stop_engine()
            self.say("Engine stopped.")
        else:
            self._start_engine()

    def on_close(self) -> None:
        """Window X: hide to the tray when there is one, otherwise quit."""
        if self.tray is not None:
            self.withdraw()
        else:
            self.quit_app()

    def quit_app(self) -> None:
        self._closing = True
        self._save()
        self.destroy()

    # ------------------------------------------------------------ refresh

    def _set_badge(self, state: GateState | None) -> None:
        if state == self._badge and self.badge.cget("text"):
            return
        self._badge = state
        text, color = BADGES[state] if state is not None else STOPPED_BADGE
        self.badge.configure(text=text, fg_color=color)
        self.local_meter.set_color(color if state is not None else GRAY)

    def _drain_events(self) -> None:
        while True:
            try:
                command = self.events.get_nowait()
            except queue.Empty:
                return
            if command == "show":
                self.deiconify()
                self.lift()
                self.focus_force()
            elif command == "toggle":
                self.toggle_engine()
            elif command == "quit":
                self.quit_app()
                return

    def _tick(self) -> None:
        if self._closing:
            return
        delay = TICK_MS
        try:
            self._drain_events()
            if self._closing:
                return
            if self.state() == "withdrawn":
                delay = HIDDEN_TICK_MS
            else:
                self._refresh()
        finally:
            if not self._closing:
                self.after(delay, self._tick)

    def _refresh(self) -> None:
        now = time.monotonic()
        dt, self._last_tick = now - self._last_tick, now
        controller = self.c
        cfg = controller.cfg
        running = controller.engine.running
        online = controller.link.is_online()

        if running:
            snap = controller.gate.snapshot
            local_db, remote_db, state = snap.local_db, snap.remote_db, snap.state
            expected = snap.expected_bleed_db if online else None
        else:
            local_db, remote_db, state, expected = METER_MIN_DB, controller.link.remote_db(), None, None
            if self._engine_wanted:  # stream ended on its own
                self._engine_wanted = False
                self.say("The audio stream stopped (device disconnected?).", error=True)

        decay = METER_DECAY_DB_PER_S * dt
        self._local_shown = max(local_db, self._local_shown - decay, METER_MIN_DB)
        self._remote_shown = max(remote_db, self._remote_shown - decay, METER_MIN_DB)
        self.local_meter.set(
            self._local_shown,
            gate=cfg.local_threshold_db if cfg.local_gate_enabled else None,
            bleed=expected,
        )
        self.remote_meter.set(self._remote_shown, trigger=cfg.remote_threshold_db)
        self._set_badge(state)

        self._slow_counter += 1
        if self._slow_counter % 6:
            return
        # ~5 times a second: text that would flicker or cost too much at 30 FPS
        self.local_value.configure(text=f"{self._local_shown:6.1f} dB" if running else "")
        self.remote_value.configure(text=f"{self._remote_shown:6.1f} dB" if online else "")
        self.start_button.configure(
            text="Stop Engine" if running else "Start Engine",
            fg_color=GRAY if running else GREEN,
            hover_color="#4b515c" if running else "#267f4a",
        )
        if controller.network_error:
            self.peer_status.configure(text=controller.network_error, text_color=RED)
        elif not cfg.peer_ip:
            self.peer_status.configure(text="●  Enter the other PC's IP and press Apply", text_color=TEXT_DIM)
        elif online:
            self.peer_status.configure(text="●  Connected (Online)", text_color=GREEN)
        else:
            self.peer_status.configure(text="●  Peer Offline (Timeout)", text_color=ORANGE)

        engine, link = controller.engine, controller.link
        if engine.last_error:
            self.say(f"Audio error: {engine.last_error}", error=True)
        latency = ""
        if running:
            lat_in, lat_out = engine.latency_ms
            latency = f"latency {lat_in:.0f}+{lat_out:.0f}+{cfg.lookahead_ms:.0f} ms   "
        self.stats.configure(
            text=f"{latency}xruns {engine.xruns}   UDP sent {link.packets_sent} / received {link.packets_received}"
        )


def run_gui(controller: AppController) -> int:
    ctk.set_appearance_mode("dark")
    app = App(controller)
    controller.start_network()  # a failure is shown in the LAN panel
    try:
        from .tray import Tray

        app.tray = Tray(app.events, APP_TITLE)
        app.tray.start()
    except Exception:
        app.tray = None  # no tray available: closing the window quits
    try:
        app.mainloop()
    finally:
        if app.tray is not None:
            app.tray.stop()
        controller.shutdown()
    return 0
