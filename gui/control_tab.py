"""
gui/control_tab.py — Box3D Control Center tab
===============================================
Left: profile, folders and covers.  Centre: the box of the chosen cover, drawn
again whenever an option changes, and the batch below it.  Right: the options.
"""
from __future__ import annotations

import logging
import os
import platform
import queue
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from datetime import datetime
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
from core.models import WARP_KERNELS, CoverResult, Profile, RenderOptions  # noqa: E402
from core.pipeline import (                          # noqa: E402
    RenderPipeline, check_covers, profile_logo, render_thumbnail, save_profile_logo, scan_covers,
)
from core.registry import ProfileRegistry            # noqa: E402
from core.version import __version__                  # noqa: E402
from engine.perspective import get_backend_label     # noqa: E402

from .config import load_config, save_config as _save_config_file  # noqa: E402
from .constants import (                             # noqa: E402
    _BG, _PANEL, _PANEL2, _BORDER, _ACCENT, _WARN, _OK, _ERROR, _TEXT, _DIM,
)
from .fonts import F, get_scale, on_scale        # noqa: E402
from .jobs import in_background                  # noqa: E402
from .profile_picker import ProfilePicker            # noqa: E402
from .widgets import (                               # noqa: E402
    CoverList, PreviewPane, ValueSlider, button, dropdown, fitted, row, section, switch, switches,
)

log = logging.getLogger(__name__)

_SAMPLE_COVER = Path(__file__).with_name("sample_cover.webp")   # shown on the profile pictures
_SAMPLE_LOGO  = Path(__file__).with_name("sample_logo.webp")
_IMAGE_TYPES  = [("Images", "*.png *.jpg *.jpeg *.webp *.bmp *.tiff"), ("All files", "*")]


def _clock(seconds: float) -> str:
    """12.3 → ``0:12``; 3725 → ``1:02:05``."""
    minutes, s = divmod(int(seconds), 60)
    hours, m   = divmod(minutes, 60)
    return f"{hours}:{m:02}:{s:02}" if hours else f"{m}:{s:02}"


