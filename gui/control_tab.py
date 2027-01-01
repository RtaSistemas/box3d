"""
gui/control_tab.py — Box3D Control Center tab
===============================================
Left: what to make, folders and covers.  Centre: the box of the chosen cover, drawn
again whenever an option changes, and the batch below it.  Right: the options.

Boxes, cartridges and discs are separate: each type has a ``Form`` with its own profile,
options and output folder.  The window shows one of them, ``self._form``.
"""
from __future__ import annotations

import logging
import os
import queue
import sys
import threading
from collections.abc import Callable, Iterable
from dataclasses import replace
from pathlib import Path
from tkinter import filedialog, messagebox

import customtkinter as ctk
from PIL import Image

# ── Path bootstrap (works from installed package and `python -m`) ─────────────
_ROOT = Path(__file__).parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from cli.bootstrap import _DATA, _PROFILES          # noqa: E402
from cli.diagnostics import imagemagick_error, write_imagemagick_diagnostic  # noqa: E402
from cli.utils import auto_logo as _auto_logo        # noqa: E402
from core.models import (                            # noqa: E402
    WARP_KERNELS, ArchivePlan, ArchiveReport, CoverResult, Gamepad, PrepareOptions, PreparePlan, PrepareReport, Profile,
    RenderOptions, RenderSummary,
)
from core.pipeline import (                          # noqa: E402
    GamepadPipeline, MixPipeline, RenderPipeline, check_covers, make_archive, plan_archive, prepare_images,
    profile_logo, render_thumbnail, save_profile_logo, scan_covers, subfolders,
)
from core.registry import ProfileRegistry            # noqa: E402
from engine.perspective import get_backend_label     # noqa: E402

from .batch_panel import BatchPanel, clock           # noqa: E402
from .config import load_config, save_config as _save_config_file  # noqa: E402
from .constants import (                             # noqa: E402
    _BG, _PANEL, _PANEL2, _BORDER, _OUTLINE, _ACCENT, _SELECTED, _WARN, _OK, _ERROR, _TEXT, _DIM,
)
from .forms import MISSING_CHOICES, SIZES, Form, size_percent       # noqa: E402
from .fonts import F, get_scale, on_scale        # noqa: E402
from .jobs import in_background                      # noqa: E402
from .prepare_question import PrepareQuestion        # noqa: E402
from .profile_picker import ProfilePicker            # noqa: E402
from .widgets import (                               # noqa: E402
    ArchiveQuestion, Choice, ColorField, CoverList, PreviewPane, ReplaceQuestion, ValueSlider, browse_folder,
    button, count_covers, dropdown, fitted, megabytes, path_row, row, section, set_active, show_file, switch, switches,
)

log = logging.getLogger(__name__)

_ALL_COVERS   = "All covers"   # in place of the name of a subfolder
_SAMPLE_COVER = Path(__file__).with_name("sample_cover.webp")   # shown on the profile pictures
_ART          = {"box": "Spines", "cartridge": "Labels", "disc": "Disc art"}   # the folder with the real art
_FACE         = {"box": "spine", "cartridge": "label", "disc": "disc"}
_SAMPLE_LOGO  = Path(__file__).with_name("sample_logo.webp")
_IMAGE_TYPES  = [("Images", "*.png *.jpg *.jpeg *.webp *.bmp *.tiff"), ("All files", "*")]


