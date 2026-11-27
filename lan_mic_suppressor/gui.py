"""customtkinter main window.

The GUI never touches audio data. It polls `gate.snapshot` and a few counters
about 30 times a second and pushes setting changes through AppController.
"""

from __future__ import annotations

import queue
import time

import customtkinter as ctk

from . import ui_theme as T
from .app import AppController
from .audio_engine import AudioDeviceError, is_virtual_cable, list_devices, rescan_devices
from .calibration_dialog import CalibrationDialog
from .dsp_gate import GateState
from .network import get_local_ip
from .ui_logic import HINTS, parse_network_fields, setup_steps
from .ui_widgets import (
    METER_MIN_DB,
    NO_READING,
    SliderRow,
    Tooltip,
    VuMeter,
    focusable_button,
    focusable_checkbox,
    focusable_option_menu,
    focusable_segmented,
)

APP_TITLE = "LAN Mic Crosstalk Suppressor"
TICK_MS = 33  # ~30 FPS while visible
HIDDEN_TICK_MS = 250  # in the tray: only watch for commands
METER_DECAY_DB_PER_S = 60.0
INFO_SECONDS = 5.0
START_WIDTH = 980
MIN_WIDTH = 900
LEFT_WIDTH = 356  # fixed, so the layout does not move when a status text changes
LABEL_WIDTH = 96
FIELD_WIDTH = 226
NOTE_WRAP = 316

BADGES = {
    GateState.OPEN: ("MIC OPEN", T.GREEN),
    GateState.LOCAL_GATE: ("LOCAL GATE", T.GRAY),
    GateState.CROSSTALK: ("CROSSTALK MUTED", T.ORANGE),
}
STOPPED_BADGE = ("ENGINE STOPPED", T.STOPPED)
NO_DEVICE = "(no devices)"
SELECT_OUTPUT = "Select output (VB-CABLE not found)"
SPEAKER_WARNING = "This Output is not a virtual cable: your microphone will be played out loud on it."
TRAY_NOTICE = "Still running. Your microphone is still being processed. Right-click this icon to quit."

# key: label, min, max, step, unit  (ranges from spec section 6.4)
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


