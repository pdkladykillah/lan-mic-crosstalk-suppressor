"""In-app help: the short guide, the version, and the update check."""

from __future__ import annotations

import webbrowser

import customtkinter as ctk

from . import __version__, updater
from . import ui_theme as T
from .i18n import t
from .icon import apply_window_icon
from .ui_widgets import focusable_button, focusable_checkbox


class HelpWindow(ctk.CTkToplevel):
    def __init__(self, app) -> None:
        super().__init__(app, fg_color=T.WINDOW)
        self._app = app
        self.title(t("help.title"))
        apply_window_icon(self)
        self.geometry("600x640")
        self.minsize(460, 420)
        self.transient(app)
        self.protocol("WM_DELETE_WINDOW", self.destroy)
        self.bind("<Escape>", lambda _event: self.destroy())

        body = ctk.CTkTextbox(self, wrap="word", fg_color=T.PANEL, text_color=T.TEXT, font=ctk.CTkFont(size=13))
        body.insert("1.0", t("help.body"))
        for index, line in enumerate(t("help.body").splitlines(), start=1):
            if line and line == line.upper() and any(ch.isalpha() for ch in line):
                body.tag_add("heading", f"{index}.0", f"{index}.end")
        body.tag_config("heading", foreground=T.YELLOW)
        body.configure(state="disabled")
        body.pack(fill="both", expand=True, padx=16, pady=(16, 8))

        # First, because people open Help when something does not work.
        trouble = ctk.CTkFrame(self, fg_color="transparent")
        trouble.pack(fill="x", padx=16, pady=(0, 4))
        focusable_button(
            ctk.CTkButton(trouble, text=t("trouble.open"), height=30, fg_color=T.ACCENT, hover_color=T.ACCENT_HOVER,
                          command=self._troubleshoot)
        ).pack(side="left", pady=4)
        ctk.CTkLabel(trouble, text=t("trouble.open_hint"), text_color=T.TEXT_DIM, anchor="w", justify="left", wraplength=380).pack(
            side="left", fill="x", expand=True, padx=10
        )

        links = ctk.CTkFrame(self, fg_color="transparent")
        links.pack(fill="x", padx=16)
        for key, url in (("help.open_guide", updater.GUIDE_PAGE), ("help.report", updater.ISSUES_PAGE)):
            focusable_button(
                ctk.CTkButton(
                    links, text=t(key), height=26, fg_color=T.GRAY, hover_color=T.GRAY_HOVER,
                    command=lambda url=url: webbrowser.open(url),
                )
            ).pack(side="left", padx=(0, 8), pady=4)
        # Diagnostics for a bug report: the gate's inputs and decisions, no audio.
        focusable_button(
            ctk.CTkButton(
                links, text=t("diag.record"), height=26, fg_color=T.GRAY, hover_color=T.GRAY_HOVER,
                command=self._record_levels,
            )
        ).pack(side="left", padx=(0, 8), pady=4)

        update = ctk.CTkFrame(self, fg_color="transparent")
        update.pack(fill="x", padx=16, pady=(8, 16))
        ctk.CTkLabel(update, text=t("help.version", version=__version__), text_color=T.TEXT_DIM).grid(row=0, column=0, sticky="w")
        self._check = focusable_button(
            ctk.CTkButton(update, text=t("update.check_now"), height=26, fg_color=T.ACCENT, hover_color=T.ACCENT_HOVER, command=self._check_now)
        )
        self._check.grid(row=0, column=1, sticky="e", padx=(12, 0))
        update.grid_columnconfigure(0, weight=1)
        self._auto = focusable_checkbox(ctk.CTkCheckBox(update, text=t("update.auto_check"), command=self._toggle_auto))
        if app.c.cfg.check_updates:
            self._auto.select()
        self._auto.grid(row=1, column=0, columnspan=2, sticky="w", pady=(8, 0))
        self._startup = focusable_checkbox(ctk.CTkCheckBox(update, text=t("shell.start_with_windows"), command=self._toggle_shell))
        self._menu = focusable_checkbox(ctk.CTkCheckBox(update, text=t("shell.start_menu"), command=self._toggle_shell))
        for box, on in ((self._startup, app.c.cfg.start_with_windows), (self._menu, app.c.cfg.start_menu_shortcut)):
            if on:
                box.select()
            if not updater.is_frozen():
                box.configure(state="disabled")
        self._startup.grid(row=2, column=0, columnspan=2, sticky="w", pady=(8, 0))
        self._menu.grid(row=3, column=0, columnspan=2, sticky="w", pady=(8, 0))
        self._status = ctk.CTkLabel(update, text="", anchor="w", justify="left", wraplength=540, text_color=T.TEXT_DIM)
        self._status.grid(row=4, column=0, columnspan=2, sticky="w", pady=(6, 0))
        if not updater.is_frozen():
            self._status.configure(text=t("shell.exe_only"))

        self.after(200, self._take_focus)

    def _take_focus(self) -> None:
        if self.winfo_exists():
            self.lift()
            self.focus_force()

    def _toggle_auto(self) -> None:
        self._app.c.update(check_updates=bool(self._auto.get()))
        self._app.schedule_save()

    def _toggle_shell(self) -> None:
        self._app.c.update(start_with_windows=bool(self._startup.get()), start_menu_shortcut=bool(self._menu.get()))
        self._app.schedule_save()
        self._app.sync_shell(report=self.show_shell_error)

    def show_shell_error(self, error: str | None) -> None:
        if self.winfo_exists() and error:
            self._status.configure(text=t("shell.failed", reason=error), text_color=T.RED_TEXT)

    def _troubleshoot(self) -> None:
        self._app.open_troubleshoot()

    def _record_levels(self) -> None:
        if self._app.c.start_level_recording():
            self._status.configure(text=t("diag.started"), text_color=T.TEXT_DIM)
        else:
            self._status.configure(text=t("diag.needs_engine"), text_color=T.ORANGE_TEXT)

    def _check_now(self) -> None:
        if not updater.is_frozen():
            self._status.configure(text=t("update.source"), text_color=T.TEXT_DIM)
            return
        self._status.configure(text=t("update.checking"), text_color=T.TEXT_DIM)
        self._app.check_for_update(report=self.show_result)

    def show_result(self, result) -> None:
        """`result` is a Release, None (up to date) or an UpdateError."""
        if not self.winfo_exists():
            return
        if isinstance(result, updater.UpdateError):
            self._status.configure(text=t("update.check_failed", reason=str(result)), text_color=T.RED_TEXT)
        elif result is None:
            self._status.configure(text=t("update.up_to_date", version=__version__), text_color=T.GREEN_TEXT)
        else:
            self._status.configure(text=t("update.available", version=result.version_text), text_color=T.YELLOW)
