"""customtkinter main window.

The GUI never touches audio data. It polls `gate.snapshot` and a few counters
about 30 times a second, applies what the background threads proposed
(`AppController.poll`) and pushes setting changes through AppController.
Every visible text comes from i18n, so the window can switch language live.
"""

from __future__ import annotations

import queue
import sys
import threading
import time
import webbrowser
from pathlib import Path

import customtkinter as ctk

from . import i18n, shell_integration, updater
from . import ui_theme as T
from .app import AppController
from .audio_engine import AudioDeviceError, is_virtual_cable, list_devices, rescan_devices
from .calibration_dialog import CalibrationDialog
from .troubleshoot_dialog import TroubleshootDialog
from .dsp_gate import GateState
from .help_window import HelpWindow
from .icon import apply_window_icon
from .single_instance import SingleInstance
from .i18n import t
from .network import get_local_ip
from .ui_logic import parse_network_fields, peer_ip_from_choice, setup_steps
from .troubleshoot import REFERENCE_GIVE_UP_S
from .ui_widgets import (
    METER_MIN_DB,
    NO_READING,
    SliderRow,
    Tooltip,
    VuMeter,
    focusable_button,
    focusable_checkbox,
    focusable_combobox,
    focusable_option_menu,
    focusable_segmented,
    focusable_switch,
)

APP_TITLE = "LAN Mic Crosstalk Suppressor"
TICK_MS = 33  # ~30 FPS while visible
HIDDEN_TICK_MS = 250  # in the tray: only watch for commands and proposals
METER_DECAY_DB_PER_S = 60.0
INFO_SECONDS = 5.0
START_WIDTH = 980
MIN_WIDTH = 900
LEFT_WIDTH = 356  # fixed, so the layout does not move when a status text changes
LABEL_WIDTH = 110
FIELD_WIDTH = 212
NOTE_WRAP = 316
SCREEN_MARGIN = 80  # taskbar and title bar

# state: (i18n key, badge fill, local meter bar)
BADGES = {
    GateState.OPEN: ("badge.open", T.GREEN, T.METER_GREEN),
    GateState.LOCAL_GATE: ("badge.local_gate", T.GRAY, T.GRAY),
    GateState.CROSSTALK: ("badge.crosstalk", T.ORANGE, T.ORANGE_TEXT),
}
STOPPED_BADGE = ("badge.stopped", T.STOPPED, T.GRAY)
CABLE_PAGE = "https://vb-audio.com/Cable/"

# key: min, max, step, unit  (ranges from spec section 6.4)
SLIDERS = {
    "bleed_offset_db": (0.0, 50.0, 0.5, "dB"),
    "safety_margin_db": (-10.0, 15.0, 0.5, "dB"),
    "remote_threshold_db": (-60.0, 0.0, 1.0, "dB"),
    "local_threshold_db": (-80.0, 0.0, 1.0, "dB"),
    "duck_gain_db": (-60.0, -6.0, 1.0, "dB"),
    "hold_ms": (0.0, 500.0, 10.0, "ms"),
    "lookahead_ms": (0.0, 30.0, 1.0, "ms"),
}
MODES = ("mute", "duck")
LANGUAGE_LABELS = {"vi": "VI", "en": "EN"}