def _covers(number: int) -> str:
    return f"{number} cover{'' if number == 1 else 's'}"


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
        self._started      = 0.0            # time.monotonic() when the work began
        self._progress     = (0, 0)         # covers done, total
        self._failed: dict[str, str] = {}   # CoverResult.stem → reason; for the retry
        self._current_format  = "webp"
        self._last_output_dir: Path | None = None

        # Profiles
        self._profiles_map: dict[str, Profile]    = {}
        self._skipped:      dict[str, str]        = {}
        self._pictures:     dict[str, Image.Image] = {}
        self._picker: ProfilePicker | None = None

        # Delayed work: started when the user stops typing or sliding
        self._timers: dict[str, str] = {}
        self._stems: dict[str, list[Path]] = {}   # CoverResult.stem → covers in the list
        self._scan_number     = 0           # an older scan of the folders is ignored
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

        for var in (self._covers_var, self._marquees_var):
            var.trace_add("write", self._scan)
        for var in (
            self._marquees_var, self._labels_var, self._names_var, self._blur_var, self._darken_var, self._opacity_var,
            self._cover_fit_var, self._spine_source_var, self._warp_kernel_var, self._output_var,
            *self._rgb_vars, self._spine_art_var, self._spine_title_var, self._shadow_var,
            self._reflection_var, *self._logo_vars.values(),
        ):
            var.trace_add("write", self._request_preview)
        self._start_scan()

    # =========================================================================
    # Variables — the form as text and switches; saved in the config file
    # =========================================================================

    def _make_variables(self) -> None:
        text, flag = ctk.StringVar, ctk.BooleanVar
        self._profile_var  = text()
        self._covers_var   = text(value=str(_DATA / "inputs" / "covers"))
        self._output_var   = text(value=str(_DATA / "output" / "converted"))
        self._marquees_var = text(value=str(_DATA / "inputs" / "marquees"))
        self._labels_var   = text(value=str(_DATA / "inputs" / "labels"))
        self._names_var    = text()

        self._blur_var         = text(value="20")
        self._darken_var       = text(value="auto")   # auto = profile default
        self._opacity_var      = text(value="100")
        self._rgb_vars         = [text(value="1.00") for _ in "RGB"]
        self._cover_fit_var    = text(value="auto")
        self._spine_source_var = text(value="auto")
        self._format_var       = text(value="webp")
        self._warp_kernel_var  = text(value=WARP_KERNELS[0])
        self._workers_var      = text(value="4")

        self._spine_art_var   = flag(value=True)
        self._spine_title_var = flag(value=False)
        self._logo_vars       = {slot: flag(value=True) for slot in ("top", "game", "bottom")}
        self._shadow_var      = flag(value=False)
        self._reflection_var  = flag(value=False)
        self._skip_var        = flag(value=False)
        self._dry_var         = flag(value=False)

        # Key in the config file → variable
        self._saved = {
            "covers_dir":       self._covers_var,
            "output_dir":       self._output_var,
            "marquees_dir":     self._marquees_var,
            "labels_dir":       self._labels_var,
            "title_names":      self._names_var,
            "workers":          self._workers_var,
            "blur":             self._blur_var,
            "spine_darken":     self._darken_var,      # "darken" in old files is just the old default
            "template_opacity": self._opacity_var,
            "fit":              self._cover_fit_var,   # "cover_fit" in old files is just the old default
            "spine_source":     self._spine_source_var,
            "output_format":    self._format_var,
            "warp_kernel":      self._warp_kernel_var,
            "skip_existing":    self._skip_var,
            "dry_run":          self._dry_var,
            "shadow":           self._shadow_var,
            "reflection":       self._reflection_var,
            "spine_title":      self._spine_title_var,
            "spine_art":        self._spine_art_var,
            "use_logo_top":     self._logo_vars["top"],
            "use_logo_game":    self._logo_vars["game"],
            "use_logo_bottom":  self._logo_vars["bottom"],
        }

    # =========================================================================
    # Left: profile, folders, covers
    # =========================================================================

    def _build_left(self, parent: ctk.CTkFrame) -> None:
        left = self._left = ctk.CTkFrame(parent, fg_color=_PANEL, corner_radius=0)
        left.grid(row=0, column=0, sticky="nsew")
        left.pack_propagate(False)

        card = row(section(left, "Profile"))
        self._profile_pic = ctk.CTkLabel(card, text="", width=48, height=60)
        self._profile_pic.pack(side="left")
        button(card, "Change", self._open_picker).pack(side="right")
        names = ctk.CTkFrame(card, fg_color="transparent")
        names.pack(side="left", fill="x", expand=True, padx=8)
        ctk.CTkLabel(names, textvariable=self._profile_var, font=F(13, "bold"), text_color=_TEXT,
                     anchor="w", height=20).pack(fill="x")
        self._profile_info_lbl = ctk.CTkLabel(names, text="", font=F(12), text_color=_DIM,
                                              anchor="w", height=18)
        self._profile_info_lbl.pack(fill="x")

        paths = section(left, "Paths")
        for label, var, browse in [
            ("Covers",     self._covers_var,   self._browse_dir),
            ("Output",     self._output_var,   self._browse_dir),
            ("Marquees",   self._marquees_var, self._browse_dir),
            ("Labels",     self._labels_var,   self._browse_dir),
            ("Names list", self._names_var,    self._browse_names),
        ]:
            line = row(paths)
            ctk.CTkLabel(line, text=label, font=F(12), text_color=_DIM, width=66, anchor="w").pack(side="left")
            button(line, "…", lambda b=browse, v=var: b(v), width=28, height=26).pack(side="right", padx=(6, 0))
            entry = ctk.CTkEntry(line, textvariable=var, height=26, fg_color=_BG, border_color=_BORDER,
                                 border_width=1, text_color=_TEXT, font=F(12))
            entry.pack(side="left", fill="x", expand=True)
            # The end of a long path says more than its beginning.
            entry.bind("<Configure>", lambda _e, e=entry: e.xview_moveto(1), add="+")
            entry.bind("<FocusOut>",  lambda _e, e=entry: e.xview_moveto(1), add="+")

        header = ctk.CTkFrame(left, fg_color="transparent")
        header.pack(fill="x", padx=12, pady=(8, 4))
        ctk.CTkLabel(header, text="Covers", font=F(12, "bold"), text_color=_DIM).pack(side="left")
        self._btn_copy = button(header, "Copy small to…", self._copy_small, height=26)
        self._btn_copy.pack(side="right")
        self._btn_check = button(header, "Check covers", self._start_check, height=26)
        self._btn_check.pack(side="right", padx=6)

        self._covers = CoverList(left, on_select=self._cover_chosen)
        self._covers.pack(fill="both", expand=True, padx=12, pady=(0, 10))

    # =========================================================================
    # Centre: preview, progress, log
    # =========================================================================

    def _build_centre(self, parent: ctk.CTkFrame) -> None:
        centre = ctk.CTkFrame(parent, fg_color=_BG, corner_radius=0)
        centre.grid(row=0, column=1, sticky="nsew")
        centre.grid_rowconfigure(0, weight=1)
        centre.grid_columnconfigure(0, weight=1)

        self._preview = PreviewPane(centre)
        self._preview.grid(row=0, column=0, sticky="nsew", padx=12, pady=12)

        bar = ctk.CTkFrame(centre, fg_color=_PANEL, corner_radius=10)
        bar.grid(row=1, column=0, sticky="ew", padx=12, pady=(0, 12))
        bar.grid_columnconfigure(1, weight=1)

        self._head_lbl = ctk.CTkLabel(bar, text="", font=F(15, "bold"), text_color=_TEXT, height=24)
        self._head_lbl.grid(row=0, column=0, sticky="w", padx=(14, 8), pady=(10, 0))
        self._failed_lbl = ctk.CTkLabel(bar, text="", font=F(15, "bold"), text_color=_ERROR, height=24)
        self._failed_lbl.grid(row=0, column=1, sticky="w", pady=(10, 0))
        self._elapsed_lbl = ctk.CTkLabel(bar, text="", font=F(12), text_color=_DIM, height=18)
        self._elapsed_lbl.grid(row=1, column=0, columnspan=2, sticky="w", padx=14)

        self._bar     = bar
        self._actions = ctk.CTkFrame(bar, fg_color="transparent")
        self._btn_render = ctk.CTkButton(
            self._actions, height=42, width=130, corner_radius=6, font=F(15, "bold"), border_width=1)
        self._btn_render.pack(side="right")
        button(self._actions, "Open output", self._open_output_folder, height=32).pack(side="right", padx=8)
        button(self._actions, "Save log…", self._save_log, height=32).pack(side="right")
        self._btn_retry = button(bar, "", self._retry_failed, height=32)
        self._btn_retry.grid(row=0, column=2, rowspan=2, padx=(0, 14), pady=(10, 0), sticky="e")
        self._btn_retry.grid_remove()
        bar.bind("<Configure>", self._place_actions)

        self._progress_bar = ctk.CTkProgressBar(bar, height=6, progress_color=_ACCENT, fg_color=_BORDER)
        self._progress_bar.set(0)
        self._progress_bar.grid(row=3, column=0, columnspan=4, sticky="ew", padx=14, pady=10)

        self._log_box = ctk.CTkTextbox(
            bar, height=96, fg_color=_BG, text_color=_DIM, border_width=1, border_color=_BORDER,
            corner_radius=6, wrap="none", state="disabled", font=F(12),
        )
        self._log_box.grid(row=4, column=0, columnspan=4, sticky="ew", padx=14, pady=(0, 12))
        self._log_box.tag_config("error", foreground=_ERROR)
        self._log_box.tag_config("warn",  foreground=_WARN)
        self._show_start_button()

    def _place_actions(self, _event: object = None) -> None:
        """Buttons beside the text, or below it when the window is narrow or the text large."""
        scale = ctk.ScalingTracker.get_widget_scaling(self._bar)
        text  = 280 * get_scale() * scale
        if self._btn_retry.winfo_manager():
            text += self._btn_retry.winfo_reqwidth()
        if self._bar.winfo_width() >= self._actions.winfo_reqwidth() + text:
            self._actions.grid(row=0, column=3, rowspan=2, columnspan=1, padx=(0, 14), pady=(10, 0), sticky="e")
        else:
            self._actions.grid(row=2, column=0, rowspan=1, columnspan=4, padx=14, pady=(6, 0), sticky="e")

    def _fit_columns(self) -> None:
        """Wider side columns for larger text."""
        grow = 1 + max(0, get_scale() - 1) * .7
        self._left.configure(width=round(316 * grow))
        self._right.configure(width=round(344 * grow))

    def _show_start_button(self) -> None:
        self._btn_render.configure(
            state="normal", text="Start render", command=self._start_render,
            fg_color=_ACCENT, hover_color="#7df4ff", border_color=_ACCENT, text_color="#06222a")

    # =========================================================================
    # Right: options
    # =========================================================================

    def _build_right(self, parent: ctk.CTkFrame) -> None:
        right = self._right = ctk.CTkScrollableFrame(
            parent, fg_color=_PANEL, corner_radius=0,
            scrollbar_button_color=_BORDER, scrollbar_button_hover_color=_DIM)
        right.grid(row=0, column=2, sticky="nsew")

        card = section(right, "Spine")
        switches(card, ("Spine art", self._spine_art_var), ("Title if no logo", self._spine_title_var))
        ValueSlider(card, "Blur", self._blur_var, 100)
        self._darken = ValueSlider(card, "Darken", self._darken_var, 255, default=self._profile_darken)
        dropdown(row(card), "Source", self._spine_source_var, ["auto", "left", "right", "center"]).pack(fill="x")

        card = section(right, "Spine logos")
        button(card.header, "All on / off", self._toggle_logos, height=20, border_width=0,
               fg_color="transparent", text_color=_ACCENT).pack(side="right")
        self._logo_rows: dict[str, dict] = {}
        for slot, title in [("top", "Top"), ("game", "Game"), ("fallback", "Fallback"), ("bottom", "Bottom")]:
            self._logo_rows[slot] = self._logo_row(card, slot, title)

        card = section(right, "Effects")
        switches(card, ("Shadow", self._shadow_var), ("Reflection", self._reflection_var))
        ValueSlider(card, "Opacity %", self._opacity_var, 100)

        card = section(right, "RGB tint")
        for name, var in zip(("Red", "Green", "Blue"), self._rgb_vars):
            ValueSlider(card, name, var, 5, decimals=2)
            var.trace_add("write", self._update_rgb_swatch)
        line = row(card)
        button(line, "Reset", self._reset_rgb, height=22).pack(side="right")
        self._rgb_hex_lbl = ctk.CTkLabel(line, text="", width=58, font=F(12), text_color=_DIM, height=18)
        self._rgb_hex_lbl.pack(side="right", padx=8)
        self._rgb_swatch = ctk.CTkFrame(line, height=16, corner_radius=4)
        self._rgb_swatch.pack(side="left", fill="x", expand=True)
        self._update_rgb_swatch()

        card = section(right, "Output")
        for pair in [
            (("Format", self._format_var, ["webp", "png"]),
             ("Workers", self._workers_var, ["auto", "1", "2", "4", "8"], True)),
            (("Fit", self._cover_fit_var, ["auto", "stretch", "fit", "crop"]),
             ("Filter", self._warp_kernel_var, list(WARP_KERNELS))),
        ]:
            line = row(card)
            line.grid_columnconfigure((0, 1), weight=1, uniform="pair")
            for column, choice in enumerate(pair):
                dropdown(line, *choice).grid(row=0, column=column, sticky="ew", padx=(0 if column == 0 else 8, 0))
        switches(card, ("Skip existing", self._skip_var), ("Dry run", self._dry_var))

    def _logo_row(self, card: ctk.CTkFrame, slot: str, title: str) -> dict:
        line = row(card)
        if slot in self._logo_vars:
            switch(line, "", self._logo_vars[slot]).pack(side="left")
        else:   # used only when "Game" is on
            ctk.CTkFrame(line, width=38, height=1, fg_color="transparent").pack(side="left")
        picture = ctk.CTkLabel(line, text="none", width=56, height=30, fg_color=_BG, corner_radius=4,
                               font=F(11), text_color=_DIM)
        picture.pack(side="left", padx=(0, 8))
        change = button(line, "Choose…", lambda: self._change_logo(slot), height=26)
        change.pack(side="right")
        names = ctk.CTkFrame(line, fg_color="transparent")
        names.pack(side="left", fill="x", expand=True)
        ctk.CTkLabel(names, text=title, font=F(12), text_color=_TEXT, height=17, anchor="w").pack(fill="x")
        note = ctk.CTkLabel(names, text="", font=F(11), text_color=_DIM, height=15, anchor="w")
        note.pack(fill="x")
        return {"picture": picture, "note": note, "button": change}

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

    @property
    def chosen_cover(self) -> Path | None:
        cover = self._covers.selected
        return Path(self._covers_var.get()) / cover if cover else None

    @property
    def _profile(self) -> Profile | None:
        return self._profiles_map.get(self._profile_var.get())

    def _load_profiles(self, select: str | None = None) -> None:
        wanted = select or self._profile_var.get()
        try:
            registry = ProfileRegistry(str(_PROFILES)).load()
        except Exception as exc:
            self._log(f"⚠  Could not load profiles: {exc}", "warn")
            return
        self._profiles_map = {n: registry.get(n) for n in registry.names()}
        self._skipped      = dict(registry.skipped)
        self._pictures     = {}
        for name, reason in self._skipped.items():
            self._log(f"⚠  Profile {name} cannot be used: {reason}", "warn")
        if self._profiles_map:
            self._select_profile(wanted if wanted in self._profiles_map else next(iter(self._profiles_map)))
        else:
            self._profile_var.set("No profiles found")

    def reload_profiles(self, select: str | None = None) -> None:
        """Public: reload profile list, optionally pre-selecting *select*."""
        self._load_profiles(select=select)

    def _select_profile(self, name: str) -> None:
        self._profile_var.set(name)
        geom = self._profiles_map[name].geometry
        self._profile_info_lbl.configure(text=f"{geom.template_w} × {geom.template_h} px")
        self._darken.refresh()   # "auto" has another value now
        self._covers.set_problems({})   # "small" depends on the profile
        self._load_pictures([name])
        self._refresh_logos()
        self._request_preview()

    def _profile_darken(self) -> float:
        return self._profile.geometry.spine_darken if self._profile else 180

    def _open_picker(self) -> None:
        self.show_picker(self._parent, "Choose the profile", self._select_profile, self._edit_profile)

    def show_picker(self, parent: ctk.CTkFrame, title: str, on_choose: Callable[[str], None],
                    on_edit: Callable[[], None] | None = None) -> None:
        """Cover *parent* with the pictures of all profiles.  The Designer uses it too."""
        def reload() -> None:
            self._picker.close()
            self._load_profiles()
            self.show_picker(parent, title, on_choose, on_edit)

        self._picker = ProfilePicker(
            parent, title, self._profiles_map, self._skipped, self._profile_var.get(),
            on_choose=on_choose, on_edit=on_edit, on_reload=reload)
        for name, image in self._pictures.items():
            self._picker.set_picture(name, image)
        self._load_pictures([n for n in self._profiles_map if n not in self._pictures])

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
                if name == self._profile_var.get():
                    self._profile_pic.configure(image=fitted(image, 48, 60))
                if self._picker is not None and self._picker.winfo_exists():
                    self._picker.set_picture(name, image)
            self._load_pictures(rest)

        if name in self._pictures:
            done(self._pictures[name])
        else:
            logos = {"game": _SAMPLE_LOGO} if profile.geometry.cover_logo else None
            in_background(self._parent, lambda: Image.frombytes(
                "RGBA", *render_thumbnail(profile, _SAMPLE_COVER, 320, logos=logos)), done)

    # =========================================================================
    # Logos of the spine
    # =========================================================================

    def _toggle_logos(self) -> None:
        turn_on = not any(var.get() for var in self._logo_vars.values())
        for var in self._logo_vars.values():
            var.set(turn_on)

    def _refresh_logos(self) -> None:
        """Show which logos the profile has and the marquee of the chosen cover."""
        if self._profile is None:
            return
        marquees = self._covers.marquees
        with_one = sum(m is not None for m in marquees.values())
        for slot, parts in self._logo_rows.items():
            if slot == "game":
                path = marquees.get(self._covers.selected)
                note, action = f"marquee: {with_one} of {len(marquees)}", "Folder…"
            else:
                path = profile_logo(self._profile, "game" if slot == "fallback" else slot)
                empty = "if no marquee" if slot == "fallback" else "no logo yet"
                note, action = ("saved in the profile", "Remove") if path else (empty, "Choose…")
            parts["note"].configure(text=note)
            parts["button"].configure(text=action)
            picture = None
            if path is not None:
                try:
                    with Image.open(path, formats=("PNG", "JPEG", "WEBP", "BMP", "TIFF")) as img:
                        picture = fitted(img.convert("RGBA"), 50, 26)
                except Exception as exc:
                    log.warning("Cannot show %s: %s", path, exc)
            parts["picture"].configure(image=picture or "", text="" if picture else "?" if path else "none")

    def _change_logo(self, slot: str) -> None:
        if slot == "game":
            self._browse_dir(self._marquees_var)
            return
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

    def _update_rgb_swatch(self, *_) -> None:
        # Map multiplier 1.0 → neutral gray, 0.0 → 0, 2.0 → 255
        hex_color = "#" + "".join(f"{min(255, int(v * 128)):02x}" for v in self._rgb_values())
        self._rgb_swatch.configure(fg_color=hex_color)
        self._rgb_hex_lbl.configure(text=hex_color.upper())

    def _reset_rgb(self) -> None:
        for var in self._rgb_vars:
            var.set("1.00")

    def _rgb_values(self) -> list[float]:
        return [float(var.get()) for var in self._rgb_vars]

    def _get_rgb_matrix(self) -> str | None:
        r, g, b = self._rgb_values()
        if r == g == b == 1:
            return None
        return f"{r:.4f} 0 0  0 {g:.4f} 0  0 0 {b:.4f}"

    # =========================================================================
    # Filesystem helpers
    # =========================================================================

    def _browse_dir(self, var: ctk.StringVar) -> None:
        current = var.get()
        initial = current if Path(current).is_dir() else str(Path.home())
        chosen  = filedialog.askdirectory(initialdir=initial)
        if chosen:
            var.set(chosen)

    def _browse_names(self, var: ctk.StringVar) -> None:
        chosen = filedialog.askopenfilename(
            filetypes=[("Names list", "*.xml *.dat"), ("All files", "*")])
        if chosen:
            var.set(chosen)

    def _open_output_folder(self) -> None:
        path   = self._last_output_dir or Path(self._output_var.get())
        if not path.is_dir():
            messagebox.showinfo("Info", f"Directory not found:\n{path}")
            return
        system = platform.system()
        try:
            if system == "Windows":
                os.startfile(str(path))                        # type: ignore[attr-defined]
            elif system == "Darwin":
                subprocess.Popen(["open", str(path)])
            else:
                subprocess.Popen(["xdg-open", str(path)])
        except Exception as exc:
            messagebox.showerror("Error", f"Cannot open folder:\n{exc}")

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
    # Log helpers
    # =========================================================================

    def _log(self, text: str, tag: str | None = None) -> None:
        self._log_box.configure(state="normal")
        self._log_box.insert("end", text + "\n", tag)
        self._log_box.see("end")
        self._log_box.configure(state="disabled")

    def _clear_log(self) -> None:
        self._log_box.configure(state="normal")
        self._log_box.delete("1.0", "end")
        self._log_box.configure(state="disabled")

    def _save_log(self) -> None:
        """Write the messages to a text file; the next batch removes them from the window."""
        now    = datetime.now()
        chosen = filedialog.asksaveasfilename(
            title="Save the log", initialfile=f"box3d-log-{now:%Y-%m-%d-%H%M}.txt",
            defaultextension=".txt", filetypes=[("Text", "*.txt")])
        if not chosen:
            return
        head = f"box3d v{__version__}  ·  {platform.platform()}  ·  {now:%Y-%m-%d %H:%M}\n\n"
        try:
            Path(chosen).write_text(head + self._log_box.get("1.0", "end").strip() + "\n", encoding="utf-8")
        except OSError as exc:
            messagebox.showerror("Log not saved", str(exc))
            return
        self._log(f"✔  Log saved: {chosen}")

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

        def work() -> dict[Path, Path | None]:
            if not covers or not Path(covers).is_dir():
                raise ValueError("Choose the folder with the covers")
            return scan_covers(Path(covers), Path(marquees) if marquees else None)

        def done(answer: object) -> None:
            if number != self._scan_number:
                return
            failed = isinstance(answer, Exception)
            self._covers.set_covers({} if failed else answer)
            self._stems = {}   # two covers can differ only in the extension
            for cover in self._covers.marquees:
                self._stems.setdefault(str(cover.with_suffix("")), []).append(cover)
            if not self._rendering:
                self._head_lbl.configure(text=str(answer) if failed else _covers(len(answer)))
            self._refresh_logos()
            self._request_preview()

        in_background(self._parent, work, done, daemon=True)   # a network folder may not answer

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

    def _build_pipeline(self, only: set[str] | None = None) -> RenderPipeline:
        """Read the form.  Raises ``ValueError`` with a message for the user."""
        profile = self._profile
        if profile is None:
            raise ValueError(f"Profile '{self._profile_var.get()}' not found.")
        covers = self._covers_var.get().strip()
        if not covers:
            raise ValueError("Covers directory cannot be empty.")
        if not Path(covers).is_dir():
            raise ValueError(f"Covers directory does not exist:\n{covers}")
        output = self._output_var.get().strip()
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
        labels   = self._labels_var.get().strip()
        options  = RenderOptions(
            blur_radius      = number(self._blur_var, 0, 100, "Blur must be a number from 0 to 100."),
            darken_alpha     = None if or_profile(self._darken_var) is None else number(
                self._darken_var, 0, 255, "Darken must be 'auto' or a number from 0 to 255."),
            rgb_matrix       = self._get_rgb_matrix(),
            template_opacity = number(self._opacity_var, 0, 100, "Opacity must be a number from 0 to 100.") / 100,
            cover_fit        = or_profile(self._cover_fit_var),      # type: ignore[arg-type]
            spine_source     = or_profile(self._spine_source_var),   # type: ignore[arg-type]
            warp_kernel      = self._warp_kernel_var.get(),          # type: ignore[arg-type]
            no_spine         = not self._spine_art_var.get(),
            shadow           = self._shadow_var.get(),
            reflection       = self._reflection_var.get(),
            spine_title      = self._spine_title_var.get(),
            title_names      = Path(names) if names else None,
            output_format    = self._format_var.get(),               # type: ignore[arg-type]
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
                            for slot in ("top", "bottom") if self._logo_vars[slot].get()},
            marquees_dir = Path(marquees) if marquees else assets,
            labels_dir   = Path(labels) if labels else None,
            no_game_logo = not self._logo_vars["game"].get(),
            only         = only,
        )

    def _start_render(self, only: set[str] | None = None) -> None:
        if self._rendering:
            return
        try:
            pipeline = self._build_pipeline(only)
        except ValueError as exc:
            messagebox.showerror("Error", str(exc))
            return

        self._current_format  = pipeline.options.output_format
        self._last_output_dir = pipeline.output_dir
        self._set_busy("● RENDERING")
        if only is None:   # a retry keeps the results of the other covers
            self._covers.clear_results()
        self._failed = {}
        self._btn_retry.grid_remove()
        self._place_actions()
        self._log(f"▶  Profile: {pipeline.profile.name}  |  Covers: {pipeline.covers_dir}")
        self._log(f"▶  Engine: {get_backend_label(pipeline.options.warp_kernel)}")

        threading.Thread(target=self._run_pipeline, args=(pipeline,)).start()
        self._parent.after(100, self._poll_queue)

    def _retry_failed(self) -> None:
        self._start_render(only=set(self._failed))

    def _run_pipeline(self, pipeline: RenderPipeline) -> None:
        def on_progress(done: int, total: int, result: CoverResult) -> None:
            self._queue.put({"type": "progress", "done": done, "total": total, "result": result})

        try:
            report = pipeline.run(on_progress=on_progress, stop_event=self._cancel_event)
        except Exception as exc:
            self._queue.put({"type": "fatal", "message": str(exc)})
            return
        self._queue.put({"type": "cancelled" if self._cancel_event.is_set() else "done", "report": report})

    def _set_busy(self, status: str) -> None:
        """Reset the progress panel and turn the render button into Cancel."""
        self._rendering = True
        self._cancel_event.clear()
        self._btn_check.configure(state="disabled")
        self._btn_copy.configure(state="disabled")
        self._btn_render.configure(
            state="normal", text="Cancel", command=self._cancel_render,
            fg_color=_PANEL2, hover_color=_BORDER, border_color=_ERROR, text_color=_ERROR)
        self._on_status(status, _WARN)
        self._progress_bar.set(0)
        self._head_lbl.configure(text="Starting…")
        self._failed_lbl.configure(text="")
        self._started  = time.monotonic()
        self._progress = (0, 0)
        self._clear_log()

    def _set_idle(self) -> None:
        self._rendering = False
        self._btn_check.configure(state="normal")
        self._btn_copy.configure(state="normal")
        self._show_start_button()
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

        self._set_busy("● CHECKING")
        self._log(f"▶  Checking covers: {covers}")
        threading.Thread(
            target=self._run_check, args=(self._profile, Path(covers), copy_small),
        ).start()
        self._parent.after(100, self._poll_queue)

    def _run_check(self, profile: Profile, covers_dir: Path, copy_small: Path | None) -> None:
        try:
            report = check_covers(
                covers_dir, profile, stop_event=self._cancel_event, copy_small=copy_small,
                on_progress=lambda done, total: self._queue.put(
                    {"type": "check_progress", "done": done, "total": total}),
            )
        except Exception as exc:
            self._queue.put({"type": "fatal", "message": str(exc)})
            return
        self._queue.put({"type": "checked", "report": report})

    # ── Progress ─────────────────────────────────────────────────────────────

    @property
    def busy(self) -> bool:
        """True during a render or a check."""
        return self._rendering

    def stop(self) -> None:
        """Start no more covers; the ones in progress still finish."""
        self._cancel_event.set()

    def _cancel_render(self) -> None:
        self.stop()
        self._btn_render.configure(state="disabled", text="Cancelling…")
        self._on_status("● CANCELLING…", _WARN)

    def _poll_queue(self) -> None:
        latest: str | None = None
        try:
            while True:
                event = self._queue.get_nowait()
                if event["type"] == "progress" and event["result"].status == "ok":
                    latest = event["result"].stem
                self._handle_event(event)
        except queue.Empty:
            pass
        # Only the latest: reading every box would hold the window back.  None after the
        # end, when the preview goes back to the cover chosen in the list.
        if latest is not None and self._rendering:
            self._show_finished(latest)
        if self._rendering:
            self._show_time()
            self._parent.after(100, self._poll_queue)

    def _show_time(self) -> None:
        """Time since the start and an estimate of what is left."""
        elapsed     = time.monotonic() - self._started
        done, total = self._progress
        text        = _clock(elapsed)
        if 0 < done < total:
            text += f"  ·  about {_clock(elapsed / done * (total - done))} left"
        self._elapsed_lbl.configure(text=text)

    def _set_progress(self, done: int, total: int) -> None:
        self._progress = (done, total)
        self._head_lbl.configure(text=f"{done} / {total}  ·  {int(done / total * 100)}%")
        self._progress_bar.set(done / total)

    def _handle_event(self, event: dict) -> None:
        etype = event["type"]

        if etype == "check_progress":
            self._set_progress(event["done"], event["total"])
        elif etype == "progress":
            self._show_result(event["result"])
            self._set_progress(event["done"], event["total"])
        elif etype == "checked":
            self._show_check(event["report"])
        elif etype in ("done", "cancelled"):
            self._show_summary(event["report"], cancelled=etype == "cancelled")
        elif etype == "fatal":
            self._set_idle()
            self._head_lbl.configure(text="Stopped")
            self._on_status("● ERROR", _ERROR)
            self._log(f"✘  {event['message']}", "error")

    def _show_result(self, result: CoverResult) -> None:
        if result.status == "error":
            self._failed[result.stem] = result.error or ""
            self._failed_lbl.configure(text=f"{len(self._failed)} failed")
            self._log(f"✘  {result.stem}: {result.error}", "error")
        else:
            icon = {"ok": "✔", "skip": "⊘", "dry": "◌"}[result.status]
            took = f"  ({result.elapsed:.1f} s)" if result.elapsed else ""
            self._log(f"{icon}  {result.stem}{took}")
        for cover in self._stems.get(result.stem, ()):
            self._covers.set_result(cover, result.status)

    def _show_check(self, report) -> None:
        self._set_idle()
        self._covers.set_problems({
            Path(path): found[0].split(" (")[0].split(" for ")[0] for path, found in report.problems.items()})
        self._head_lbl.configure(text=f"{_covers(report.total)} checked")
        self._elapsed_lbl.configure(text="")
        self._on_status("● CHECKED" if report.clean else "● CHECKED (SEE LOG)", _OK if report.clean else _WARN)
        for line in report.lines():
            self._log(line, "warn" if line.startswith("⚠") else None)

    def _show_summary(self, report, cancelled: bool) -> None:
        self._set_idle()
        parts = [f"{n} {what}" for n, what in [
            (report.succeeded, "ready"), (report.skipped, "skipped"), (report.dry, "dry run")] if n]
        self._head_lbl.configure(text=", ".join(parts) or "Nothing rendered")
        self._elapsed_lbl.configure(
            text=f"{report.total} in total, {'cancelled' if cancelled else 'finished'} "
                 f"in {_clock(report.elapsed_time)}")
        if not report.total:   # the batch could not start: the reasons were not logged yet
            for problem in report.errors:
                self._log(f"✘  {problem}", "error")
        if report.breaker_tripped:
            self._log("⚡ Too many errors: the batch was stopped.", "error")
        if self._failed:
            self._log("Failed:", "error")   # again: the lines above have scrolled away
            for stem, reason in self._failed.items():
                self._log(f"✘  {stem}: {reason}", "error")
            self._btn_retry.configure(text=f"Retry failed ({len(self._failed)})")
            self._btn_retry.grid()
            self._bar.update_idletasks()
            self._place_actions()
        if cancelled:
            self._on_status("● CANCELLED", _WARN)
            return
        self._progress_bar.set(1.0)
        ok = not report.errors and not report.breaker_tripped
        self._on_status("● DONE" if ok else "● DONE (ERRORS)", _OK if ok else _ERROR)

    def _show_finished(self, stem: str) -> None:
        self._preview_stale = True   # afterwards, back to the cover chosen in the list
        path = self._last_output_dir / f"{stem}.{self._current_format}"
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
        self._profile_var.set(cfg.get("last_profile", ""))
        self._preview.set_background(cfg.get("preview_background", ""))

        # Files up to v3.0.8RC keep what is off, not what is on.
        old_off = {
            "spine_art":       cfg.get("no_spine"),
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
        for channel, var in zip("rgb", self._rgb_vars):
            try:
                var.set(f"{min(max(float(cfg[f'rgb_{channel}']), 0), 5):.2f}")
            except (KeyError, TypeError, ValueError):
                pass

    def save_config(self) -> None:
        """Merge Control settings into the shared config file (preserves Designer keys)."""
        cfg = load_config()
        cfg |= {key: var.get() for key, var in self._saved.items()}
        cfg |= {f"rgb_{c}": v for c, v in zip("rgb", self._rgb_values())}
        cfg["last_profile"]       = self._profile_var.get()
        cfg["preview_background"] = self._preview.background
        _save_config_file(cfg)