class ControlTab:
    """Control Center tab — builds its UI inside the given *parent* frame."""

    def __init__(
        self,
        parent: ctk.CTkFrame,
        on_status_change: Callable[[str, str], None] | None = None,
        on_edit_profile:  Callable[[Path], None] | None = None,
    ) -> None:
        self._parent    = parent
        self._on_status = on_status_change or (lambda t, c: None)
        self._on_edit   = on_edit_profile or (lambda p: None)

        # Batch
        self._rendering    = False
        self._cancel_event = threading.Event()
        self._queue: queue.Queue[dict] = queue.Queue()
        self._failed: dict[tuple[str, str], str] = {}   # type, CoverResult.stem → reason; for the retry
        self._making: list[str] = []        # types in this batch
        self._current_format  = "webp"
        self._last_output: dict[str, Path] = {}   # type → folder of its last batch

        # Profiles
        self._profiles_map: dict[str, Profile]    = {}
        self._skipped:      dict[str, str]        = {}
        self.gamepads:      dict[str, Gamepad]    = {}
        self._pictures:     dict[str, Image.Image] = {}
        self._picker: ProfilePicker | None = None
        self.on_picture: list[Callable[[], None]] = []   # called when the picture of a profile is ready

        # Delayed work: started when the user stops typing or sliding
        self._timers: dict[str, str] = {}
        self._stems: dict[str, list[Path]] = {}   # CoverResult.stem → covers in the list
        self._scan_number     = 0           # an older scan of the folders is ignored
        self._last_scan: tuple | None = None
        self._art_files: dict[str, dict[Path, Path | None]] = {}   # type → its covers and their real art
        self._preview_running = False
        self._preview_stale   = False       # something changed while it could not be drawn

        self._make_variables()

        parent.grid_columnconfigure(0, weight=0)
        parent.grid_columnconfigure(1, weight=1)
        parent.grid_columnconfigure(2, weight=0)
        parent.grid_rowconfigure(0, weight=1)
        self._build_left(parent)
        self._build_centre(parent)
        self._build_right(parent)
        on_scale(self._fit_columns)

        self._restore_config()
        self._load_profiles()
        self._run_startup_diagnostic()

        for var in (self._covers_var, self._marquees_var, *self._art_vars.values()):
            var.trace_add("write", self._scan)
        self._subfolder_var.trace_add("write", lambda *_: self._start_scan())
        # Covers copied to the folder while the window is open appear when the user comes back to it.
        window = parent.winfo_toplevel()
        window.bind("<FocusIn>", lambda event: event.widget is window and self._scan(), add="+")
        for var in (self._marquees_var, *self._art_vars.values(), self._names_var, self._warp_kernel_var,
                    self._size_var, *(var for form in self._forms.values() for var in form.variables)):
            var.trace_add("write", self._request_preview)
        for form in self._forms.values():
            form.make.trace_add("write", self._show_plan)
        self._start_scan()

    # =========================================================================
    # Variables — the form as text and switches; saved in the config file
    # =========================================================================

    def _make_variables(self) -> None:
        text, flag = ctk.StringVar, ctk.BooleanVar
        output = _DATA / "output"
        self._forms = {form.kind: form for form in (
            Form("box",       "3D box",    "boxes",      output / "3dboxes"),
            Form("cartridge", "Cartridge", "cartridges", output / "cartridges"),
            Form("disc",      "Disc",      "discs",      output / "discs"))}
        self._kind = "box"   # the type that the window shows

        # For all types
        self._covers_var   = text(value=str(_DATA / "inputs" / "covers"))
        self._marquees_var = text(value=str(_DATA / "inputs" / "marquees"))
        # The folder with the real art of each type
        self._art_vars     = {"box":       text(value=str(_DATA / "inputs" / "spines")),
                              "cartridge": text(value=str(_DATA / "inputs" / "labels")),
                              "disc":      text(value=str(_DATA / "inputs" / "discs"))}
        # All folders with files of the user; the Mix tab adds the one with the screenshots.
        self.inputs        = {"marquees": self._marquees_var, "spines": self._art_vars["box"],
                              "labels":   self._art_vars["cartridge"], "discs": self._art_vars["disc"]}
        # The folders with the finished pictures, by their names in data/output; the other tabs add theirs.
        self.outputs       = {"3dboxes":    self._forms["box"].output, "cartridges": self._forms["cartridge"].output,
                              "discs":      self._forms["disc"].output}
        self._names_var    = text()
        self._subfolder_var = text(value=_ALL_COVERS)
        self._subfolder_boxes: list[ctk.CTkComboBox] = []       # one in each tab
        self.others_busy: list[Callable[[], bool]]   = []       # the other tabs that make pictures
        self.archiving     = False                              # files of the user go away: an archive or new images

        self._format_var      = text(value="webp")
        self._size_var        = text(value=SIZES[0])
        self._warp_kernel_var = text(value=WARP_KERNELS[0])
        self._workers_var     = text(value="4")
        self._skip_var        = flag(value=False)
        self._dry_var         = flag(value=False)
        self._favorites_var   = text()   # colors of the plastic: one list for all types

        # Key in the config file → variable
        self._saved = {
            "covers_dir":    self._covers_var,
            "subfolder":     self._subfolder_var,
            "marquees_dir":  self._marquees_var,
            "spines_dir":    self._art_vars["box"],
            "labels_dir":    self._art_vars["cartridge"],
            "discs_dir":     self._art_vars["disc"],
            "title_names":   self._names_var,
            "workers":       self._workers_var,
            "output_format": self._format_var,
            "output_size":   self._size_var,
            "warp_kernel":   self._warp_kernel_var,
            "skip_existing": self._skip_var,
            "dry_run":       self._dry_var,
            "favorite_colors": self._favorites_var,
        }
        for form in self._forms.values():
            self._saved |= form.saved

    @property
    def _form(self) -> Form:
        return self._forms[self._kind]

    # =========================================================================
    # Left: what to make, folders, covers
    # =========================================================================

    def _build_left(self, parent: ctk.CTkFrame) -> None:
        left = self._left = ctk.CTkFrame(parent, fg_color=_PANEL, corner_radius=0)
        left.grid(row=0, column=0, sticky="nsew")
        left.pack_propagate(False)

        card = section(left, "Make")
        self._kind_rows: dict[str, dict] = {}
        for form in self._forms.values():
            self._kind_rows[form.kind] = self._kind_row(card, form)

        paths = section(left, "Paths")
        self._path_rows: dict[str, ctk.CTkFrame] = {}
        for label, var, browse in [
            ("Covers",     self._covers_var,   browse_folder),
            *(("Output",   form.output,        browse_folder) for form in self._forms.values()),
            ("Marquees",   self._marquees_var, browse_folder),
            *((label,      self._art_vars[kind], browse_folder) for kind, label in _ART.items()),
            ("Names list", self._names_var,    self._browse_names),
        ]:
            kind = next((f.kind for f in self._forms.values() if f.output is var), "")
            self._path_rows[label + kind] = path_row(paths, label, var, browse)
        line = row(paths)
        line.pack(side="bottom")   # the lines above change with the type
        self._btn_prepare = button(line, "Prepare images…", self._ask_prepare, height=26)
        self._btn_prepare.pack(side="right")

        self._subfolder_card = section(left, "Subfolder")
        line = row(self._subfolder_card)
        self._btn_archive = button(line, "Archive…", self._ask_archive, height=26)
        self._btn_archive.pack(side="right", padx=(6, 0))
        self.subfolder_box(line).pack(side="left", fill="x", expand=True)

        header = ctk.CTkFrame(left, fg_color="transparent")
        header.pack(fill="x", padx=12, pady=(8, 4))
        ctk.CTkLabel(header, text="Covers", font=F(12, "bold"), text_color=_TEXT).pack(side="left")
        self._btn_copy = button(header, "Copy small to…", self._copy_small, height=26)
        self._btn_copy.pack(side="right")
        self._btn_check = button(header, "Check covers", self._start_check, height=26)
        self._btn_check.pack(side="right", padx=6)

        self._covers = CoverList(left, on_select=self._cover_chosen)
        self._covers.pack(fill="both", expand=True, padx=12, pady=(0, 10))

    def _kind_row(self, parent: ctk.CTkFrame, form: Form) -> dict:
        """One type: a switch to make it, and its profile.  A click shows its options."""
        card = ctk.CTkFrame(parent, corner_radius=8, border_width=1)
        card.pack(fill="x", padx=6, pady=(6, 6 if form.kind == "disc" else 0))
        line = row(card)
        switch(line, "", form.make).pack(side="left")
        picture = ctk.CTkLabel(line, text="", width=48, height=48)
        picture.pack(side="left")
        button(line, "Change", lambda: self._open_picker(form.kind)).pack(side="right")
        names = ctk.CTkFrame(line, fg_color="transparent")
        names.pack(side="left", fill="x", expand=True, padx=8)
        title = ctk.CTkLabel(names, text=form.title, font=F(13, "bold"), text_color=_TEXT, anchor="w", height=20)
        title.pack(fill="x")
        name = ctk.CTkLabel(names, textvariable=form.profile, font=F(12), text_color=_DIM, anchor="w", height=18)
        name.pack(fill="x")
        for part in (card, line, picture, names, title, name):
            part.bind("<Button-1>", lambda _e: self._show_kind(form.kind))
        return {"card": card, "picture": picture}

    # =========================================================================
    # Centre: preview, progress, log
    # =========================================================================

    def _build_centre(self, parent: ctk.CTkFrame) -> None:
        centre = ctk.CTkFrame(parent, fg_color=_BG, corner_radius=0)
        centre.grid(row=0, column=1, sticky="nsew")
        centre.grid_rowconfigure(0, weight=1)
        centre.grid_columnconfigure(0, weight=1)

        self._preview = PreviewPane(centre, on_render=self._render_this)
        self._preview.grid(row=0, column=0, sticky="nsew", padx=12, pady=12)

        self._bar = BatchPanel(centre, self._start_render, self._cancel_render, self._retry_failed,
                               lambda: self._last_output.get(self._kind) or Path(self._form.output.get()))
        self._bar.grid(row=1, column=0, sticky="ew", padx=12, pady=(0, 12))
        self._log = self._bar.log

    def _fit_columns(self) -> None:
        """Wider side columns for larger text."""
        grow = 1 + max(0, get_scale() - 1) * .7
        self._left.configure(width=round(316 * grow))
        for panel in self._right.values():
            panel.configure(width=round(344 * grow))

    # =========================================================================
    # Right: options
    # =========================================================================

    def _build_right(self, parent: ctk.CTkFrame) -> None:
        self._right:     dict[str, ctk.CTkScrollableFrame] = {}
        self._art:       dict[str, dict]                   = {}   # the parts that a choice switches on and off
        self._logo_rows: dict[str, dict[str, dict]]        = {}
        self._colors:    dict[str, dict]                   = {}
        for form in self._forms.values():
            self._build_options(parent, form)

    def _build_options(self, parent: ctk.CTkFrame, form: Form) -> None:
        """The options of one type.  Only the ones that this type has."""
        box   = form.kind == "box"
        right = self._right[form.kind] = ctk.CTkScrollableFrame(
            parent, fg_color=_PANEL, corner_radius=0,
            scrollbar_button_color=_OUTLINE, scrollbar_button_hover_color=_DIM)
        right.grid(row=0, column=2, sticky="nsew")
        ctk.CTkLabel(right, text=f"Options of the {form.title if box else form.title.lower()}", font=F(14, "bold"),
                     text_color=_TEXT, anchor="w", height=24).pack(fill="x", padx=12, pady=(6, 0))

        parts = self._art[form.kind] = {}
        card  = section(right, f"The {_FACE[form.kind]} shows")
        Choice(row(card), form.art, form.art_choices).pack(fill="x")
        for name, color in (("note", _DIM), ("warning", _WARN)):
            parts[name] = ctk.CTkLabel(card, text="", font=F(11), text_color=color, height=16, anchor="w", justify="left")
        parts["note"].pack(fill="x", padx=10, pady=(0, 6))

        card = parts["background"] = section(right, "Background")
        parts["sliders"] = [
            ValueSlider(card, "Blur", form.blur, 100),
            ValueSlider(card, "Darken", form.darken, 255, default=lambda: self._profile_darken(form))]
        if box:
            dropdown(row(card), "Source", form.spine_source, ["auto", "left", "right", "center"]).pack(fill="x")

        card = parts["logos"] = section(right, "Logos")
        rows = self._logo_rows[form.kind] = {}
        for slot in ("top", "game"):
            rows[slot] = self._logo_row(card, form, slot, slot.capitalize())
        missing = parts["missing"] = ctk.CTkFrame(card, fg_color="transparent")
        missing.pack(fill="x", padx=(28, 0))
        ctk.CTkLabel(missing, text="Games without a marquee show", font=F(11), text_color=_DIM, height=16,
                     anchor="w").pack(fill="x", padx=10)
        Choice(row(missing), form.missing, MISSING_CHOICES).pack(fill="x")
        rows["fallback"] = self._logo_row(missing, form, "fallback", "Fallback logo")
        rows["bottom"]   = self._logo_row(card, form, "bottom", "Bottom")
        for var in (form.art, form.missing, *form.logos.values()):
            var.trace_add("write", lambda *_: self._show_choices(form.kind))

        card = section(right, "Effects")
        switches(card, ("Shadow", form.shadow), ("Reflection", form.reflection))
        ValueSlider(card, "Opacity %", form.opacity, 100)

        self._build_color(right, form)
        self._build_output(right, form)

    def _build_color(self, right: ctk.CTkFrame, form: Form) -> None:
        """The color of the plastic; or the RGB tint, for a profile that keeps the colors of its drawing."""
        place   = ctk.CTkFrame(right, fg_color="transparent")
        place.pack(fill="x")
        plastic = ctk.CTkFrame(place, fg_color="transparent")
        tint    = ctk.CTkFrame(place, fg_color="transparent")

        field = ColorField(section(plastic, "Color of the ring" if form.kind == "disc" else "Color of the plastic"), form.plastic,
                           default=lambda: self._own_color(form), favorites=self._favorites_var)

        card = section(tint, "RGB tint")
        for name, var in zip(("Red", "Green", "Blue"), form.rgb):
            ValueSlider(card, name, var, 5, decimals=2)
            var.trace_add("write", lambda *_: self._update_rgb_swatch(form))
        line = row(card)
        button(line, "Reset", form.reset_rgb, height=22).pack(side="right")
        number = ctk.CTkLabel(line, text="", width=58, font=F(12), text_color=_DIM, height=18)
        number.pack(side="right", padx=8)
        swatch = ctk.CTkFrame(line, height=16, corner_radius=4)
        swatch.pack(side="left", fill="x", expand=True)
        self._colors[form.kind] = {"plastic": plastic, "tint": tint, "field": field, "swatch": swatch, "number": number}
        self._update_rgb_swatch(form)

    def _own_color(self, form: Form) -> str | None:
        """The color of the plastic in the profile, if it has one."""
        profile = self._profile_of(form)
        return profile.geometry.plastic_color if profile else None

    def _show_color(self, form: Form) -> None:
        parts = self._colors[form.kind]
        shown, hidden = ("plastic", "tint") if self._own_color(form) else ("tint", "plastic")
        parts[hidden].pack_forget()
        parts[shown].pack(fill="x")
        parts["field"].refresh()

    def _build_output(self, right: ctk.CTkFrame, form: Form) -> None:
        card = section(right, "Output")
        for pair in [
            (("Format", self._format_var, ["webp", "png"]),
             ("Size", self._size_var, SIZES)),
            (("Fit", form.fit, ["auto", "stretch", "fit", "crop"]),
             ("Filter", self._warp_kernel_var, list(WARP_KERNELS))),
            (("Workers", self._workers_var, ["auto", "1", "2", "4", "8"], True),),
        ]:
            line = row(card)
            line.grid_columnconfigure((0, 1), weight=1, uniform="pair")
            for column, choice in enumerate(pair):
                dropdown(line, *choice).grid(row=0, column=column, sticky="ew", padx=(0 if column == 0 else 8, 0))
        switches(card, ("Skip existing", self._skip_var), ("Dry run", self._dry_var))

    def _logo_row(self, card: ctk.CTkFrame, form: Form, slot: str, title: str) -> dict:
        line = row(card)
        if slot in form.logos:
            switch(line, "", form.logos[slot]).pack(side="left")
        elif slot == "game":   # a label without it is the choice "Cover"
            ctk.CTkFrame(line, width=38, height=1, fg_color="transparent").pack(side="left")
        picture = ctk.CTkLabel(line, text="none", width=56, height=30, fg_color=_BG, corner_radius=4,
                               font=F(11), text_color=_DIM)
        picture.pack(side="left", padx=(0, 8))
        change = None
        if slot != "game":   # the folder of the marquees is in "Paths"
            change = button(line, "Choose…", lambda: self._change_logo(slot), height=26)
            change.pack(side="right")
        names = ctk.CTkFrame(line, fg_color="transparent")
        names.pack(side="left", fill="x", expand=True)
        ctk.CTkLabel(names, text=title, font=F(12), text_color=_TEXT, height=17, anchor="w").pack(fill="x")
        note = ctk.CTkLabel(names, text="", font=F(11), text_color=_DIM, height=15, anchor="w")
        note.pack(fill="x")
        return {"line": line, "picture": picture, "note": note, "button": change}

    # =========================================================================
    # Delayed and background work
    # =========================================================================

    def _later(self, name: str, delay: int, action: Callable[[], None]) -> None:
        """Run *action* after *delay* ms without another call for the same *name*."""
        if name in self._timers:
            self._parent.after_cancel(self._timers[name])

        def run() -> None:
            del self._timers[name]
            action()

        self._timers[name] = self._parent.after(delay, run)

    # =========================================================================
    # Profiles
    # =========================================================================

    def profile_file(self, name: str) -> Path:
        return self._profiles_map[name].root / "profile.json"

    # ── For the Mix tab ──────────────────────────────────────────────────

    @property
    def folders(self) -> tuple[str, str]:
        """The folders of the covers and of the marquees, as typed."""
        return self._covers_var.get().strip(), self._marquees_var.get().strip()

    @property
    def subfolder(self) -> str:
        """The subfolder of the covers to use, or ``""`` for all covers."""
        name = self._subfolder_var.get()
        return "" if name == _ALL_COVERS else name

    def subfolder_box(self, parent: ctk.CTkFrame, on_change: Callable[[], object] | None = None) -> ctk.CTkComboBox:
        """The list with the subfolders.  The choice is the same in all tabs."""
        if on_change is not None:
            self._subfolder_var.trace_add("write", lambda *_: on_change())
        box = ctk.CTkComboBox(
            parent, variable=self._subfolder_var, values=[_ALL_COVERS], width=86, height=26, state="readonly",
            fg_color=_BG, button_color=_OUTLINE, border_color=_OUTLINE, border_width=1, text_color=_TEXT,
            dropdown_fg_color=_PANEL2, font=F(12))
        self._subfolder_boxes.append(box)
        return box

    def _show_subfolders(self, names: list[str]) -> None:
        for box in self._subfolder_boxes:
            box.configure(values=[_ALL_COVERS, *names])
        for box in self._subfolder_boxes[1:]:   # of the other tabs; the first one is in the card
            set_active(box, bool(names))
        set_active(self._subfolder_card, bool(names) and not self._rendering)
        self._subfolder_card.reason.configure(text="" if names else "none in this folder")
        set_active(self._btn_archive, bool(names and self.subfolder) and not self._rendering)

    def may_write(self, batches: Iterable[RenderPipeline | MixPipeline | GamepadPipeline]) -> bool:
        """Ask the user before a batch replaces files in one of the ``inputs``."""
        folders = {name: Path(text) for name, var in self.inputs.items() if (text := var.get().strip())}
        for batch in batches:
            if (names := batch.replaces(folders)) and not ReplaceQuestion(
                    self._parent, " and ".join(names), batch.output_dir).answer():
                return False
        return True

    def form(self, kind: str) -> Form:
        return self._forms[kind]

    def picture(self, name: str) -> Image.Image | None:
        """The picture of a profile, when it is ready.  Later, the functions in ``on_picture`` are called."""
        return self._pictures.get(name)

    def pipeline(self, kind: str, output: str) -> RenderPipeline:
        """Make *kind* with its options.  Raises ``ValueError`` with a message for the user."""
        return self._build_pipeline(self._forms[kind], output=output)

    @property
    def names_list(self) -> Path | None:
        """The file with the full names of the games."""
        names = self._names_var.get().strip()
        return Path(names) if names else None

    # ── For the Designer tab ─────────────────────────────────────────────────

    @property
    def chosen_cover(self) -> Path | None:
        cover = self._covers.selected
        return Path(self._covers_var.get()) / cover if cover else None

    @property
    def _profile(self) -> Profile | None:
        return self._profile_of(self._form)

    def _profile_of(self, form: Form) -> Profile | None:
        return self._profiles_map.get(form.profile.get())

    def _load_profiles(self, select: str | None = None) -> None:
        try:
            registry = ProfileRegistry(str(_PROFILES)).load()
        except Exception as exc:
            self._log(f"⚠  Could not load profiles: {exc}", "warn")
            return
        self._profiles_map = {n: registry.get(n) for n in registry.names()}
        self._skipped      = dict(registry.skipped)
        self.gamepads      = registry.gamepads
        self._pictures     = {}
        for name, reason in self._skipped.items():
            self._log(f"⚠  Profile {name} cannot be used: {reason}", "warn")
        for form in self._forms.values():
            names = registry.names(form.kind)
            if form.profile.get() not in names:
                form.profile.set(names[0] if names else "No profiles found")
        if select in self._profiles_map:
            self._select_profile(select)
        else:
            self._show_kind(self._kind)
        self._load_pictures([form.profile.get() for form in self._forms.values()])

    def reload_profiles(self, select: str | None = None) -> None:
        """Public: reload profile list, optionally pre-selecting *select*."""
        self._load_profiles(select=select)

    def _select_profile(self, name: str) -> None:
        """Choose the profile of its type, to make this type and to show it."""
        self._kind = self._profiles_map[name].kind
        self._form.make.set(True)
        self.choose_profile(name)

    def choose_profile(self, name: str) -> None:
        """Choose the profile of its type.  The mix uses it too."""
        form = self._forms[self._profiles_map[name].kind]
        if name != form.profile.get():
            form.plastic.set("auto")   # each profile starts with its own color
        form.profile.set(name)
        if form.kind == self._kind:
            self._show_kind(form.kind)
        self._load_pictures([name])

    def _show_kind(self, kind: str) -> None:
        """Show the profile, the options and the preview of one type."""
        self._kind = kind
        for other, parts in self._kind_rows.items():
            parts["card"].configure(fg_color=_SELECTED if other == kind else "transparent",
                                    border_color=_ACCENT if other == kind else _BORDER)
            self._right[other].grid() if other == kind else self._right[other].grid_remove()
        for line in self._path_rows.values():
            line.pack_forget()
        for label in ("Covers", f"Output{kind}", "Marquees", _ART[kind], "Names list"):
            self._path_rows[label].pack(fill="x", padx=10, pady=4)
        self._show_color(self._forms[kind])
        self._covers.set_problems({})   # "small" depends on the profile
        self._show_choices(kind)
        self._scan()   # the folder with the real art is another one
        self._request_preview()

    def _profile_darken(self, form: Form) -> float:
        profile = self._profile_of(form)
        return profile.geometry.spine_darken if profile else 180

    def _open_picker(self, kind: str) -> None:
        self._show_kind(kind)
        self.show_picker(self._parent, f"Choose the {self._form.title if kind == 'box' else self._form.title.lower()}",
                         self._select_profile, self._edit_profile, kind)

    def show_picker(self, parent: ctk.CTkFrame, title: str, on_choose: Callable[[str], None],
                    on_edit: Callable[[], None] | None = None, kind: str | None = None) -> None:
        """
        Cover *parent* with the pictures of the profiles of one type.

        Without *kind*: all profiles, one group for each type.  The Designer uses it.
        """
        def reload() -> None:
            self._picker.close()
            self._load_profiles()
            self.show_picker(parent, title, on_choose, on_edit, kind)

        groups = {
            ("" if kind else "3D boxes" if form.kind == "box" else form.plural.capitalize()):
                {n: p for n, p in self._profiles_map.items() if p.kind == form.kind}
            for form in self._forms.values() if kind in (None, form.kind)}
        self._picker = ProfilePicker(
            parent, title, groups, self._skipped,
            self._forms[kind or self._kind].profile.get(),
            on_choose=on_choose, on_edit=on_edit, on_reload=reload)
        for name, image in self._pictures.items():
            self._picker.set_picture(name, image)
        self._load_pictures([n for group in groups.values() for n in group if n not in self._pictures])

    def _edit_profile(self) -> None:
        self._picker.close()
        if self._profile:
            self._on_edit(self._profile.root / "profile.json")

    def _load_pictures(self, names: list[str]) -> None:
        """Draw the pictures one after the other; the first ones appear at once."""
        if not names:
            return
        name, *rest = names
        profile = self._profiles_map.get(name)
        if profile is None:
            return

        def done(answer: object) -> None:
            if profile is not self._profiles_map.get(name):
                return   # reloaded meanwhile
            if isinstance(answer, Exception):
                log.warning("No picture of %s: %s", name, answer)
            else:
                image = self._pictures[name] = answer
                if name == self._forms[profile.kind].profile.get():
                    self._kind_rows[profile.kind]["picture"].configure(image=fitted(image, 46, 46))
                if self._picker is not None and self._picker.winfo_exists():
                    self._picker.set_picture(name, image)
                for listener in self.on_picture:
                    listener()
            self._load_pictures(rest)

        if name in self._pictures:
            done(self._pictures[name])
        else:
            logos = {"game": _SAMPLE_LOGO} if profile.geometry.cover_logo else None
            in_background(self._parent, lambda: Image.frombytes(
                "RGBA", *render_thumbnail(profile, _SAMPLE_COVER, 320, logos=logos)), done)

    # =========================================================================
    # Logos of the spine and of the label
    # =========================================================================

    def _show_choices(self, kind: str) -> None:
        """Switch off what the choice for the spine, the label or the disc does not use, and tell why."""
        if kind != self._kind:
            return   # done when the window shows it
        form, profile, parts, rows = self._forms[kind], self._profile, self._art[kind], self._logo_rows[kind]
        art, folder = form.art.get(), _ART[kind]
        made    = art == "logo"
        plain   = made and profile is not None and profile.geometry.spine_color
        warning = ""
        files   = self._art_files.get(kind, {})
        found, total = sum(path is not None for path in files.values()), len(files)
        if art == "picture":
            note = f"Your pictures in the folder {folder}: {found} of {total}" if total else f"Your pictures in the folder {folder}"
            if found < total:
                warning = f"The other {total - found} get “Cover + logo”."
        elif made:
            note = "The plain color of this profile, with the logos." if plain else "The blurred cover, with the logo or the title."
            if found:
                warning = f"The folder {folder} has {found} of your pictures:\nto use them, choose “My picture”."
            elif kind != "box":
                note += "\nWithout a logo and a title: the cover."
        else:
            note = "Nothing: only the empty box of the profile." if art == "empty" else f"The cover, cut to the shape of the {_FACE[kind]}."
        parts["note"].configure(text=note)
        parts["warning"].configure(text=warning)
        parts["warning"].pack(fill="x", padx=10, pady=(0, 6)) if warning else parts["warning"].pack_forget()

        for part in (parts["background"], parts["logos"], self._path_rows[folder]):
            set_active(part, True)
        for slider in parts["sliders"]:
            slider.refresh()   # "auto" can have another value now
        rows["fallback"]["line"].pack(fill="x", padx=10, pady=4)
        if form.missing.get() != "fallback":
            rows["fallback"]["line"].pack_forget()
        self._refresh_logos()

        only = "" if made else "only for Cover + logo"
        parts["background"].reason.configure(text=only or ("plain color in this profile" if plain else ""))
        set_active(parts["background"], made and not plain)
        # The top and bottom logos are also on the cover itself, but not on a real picture.
        some = art == "cover"
        parts["logos"].reason.configure(text="" if some else only)
        set_active(parts["logos"], made or some)
        if some:
            set_active(rows["game"]["line"], False)
        if some or not (kind != "box" or form.logos["game"].get()):
            set_active(parts["missing"], False)
        set_active(self._path_rows[folder], art == "picture")

    def _refresh_logos(self) -> None:
        """Show which logos the profile has and the marquee of the chosen cover."""
        if self._profile is None:
            return
        form     = self._form
        off      = form.art.get() in ("picture", "empty")
        marquees = self._covers.marquees
        with_one = sum(m is not None for m in marquees.values())
        for slot, parts in self._logo_rows[self._kind].items():
            if slot == "game":
                path = marquees.get(self._covers.selected)
                note, action = f"marquee: {with_one} of {len(marquees)}", ""
                if form.art.get() == "cover":
                    note = "only for Cover + logo"
            else:
                path = profile_logo(self._profile, "game" if slot == "fallback" else slot)
                note, action = ("saved in the profile", "Remove") if path else ("no logo yet", "Choose…")
            parts["note"].configure(text=note)
            if parts["button"]:
                parts["button"].configure(text=action)
            show_file(parts["picture"], path, 50, 26, faded=off or (slot == "game" and form.art.get() == "cover"))

    def _change_logo(self, slot: str) -> None:
        profile = self._profile
        if profile is None:
            return
        key = "game" if slot == "fallback" else slot
        source = None
        if profile_logo(profile, key):
            if not messagebox.askyesno("Remove logo", f"Remove this logo from the profile {profile.name}?"):
                return
        else:
            chosen = filedialog.askopenfilename(filetypes=_IMAGE_TYPES)
            if not chosen:
                return
            source = Path(chosen)
        try:
            save_profile_logo(profile, key, source)
        except (OSError, ValueError) as exc:
            messagebox.showerror("Error", f"Cannot use this logo:\n{exc}")
            return
        self._refresh_logos()
        self._request_preview()

    # =========================================================================
    # RGB tint helpers
    # =========================================================================

    def _update_rgb_swatch(self, form: Form) -> None:
        # Map multiplier 1.0 → neutral gray, 0.0 → 0, 2.0 → 255
        hex_color = "#" + "".join(f"{min(255, int(v * 128)):02x}" for v in form.rgb_values())
        self._colors[form.kind]["swatch"].configure(fg_color=hex_color)
        self._colors[form.kind]["number"].configure(text=hex_color.upper())

    # =========================================================================
    # Filesystem helpers
    # =========================================================================

    def _browse_names(self, var: ctk.StringVar) -> None:
        chosen = filedialog.askopenfilename(
            filetypes=[("Names list", "*.xml *.dat"), ("All files", "*")])
        if chosen:
            var.set(chosen)

    # =========================================================================
    # Startup diagnostic
    # =========================================================================

    def _run_startup_diagnostic(self) -> None:
        """Write the ImageMagick diagnostic on startup; show its status in the log box."""
        try:
            log_path = write_imagemagick_diagnostic(_DATA / "output" / "logs")
            if problem := imagemagick_error():
                self._log(f"⚠  {problem}")
                self._log(f"   Diagnostic saved → {log_path}")
            else:
                self._log(f"✔  Engine: {get_backend_label(self._warp_kernel_var.get())}")
        except Exception as exc:
            self._log(f"⚠  Diagnostic error: {exc}")

    # =========================================================================
    # Covers and marquees
    # =========================================================================

    def _scan(self, *_) -> None:
        """List the covers when the typing stops."""
        self._later("scan", 400, self._start_scan)

    def _start_scan(self) -> None:
        """Read the folders in a thread: large or network ones would freeze the window."""
        self._scan_number += 1
        number   = self._scan_number
        covers   = self._covers_var.get().strip()
        marquees = self._marquees_var.get().strip()
        kind     = self._kind
        art      = self._art_vars[kind].get().strip()
        chosen   = self.subfolder

        def work() -> tuple[dict[Path, Path | None], ...]:
            if not covers or not Path(covers).is_dir():
                raise ValueError("Choose the folder with the covers")
            return scan_covers(Path(covers), *(Path(folder) if folder else None for folder in (marquees, art)))

        def done(answer: object) -> None:
            if number != self._scan_number:
                return
            failed = isinstance(answer, Exception)
            found  = covers, marquees, kind, art, chosen, str(answer) if failed else answer
            if found == self._last_scan:
                return
            if failed:
                self._show_subfolders([])
            else:
                names = subfolders(answer[0])
                if chosen and chosen not in names:   # a different covers folder, or the subfolder is gone
                    self._subfolder_var.set(_ALL_COVERS)   # reads the folders again
                    return
                self._show_subfolders(names)
            with_marquee, self._art_files[kind] = ({}, {}) if failed else (
                {cover: path for cover, path in files.items() if not chosen or cover.parts[0] == chosen} for files in answer)
            same = not failed and self._last_scan and self._last_scan[0] == covers and self._last_scan[4] == chosen \
                and with_marquee == self._covers.marquees
            self._last_scan = found
            if same:   # only the real art is new
                self._show_choices(self._kind)
                self._request_preview()
                return
            self._covers.set_covers(with_marquee, chosen)
            self._stems = {}   # two covers can differ only in the extension
            for cover in self._covers.marquees:
                self._stems.setdefault(str(cover.with_suffix("")), []).append(cover)
            if not self._rendering:
                self._bar.head.configure(text=str(answer)) if failed else self._show_plan()
            self._show_choices(self._kind)
            self._request_preview()

        in_background(self._parent, work, done, daemon=True)   # a network folder may not answer

    def _show_plan(self, *_) -> None:
        """What a click on Start render makes."""
        number = len(self._covers.marquees)
        if self._rendering or not number:
            return
        plan = [f"{number} {form.plural if number > 1 else form.kind}" for form in self._forms.values() if form.make.get()]
        place = f"{self.subfolder}, " if self.subfolder else ""
        self._bar.head.configure(text=f"{place}{count_covers(number)}: {', '.join(plan) or 'nothing to make'}")

    def _cover_chosen(self, _cover: Path) -> None:
        self._refresh_logos()
        self._request_preview()

    # =========================================================================
    # Preview: the box of the chosen cover with the current options
    # =========================================================================

    def _request_preview(self, *_) -> None:
        if self._rendering or self._preview_running:
            self._preview_stale = True
        else:
            self._later("preview", 300, self._start_preview)

    def _start_preview(self) -> None:
        if self._rendering or self._preview_running:
            self._preview_stale = True
            return
        self._preview_stale = False
        cover = self._covers.selected
        if cover is None:
            self._preview.say("No covers in this folder")
            return
        try:
            pipeline = self._build_pipeline()
        except ValueError as exc:
            self._preview.say(str(exc))
            return

        def done(answer: object) -> None:
            self._preview_running = False
            if not self._rendering:   # the batch shows its own boxes
                if isinstance(answer, Exception):
                    self._preview.say(f"{cover.name}\n{answer}")
                else:
                    self._preview.show(Image.frombytes("RGBA", *answer), cover.stem)
                if self._preview_stale:
                    self._request_preview()

        self._preview_running = True
        self._preview.say("Drawing…", keep=True)
        in_background(self._parent, lambda: pipeline.render_preview(cover.as_posix()), done)

    # =========================================================================
    # Render
    # =========================================================================

    def _build_pipeline(self, form: Form | None = None, only: set[str] | None = None,
                        output: str | None = None) -> RenderPipeline:
        """
        Read a form, or the one that the window shows.

        *output* replaces its output folder.  Raises ``ValueError`` with a message for the user.
        """
        form    = form or self._form
        profile = self._profile_of(form)
        if profile is None:
            raise ValueError(f"Profile '{form.profile.get()}' not found.")
        covers = self._covers_var.get().strip()
        if not covers:
            raise ValueError("Covers directory cannot be empty.")
        if not Path(covers).is_dir():
            raise ValueError(f"Covers directory does not exist:\n{covers}")
        output = form.output.get().strip() if output is None else output.strip()
        if not output:
            raise ValueError("Output directory cannot be empty.")

        def number(var: ctk.StringVar, low: int, high: float, problem: str) -> int:
            try:
                value = int(var.get())
            except ValueError:
                value = -1
            if not low <= value <= high:
                raise ValueError(problem)
            return value

        def or_profile(var: ctk.StringVar) -> str | None:
            return None if var.get() in ("", "auto") else var.get()

        names    = self._names_var.get().strip()
        marquees = self._marquees_var.get().strip()
        art      = self._art_vars[form.kind].get().strip()
        options  = RenderOptions(
            blur_radius      = number(form.blur, 0, 100, "Blur must be a number from 0 to 100."),
            darken_alpha     = None if or_profile(form.darken) is None else number(
                form.darken, 0, 255, "Darken must be 'auto' or a number from 0 to 255."),
            rgb_matrix       = None if self._own_color(form) else form.rgb_matrix(),
            plastic_color    = form.plastic_color() if self._own_color(form) else None,
            template_opacity = number(form.opacity, 0, 100, "Opacity must be a number from 0 to 100.") / 100,
            cover_fit        = or_profile(form.fit),      # type: ignore[arg-type]
            spine_source     = or_profile(form.spine_source),   # type: ignore[arg-type]
            warp_kernel      = self._warp_kernel_var.get(),          # type: ignore[arg-type]
            art              = "logo" if form.art.get() == "empty" else form.art.get(),   # type: ignore[arg-type]
            no_spine         = form.art.get() == "empty",
            shadow           = form.shadow.get(),
            reflection       = form.reflection.get(),
            missing_logo     = form.missing.get(),                   # type: ignore[arg-type]
            title_names      = Path(names) if names else None,
            output_format    = self._format_var.get(),               # type: ignore[arg-type]
            output_size      = size_percent(self._size_var.get()),
            skip_existing    = self._skip_var.get(),
            workers          = os.cpu_count() or 1 if self._workers_var.get().strip() == "auto" else number(
                self._workers_var, 1, float("inf"), "Workers must be a positive number or 'auto'."),
            dry_run          = self._dry_var.get(),
        )
        assets = profile.root / "assets"
        return RenderPipeline(
            profile      = profile,
            covers_dir   = Path(covers),
            output_dir   = Path(output),
            options      = options,
            logo_paths   = {slot: _auto_logo(assets, f"logo_{slot}")
                            for slot in ("top", "bottom") if form.logos[slot].get()},
            marquees_dir = Path(marquees) if marquees else assets,
            art_dir      = Path(art) if art else None,
            no_game_logo = "game" in form.logos and not form.logos["game"].get(),
            only         = only,
            subfolder    = "" if only else self.subfolder,   # a retry can have covers of the one chosen before
        )

    def _start_render(self, only: dict[str, set[str]] | None = None, again: bool = False) -> None:
        """
        Make each type that is on; or, for the types in *only*, the covers with these names.

        *again*: also the pictures that "Skip existing" would keep.
        """
        if self._rendering:
            return
        forms = [form for form in self._forms.values() if (form.kind in only if only else form.make.get())]
        try:
            if not forms:
                raise ValueError("Turn on “3D box”, “Cartridge” or “Disc”.")
            pipelines = {form.kind: self._build_pipeline(form, only[form.kind] if only else None) for form in forms}
            if len({p.output_dir.resolve() for p in pipelines.values()}) < len(pipelines):
                raise ValueError("Boxes, cartridges and discs have the same file names. "
                                 "Choose a different output folder for each type.")
        except ValueError as exc:
            messagebox.showerror("Error", str(exc))
            return
        if again:
            for pipeline in pipelines.values():
                pipeline.options = replace(pipeline.options, skip_existing=False)
        if not self._dry_var.get() and not self.may_write(pipelines.values()):
            return

        self._making         = list(pipelines)
        self._current_format = self._format_var.get()
        self._last_output   |= {kind: p.output_dir for kind, p in pipelines.items()}
        self._set_busy("▶ Rendering")
        if only is None:   # a retry keeps the results of the other covers
            self._covers.clear_results()
        self._failed = {(kind, stem): why for (kind, stem), why in self._failed.items()   # still to be retried
                        if only and stem not in only.get(kind, ()) and stem in self._stems}
        self._bar.offer_retry(0)
        self._log(f"▶  Covers: {Path(self._covers_var.get().strip()) / self.subfolder}")
        for kind, pipeline in pipelines.items():
            self._log(f"▶  {self._forms[kind].title}: {pipeline.profile.name}  →  {pipeline.output_dir}")
        self._log(f"▶  Engine: {get_backend_label(self._warp_kernel_var.get())}")

        expected = {kind: len(only[kind]) for kind in pipelines} if only else {}
        threading.Thread(target=self._run_pipelines, args=(pipelines, expected)).start()
        self._parent.after(100, self._poll_queue)

    def _render_this(self) -> None:
        """Make only the cover in the preview, for each type that is on."""
        if (cover := self._covers.selected) is not None:
            stem = str(cover.with_suffix(""))
            self._start_render({form.kind: {stem} for form in self._forms.values() if form.make.get()}, again=True)

    def _retry_failed(self) -> None:
        only: dict[str, set[str]] = {}
        for kind, stem in self._failed:
            only.setdefault(kind, set()).add(stem)
        self._start_render(only)

    def _run_pipelines(self, pipelines: dict[str, RenderPipeline], expected: dict[str, int]) -> None:
        """One type after the other.  *expected*: number of covers of a type, when not all."""
        reports: dict[str, RenderSummary] = {}
        waiting = list(pipelines)
        try:
            for kind, pipeline in pipelines.items():
                waiting.remove(kind)
                before = sum(report.total for report in reports.values())

                def on_progress(done: int, total: int, result: CoverResult) -> None:
                    later = sum(expected.get(k, total) for k in waiting)
                    self._queue.put({"type": "progress", "done": before + done, "total": before + total + later,
                                     "kind": kind, "result": result})

                reports[kind] = pipeline.run(on_progress=on_progress, stop_event=self._cancel_event)
                if self._cancel_event.is_set():
                    break
        except Exception as exc:
            self._queue.put({"type": "fatal", "message": str(exc)})
            return
        self._queue.put({"type": "cancelled" if self._cancel_event.is_set() else "done", "reports": reports})

    def _set_busy(self, status: str) -> None:
        self._rendering = True
        self._cancel_event.clear()
        self._btn_check.configure(state="disabled")
        self._btn_copy.configure(state="disabled")
        self._btn_prepare.configure(state="disabled")
        set_active(self._subfolder_card, False)
        self._preview.allow_render(False)
        self._on_status(status, _WARN)
        self._bar.begin()

    def _set_idle(self) -> None:
        self._rendering = self.archiving = False
        self._btn_check.configure(state="normal")
        self._btn_copy.configure(state="normal")
        self._btn_prepare.configure(state="normal")
        self._show_subfolders([name for name in self._subfolder_boxes[0].cget("values") if name != _ALL_COVERS])
        self._preview.allow_render(True)
        self._bar.show_start()
        if self._preview_stale:
            self._request_preview()

    # ── Check ────────────────────────────────────────────────────────────────

    def _copy_small(self) -> None:
        if chosen := filedialog.askdirectory(title="Copy the small covers to…"):
            self._start_check(Path(chosen))

    def _start_check(self, copy_small: Path | None = None) -> None:
        """Report covers that would render badly, without rendering anything."""
        if self._rendering:
            return
        covers = self._covers_var.get().strip()
        if self._profile is None or not covers or not Path(covers).is_dir():
            messagebox.showerror("Error", f"Covers directory does not exist:\n{covers}")
            return

        self._set_busy("▶ Checking")
        self._log(f"▶  Checking covers for {self._profile.name}: {Path(covers) / self.subfolder}")
        threading.Thread(
            target=self._run_check,
            args=(self._profile, Path(covers), copy_small, self._form.art.get() == "cover", self.subfolder),
        ).start()
        self._parent.after(100, self._poll_queue)

    def _run_check(self, profile: Profile, covers_dir: Path, copy_small: Path | None, only_cover: bool,
                   subfolder: str) -> None:
        try:
            report = check_covers(
                covers_dir, profile, stop_event=self._cancel_event, copy_small=copy_small, art="cover" if only_cover else "logo",
                subfolder=subfolder,
                on_progress=lambda done, total: self._queue.put(
                    {"type": "check_progress", "done": done, "total": total}),
            )
        except Exception as exc:
            self._queue.put({"type": "fatal", "message": str(exc)})
            return
        self._queue.put({"type": "checked", "report": report})

    # ── Archive ──────────────────────────────────────────────────────────────

    def _ask_archive(self) -> None:
        """Find the files of the subfolder and ask before anything is deleted."""
        inputs, outputs = ({name: Path(text) for name, var in folders.items() if (text := var.get().strip())}
                           for folders in ({"covers": self._covers_var, **self.inputs}, self.outputs))
        subfolder = self.subfolder
        if not subfolder or "covers" not in inputs or not self._may_archive():
            return
        set_active(self._btn_archive, False)

        def done(plan: object) -> None:
            if not self._rendering:
                set_active(self._btn_archive, bool(self.subfolder))
            if isinstance(plan, Exception):
                messagebox.showerror("Error", str(plan))
            elif self._may_archive() and ArchiveQuestion(self._parent, plan, _DATA).answer():
                self._start_archive(plan)

        in_background(self._parent, lambda: plan_archive(subfolder, inputs, outputs, _DATA / "output" / "archives"),
                      done, daemon=True)

    def _may_archive(self) -> bool:
        """The other work must not read or write the files that go away."""
        if self._rendering or any(busy() for busy in self.others_busy):
            messagebox.showinfo("Info", "box3d is making pictures. Wait until this work is complete.")
            return False
        return True

    def _start_archive(self, plan: ArchivePlan) -> None:
        self.archiving = True
        self._set_busy("▶ Archiving")
        self._bar.offer_retry(0)
        self._log(f"▶  Archive of {plan.subfolder}: {len(plan.files)} files, {megabytes(plan.size)}")
        threading.Thread(target=self._run_archive, args=(plan,)).start()
        self._parent.after(100, self._poll_queue)

    def _run_archive(self, plan: ArchivePlan) -> None:
        try:
            report = make_archive(plan, stop_event=self._cancel_event, on_progress=lambda done, total: self._queue.put(
                {"type": "check_progress", "done": done, "total": total}))
        except Exception as exc:
            self._queue.put({"type": "fatal", "message": f"{exc}\nNo file was deleted."})
            return
        self._queue.put({"type": "archived", "plan": plan, "report": report})

    def _show_archive(self, plan: ArchivePlan, report: ArchiveReport | None) -> None:
        self._set_idle()
        if report is None:
            self._bar.head.configure(text="Archive cancelled")
            self._log("The archive was cancelled. No file was deleted.", "warn")
            self._on_status("⊘ Cancelled", _WARN)
            return
        self._bar.fill()
        self._bar.note.configure(text=f"{plan.subfolder} is archived: {len(plan.files)} files, {megabytes(report.size)}")
        self._log(f"✔  Archive ready and compared with the files: {report.path}")
        self._log(f"✔  {report.deleted} files of {plan.subfolder} deleted. The other subfolders did not change")
        for folder in plan.kept:
            self._log(f"⚠  Behind a link, copied but not deleted: {folder}", "warn")
        for problem in report.problems:
            self._log(f"✘  Not deleted: {problem}", "error")
        self._on_status("✘ Done, with errors" if report.problems else "✔ Done", _ERROR if report.problems else _OK)
        self._failed = {}   # the covers can be gone
        self._start_scan()

    # ── Prepare ──────────────────────────────────────────────────────────────

    def _ask_prepare(self) -> None:
        """Convert or crop the covers, the marquees or the spines, after a question."""
        if not self._may_archive():
            return
        folders = {name: Path(text) for name, var in (
            ("Covers", self._covers_var), ("Marquees", self._marquees_var), ("Spines", self._art_vars["box"]))
            if (text := var.get().strip())}
        if folders and (answer := PrepareQuestion(self._parent, folders, self.subfolder, _DATA).answer()):
            if self._may_archive():
                self._start_prepare(*answer)

    def _start_prepare(self, plan: PreparePlan, options: PrepareOptions) -> None:
        self.archiving = True
        self._set_busy("▶ Preparing")
        self._bar.offer_retry(0)
        self._log(f"▶  Prepare {len(plan.chosen(options))} images: {plan.folder / self.subfolder}")
        threading.Thread(target=self._run_prepare, args=(plan, options)).start()
        self._parent.after(100, self._poll_queue)

    def _run_prepare(self, plan: PreparePlan, options: PrepareOptions) -> None:
        try:
            report = prepare_images(plan, options, stop_event=self._cancel_event,
                                    on_progress=lambda done, total: self._queue.put(
                                        {"type": "check_progress", "done": done, "total": total}))
        except Exception as exc:
            self._queue.put({"type": "fatal", "message": str(exc)})
            return
        self._queue.put({"type": "prepared", "report": report})

    def _show_prepared(self, report: PrepareReport) -> None:
        self._set_idle()
        ready = f"{report.changed} images ready: {megabytes(report.before)} before, {megabytes(report.after)} now"
        self._bar.head.configure(text="Prepare cancelled" if report.stopped else "Images ready")
        self._bar.note.configure(text=ready)
        self._log(f"✔  {ready}")
        if report.kept:
            self._log(f"⊘  Not changed, because WebP is not smaller: {report.kept}")
        for problem in report.problems:
            self._log(f"✘  Not changed: {problem}", "error")
        if report.stopped:
            self._log("Cancelled. The other images did not change.", "warn")
            self._on_status("⊘ Cancelled", _WARN)
        else:
            self._bar.fill()
            self._on_status("✘ Done, with errors" if report.problems else "✔ Done", _ERROR if report.problems else _OK)
        self._bar.offer_retry(len(self._failed))
        self._start_scan()

    # ── Progress ─────────────────────────────────────────────────────────────

    @property
    def busy(self) -> bool:
        """True during a render, a check, an archive or the preparation of images."""
        return self._rendering

    def stop(self) -> None:
        """Start no more covers; the ones in progress still finish."""
        self._cancel_event.set()

    def _cancel_render(self) -> None:
        self.stop()
        self._bar.show_cancelling()
        self._on_status("⊘ Cancelling…", _WARN)

    def _poll_queue(self) -> None:
        latest: tuple[str, str] | None = None
        try:
            while True:
                event = self._queue.get_nowait()
                if event["type"] == "progress" and event["result"].status == "ok":
                    latest = event["kind"], event["result"].stem
                self._handle_event(event)
        except queue.Empty:
            pass
        # Only the latest: reading every box would hold the window back.  None after the
        # end, when the preview goes back to the cover chosen in the list.
        if latest is not None and self._rendering:
            self._show_finished(*latest)
        if self._rendering:
            self._bar.show_time()
            self._parent.after(100, self._poll_queue)

    def _handle_event(self, event: dict) -> None:
        etype = event["type"]

        if etype == "check_progress":
            self._bar.set_progress(event["done"], event["total"])
        elif etype == "progress":
            self._show_result(event["kind"], event["result"])
            self._bar.set_progress(event["done"], event["total"])
        elif etype == "checked":
            self._show_check(event["report"])
        elif etype == "archived":
            self._show_archive(event["plan"], event["report"])
        elif etype == "prepared":
            self._show_prepared(event["report"])
        elif etype in ("done", "cancelled"):
            self._show_summary(event["reports"], cancelled=etype == "cancelled")
        elif etype == "fatal":
            self._set_idle()
            self._bar.head.configure(text="Stopped")
            self._on_status("✘ Error", _ERROR)
            self._log(f"✘  {event['message']}", "error")

    def _name_of(self, kind: str, stem: str) -> str:
        """A game in the log; with its type when the batch makes more than one."""
        return f"{stem} [{self._forms[kind].title}]" if len(self._making) > 1 else stem

    def _show_result(self, kind: str, result: CoverResult) -> None:
        name = self._name_of(kind, result.stem)
        if result.status == "error":
            self._failed[kind, result.stem] = result.error or ""
            self._bar.failed.configure(text=f"{len(self._failed)} failed")
            self._log(f"✘  {name}: {result.error}", "error")
        else:
            icon = {"ok": "✔", "skip": "⊘", "dry": "◌"}[result.status]
            took = f"  ({result.elapsed:.1f} s)" if result.elapsed else ""
            self._log(f"{icon}  {name}{took}")
        # A cover that failed for one type stays "failed" in the list.
        failed = any((made, result.stem) in self._failed for made in self._making)
        for cover in self._stems.get(result.stem, ()):
            self._covers.set_result(cover, "error" if failed else result.status)

    def _show_check(self, report) -> None:
        self._set_idle()
        self._covers.set_problems({
            Path(path): found[0].split(" (")[0].split(" for ")[0] for path, found in report.problems.items()})
        self._bar.head.configure(text=f"{count_covers(report.total)} checked")
        self._bar.note.configure(text="")
        self._on_status("✔ Checked" if report.clean else "⚠ Checked, see the log", _OK if report.clean else _WARN)
        for line in report.lines():
            self._log(line, "warn" if line.startswith("⚠") else None)

    def _show_summary(self, reports: dict[str, RenderSummary], cancelled: bool) -> None:
        self._set_idle()
        made    = list(reports.values())
        ready   = [f"{r.succeeded} {self._forms[kind].plural}" if len(made) > 1 else str(r.succeeded)
                   for kind, r in reports.items() if r.succeeded]
        skipped = sum(r.skipped for r in made)
        dry     = sum(r.dry for r in made)
        parts   = ([", ".join(ready) + " ready"] if ready else []) + \
                  [f"{n} {what}" for n, what in ((skipped, "skipped"), (dry, "dry run")) if n]
        self._bar.head.configure(text=", ".join(parts) or "Nothing rendered")
        self._bar.note.configure(
            text=f"{sum(r.total for r in made)} in total, {'cancelled' if cancelled else 'finished'} "
                 f"in {clock(sum(r.elapsed_time for r in made))}")
        for kind, report in reports.items():
            title = f"{self._forms[kind].title}: " if len(made) > 1 else ""
            if not report.total:   # the batch could not start: the reasons were not logged yet
                for problem in report.errors:
                    self._log(f"✘  {title}{problem}", "error")
            if report.breaker_tripped:
                self._log(f"⚡ {title}Too many errors: the batch was stopped.", "error")
        if self._failed:
            self._log("Failed:", "error")   # again: the lines above have scrolled away
            for (kind, stem), reason in self._failed.items():
                self._log(f"✘  {self._name_of(kind, stem)}: {reason}", "error")
            self._bar.offer_retry(len(self._failed))
        if cancelled:
            self._on_status("⊘ Cancelled", _WARN)
            return
        self._bar.fill()
        ok = not any(r.errors or r.breaker_tripped for r in made)
        self._on_status("✔ Done" if ok else "✘ Done, with errors", _OK if ok else _ERROR)

    def _show_finished(self, kind: str, stem: str) -> None:
        self._preview_stale = True   # afterwards, back to the cover chosen in the list
        path = self._last_output[kind] / f"{stem}.{self._current_format}"
        try:
            self._preview.show(Image.open(path).convert("RGBA"), Path(stem).name)
        except OSError as exc:
            log.warning("Cannot show %s: %s", path, exc)

    # =========================================================================
    # Config persistence
    # =========================================================================

    def _restore_config(self) -> None:
        """Restore GUI state from the last saved session."""
        cfg = load_config()
        for form in self._forms.values():
            form.restore(cfg)
        if cfg.get("shown_type") in self._forms:
            self._kind = cfg["shown_type"]
        self._preview.set_background(cfg.get("preview_background", ""))

        # Files up to v3.0.8RC keep what is off, not what is on.
        old_off = {
            "use_logo_game":   cfg.get("no_logos") or cfg.get("no_game_logo"),
            "use_logo_top":    cfg.get("no_logos") or cfg.get("no_fixed_logos"),
            "use_logo_bottom": cfg.get("no_logos") or cfg.get("no_fixed_logos"),
        }
        for key, var in self._saved.items():
            value = cfg.get(key, False if old_off.get(key) else None)
            if value is not None:
                var.set(bool(value) if isinstance(var, ctk.BooleanVar) else str(value))
        if self._warp_kernel_var.get() not in WARP_KERNELS:   # config from ≤ v3.0.7RC
            self._warp_kernel_var.set(WARP_KERNELS[0])
        # "3dboxes" was "converted" up to v3.1.0: the first start gives the folder its new name.
        box = self._forms["box"].output
        if (old := Path(box.get())) == _DATA / "output" / "converted" and not old.exists():
            box.set(str(old.with_name("3dboxes")))
        if self._size_var.get() not in SIZES:
            self._size_var.set(SIZES[0])

    def save_config(self) -> None:
        """Merge Control settings into the shared config file (preserves Designer keys)."""
        cfg = load_config()
        cfg |= {key: var.get() for key, var in self._saved.items()}
        for form in self._forms.values():
            form.store(cfg)
        cfg["shown_type"]         = self._kind
        cfg["preview_background"] = self._preview.background
        _save_config_file(cfg)
