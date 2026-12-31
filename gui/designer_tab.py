"""
gui/designer_tab.py — Box3D Designer Pro tab
=============================================
Visual editor for profiles.  Left: the profile, its template and its pieces.
Centre: the drawing beside the finished box.  Right: the numbers and the JSON.

Everything that can be edited is one *state* (``_state``).  Undo keeps a list of
states, "not saved" compares two of them, and both need nothing from the widgets.
"""
from __future__ import annotations

import copy
import io
import json
import logging
import tkinter as tk
from collections.abc import Callable
from functools import lru_cache
from pathlib import Path
from tkinter import colorchooser, filedialog, messagebox

import customtkinter as ctk
from PIL import Image, ImageOps

from cli.bootstrap import _PROFILES
from core.models import KIND_FOLDERS, CoverShape, Profile
from core.pipeline import (
    cut_template, profile_logo, render_thumbnail, save_profile, save_profile_logo, smooth_template, write_atomic,
)
from core.registry import ProfileError, parse_profile

from .config import load_config, save_config as _save_config_file
from .constants import (
    _ACCENT, _BG, _BORDER, _DIM, _DSN_COLORS, _FONT_MONO, _OK, _PANEL, _PANEL2, _TEXT, _WARN, KIND_TITLES,
)
from .designer_engine import SLOTS, DesignerEngine
from .fonts import F, get_scale, on_scale
from .jobs import in_background
from .widgets import Choice, PreviewPane, SaveQuestion, TypeQuestion, button, row, section, switch, switches

log = logging.getLogger(__name__)

_SAMPLE_COVER = Path(__file__).with_name("sample_cover.webp")
_SAMPLE_LOGO  = Path(__file__).with_name("sample_logo.webp")    # fills the logo spaces of the box
_IMAGE_TYPES  = [("Images", "*.png *.jpg *.jpeg *.webp *.bmp *.tiff"), ("All files", "*")]
_JSON_TYPES   = [("JSON files", "*.json"), ("All files", "*")]
_VIEWS        = ("Drawing", "Side by side", "Finished box")
_BOX_SIZE     = 1600   # pixels of the finished box; enough for "Enlarge"
_MAX_UNDO     = 100

# The fields of the form with the value for a new profile.
_NEW = {
    "name": "my_profile", "description": "", "spine_source": "left", "cover_fit": "stretch",
    "spine_source_frac": "0.2", "cover_aspect": "", "real_height": "", "spine_color": "", "plastic_color": "",
    "spine_darken": "180", "logo_alpha": "1.0", "cover_shape": "straight", "cover_radius": "5", "cover_hole": "12.5",
}
_NUMBERS = {
    "spine_source_frac": ("Spine fraction", float, .2), "cover_aspect": ("Cover aspect", float, None),
    "real_height": ("Real height", float, None),
    "spine_darken": ("Spine darken", int, 180), "logo_alpha": ("Logo opacity", float, .85),
    "cover_radius": ("Corner radius", float, 5), "cover_hole": ("Hole", float, 0),
}
_SHAPES = {"straight": "Straight", "rounded": "Rounded", "disc": "Disc", "image": "Image"}   # of the cover
_CORNERS = {"tl": "Top left", "tr": "Top right", "bl": "Bottom left", "br": "Bottom right"}


