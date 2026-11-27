"""Spec section 6.5: the 5-second Auto Calibrate Bleed wizard."""

from __future__ import annotations

import threading
import time

import customtkinter as ctk

from . import ui_theme as T
from .calibration import CALIBRATION_SECONDS, collect_samples, compute_bleed_offset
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

        self.title("Auto Calibrate Bleed")
        self.geometry("470x292")
        self.resizable(False, False)
        self.transient(app)
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.bind("<Escape>", lambda _event: self.close())
        self.bind("<Return>", lambda _event: self._begin_if_idle())

        ctk.CTkLabel(
            self,
            justify="left",
            wraplength=420,
            text=(
                "1. Stay silent at this PC.\n"
                "2. Ask the person next to you to talk loudly into their microphone for 5 seconds.\n"
                "3. Press Start just before they begin.\n\n"
                "The app compares how loud they are on their microphone with how loud they are "
                "on yours, and sets Bleed Offset to the difference."
            ),
        ).pack(padx=24, pady=(20, 10), anchor="w")
        self._progress = ctk.CTkProgressBar(self)
        self._progress.set(0.0)
        self._progress.pack(fill="x", padx=24, pady=4)
        self._status = ctk.CTkLabel(self, text="", wraplength=420, justify="left", anchor="nw", height=54)
        self._status.pack(fill="x", padx=24, pady=(6, 0))

        buttons = ctk.CTkFrame(self, fg_color="transparent")
        buttons.pack(side="bottom", fill="x", padx=24, pady=(0, 16))
        self._close = focusable_button(
            ctk.CTkButton(buttons, text="Close", width=90, fg_color=T.GRAY, hover_color=T.GRAY_HOVER, command=self.close)
        )
        self._close.pack(side="right")
        self._start = focusable_button(
            ctk.CTkButton(buttons, text="Start (5 s)", width=120, fg_color=T.ACCENT, hover_color=T.ACCENT_HOVER, command=self._begin)
        )
        self._start.pack(side="right", padx=8)
        self._undo = focusable_button(
            ctk.CTkButton(buttons, text="Undo", width=90, fg_color=T.GRAY, hover_color=T.GRAY_HOVER, command=self._undo_result)
        )

        # A CTkToplevel is not viewable immediately; grabbing too early fails.
        self.after(200, self._take_focus)

    def _take_focus(self) -> None:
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
            self._say("The engine is stopped. Close this window and press Start Engine first.", T.RED_TEXT)
            return
        if not controller.link.is_online():
            self._say("The peer is offline. Start the app and the engine on the other PC.", T.RED_TEXT)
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
                f"Listening, {max(CALIBRATION_SECONDS - elapsed, 0.0):.0f} s left. Stay silent.\n"
                f"Peer {snap.remote_db:.0f} dB, this microphone {snap.local_db:.0f} dB"
            )
            self.after(50, self._poll)
            return
        self._progress.set(1.0)
        cfg = self._app.c.cfg
        result = compute_bleed_offset(self._samples, cfg.remote_threshold_db)
        if result.ok:
            self._previous = (cfg.bleed_offset_db, cfg.calibrated)
            self._app.apply_calibration(result.bleed_offset_db, calibrated=True)
            self._say(
                f"{result.message}\nPeer peaked at {result.peak_remote_db:.0f} dB "
                f"({result.active_windows} loud segments). It was {self._previous[0]:.1f} dB before.",
                T.YELLOW if result.capped else T.GREEN_TEXT,
            )
            self._undo.pack(side="left")
        else:
            self._say(result.message, T.RED_TEXT)
        self._start.configure(state="normal", text="Run again")

    def _undo_result(self) -> None:
        if self._previous is None:
            return
        offset, calibrated = self._previous
        self._previous = None
        self._app.apply_calibration(offset, calibrated=calibrated)
        self._undo.pack_forget()
        self._say(f"Bleed Offset is back at {offset:.1f} dB.")

    def close(self) -> None:
        self._cancel = True
        self.grab_release()
        self.destroy()