class App(ctk.CTk):
    def __init__(self, controller: AppController) -> None:
        super().__init__(fg_color=T.WINDOW)
        self.c = controller
        i18n.set_language(i18n.resolve(controller.cfg.language))
        self.events: "queue.Queue[str]" = queue.Queue()  # commands from the tray thread
        self.tray = None
        self.restart_exe: Path | None = None  # set after an update was installed

        self._texts: list[tuple[object, str]] = []  # (widget, i18n key) relabelled on a language change
        self._rows: dict[str, SliderRow] = {}
        self._save_job = None
        self._message_job = None
        self._message_kind = ""  # "", "info", "hint" or "error"
        self._message_text: tuple[str, dict] | None = None
        self._note_state: tuple[str, str, dict] | None = None  # (kind, key, params) under the device menus
        self._form_error = ""
        self._reported_error: str | None = None
        self._closing = False
        self._fitted = False
        self._engine_wanted = False
        self._tray_notice_shown = False
        self._cable_found = False
        self._badge = "unset"
        self._setup_state = None
        self._peer_text = None
        self._peer_choices: list[str] = []
        self._local_shown = METER_MIN_DB
        self._remote_shown = METER_MIN_DB
        self._last_tick = time.monotonic()
        self._slow_counter = 0
        self._dialog: CalibrationDialog | None = None
        self._trouble: TroubleshootDialog | None = None
        self._help: HelpWindow | None = None
        self._update_release = None
        self._update_progress: float | None = None
        self._update_error = None
        self._update_lock = threading.Lock()

        self.title(APP_TITLE)
        apply_window_icon(self)
        self.grid_columnconfigure(0, weight=0, minsize=LEFT_WIDTH)
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(4, weight=1)

        self._build_header()
        self._build_setup()
        self._build_update_banner()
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

    # ------------------------------------------------------------ helpers

    def _tr(self, widget, key: str):
        """Give `widget` the text of `key` now and after every language change."""
        widget.configure(text=t(key))
        self._texts.append((widget, key))
        return widget

    def _panel(self, row: int, column: int, columnspan: int = 1) -> ctk.CTkFrame:
        frame = ctk.CTkFrame(self, fg_color=T.PANEL, corner_radius=10)
        frame.grid(row=row, column=column, columnspan=columnspan, sticky="nsew", padx=10, pady=6)
        return frame

    def _heading(self, parent, key: str) -> ctk.CTkLabel:
        label = ctk.CTkLabel(parent, text="", text_color=T.TEXT_DIM, font=ctk.CTkFont(size=11, weight="bold"), anchor="w")
        label.configure(text=t(key).upper())
        self._texts.append((label, key + "|upper"))
        return label

    def _button(self, parent, key: str, command, primary: bool = True, **kwargs) -> ctk.CTkButton:
        colors = (T.ACCENT, T.ACCENT_HOVER) if primary else (T.GRAY, T.GRAY_HOVER)
        kwargs.setdefault("height", 26)
        button = focusable_button(ctk.CTkButton(parent, text="", command=command, fg_color=colors[0], hover_color=colors[1], **kwargs))
        return self._tr(button, key)

    def _label(self, parent, key: str, **kwargs) -> ctk.CTkLabel:
        return self._tr(ctk.CTkLabel(parent, text="", **kwargs), key)

    def _disclosure(self, parent, command) -> ctk.CTkButton:
        """A quiet text button that shows or hides the rows below it."""
        return focusable_button(
            ctk.CTkButton(
                parent, text="", anchor="w", height=24, command=command,
                fg_color="transparent", hover_color=T.STOPPED, text_color=T.TEXT_DIM,
            )
        )

    # ------------------------------------------------------------ layout

    def _build_header(self) -> None:
        frame = ctk.CTkFrame(self, fg_color="transparent")
        frame.grid(row=0, column=0, columnspan=2, sticky="ew", padx=10, pady=(12, 4))
        frame.grid_columnconfigure(0, weight=1)
        # Status in capitals plus one plain sentence, because the capitals alone
        # ("LOCAL GATE") mean little to someone who is not an audio engineer.
        self.badge_frame = ctk.CTkFrame(frame, corner_radius=10, fg_color=T.STOPPED)
        self.badge_frame.grid(row=0, column=0, rowspan=2, sticky="nsew", padx=(0, 10))
        self.badge = ctk.CTkLabel(self.badge_frame, text="", height=30, text_color="white", fg_color="transparent", font=ctk.CTkFont(size=22, weight="bold"))
        self.badge.pack(fill="x", padx=12, pady=(5, 0))
        self.badge_sub = ctk.CTkLabel(self.badge_frame, text="", height=18, text_color="white", fg_color="transparent", font=ctk.CTkFont(size=12))
        self.badge_sub.pack(fill="x", padx=12, pady=(0, 6))
        self.start_button = focusable_button(
            ctk.CTkButton(
                frame, text="", width=170, height=54, command=self.toggle_engine,
                fg_color=T.START, hover_color=T.START_HOVER, font=ctk.CTkFont(size=15, weight="bold"),
            )
        )
        self.start_button.grid(row=0, column=1, rowspan=2, padx=(0, 10))
        self.help_button = self._button(frame, "help.button", self.open_help, primary=False, width=108)
        self.help_button.grid(row=0, column=2, sticky="n")
        self.language = focusable_segmented(
            ctk.CTkSegmentedButton(frame, values=list(LANGUAGE_LABELS.values()), width=108, command=self._on_language),
            self._step_language,
        )
        self.language.set(LANGUAGE_LABELS[i18n.get_language()])
        self.language.grid(row=1, column=2, sticky="s", pady=(2, 0))

    def _build_setup(self) -> None:
        """One-time setup steps; the strip disappears once all three are done."""
        frame = ctk.CTkFrame(self, fg_color="transparent")
        frame.grid(row=1, column=0, columnspan=2, sticky="ew", padx=14, pady=(2, 0))
        self._label(frame, "setup.title", text_color=T.TEXT_DIM, font=ctk.CTkFont(size=12)).pack(side="left", padx=(0, 16))
        self._setup_labels = []
        for _ in range(3):
            label = ctk.CTkLabel(frame, text="", font=ctk.CTkFont(size=12))
            label.pack(side="left", padx=(0, 20))
            self._setup_labels.append(label)
        self._skip_button = self._button(frame, "setup.skip", self._skip_calibration, primary=False, height=24)
        self._calibrate_now = self._button(frame, "setup.calibrate_now", self._open_calibration, height=24)
        self._setup_frame = frame

    def _build_update_banner(self) -> None:
        frame = ctk.CTkFrame(self, fg_color=T.PANEL, corner_radius=10)
        frame.grid(row=2, column=0, columnspan=2, sticky="ew", padx=10, pady=(6, 0))
        frame.grid_columnconfigure(0, weight=1)
        self._update_text = ctk.CTkLabel(frame, text="", anchor="w", justify="left", wraplength=640)
        self._update_text.grid(row=0, column=0, sticky="w", padx=14, pady=8)
        self._update_later = self._button(frame, "update.later", self._dismiss_update, primary=False, width=90)
        self._update_later.grid(row=0, column=1, padx=(0, 8))
        self._update_install = self._button(frame, "update.install", self._install_update, width=110)
        self._update_install.grid(row=0, column=2, padx=(0, 14))
        self._update_frame = frame
        frame.grid_remove()

    def _build_meters(self) -> None:
        frame = self._panel(3, 0, columnspan=2)
        frame.grid_columnconfigure(1, weight=1)
        mono = ctk.CTkFont(family=T.MONO, size=13)

        self._label(frame, "meter.local", width=96, anchor="w").grid(row=0, column=0, padx=(14, 6), pady=(12, 0), sticky="w")
        self.local_meter = VuMeter(frame, {"gate": T.TEXT, "bleed": T.YELLOW}, T.GREEN)
        self.local_meter.grid(row=0, column=1, sticky="ew", pady=(12, 0))
        self.local_value = ctk.CTkLabel(frame, text=NO_READING, width=80, anchor="e", font=mono)
        self.local_value.grid(row=0, column=2, padx=(6, 14), pady=(12, 0))

        self._label(frame, "meter.remote", width=96, anchor="w").grid(row=1, column=0, padx=(14, 6), pady=(6, 0), sticky="w")
        self.remote_meter = VuMeter(frame, {"trigger": T.TEXT}, T.BLUE)
        self.remote_meter.grid(row=1, column=1, sticky="ew", pady=(6, 0))
        self.remote_value = ctk.CTkLabel(frame, text=NO_READING, width=80, anchor="e", font=mono)
        self.remote_value.grid(row=1, column=2, padx=(6, 14), pady=(6, 0))

        legend = ctk.CTkFrame(frame, fg_color="transparent")
        legend.grid(row=2, column=1, sticky="w", pady=(0, 8))
        for key, color in (("legend.thresholds", T.TEXT), ("legend.bleed", T.YELLOW)):
            self._label(legend, key, text_color=color, font=ctk.CTkFont(size=11)).pack(side="left", padx=(0, 18))

    def _build_left(self) -> None:
        frame = self._panel(4, 0)
        frame.grid_columnconfigure(0, minsize=LABEL_WIDTH)
        frame.grid_columnconfigure(1, weight=1)
        cfg = self.c.cfg

        self._heading(frame, "panel.devices").grid(row=0, column=0, columnspan=2, sticky="w", padx=14, pady=(12, 2))
        self._label(frame, "device.input", anchor="w").grid(row=1, column=0, sticky="w", padx=(14, 8), pady=3)
        self.input_menu = self._device_menu(frame, 1, "input_device")
        self._label(frame, "device.output", anchor="w").grid(row=2, column=0, sticky="w", padx=(14, 8), pady=3)
        self.output_menu = self._device_menu(frame, 2, "output_device")
        self._button(frame, "device.refresh", lambda: self._refresh_devices(rescan=True), primary=False).grid(row=3, column=1, sticky="e", padx=(0, 14), pady=(2, 4))
        self.device_note = ctk.CTkLabel(frame, text="", anchor="w", justify="left", wraplength=NOTE_WRAP)
        self.device_note.grid(row=4, column=0, columnspan=2, sticky="w", padx=14, pady=(0, 4))
        self.device_note.grid_remove()
        # Shown with the "no VB-CABLE" error: the fix is a download, so offer it right there.
        self.cable_link = self._button(frame, "device.get_cable", lambda: webbrowser.open(CABLE_PAGE), primary=False)
        self.cable_link.grid(row=4, column=0, columnspan=2, sticky="sw", padx=14, pady=(0, 6))
        self.cable_link.grid_remove()

        self._heading(frame, "panel.lan").grid(row=5, column=0, columnspan=2, sticky="w", padx=14, pady=(8, 2))
        self._label(frame, "lan.this_pc", anchor="w").grid(row=6, column=0, sticky="w", padx=(14, 8), pady=3)
        self.local_ip = ctk.CTkLabel(frame, text=get_local_ip(), anchor="w", font=ctk.CTkFont(family=T.MONO, size=14, weight="bold"))
        self.local_ip.grid(row=6, column=1, sticky="w", pady=3)

        self._label(frame, "lan.peer_ip", anchor="w").grid(row=7, column=0, sticky="w", padx=(14, 8), pady=3)
        self.peer_ip = focusable_combobox(
            ctk.CTkComboBox(frame, values=[], width=FIELD_WIDTH, command=self._on_peer_choice)
        )
        self.peer_ip.set(cfg.peer_ip)
        self.peer_ip.grid(row=7, column=1, sticky="ew", padx=(0, 14), pady=3)
        self.peer_ip._entry.bind("<Return>", lambda _event: self._apply_network(), add="+")
        self.peer_ip._entry.bind("<KeyRelease>", lambda _event: self._on_field_edit(), add="+")

        self._lan_advanced: list = []
        self._lan_toggle = self._disclosure(frame, self._toggle_lan_advanced)
        self._lan_toggle.grid(row=8, column=0, columnspan=2, sticky="ew", padx=10, pady=(2, 0))
        # Both ports on one row: they are changed together, if ever.
        ports_label = self._label(frame, "lan.ports", anchor="w")
        ports_label.grid(row=9, column=0, sticky="w", padx=(14, 8), pady=3)
        Tooltip(ports_label, lambda: t("lan.ports_hint"))
        ports = ctk.CTkFrame(frame, fg_color="transparent")
        ports.grid(row=9, column=1, sticky="ew", padx=(0, 14), pady=3)
        ports.grid_columnconfigure((0, 2), weight=1)
        self.local_port = self._entry(ports, str(cfg.local_port), width=90)
        self._entry_border = self.local_port.cget("border_color")
        self.local_port.grid(row=0, column=0, sticky="ew")
        ctk.CTkLabel(ports, text="/", text_color=T.TEXT_DIM).grid(row=0, column=1, padx=6)
        self.peer_port = self._entry(ports, str(cfg.peer_port), width=90)
        self.peer_port.grid(row=0, column=2, sticky="ew")
        self._lan_advanced += [ports_label, ports]
        self.shared_key = self._field(frame, 10, "lan.shared_key", cfg.shared_key, placeholder_key="lan.key_placeholder")
        self.discovery_box = focusable_checkbox(ctk.CTkCheckBox(frame, text="", command=self._on_discovery_toggle))
        self._tr(self.discovery_box, "lan.discovery")
        if cfg.discovery_enabled:
            self.discovery_box.select()
        self.discovery_box.grid(row=11, column=0, columnspan=2, sticky="w", padx=14, pady=(4, 6))
        self._lan_advanced.append(self.discovery_box)
        self.apply_button = self._button(frame, "lan.apply", self._apply_network, width=100)
        self.apply_button.grid(row=11, column=1, sticky="e", padx=(0, 14), pady=(4, 6))
        self.peer_status = ctk.CTkLabel(frame, text="", anchor="w", wraplength=NOTE_WRAP, justify="left")
        self.peer_status.grid(row=12, column=0, columnspan=2, sticky="w", padx=14, pady=(2, 12))
        self._lan_open = False
        self._show_lan_advanced(False)

    def _device_menu(self, parent, row: int, key: str) -> ctk.CTkOptionMenu:
        menu = focusable_option_menu(
            ctk.CTkOptionMenu(
                parent, values=[t("device.none")], width=FIELD_WIDTH, dynamic_resizing=False,
                fg_color=T.ACCENT, button_color=T.ACCENT_HOVER, button_hover_color=T.ACCENT_HOVER,
                command=lambda name: self._on_device(key, name),
            )
        )
        menu.grid(row=row, column=1, sticky="ew", padx=(0, 14), pady=3)
        Tooltip(menu, menu.get)  # the menu cuts long device names; show the whole one
        return menu

    def _field(self, parent, row: int, label_key: str, value: str, placeholder_key: str | None = None) -> ctk.CTkEntry:
        caption = self._label(parent, label_key, anchor="w")
        caption.grid(row=row, column=0, sticky="w", padx=(14, 8), pady=3)
        entry = self._entry(parent, value, placeholder_key=placeholder_key)
        entry.grid(row=row, column=1, sticky="ew", padx=(0, 14), pady=3)
        self._lan_advanced += [caption, entry]
        return entry

    def _entry(self, parent, value: str, width: int = FIELD_WIDTH, placeholder_key: str | None = None) -> ctk.CTkEntry:
        entry = ctk.CTkEntry(parent, width=width, placeholder_text=t(placeholder_key) if placeholder_key else None)
        if value:
            entry.insert(0, value)
        entry.bind("<Return>", lambda _event: self._apply_network())
        entry.bind("<KeyRelease>", lambda _event: self._on_field_edit())
        return entry

    def _build_controls(self) -> None:
        frame = self._panel(4, 1)
        frame.grid_columnconfigure(1, weight=1)
        cfg = self.c.cfg
        self._heading(frame, "panel.gate").grid(row=0, column=0, columnspan=3, sticky="w", padx=14, pady=(12, 2))

        self.auto_switch = focusable_switch(ctk.CTkSwitch(frame, text="", command=self._on_auto_toggle, progress_color=T.ACCENT))
        self._tr(self.auto_switch, "gate.auto")
        if cfg.auto_tune:
            self.auto_switch.select()
        self.auto_switch.grid(row=1, column=0, columnspan=2, sticky="w", padx=14, pady=(6, 2))
        Tooltip(self.auto_switch, lambda: t("hint.auto_tune"))
        self._button(frame, "gate.calibrate", self._open_calibration, width=150).grid(row=1, column=2, sticky="e", padx=14, pady=(6, 2))
        self._auto_note = self._label(frame, "gate.auto_note", anchor="w", justify="left", text_color=T.TEXT_DIM, wraplength=500)
        self._auto_note.grid(row=2, column=0, columnspan=3, sticky="w", padx=14, pady=(0, 4))

        # The mode is a plain preference, so it stays visible; the sliders are behind the toggle.
        self._mode_label = self._label(frame, "mode.label", anchor="w")
        self._mode_label.grid(row=3, column=0, sticky="w", padx=(14, 8), pady=5)
        Tooltip(self._mode_label, lambda: t("hint.suppression_mode"))
        self.mode = focusable_segmented(
            ctk.CTkSegmentedButton(frame, values=[t(f"mode.{m}") for m in MODES], command=self._on_mode),
            self._step_mode,
        )
        self.mode.set(t(f"mode.{cfg.suppression_mode}"))
        self.mode.grid(row=3, column=1, sticky="w", padx=4, pady=5)

        self._settings_toggle = self._disclosure(frame, self._toggle_settings)
        self._settings_toggle.grid(row=4, column=0, columnspan=3, sticky="ew", padx=10, pady=(2, 0))

        self._slider(frame, 5, "bleed_offset_db")
        self._slider(frame, 6, "safety_margin_db")
        self._slider(frame, 7, "remote_threshold_db")
        self.gate_enabled = focusable_checkbox(ctk.CTkCheckBox(frame, text="", command=self._on_gate_toggle))
        self._tr(self.gate_enabled, "slider.local_threshold_db")
        if cfg.local_gate_enabled:
            self.gate_enabled.select()
        self.gate_enabled.grid(row=8, column=0, sticky="w", padx=(14, 8), pady=5)
        Tooltip(self.gate_enabled, lambda: t("hint.local_threshold_db"))
        self._slider(frame, 8, "local_threshold_db", with_label=False)
        self._slider(frame, 9, "duck_gain_db")
        self._slider(frame, 10, "hold_ms")
        self._slider(frame, 11, "lookahead_ms")
        self._settings_rows = [self.gate_enabled]

        # Experimental, off unless ticked; stays visible below the settings.
        self.reference_box = focusable_checkbox(ctk.CTkCheckBox(frame, text="", command=self._on_reference_toggle))
        self._tr(self.reference_box, "gate.reference")
        if cfg.reference_cancel:
            self.reference_box.select()
        self.reference_box.grid(row=12, column=0, columnspan=3, sticky="w", padx=14, pady=(10, 2))
        Tooltip(self.reference_box, lambda: t("hint.reference"))
        self.reference_status = ctk.CTkLabel(frame, text="", anchor="w", justify="left", wraplength=520, text_color=T.TEXT_DIM)
        self.reference_status.grid(row=13, column=0, columnspan=3, sticky="w", padx=14, pady=(0, 10))
        self.reference_status.grid_remove()
        self._reference_text = None

        self._settings_open = False
        self._show_settings(False)
        self._sync_enabled_states()

    def _on_reference_toggle(self) -> None:
        self.c.update(reference_cancel=bool(self.reference_box.get()))
        self.schedule_save()
        self._refresh_reference()

    def _refresh_reference(self) -> None:
        """Status line of the experimental option: waiting, learning or working."""
        controller = self.c
        status = controller.reference_status()
        if status is None:
            if controller.cfg.reference_cancel and not controller.reference_supported():
                text = (t("reference.unsupported"), T.ORANGE_TEXT)
            else:
                text = None
        elif not controller.engine.running:
            text = (t("reference.stopped"), T.TEXT_DIM)
        elif not status["receiving"]:
            text = (t("reference.waiting"), T.ORANGE_TEXT)
        elif status["learned"]:
            # The "learned" badge: white on green, so it reads as a state, not a hint.
            text = (t("reference.learned", erle=f"{status['erle_db']:.0f}", delay=f"{status['delay_ms']:.0f}"), "#ffffff", T.GREEN)
        elif status["learned_s"] >= REFERENCE_GIVE_UP_S:
            text = (t("reference.not_working", seconds=f"{status['learned_s']:.0f}"), T.ORANGE_TEXT)
        elif status["measured_age_ms"] is None:
            text = (t("reference.learning", seconds=f"{status['learned_s']:.0f}"), T.TEXT_DIM)
        else:
            text = (t("reference.learning_erle", seconds=f"{status['learned_s']:.0f}", erle=f"{max(status['erle_db'], 0.0):.0f}"), T.TEXT_DIM)
        if text == self._reference_text:
            return
        self._reference_text = text
        if text is None:
            self.reference_status.grid_remove()
        else:
            badge = len(text) > 2
            self.reference_status.configure(
                text=f"  {text[0]}  " if badge else text[0],
                text_color=text[1],
                fg_color=text[2] if badge else "transparent",
                corner_radius=6 if badge else 0,
            )
            self.reference_status.grid()
            self._grow_to_fit()

    def _slider(self, parent, row: int, key: str, with_label: bool = True) -> None:
        lo, hi, step, unit = SLIDERS[key]
        self._rows[key] = SliderRow(
            parent, row, lambda key=key: t(f"slider.{key}"), lo, hi, step, unit, getattr(self.c.cfg, key),
            on_change=lambda value: self._on_slider(key, value),
            hint=lambda key=key: t(f"hint.{key}"), on_hint=self.hint, with_label=with_label,
        )

    def _build_footer(self) -> None:
        frame = ctk.CTkFrame(self, fg_color="transparent")
        frame.grid(row=5, column=0, columnspan=2, sticky="ew", padx=14, pady=(2, 10))
        frame.grid_columnconfigure(0, weight=1)
        self.message = ctk.CTkLabel(frame, text="", anchor="w", justify="left", wraplength=520, text_color=T.TEXT_DIM)
        self.message.grid(row=0, column=0, sticky="w")
        self.stats = ctk.CTkLabel(frame, text="", anchor="e", text_color=T.TEXT_DIM, font=ctk.CTkFont(family=T.MONO, size=12))
        self.stats.grid(row=0, column=1, sticky="e", padx=(16, 0))

    def _required_height(self) -> int:
        self.update_idletasks()
        return int(self.winfo_reqheight() / ctk.ScalingTracker.get_window_scaling(self)) + 4

    def _fit_window(self) -> None:
        """Size the window from its content with the optional rows collapsed."""
        height = self._required_height()
        self.geometry(f"{START_WIDTH}x{height}")
        self.minsize(MIN_WIDTH, height)
        self._fitted = True

    def _grow_to_fit(self) -> None:
        """Make room when a section, a note or a long status appears. The
        window never shrinks on its own."""
        if not self._fitted:
            return
        needed = self._required_height()
        if not self.winfo_viewable():  # not on screen yet: its current size means nothing
            self.geometry(f"{START_WIDTH}x{needed}")
            return
        scaling = ctk.ScalingTracker.get_window_scaling(self)
        # Never taller than the screen: on a short screen the user can close a section.
        needed = min(needed, int(self.winfo_screenheight() / scaling) - SCREEN_MARGIN)
        if needed > int(self.winfo_height() / scaling):
            self.geometry(f"{int(self.winfo_width() / scaling)}x{needed}")

    # ------------------------------------------------------------ language

    def _on_language(self, label: str) -> None:
        language = next(code for code, text in LANGUAGE_LABELS.items() if text == label)
        if language == i18n.get_language():
            return
        i18n.set_language(language)
        self.c.update(language=language)
        self.schedule_save()
        self._relabel()

    def _step_language(self, _direction: int) -> None:
        other = "en" if i18n.get_language() == "vi" else "vi"
        self.language.set(LANGUAGE_LABELS[other])
        self._on_language(LANGUAGE_LABELS[other])

    def _relabel(self) -> None:
        for widget, key in self._texts:
            if key.endswith("|upper"):
                widget.configure(text=t(key[: -len("|upper")]).upper())
            else:
                widget.configure(text=t(key))
        for row in self._rows.values():
            row.relabel()
        self.mode.configure(values=[t(f"mode.{m}") for m in MODES])
        self.mode.set(t(f"mode.{self.c.cfg.suppression_mode}"))
        self.shared_key.configure(placeholder_text=t("lan.key_placeholder"))
        self._label_lan_toggle()
        self._label_settings_toggle()
        self._badge = "unset"
        self._set_badge(self._current_state())
        self._setup_state = None
        self._refresh_setup()
        self._peer_text = None
        self._refresh_peer_status()
        self._refresh_devices(rescan=False)
        if self._note_state is not None:
            kind, key, params = self._note_state
            self._note(key, kind, **params)
        if self._message_text is not None and self._message_kind in ("info", "error"):
            key, params = self._message_text
            self.say(key, error=self._message_kind == "error", **params)
        self._show_update_banner()
        if self._help is not None and self._help.winfo_exists():
            self._help.destroy()  # rebuilt in the new language next time
        if self.tray is not None:
            self.tray.relabel()
        self._slow_counter = 5  # refresh the counters line on the next tick
        self._grow_to_fit()

    def _current_state(self) -> GateState | None:
        return self.c.gate.snapshot.state if self.c.engine.running else None

    # ------------------------------------------------------------ messages

    def say(self, key: str, error: bool = False, **params) -> None:
        """Footer line. Information clears itself; an error stays until replaced."""
        if self._message_job is not None:
            self.after_cancel(self._message_job)
            self._message_job = None
        self._message_kind = "error" if error else "info"
        self._message_text = (key, params)
        self.message.configure(text=t(key, **params), text_color=T.RED_TEXT if error else T.TEXT_DIM)
        if not error:
            self._message_job = self.after(int(INFO_SECONDS * 1000), self._clear_message)

    def _message_job_keep(self, key: str, **params) -> None:
        """An information line that stays until replaced (a file path to note down)."""
        self.say(key, **params)
        if self._message_job is not None:
            self.after_cancel(self._message_job)
            self._message_job = None

    def _clear_message(self) -> None:
        self._message_job = None
        self._message_kind = ""
        self._message_text = None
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

    def _note(self, key: str | None, kind: str = "", **params) -> None:
        """Line under the device menus: an audio error, a warning, or nothing."""
        if not key:
            self._note_state = None
            self.device_note.grid_remove()
            self.cable_link.grid_remove()
            return
        self._note_state = (kind, key, params)
        self.device_note.configure(text=t(key, **params), text_color=T.RED_TEXT if kind == "error" else T.YELLOW)
        self.device_note.grid()
        if key == "audio.no_cable":
            self.device_note.grid_configure(pady=(0, 40))  # room for the link button below the text
            self.cable_link.grid()
        else:
            self.device_note.grid_configure(pady=(0, 4))
            self.cable_link.grid_remove()
        self._grow_to_fit()

    def _note_output(self) -> None:
        """Replace the note with the speaker warning, or clear it."""
        name = self.c.engine.output_name if self.c.engine.running else self.c.cfg.output_device
        self._note("device.speaker_warning" if name and not is_virtual_cable(name) else None, "warning")

    # ------------------------------------------------------------ settings

    def schedule_save(self) -> None:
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
            self.say("msg.save_failed", error=True, reason=exc.strerror or str(exc))

    def _on_slider(self, key: str, value: float) -> None:
        self.c.update(**{key: value})
        self.schedule_save()
        if key in ("hold_ms", "lookahead_ms"):
            self._label_settings_toggle()

    def apply_calibration(self, offset: float, calibrated: bool) -> None:
        """Called by the calibration dialog, also to undo a result."""
        self._rows["bleed_offset_db"].set_value(offset)
        self.c.apply_calibration(offset, calibrated)
        self.schedule_save()
        self._refresh_setup()

    def apply_fix(self, changes: dict) -> None:
        """Called by the troubleshooting dialog: apply a fix and show it in the controls."""
        self.c.apply_fix(changes)
        cfg = self.c.cfg
        for key in changes:
            if key in self._rows:
                self._rows[key].set_value(getattr(cfg, key))
        if "auto_tune" in changes:
            self.auto_switch.select() if cfg.auto_tune else self.auto_switch.deselect()
            self._sync_enabled_states()
        if "reference_cancel" in changes:
            self.reference_box.select() if cfg.reference_cancel else self.reference_box.deselect()
            self._refresh_reference()
        self.schedule_save()
        self._refresh_setup()

    def _sync_enabled_states(self) -> None:
        cfg = self.c.cfg
        auto = cfg.auto_tune
        self._rows["bleed_offset_db"].set_enabled(not auto, managed=auto)
        self._rows["remote_threshold_db"].set_enabled(not auto, managed=auto)
        self._rows["local_threshold_db"].set_enabled(cfg.local_gate_enabled and not auto, managed=auto and cfg.local_gate_enabled)
        self._rows["duck_gain_db"].set_enabled(cfg.suppression_mode == "duck")
        if auto:
            self._auto_note.grid()
        else:
            self._auto_note.grid_remove()

    def _on_auto_toggle(self) -> None:
        self.c.update(auto_tune=bool(self.auto_switch.get()))
        self._sync_enabled_states()
        self.schedule_save()

    def _on_gate_toggle(self) -> None:
        self.c.update(local_gate_enabled=bool(self.gate_enabled.get()))
        self._sync_enabled_states()
        self.schedule_save()

    def _on_mode(self, label: str) -> None:
        mode = next(m for m in MODES if t(f"mode.{m}") == label)
        self.c.update(suppression_mode=mode)
        self._sync_enabled_states()
        self.schedule_save()

    def _step_mode(self, direction: int) -> None:
        labels = [t(f"mode.{m}") for m in MODES]
        label = labels[(labels.index(self.mode.get()) + direction) % len(labels)]
        self.mode.set(label)
        self._on_mode(label)

    def _apply_tuned(self, changes: dict) -> None:
        for key, value in changes.items():
            if key in self._rows:
                self._rows[key].set_value(value)
        self.schedule_save()

    # ------------------------------------------------------------ optional sections

    def _label_settings_toggle(self) -> None:
        self._settings_toggle.configure(text=t("gate.hide_settings") if self._settings_open else t("gate.show_settings"))

    def _show_settings(self, visible: bool) -> None:
        self._settings_open = visible
        for row in self._rows.values():
            row.show(visible)
        for widget in self._settings_rows:
            if visible:
                widget.grid()
            else:
                widget.grid_remove()
        self._label_settings_toggle()
        self._grow_to_fit()

    def _toggle_settings(self) -> None:
        self._show_settings(not self._settings_open)

    def _label_lan_toggle(self) -> None:
        cfg = self.c.cfg
        key = t("lan.key_set") if cfg.shared_key else t("lan.no_key")
        summary = t("lan.show_advanced", local=cfg.local_port, peer=cfg.peer_port, keystate=key)
        self._lan_toggle.configure(text=t("common.hide_advanced") if self._lan_open else summary)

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
            self._note("device.list_failed", "error", reason=str(exc))
            return
        cfg = self.c.cfg

        in_names = [dev.name for dev in inputs] or [t("device.none")]
        default_name = next((dev.name for dev in inputs if dev.index == default_input), in_names[0])
        self.input_menu.configure(values=in_names)
        self.input_menu.set(cfg.input_device or default_name)

        out_names = [dev.name for dev in outputs] or [t("device.none")]
        cable = next((name for name in out_names if is_virtual_cable(name)), None)
        self._cable_found = cable is not None
        self.output_menu.configure(values=out_names)
        self.output_menu.set(cfg.output_device or cable or t("device.select_output"))
        if self._note_state is None or self._note_state[0] != "error":
            self._note_output()

        if rescan:
            self.say("device.found", inputs=len(inputs), outputs=len(outputs))
            if was_running:
                self._start_engine()

    def _on_device(self, key: str, name: str) -> None:
        if name in i18n.variants("device.none") | i18n.variants("device.select_output"):
            return
        self.c.update(**{key: name})
        self.schedule_save()
        self._note_output()
        self._refresh_setup()
        if self.c.engine.running:
            self.c.stop_engine()
            self._start_engine()

    # ------------------------------------------------------------ network

    def _parse_form(self) -> tuple[dict | None, str]:
        return parse_network_fields(
            peer_ip_from_choice(self.peer_ip.get()), self.local_port.get(), self.peer_port.get(),
            self.shared_key.get(), self.local_ip.cget("text"),
        )

    def _form_is_dirty(self) -> bool:
        values, _error = self._parse_form()
        cfg = self.c.cfg
        return values is None or any(getattr(cfg, key) != value for key, value in values.items())

    def _sync_apply(self) -> None:
        """Apply is blue only while the form differs from what is in use."""
        dirty = self._form_is_dirty()
        self.apply_button.configure(fg_color=T.ACCENT if dirty else T.GRAY, hover_color=T.ACCENT_HOVER if dirty else T.GRAY_HOVER)

    def _on_field_edit(self) -> None:
        self._form_error = ""
        self._sync_apply()

    def _fill_form(self) -> None:
        """Show the settings in use in the LAN fields."""
        cfg = self.c.cfg
        self.peer_ip.set(cfg.peer_ip)
        for entry, value in ((self.local_port, str(cfg.local_port)), (self.peer_port, str(cfg.peer_port))):
            entry.delete(0, "end")
            entry.insert(0, value)
        self._label_lan_toggle()
        self._sync_apply()

    def _on_peer_choice(self, label: str) -> None:
        """A discovered PC picked from the Peer IP list: use it right away."""
        peer = next((p for p in self.c.discovered_peers() if p.label == label), None)
        if peer is None:
            self.peer_ip.set(peer_ip_from_choice(label))
            self._on_field_edit()
            return
        self._form_error = ""
        self.c.update(peer_ip=peer.ip, peer_port=peer.port, peer_name=peer.name)
        self.schedule_save()
        self._fill_form()
        self._refresh_setup()
        self._refresh_peer_status()
        self.say("msg.paired", name=peer.name, ip=peer.ip)

    def _on_discovery_toggle(self) -> None:
        self.c.update(discovery_enabled=bool(self.discovery_box.get()))
        self.schedule_save()
        self._refresh_peer_status()

    def _apply_network(self) -> None:
        values, error = self._parse_form()
        if values is None:
            self._form_error = error
            if error not in i18n.variants("form.peer_ip_invalid") | i18n.variants("form.own_ip"):
                self._show_lan_advanced(True)  # the problem is in a hidden field
            self._refresh_peer_status()
            return
        self._form_error = ""
        self.c.update(**values)
        self.schedule_save()
        self._fill_form()
        self._refresh_setup()
        self._refresh_peer_status()
        if self.c.network_error is None:  # otherwise the LAN panel already says what failed
            self.say("msg.applied")

    # ------------------------------------------------------------ engine, help, window

    def _open_calibration(self) -> None:
        if self._dialog is not None and self._dialog.winfo_exists():
            self._dialog.lift()
            return
        self._dialog = CalibrationDialog(self)

    def _skip_calibration(self) -> None:
        self.c.update(calibration_dismissed=True)
        self.schedule_save()
        self._refresh_setup()

    def open_troubleshoot(self) -> None:
        if self._trouble is not None and self._trouble.winfo_exists():
            self._trouble.lift()
            return
        self._trouble = TroubleshootDialog(self)

    def open_help(self) -> None:
        if self._help is not None and self._help.winfo_exists():
            self._help.lift()
            return
        self._help = HelpWindow(self)

    def _start_engine(self) -> None:
        try:
            self.c.start_engine()
        except AudioDeviceError as exc:
            self._engine_wanted = False
            self._note(exc.code, "error", **exc.params)
            return
        self._engine_wanted = True
        self._reported_error = None
        self._note_output()
        self.say("msg.engine_running")

    def toggle_engine(self) -> None:
        if self.c.engine.running:
            self._engine_wanted = False
            self.c.stop_engine()
            self.say("msg.engine_stopped")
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
            self.tray.notify(t("tray.notice"))

    # ------------------------------------------------------------ Windows integration

    def sync_shell(self, report=None) -> None:
        """Bring the Start menu shortcut and the startup entry in line with the
        settings, in the background. `report(error)` runs on the Tk thread."""
        if not updater.is_frozen():
            return
        cfg = self.c.cfg
        exe = Path(sys.executable)
        args = (exe, cfg.start_menu_shortcut, cfg.start_with_windows, cfg.shortcut_exe)

        def work() -> None:
            result = shell_integration.sync(*args)
            self.events.put(("shell-synced", result, report))

        threading.Thread(target=work, name="shell-sync", daemon=True).start()

    def start_in_background(self, attempts: int = 6) -> None:
        """Started with Windows: stay in the tray and start the engine. A USB
        headset can appear a few seconds after sign-in, so retry before giving
        up and showing the window with the error."""
        self._start_engine()
        if self.c.engine.running:
            return
        if attempts > 1:
            self.after(5000, lambda: self.start_in_background(attempts - 1))
        else:
            self.deiconify()

    def quit_app(self) -> None:
        self._closing = True
        self._save()
        self.destroy()

    # ------------------------------------------------------------ updates

    def check_for_update(self, report=None) -> None:
        """Ask GitHub in the background. `report(result)` runs on the Tk thread."""

        def work() -> None:
            try:
                result = updater.fetch_latest()
            except updater.UpdateError as exc:
                result = exc
            self.events.put(("update-checked", result, report))

        threading.Thread(target=work, name="lmcs-update-check", daemon=True).start()

    def _on_update_checked(self, result, report) -> None:
        if isinstance(result, updater.Release):
            self._update_release = result
            self._update_error = None
            self._show_update_banner()
        if report is not None:
            report(result)

    def _show_update_banner(self) -> None:
        release = self._update_release
        if release is None:
            self._update_frame.grid_remove()
            return
        if self._update_error is not None:
            code, reason = self._update_error
            text = t(code) if code in ("update.not_writable", "update.blocked") else t("update.failed", reason=t(code) if code == "update.verify_failed" else reason)
            color = T.RED_TEXT
        elif self._update_progress is not None:
            text = t("update.downloading", percent=f"{self._update_progress * 100:.0f}")
            color = T.TEXT
        else:
            text, color = t("update.available", version=release.version_text), T.YELLOW
        self._update_text.configure(text=text, text_color=color)
        busy = self._update_progress is not None and self._update_error is None
        self._update_install.configure(state="disabled" if busy else "normal")
        self._update_frame.grid()
        self._grow_to_fit()

    def _dismiss_update(self) -> None:
        self._update_release = None
        self._update_frame.grid_remove()

    def _install_update(self) -> None:
        release = self._update_release
        if release is None or not updater.is_frozen():
            return
        exe = Path(sys.executable)
        self._update_error = None
        self._update_progress = 0.0
        self._show_update_banner()

        def progress(fraction: float) -> None:
            with self._update_lock:
                self._update_progress = fraction

        def work() -> None:
            try:
                updater.install(release, exe, progress)
            except updater.UpdateError as exc:
                self.events.put(("update-failed", exc.code, str(exc)))
                return
            self.events.put(("update-installed", exe, None))

        threading.Thread(target=work, name="lmcs-update-install", daemon=True).start()

    # ------------------------------------------------------------ refresh

    def _set_badge(self, state: GateState | None) -> None:
        if state == self._badge:
            return
        self._badge = state
        key, fill, bar = BADGES[state] if state is not None else STOPPED_BADGE
        self.badge_frame.configure(fg_color=fill)
        self.badge.configure(text=t(key))
        self.badge_sub.configure(text=t(key + ".sub"))
        self.local_meter.set_color(bar)

    def _refresh_setup(self) -> None:
        cfg = self.c.cfg
        steps = setup_steps(cfg, self._cable_found)
        can_calibrate = self.c.engine.running and self.c.link.is_online()
        state = (steps, can_calibrate, i18n.get_language())
        if state == self._setup_state:
            return
        self._setup_state = state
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
        # Last step reached with both PCs ready: offer it right here.
        offer = next_step == 2 and can_calibrate
        for button in (self._calibrate_now, self._skip_button):
            button.pack_forget()
        for button in (self._calibrate_now, self._skip_button):
            if offer:
                button.pack(side="left", padx=(0, 8))
            else:
                button.pack_forget()
        if next_step == 2 and not offer:
            self._skip_button.pack(side="left", padx=(0, 8))

    def _refresh_peer_status(self) -> None:
        controller = self.c
        cfg = controller.cfg
        if self._form_error:
            status = (self._form_error, T.RED_TEXT)
        elif controller.network_error_code:
            code, params = controller.network_error_code
            status = (t(code, **params), T.RED_TEXT)
        elif not cfg.peer_ip:
            found = len(controller.discovered_peers())
            if found > 1:
                status = (t("status.choose_peer", count=found), T.YELLOW)
            elif controller.discovery.running:
                status = (t("status.searching"), T.TEXT_DIM)
            else:
                status = (t("status.enter_peer"), T.TEXT_DIM)
        elif controller.link.is_online():
            status = (t("status.online_named", name=cfg.peer_name) if cfg.peer_name else t("status.online"), T.GREEN_TEXT)
        elif controller.link.auth_mismatch():
            status = (t("status.key_mismatch"), T.ORANGE_TEXT)
        else:
            status = (t("status.offline"), T.ORANGE_TEXT)
        if status == self._peer_text:
            return
        self._peer_text = status
        self.peer_status.configure(text=status[0], text_color=status[1])
        port_problem = controller.network_error_code is not None
        self.local_port.configure(border_color=T.RED_TEXT if port_problem else self._entry_border)
        if status[1] == T.RED_TEXT and self._message_kind == "info":
            self._clear_message()  # "applied" next to an error reads as a contradiction
        # The field to fix is in the advanced rows. Open them once, when the
        # problem appears, so the user can still close them again.
        if (controller.network_error_code or controller.link.auth_mismatch()) and not self._form_error and not self._lan_open:
            self._show_lan_advanced(True)
        self._grow_to_fit()

    def _refresh_peer_choices(self) -> None:
        labels = [peer.label for peer in self.c.discovered_peers()]
        if labels != self._peer_choices:
            self._peer_choices = labels
            current = self.peer_ip.get()
            self.peer_ip.configure(values=labels)
            self.peer_ip.set(current)  # configure(values=) must not change what is typed

    def _drain_events(self) -> None:
        while True:
            try:
                command = self.events.get_nowait()
            except queue.Empty:
                return
            if isinstance(command, tuple):
                self._handle_background_event(*command)
            elif command == "show":
                self.deiconify()
                self.lift()
                self.focus_force()
            elif command == "toggle":
                self.toggle_engine()
            elif command == "quit":
                self.quit_app()
                return

    def _handle_background_event(self, kind: str, first, second) -> None:
        if kind == "update-checked":
            self._on_update_checked(first, second)
        elif kind == "update-failed":
            self._update_error = (first, second)
            self._update_progress = None
            self._show_update_banner()
        elif kind == "shell-synced":
            result, report = first, second
            if result.shortcut_exe != self.c.cfg.shortcut_exe:
                self.c.update(shortcut_exe=result.shortcut_exe)
                self.schedule_save()
            if report is not None:
                report(result.error)
            elif result.error:
                self.say("shell.failed", error=True, reason=result.error)
        elif kind == "update-installed":
            self._update_text.configure(text=t("update.restarting"), text_color=T.GREEN_TEXT)
            self.restart_exe = first
            self.after(400, self.quit_app)

    def _apply_controller_events(self) -> None:
        for event, params in self.c.poll():
            if event == "tuned":
                self._apply_tuned(params)
            elif event in ("paired", "moved"):
                self.schedule_save()
                self._fill_form()
                self._refresh_setup()
                self.say("msg.paired" if event == "paired" else "msg.peer_moved", **params)
            elif event == "port_changed":
                self.schedule_save()
                self._fill_form()
                self.say("msg.port_changed", **params)
            elif event == "recording_saved":
                self._message_job_keep("diag.saved", **params)
            elif event == "recording_failed":
                self.say("diag.failed", error=True, **params)

    def _tick(self) -> None:
        if self._closing:
            return
        delay = TICK_MS
        try:
            self._drain_events()
            if self._closing:
                return
            self._apply_controller_events()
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
                self._note("device.stream_stopped", "error")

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
            text=t("engine.stop") if running else t("engine.start"),
            fg_color=T.GRAY if running else T.START,
            hover_color=T.GRAY_HOVER if running else T.START_HOVER,
        )
        self._refresh_peer_choices()
        self._refresh_peer_status()
        self._refresh_setup()
        with self._update_lock:
            progress = self._update_progress
        if progress is not None and self._update_error is None and self.restart_exe is None:
            self._show_update_banner()

        if engine.last_error and engine.last_error != self._reported_error:
            self._reported_error = engine.last_error
            self._note("device.callback_failed", "error", reason=engine.last_error)
        self._refresh_reference()
        latency = ""
        if running:
            lat_in, lat_out = engine.latency_ms
            added = controller.cfg.lookahead_ms
            if engine.reference is not None:
                added += engine.reference.delay_ms  # the experimental option delays the microphone
            latency = t("stats.latency", inp=f"{lat_in:.0f}", out=f"{lat_out:.0f}", look=f"{added:.0f}")
        self.stats.configure(
            text=latency + t("stats.counters", xruns=engine.xruns, sent=link.packets_sent, received=link.packets_received)
        )


