"""
gui/control_tab.py — Box3D Control Center tab
===============================================
Batch-render UI: profile selector, path config, options, progress log,
and live preview panel.  Extracted from the original monolithic app.py so
that the Designer tab can live alongside without file-size concerns.
"""
from __future__ import annotations

import io
import logging
import os
import platform
import queue
import subprocess
import sys
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox
from typing import Callable

import customtkinter as ctk
from PIL import Image, ImageTk

# ── Path bootstrap (works from installed package and `python -m`) ─────────────
_ROOT = Path(__file__).parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from cli.bootstrap import _DATA, _PROFILES          # noqa: E402
from cli.diagnostics import imagemagick_error, write_imagemagick_diagnostic  # noqa: E402
from cli.utils import auto_logo as _auto_logo        # noqa: E402
from core.models import WARP_KERNELS, RenderOptions  # noqa: E402
from core.pipeline import RenderPipeline, check_covers, missing_marquees  # noqa: E402
from core.registry import ProfileRegistry            # noqa: E402
from engine.perspective import get_backend_label     # noqa: E402

from .config import load_config, save_config as _save_config_file  # noqa: E402
from .constants import (                             # noqa: E402
    _BG, _PANEL, _PANEL2, _BORDER,
    _ACCENT, _ACCENT2, _WARN, _OK, _ERROR, _TEXT, _DIM,
)
from .fonts import F                                 # noqa: E402

log = logging.getLogger(__name__)


def _clock(seconds: float) -> str:
    """12.3 → ``0:12``; 3725 → ``1:02:05``."""
    minutes, s = divmod(int(seconds), 60)
    hours, m   = divmod(minutes, 60)
    return f"{hours}:{m:02}:{s:02}" if hours else f"{m}:{s:02}"


