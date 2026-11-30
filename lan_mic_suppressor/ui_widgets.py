"""Reusable pieces of the GUI: level meter, tooltip, keyboard support, slider row.

customtkinter widgets are frames around a private canvas and take no keyboard
focus on their own. The helpers here make that canvas a tab stop, give it a
visible focus state and bind the usual keys. They rely on the private
`_canvas` attribute, which is why customtkinter is pinned in requirements.txt.
"""

from __future__ import annotations

import tkinter as tk
from typing import Callable

import customtkinter as ctk

from . import ui_theme as T

METER_MIN_DB = -80.0
NO_READING = "—"  # em dash: there is no level to show


class VuMeter(ctk.CTkCanvas):
    """Horizontal dB bar with named vertical marker lines."""

    BAR_HEIGHT = 20

    def __init__(self, master, markers: dict[str, str], bar_color: str) -> None:
        super().__init__(master, height=self.BAR_HEIGHT + 16, highlightthickness=0, bg=T.PANEL)
        self._level = METER_MIN_DB
        self._marker_values: dict[str, float | None] = {name: None for name in markers}
        self._track = self.create_rectangle(0, 0, 0, 0, fill=T.TRACK, width=0)
        font = ("Segoe UI", 8)
        self._ticks = [
            (db, self.create_line(0, 0, 0, 0, fill=T.TICK), self.create_text(0, 0, text=f"{db}", fill=T.TEXT_DIM, font=font))
            for db in (-60, -40, -20)
        ]
        self._low = self.create_text(0, 0, text=f"{METER_MIN_DB:.0f}", fill=T.TEXT_DIM, font=font, anchor="w")
        self._high = self.create_text(0, 0, text="0 dB", fill=T.TEXT_DIM, font=font, anchor="e")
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
        width, label_y = self.winfo_width(), self.BAR_HEIGHT + 8
        self.coords(self._track, 0, 0, width, self.BAR_HEIGHT)
        for db, line, text in self._ticks:
            x = self._x(db)
            self.coords(line, x, 0, x, self.BAR_HEIGHT)
            self.coords(text, x, label_y)
        self.coords(self._low, 1, label_y)
        self.coords(self._high, width - 1, label_y)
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


class Tooltip:
    """Explains a control after the pointer has rested on it for a moment."""

    def __init__(self, widget, text: str | Callable[[], str], delay_ms: int = 450) -> None:
        """`text` may be a function, for text that changes (a menu's current value)."""
        self._widget, self._text, self._delay = widget, text, delay_ms
        self._job = None
        self._tip: tk.Toplevel | None = None
        widget.bind("<Enter>", self._schedule, add="+")
        widget.bind("<Leave>", self.hide, add="+")
        widget.bind("<ButtonPress>", self.hide, add="+")

    def _schedule(self, _event=None) -> None:
        self._cancel()
        self._job = self._widget.after(self._delay, self._show)

    def _cancel(self) -> None:
        if self._job is not None:
            self._widget.after_cancel(self._job)
            self._job = None

    def _show(self) -> None:
        self._job = None
        text = self._text() if callable(self._text) else self._text
        if self._tip is not None or not text or not self._widget.winfo_viewable():
            return
        tip = tk.Toplevel(self._widget)
        tip.wm_overrideredirect(True)
        tip.attributes("-topmost", True)
        tk.Label(
            tip, text=text, justify="left", wraplength=340, bg=T.TOOLTIP, fg=T.TEXT,
            padx=10, pady=7, bd=0, font=("Segoe UI", 9),
        ).pack()
        x = self._widget.winfo_rootx()
        y = self._widget.winfo_rooty() + self._widget.winfo_height() + 6
        tip.wm_geometry(f"+{x}+{y}")
        self._tip = tip

    def hide(self, _event=None) -> None:
        self._cancel()
        if self._tip is not None:
            self._tip.destroy()
            self._tip = None


# ---------------------------------------------------------------- keyboard