class DesignerTab:
    """Designer Pro tab — builds its UI inside the given *parent* frame."""

    def __init__(
        self,
        parent: ctk.CTkFrame,
        on_save:   Callable[[str], None] | None = None,
        on_use:    Callable[[str], None] | None = None,
        on_open:   Callable[[], None] | None = None,
        on_status: Callable[[str, str], None] | None = None,
        control_cover: Callable[[], Path | None] | None = None,
    ) -> None:
        """
        *on_save* and *on_use* receive the name of a profile just saved, or to use in Control.
        *on_open* shows the pictures of the profiles.  *control_cover* is the cover chosen there.
        """
        self._parent    = parent
        self._on_save   = on_save or (lambda name: None)
        self._on_use    = on_use or (lambda name: None)
        self._on_open   = on_open or (lambda: None)
        self._on_status = on_status or (lambda text, color: None)
        self._control_cover = control_cover or (lambda: None)

        self._form = {key: ctk.StringVar(value=value) for key, value in _NEW.items()}
        self._kind   = "box"                  # type of the profile: a key of KIND_FOLDERS
        self._author = ""                     # not shown; kept from an opened profile
        self._template: bytes | None = None   # contents of the image file
        self._mask:     bytes | None = None   # picture with the shape of the cover, for "image"
        self._folder:   Path | None  = None   # of the opened profile; its logos are there
        self._replaced  = ""                  # the profile that the user agreed to replace
        self._cover: Path | None = None       # for the finished box; None = the sample

        self._history: list[dict] = []
        self._position = 0
        self._saved: dict = {}

        self._asking   = False
        self._filling  = False                # fields being set by the program
        self._shown_once      = False
        self._commit_timer:  str | None = None
        self._preview_running = False
        self._preview_stale   = False
        self._drawn: tuple | None = None   # what the finished box on screen was made from

        parent.grid_columnconfigure(1, weight=1)
        parent.grid_rowconfigure(0, weight=1)
        self._build_left(parent)
        self._build_centre(parent)
        self._build_right(parent)
        on_scale(self._fit_columns)
        self._restore_config()
        self._start_history()

        for var in self._form.values():
            var.trace_add("write", self._touched)
        self._form["cover_shape"].trace_add("write", self._shape_chosen)
        top = parent.winfo_toplevel()
        for keys, action in (("<Control-z>", self.undo), ("<Control-y>", self.redo),
                             ("<Control-Z>", self.redo)):   # Z: with Shift
            top.bind(keys, lambda _e, a=action: a() if parent.winfo_ismapped() else None, add="+")

    # =========================================================================
    # Left panel
    # =========================================================================

    def _build_left(self, parent: ctk.CTkFrame) -> None:
        left = self._left = self._panel(parent, 0)

        card = section(left, "Profile")
        self._pair(card, ("Open…", self._open), ("New", self._new))
        line = row(card)
        self._label(line, "Type", 72).pack(side="left")
        self._type_lbl = ctk.CTkLabel(line, text="", font=F(12, "bold"), text_color=_TEXT)
        self._type_lbl.pack(side="left")
        for key, label in (("name", "Name"), ("description", "Description")):
            line = row(card)
            self._label(line, label, 72).pack(side="left")
            self._entry(line, self._form[key], 80).pack(side="left", fill="x", expand=True)
        save, _ = self._pair(card, ("Save", self._save), ("Use in Control", self._use_in_control))
        save.configure(border_color=_ACCENT, text_color=_ACCENT)
        self._pair(card, ("Import JSON…", self._import_profile), ("Export JSON…", self._export_profile))

        card = section(left, "Template")
        self._template_lbl = ctk.CTkLabel(card, text="", font=F(12), text_color=_DIM, height=20)
        self._template_lbl.pack(anchor="w", padx=12, pady=(6, 0))
        self._pair(card, ("Load image…", self._load_template), ("Fix alpha", self._fix_alpha))
        self._btn_cut = button(row(card), "", self._cut_out, height=26, text_color_disabled="#4a5268")
        self._btn_cut.pack(fill="x")

        card = section(left, "Objects")
        self._btn_remove = button(card.header, "Remove selected", lambda: self._engine.remove_selected(),
                                  height=24)
        self._btn_remove.pack(side="right")
        self._items: dict[str, ctk.CTkButton] = {}
        self._lines: dict[str, ctk.CTkFrame] = {}
        ctk.CTkFrame(card, height=6, fg_color="transparent").pack()   # the order of the lines can change
        for name in ("cover", "spine", *SLOTS):
            is_slot = name in SLOTS
            line = self._lines[name] = ctk.CTkFrame(card, fg_color="transparent")
            line.pack(fill="x", padx=(28 if is_slot else 8, 8))
            ctk.CTkFrame(line, width=11, height=11, corner_radius=3,
                         fg_color=_DSN_COLORS["slot" if is_slot else name]).pack(side="left", padx=(6, 2))
            self._items[name] = ctk.CTkButton(
                line, text=f"{name.capitalize()} logo" if is_slot else name.capitalize(), anchor="w",
                height=25, corner_radius=5, hover_color=_BORDER, text_color=_TEXT,
                text_color_disabled="#4a5268", font=F(12), command=lambda n=name: self._select(n))
            self._items[name].pack(side="left", fill="x", expand=True)
        self._btn_add = dict(zip(("cover", "spine"), self._pair(
            card, ("+ Cover", lambda: self._engine.add_object("cover")),
            ("+ Spine", lambda: self._engine.add_object("spine")))))

        card = section(left, "Grid and background")
        self._grid_var, self._snap_var = ctk.BooleanVar(value=True), ctk.BooleanVar(value=False)
        self._grid_size_var = ctk.StringVar(value="10")
        switches(card, ("Show grid", self._grid_var), ("Snap", self._snap_var))
        line = row(card)
        self._label(line, "Grid size", 72).pack(side="left")
        self._entry(line, self._grid_size_var, 48, center=True).pack(side="left")
        for var in (self._grid_var, self._snap_var, self._grid_size_var):
            var.trace_add("write", self._apply_grid)
        line = row(card)
        self._label(line, "Background", 72).pack(side="left")
        button(line, "Pick…", self._pick_background, height=24).pack(side="right")
        self._swatch = ctk.CTkFrame(line, width=26, height=22, corner_radius=5, border_width=1,
                                    border_color=_DIM)
        self._swatch.pack(side="right", padx=8)

    # =========================================================================
    # Centre — tools, drawing and finished box
    # =========================================================================

    def _build_centre(self, parent: ctk.CTkFrame) -> None:
        mid = ctk.CTkFrame(parent, fg_color=_BG, corner_radius=0)
        mid.grid(row=0, column=1, sticky="nsew", padx=12, pady=12)
        mid.grid_columnconfigure(0, weight=1)
        mid.grid_rowconfigure(1, weight=1)

        bar = self._bar = ctk.CTkFrame(mid, fg_color=_PANEL, corner_radius=10)
        bar.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        bar.grid_columnconfigure(1, weight=1)
        steps = self._steps = ctk.CTkFrame(bar, fg_color="transparent")
        self._btn_undo = button(steps, "↶ Undo", self.undo, text_color_disabled="#4a5268")
        self._btn_undo.pack(side="left", padx=(0, 6))
        self._btn_redo = button(steps, "↷ Redo", self.redo, text_color_disabled="#4a5268")
        self._btn_redo.pack(side="left")
        self._view_var = ctk.StringVar(value=_VIEWS[1])
        self._views = ctk.CTkSegmentedButton(
            bar, values=list(_VIEWS), variable=self._view_var, command=self._show_view, height=28,
            font=F(12), fg_color=_BG, unselected_color=_BG, unselected_hover_color=_BORDER,
            selected_color="#0d5563", selected_hover_color="#0d5563", text_color=_TEXT)
        self._zooms = ctk.CTkFrame(bar, fg_color="transparent")
        for text, zoom in (("Fit", None), ("50%", .5), ("100%", 1), ("200%", 2)):
            button(self._zooms, text, lambda z=zoom: self._zoom(z)).pack(side="left", padx=(6, 0))
        self._stacked = False   # the two panes, one above the other

        panes = self._panes = ctk.CTkFrame(mid, fg_color="transparent")
        panes.grid(row=1, column=0, sticky="nsew")
        self._drawing = ctk.CTkFrame(panes, corner_radius=10)
        self._canvas  = tk.Canvas(self._drawing, highlightthickness=0, bd=0, cursor="crosshair",
                                  width=200, height=200)
        self._canvas.pack(fill="both", expand=True, padx=6, pady=6)
        self._engine = DesignerEngine(self._canvas, on_change_cb=self._moved, on_select_cb=self._selected,
                                       on_zoom_cb=lambda: self._zoom_lbl.configure(
                                           text=f"Drawing · {self._engine.zoom:.0%}"))
        self._zoom_lbl = ctk.CTkLabel(self._drawing, text="", font=F(12), fg_color=_PANEL, text_color=_TEXT,
                                      corner_radius=6, height=26)
        self._zoom_lbl.place(relx=1, rely=1, x=-12, y=-12, anchor="se")

        self._box = PreviewPane(panes, margin=44)   # the box is not behind the labels
        self._btn_cover = button(self._box, "", self._cover_menu, fg_color=_PANEL, border_width=0)
        self._btn_cover.place(x=12, rely=1, y=-12, anchor="sw")
        self._name_cover()

        self._help = ctk.CTkLabel(
            mid, fg_color=_PANEL, corner_radius=10, text_color=_DIM, font=F(11), height=28,
            text="Drag or click a corner or the whole piece   ·   Arrows 1 px, Shift 10 px   ·   Wheel zooms   ·   "
                 "Space + drag moves the view   ·   Delete removes   ·   Ctrl+Z / Ctrl+Y",
        )
        self._help.grid(row=2, column=0, sticky="ew", pady=(10, 0))
        bar.bind("<Configure>", self._fit_centre)

    def _fit_centre(self, _event: object = None) -> None:
        """Use more lines when the window is narrow or the text large."""
        width = self._bar.winfo_width()
        self._help.configure(wraplength=width - 30)
        steps, views, zooms = (w.winfo_reqwidth() + 20 for w in (self._steps, self._views, self._zooms))
        if width >= steps + views + zooms:
            places = ((0, 0, 1), (0, 1, 1), (0, 2, 1))
        elif width >= steps + zooms:
            places = ((0, 0, 1), (1, 0, 3), (0, 2, 1))
        else:
            places = ((0, 0, 3), (1, 0, 3), (2, 0, 3))
        for item, (line, column, span) in zip((self._steps, self._views, self._zooms), places):
            item.grid(row=line, column=column, columnspan=span, padx=10, pady=5)
        stacked = width < 440
        if stacked != self._stacked:
            self._stacked = stacked
            (self._help.grid_remove if stacked else self._help.grid)()   # the panes need the space
            self._show_view()

    def _show_view(self, _name: str = "") -> None:
        view = self._view_var.get()
        both  = view == _VIEWS[1]
        shown = [p for p, hidden_in in ((self._drawing, _VIEWS[2]), (self._box, _VIEWS[0])) if view != hidden_in]
        for i, pane in enumerate((self._drawing, self._box)):
            pane.grid_forget()
            for configure, used in ((self._panes.grid_columnconfigure, both and not self._stacked),
                                    (self._panes.grid_rowconfigure, both and self._stacked)):
                configure(i, weight=int(used or i == 0), uniform="pane" if used else "")
        for i, pane in enumerate(shown):
            gap = 12 if i else 0
            if self._stacked:
                pane.grid(row=i, column=0, sticky="nsew", pady=(gap, 0))
            else:
                pane.grid(row=0, column=i, sticky="nsew", padx=(gap, 0))
        self._start_preview()

    def _zoom(self, zoom: float | None) -> None:
        if zoom is None:
            self._engine.fit_to_screen()
        else:
            self._engine.set_zoom(zoom, self._canvas.winfo_width() / 2, self._canvas.winfo_height() / 2)

    # =========================================================================
    # Right panel
    # =========================================================================

    def _build_right(self, parent: ctk.CTkFrame) -> None:
        right = self._right = self._panel(parent, 2)
        self._parts = {name: ctk.CTkFrame(right, fg_color="transparent")
                       for name in ("selected", "corners", "shape", "logos", "render", "json")}

        card = section(self._parts["selected"], "Selected")
        self._selected_lbl = card.title
        self._hint = ctk.CTkLabel(card, justify="left", wraplength=280, font=F(11), text_color=_DIM, height=18)
        self._numbers = ctk.CTkFrame(card, fg_color="transparent")
        self._numbers.grid_columnconfigure((1, 3), weight=1)
        self._prop_vars: dict[str, ctk.StringVar] = {}
        for i, key in enumerate(("x", "y", "w", "h")):
            var = self._prop_vars[key] = ctk.StringVar()
            line, column = divmod(i, 2)
            self._label(self._numbers, key.upper(), 16).grid(row=line, column=2 * column, padx=(10, 2))
            self._entry(self._numbers, var).grid(row=line, column=2 * column + 1, sticky="ew", padx=(0, 10), pady=3)
            var.trace_add("write", lambda *_, k=key: self._property_typed(k))

        card = section(self._parts["corners"], "Corners")
        card.grid_columnconfigure((0, 1), weight=1)
        self._quad_vars: dict[str, dict[str, ctk.StringVar]] = {}
        self._corner_entries: dict[str, list[ctk.CTkEntry]]  = {}
        for i, (corner, text) in enumerate(_CORNERS.items()):
            cell = ctk.CTkFrame(card, fg_color="transparent")
            cell.grid(row=i // 2, column=i % 2, sticky="ew", padx=10, pady=(3, 5))
            cell.grid_columnconfigure((0, 1), weight=1)
            ctk.CTkLabel(cell, text=text, font=F(11), text_color=_DIM, height=16).grid(
                row=0, column=0, columnspan=2, sticky="w")
            self._quad_vars[corner], self._corner_entries[corner] = {}, []
            for axis in ("x", "y"):
                var   = self._quad_vars[corner][axis] = ctk.StringVar()
                entry = self._entry(cell, var)
                entry.grid(row=1, column="xy".index(axis), sticky="ew", padx=(0, 3) if axis == "x" else (3, 0))
                self._corner_entries[corner].append(entry)
                var.trace_add("write", lambda *_, c=corner, a=axis: self._corner_typed(c, a))

        self._group_var = ctk.BooleanVar(value=True)
        self._group_switch = switch(card, "Group the cover and the spine", self._group_var)
        self._group_var.trace_add(
            "write", lambda *_: setattr(self._engine, "grouped", self._group_var.get()))

        card = section(self._parts["shape"], "Shape of the cover")
        self._shape_choice = Choice(card, self._form["cover_shape"], _SHAPES)
        self._shape_choice.pack(fill="x", padx=10, pady=(8, 4))
        self._shape_lines = {}   # only the one of the chosen shape shows
        for shape, key, text, after in (("rounded", "cover_radius", "Radius", "% of the width"),
                                        ("disc",    "cover_hole",   "Hole",   "% of the disc")):
            line = self._shape_lines[shape] = row(card)
            self._label(line, text, 52).pack(side="left")
            self._entry(line, self._form[key], 60, center=True).pack(side="left")
            self._label(line, after, 100).pack(side="left", padx=8)
        line = self._shape_lines["image"] = row(card)
        self._label(line, "White: the cover shows", 150).pack(side="left")
        button(line, "Choose…", self._choose_mask, height=24).pack(side="right")

        card = section(self._parts["logos"], "Logos on the spine")
        self._logos_title = card.title
        card.title.configure(text="")   # _show_face() fills it in
        table = ctk.CTkFrame(card, fg_color="transparent")
        table.pack(fill="x", padx=10, pady=(4, 0))
        table.grid_columnconfigure((1, 2, 3, 4, 5), weight=1)
        self._slot_vars: dict[str, dict[str, ctk.StringVar]] = {name: {} for name in SLOTS}
        self._slot_names:   dict[str, ctk.CTkLabel] = {}
        self._slot_entries: dict[str, list[ctk.CTkEntry]]    = {name: [] for name in SLOTS}
        for column, (key, text) in enumerate((("max_w", "Max W"), ("max_h", "Max H"), ("center_x", "X"),
                                              ("center_y", "Y"), ("rotate", "Rotate")), start=1):
            heading = ctk.CTkLabel(table, text=text, font=F(11), text_color=_DIM, height=16)
            heading.grid(row=0, column=column)
            if key == "center_x":
                self._x_column = [heading]
            for line, name in enumerate(SLOTS, start=1):
                var   = self._slot_vars[name][key] = ctk.StringVar()
                entry = self._entry(table, var, center=True)
                entry.grid(row=line, column=column, sticky="ew", padx=2, pady=2)
                self._slot_entries[name].append(entry)
                if key == "center_x":
                    self._x_column.append(entry)
                var.trace_add("write", lambda *_, n=name, k=key: self._slot_typed(n, k))
        for line, name in enumerate(SLOTS, start=1):
            self._slot_names[name] = self._label(table, name.capitalize(), 48)
            self._slot_names[name].grid(row=line, column=0)
        line = self._opacity_line = row(card)
        self._label(line, "Logo opacity (0–1)", 130).pack(side="left")
        self._entry(line, self._form["logo_alpha"], 60, center=True).pack(side="left")

        card = section(self._parts["render"], "Render settings")
        for key, text, choices in (
            ("spine_source",      "Spine source",         ("left", "right", "center")),
            ("cover_fit",         "Cover fit",            ("stretch", "fit", "crop")),
            ("spine_source_frac", "Spine fraction (0–1)", None),
            ("cover_aspect",      "Cover aspect (W ÷ H)", None),
            ("real_height",       "Real height (mm)",     None),
            ("spine_color",       "Spine color (#rrggbb)", None),
            ("plastic_color",     "Plastic (#rrggbb)",    None),
            ("spine_darken",      "Spine darken (0–255)", None),
        ):
            line = row(card)
            self._label(line, text, 148).pack(side="left")
            if choices:
                ctk.CTkComboBox(
                    line, variable=self._form[key], values=list(choices), state="readonly", height=26, width=90,
                    fg_color=_BG, button_color=_BORDER, border_color=_BORDER, border_width=1, text_color=_TEXT,
                    dropdown_fg_color=_PANEL2, font=F(12)).pack(side="left", fill="x", expand=True)
            else:
                entry = self._entry(line, self._form[key], 90)
                entry.pack(side="left", fill="x", expand=True)
                if key == "spine_color":
                    self._show_when_empty(entry, self._form[key], "from the cover")
                elif key == "plastic_color":
                    self._show_when_empty(entry, self._form[key], "as in the image")

        card = section(self._parts["json"], "JSON preview (always up to date)")
        self._json_box = ctk.CTkTextbox(card, height=230, fg_color=_BG, text_color=_DIM, wrap="none",
                                        font=F(11, family=_FONT_MONO), corner_radius=6, state="disabled")
        self._json_box.pack(fill="x", padx=6, pady=6)

    # =========================================================================
    # Building blocks
    # =========================================================================

    @staticmethod
    def _panel(parent: ctk.CTkFrame, column: int) -> ctk.CTkScrollableFrame:
        panel = ctk.CTkScrollableFrame(parent, fg_color=_PANEL, corner_radius=0,
                                       scrollbar_button_color=_BORDER, scrollbar_button_hover_color=_DIM)
        panel.grid(row=0, column=column, sticky="nsew")
        return panel

    def _fit_columns(self) -> None:
        """Wider side columns for larger text."""
        grow = 1 + max(0, get_scale() - 1) * .45
        self._left.configure(width=round(270 * grow))
        self._right.configure(width=round(310 * grow))

    @staticmethod
    def _label(parent: tk.Misc, text: str, width: int) -> ctk.CTkLabel:
        return ctk.CTkLabel(parent, text=text, font=F(12), text_color=_DIM, width=width, anchor="w")

    @staticmethod
    def _entry(parent: tk.Misc, var: ctk.StringVar, width: int = 40, center: bool = False) -> ctk.CTkEntry:
        return ctk.CTkEntry(parent, textvariable=var, width=width, height=26, fg_color=_BG,
                            border_color=_BORDER, border_width=1, text_color=_TEXT, font=F(12),
                            justify="center" if center else "left")

    @staticmethod
    def _show_when_empty(entry: ctk.CTkEntry, var: ctk.StringVar, text: str) -> None:
        """CustomTkinter shows no placeholder in an entry with a variable."""
        hint = ctk.CTkLabel(entry, text=text, font=F(12), text_color=_DIM, fg_color=_BG, height=18)
        hint.bind("<Button-1>", lambda _e: entry.focus_set())

        def update(*_) -> None:
            if var.get():
                hint.place_forget()
            else:
                hint.place(x=8, rely=.5, anchor="w")

        var.trace_add("write", update)
        update()

    @staticmethod
    def _pair(card: ctk.CTkFrame, *items: tuple[str, Callable[[], object]]) -> list[ctk.CTkButton]:
        """Two buttons side by side, equally wide."""
        line = row(card)
        line.grid_columnconfigure((0, 1), weight=1, uniform="pair")
        made = []
        for column, (text, command) in enumerate(items):
            made.append(button(line, text, command, height=26, text_color_disabled="#4a5268"))
            made[-1].grid(row=0, column=column, sticky="ew", padx=(0, 4) if column == 0 else (4, 0))
        return made

    # =========================================================================
    # State, undo and "not saved"
    # =========================================================================

    def _state(self) -> dict:
        """Everything that can be edited."""
        e = self._engine
        return {
            "objects": copy.deepcopy(e.objects), "slots": copy.deepcopy(e.slots),
            "size": (e.template_w, e.template_h), "template": self._template, "mask": self._mask,
            "form": {key: var.get() for key, var in self._form.items()},
        }

    def _apply(self, state: dict) -> None:
        e = self._engine
        self._filling = True
        try:
            for key, text in state["form"].items():
                self._form[key].set(text)
        finally:
            self._filling = False
        e.objects, e.slots = copy.deepcopy(state["objects"]), copy.deepcopy(state["slots"])
        resized = (e.template_w, e.template_h) != state["size"]
        e.template_w, e.template_h = state["size"]
        self._mask = state["mask"]
        if state["template"] is not self._template:
            self._template = state["template"]
            e.set_template(_picture(self._template))
        if resized:
            e.fit_to_screen()
        e.select(e.selected, e.corner)

    def _start_history(self) -> None:
        """What is on screen now is an opened or new profile: nothing to undo or to save."""
        self._saved    = self._state()
        self._history  = [self._saved]
        self._position = 0
        self._engine.fit_to_screen()
        self._show_state()

    def _touched(self, *_) -> None:
        """Something was edited: one step to undo, when the user pauses."""
        if self._filling:
            return
        if self._commit_timer:
            self._parent.after_cancel(self._commit_timer)
        self._commit_timer = self._parent.after(300, self._commit)

    def _commit(self) -> None:
        if self._commit_timer:
            self._parent.after_cancel(self._commit_timer)
            self._commit_timer = None
        if self._engine.dragging:
            self._touched()
            return
        state = self._state()
        if state != self._history[self._position]:
            self._history  = [*self._history[:self._position + 1], state][-_MAX_UNDO:]
            self._position = len(self._history) - 1
            self._show_state()

    def undo(self) -> None:
        self._commit()   # what was typed a moment ago
        self._go_to(self._position - 1)

    def redo(self) -> None:
        self._commit()
        self._go_to(self._position + 1)

    def _go_to(self, position: int) -> None:
        if 0 <= position < len(self._history) and not self._engine.dragging:
            self._position = position
            self._apply(self._history[position])
            self._show_state()

    @property
    def dirty(self) -> bool:
        """True when there is something to save."""
        self._commit()
        return self._history[self._position] != self._saved

    def _show_state(self) -> None:
        """Bring everything that follows the state up to date."""
        e = self._engine
        self._btn_undo.configure(state="normal" if self._position else "disabled")
        self._btn_redo.configure(state="normal" if self._position < len(self._history) - 1 else "disabled")
        if self._history[self._position] != self._saved:
            self._on_status("● NOT SAVED", _WARN)
        else:
            self._on_status("● SAVED" if self._folder else "● NEW PROFILE", _OK)
        self._template_lbl.configure(
            text=f"template.png  ·  {e.template_w} × {e.template_h} px" if self._template else "No image yet")
        self._show_objects()
        if (e.shape, e.aspect) != (look := self._shape()):
            e.shape, e.aspect = look
            e.redraw()
        try:
            text = json.dumps(self._data(), indent=2, ensure_ascii=False)
        except ValueError as exc:
            text = str(exc)
        view = self._json_box.yview()[0]
        self._json_box.configure(state="normal")
        self._json_box.delete("1.0", "end")
        self._json_box.insert("1.0", text)
        self._json_box.configure(state="disabled")
        self._json_box.yview_moveto(view)
        self._start_preview()

    # =========================================================================
    # Drawing ↔ fields
    # =========================================================================

    def _moved(self) -> None:
        self._fill_fields()
        self._touched()

    def _select(self, name: str) -> None:
        """Select a piece from the list; the arrow keys then move it."""
        self._engine.select(name)
        self._engine.canvas.focus_set()

    def _selected(self) -> None:
        self._fill_fields()
        self._show_objects()
        self._start_preview()   # it shows sample logos while their face is selected

    def _show_objects(self) -> None:
        """The list of pieces, and the sections on the right that suit the selected one."""
        e = self._engine
        for name, item in self._items.items():
            exists = name in e.slots or e.find(name) is not None
            item.configure(state="normal" if exists else "disabled",
                           fg_color="#0d3a44" if name == e.selected else "transparent")
        for name, add in self._btn_add.items():
            add.configure(state="disabled" if e.find(name) or (name == "spine" and not e.has_spine) else "normal")
        self._type_lbl.configure(text=KIND_TITLES[self._kind])
        self._btn_remove.configure(state="normal" if e.selected in ("cover", "spine") else "disabled")

        self._btn_cut.configure(state="normal" if self._template and e.find("cover") else "disabled",
                                text="Cut out the cover" + (" and the spine" if e.find("spine") else ""))
        self._show_shape()
        self._show_face(e.has_spine)
        piece = e.current
        self._numbers.pack_forget()
        self._hint.pack_forget()
        if piece:
            title = piece["type"].capitalize()
            slot  = e.selected in SLOTS
            part  = f"{e.selected.capitalize()} logo" if slot else f"{_CORNERS[e.corner]} corner" if e.corner else ""
            self._selected_lbl.configure(text=f"Selected: {title}" + (f" › {part}" if part else ""))
            self._hint.configure(text=(f"Values of the {piece['type']}. " if slot else "") + "W × H: flat, no perspective")
            self._numbers.pack(fill="x", pady=(5, 0))
        else:
            self._selected_lbl.configure(text="Selected: nothing")
            self._hint.configure(text="Click a piece in the drawing or in the list")
        self._hint.pack(anchor="w", padx=10, pady=(0, 4))
        for corner, entries in self._corner_entries.items():
            for entry in entries:
                entry.configure(border_color=_ACCENT if corner == e.corner else _BORDER)
        if e.find("cover") and e.find("spine"):
            self._group_switch.grid(row=2, column=0, columnspan=2, sticky="w", padx=10, pady=(4, 6))
        else:
            self._group_switch.grid_remove()
        for name, entries in self._slot_entries.items():
            self._slot_names[name].configure(text_color=_ACCENT if name == e.selected else _TEXT)
            for entry in entries:
                entry.configure(border_color=_ACCENT if name == e.selected else _BORDER)

        wanted = [n for n in self._parts
                  if (n != "corners" or piece) and (n != "shape" or (piece and piece["type"] == "cover"))
                  and (n != "logos" or (piece and piece is e.face))]
        if wanted != [n for n, part in self._parts.items() if part.winfo_manager()]:
            for part in self._parts.values():
                part.pack_forget()
            for name in wanted:
                self._parts[name].pack(fill="x", pady=(0, 10 if name == "json" else 0))

    def _show_shape(self) -> None:
        """The line below the shapes: the number, or the file, of the chosen one."""
        names = [name for key, name in _SHAPES.items() if key != "disc" or self._kind != "box"]
        if self._shape_choice.cget("values") != names:
            self._shape_choice.configure(values=names)
            self._shape_choice.grid_columnconfigure(3, weight=len(names) - 3)   # no empty place for "Disc"
            self._shape_choice.refresh()
        for shape, line in self._shape_lines.items():
            if shape != self._form["cover_shape"].get():
                line.pack_forget()
            elif not line.winfo_manager():
                line.pack(fill="x", padx=10, pady=4)

    def _shape(self) -> tuple[CoverShape | None, float | None]:
        """Shape and real proportions of the cover, for the drawing."""
        try:
            data = {key: float(self._form[key].get().replace(",", ".") or 0)
                    for key in ("cover_radius", "cover_hole", "cover_aspect")}
            kind = self._form["cover_shape"].get()
            if kind not in ("rounded", "disc"):
                return None, None
            return (CoverShape(kind, data["cover_radius"] / 100 if kind == "rounded" else 0,
                               data["cover_hole"] / 100 if kind == "disc" else 0),
                    data["cover_aspect"] or None)
        except ValueError:   # a number that is not complete yet
            return None, None

    def _shape_chosen(self, *_) -> None:
        """"Image" needs a file; without one, the shape does not change."""
        if self._filling:
            return
        if self._form["cover_shape"].get() == "image" and self._mask is None:
            self._set_shape(self._history[self._position]["form"]["cover_shape"])
            self._choose_mask()
        else:
            self._show_shape()

    def _set_shape(self, shape: str) -> None:
        self._filling = True
        try:
            self._form["cover_shape"].set(shape)
        finally:
            self._filling = False
        self._show_shape()

    def _choose_mask(self) -> None:
        if self._template is None:
            messagebox.showwarning("Shape of the cover", "Load a template image first.")
            return
        path = filedialog.askopenfilename(title="Shape of the cover: white where it shows", filetypes=_IMAGE_TYPES)
        if not path:
            return
        try:
            mask = Path(path).read_bytes()
            size, needed = _picture(mask).size, (self._engine.template_w, self._engine.template_h)
            if size != needed:
                raise ValueError("it is {} × {} px, and the template is {} × {} px".format(*size, *needed))
        except (OSError, ValueError) as exc:
            messagebox.showerror("Shape of the cover", f"Cannot use this image:\n{exc}")
            return
        self._mask = mask
        self._set_shape("image")
        self._commit()

    def _show_face(self, spine: bool) -> None:
        """The logos are on the spine; on a cartridge or a disc they are on the cover, and move sideways too."""
        title = f"Logos on the {'spine' if spine else 'disc' if self._kind == 'disc' else 'label'}"
        if self._logos_title.cget("text") == title:
            return
        self._logos_title.configure(text=title)
        self._lines["spine"].pack_configure(**{"after" if spine else "before": self._lines["cover"]})
        for part in self._x_column:
            part.grid_remove() if spine else part.grid()
        self._x_column[0].master.grid_columnconfigure(3, weight=0 if spine else 1)
        if spine:
            self._opacity_line.pack(fill="x", padx=10, pady=4)
        else:
            self._opacity_line.pack_forget()   # it is only for the spine

    def _fill_fields(self) -> None:
        """Copy the numbers of the drawing to the fields."""
        e, piece = self._engine, self._engine.current
        values: list[tuple[ctk.StringVar, float]] = []
        if piece:
            numbers = (piece["x"], piece["y"], *e.flat_size(piece))
            values += zip(self._prop_vars.values(), numbers)
            for corner, point in e.quad_of(piece).items():
                values += zip(self._quad_vars[corner].values(), point)
        for name, slot in e.slots.items():
            values += [(self._slot_vars[name][key], value) for key, value in slot.items()]
        self._filling = True
        try:
            for var, value in values:
                if var.get() != (text := str(round(value))):
                    var.set(text)
        finally:
            self._filling = False

    def _property_typed(self, key: str) -> None:
        piece = self._engine.current
        value = _number(self._prop_vars[key].get())
        if self._filling or piece is None or value is None or (key in "wh" and value < 1):
            return
        self._engine.set_property(piece, key, value)
        self._typed()

    def _corner_typed(self, corner: str, axis: str) -> None:
        piece = self._engine.current
        value = _number(self._quad_vars[corner][axis].get())
        if self._filling or piece is None or value is None:
            return
        self._engine.set_corner(piece, corner, axis, value)
        self._typed()

    def _slot_typed(self, name: str, key: str) -> None:
        value = _number(self._slot_vars[name][key].get())
        if self._filling or value is None or name not in self._engine.slots:
            return
        self._engine.slots[name][key] = round(value)
        self._engine.redraw()
        self._typed()

    def _typed(self) -> None:
        """Update the other fields, but leave alone the one where the user writes."""
        focus = self._parent.focus_get()
        text  = focus.get() if isinstance(focus, tk.Entry) else None
        self._fill_fields()
        if text is not None and focus.get() != text:
            self._filling = True
            focus.delete(0, "end")
            focus.insert(0, text)
            self._filling = False
        self._touched()

    # =========================================================================
    # Finished box
    # =========================================================================

    def shown(self) -> None:
        """The tab came to the front.  The first time, open the profile of the last session."""
        if not self._shown_once:
            self._shown_once = True
            last = Path(str(load_config().get("dsn_profile", "")))
            if last.name == "profile.json" and last.is_file() and not self.dirty and not self._folder:
                self.load_profile(last)
        self._name_cover()
        self._start_preview()

    def _start_preview(self) -> None:
        if not self._parent.winfo_ismapped() or self._view_var.get() == _VIEWS[0]:
            return   # drawn when it can be seen
        if self._preview_running:
            self._preview_stale = True
            return
        self._preview_stale = False
        try:
            data    = self._data()
            profile = self._parsed(data, self._folder or _PROFILES / "new")
            if self._template is None:
                raise ValueError("Load the template image to see the box")
            mask    = self._used_mask()
        except (ValueError, ProfileError) as exc:
            self._drawn = None
            self._box.say(str(exc).split("profile.json: ")[-1])
            return

        logos = {slot: path for slot in SLOTS if (path := profile_logo(profile, slot))}
        if self._engine.current and self._engine.current is self._engine.face:
            logos = dict.fromkeys(SLOTS, _SAMPLE_LOGO) | logos
        elif profile.geometry.cover_logo:
            logos = {"game": _SAMPLE_LOGO} | logos
        cover, template = self._cover or _SAMPLE_COVER, self._template
        files = [cover, *logos.values(), profile.light_path]
        wanted = (data, template, mask, logos, [path.stat().st_mtime_ns if path.exists() else 0 for path in files])
        if wanted == self._drawn:
            return   # for example only a different corner is selected

        def done(answer: object) -> None:
            self._preview_running = False
            if self._preview_stale:
                self._start_preview()
            elif isinstance(answer, Exception):
                self._drawn = None
                self._box.say(f"The box cannot be drawn: {answer}")
            else:
                self._drawn = wanted
                self._box.show(Image.frombytes("RGBA", *answer), "Finished box")

        self._preview_running = True
        in_background(self._parent, lambda: render_thumbnail(profile, cover, _BOX_SIZE, template, logos, mask), done)

    def _cover_menu(self) -> None:
        menu = tk.Menu(self._parent, tearoff=False, bg=_PANEL2, fg=_TEXT, activebackground="#0d5563",
                       activeforeground="#ffffff", font=F(12))
        menu.add_command(label="box3d sample", command=lambda: self._use_cover(None))
        if chosen := self._control_cover():
            menu.add_command(label=f"{chosen.stem} (chosen in Control)", command=lambda: self._use_cover(chosen))
        menu.add_command(label="Other file…", command=self._choose_cover)
        menu.tk_popup(self._btn_cover.winfo_rootx(), self._btn_cover.winfo_rooty())

    def _choose_cover(self) -> None:
        if path := filedialog.askopenfilename(title="Cover for the finished box", filetypes=_IMAGE_TYPES):
            self._use_cover(Path(path))

    def _use_cover(self, cover: Path | None) -> None:
        self._cover = cover
        self._name_cover()
        self._start_preview()

    def _name_cover(self) -> None:
        name = self._cover.stem if self._cover else "box3d sample"
        self._btn_cover.configure(text=f"Cover: {name if len(name) < 24 else name[:22] + '…'} ▾")

    # =========================================================================
    # Template
    # =========================================================================

    def _load_template(self) -> None:
        path = filedialog.askopenfilename(title="Template image", filetypes=_IMAGE_TYPES)
        if not path:
            return
        try:
            self._set_template(Path(path).read_bytes())
        except (OSError, ValueError) as exc:
            messagebox.showerror("Template", f"Cannot use this image:\n{exc}")

    def _set_template(self, data: bytes) -> None:
        image = _picture(data)
        self._template = data
        self._engine.template_w, self._engine.template_h = image.size
        self._engine.set_template(image)
        self._engine.fit_to_screen()
        self._commit()

    def _fix_alpha(self) -> None:
        """Smooth the edges of the transparent parts."""
        if self._template is None:
            messagebox.showwarning("Fix alpha", "Load a template image first.")
            return
        try:
            self._set_template(smooth_template(self._template))
        except Exception as exc:
            messagebox.showerror("Fix alpha", f"Cannot change this image:\n{exc}")

    def _cut_out(self) -> None:
        """Make holes in the template where the cover and the spine show, for example in a photo."""
        try:
            profile = self._parsed(self._data(), _PROFILES / "new")
            self._set_template(cut_template(self._template, profile, self._used_mask()))
        except Exception as exc:
            messagebox.showerror("Cut out", f"Cannot change this image:\n{str(exc).split('profile.json: ')[-1]}")

    def _used_mask(self) -> bytes | None:
        """
        The picture of the shape.  It stays in the memory while the user tries a different shape.

        Raises ``ValueError`` when it is for a template of a different size.
        """
        if self._form["cover_shape"].get() != "image" or self._mask is None:
            return None
        size, needed = _size_of(self._mask), (self._engine.template_w, self._engine.template_h)
        if size != needed:
            raise ValueError("The image with the shape of the cover is {} × {} px, and the template is {} × {} px. "
                             "Choose a different image or shape.".format(*size, *needed))
        return self._mask

    # =========================================================================
    # Profile: open, new, save, import, export
    # =========================================================================

    def _data(self) -> dict:
        """Contents of ``profile.json``.  Raises ``ValueError`` when something is missing."""
        extras: dict = {key: self._form[key].get().strip() for key in self._form}
        for key, (label, kind, default) in _NUMBERS.items():
            try:
                extras[key] = kind(extras[key].replace(",", ".")) if extras[key] else default
            except ValueError:
                raise ValueError(f"{label}: {extras[key]!r} is not a number") from None
        return self._engine.build_profile(extras.pop("name"), extras | {"author": self._author})

    def confirm_discard(self) -> bool:
        """Ask what to do with changes not saved.  ``False``: stay with them."""
        if self._asking:   # the window is being closed while the question is open
            return False
        if not self.dirty:
            return True
        self._asking = True
        try:
            answer = SaveQuestion(self._parent, self._form["name"].get()).answer()
        finally:
            self._asking = False
        return self._save() if answer else answer is not None

    def _open(self) -> None:
        if self.confirm_discard():
            self._on_open()

    def _new(self) -> None:
        if not self.confirm_discard():
            return
        kind = TypeQuestion(self._parent).answer()
        if kind is None:
            return
        self._kind, self._engine.has_spine = kind, kind == "box"
        self._author, self._folder, self._replaced = "", None, ""
        self._engine.selected = None
        self._apply({"objects": [], "slots": {}, "size": (703, 1000), "template": None, "mask": None,
                     "form": _NEW | ({"cover_shape": "disc"} if kind == "disc" else {})})
        self._start_history()

    def _import_profile(self) -> None:
        if not self.confirm_discard():
            return
        if path := filedialog.askopenfilename(title="Import profile JSON", filetypes=_JSON_TYPES):
            self.load_profile(Path(path))

    def load_profile(self, path: Path) -> None:
        """Open a ``profile.json`` with the template beside it."""
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            kind = parse_profile(data, path.parent, self._kind_of(path.parent, data)).kind   # a broken file must not replace what is open
            image    = path.with_name("template.png")
            template = image.read_bytes() if image.is_file() else None
            picture  = _picture(template)
            image    = path.with_name("cover_mask.png")
            shape    = data.get("cover_shape") or {}
            mask     = image.read_bytes() if image.is_file() and not shape else None
        except (OSError, ValueError, ProfileError) as exc:
            messagebox.showerror("Open profile", f"Cannot open this profile:\n{exc}")
            return
        e    = self._engine
        size = (data["template_size"]["width"], data["template_size"]["height"])
        if template is None and self._template and (e.template_w, e.template_h) == size:
            template, picture = self._template, e.template_img   # loaded before the JSON

        self._kind     = kind
        self._author   = data.get("author", "")
        self._folder   = path.parent if path.name == "profile.json" else None
        self._replaced = path.parent.name if path.parent.parent.parent == _PROFILES else ""
        self._template = template
        self._mask     = mask
        e.set_template(picture)
        e.import_profile(data)
        layout = data.get("spine_layout") or {}
        form   = {key: data.get(key) for key in _NEW} | {
            "name": data.get("name", path.parent.name), "logo_alpha": layout.get("logo_alpha", .85),
            "cover_shape": shape.get("kind", "image" if mask else "straight")}
        for key in ("radius", "hole"):
            if key in shape:
                form[f"cover_{key}"] = f"{shape[key] * 100:g}"
        self._filling = True
        try:
            for key, value in form.items():
                default = "" if key == "description" else _NEW[key]
                self._form[key].set(str(default if value is None else value))
        finally:
            self._filling = False
        self._start_history()

    def _parsed(self, data: dict, folder: Path) -> Profile:
        """The profile in *data*.  A new box does not have its spine yet."""
        return parse_profile(data, folder, None if self._kind == "box" else self._kind)

    @staticmethod
    def _kind_of(folder: Path, data: dict) -> str | None:
        """Nothing in *data* tells a disc from a cartridge, only the folder."""
        return "disc" if folder.parent.name == KIND_FOLDERS["disc"] and "spine" not in data else None

    def _save(self) -> bool:
        """Write the profile to ``profiles/``.  ``False`` when it was not saved."""
        self._commit()
        name = self._form["name"].get().strip()
        try:
            data, kind = self._data(), self._kind
            if kind == "box" and "spine" not in data:
                raise ValueError("A 3D box needs a spine. Click + Spine")
            self._parsed(data, _PROFILES / "new")   # checks the name before it is used as a path
            folder = _PROFILES / KIND_FOLDERS[kind] / name
            for other, place in KIND_FOLDERS.items():
                if other != kind and (_PROFILES / place / name).exists():
                    raise ValueError(f"The {other} “{name}” already has this name. A {kind} needs a different name.")
            if self._template is None and not (folder / "template.png").is_file():
                raise ValueError("Load the template image first")
            mask = self._used_mask()
        except (ValueError, ProfileError) as exc:
            messagebox.showerror("Cannot save the profile", str(exc).split("profile.json: ")[-1])
            return False
        if folder.exists() and name != self._replaced and not messagebox.askyesno(
                "Replace?", f"The profile “{name}” already exists.\nReplace it?"):
            return False
        try:
            save_profile(folder, data, self._template, mask)
            if self._folder and self._folder != folder:   # saved as another one: the logos go along
                source, target = self._parsed(data, self._folder), self._parsed(data, folder)
                for slot in SLOTS:
                    if logo := profile_logo(source, slot):
                        save_profile_logo(target, slot, logo)
                if source.light_path.exists():
                    light = target.light_path
                    write_atomic(light, source.light_path.read_bytes(), f".{light.name}.tmp")
        except Exception as exc:
            messagebox.showerror("Cannot save the profile", str(exc))
            return False
        self._folder, self._replaced = folder, name
        self._saved = self._history[self._position]
        self._show_state()
        self._on_save(name)
        return True

    def _use_in_control(self) -> None:
        """Save, when there is something to save, and choose the profile in the Control tab."""
        name  = self._form["name"].get().strip()
        ready = self._folder and self._folder.name == name and self._replaced == name and not self.dirty
        if ready or self._save():
            self._on_use(name)

    def _export_profile(self) -> None:
        try:
            data = self._data()
        except ValueError as exc:
            messagebox.showerror("Export", str(exc))
            return
        path = filedialog.asksaveasfilename(
            title="Export profile JSON", defaultextension=".json", filetypes=_JSON_TYPES,
            initialfile=f"{data['name']}.json")
        if not path:
            return
        try:
            Path(path).write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        except OSError as exc:
            messagebox.showerror("Export", f"Cannot write the file:\n{exc}")

    # =========================================================================
    # Grid, background and settings of the window
    # =========================================================================

    def _apply_grid(self, *_) -> None:
        self._engine.show_grid    = self._grid_var.get()
        self._engine.snap_to_grid = self._snap_var.get()
        if size := _number(self._grid_size_var.get()):
            self._engine.grid_size = max(1, int(size))
        self._engine.redraw()

    def _pick_background(self) -> None:
        if color := colorchooser.askcolor(color=self._canvas.cget("bg"), title="Background of the drawing")[1]:
            self._set_background(color)

    def _set_background(self, color: str) -> None:
        self._canvas.configure(bg=color)
        for frame in (self._drawing, self._swatch):
            frame.configure(fg_color=color)
        self._engine.redraw()

    def _restore_config(self) -> None:
        cfg = load_config()
        try:
            self._set_background(cfg.get("dsn_canvas_bg", _PANEL2))
        except tk.TclError:
            self._set_background(_PANEL2)
        self._box.set_background(cfg.get("dsn_box_bg", ""))
        self._grid_size_var.set(str(cfg.get("dsn_grid_size", "10")))
        self._grid_var.set(bool(cfg.get("dsn_show_grid", True)))
        self._snap_var.set(bool(cfg.get("dsn_snap_on", False)))
        if cfg.get("dsn_view") in _VIEWS:
            self._view_var.set(cfg["dsn_view"])
        self._show_view()

    def save_config(self) -> None:
        """Merge the settings of this tab into the shared config file."""
        cfg = {k: v for k, v in load_config().items() if not k.startswith("dsn_") or k == "dsn_profile"}
        cfg.update({
            "dsn_canvas_bg": self._canvas.cget("bg"), "dsn_box_bg": self._box.background,
            "dsn_show_grid": self._grid_var.get(), "dsn_snap_on": self._snap_var.get(),
            "dsn_grid_size": self._grid_size_var.get(), "dsn_view": self._view_var.get(),
        })
        if self._shown_once:   # otherwise keep the one of the last session
            cfg["dsn_profile"] = str(self._folder / "profile.json") if self._folder else ""
        _save_config_file(cfg)


def _number(text: str) -> float | None:
    try:
        value = float(text.replace(",", "."))
    except ValueError:
        return None
    return value if abs(value) < 1e6 else None   # nan and inf too


def _picture(data: bytes | None) -> Image.Image | None:
    """An image file, for the canvas.  Raises ``ValueError`` or ``OSError``."""
    if data is None:
        return None
    with Image.open(io.BytesIO(data), formats=("PNG", "JPEG", "WEBP", "BMP", "TIFF")) as img:
        if max(img.size) > 8192:
            raise ValueError("larger than 8192 px")
        return ImageOps.exif_transpose(img).convert("RGBA")   # as core.pipeline does: a photo can be rotated


@lru_cache(maxsize=2)
def _size_of(data: bytes) -> tuple[int, int]:
    return _picture(data).size