class ControlTab:
    """Control Center tab — builds its UI inside the given *parent* frame."""

    def __init__(
        self,
        parent: ctk.CTkFrame,
        on_status_change: Callable[[str, str], None] | None = None,
    ) -> None:
        self._parent          = parent
        self._on_status       = on_status_change or (lambda t, c: None)

        # Runtime state
        self._rendering        = False
        self._cancel_event     = threading.Event()
        self._queue: queue.Queue[dict] = queue.Queue()
        self._started      = 0.0            # time.monotonic() when the work began
        self._progress     = (0, 0)         # covers done, total
        self._scan_timer:  str | None         = None
        self._scan_result: queue.Queue | None = None
        self._profiles_map:   dict    = {}
        self._current_format  = "webp"
        self._last_output_dir: Path | None = None
        self._preview_ctk_img = None
        self._preview_full: Image.Image | None = None

        # 3-column layout inside the tab frame
        parent.grid_columnconfigure(0, weight=0, minsize=340)
        parent.grid_columnconfigure(1, weight=1)
        parent.grid_columnconfigure(2, weight=0, minsize=290)
        parent.grid_rowconfigure(0, weight=1)

        self._build_config_panel(parent)
        self._build_progress_panel(parent)
        self._build_preview_panel(parent)
        self._load_profiles()
        self._restore_config()

        self._covers_var.trace_add("write", self._scan_marquee_coverage)
        self._marquees_var.trace_add("write", self._scan_marquee_coverage)

        self._run_startup_diagnostic()

    # =========================================================================
    # UI construction
    # =========================================================================

    def _build_config_panel(self, parent: ctk.CTkFrame) -> None:
        self._cfg = ctk.CTkScrollableFrame(
            parent, fg_color=_PANEL, corner_radius=0, width=340,
        )
        self._cfg.grid(row=0, column=0, sticky="nsew")
        self._cfg.grid_columnconfigure(0, weight=1)

        r = 0

        # ── Render button (top of sidebar) ────────────────────────────────────
        self._btn_render = ctk.CTkButton(
            self._cfg, text="▶  START RENDER",
            height=44, corner_radius=6,
            fg_color="transparent", border_color=_ACCENT, border_width=1,
            text_color=_ACCENT, hover_color=_PANEL2,
            font=F(13, "bold"),
            command=self._start_render,
        )
        self._btn_render.grid(row=r, column=0, sticky="ew", padx=12, pady=(12, 8))
        r += 1

        check_row = ctk.CTkFrame(self._cfg, fg_color="transparent")
        check_row.grid(row=r, column=0, sticky="ew", padx=12, pady=(0, 8))
        check_row.grid_columnconfigure(1, weight=1)
        r += 1
        self._btn_check = ctk.CTkButton(
            check_row, text="🔍  Check covers",
            height=30, corner_radius=6,
            fg_color="transparent", border_color=_BORDER, border_width=1,
            text_color=_TEXT, hover_color=_PANEL2,
            font=F(12),
            command=self._start_check,
        )
        self._btn_check.grid(row=0, column=0, sticky="w")
        self._small_entry = ctk.CTkEntry(
            check_row, height=30, placeholder_text="copy small covers to…",
            fg_color=_PANEL2, border_color=_BORDER, text_color=_TEXT, font=F(12),
        )
        self._small_entry.grid(row=0, column=1, sticky="ew", padx=(8, 0))

        test_row = ctk.CTkFrame(self._cfg, fg_color="transparent")
        test_row.grid(row=r, column=0, sticky="ew", padx=12, pady=(0, 8))
        test_row.grid_columnconfigure(1, weight=1)
        r += 1
        self._btn_test = ctk.CTkButton(
            test_row, text="🖼  Test one cover",
            height=30, corner_radius=6,
            fg_color="transparent", border_color=_BORDER, border_width=1,
            text_color=_TEXT, hover_color=_PANEL2,
            font=F(12),
            command=self._start_test,
        )
        self._btn_test.grid(row=0, column=0, sticky="w")
        self._test_entry = ctk.CTkEntry(
            test_row, height=30, placeholder_text="first cover",
            fg_color=_PANEL2, border_color=_BORDER, text_color=_TEXT, font=F(12),
        )
        self._test_entry.grid(row=0, column=1, sticky="ew", padx=(8, 0))

        # ── Profile ──────────────────────────────────────────────────────────
        r = self._heading(self._cfg, "▸ PROFILE", r)

        self._profile_var = ctk.StringVar(value="Loading…")
        profile_row = ctk.CTkFrame(self._cfg, fg_color="transparent")
        profile_row.grid(row=r, column=0, sticky="ew", padx=12, pady=(0, 4))
        profile_row.grid_columnconfigure(0, weight=1)
        r += 1

        self._profile_combo = ctk.CTkComboBox(
            profile_row,
            variable=self._profile_var,
            values=[],
            command=self._on_profile_change,
            state="readonly",
            fg_color=_BG, button_color=_BORDER, border_color=_BORDER,
            text_color=_TEXT, dropdown_fg_color=_PANEL2,
            font=F(12),
        )
        self._profile_combo.grid(row=0, column=0, sticky="ew", padx=(0, 4))

        self._btn_reload = ctk.CTkButton(
            profile_row, text="↻", width=32, height=28,
            fg_color="transparent", border_color=_BORDER, border_width=1,
            text_color=_DIM, hover_color=_PANEL2,
            font=F(13),
            command=self._load_profiles,
        )
        self._btn_reload.grid(row=0, column=1)

        self._profile_info_lbl = ctk.CTkLabel(
            self._cfg, text="",
            font=F(10), text_color=_DIM,
        )
        self._profile_info_lbl.grid(row=r, column=0, sticky="w", padx=14, pady=(0, 8))
        r += 1

        # ── Paths ─────────────────────────────────────────────────────────────
        r = self._heading(self._cfg, "▸ PATHS", r)

        self._covers_var   = ctk.StringVar(value=str(_DATA / "inputs" / "covers"))
        self._output_var   = ctk.StringVar(value=str(_DATA / "output" / "converted"))
        self._marquees_var = ctk.StringVar(value=str(_DATA / "inputs" / "marquees"))
        self._names_var    = ctk.StringVar(value="")

        r = self._path_field(self._cfg, "Covers directory *",          self._covers_var,   r)
        r = self._path_field(self._cfg, "Output directory *",          self._output_var,   r)
        r = self._path_field(self._cfg, "Marquees directory (optional)", self._marquees_var, r)
        r = self._path_field(self._cfg, "Names list for the spine title (gamelist.xml / DAT)",
                             self._names_var, r, browse=self._browse_names)

        # ── Options ───────────────────────────────────────────────────────────
        r = self._heading(self._cfg, "▸ OPTIONS", r)

        num_frame = ctk.CTkFrame(self._cfg, fg_color="transparent")
        num_frame.grid(row=r, column=0, sticky="ew", padx=12, pady=(0, 8))
        num_frame.grid_columnconfigure((0, 1, 2, 3), weight=1)
        r += 1

        self._workers_var          = ctk.StringVar(value="4")
        self._blur_var             = ctk.StringVar(value="20")
        self._darken_var           = ctk.StringVar(value="auto")   # auto = profile default
        self._template_opacity_var = ctk.StringVar(value="100")

        for col, (lbl, var) in enumerate([
            ("Workers",  self._workers_var),
            ("Blur",     self._blur_var),
            ("Darken",   self._darken_var),
            ("Opacity%", self._template_opacity_var),
        ]):
            f = ctk.CTkFrame(num_frame, fg_color="transparent")
            f.grid(row=0, column=col, sticky="ew", padx=3)
            ctk.CTkLabel(f, text=lbl, font=F(10), text_color=_DIM).pack(anchor="w")
            ctk.CTkEntry(
                f, textvariable=var, width=72,
                fg_color=_BG, border_color=_BORDER, text_color=_TEXT,
                font=F(12),
            ).pack(fill="x")

        sel_frame = ctk.CTkFrame(self._cfg, fg_color="transparent")
        sel_frame.grid(row=r, column=0, sticky="ew", padx=12, pady=(0, 8))
        sel_frame.grid_columnconfigure((0, 1), weight=1)
        r += 1

        self._cover_fit_var    = ctk.StringVar(value="auto")   # auto = profile default
        self._spine_source_var = ctk.StringVar(value="auto")
        self._format_var       = ctk.StringVar(value="webp")
        self._warp_kernel_var  = ctk.StringVar(value=WARP_KERNELS[0])

        for i, (lbl, var, vals) in enumerate([
            ("Cover fit",    self._cover_fit_var,    ["auto", "stretch", "fit", "crop"]),
            ("Spine source", self._spine_source_var, ["auto", "left", "right", "center"]),
            ("Format",       self._format_var,       ["webp", "png"]),
            ("Warp kernel",  self._warp_kernel_var,  list(WARP_KERNELS)),
        ]):
            f = ctk.CTkFrame(sel_frame, fg_color="transparent")
            f.grid(row=i // 2, column=i % 2, sticky="ew", padx=3)   # two by two: names fit
            ctk.CTkLabel(f, text=lbl, font=F(10), text_color=_DIM).pack(anchor="w")
            ctk.CTkComboBox(
                f, variable=var, values=vals, width=88, state="readonly",
                fg_color=_BG, button_color=_BORDER, border_color=_BORDER,
                text_color=_TEXT, dropdown_fg_color=_PANEL2,
                font=F(11),
            ).pack(fill="x")

        # ── RGB Tint ──────────────────────────────────────────────────────────
        r = self._heading(self._cfg, "▸ RGB TINT  (1.00 = neutral, max 5.00)", r)

        self._rgb_r = ctk.DoubleVar(value=1.0)
        self._rgb_g = ctk.DoubleVar(value=1.0)
        self._rgb_b = ctk.DoubleVar(value=1.0)

        rgb_frame = ctk.CTkFrame(self._cfg, fg_color=_PANEL2, corner_radius=6)
        rgb_frame.grid(row=r, column=0, sticky="ew", padx=12, pady=(0, 4))
        rgb_frame.grid_columnconfigure(1, weight=1)
        r += 1

        self._rgb_entries: dict[str, ctk.CTkEntry] = {}
        for i, (ch, var, color) in enumerate([
            ("R", self._rgb_r, "#ff6b6b"),
            ("G", self._rgb_g, "#6bff8a"),
            ("B", self._rgb_b, "#6bb8ff"),
        ]):
            ctk.CTkLabel(
                rgb_frame, text=ch, width=18,
                font=F(12, "bold"),
                text_color=color,
            ).grid(row=i, column=0, padx=(10, 4), pady=4, sticky="w")
            ctk.CTkSlider(
                rgb_frame, variable=var,
                from_=0.0, to=5.0, number_of_steps=100,
                button_color=_ACCENT, button_hover_color=_ACCENT2,
                progress_color=_ACCENT, fg_color=_BORDER,
                command=lambda _, c=ch: self._on_rgb_slide(c),
            ).grid(row=i, column=1, sticky="ew", padx=(0, 6), pady=4)
            entry = ctk.CTkEntry(
                rgb_frame, width=52,
                fg_color=_BG, border_color=_BORDER, text_color=_TEXT,
                font=F(11),
                justify="center",
            )
            entry.insert(0, "1.00")
            entry.grid(row=i, column=2, padx=(0, 10), pady=4)
            entry.bind("<Return>",   lambda e, c=ch: self._on_rgb_entry(c))
            entry.bind("<FocusOut>", lambda e, c=ch: self._on_rgb_entry(c))
            self._rgb_entries[ch] = entry

        # ── Colour swatch ─────────────────────────────────────────────────────
        swatch_row = ctk.CTkFrame(rgb_frame, fg_color="transparent")
        swatch_row.grid(row=3, column=0, columnspan=3, sticky="ew",
                        padx=10, pady=(2, 8))
        swatch_row.grid_columnconfigure(0, weight=1)

        self._rgb_swatch = ctk.CTkFrame(
            swatch_row, height=22, corner_radius=4, fg_color="#808080",
        )
        self._rgb_swatch.grid(row=0, column=0, sticky="ew", padx=(0, 8))
        self._rgb_swatch.grid_propagate(False)

        self._rgb_hex_lbl = ctk.CTkLabel(
            swatch_row, text="#808080", width=58,
            font=F(10), text_color=_DIM,
        )
        self._rgb_hex_lbl.grid(row=0, column=1)

        ctk.CTkButton(
            self._cfg, text="↺ Reset to neutral",
            height=26, corner_radius=4,
            fg_color="transparent", border_color=_BORDER, border_width=1,
            text_color=_DIM, hover_color=_PANEL2,
            font=F(10),
            command=self._reset_rgb,
        ).grid(row=r, column=0, sticky="w", padx=12, pady=(0, 10))
        r += 1

        # ── Flags ─────────────────────────────────────────────────────────────
        r = self._heading(self._cfg, "▸ FLAGS", r)

        self._skip_var          = ctk.BooleanVar(value=False)
        self._dry_var           = ctk.BooleanVar(value=False)
        self._no_logos_var      = ctk.BooleanVar(value=False)
        self._no_game_logo_var  = ctk.BooleanVar(value=False)
        self._no_fixed_logos_var = ctk.BooleanVar(value=False)
        self._no_spine_var      = ctk.BooleanVar(value=False)
        self._shadow_var        = ctk.BooleanVar(value=False)
        self._reflection_var    = ctk.BooleanVar(value=False)
        self._spine_title_var   = ctk.BooleanVar(value=False)

        flags_frame = ctk.CTkFrame(self._cfg, fg_color="transparent")
        flags_frame.grid(row=r, column=0, sticky="ew", padx=12, pady=(0, 12))
        r += 1

        for text, var in [
            ("Skip existing",   self._skip_var),
            ("Dry run",         self._dry_var),
            ("No logos (all)",  self._no_logos_var),
            ("No game logo",    self._no_game_logo_var),
            ("No fixed logos",  self._no_fixed_logos_var),
            ("No spine",        self._no_spine_var),
            ("Shadow",          self._shadow_var),
            ("Reflection",      self._reflection_var),
            ("Spine title (no logo)", self._spine_title_var),
        ]:
            ctk.CTkCheckBox(
                flags_frame, text=text, variable=var,
                checkbox_width=16, checkbox_height=16,
                checkmark_color=_BG, fg_color=_ACCENT,
                hover_color=_ACCENT2, border_color=_BORDER,
                text_color=_TEXT, font=F(12),
            ).pack(anchor="w", pady=3)


    def _build_progress_panel(self, parent: ctk.CTkFrame) -> None:
        self._centre = ctk.CTkFrame(parent, fg_color=_BG, corner_radius=0)
        self._centre.grid(row=0, column=1, sticky="nsew")
        self._centre.grid_columnconfigure(0, weight=1)
        self._centre.grid_rowconfigure(2, weight=1)

        meta_card = ctk.CTkFrame(self._centre, fg_color=_PANEL2, corner_radius=6)
        meta_card.grid(row=0, column=0, sticky="ew", padx=12, pady=(12, 6))
        meta_card.grid_columnconfigure(1, weight=1)

        self._prog_meta_lbl = ctk.CTkLabel(
            meta_card, text="0 / —  ·  0%",
            font=F(12), text_color=_DIM,
        )
        self._prog_meta_lbl.grid(row=0, column=0, padx=12, pady=8, sticky="w")

        self._elapsed_lbl = ctk.CTkLabel(
            meta_card, text="",
            font=F(11), text_color=_DIM,
        )
        self._elapsed_lbl.grid(row=0, column=2, padx=12, pady=8, sticky="e")

        self._progress_bar = ctk.CTkProgressBar(
            self._centre, progress_color=_ACCENT, fg_color=_PANEL2,
            corner_radius=20, height=10,
        )
        self._progress_bar.set(0)
        self._progress_bar.grid(row=1, column=0, sticky="ew", padx=12, pady=(0, 8))

        self._log_box = ctk.CTkTextbox(
            self._centre,
            fg_color=_PANEL2, text_color=_DIM,
            font=F(11),
            corner_radius=6, wrap="none", state="disabled",
        )
        self._log_box.grid(row=2, column=0, sticky="nsew", padx=12, pady=(0, 12))

    def _build_preview_panel(self, parent: ctk.CTkFrame) -> None:
        self._right = ctk.CTkScrollableFrame(
            parent, fg_color=_PANEL, corner_radius=0, width=290,
        )
        self._right.grid(row=0, column=2, sticky="nsew")
        self._right.grid_columnconfigure(0, weight=1)

        r = 0
        r = self._heading(self._right, "▸ ACTIVE PROFILE", r)

        self._prev_name_lbl = ctk.CTkLabel(
            self._right, text="—",
            font=F(15, "bold"),
            text_color=_ACCENT,
        )
        self._prev_name_lbl.grid(row=r, column=0, sticky="w", padx=12, pady=(0, 2))
        r += 1

        self._prev_dims_lbl = ctk.CTkLabel(
            self._right, text="",
            font=F(10), text_color=_DIM,
        )
        self._prev_dims_lbl.grid(row=r, column=0, sticky="w", padx=12, pady=(0, 10))
        r += 1

        self._tmpl_img_lbl = ctk.CTkLabel(self._right, text="")
        self._tmpl_img_lbl.grid(row=r, column=0, padx=12, pady=(0, 12))
        r += 1

        r = self._heading(self._right, "▸ LAST RENDER", r)

        self._prev_idle_lbl = ctk.CTkLabel(
            self._right,
            text="No image yet.\nStart a render to see\na preview here.",
            font=F(11), text_color=_DIM, justify="center",
        )
        self._prev_idle_lbl.grid(row=r, column=0, padx=12, pady=20)
        r += 1

        self._prev_img_lbl = ctk.CTkLabel(self._right, text="", cursor="hand2")
        self._prev_img_lbl.bind("<Button-1>", self._enlarge_preview)
        self._prev_img_lbl.grid(row=r, column=0, padx=12, pady=(0, 4))
        self._prev_img_lbl.grid_remove()
        r += 1

        self._prev_err_lbl = ctk.CTkLabel(
            self._right, text="",
            font=F(9), text_color=_ERROR,
        )
        self._prev_err_lbl.grid(row=r, column=0, padx=12, pady=(0, 4))
        self._prev_err_lbl.grid_remove()
        r += 1

        self._prev_stem_lbl = ctk.CTkLabel(
            self._right, text="",
            font=F(9), text_color=_DIM,
        )
        self._prev_stem_lbl.grid(row=r, column=0, padx=12, pady=(0, 12))
        r += 1

        ctk.CTkButton(
            self._right, text="📂  Open Output Folder",
            height=30, corner_radius=6,
            fg_color="transparent", border_color=_BORDER, border_width=1,
            text_color=_DIM, hover_color=_PANEL2,
            font=F(10),
            command=self._open_output_folder,
        ).grid(row=r, column=0, sticky="ew", padx=12, pady=(0, 12))
        r += 1

        # ── Marquee coverage ─────────────────────────────────────────────────
        r = self._heading(self._right, "▸ MARQUEE COVERAGE", r)

        self._marq_summary_lbl = ctk.CTkLabel(
            self._right, text="—",
            font=F(10), text_color=_DIM,
            justify="left",
        )
        self._marq_summary_lbl.grid(row=r, column=0, sticky="w", padx=12, pady=(0, 4))
        r += 1

        self._marq_detail_box = ctk.CTkTextbox(
            self._right, height=80, fg_color=_PANEL2,
            text_color=_DIM, font=F(9),
            corner_radius=4, state="disabled",
        )
        self._marq_detail_box.grid(row=r, column=0, sticky="ew", padx=12, pady=(0, 12))

    # =========================================================================
    # Layout helpers
    # =========================================================================

    def _heading(self, parent: ctk.CTkBaseClass, text: str, row: int) -> int:
        ctk.CTkLabel(
            parent, text=text,
            font=F(9), text_color=_DIM,
        ).grid(row=row, column=0, sticky="w", padx=12, pady=(10, 4))
        return row + 1

    def _path_field(
        self, parent: ctk.CTkBaseClass, label: str, var: ctk.StringVar, row: int,
        browse: Callable[[ctk.StringVar], None] | None = None,
    ) -> int:
        ctk.CTkLabel(
            parent, text=label, font=F(10), text_color=_DIM,
        ).grid(row=row, column=0, sticky="w", padx=14, pady=(0, 2))
        row += 1

        frame = ctk.CTkFrame(parent, fg_color="transparent")
        frame.grid(row=row, column=0, sticky="ew", padx=12, pady=(0, 8))
        frame.grid_columnconfigure(0, weight=1)
        row += 1

        ctk.CTkEntry(
            frame, textvariable=var,
            fg_color=_BG, border_color=_BORDER, text_color=_TEXT,
            font=F(11),
        ).grid(row=0, column=0, sticky="ew", padx=(0, 4))

        ctk.CTkButton(
            frame, text="📂", width=32, height=28,
            fg_color=_PANEL2, hover_color=_PANEL,
            border_color=_BORDER, border_width=1,
            text_color=_TEXT, font=F(13),
            command=lambda: (browse or self._browse_dir)(var),
        ).grid(row=0, column=1)

        return row

    # =========================================================================
    # Profiles
    # =========================================================================

    def _load_profiles(self, select: str | None = None) -> None:
        prev = select or self._profile_var.get()
        if hasattr(self, "_btn_reload"):
            self._btn_reload.configure(text="↻…", state="disabled")
        try:
            registry = ProfileRegistry(str(_PROFILES)).load()
            names    = registry.names()
            self._profiles_map = {n: registry.get(n) for n in names}
            self._profile_combo.configure(values=names)
            for name, reason in registry.skipped.items():
                self._log(f"⚠  Profile {name} cannot be used: {reason}")
            if names:
                target = prev if prev in names else names[0]
                self._profile_var.set(target)
                self._on_profile_change(target)
            else:
                self._profile_var.set("No profiles found")
        except Exception as exc:
            self._log(f"⚠  Could not load profiles: {exc}")
            self._profile_var.set("Error loading profiles")
        finally:
            if hasattr(self, "_btn_reload"):
                self._parent.after(
                    500,
                    lambda: self._btn_reload.configure(text="↻", state="normal"),
                )

    def reload_profiles(self, select: str | None = None) -> None:
        """Public: reload profile list, optionally pre-selecting *select*."""
        self._load_profiles(select=select)

    def _on_profile_change(self, name: str) -> None:
        p    = self._profiles_map.get(name)
        dims = f"{p.geometry.template_w} × {p.geometry.template_h} px" if p else ""
        self._profile_info_lbl.configure(text=dims)
        self._prev_name_lbl.configure(text=name or "—")
        self._prev_dims_lbl.configure(text=dims)
        if p:
            self._load_template_thumbnail(p.template_path)
        self._scan_marquee_coverage()

    def _load_template_thumbnail(self, path: Path) -> None:
        if not path.is_file():
            return
        try:
            img     = Image.open(path).convert("RGBA")
            img.thumbnail((256, 160), Image.LANCZOS)
            ctk_img = ctk.CTkImage(light_image=img, dark_image=img, size=img.size)
            self._tmpl_img_lbl.configure(image=ctk_img)
            self._tmpl_img_lbl._ctk_image = ctk_img
        except Exception as exc:
            log.warning("Template thumbnail failed for %s: %s", path, exc)

    # =========================================================================
    # RGB tint helpers
    # =========================================================================

    def _on_rgb_slide(self, channel: str) -> None:
        val = {"R": self._rgb_r, "G": self._rgb_g, "B": self._rgb_b}[channel].get()
        entry = self._rgb_entries[channel]
        entry.delete(0, "end")
        entry.insert(0, f"{val:.2f}")
        self._update_rgb_swatch()

    def _on_rgb_entry(self, channel: str) -> None:
        var = {"R": self._rgb_r, "G": self._rgb_g, "B": self._rgb_b}[channel]
        entry = self._rgb_entries[channel]
        try:
            val = float(entry.get().replace(",", "."))
            val = max(0.0, min(5.0, val))
            var.set(val)
            entry.delete(0, "end")
            entry.insert(0, f"{val:.2f}")
        except ValueError:
            # Restore current slider value if input is invalid
            entry.delete(0, "end")
            entry.insert(0, f"{var.get():.2f}")
        self._update_rgb_swatch()

    def _update_rgb_swatch(self) -> None:
        r, g, b = self._rgb_r.get(), self._rgb_g.get(), self._rgb_b.get()
        # Map multiplier 1.0 → 128 (neutral gray), 0.0 → 0, 2.0 → 255
        ri = min(255, int(r * 127.5))
        gi = min(255, int(g * 127.5))
        bi = min(255, int(b * 127.5))
        hex_color = f"#{ri:02x}{gi:02x}{bi:02x}"
        self._rgb_swatch.configure(fg_color=hex_color)
        self._rgb_hex_lbl.configure(text=hex_color.upper())

    def _reset_rgb(self) -> None:
        for ch, var in [("R", self._rgb_r), ("G", self._rgb_g), ("B", self._rgb_b)]:
            var.set(1.0)
            entry = self._rgb_entries[ch]
            entry.delete(0, "end")
            entry.insert(0, "1.00")
        self._update_rgb_swatch()

    def _get_rgb_matrix(self) -> str | None:
        r, g, b = self._rgb_r.get(), self._rgb_g.get(), self._rgb_b.get()
        if abs(r - 1.0) < 0.01 and abs(g - 1.0) < 0.01 and abs(b - 1.0) < 0.01:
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

    def _log(self, text: str) -> None:
        self._log_box.configure(state="normal")
        self._log_box.insert("end", text + "\n")
        self._log_box.see("end")
        self._log_box.configure(state="disabled")

    def _clear_log(self) -> None:
        self._log_box.configure(state="normal")
        self._log_box.delete("1.0", "end")
        self._log_box.configure(state="disabled")

    # =========================================================================
    # Render
    # =========================================================================

    def _build_pipeline(self) -> RenderPipeline | None:
        """Read the form.  Shows a message and returns ``None`` when a value is wrong."""
        profile_name = self._profile_var.get()
        profile      = self._profiles_map.get(profile_name)
        if profile is None:
            messagebox.showerror("Error", f"Profile '{profile_name}' not found.")
            return None

        covers_str = self._covers_var.get().strip()
        output_str = self._output_var.get().strip()

        if not covers_str:
            messagebox.showerror("Error", "Covers directory cannot be empty.")
            return None

        covers_dir = Path(covers_str)
        output_dir = Path(output_str)

        if not covers_dir.is_dir():
            messagebox.showerror("Error", f"Covers directory does not exist:\n{covers_dir}")
            return None

        # F-09: parse each numeric field independently with field-specific messages
        workers_raw = self._workers_var.get().strip()
        try:
            workers = os.cpu_count() or 1 if workers_raw == "auto" else int(workers_raw or 4)
            if workers < 1:
                raise ValueError
        except ValueError:
            messagebox.showerror("Error", "Workers must be a positive integer or 'auto'.")
            return None

        try:
            blur = int(self._blur_var.get() or 20)
            if not (0 <= blur <= 100):
                raise ValueError
        except ValueError:
            messagebox.showerror("Error", "Blur radius must be an integer between 0 and 100.")
            return None

        try:
            darken_raw = self._darken_var.get().strip()
            darken     = None if darken_raw in ("", "auto") else int(darken_raw)
            if darken is not None and not (0 <= darken <= 255):
                raise ValueError
        except ValueError:
            messagebox.showerror("Error", "Darken alpha must be an integer between 0 and 255, or 'auto' for the profile default.")
            return None

        try:
            opacity_pct = int(self._template_opacity_var.get() or 100)
            if not (0 <= opacity_pct <= 100):
                raise ValueError
            template_opacity = opacity_pct / 100.0
        except ValueError:
            messagebox.showerror("Error", "Opacity must be an integer between 0 and 100.")
            return None

        def _or_profile(var: ctk.StringVar) -> str | None:
            return None if var.get() in ("", "auto") else var.get()

        options = RenderOptions(
            blur_radius      = blur,
            darken_alpha     = darken,
            rgb_matrix       = self._get_rgb_matrix(),
            template_opacity = template_opacity,
            cover_fit        = _or_profile(self._cover_fit_var),      # type: ignore[assignment]
            spine_source     = _or_profile(self._spine_source_var),   # type: ignore[assignment]
            warp_kernel      = self._warp_kernel_var.get(),
            no_spine         = self._no_spine_var.get(),
            shadow           = self._shadow_var.get(),
            reflection       = self._reflection_var.get(),
            spine_title      = self._spine_title_var.get(),
            title_names      = Path(names) if (names := self._names_var.get().strip()) else None,
            output_format    = self._format_var.get(),                    # type: ignore[assignment]
            skip_existing    = self._skip_var.get(),
            workers          = workers,
            dry_run          = self._dry_var.get(),
        )

        marquees_raw = self._marquees_var.get().strip()
        marquees_dir = Path(marquees_raw) if marquees_raw else None

        no_logos       = self._no_logos_var.get()
        no_fixed_logos = self._no_fixed_logos_var.get()
        logo_paths = {} if (no_logos or no_fixed_logos) else {
            "top":    _auto_logo(profile.root / "assets", "logo_top"),
            "bottom": _auto_logo(profile.root / "assets", "logo_bottom"),
        }
        return RenderPipeline(
            profile        = profile,
            covers_dir     = covers_dir,
            output_dir     = output_dir,
            options        = options,
            logo_paths     = logo_paths,
            marquees_dir   = marquees_dir or (profile.root / "assets"),
            no_logos       = no_logos,
            no_game_logo   = self._no_game_logo_var.get(),
            no_fixed_logos = no_fixed_logos,
        )

    def _start_render(self) -> None:
        if self._rendering:
            return
        if not self._output_var.get().strip():
            messagebox.showerror("Error", "Output directory cannot be empty.")
            return
        pipeline = self._build_pipeline()
        if pipeline is None:
            return

        self._current_format  = pipeline.options.output_format
        self._last_output_dir = pipeline.output_dir
        self._set_busy("● RENDERING")

        self._log(f"▶  Profile: {pipeline.profile.name}  |  Covers: {pipeline.covers_dir}")
        self._log(f"🔧 Warp: {get_backend_label(pipeline.options.warp_kernel)}")
        self._log("─" * 52)

        threading.Thread(target=self._run_pipeline, args=(pipeline,), daemon=True).start()
        self._parent.after(100, self._poll_queue)

    def _start_test(self) -> None:
        """Render one cover with the current options and show it, without saving."""
        if self._rendering:
            return
        pipeline = self._build_pipeline()
        if pipeline is None:
            return
        self._set_busy("● TESTING")
        self._log("🖼 Testing one cover…")
        threading.Thread(
            target=self._run_test, args=(pipeline, self._test_entry.get()), daemon=True,
        ).start()
        self._parent.after(100, self._poll_queue)

    def _run_test(self, pipeline: RenderPipeline, name: str) -> None:
        try:
            cover, data = pipeline.render_test(name)
        except Exception as exc:
            self._queue.put({"type": "fatal", "message": str(exc)})
            return
        self._queue.put({"type": "tested", "cover": cover, "data": data})

    def _run_pipeline(self, pipeline: RenderPipeline) -> None:
        from core.models import CoverResult

        first_stem: str | None = None
        _done: int = 0
        _total: int = 0

        def on_progress(done: int, total: int, result: CoverResult) -> None:
            nonlocal first_stem, _done, _total
            _done, _total = done, total
            if result.status == "ok" and first_stem is None:
                first_stem = result.stem
            self._queue.put({
                "type": "progress", "done": done, "total": total,
                "stem": result.stem, "status": result.status,
                "elapsed": round(result.elapsed, 3), "error": result.error,
            })

        try:
            report = pipeline.run(on_progress=on_progress, stop_event=self._cancel_event)
        except Exception as exc:
            self._queue.put({"type": "fatal", "message": str(exc)})
            return

        if self._cancel_event.is_set():
            self._queue.put({"type": "cancelled", "done": _done, "total": _total})
            return

        self._queue.put({
            "type":            "done",
            "total":           report.total,
            "succeeded":       report.succeeded,
            "skipped":         report.skipped,
            "failed":          report.failed,
            "dry":             report.dry,
            "elapsed_time":    round(report.elapsed_time, 2),
            "breaker_tripped": report.breaker_tripped,
            "errors":          report.errors,
            "first_stem":      first_stem,
        })

    def _set_busy(self, status: str) -> None:
        """Reset the progress panel and turn the render button into CANCEL."""
        self._rendering = True
        self._cancel_event.clear()
        self._btn_check.configure(state="disabled")
        self._btn_test.configure(state="disabled")
        self._btn_render.configure(
            state="normal", text="⏹  CANCEL",
            border_color=_ERROR, text_color=_ERROR,
            command=self._cancel_render,
        )
        self._on_status(status, _WARN)
        self._progress_bar.set(0)
        self._prog_meta_lbl.configure(text="0 / —  ·  0%")
        self._started  = time.monotonic()
        self._progress = (0, 0)
        self._clear_log()

    def _set_idle(self) -> None:
        self._rendering = False
        self._btn_check.configure(state="normal")
        self._btn_test.configure(state="normal")
        self._btn_render.configure(
            state="normal", text="▶  START RENDER",
            border_color=_ACCENT, text_color=_ACCENT,
            command=self._start_render,
        )

    def _start_check(self) -> None:
        """Report covers that would render badly, without rendering anything."""
        if self._rendering:
            return
        profile = self._profiles_map.get(self._profile_var.get())
        if profile is None:
            messagebox.showerror("Error", f"Profile '{self._profile_var.get()}' not found.")
            return
        covers_str = self._covers_var.get().strip()
        if not covers_str or not Path(covers_str).is_dir():
            messagebox.showerror("Error", f"Covers directory does not exist:\n{covers_str}")
            return

        small = self._small_entry.get().strip()
        self._set_busy("● CHECKING")
        self._log(f"🔍 Checking covers: {covers_str}")
        self._log("─" * 52)
        threading.Thread(
            target=self._run_check,
            args=(profile, Path(covers_str), Path(small) if small else None), daemon=True,
        ).start()
        self._parent.after(100, self._poll_queue)

    def _run_check(self, profile, covers_dir: Path, copy_small: Path | None) -> None:
        try:
            report = check_covers(
                covers_dir, profile, stop_event=self._cancel_event, copy_small=copy_small,
                on_progress=lambda done, total: self._queue.put(
                    {"type": "check_progress", "done": done, "total": total}),
            )
        except Exception as exc:
            self._queue.put({"type": "fatal", "message": str(exc)})
            return
        self._queue.put({"type": "checked", "clean": report.clean, "lines": report.lines()})

    @property
    def busy(self) -> bool:
        """True during a render, a check or a test."""
        return self._rendering

    def stop(self) -> None:
        """Start no more covers; the ones in progress still finish."""
        self._cancel_event.set()

    def _cancel_render(self) -> None:
        self.stop()
        self._btn_render.configure(state="disabled", text="⏹  CANCELLING…")
        self._on_status("● CANCELLING…", _WARN)

    def _poll_queue(self) -> None:
        try:
            while True:
                self._handle_event(self._queue.get_nowait())
        except queue.Empty:
            pass
        self._show_time()
        if self._rendering:
            self._parent.after(100, self._poll_queue)

    def _show_time(self) -> None:
        """Time since the start and, during the work, an estimate of what is left."""
        elapsed     = time.monotonic() - self._started
        done, total = self._progress
        text        = _clock(elapsed)
        if self._rendering and 0 < done < total:
            text += f"  ·  about {_clock(elapsed / done * (total - done))} left"
        self._elapsed_lbl.configure(text=text)

    def _set_progress(self, done: int, total: int) -> None:
        self._progress = (done, total)
        self._prog_meta_lbl.configure(text=f"{done} / {total}  ·  {int(done / total * 100)}%")
        self._progress_bar.set(done / total)

    def _handle_event(self, event: dict) -> None:
        etype = event["type"]

        if etype == "check_progress":
            self._set_progress(event["done"], event["total"])

        elif etype == "checked":
            self._set_idle()
            self._on_status(
                "● CHECKED" if event["clean"] else "● CHECKED (SEE LOG)",
                _OK if event["clean"] else _WARN,
            )
            for line in event["lines"]:
                self._log(line)

        elif etype == "tested":
            self._set_idle()
            self._on_status("● TESTED", _OK)
            self._progress_bar.set(1.0)
            self._log(f"✔  {event['cover']} — not saved; click the preview to enlarge it")
            self._show_preview_image(io.BytesIO(event["data"]), event["cover"])

        elif etype == "progress":
            icon  = {"ok": "✔", "skip": "⊘", "dry": "◌"}.get(event["status"], "✘")
            t     = f"  ({event['elapsed']}s)" if event["elapsed"] > 0 else ""
            why   = f": {event['error']}" if event["error"] else t
            self._log(f"{icon}  {event['stem']}{why}")
            self._set_progress(event["done"], event["total"])
            if event["status"] == "ok":
                self._update_live_preview(event["stem"])

        elif etype == "done":
            self._set_idle()
            ok = not event["errors"] and not event["breaker_tripped"]
            self._on_status(
                "● DONE" if ok else "● DONE (ERRORS)",
                _OK if ok else _ERROR,
            )
            self._progress_bar.set(1.0)
            self._log("─" * 52)
            self._log(
                f"■  Done — {event['succeeded']} ok  ·  "
                f"{event['failed']} errors  ·  {event['elapsed_time']}s"
            )
            if event["breaker_tripped"]:
                self._log("⚡ Circuit breaker tripped — batch aborted.")
            self._show_summary(event)

        elif etype == "cancelled":
            self._set_idle()
            self._on_status("● CANCELLED", _WARN)
            self._log("─" * 52)
            self._log(f"⏹  Render cancelled after {event['done']}/{event['total']} covers.")

        elif etype == "fatal":
            self._set_idle()
            self._on_status("● ERROR", _ERROR)
            self._log(f"✘  Fatal error: {event['message']}")

    # =========================================================================
    # Live preview
    # =========================================================================

    def _update_live_preview(self, stem: str) -> None:
        if self._last_output_dir is None:
            return
        for ext in (self._current_format, "webp", "png"):
            path = self._last_output_dir / f"{stem}.{ext}"
            if path.is_file():
                self._show_preview_image(path, stem)
                return

    def _enlarge_preview(self, _event: object = None) -> None:
        """Open the image in the preview panel in a window as large as the screen allows."""
        if self._preview_full is None:
            return
        win = ctk.CTkToplevel(self._parent)
        win.title(self._prev_stem_lbl.cget("text") or "Preview")
        img = self._preview_full.copy()
        img.thumbnail((int(win.winfo_screenwidth() * .85), int(win.winfo_screenheight() * .85)),
                      Image.LANCZOS)
        photo = ImageTk.PhotoImage(img)
        lbl = tk.Label(win, image=photo, bg=_PANEL2, borderwidth=0)
        lbl.image = photo  # prevent GC
        lbl.pack(fill="both", expand=True)
        for event in ("<Button-1>", "<Escape>"):
            win.bind(event, lambda _e: win.destroy())
        win.after(200, win.focus_force)

    def _show_preview_image(self, source: Path | io.BytesIO, stem: str = "") -> None:
        try:
            img     = Image.open(source).convert("RGBA")
            self._preview_full = img.copy()
            img.thumbnail((260, 260), Image.LANCZOS)
            ctk_img = ctk.CTkImage(light_image=img, dark_image=img, size=img.size)
            self._prev_img_lbl.configure(image=ctk_img)
            self._prev_img_lbl._ctk_image = ctk_img  # prevent GC
            self._prev_idle_lbl.grid_remove()
            self._prev_err_lbl.grid_remove()
            self._prev_img_lbl.grid()
            if stem:
                self._prev_stem_lbl.configure(text=Path(stem).name)
            self._right.update_idletasks()
        except Exception as exc:
            self._log(f"⚠  Preview error: {exc}")
            self._prev_img_lbl.grid_remove()
            self._prev_err_lbl.configure(text=f"Preview unavailable:\n{exc}")
            self._prev_err_lbl.grid()
            self._right.update_idletasks()

    # =========================================================================
    # Marquee coverage
    # =========================================================================

    def _scan_marquee_coverage(self, *_) -> None:
        """Schedule the check of which covers have a marquee, for when the typing stops."""
        if self._scan_timer:
            self._parent.after_cancel(self._scan_timer)
        self._scan_timer = self._parent.after(400, self._start_scan)

    def _start_scan(self) -> None:
        """Read the folders in a thread: large or network ones would freeze the window."""
        self._scan_timer  = None
        self._scan_result = result = queue.Queue()   # an older scan answers to its own queue
        covers   = self._covers_var.get().strip()
        marquees = self._marquees_var.get().strip()
        profile  = self._profiles_map.get(self._profile_var.get())
        if profile is None or not covers or not Path(covers).is_dir():
            self._show_coverage("—  (set covers dir first)")
            return

        def scan() -> None:
            try:
                result.put(missing_marquees(
                    Path(covers), Path(marquees) if marquees else None, profile))
            except Exception as exc:
                result.put(exc)

        self._show_coverage("Checking…")
        threading.Thread(target=scan, daemon=True).start()
        self._poll_scan(result)

    def _poll_scan(self, result: queue.Queue) -> None:
        if result is not self._scan_result:
            return
        try:
            answer = result.get_nowait()
        except queue.Empty:
            self._parent.after(100, self._poll_scan, result)
            return
        if isinstance(answer, Exception):
            self._show_coverage(f"Cannot read the folder: {answer}", _ERROR)
            return
        total, missing = answer
        if not total:
            self._show_coverage("0 covers found")
            return
        pct    = int((total - len(missing)) / total * 100)
        color  = _OK if pct == 100 else (_WARN if pct >= 50 else _ERROR)
        detail = "\n".join(f"✘ {s}" for s in missing[:20]) or "✔ All covers have marquees"
        if len(missing) > 20:
            detail += f"\n… +{len(missing) - 20} more"
        self._show_coverage(f"{total - len(missing)}/{total} covered ({pct}%)", color, detail)

    def _show_coverage(self, summary: str, color: str = _DIM, detail: str = "") -> None:
        self._marq_summary_lbl.configure(text=summary, text_color=color)
        self._marq_detail_box.configure(state="normal")
        self._marq_detail_box.delete("1.0", "end")
        self._marq_detail_box.insert("end", detail)
        self._marq_detail_box.configure(state="disabled")

    # =========================================================================
    # Config persistence (issue #27)
    # =========================================================================

    def _restore_config(self) -> None:
        """Restore GUI state from the last saved session."""
        cfg = load_config()
        if not cfg:
            return

        last = cfg.get("last_profile", "")
        if last and last in self._profiles_map:
            self._profile_var.set(last)
            self._on_profile_change(last)

        for key, var in [
            ("covers_dir",        self._covers_var),
            ("output_dir",        self._output_var),
            ("marquees_dir",      self._marquees_var),
            ("title_names",       self._names_var),
            ("workers",           self._workers_var),
            ("blur",              self._blur_var),
            ("spine_darken",      self._darken_var),   # "darken" in old files is just the old default
            ("template_opacity",  self._template_opacity_var),
            ("fit",               self._cover_fit_var),   # "cover_fit" in old files is just the old default
            ("spine_source",      self._spine_source_var),
            ("output_format",     self._format_var),
            ("warp_kernel",       self._warp_kernel_var),
        ]:
            if (v := cfg.get(key)) is not None:
                var.set(str(v))
        if self._warp_kernel_var.get() not in WARP_KERNELS:   # config from ≤ v3.0.7RC
            self._warp_kernel_var.set(WARP_KERNELS[0])

        for key, var, ch in [
            ("rgb_r", self._rgb_r, "R"),
            ("rgb_g", self._rgb_g, "G"),
            ("rgb_b", self._rgb_b, "B"),
        ]:
            if (v := cfg.get(key)) is not None:
                var.set(float(v))
                entry = self._rgb_entries[ch]
                entry.delete(0, "end")
                entry.insert(0, f"{float(v):.2f}")
        self._update_rgb_swatch()

        for key, var in [
            ("skip_existing",   self._skip_var),
            ("dry_run",         self._dry_var),
            ("no_logos",        self._no_logos_var),
            ("no_game_logo",    self._no_game_logo_var),
            ("no_fixed_logos",  self._no_fixed_logos_var),
            ("no_spine",        self._no_spine_var),
            ("shadow",          self._shadow_var),
            ("reflection",      self._reflection_var),
            ("spine_title",     self._spine_title_var),
        ]:
            if (v := cfg.get(key)) is not None:
                var.set(bool(v))

    def save_config(self) -> None:
        """Merge Control settings into the shared config file (preserves Designer keys)."""
        cfg = load_config()
        cfg.update({
            "last_profile":  self._profile_var.get(),
            "covers_dir":    self._covers_var.get(),
            "output_dir":    self._output_var.get(),
            "marquees_dir":  self._marquees_var.get(),
            "title_names":   self._names_var.get(),
            "workers":       self._workers_var.get(),
            "blur":              self._blur_var.get(),
            "spine_darken":      self._darken_var.get(),
            "template_opacity":  self._template_opacity_var.get(),
            "fit":           self._cover_fit_var.get(),
            "spine_source":  self._spine_source_var.get(),
            "output_format": self._format_var.get(),
            "warp_kernel":   self._warp_kernel_var.get(),
            "rgb_r":         self._rgb_r.get(),
            "rgb_g":         self._rgb_g.get(),
            "rgb_b":         self._rgb_b.get(),
            "skip_existing":   self._skip_var.get(),
            "dry_run":         self._dry_var.get(),
            "no_logos":        self._no_logos_var.get(),
            "no_game_logo":    self._no_game_logo_var.get(),
            "no_fixed_logos":  self._no_fixed_logos_var.get(),
            "no_spine":        self._no_spine_var.get(),
            "shadow":          self._shadow_var.get(),
            "reflection":      self._reflection_var.get(),
            "spine_title":     self._spine_title_var.get(),
        })
        _save_config_file(cfg)

    # =========================================================================
    # Summary dialog
    # =========================================================================

    def _show_summary(self, data: dict) -> None:
        dlg = ctk.CTkToplevel(self._parent)
        dlg.title("Render Complete")
        dlg.geometry("440x340")
        dlg.configure(fg_color=_PANEL)
        dlg.resizable(False, False)
        dlg.grab_set()
        dlg.focus_set()
        dlg.lift()

        ok = not data["errors"] and not data["breaker_tripped"]

        ctk.CTkLabel(
            dlg,
            text="✔  Render Complete" if ok else "✘  Finished With Errors",
            font=F(14, "bold"),
            text_color=_OK if ok else _ERROR,
        ).pack(pady=(20, 10))

        stats = ctk.CTkFrame(dlg, fg_color=_PANEL2, corner_radius=6)
        stats.pack(fill="x", padx=20, pady=(0, 10))
        stats.grid_columnconfigure((0, 1, 2, 3, 4), weight=1)

        for col, (label, value, color) in enumerate([
            ("Total",  data["total"],     _TEXT),
            ("OK",     data["succeeded"], _OK),
            ("Skip",   data["skipped"],   _DIM),
            ("Errors", data["failed"],    _ERROR if data["failed"] else _DIM),
            ("Dry",    data["dry"],       _DIM),
        ]):
            cell = ctk.CTkFrame(stats, fg_color="transparent")
            cell.grid(row=0, column=col, padx=6, pady=10, sticky="ew")
            ctk.CTkLabel(cell, text=label, font=F(9), text_color=_DIM).pack()
            ctk.CTkLabel(
                cell, text=str(value),
                font=F(22, "bold"),
                text_color=color,
            ).pack()

        ctk.CTkLabel(
            dlg, text=f"Elapsed: {data['elapsed_time']}s",
            font=F(11), text_color=_WARN,
        ).pack(pady=(0, 8))

        if data.get("errors"):
            err_box = ctk.CTkTextbox(
                dlg, height=70, fg_color=_BG,
                text_color=_ERROR, font=F(10),
            )
            err_box.pack(fill="x", padx=20, pady=(0, 10))
            for e in data["errors"]:
                err_box.insert("end", f"✘  {e}\n")
            err_box.configure(state="disabled")

        btn_row = ctk.CTkFrame(dlg, fg_color="transparent")
        btn_row.pack(fill="x", padx=20, pady=(0, 20))
        btn_row.grid_columnconfigure((0, 1), weight=1)

        ctk.CTkButton(
            btn_row, text="📂  Open Output",
            fg_color="transparent", border_color=_BORDER, border_width=1,
            text_color=_DIM, hover_color=_PANEL2,
            font=F(11),
            command=self._open_output_folder,
        ).grid(row=0, column=0, sticky="ew", padx=(0, 4))

        ctk.CTkButton(
            btn_row, text="Close",
            fg_color=_ACCENT, text_color=_BG, hover_color=_ACCENT2,
            font=F(11, "bold"),
            command=dlg.destroy,
        ).grid(row=0, column=1, sticky="ew", padx=(4, 0))