def tab_stop(widget, on_focus: Callable[[], None], on_blur: Callable[[], None], keys: dict[str, Callable[[], None]]) -> None:
    """Make a customtkinter widget reachable with Tab and operable with `keys`."""
    canvas = widget._canvas
    canvas.configure(takefocus=1)
    canvas.bind("<FocusIn>", lambda _event: on_focus(), add="+")
    canvas.bind("<FocusOut>", lambda _event: on_blur(), add="+")
    for sequence, action in keys.items():
        canvas.bind(sequence, lambda _event, action=action: _run(action), add="+")


def _run(action: Callable[[], None]) -> str:
    action()
    return "break"


def set_tab_stop(widget, enabled: bool) -> None:
    widget._canvas.configure(takefocus=1 if enabled else 0)


def focusable_button(button: ctk.CTkButton) -> ctk.CTkButton:
    normal = {"border_width": button.cget("border_width"), "border_color": button.cget("border_color")}
    tab_stop(
        button,
        lambda: button.configure(border_width=2, border_color=T.FOCUS),
        lambda: button.configure(**normal),
        {"<Return>": button.invoke, "<space>": button.invoke},
    )
    return button


def focusable_checkbox(box: ctk.CTkCheckBox) -> ctk.CTkCheckBox:
    normal = {"border_color": box.cget("border_color"), "fg_color": box.cget("fg_color")}
    tab_stop(
        box,
        lambda: box.configure(border_color=T.FOCUS, fg_color=T.ACCENT_LIGHT),
        lambda: box.configure(**normal),
        {"<Return>": box.toggle, "<space>": box.toggle},
    )
    return box


def focusable_switch(switch: ctk.CTkSwitch) -> ctk.CTkSwitch:
    tab_stop(
        switch,
        lambda: switch.configure(border_width=2, border_color=T.FOCUS),
        lambda: switch.configure(border_width=0, border_color="transparent"),
        {"<Return>": switch.toggle, "<space>": switch.toggle},
    )
    return switch


def focusable_combobox(box: ctk.CTkComboBox) -> ctk.CTkComboBox:
    """The entry part already takes focus; Down opens the list."""
    box._entry.bind("<Down>", lambda _event: _run(box._open_dropdown_menu), add="+")
    return box


def focusable_option_menu(menu: ctk.CTkOptionMenu) -> ctk.CTkOptionMenu:
    normal = {"fg_color": menu.cget("fg_color"), "button_color": menu.cget("button_color")}
    tab_stop(
        menu,
        lambda: menu.configure(fg_color=T.ACCENT_LIGHT, button_color=T.ACCENT_LIGHT),
        lambda: menu.configure(**normal),
        {"<Return>": menu._open_dropdown_menu, "<space>": menu._open_dropdown_menu, "<Down>": menu._open_dropdown_menu},
    )
    return menu


def focusable_segmented(segmented: ctk.CTkSegmentedButton, on_step: Callable[[int], None]) -> ctk.CTkSegmentedButton:
    """One tab stop for the whole switch; the arrow keys move the selection."""
    normal = segmented.cget("fg_color")
    tab_stop(
        segmented,
        lambda: segmented.configure(fg_color=T.FOCUS),
        lambda: segmented.configure(fg_color=normal),
        {
            "<Left>": lambda: on_step(-1),
            "<Up>": lambda: on_step(-1),
            "<Right>": lambda: on_step(1),
            "<Down>": lambda: on_step(1),
        },
    )
    return segmented


# ---------------------------------------------------------------- slider row


