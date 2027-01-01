"""
gui/widgets.py — Building blocks of the tabs
==============================================
Small widgets with the colours of the application.  None of them knows about
profiles or rendering; they only show values and report clicks.
"""
from __future__ import annotations

import logging
import math
import os
import platform
import re
import subprocess
import sys
import tkinter as tk
from collections.abc import Callable
from pathlib import Path
from tkinter import colorchooser, filedialog, messagebox
from tkinter import font as tkfont
from tkinter import ttk
from typing import Any

import customtkinter as ctk
from PIL import Image, ImageDraw, ImageFont, ImageOps, ImageTk

from core.models import ArchivePlan
from engine.title import DEFAULT_FONT

from .constants import (
    _ACCENT, _ACCENT2, _ACCENT_HOVER, _BG, _BORDER, _DIM, _DRAWN, _DSN_COLORS, _ERROR, _FILL, _ON_ACCENT, _OUTLINE,
    _PANEL, _PANEL2, _SELECTED, _SWITCH, _TEXT, _WARN, KIND_TITLES,
)
from .fonts import F, get_scale, on_scale
from .jobs import in_background, system_environment
from .menu_entry import entry_file

log = logging.getLogger(__name__)


def button(parent: tk.Misc, text: str, command: Callable[[], object], **options) -> ctk.CTkButton:
    """A button with an outline; *options* override the look."""
    look = dict(height=28, width=20, corner_radius=8, border_width=1, border_color=_OUTLINE,
                fg_color=_PANEL2, hover_color=_FILL, text_color=_TEXT, font=F(12))
    return ctk.CTkButton(parent, text=text, command=command, **(look | options))


def section(parent: tk.Misc, title: str) -> ctk.CTkFrame:
    """A title with a card below it.  Returns the card; its ``reason`` tells why it is off."""
    header = ctk.CTkFrame(parent, fg_color="transparent")
    header.pack(fill="x", padx=12, pady=(8, 3))
    label = ctk.CTkLabel(header, text=title, font=F(12, "bold"), text_color=_TEXT, height=20)
    label.pack(side="left")
    reason = ctk.CTkLabel(header, text="", font=F(11), text_color=_WARN, height=20)
    reason.pack(side="right")
    card = ctk.CTkFrame(parent, fg_color=_PANEL2, corner_radius=10)
    card.pack(fill="x", padx=12)
    card.header, card.title, card.reason = header, label, reason
    return card


def row(parent: tk.Misc) -> ctk.CTkFrame:
    """One line of a card."""
    frame = ctk.CTkFrame(parent, fg_color="transparent")
    frame.pack(fill="x", padx=10, pady=4)
    return frame


def switches(parent: tk.Misc, *items: tuple[str, ctk.BooleanVar]) -> list[ctk.CTkSwitch]:
    """On/off switches side by side."""
    line = row(parent)
    made = []
    for column, (text, var) in enumerate(items):
        line.grid_columnconfigure(column, weight=1, uniform="switch")
        made.append(switch(line, text, var))
        made[-1].grid(row=0, column=column, sticky="w")
    return made


def switch(parent: tk.Misc, text: str, var: ctk.BooleanVar) -> ctk.CTkSwitch:
    return ctk.CTkSwitch(
        parent, text=text, variable=var, width=30, height=22, switch_width=30, switch_height=16,
        fg_color=_FILL, progress_color=_SWITCH, button_color=_TEXT, button_hover_color="#ffffff",
        text_color=_TEXT, font=F(12),
    )


class Segments(ctk.CTkSegmentedButton):
    """Values side by side.  The chosen one has its own background and a bright text."""

    def __init__(self, parent: tk.Misc, size: int = 12, **options) -> None:
        look = dict(font=F(size), fg_color=_OUTLINE, border_width=1, corner_radius=8, unselected_color=_BG,
                    unselected_hover_color=_FILL, selected_color=_SELECTED, selected_hover_color=_SELECTED, text_color=_TEXT)
        super().__init__(parent, **(look | options))

    def _configure_button_corners_for_index(self, index: int) -> None:
        """Nothing of the outline in the corners between two values."""
        self._buttons_dict[self._value_list[index]].configure(background_corner_colors=(self._bg_color,) * 4)

    # CustomTkinter has one color for all the texts.  These two draw a value again after each change.
    def _select_button_by_value(self, value: str) -> None:
        super()._select_button_by_value(value)
        if value in self._buttons_dict:
            self._buttons_dict[value].configure(text_color=_ACCENT)

    def _unselect_button_by_value(self, value: str) -> None:
        super()._unselect_button_by_value(value)
        if value in self._buttons_dict:
            self._buttons_dict[value].configure(text_color=self._sb_text_color)


class Choice(Segments):
    """One of a few values, all visible.  *choices* maps each value of *var* to its name in the window."""

    def __init__(self, parent: tk.Misc, var: ctk.StringVar, choices: dict[str, str]) -> None:
        names = {name: value for value, name in choices.items()}
        super().__init__(
            parent, values=list(names), height=28, dynamic_resizing=False, command=lambda name: var.set(names[name]))
        self._chosen, self._choices = var, choices
        var.trace_add("write", self.refresh)
        self.refresh()

    def refresh(self, *_) -> None:
        self.set(self._choices.get(self._chosen.get(), ""))


