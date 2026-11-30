"""Spec section 6.5: the 5-second Auto Calibrate Bleed wizard."""

from __future__ import annotations

import threading
import time

import customtkinter as ctk

from . import ui_theme as T
from .calibration import CALIBRATION_SECONDS, collect_samples, compute_bleed_offset
from .i18n import t
from .icon import apply_window_icon
from .ui_widgets import focusable_button


class CalibrationDialog(ctk.CTkToplevel):
    def __init__(self, app) -> None:
        super().__init__(app, fg_color=T.WINDOW)
        self._app = app
        self._thread: threading.Thread | None = None
        self._samples: list[tuple[float, float]] = []
        self._cancel = False
        self._started_at = 0.0
        self._previous: tuple[float, bool] | None = None  # (bleed offset, calibrated) before this run

        self.title(t("cal.title"))
        apply_window_icon(self)
        self.geometry("480x300")
        self.resizable(False, False)
        self.transient(app)
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.bind("<Escape>", lambda _event: self.close())
        self.bind("<Return>", lambda _event: self._begin_if_idle())

        ctk.CTkLabel(self, justify="left", wraplength=430, text=t("cal.instructions")).pack(padx=24, pady=(20, 10), anchor="w")
        self._progress = ctk.CTkProgressBar(self)
        self._progress.set(0.0)
        self._progress.pack(fill="x", padx=24, pady=4)
        self._status = ctk.CTkLabel(self, text="", wraplength=430, justify="left", anchor="nw", height=54)
        self._status.pack(fill="x", padx=24, pady=(6, 0))

        buttons = ctk.CTkFrame(self, fg_color="transparent")
        buttons.pack(side="bottom", fill="x", padx=24, pady=(0, 16))
        self._close = focusable_button(
            ctk.CTkButton(buttons, text=t("cal.close"), width=90, fg_color=T.GRAY, hover_color=T.GRAY_HOVER, command=self.close)
        )
        self._close.pack(side="right")
        self._start = focusable_button(
            ctk.CTkButton(buttons, text=t("cal.start"), width=130, fg_color=T.ACCENT, hover_color=T.ACCENT_HOVER, command=self._begin)
        )
        self._start.pack(side="right", padx=8)
        self._undo = focusable_button(
            ctk.CTkButton(buttons, text=t("cal.undo"), width=90, fg_color=T.GRAY, hover_color=T.GRAY_HOVER, command=self._undo_result)
        )

        # A CTkToplevel is not viewable immediately; grabbing too early fails.
        self.after(200, self._take_focus)

    def _take_focus(self) -> None:
        if not self.winfo_exists():
            return
        self.lift()
        self.focus_force()
        self.grab_set()
        self._start._canvas.focus_set()

    def _say(self, text: str, color: str = T.TEXT) -> None:
        self._status.configure(text=text, text_color=color)

    def _begin_if_idle(self) -> None:
        if self._thread is None or not self._thread.is_alive():
            self._begin()

    def _begin(self) -> None:
        controller = self._app.c
        if not controller.engine.running:
            self._say(t("cal.engine_stopped"), T.RED_TEXT)
            return
        if not controller.link.is_online():
            self._say(t("cal.peer_offline"), T.RED_TEXT)
            return
        self._cancel = False
        self._undo.pack_forget()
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
            snap = self._app.c.gate.snapshot
            self._progress.set(min(elapsed / CALIBRATION_SECONDS, 1.0))
            self._say(
                t(
                    "cal.listening",
                    left=f"{max(CALIBRATION_SECONDS - elapsed, 0.0):.0f}",
                    remote=f"{snap.remote_db:.0f}",
                    local=f"{snap.local_db:.0f}",
                )
            )
            self.after(50, self._poll)
            return
        self._progress.set(1.0)
        cfg = self._app.c.cfg
        result = compute_bleed_offset(self._samples, cfg.remote_threshold_db)
        message = t(result.code, **result.params)
        if result.ok:
            self._previous = (cfg.bleed_offset_db, cfg.calibrated)
            self._app.apply_calibration(result.bleed_offset_db, calibrated=True)
            extra = t(
                "cal.result_extra",
                peak=f"{result.peak_remote_db:.0f}",
                windows=result.active_windows,
                previous=f"{self._previous[0]:.1f}",
            )
            self._say(f"{message}\n{extra}", T.YELLOW if result.capped else T.GREEN_TEXT)
            self._undo.pack(side="left")
        else:
            self._say(message, T.RED_TEXT)
        self._start.configure(state="normal", text=t("cal.again"))

    def _undo_result(self) -> None:
        if self._previous is None:
            return
        offset, calibrated = self._previous
        self._previous = None
        self._app.apply_calibration(offset, calibrated=calibrated)
        self._undo.pack_forget()
        self._say(t("cal.undone", value=f"{offset:.1f}"))

    def close(self) -> None:
        self._cancel = True
        try:
            self.grab_release()
        finally:
            self.destroy()
