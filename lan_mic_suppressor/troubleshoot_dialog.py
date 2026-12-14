"""The "Troubleshoot" dialog: guides both people through troubleshoot.py's steps."""

from __future__ import annotations

import customtkinter as ctk

from . import troubleshoot as tr
from . import ui_theme as T
from .i18n import t
from .icon import apply_window_icon
from .ui_widgets import focusable_button

POLL_MS = 100


class TroubleshootDialog(ctk.CTkToplevel):
    def __init__(self, app) -> None:
        super().__init__(app, fg_color=T.WINDOW)
        self._app = app
        self._running = False
        self._connection: list[tr.Finding] = []
        self._row = 0

        self.title(t("trouble.title"))
        apply_window_icon(self)
        self.geometry("620x560")
        self.minsize(520, 440)
        self.transient(app)
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.bind("<Escape>", lambda _event: self.close())

        self._intro = ctk.CTkLabel(self, text=t("trouble.intro"), justify="left", anchor="w", wraplength=570)
        self._intro.pack(fill="x", padx=24, pady=(20, 8))
        self._step = ctk.CTkLabel(self, text="", justify="left", anchor="w", wraplength=570,
                                  font=ctk.CTkFont(size=16, weight="bold"))
        self._step.pack(fill="x", padx=24)
        self._progress = ctk.CTkProgressBar(self)
        self._progress.set(0.0)
        self._progress.pack(fill="x", padx=24, pady=(8, 4))
        self._levels = ctk.CTkLabel(self, text="", anchor="w", text_color=T.TEXT_DIM)
        self._levels.pack(fill="x", padx=24)

        self._results = ctk.CTkScrollableFrame(self, fg_color=T.PANEL)
        self._results.pack(fill="both", expand=True, padx=24, pady=(8, 8))
        self._results.grid_columnconfigure(1, weight=1)

        buttons = ctk.CTkFrame(self, fg_color="transparent")
        buttons.pack(side="bottom", fill="x", padx=24, pady=(0, 16))
        focusable_button(
            ctk.CTkButton(buttons, text=t("trouble.close"), width=90, fg_color=T.GRAY, hover_color=T.GRAY_HOVER, command=self.close)
        ).pack(side="right")
        self._start = focusable_button(
            ctk.CTkButton(buttons, text=t("trouble.start"), width=150, fg_color=T.ACCENT, hover_color=T.ACCENT_HOVER, command=self._begin)
        )
        self._start.pack(side="right", padx=8)
        self.after(200, self._take_focus)

    def _take_focus(self) -> None:
        if self.winfo_exists():
            self.lift()
            self.focus_force()
            self._start._canvas.focus_set()

    # ------------------------------------------------------------ steps

    def _begin(self) -> None:
        if self._running:
            return
        controller = self._app.c
        self._clear_results()
        self._progress.set(0.0)
        self._levels.configure(text="")
        step = controller.troubleshoot_connection()
        self._connection = step.findings
        if step.stop:
            self._step.configure(text=t("trouble.step1_failed"), text_color=T.RED_TEXT)
            self._show(step.findings)
            self._start.configure(text=t("trouble.again"))
            return
        if not controller.start_troubleshoot():
            self._step.configure(text=t("trouble.busy"), text_color=T.ORANGE_TEXT)
            return
        self._running = True
        self._start.configure(state="disabled")
        self._poll()

    def _poll(self) -> None:
        if not self._running or not self.winfo_exists():
            return
        controller = self._app.c
        done = controller.finish_troubleshoot()
        if done is not None:
            self._finish(*done)
            return
        progress = controller.troubleshoot_progress() or 0.0
        elapsed = progress * tr.TOTAL_SECONDS
        self._progress.set(progress)
        if elapsed < tr.PEER_SECONDS:
            text = t("trouble.step_peer", left=f"{tr.PEER_SECONDS - elapsed:.0f}")
        elif elapsed < tr.PEER_SECONDS + tr.SWITCH_SECONDS:
            text = t("trouble.step_switch")
        else:
            text = t("trouble.step_me", left=f"{tr.TOTAL_SECONDS - elapsed:.0f}")
        self._step.configure(text=text, text_color=T.YELLOW)
        snap = controller.gate.snapshot
        self._levels.configure(text=t("trouble.levels", local=f"{snap.local_db:.0f}", remote=f"{snap.remote_db:.0f}"))
        self.after(POLL_MS, self._poll)

    def _finish(self, findings: list[tr.Finding], path: str | None) -> None:
        self._running = False
        self._progress.set(1.0)
        self._levels.configure(text="")
        everything = self._connection + findings
        problems = sum(1 for f in everything if not f.ok)
        self._step.configure(
            text=t("trouble.done_ok") if problems == 0 else t("trouble.done_problems", count=problems),
            text_color=T.GREEN_TEXT if problems == 0 else T.ORANGE_TEXT,
        )
        self._show(everything)
        self._note(t("trouble.discord_reminder"))
        if path:
            self._note(t("trouble.saved", path=path))
        self._start.configure(state="normal", text=t("trouble.again"))

    # ------------------------------------------------------------ results

    def _clear_results(self) -> None:
        for child in self._results.winfo_children():
            child.destroy()
        self._row = 0

    def _show(self, findings: list[tr.Finding]) -> None:
        for finding in findings:
            mark, color = ("✓", T.GREEN_TEXT) if finding.ok else ("⚠", T.ORANGE_TEXT)
            ctk.CTkLabel(self._results, text=mark, text_color=color, font=ctk.CTkFont(size=16, weight="bold"), width=24).grid(
                row=self._row, column=0, sticky="nw", padx=(4, 6), pady=(6, 0)
            )
            ctk.CTkLabel(self._results, text=t(finding.key, **finding.params), justify="left", anchor="w", wraplength=440).grid(
                row=self._row, column=1, sticky="w", pady=(6, 0)
            )
            self._row += 1
            if finding.fix is not None:
                self._fix_button(finding.fix)

    def _fix_button(self, fix: tr.Fix) -> None:
        button = focusable_button(
            ctk.CTkButton(self._results, text=t(fix.label, **fix.params), height=26, fg_color=T.ACCENT, hover_color=T.ACCENT_HOVER)
        )

        def apply() -> None:
            self._app.apply_fix(fix.changes)
            button.configure(text=t("trouble.fixed"), state="disabled", fg_color=T.GRAY)

        button.configure(command=apply)
        button.grid(row=self._row, column=1, sticky="w", pady=(4, 2))
        self._row += 1

    def _note(self, text: str) -> None:
        ctk.CTkLabel(self._results, text=text, justify="left", anchor="w", wraplength=470, text_color=T.TEXT_DIM).grid(
            row=self._row, column=0, columnspan=2, sticky="w", padx=4, pady=(10, 0)
        )
        self._row += 1

    def close(self) -> None:
        if self._running:
            self._app.c.cancel_troubleshoot()
        self._running = False
        self.destroy()