# What fades when a widget is off
_COLORS: dict[type, tuple[str, ...]] = {
    ctk.CTkLabel:           ("text_color",),
    ctk.CTkEntry:           ("text_color", "border_color"),
    ctk.CTkButton:          ("text_color", "border_color"),
    ctk.CTkSwitch:          ("text_color", "progress_color", "button_color"),
    ctk.CTkSlider:          ("progress_color", "button_color"),
    ctk.CTkComboBox:        ("text_color", "button_color", "border_color"),
    ctk.CTkSegmentedButton: ("text_color", "fg_color"),
}


def _faded(color: str) -> str:
    """*color*, almost as dark as a card."""
    return "#" + "".join(f"{round(int(color[i:i + 2], 16) * .35 + int(_PANEL2[i:i + 2], 16) * .65):02x}" for i in (1, 3, 5))


def _faded_icon(icon: ctk.CTkImage) -> ctk.CTkImage:
    image = icon.cget("light_image").copy()
    image.putalpha(image.getchannel("A").point(lambda a: round(a * .35)))
    return ctk.CTkImage(image, size=icon.cget("size"))


def set_active(widget: tk.Misc, active: bool) -> None:
    """
    Switch *widget* and all that is in it on or off.  What is off is faded and does not react.

    Change the colors of a widget only while it is on: the ones of that moment come back.
    """
    colors = next((_COLORS[t] for t in type(widget).__mro__ if t in _COLORS), None)
    before = getattr(widget, "_before_off", None)
    if colors and active and before:
        widget.configure(**before)
        widget._before_off = None
    elif colors and not active and not before:
        look = {name: widget.cget(name) for name in colors}
        off  = {name: _faded(color) for name, color in look.items()}
        if not isinstance(widget, ctk.CTkLabel):
            look["state"], off["state"] = widget.cget("state"), "disabled"
            if type(widget) not in (ctk.CTkEntry, ctk.CTkSlider):
                look["text_color_disabled"], off["text_color_disabled"] = widget.cget("text_color_disabled"), off["text_color"]
            if isinstance(widget, ctk.CTkButton) and widget.cget("image"):
                look["image"], off["image"] = widget.cget("image"), _faded_icon(widget.cget("image"))
        widget.configure(**off)
        widget._before_off = look
    if not isinstance(widget, ctk.CTkSegmentedButton):   # it takes care of its own buttons
        for child in widget.winfo_children():
            set_active(child, active)


def dropdown(parent: tk.Misc, label: str, var: ctk.StringVar, values: list[str],
             editable: bool = False) -> ctk.CTkFrame:
    """A label and a list of choices; *editable* accepts other values too."""
    frame = ctk.CTkFrame(parent, fg_color="transparent")
    ctk.CTkLabel(frame, text=label, font=F(12), text_color=_DIM, width=52, anchor="w").pack(side="left")
    ctk.CTkComboBox(
        frame, variable=var, values=values, width=86, height=26,
        state="normal" if editable else "readonly",
        fg_color=_BG, button_color=_OUTLINE, border_color=_OUTLINE, border_width=1,
        text_color=_TEXT, dropdown_fg_color=_PANEL2, font=F(12),
    ).pack(side="left", fill="x", expand=True)
    return frame