class SliderRow:
    """Label, slider and value read-out on one grid row."""

    def __init__(
        self,
        parent,
        row: int,
        label: str,
        lo: float,
        hi: float,
        step: float,
        unit: str,
        value: float,
        on_change: Callable[[float], None],
        hint: str | Callable[[], str] = "",
        on_hint: Callable[[str], None] | None = None,
        with_label: bool = True,
    ) -> None:
        """`label` and `hint` may be functions, so the row follows a language change."""
        self._lo, self._hi, self._step = lo, hi, step
        self._format = ("{:.1f} " if step < 1 else "{:.0f} ") + unit
        self._on_change = on_change
        self._hint, self._on_hint = hint, on_hint
        self._enabled = True
        self._focused = False
        self._row = row
        self.value = value

        self._label_text = label
        self.label = None
        if with_label:
            self.label = ctk.CTkLabel(parent, text=label() if callable(label) else label, anchor="w")
            self.label.grid(row=row, column=0, sticky="w", padx=(14, 8), pady=5)
        self.readout = ctk.CTkLabel(parent, width=76, anchor="e", font=ctk.CTkFont(family=T.MONO, size=13))
        self.readout.grid(row=row, column=2, padx=(4, 14))
        self.slider = ctk.CTkSlider(
            parent, from_=lo, to=hi, number_of_steps=round((hi - lo) / step), command=self._dragged,
            fg_color=T.SLIDER_TRACK, progress_color=T.SLIDER_FILL,
            button_color=T.ACCENT, button_hover_color=T.ACCENT_HOVER,
        )
        self.slider.grid(row=row, column=1, sticky="ew", padx=4)
        self._widgets = [w for w in (self.label, self.readout, self.slider) if w is not None]

        tab_stop(
            self.slider,
            lambda: self._set_focus(True),
            lambda: self._set_focus(False),
            {
                "<Left>": lambda: self.nudge(-1),
                "<Down>": lambda: self.nudge(-1),
                "<Right>": lambda: self.nudge(1),
                "<Up>": lambda: self.nudge(1),
                "<Next>": lambda: self.nudge(-10),
                "<Prior>": lambda: self.nudge(10),
                "<Home>": lambda: self._commit(self._lo),
                "<End>": lambda: self._commit(self._hi),
            },
        )
        if hint:
            for widget in (self.label, self.slider):
                if widget is not None:
                    Tooltip(widget, hint)
        self.set_value(value)

    def _snap(self, raw: float) -> float:
        value = round(raw / self._step) * self._step + 0.0  # "+ 0.0" turns -0.0 into 0.0
        return min(max(value, self._lo), self._hi)

    def set_value(self, value: float) -> None:
        """Move the slider without reporting a change."""
        self.value = self._snap(value)
        self.slider.set(self.value)
        self.readout.configure(text=self._format.format(self.value))

    def _commit(self, value: float) -> None:
        self.set_value(value)
        self._on_change(self.value)

    def _dragged(self, raw: float) -> None:
        self.value = self._snap(raw)
        self.readout.configure(text=self._format.format(self.value))
        self._on_change(self.value)

    def nudge(self, steps: int) -> None:
        if self._enabled:
            self._commit(self.value + steps * self._step)

    def relabel(self) -> None:
        if self.label is not None and callable(self._label_text):
            self.label.configure(text=self._label_text())

    def _set_focus(self, focused: bool) -> None:
        self._focused = focused
        self._restyle()
        if self._on_hint is not None:
            hint = self._hint() if callable(self._hint) else self._hint
            self._on_hint(hint if focused else "")

    def set_enabled(self, enabled: bool, managed: bool = False) -> None:
        """`managed`: locked because the app sets the value itself. The value
        stays readable, unlike a setting that does not apply at all."""
        self._enabled = enabled
        self._managed = managed and not enabled
        self.slider.configure(state="normal" if enabled else "disabled")
        set_tab_stop(self.slider, enabled)
        self._restyle()

    def _restyle(self) -> None:
        if getattr(self, "_managed", False):
            knob, fill, track, text = T.DISABLED_KNOB, T.DISABLED_KNOB, T.DISABLED_FILL, T.TEXT_DIM
        elif not self._enabled:
            knob, fill, track, text = T.DISABLED_KNOB, T.DISABLED_FILL, T.DISABLED_FILL, T.TEXT_DISABLED
        else:
            knob = T.FOCUS if self._focused else T.ACCENT
            fill, track, text = T.SLIDER_FILL, T.SLIDER_TRACK, T.TEXT
        self.slider.configure(
            button_color=knob,
            button_hover_color=knob if (self._focused or not self._enabled) else T.ACCENT_HOVER,
            progress_color=fill,
            fg_color=track,
        )
        self.readout.configure(text_color=text)
        if self.label is not None:
            self.label.configure(text_color=text)

    def show(self, visible: bool) -> None:
        for widget in self._widgets:
            if visible:
                widget.grid()
            else:
                widget.grid_remove()