class App(ctk.CTk):
    def __init__(self, controller: AppController) -> None:
        super().__init__(fg_color=T.WINDOW)
        self.c = controller
        self.events: "queue.Queue[str]" = queue.Queue()  # commands from the tray thread
        self.tray = None

        self._rows: dict[str, SliderRow] = {}
        self._save_job = None
        self._message_job = None
        self._message_kind = ""  # "", "info", "hint" or "error"
        self._note_kind = ""  # "", "warning" or "error" under the device menus
        self._form_error = ""  # LAN form problem, shown in the LAN panel
        self._reported_error: str | None = None
        self._closing = False
        self._fitted = False
        self._engine_wanted = False
        self._tray_notice_shown = False
        self._cable_found = False
        self._badge = None
        self._setup_state: list | None = None
        self._peer_text = None
        self._local_shown = METER_MIN_DB
        self._remote_shown = METER_MIN_DB
        self._last_tick = time.monotonic()
        self._slow_counter = 0
        self._dialog: CalibrationDialog | None = None

        self.title(APP_TITLE)
        self.grid_columnconfigure(0, weight=0, minsize=LEFT_WIDTH)
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(3, weight=1)

        self._build_header()
        self._build_setup()
        self._build_meters()
        self._build_left()
        self._build_controls()
        self._build_footer()
        self._fit_window()

        self.protocol("WM_DELETE_WINDOW", self.on_close)
        self._refresh_devices(rescan=False)
        self._set_badge(None)
        self._sync_apply()
        self._refresh_setup()
        self.after(TICK_MS, self._tick)

    # ------------------------------------------------------------ layout

    def _panel(self, row: int, column: int, columnspan: int = 1) -> ctk.CTkFrame:
        frame = ctk.CTkFrame(self, fg_color=T.PANEL, corner_radius=10)
        frame.grid(row=row, column=column, columnspan=columnspan, sticky="nsew", padx=10, pady=6)
        return frame

    @staticmethod
    def _heading(parent, text: str) -> ctk.CTkLabel:
        return ctk.CTkLabel(parent, text=text.upper(), text_color=T.TEXT_DIM, font=ctk.CTkFont(size=11, weight="bold"), anchor="w")

    def _button(self, parent, text: str, command, primary: bool = True, **kwargs) -> ctk.CTkButton:
        colors = (T.ACCENT, T.ACCENT_HOVER) if primary else (T.GRAY, T.GRAY_HOVER)
        kwargs.setdefault("height", 26)
        return focusable_button(ctk.CTkButton(parent, text=text, command=command, fg_color=colors[0], hover_color=colors[1], **kwargs))

    def _disclosure(self, parent, command) -> ctk.CTkButton:
        """A quiet text button that shows or hides the advanced rows below it."""
        return focusable_button(
            ctk.CTkButton(
                parent, text="", anchor="w", height=24, command=command,
                fg_color="transparent", hover_color=T.STOPPED, text_color=T.TEXT_DIM,
            )
        )

    def _build_header(self) -> None:
        frame = ctk.CTkFrame(self, fg_color="transparent")
        frame.grid(row=0, column=0, columnspan=2, sticky="ew", padx=10, pady=(12, 4))
        frame.grid_columnconfigure(0, weight=1)
        self.badge = ctk.CTkLabel(frame, text="", height=54, corner_radius=10, text_color="white", font=ctk.CTkFont(size=24, weight="bold"))
        self.badge.grid(row=0, column=0, sticky="ew", padx=(0, 10))
        self.start_button = focusable_button(
            ctk.CTkButton(
                frame, text="Start Engine", width=170, height=54, command=self.toggle_engine,
                fg_color=T.START, hover_color=T.START_HOVER, font=ctk.CTkFont(size=15, weight="bold"),
            )
        )
        self.start_button.grid(row=0, column=1)

    def _build_setup(self) -> None:
        """One-time setup steps; the strip disappears once all three are done."""
        frame = ctk.CTkFrame(self, fg_color="transparent")
        frame.grid(row=1, column=0, columnspan=2, sticky="ew", padx=14, pady=(2, 0))
        ctk.CTkLabel(frame, text="First-time setup", text_color=T.TEXT_DIM, font=ctk.CTkFont(size=12)).pack(side="left", padx=(0, 16))
        self._setup_labels = []
        for _ in range(3):
            label = ctk.CTkLabel(frame, text="", font=ctk.CTkFont(size=12))
            label.pack(side="left", padx=(0, 20))
            self._setup_labels.append(label)
        self._setup_frame = frame

    def _build_meters(self) -> None:
        frame = self._panel(2, 0, columnspan=2)
        frame.grid_columnconfigure(1, weight=1)
        mono = ctk.CTkFont(family=T.MONO, size=13)

        ctk.CTkLabel(frame, text="Local Mic", width=90, anchor="w").grid(row=0, column=0, padx=(14, 6), pady=(12, 0), sticky="w")
        self.local_meter = VuMeter(frame, {"gate": T.TEXT, "bleed": T.YELLOW}, T.GREEN)
        self.local_meter.grid(row=0, column=1, sticky="ew", pady=(12, 0))
        self.local_value = ctk.CTkLabel(frame, text=NO_READING, width=80, anchor="e", font=mono)
        self.local_value.grid(row=0, column=2, padx=(6, 14), pady=(12, 0))

        ctk.CTkLabel(frame, text="Remote Peer", width=90, anchor="w").grid(row=1, column=0, padx=(14, 6), pady=(6, 0), sticky="w")
        self.remote_meter = VuMeter(frame, {"trigger": T.TEXT}, T.BLUE)
        self.remote_meter.grid(row=1, column=1, sticky="ew", pady=(6, 0))
        self.remote_value = ctk.CTkLabel(frame, text=NO_READING, width=80, anchor="e", font=mono)
        self.remote_value.grid(row=1, column=2, padx=(6, 14), pady=(6, 0))

        legend = ctk.CTkFrame(frame, fg_color="transparent")
        legend.grid(row=2, column=1, sticky="w", pady=(0, 8))
        for text, color in (("| thresholds you set", T.TEXT), ("| bleed expected from the peer", T.YELLOW)):
            ctk.CTkLabel(legend, text=text, text_color=color, font=ctk.CTkFont(size=11)).pack(side="left", padx=(0, 18))

    def _build_left(self) -> None:
        frame = self._panel(3, 0)
        frame.grid_columnconfigure(0, minsize=LABEL_WIDTH)  # the widest label is in the advanced rows
        frame.grid_columnconfigure(1, weight=1)
        cfg = self.c.cfg

        self._heading(frame, "Audio devices").grid(row=0, column=0, columnspan=2, sticky="w", padx=14, pady=(12, 2))
        ctk.CTkLabel(frame, text="Input", anchor="w").grid(row=1, column=0, sticky="w", padx=(14, 8), pady=4)
        self.input_menu = self._device_menu(frame, 1, "input_device")
        ctk.CTkLabel(frame, text="Output", anchor="w").grid(row=2, column=0, sticky="w", padx=(14, 8), pady=4)
        self.output_menu = self._device_menu(frame, 2, "output_device")
        self._button(frame, "Refresh Devices", lambda: self._refresh_devices(rescan=True), primary=False).grid(row=3, column=1, sticky="e", padx=(0, 14), pady=(2, 4))
        self.device_note = ctk.CTkLabel(frame, text="", anchor="w", justify="left", wraplength=NOTE_WRAP)
        self.device_note.grid(row=4, column=0, columnspan=2, sticky="w", padx=14, pady=(0, 4))
        self.device_note.grid_remove()

        self._heading(frame, "LAN").grid(row=5, column=0, columnspan=2, sticky="w", padx=14, pady=(10, 2))
        ctk.CTkLabel(frame, text="This PC", anchor="w").grid(row=6, column=0, sticky="w", padx=(14, 8), pady=4)
        self.local_ip = ctk.CTkLabel(frame, text=get_local_ip(), anchor="w", font=ctk.CTkFont(family=T.MONO, size=14, weight="bold"))
        self.local_ip.grid(row=6, column=1, sticky="w", pady=4)

        self._lan_advanced: list = []
        self.peer_ip = self._field(frame, 7, "Peer IP", cfg.peer_ip, "192.168.1.20")
        self._lan_toggle = self._disclosure(frame, self._toggle_lan_advanced)
        self._lan_toggle.grid(row=8, column=0, columnspan=2, sticky="ew", padx=10, pady=(2, 0))
        self.local_port = self._field(frame, 9, "Local Port", str(cfg.local_port), "50505", advanced=True)
        self.peer_port = self._field(frame, 10, "Peer Port", str(cfg.peer_port), "50505", advanced=True)
        self.shared_key = self._field(frame, 11, "Shared Key", cfg.shared_key, "optional, same on both PCs", advanced=True)
        self.apply_button = self._button(frame, "Apply", self._apply_network, width=90)
        self.apply_button.grid(row=12, column=1, sticky="e", padx=(0, 14), pady=(4, 6))
        self.peer_status = ctk.CTkLabel(frame, text="", anchor="w", wraplength=NOTE_WRAP, justify="left")
        self.peer_status.grid(row=13, column=0, columnspan=2, sticky="w", padx=14, pady=(2, 12))
        self._lan_open = False
        self._show_lan_advanced(False)

    def _device_menu(self, parent, row: int, key: str) -> ctk.CTkOptionMenu:
        menu = focusable_option_menu(
            ctk.CTkOptionMenu(
                parent, values=[NO_DEVICE], width=FIELD_WIDTH, dynamic_resizing=False,
                fg_color=T.ACCENT, button_color=T.ACCENT_HOVER, button_hover_color=T.ACCENT_HOVER,
                command=lambda name: self._on_device(key, name),
            )
        )
        menu.grid(row=row, column=1, sticky="ew", padx=(0, 14), pady=4)
        Tooltip(menu, menu.get)  # the menu cuts long device names; show the whole one
        return menu

    def _field(self, parent, row: int, label: str, value: str, placeholder: str, advanced: bool = False) -> ctk.CTkEntry:
        caption = ctk.CTkLabel(parent, text=label, anchor="w")
        caption.grid(row=row, column=0, sticky="w", padx=(14, 8), pady=4)
        entry = ctk.CTkEntry(parent, width=FIELD_WIDTH, placeholder_text=placeholder)
        if value:
            entry.insert(0, value)
        entry.grid(row=row, column=1, sticky="ew", padx=(0, 14), pady=4)
        entry.bind("<Return>", lambda _event: self._apply_network())
        entry.bind("<KeyRelease>", lambda _event: self._on_field_edit())
        if advanced:
            self._lan_advanced += [caption, entry]
        return entry

    def _build_controls(self) -> None:
        frame = self._panel(3, 1)
        frame.grid_columnconfigure(1, weight=1)
        cfg = self.c.cfg
        self._heading(frame, "Gate").grid(row=0, column=0, columnspan=3, sticky="w", padx=14, pady=(12, 2))

        self._slider(frame, 1, "bleed_offset_db")
        self._button(frame, "Auto Calibrate Bleed", self._open_calibration).grid(row=2, column=1, sticky="w", padx=4, pady=(0, 8))
        self._slider(frame, 3, "safety_margin_db")
        self._slider(frame, 4, "remote_threshold_db")

        self.gate_enabled = focusable_checkbox(ctk.CTkCheckBox(frame, text=SLIDERS["local_threshold_db"][0], command=self._on_gate_toggle))
        if cfg.local_gate_enabled:
            self.gate_enabled.select()
        self.gate_enabled.grid(row=5, column=0, sticky="w", padx=(14, 8), pady=5)
        Tooltip(self.gate_enabled, HINTS["local_threshold_db"])
        self._slider(frame, 5, "local_threshold_db", with_label=False)

        mode_label = ctk.CTkLabel(frame, text="Suppression Mode", anchor="w")
        mode_label.grid(row=6, column=0, sticky="w", padx=(14, 8), pady=5)
        Tooltip(mode_label, HINTS["suppression_mode"])
        self.mode = focusable_segmented(
            ctk.CTkSegmentedButton(frame, values=list(MODE_LABELS.values()), command=self._on_mode),
            self._step_mode,
        )
        self.mode.set(MODE_LABELS[cfg.suppression_mode])
        self.mode.grid(row=6, column=1, sticky="w", padx=4, pady=5)
        self._slider(frame, 7, "duck_gain_db")

        self._gate_toggle = self._disclosure(frame, self._toggle_gate_advanced)
        self._gate_toggle.grid(row=8, column=0, columnspan=3, sticky="ew", padx=10, pady=(6, 0))
        self._slider(frame, 9, "hold_ms")
        self._slider(frame, 10, "lookahead_ms")
        self._gate_open = False
        self._show_gate_advanced(False)
        self._sync_enabled_states()

    def _slider(self, parent, row: int, key: str, with_label: bool = True) -> None:
        label, lo, hi, step, unit = SLIDERS[key]
        self._rows[key] = SliderRow(
            parent, row, label, lo, hi, step, unit, getattr(self.c.cfg, key),
            on_change=lambda value: self._on_slider(key, value),
            hint=HINTS[key], on_hint=self.hint, with_label=with_label,
        )

    def _build_footer(self) -> None:
        frame = ctk.CTkFrame(self, fg_color="transparent")
        frame.grid(row=4, column=0, columnspan=2, sticky="ew", padx=14, pady=(2, 10))
        frame.grid_columnconfigure(0, weight=1)
        self.message = ctk.CTkLabel(frame, text="", anchor="w", justify="left", wraplength=520, text_color=T.TEXT_DIM)
        self.message.grid(row=0, column=0, sticky="w")
        self.stats = ctk.CTkLabel(frame, text="", anchor="e", text_color=T.TEXT_DIM, font=ctk.CTkFont(family=T.MONO, size=12))
        self.stats.grid(row=0, column=1, sticky="e", padx=(16, 0))

    def _required_height(self) -> int:
        self.update_idletasks()
        return int(self.winfo_reqheight() / ctk.ScalingTracker.get_window_scaling(self)) + 4

    def _fit_window(self) -> None:
        """Size the window from its content with the advanced rows collapsed."""
        height = self._required_height()
        self.geometry(f"{START_WIDTH}x{height}")
        self.minsize(MIN_WIDTH, height)
        self._fitted = True

    def _grow_to_fit(self) -> None:
        """Make room when an advanced section, a note or a long status appears.
        The window never shrinks on its own."""
        if not self._fitted:
            return
        needed = self._required_height()
        if not self.winfo_viewable():  # not on screen yet: its current size means nothing
            self.geometry(f"{START_WIDTH}x{needed}")
            return
        scaling = ctk.ScalingTracker.get_window_scaling(self)
        if needed > int(self.winfo_height() / scaling):
            self.geometry(f"{int(self.winfo_width() / scaling)}x{needed}")

    # ------------------------------------------------------------ messages

    def say(self, text: str, error: bool = False) -> None:
        """Footer line. Information clears itself; an error stays until replaced."""
        if self._message_job is not None:
            self.after_cancel(self._message_job)
            self._message_job = None
        self._message_kind = "error" if error else "info"
        self.message.configure(text=text, text_color=T.RED_TEXT if error else T.TEXT_DIM)
        if not error:
            self._message_job = self.after(int(INFO_SECONDS * 1000), self._clear_message)

    def _clear_message(self) -> None:
        self._message_job = None
        self._message_kind = ""
        self.message.configure(text="")

    def hint(self, text: str) -> None:
        """Explain the control that has keyboard focus. Never hides an error."""
        if self._message_kind == "error":
            return
        if text:
            if self._message_job is not None:
                self.after_cancel(self._message_job)
                self._message_job = None
            self._message_kind = "hint"
            self.message.configure(text=text, text_color=T.TEXT_DIM)
        elif self._message_kind == "hint":
            self._clear_message()

    def _note(self, text: str, kind: str = "") -> None:
        """Line under the device menus: an audio error, a warning, or nothing."""
        self._note_kind = kind if text else ""
        if text:
            self.device_note.configure(text=text, text_color=T.RED_TEXT if kind == "error" else T.YELLOW)
            self.device_note.grid()
            self._grow_to_fit()
        else:
            self.device_note.grid_remove()

    def _note_output(self) -> None:
        """Replace the note with the speaker warning, or clear it."""
        name = self.c.engine.output_name if self.c.engine.running else self.c.cfg.output_device
        self._note(SPEAKER_WARNING if name and not is_virtual_cable(name) else "", "warning")

    # ------------------------------------------------------------ settings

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
            self.say(f"Settings could not be saved: {exc.strerror or exc}", error=True)

    def _on_slider(self, key: str, value: float) -> None:
        self.c.update(**{key: value})
        self._schedule_save()
        if key in ("hold_ms", "lookahead_ms"):
            self._label_gate_toggle()

    def apply_calibration(self, offset: float, calibrated: bool) -> None:
        """Called by the calibration dialog, also to undo a result."""
        self._rows["bleed_offset_db"].set_value(offset)
        self.c.update(bleed_offset_db=offset, calibrated=calibrated)
        self._schedule_save()
        self._refresh_setup()

    def _sync_enabled_states(self) -> None:
        cfg = self.c.cfg
        self._rows["local_threshold_db"].set_enabled(cfg.local_gate_enabled)
        self._rows["duck_gain_db"].set_enabled(cfg.suppression_mode == "duck")

    def _on_gate_toggle(self) -> None:
        self.c.update(local_gate_enabled=bool(self.gate_enabled.get()))
        self._sync_enabled_states()
        self._schedule_save()

    def _on_mode(self, label: str) -> None:
        mode = next(key for key, text in MODE_LABELS.items() if text == label)
        self.c.update(suppression_mode=mode)
        self._sync_enabled_states()
        self._schedule_save()

    def _step_mode(self, direction: int) -> None:
        labels = list(MODE_LABELS.values())
        label = labels[(labels.index(self.mode.get()) + direction) % len(labels)]
        self.mode.set(label)
        self._on_mode(label)

    # ------------------------------------------------------------ advanced sections

    def _label_gate_toggle(self) -> None:
        cfg = self.c.cfg
        summary = f"Show advanced (Hold {cfg.hold_ms:.0f} ms, Lookahead {cfg.lookahead_ms:.0f} ms)"
        self._gate_toggle.configure(text="Hide advanced" if self._gate_open else summary)

    def _show_gate_advanced(self, visible: bool) -> None:
        self._gate_open = visible
        for key in ("hold_ms", "lookahead_ms"):
            self._rows[key].show(visible)
        self._label_gate_toggle()
        self._grow_to_fit()

    def _toggle_gate_advanced(self) -> None:
        self._show_gate_advanced(not self._gate_open)

    def _label_lan_toggle(self) -> None:
        cfg = self.c.cfg
        key = "key set" if cfg.shared_key else "no key"
        summary = f"Show advanced (ports {cfg.local_port} / {cfg.peer_port}, {key})"
        self._lan_toggle.configure(text="Hide advanced" if self._lan_open else summary)

    def _show_lan_advanced(self, visible: bool) -> None:
        self._lan_open = visible
        for widget in self._lan_advanced:
            if visible:
                widget.grid()
            else:
                widget.grid_remove()
        self._label_lan_toggle()
        self._grow_to_fit()

    def _toggle_lan_advanced(self) -> None:
        self._show_lan_advanced(not self._lan_open)

    # ------------------------------------------------------------ devices

    def _refresh_devices(self, rescan: bool) -> None:
        was_running = self.c.engine.running
        try:
            if rescan:
                self.c.stop_engine()
                rescan_devices()
            inputs, outputs, default_input = list_devices()
        except Exception as exc:  # PortAudio missing or broken driver
            self._note(f"Windows did not return the list of audio devices. ({exc})", "error")
            return
        cfg = self.c.cfg

        in_names = [dev.name for dev in inputs] or [NO_DEVICE]
        default_name = next((dev.name for dev in inputs if dev.index == default_input), in_names[0])
        self.input_menu.configure(values=in_names)
        self.input_menu.set(cfg.input_device or default_name)

        out_names = [dev.name for dev in outputs] or [NO_DEVICE]
        cable = next((name for name in out_names if is_virtual_cable(name)), None)
        self._cable_found = cable is not None
        self.output_menu.configure(values=out_names)
        self.output_menu.set(cfg.output_device or cable or SELECT_OUTPUT)
        self._note_output()

        if rescan:
            self.say(f"Found {len(inputs)} input and {len(outputs)} output devices.")
            if was_running:
                self._start_engine()

    def _on_device(self, key: str, name: str) -> None:
        if name in (NO_DEVICE, SELECT_OUTPUT):
            return
        self.c.update(**{key: name})
        self._schedule_save()
        self._note_output()
        self._refresh_setup()
        if self.c.engine.running:
            self.c.stop_engine()
            self._start_engine()

    # ------------------------------------------------------------ network form

    def _parse_form(self) -> tuple[dict | None, str]:
        return parse_network_fields(
            self.peer_ip.get(), self.local_port.get(), self.peer_port.get(),
            self.shared_key.get(), self.local_ip.cget("text"),
        )

    def _form_is_dirty(self) -> bool:
        values, _error = self._parse_form()
        cfg = self.c.cfg
        return values is None or any(getattr(cfg, key) != value for key, value in values.items())

    def _sync_apply(self) -> None:
        """Apply is blue only while the form differs from what is in use."""
        dirty = self._form_is_dirty()
        self.apply_button.configure(
            fg_color=T.ACCENT if dirty else T.GRAY, hover_color=T.ACCENT_HOVER if dirty else T.GRAY_HOVER
        )

    def _on_field_edit(self) -> None:
        self._form_error = ""
        self._sync_apply()

    def _apply_network(self) -> None:
        values, error = self._parse_form()
        if values is None:
            self._form_error = error
            if not error.startswith("Peer IP") and not error.startswith("That is"):
                self._show_lan_advanced(True)  # the problem is in a hidden field
            self._refresh_peer_status()
            return
        self._form_error = ""
        self.c.update(**values)
        self._schedule_save()
        self._label_lan_toggle()
        self._sync_apply()
        self._refresh_setup()
        self._refresh_peer_status()
        if self.c.network_error is None:  # otherwise the LAN panel already says what failed
            self.say("Network settings applied.")

    # ------------------------------------------------------------ engine, window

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
            self._note(str(exc), "error")
            return
        self._engine_wanted = True
        self._reported_error = None
        self._note_output()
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
        if self.tray is None:
            self.quit_app()
            return
        self.withdraw()
        if not self._tray_notice_shown:
            self._tray_notice_shown = True
            self.tray.notify(TRAY_NOTICE)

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
        self.local_meter.set_color(color if state is not None else T.GRAY)

    def _refresh_setup(self) -> None:
        steps = setup_steps(self.c.cfg, self._cable_found)
        if steps == self._setup_state:
            return
        self._setup_state = steps
        if all(done for _label, done in steps):
            self._setup_frame.grid_remove()
            return
        self._setup_frame.grid()
        next_step = next(index for index, (_label, done) in enumerate(steps) if not done)
        for index, ((label, done), widget) in enumerate(zip(steps, self._setup_labels)):
            if done:
                widget.configure(text=f"✓ {label}", text_color=T.GREEN_TEXT, font=ctk.CTkFont(size=12))
            else:
                current = index == next_step
                widget.configure(
                    text=f"{index + 1}. {label}",
                    text_color=T.TEXT if current else T.TEXT_DIM,
                    font=ctk.CTkFont(size=12, weight="bold" if current else "normal"),
                )

    def _refresh_peer_status(self) -> None:
        controller = self.c
        if self._form_error:
            status = (self._form_error, T.RED_TEXT)
        elif controller.network_error:
            status = (controller.network_error, T.RED_TEXT)
        elif not controller.cfg.peer_ip:
            status = ("●  Enter the other PC's IP and press Apply", T.TEXT_DIM)
        elif controller.link.is_online():
            status = ("●  Connected (Online)", T.GREEN_TEXT)
        elif controller.link.auth_mismatch():
            status = (
                "●  The other PC is sending, but its Shared Key differs. "
                "Enter the same Shared Key on both PCs.",
                T.ORANGE_TEXT,
            )
        else:
            status = ("●  Peer Offline (Timeout)", T.ORANGE_TEXT)
        if status == self._peer_text:
            return
        self._peer_text = status
        self.peer_status.configure(text=status[0], text_color=status[1])
        # The field to fix is in the advanced rows. Open them once, when the
        # problem appears, so the user can still close them again.
        if (controller.network_error or controller.link.auth_mismatch()) and not self._form_error and not self._lan_open:
            self._show_lan_advanced(True)
        self._grow_to_fit()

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
            if self._engine_wanted:  # the stream ended on its own
                self._engine_wanted = False
                self._note("The audio stream stopped. Was a device unplugged? Press Refresh Devices, then Start Engine.", "error")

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
        self._refresh_slow(running, online)

    def _refresh_slow(self, running: bool, online: bool) -> None:
        controller = self.c
        engine, link = controller.engine, controller.link
        self.local_value.configure(text=f"{self._local_shown:6.1f} dB" if running else NO_READING)
        self.remote_value.configure(text=f"{self._remote_shown:6.1f} dB" if online else NO_READING)
        self.start_button.configure(
            text="Stop Engine" if running else "Start Engine",
            fg_color=T.GRAY if running else T.START,
            hover_color=T.GRAY_HOVER if running else T.START_HOVER,
        )
        self._refresh_peer_status()
        self._refresh_setup()

        if engine.last_error and engine.last_error != self._reported_error:
            self._reported_error = engine.last_error
            self._note(f"Audio processing failed and the output is silent. Stop and start the engine. ({engine.last_error})", "error")
        latency = ""
        if running:
            lat_in, lat_out = engine.latency_ms
            latency = f"latency {lat_in:.0f}+{lat_out:.0f}+{controller.cfg.lookahead_ms:.0f} ms   "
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