class ColorField(ctk.CTkFrame):
    """
    A color with a field for its code.  A click on it opens the color window of the system.

    *var* is ``"#rrggbb"``, or ``"auto"`` for the color that *default* returns.
    *favorites* is a list of colors with spaces between them.  The star adds the color to
    it, or removes it; a click on one of the small squares uses that favorite.
    """

    _IN_LINE = 10   # favorites side by side

    def __init__(self, parent: tk.Misc, var: ctk.StringVar, default: Callable[[], str | None],
                 favorites: ctk.StringVar) -> None:
        super().__init__(parent, fg_color="transparent")
        self.pack(fill="x", padx=10, pady=4)
        self._var, self._default, self._favorites = var, default, favorites
        self.squares: dict[str, ctk.CTkButton] = {}   # favorite → its button
        self._list = ctk.CTkFrame(self, fg_color="transparent")   # packed only with a favorite in it
        self.swatch = ctk.CTkButton(self, text="", width=132, height=26, corner_radius=4, border_width=1,
                                    border_color=_OUTLINE, command=self._choose)
        self.swatch.pack(side="left")   # a button without text does not grow
        self.auto = button(self, "auto", lambda: var.set("auto"), height=22, font=F(11))
        self.auto.pack(side="right", padx=(6, 0))
        self.star = button(self, "", self._toggle_favorite, width=26, height=24)
        self.star.pack(side="right", padx=(6, 0))
        self.entry = ctk.CTkEntry(self, width=78, height=24, justify="center", fg_color=_BG,
                                  border_color=_OUTLINE, border_width=1, text_color=_TEXT, font=F(12))
        self.entry.pack(side="right", padx=(6, 0))
        self.entry.bind("<KeyRelease>", self._typed)
        var.trace_add("write", self.refresh)
        favorites.trace_add("write", self._show_favorites)
        self._show_favorites()

    @property
    def color(self) -> str | None:
        """The color shown; ``None`` while the text is not a color."""
        text  = self._var.get().strip()
        color = self._default() if text in ("", "auto") else "#" + text.lstrip("#")
        return color if color and re.fullmatch(r"#[0-9a-fA-F]{6}", color) else None

    def refresh(self, *_) -> None:
        auto, color = self._var.get().strip() in ("", "auto"), self.color
        self.swatch.configure(fg_color=color or _PANEL, hover_color=color or _PANEL)
        self.auto.configure(border_color=_ACCENT if auto else _OUTLINE, text_color=_ACCENT if auto else _DIM)
        if color and self.entry.get().strip().lstrip("#") != color.lstrip("#"):
            self.entry.delete(0, "end")
            self.entry.insert(0, color)
        chosen = color.lower() if color else None
        self.star.configure(image=star_icon(chosen in self.squares), state="normal" if color else "disabled")
        for favorite, square in self.squares.items():
            square.configure(border_color=_ACCENT if favorite == chosen else _OUTLINE,
                             border_width=2 if favorite == chosen else 1)

    def _show_favorites(self, *_) -> None:
        for square in self.squares.values():
            square.destroy()
        # The text comes from a file: what is not a color is ignored.
        colors = dict.fromkeys(re.findall(r"#[0-9a-f]{6}\b", self._favorites.get().lower()))
        self.squares = {color: ctk.CTkButton(
            self._list, text="", width=22, height=22, corner_radius=4, fg_color=color, hover_color=color,
            command=lambda color=color: self._var.set(color)) for color in colors}
        for number, square in enumerate(self.squares.values()):
            square.grid(row=number // self._IN_LINE, column=number % self._IN_LINE, padx=(0, 6), pady=(6, 0))
        if self.squares:
            self._list.pack(side="bottom", anchor="w", before=self.swatch)
        else:
            self._list.pack_forget()
        self.refresh()

    def _toggle_favorite(self) -> None:
        color = self.color.lower()   # the star is off while the text is not a color
        kept  = [favorite for favorite in self.squares if favorite != color]
        self._favorites.set(" ".join(kept if color in self.squares else [*kept, color]))

    def _typed(self, *_) -> None:
        text = self.entry.get().strip()
        if text != self.color:   # a key such as Tab changes nothing
            self._var.set(text or "auto")

    def _choose(self) -> None:
        _, color = colorchooser.askcolor(self.color, title="Color", parent=self)
        if color:
            self._var.set(color)


class ValueSlider(ctk.CTkFrame):
    """
    A slider with a field for the exact number, both tied to the text in *var*.

    With *default*, *var* can also be ``"auto"``: the widget then shows the number
    that *default* returns and lights the "auto" button.
    """

    def __init__(self, parent: tk.Misc, label: str, var: ctk.StringVar, top: float,
                 decimals: int = 0, default: Callable[[], float] | None = None) -> None:
        super().__init__(parent, fg_color="transparent")
        self.pack(fill="x", padx=10, pady=4)
        self._var, self._top, self._decimals, self._default = var, top, decimals, default
        self._typing = False

        ctk.CTkLabel(self, text=label, font=F(12), text_color=_TEXT, width=62, anchor="w").pack(side="left")
        self.entry = ctk.CTkEntry(self, width=48, height=24, justify="center", fg_color=_BG,
                                  border_color=_OUTLINE, border_width=1, text_color=_TEXT, font=F(12))
        self.entry.pack(side="right", padx=(8, 0))
        if default is not None:
            self._auto = button(self, "auto", lambda: var.set("auto"), height=22, font=F(11))
            self._auto.pack(side="right", padx=(8, 0))
        self.slider = ctk.CTkSlider(
            self, from_=0, to=top, number_of_steps=100 if decimals else int(top), height=14,
            button_color=_ACCENT, button_hover_color=_TEXT, progress_color=_ACCENT, fg_color=_FILL,
            command=self._set,
        )
        self.slider.pack(side="left", fill="x", expand=True)

        self.entry.bind("<KeyRelease>", self._typed)
        for event in ("<Return>", "<FocusOut>"):
            self.entry.bind(event, self._finish)
        var.trace_add("write", self.refresh)
        self.refresh()

    def refresh(self, *_) -> None:
        """Show what is in the variable."""
        auto  = self._default is not None and self._var.get() == "auto"
        value = self._default() if auto else self._number(self._var.get())
        if self._default is not None:
            self._auto.configure(border_color=_ACCENT if auto else _OUTLINE,
                                 text_color=_ACCENT if auto else _DIM)
        if value is None:
            return
        self.slider.set(min(value, self._top))
        if not self._typing:
            self.entry.delete(0, "end")
            self.entry.insert(0, f"{value:.{self._decimals}f}")

    def _number(self, text: str) -> float | None:
        try:
            value = float(text.replace(",", "."))
        except ValueError:
            return None
        return value if math.isfinite(value) else None

    def _set(self, value: float) -> None:
        text = f"{min(max(value, 0), self._top):.{self._decimals}f}"
        if text != self._var.get():
            self._var.set(text)

    def _typed(self, _event: object = None) -> None:
        """Use the number at once: a click on another button does not leave the field."""
        value = self._number(self.entry.get())
        if value is not None and 0 <= value <= self._top:
            self._typing = True
            # The number of "auto" is only shown; walking through it must not fix it.
            if not (self._var.get() == "auto" and value == self._default()):
                self._set(value)
            self._typing = False

    def _finish(self, _event: object = None) -> None:
        self._typed()
        self.refresh()


def count_covers(number: int) -> str:
    return f"{number} cover{'' if number == 1 else 's'}"


def browse_folder(var: ctk.StringVar) -> None:
    current = var.get()
    initial = current if Path(current).is_dir() else str(Path.home())
    chosen  = filedialog.askdirectory(initialdir=initial)
    if chosen:
        var.set(chosen)


def open_folder(widget: tk.Misc, path: Path | None) -> None:
    """Show *path* in the file manager of the system."""
    if path is None or not path.is_dir():
        messagebox.showinfo("Info", f"Directory not found:\n{path}" if path else "Select a file or a folder first.")
        return
    path = path.resolve()

    def work() -> None:
        system = platform.system()
        if system == "Windows":
            os.startfile(str(path))                        # type: ignore[attr-defined]
        else:
            subprocess.run(["open" if system == "Darwin" else "xdg-open", str(path)], check=True,
                           env=system_environment(), stdin=subprocess.DEVNULL)

    def done(error: object) -> None:
        if error:
            messagebox.showerror("Error", f"Cannot open the folder:\n{path}\n\n{error}")

    in_background(widget, work, done, daemon=True)   # it can wait until the folder is closed


def path_row(parent: tk.Misc, label: str, var: ctk.StringVar,
             browse: Callable[[ctk.StringVar], None], width: int = 66,
             save: Callable[[], None] | None = None) -> ctk.CTkFrame:
    """
    A path: its name, the text, a button to choose it and one to open its folder.

    With *save*, the path is a file of the user: the folder opens a file, and the diskette saves it.
    """
    def show() -> None:
        text = var.get().strip()
        path = Path(text) if text else None
        open_folder(line, path if path is None or browse is browse_folder else path.parent)

    line = row(parent)
    ctk.CTkLabel(line, text=label, font=F(12), text_color=_DIM, width=width, anchor="w").pack(side="left")
    choose = lambda: browse(var)
    second, first = ((("", save, disk_icon()), ("", choose, folder_icon())) if save else
                     (("", show, folder_icon()), ("…", choose, None)))
    for (text, command, icon), gap in ((second, 4), (first, 6)):
        button(line, text, command, width=28, height=26, image=icon).pack(side="right", padx=(gap, 0))
    entry = ctk.CTkEntry(line, textvariable=var, height=26, fg_color=_BG, border_color=_OUTLINE,
                         border_width=1, text_color=_TEXT, font=F(12))
    entry.pack(side="left", fill="x", expand=True)
    # The end of a long path says more than its beginning.
    entry.bind("<Configure>", lambda _e: entry.xview_moveto(1), add="+")
    entry.bind("<FocusOut>",  lambda _e: entry.xview_moveto(1), add="+")
    return line


def show_file(label: ctk.CTkLabel, path: Path | None, width: int, height: int, faded: bool = False) -> None:
    """Show an image file on *label*; "none" without a file, "?" when it cannot be read."""
    picture = None
    if path is not None:
        try:
            with Image.open(path, formats=("PNG", "JPEG", "WEBP", "BMP", "TIFF")) as img:
                img = img.convert("RGBA")
                if faded:
                    img.putalpha(img.getchannel("A").point(lambda a: a // 3))
                picture = fitted(img, width, height)
        except Exception as exc:
            log.warning("Cannot show %s: %s", path, exc)
    label.configure(image=picture or "", text="" if picture else "?" if path else "none")


class CoverList(ctk.CTkFrame):
    """
    The covers of a folder, with search, filters and a note beside each name.

    A ``ttk.Treeview`` draws only the visible lines, so thousands of covers are no problem.
    """

    _FILTERS = ("All", "No marquee", "Small", "Failed")
    _RESULTS = {"ok": "✓", "skip": "skipped", "dry": "dry run", "error": "failed"}

    def __init__(self, parent: tk.Misc, on_select: Callable[[Path], None]) -> None:
        super().__init__(parent, fg_color="transparent")
        self._on_select = on_select
        self.marquees: dict[Path, Path | None] = {}   # every cover and its marquee
        self.problems: dict[Path, str]         = {}   # what the check found, in one word
        self.results:  dict[Path, str]         = {}   # status in the last batch
        self.selected: Path | None             = None
        self._subfolder = ""   # all covers are in it: the names do not repeat it
        self._filter = "All"
        self._labels: list[str] = []

        self._search = ctk.StringVar()
        entry = ctk.CTkEntry(self, height=28, placeholder_text="Search…", fg_color=_BG,
                             border_color=_OUTLINE, border_width=1, text_color=_TEXT, font=F(12))
        entry.pack(fill="x", pady=(0, 4))
        entry.bind("<KeyRelease>", lambda _e: self._search.set(entry.get()))
        self._search.trace_add("write", lambda *_: self._fill())

        self._chips = Segments(self, 11, height=24, command=self._choose_filter)
        self._chips.pack(anchor="w", pady=(0, 4))

        # The native themes of Windows and macOS ignore the colours.
        style = ttk.Style(self)
        style.theme_use("default")
        style.layout("Covers.Treeview", [("Treeview.treearea", {"sticky": "nswe"})])
        style.map("Covers.Treeview", background=[("selected", _SELECTED)])
        self._style = style
        self._font  = tkfont.Font(self, family=F(12).cget("family"))
        self._size  = 0

        self.tree = ttk.Treeview(self, style="Covers.Treeview", show="", selectmode="browse",
                                 columns=("name", "note"))
        self.tree.column("name", stretch=True, width=60, minwidth=60)
        self.tree.column("note", stretch=False, anchor="e")
        self.tree.tag_configure("error", foreground=_ERROR)
        self.tree.tag_configure("warn",  foreground=_WARN)
        bar = ctk.CTkScrollbar(self, command=self.tree.yview, width=14,
                               button_color=_OUTLINE, button_hover_color=_DIM)
        self.tree.configure(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y")
        self.tree.pack(side="left", fill="both", expand=True)
        self.tree.bind("<<TreeviewSelect>>", self._picked)
        self.tree.bind("<Configure>", self.fit_text)
        on_scale(self.fit_text)
        self._fill()

    def fit_text(self, _event: object = None) -> None:
        """Follow the text size (A- / A+) and the display scaling; ttk does neither."""
        scale = ctk.ScalingTracker.get_widget_scaling(self)
        size  = round(12 * get_scale() * scale)
        if size == self._size:
            return
        self._size = size
        self._font.configure(size=-size)
        self._style.configure(
            "Covers.Treeview", font=self._font, background=_PANEL, fieldbackground=_PANEL,
            foreground=_TEXT, borderwidth=0, rowheight=self._font.metrics("linespace") + round(6 * scale))
        note = self._font.measure("small, marquee") + 8
        self.tree.column("note", width=note)
        self.tree.column("name", width=max(60, self.tree.winfo_width() - note))

    def set_covers(self, marquees: dict[Path, Path | None], subfolder: str = "") -> None:
        """Show another folder.  Notes about covers that are gone are dropped."""
        self.marquees = marquees
        self._subfolder = subfolder
        self.problems = {c: p for c, p in self.problems.items() if c in marquees}
        self.results  = {c: r for c, r in self.results.items() if c in marquees}
        if self.selected not in marquees:
            self.selected = next(iter(marquees), None)
        self._fill()

    def set_problems(self, problems: dict[Path, str]) -> None:
        self.problems = problems
        self._fill()

    def clear_results(self) -> None:
        self.results = {}
        self._fill()

    def set_result(self, cover: Path, status: str) -> None:
        before = self.results.get(cover)
        self.results[cover] = status
        if self.tree.exists(iid := cover.as_posix()):
            self.tree.item(iid, values=self._texts(cover), tags=self._tag(cover))
        if "error" in (status, before):
            shown = self._filter
            self._show_filters()
            if self._filter != shown:   # no cover is left in it: back to all of them
                self._fill()

    def _matches(self, cover: Path, which: str) -> bool:
        return {
            "All":        True,
            "No marquee": self.marquees[cover] is None,
            "Small":      self.problems.get(cover) == "small",
            "Failed":     self.results.get(cover) == "error",
        }[which]

    def _show_filters(self) -> None:
        counts = {f: sum(self._matches(c, f) for c in self.marquees) for f in self._FILTERS}
        if not counts[self._filter]:
            self._filter = "All"
        labels = {f: f"{f} {n}" for f, n in counts.items() if n or f == "All"}
        if list(labels.values()) != self._labels:
            self._labels = list(labels.values())
            self._chips.configure(values=self._labels)
        self._chips.set(labels[self._filter])

    def _choose_filter(self, label: str) -> None:
        self._filter = label.rsplit(" ", 1)[0]
        self._fill()

    def _texts(self, cover: Path) -> tuple[str, str]:
        note = self._RESULTS.get(self.results.get(cover, ""))
        if note is None:
            found = [self.problems.get(cover), "marquee" if self.marquees[cover] else None]
            note  = ", ".join(filter(None, found))
        return self.name_of(cover), note

    def name_of(self, cover: Path) -> str:
        name = cover.with_suffix("").as_posix()
        return name.removeprefix(f"{self._subfolder}/") if self._subfolder else name

    def _tag(self, cover: Path) -> str:
        if status := self.results.get(cover):
            return "error" if status == "error" else ""
        return "warn" if cover in self.problems else ""

    def _fill(self) -> None:
        self._show_filters()
        wanted = self._search.get().strip().lower()
        self.tree.delete(*self.tree.get_children())
        for cover in self.marquees:
            if wanted in self.name_of(cover).lower() and self._matches(cover, self._filter):
                self.tree.insert("", "end", iid=cover.as_posix(),
                                 values=self._texts(cover), tags=self._tag(cover))
        if self.selected and self.tree.exists(iid := self.selected.as_posix()):
            self.tree.selection_set(iid)
            self.tree.see(iid)

    def _picked(self, _event: object) -> None:
        chosen = self.tree.selection()
        if chosen and Path(chosen[0]) != self.selected:
            self.selected = Path(chosen[0])
            self._on_select(self.selected)


class PreviewPane(ctk.CTkFrame):
    """A picture as large as the space allows, over a background that the user can change."""

    BACKGROUNDS = ("#c9ced6", "#ffffff", "#000000")

    def __init__(self, parent: tk.Misc, margin: int = 8, on_render: Callable[[], None] | None = None) -> None:
        """*margin* is the space above and below the picture.  *on_render*: for the button "Render this cover"."""
        super().__init__(parent, fg_color=self.BACKGROUNDS[0], corner_radius=10)
        self.image: Image.Image | None = None
        self._title = ""
        self._photo: ImageTk.PhotoImage | None = None
        self._timer: str | None = None

        self._view = tk.Canvas(self, highlightthickness=0, borderwidth=0)
        self._view.pack(fill="both", expand=True, padx=8, pady=margin)
        self._view.bind("<Configure>", self._resized)
        self._view.bind("<Button-1>", self.enlarge)

        self._name_lbl = ctk.CTkLabel(self, text="", font=F(12), fg_color=_PANEL, bg_color="transparent",
                                  text_color=_TEXT, corner_radius=6, height=26)
        self._message = ctk.CTkLabel(self, text="", font=F(13), text_color=_TEXT, fg_color=_PANEL,
                                     corner_radius=8, wraplength=420)
        tools = self._tools = ctk.CTkFrame(self, fg_color=_PANEL, corner_radius=6)
        tools.place(relx=1, x=-12, y=12, anchor="ne")
        ctk.CTkLabel(tools, text="Background", font=F(11), text_color=_DIM, height=26).pack(side="left", padx=(8, 4))
        self._swatches = {}
        for color in self.BACKGROUNDS:
            self._swatches[color] = ctk.CTkButton(
                tools, text="", width=18, height=18, corner_radius=4, border_width=2,
                fg_color=color, hover_color=color, command=lambda c=color: self.set_background(c))
            self._swatches[color].pack(side="left", padx=(0, 6))
        self._corner = ctk.CTkFrame(self, fg_color=_PANEL, corner_radius=6)
        self.btn_render = button(self._corner, "Render this cover", on_render)
        if on_render:
            self.btn_render.pack(side="left", padx=(4, 0), pady=4)
        button(self._corner, "Enlarge", self.enlarge).pack(side="left", padx=4, pady=4)
        self.set_background(self.BACKGROUNDS[0])

    @property
    def background(self) -> str:
        return self._background

    def set_background(self, color: str) -> None:
        self._background = color if color in self.BACKGROUNDS else self.BACKGROUNDS[0]
        self.configure(fg_color=self._background)
        self._view.configure(bg=self._background)
        for shade, swatch in self._swatches.items():
            swatch.configure(border_color=_ACCENT if shade == self._background else _DIM)

    def show(self, image: Image.Image, title: str) -> None:
        self.image, self._title = image, title
        self._message.place_forget()
        self._name_lbl.configure(text=title)
        self._corner.place(relx=1, rely=1, x=-12, y=-12, anchor="se")
        self._paint()

    def allow_render(self, allowed: bool) -> None:
        self.btn_render.configure(state="normal" if allowed else "disabled")

    def say(self, text: str, keep: bool = False) -> None:
        """Show a message, over the picture when *keep* is set and in its place otherwise."""
        if not keep:
            self.image = None
            self._view.delete("all")
            self._name_lbl.place_forget()
            self._corner.place_forget()
        self._message.configure(text=text)
        self._message.place(relx=.5, rely=1 if keep else .5, y=-14 if keep else 0,
                            anchor="s" if keep else "center")

    def _resized(self, _event: object) -> None:
        if self._timer:
            self.after_cancel(self._timer)
        self._timer = self.after(80, self._paint)

    def _paint(self) -> None:
        self._timer = None
        w, h = self._view.winfo_width(), self._view.winfo_height()
        if self.image is None or w < 10 or h < 10:
            return
        if self._name_lbl.winfo_reqwidth() + self._tools.winfo_reqwidth() + 32 > self.winfo_width():
            self._name_lbl.place_forget()   # no space for it
        else:
            self._name_lbl.place(x=12, y=12)
        img = self.image.copy()
        img.thumbnail((w, h), Image.LANCZOS)
        self._photo = ImageTk.PhotoImage(img)
        self._view.delete("all")
        self._view.create_image(w // 2, h // 2, image=self._photo)

    def enlarge(self, _event: object = None) -> None:
        """Open the picture in a window as large as the screen allows."""
        if self.image is None:
            return
        win = ctk.CTkToplevel(self)
        set_icon(win)
        win.title(self._title or "Preview")
        img = self.image.copy()
        img.thumbnail((int(win.winfo_screenwidth() * .85), int(win.winfo_screenheight() * .85)),
                      Image.LANCZOS)
        photo = ImageTk.PhotoImage(img)
        lbl = tk.Label(win, image=photo, bg=self._background, borderwidth=0)
        lbl.image = photo  # prevent GC
        lbl.pack(fill="both", expand=True)
        for event in ("<Button-1>", "<Escape>"):
            win.bind(event, lambda _e: win.destroy())
        win.after(200, win.focus_force)


def set_icon(window: tk.Tk | tk.Toplevel) -> None:
    """The icon of box3d on *window* and in the taskbar."""
    if sys.platform == "win32":   # has each size; CustomTkinter puts its own icon there if this call is missing
        window.iconbitmap(str(Path(__file__).with_name("icon.ico")))
    else:
        window.iconphoto(True, ImageTk.PhotoImage(file=Path(__file__).with_name("icon.png"), master=window))


def name_picture(size: int) -> ctk.CTkImage:
    """
    The cube and the name of the program, for letters of *size* pixels.

    A picture, because Tk can use a font file only after a copy to the folder of the user (ADR-027).
    Not in ``app.py``: PyInstaller starts that file from a different folder, where the icon is not.
    """
    sharp = 3   # for screens with a display scaling
    font  = ImageFont.truetype(str(DEFAULT_FONT), size * sharp)
    cube, gap = round(size * 1.2) * sharp, round(size * .4) * sharp
    first = font.getlength("BOX")
    image = Image.new("RGBA", (round(cube + gap + first + font.getlength("3D")) + sharp, cube))
    with Image.open(Path(__file__).with_name("icon.png")) as icon:
        image.paste(icon.convert("RGBA").resize((cube, cube), Image.Resampling.LANCZOS))
    paint = ImageDraw.Draw(image)
    top, bottom = font.getbbox("BOX3D")[1::2]
    y = (cube - top - bottom) / 2
    paint.text((cube + gap, y), "BOX", font=font, fill=_ACCENT)
    paint.text((cube + gap + first, y), "3D", font=font, fill=_ACCENT2)
    return ctk.CTkImage(image, size=(image.width / sharp, image.height / sharp))


class Question(ctk.CTkFrame):
    """A question over the window.  ``answer()`` waits for the click; ``None``: cancel."""

    def __init__(self, parent: tk.Misc, title: str, text: str) -> None:
        super().__init__(parent.winfo_toplevel(), fg_color=_PANEL2, border_color=_BORDER, border_width=1,
                         corner_radius=0)
        self._answer: object = None
        self.buttons: dict[str, ctk.CTkButton] = {}
        ctk.CTkLabel(self, text=title, font=F(15, "bold"), text_color=_TEXT,
                     wraplength=440).pack(anchor="w", padx=28, pady=(24, 4))
        ctk.CTkLabel(self, text=text, font=F(13), text_color=_DIM, justify="left",
                     wraplength=520).pack(anchor="w", padx=28)
        self._key("<Escape>", None)
        self.place(relx=.5, rely=.5, anchor="center")

    def _key(self, key: str, answer: bool | None) -> None:
        # CTkFrame.bind() takes only the events of its canvas; the keys go to the frame, which has the focus.
        tk.Misc.bind(self, key, lambda _e: self._close(answer))

    def _close(self, answer: bool | str | None) -> None:
        self._answer = answer
        self.destroy()

    def answer(self) -> Any:
        self.lift()
        self.update_idletasks()
        self.grab_set()
        self.focus_force()
        self.wait_window()
        return self._answer


class SaveQuestion(Question):
    """Save the changes?  ``True``: save.  ``False``: do not save."""

    def __init__(self, parent: tk.Misc, name: str) -> None:
        super().__init__(parent, f"Save the changes to “{name}”?", "You changed this profile and did not save it.")
        line = ctk.CTkFrame(self, fg_color="transparent")
        line.pack(anchor="e", padx=28, pady=(24, 22))
        for text, value in (("Don't save", False), ("Cancel", None), ("Save", True)):
            look = {"fg_color": _ACCENT, "text_color": _ON_ACCENT, "hover_color": _ACCENT_HOVER} if value else {}
            self.buttons[text] = button(line, text, lambda v=value: self._close(v), height=30, **look)
            self.buttons[text].pack(side="left", padx=(8, 0))
        self._key("<Return>", True)


class ReplaceQuestion(Question):
    """Write the pictures over files of the user?  ``True``: replace them."""

    def __init__(self, parent: tk.Misc, name: str, folder: Path) -> None:
        super().__init__(parent, f"Replace your {name}?",
                         f"The output folder has files of your {name}:\n{folder}\n\n"
                         "The new pictures have the same names as these files. You cannot get the files back.")
        line = ctk.CTkFrame(self, fg_color="transparent")
        line.pack(anchor="e", padx=28, pady=(24, 22))
        self.buttons["Replace"] = button(line, "Replace the files", lambda: self._close(True), height=30,
                                         text_color=_ERROR)
        self.buttons["Cancel"]  = button(line, "Cancel", lambda: self._close(None), height=30,
                                         fg_color=_ACCENT, text_color=_ON_ACCENT, hover_color=_ACCENT_HOVER)
        for choice in self.buttons.values():
            choice.pack(side="left", padx=(8, 0))
        self._key("<Return>", None)


def megabytes(size: int) -> str:
    return f"{size / 1e6:.1f} MB" if size < 1e8 else f"{size / 1e6:.0f} MB"


class ArchiveQuestion(Question):
    """Put the files of a subfolder in an archive and delete them?  ``True``: yes."""

    def __init__(self, parent: tk.Misc, plan: ArchivePlan, home: Path) -> None:
        """*home* is the data folder of box3d; the question names the folders outside it."""
        super().__init__(parent, f"Archive “{plan.subfolder}” and delete its files?",
                         "box3d puts these files in one ZIP file, reads it again to make sure that it is good, "
                         "and then deletes them. The other subfolders do not change.")
        table = ctk.CTkFrame(self, fg_color=_PANEL, corner_radius=8)
        table.pack(fill="x", padx=28, pady=(14, 0))
        table.grid_columnconfigure(1, weight=1)
        lines = [(title, ", ".join(names) or "none", number, size) for title, (names, number, size) in
                 (("Your files", plan.group("inputs")), ("Finished pictures", plan.group("output")))]
        for i, (title, names, number, size) in enumerate((*lines, ("Total", "", len(plan.files), plan.size))):
            for j, text in enumerate((title, names, f"{number} file{'' if number == 1 else 's'}", megabytes(size))):
                ctk.CTkLabel(table, text=text, font=F(12, "bold" if title == "Total" else "normal"),
                             text_color=_DIM if j and title != "Total" else _TEXT, anchor="e" if j > 1 else "w", height=22,
                             justify="left", wraplength=250 if j == 1 else 0,
                             ).grid(row=i, column=j, sticky="new", padx=(14, 8))
        notes = [(f"The new file goes to:  {plan.folder}", _TEXT)]
        if any(not file.linked and file.name.startswith("inputs/") for file in plan.files):
            notes.append(("Your covers and other files are deleted too. Only the ZIP file has them then.", _WARN))
        for text, folders, color in (
                ("These folders are outside the box3d folder. Their files are deleted too:", plan.outside(home), _WARN),
                ("These folders are behind a link. box3d copies their files, but does not delete them:", plan.kept, _TEXT)):
            if folders:
                more = [f"and {len(folders) - 4} more"] if len(folders) > 4 else []
                notes.append(("\n".join((text, *folders[:4], *more)), color))
        for i, (text, color) in enumerate(notes):
            ctk.CTkLabel(self, text=text, font=F(13), text_color=color, justify="left", wraplength=520,
                         ).pack(anchor="w", padx=28, pady=(4 if i else 14, 0))
        line = ctk.CTkFrame(self, fg_color="transparent")
        line.pack(anchor="e", padx=28, pady=(20, 22))
        self.buttons["Archive"] = button(line, "Archive and delete", lambda: self._close(True), height=30,
                                         text_color=_ERROR)
        self.buttons["Cancel"]  = button(line, "Cancel", lambda: self._close(None), height=30,
                                         fg_color=_ACCENT, text_color=_ON_ACCENT, hover_color=_ACCENT_HOVER)
        for choice in self.buttons.values():
            choice.pack(side="left", padx=(8, 0))
        self._key("<Return>", None)


class MenuQuestion(Question):
    """Add box3d to the menu of the desktop?"""

    def __init__(self, parent: tk.Misc) -> None:
        super().__init__(parent, "Add box3d to the application menu?",
                         "You can then start it from the menu, and the taskbar shows its icon.\n"
                         f"box3d writes one file and its icon for this:\n{entry_file()}")
        line = ctk.CTkFrame(self, fg_color="transparent")
        line.pack(anchor="e", padx=28, pady=(24, 22))
        for text, value in (("No", False), ("Add", True)):
            look = {"fg_color": _ACCENT, "text_color": _ON_ACCENT, "hover_color": _ACCENT_HOVER} if value else {}
            self.buttons[text] = button(line, text, lambda v=value: self._close(v), height=30, **look)
            self.buttons[text].pack(side="left", padx=(8, 0))
        self._key("<Return>", True)


class TypeQuestion(Question):
    """What is the new profile?  The answer is a key of ``KIND_TITLES``."""

    def __init__(self, parent: tk.Misc) -> None:
        super().__init__(parent, "What do you want to make?", "You cannot change the type later.")
        line = ctk.CTkFrame(self, fg_color="transparent")
        line.pack(padx=22, pady=(18, 0))
        for kind, pieces in (("box", "Cover and spine.\nThe logos are on the spine."),
                             ("cartridge", "Only a cover: the label.\nThe logos are on the label."),
                             ("disc", "Only a cover: the disc.\nThe logos are on the disc.")):
            self.buttons[kind] = ctk.CTkButton(
                line, text=f"{KIND_TITLES[kind]}\n\n{pieces}", image=fitted(_type_picture(kind), 120, 120), compound="top",
                width=210, height=230, corner_radius=8, fg_color=_PANEL, hover_color=_FILL, border_width=1,
                border_color=_OUTLINE, text_color=_TEXT, font=F(12), command=lambda k=kind: self._close(k))
            self.buttons[kind].pack(side="left", padx=6)
        self.buttons["Cancel"] = button(self, "Cancel", lambda: self._close(None), height=30)
        self.buttons["Cancel"].pack(anchor="e", padx=28, pady=(18, 22))


def _type_picture(kind: str) -> Image.Image:
    """The pieces of a type, in the colors of the drawing."""
    image = Image.new("RGBA", (480, 480))
    paint = ImageDraw.Draw(image)
    body, line = _DRAWN, {"outline": _TEXT, "width": 8}
    cover, spine, logo = (_DSN_COLORS[k] for k in ("cover", "spine", "slot"))
    if kind == "box":
        paint.polygon([(150, 30), (400, 80), (400, 400), (150, 450)], fill=cover, **line)
        paint.polygon([(80, 60), (150, 30), (150, 450), (80, 420)], fill=spine, **line)
        for y0, y1 in ((95, 145), (185, 295), (335, 385)):
            paint.rectangle((98, y0, 132, y1), fill=logo)
    elif kind == "cartridge":
        paint.rounded_rectangle((60, 70, 420, 410), 36, fill=body, **line)
        paint.rounded_rectangle((115, 105, 365, 315), 14, fill=cover)
        for box in ((135, 120, 205, 150), (170, 180, 310, 240), (275, 270, 345, 300)):
            paint.rectangle(box, fill=logo)
    else:
        paint.ellipse((50, 50, 430, 430), fill=cover, **line)
        for box in ((205, 80, 275, 110), (170, 130, 310, 175), (205, 370, 275, 400)):
            paint.rectangle(box, fill=logo)
        paint.ellipse((190, 190, 290, 290), fill=body, **line)
        paint.ellipse((222, 222, 258, 258), fill=_PANEL)
    return image


def folder_icon() -> ctk.CTkImage:
    image = Image.new("RGBA", (64, 64))
    ImageDraw.Draw(image).polygon([(6, 12), (25, 12), (32, 20), (58, 20), (58, 53), (6, 53)], outline=_TEXT, width=5)
    return ctk.CTkImage(image, size=(16, 16))


def disk_icon() -> ctk.CTkImage:
    image = Image.new("RGBA", (64, 64))
    draw  = ImageDraw.Draw(image)
    draw.polygon([(8, 8), (46, 8), (56, 18), (56, 56), (8, 56)], outline=_TEXT, width=5)
    draw.rectangle((20, 8, 41, 23), outline=_TEXT, width=5)
    draw.rectangle((18, 36, 46, 56), outline=_TEXT, width=5)
    return ctk.CTkImage(image, size=(16, 16))


def star_icon(full: bool) -> ctk.CTkImage:
    points = [(32 + r * math.sin(math.pi * n / 5), 34 - r * math.cos(math.pi * n / 5))
              for n in range(10) for r in [30 if n % 2 == 0 else 13]]
    image = Image.new("RGBA", (64, 64))
    ImageDraw.Draw(image).polygon(points, fill=_ACCENT if full else None, outline=_ACCENT if full else _TEXT, width=5)
    return ctk.CTkImage(image, size=(16, 16))


def fitted(image: Image.Image, width: int, height: int) -> ctk.CTkImage:
    """*image* centred in *width* × *height*, for a CustomTkinter widget."""
    # Twice the size keeps it sharp on screens scaled up to 200 %.
    return ctk.CTkImage(ImageOps.pad(image, (width * 2, height * 2), Image.LANCZOS), size=(width, height))