def _message_box(text: str) -> None:
    """A plain Windows message box, for when the Tk window is already gone."""
    if sys.platform == "win32":
        import ctypes

        ctypes.windll.user32.MessageBoxW(None, text, APP_TITLE, 0x30)  # MB_ICONWARNING


def run_gui(controller: AppController, instance: SingleInstance | None = None, background: bool = False) -> int:
    ctk.set_appearance_mode("dark")
    app = App(controller)
    if instance is not None:
        instance.listen(lambda: app.events.put("show"))  # a second copy was started
    controller.start_network()  # a failure is shown in the LAN panel
    try:
        from .tray import Tray

        app.tray = Tray(app.events, APP_TITLE)
        app.tray.start()
    except Exception:
        app.tray = None  # no tray available: closing the window quits
    if background and app.tray is not None:
        app.withdraw()
        app.after(500, app.start_in_background)
    app.sync_shell()
    if updater.is_frozen() and controller.cfg.check_updates:
        app.check_for_update()
    try:
        app.mainloop()
    finally:
        if app.tray is not None:
            app.tray.stop()
        controller.shutdown()  # frees the UDP ports before a new copy starts
    if instance is not None:
        instance.release()  # or the updated copy would find us and exit
    if app.restart_exe is not None and not updater.restart(app.restart_exe):
        _message_box(t("update.restart_blocked"))
    return 0
