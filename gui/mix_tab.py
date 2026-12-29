"""
gui/mix_tab.py — Mix tab
==================================
One picture for each game: its box, its cartridge or disc, its marquee and a screenshot.

The Control tab has the covers, the marquees, the profiles and the options of the box, the
cartridge and the disc.  This tab uses them; it has only what belongs to the mix.
"""
from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import customtkinter as ctk

from cli.bootstrap import _DATA
from core.models import MixOptions
from core.pipeline import MixPipeline, scan_covers

from .batch_tab import BatchTab
from .constants import _BG, _BORDER, _DIM, _PANEL, _TEXT
from .fonts import F
from .forms import size_percent
from .widgets import (
    CoverList, browse_folder, button, count_covers, fitted, path_row, row, section, set_active, show_file,
    switch, switches,
)

_MEDIA = {"Cartridge": "cartridge", "Disc": "disc"}


class MixCovers(CoverList):
    """The covers, with a note for each one without a screenshot."""

    _FILTERS = ("All", "No screenshot", "No marquee", "Failed")

    def __init__(self, *args, **options) -> None:
        self.screenshots: dict[Path, Path | None] = {}
        super().__init__(*args, **options)

    def _matches(self, cover: Path, which: str) -> bool:
        if which == "No screenshot":
            return self.screenshots.get(cover) is None
        return super()._matches(cover, which)

    def _texts(self, cover: Path) -> tuple[str, str]:
        name, _ = super()._texts(cover)
        missing = "" if self.screenshots.get(cover) else "no screenshot"
        return name, self._RESULTS.get(self.results.get(cover, ""), missing)

    def _tag(self, cover: Path) -> str:
        return super()._tag(cover) or ("" if cover in self.results or self.screenshots.get(cover) else "warn")


class MixTab(BatchTab):

    PREFIX = "mix"
    NOUN   = "mix", "mixes"
    CANVAS = 1440, 1080
    LIST   = MixCovers

    def __init__(self, *args, **options) -> None:
        super().__init__(*args, **options)
        self._show_media()
        self._screens_var.trace_add("write", lambda *_: self._later("scan", 400, self._start_scan))
        for var in (*self._use.values(), self._media_var, self._shadow_var, self._frame_var):
            var.trace_add("write", self._request_preview)
        self._media_var.trace_add("write", self._show_media)

    def _make_variables(self) -> dict[str, ctk.Variable]:
        text, flag = ctk.StringVar, ctk.BooleanVar
        self._output_var.set(str(_DATA / "output" / "mixes"))
        self._screens_var = text(value=str(_DATA / "inputs" / "screenshots"))
        self._control.inputs["screenshots"] = self._screens_var
        self._control.outputs["mixes"]      = self._output_var
        self._use         = {piece: flag(value=True) for piece in ("box", "media", "marquee", "screenshot")}
        self._media_var   = text(value="Cartridge")
        self._shadow_var  = flag(value=True)
        self._frame_var   = flag(value=True)
        return {
            "screenshots_dir": self._screens_var,
            **{f"use_{piece}": var for piece, var in self._use.items()},
            "media":           self._media_var,
            "shadow":          self._shadow_var,
            "frame":           self._frame_var,
        }

    # =========================================================================
    # Widgets
    # =========================================================================

    def _build_paths(self, card: ctk.CTkFrame) -> None:
        path_row(card, "Screenshots", self._screens_var, browse_folder, width=78)
        path_row(card, "Output",      self._output_var,  browse_folder, width=78)

    def _build_options(self, right: ctk.CTkFrame) -> None:
        card = section(right, "Pieces")
        self._pictures: dict[str, ctk.CTkLabel] = {}
        self._notes:    dict[str, ctk.CTkLabel] = {}
        self._piece_row(card, "box", "3D box", lambda: self._change("box"))
        self._piece_row(card, "media", None, lambda: self._change(_MEDIA[self._media_var.get()]))
        self._piece_row(card, "marquee", "Marquee")
        self._piece_row(card, "screenshot", "Screenshot")
        self._notes["box"].configure(textvariable=self._control.form("box").profile)
        ctk.CTkLabel(card, text="The box, the cartridge and the disc use\ntheir options of the Control tab.",
                     justify="left", font=F(11), text_color=_DIM).pack(anchor="w", padx=12, pady=8)

        _, frame = self._effects = switches(section(right, "Effects"), ("Shadow", self._shadow_var), ("Frame on screen", self._frame_var))
        screen   = self._use["screenshot"]   # without a screenshot there is no frame
        screen.trace_add("write", lambda *_: set_active(frame, screen.get()))

    def _piece_row(self, parent: ctk.CTkFrame, piece: str, title: str | None,
                   change: Callable[[], None] | None = None) -> None:
        """One piece: a switch, its picture and its name.  Without *title*: cartridge or disc."""
        card = ctk.CTkFrame(parent, corner_radius=8, border_width=1, fg_color=_PANEL, border_color=_BORDER)
        card.pack(fill="x", padx=6, pady=(6, 0))
        line = row(card)
        switch(line, "", self._use[piece]).pack(side="left")
        picture = self._pictures[piece] = ctk.CTkLabel(line, text="", width=56, height=44, font=F(11),
                                                       text_color=_DIM)
        picture.pack(side="left")
        if change:
            button(line, "Change", change).pack(side="right")
        names = ctk.CTkFrame(line, fg_color="transparent")
        names.pack(side="left", fill="x", expand=True, padx=8)
        if title:
            ctk.CTkLabel(names, text=title, font=F(13, "bold"), text_color=_TEXT, anchor="w",
                         height=20).pack(fill="x")
        else:
            ctk.CTkSegmentedButton(
                names, values=list(_MEDIA), variable=self._media_var, height=22, font=F(11), fg_color=_BG,
                unselected_color=_BG, unselected_hover_color=_BORDER, selected_color="#0d5563",
                selected_hover_color="#0d5563", text_color=_TEXT).pack(anchor="w")
        note = self._notes[piece] = ctk.CTkLabel(names, text="", font=F(12), text_color=_DIM, anchor="w", height=18)
        note.pack(fill="x")

    # =========================================================================
    # Pieces
    # =========================================================================

    def _show_media(self, *_) -> None:
        self._notes["media"].configure(
            textvariable=self._control.form(_MEDIA[self._media_var.get()]).profile)
        self._show_profiles()

    def _show_profiles(self) -> None:
        """The pictures of the chosen profiles.  The Control tab draws them."""
        for piece, kind in (("box", "box"), ("media", _MEDIA[self._media_var.get()])):
            image = self._control.picture(self._control.form(kind).profile.get())
            self._pictures[piece].configure(image=fitted(image, 56, 44) if image else "")

    def _show_files(self) -> None:
        """The marquee and the screenshot of the chosen cover, and how many covers have one."""
        for piece, files in (("marquee", self._covers.marquees), ("screenshot", self._covers.screenshots)):
            found = sum(path is not None for path in files.values())
            self._notes[piece].configure(text=f"{found} of {count_covers(len(files))}")
            show_file(self._pictures[piece], files.get(self._covers.selected), 56, 44)

    def _scan_work(self) -> tuple[tuple, Callable[[], object]]:
        covers, marquees = self._control.folders
        screens = self._screens_var.get().strip()
        subfolder = self._control.subfolder
        return (covers, marquees, screens), lambda: scan_covers(
            Path(covers), *(Path(folder) if folder else None for folder in (marquees, screens)),
            subfolder=subfolder)

    def _scanned(self, answer: tuple[dict, dict] | None) -> dict[Path, Path | None]:
        with_marquee, self._covers.screenshots = answer or ({}, {})
        return with_marquee

    def _warn(self) -> None:
        """Say what happens to the covers without a screenshot."""
        missing = sum(path is None for path in self._covers.screenshots.values())
        if missing and self._use["screenshot"].get():
            has, its = ("has", "its") if missing == 1 else ("have", "their")
            self._warn_once(f"⚠  {count_covers(missing)} {has} no screenshot: {its} pieces go to the center")

    # =========================================================================
    # Render
    # =========================================================================

    def _build_pipeline(self, only: set[str] | None = None) -> MixPipeline:
        """Read the tab.  Raises ``ValueError`` with a message for the user."""
        kinds = [kind for piece, kind in (("box", "box"), ("media", _MEDIA[self._media_var.get()]))
                 if self._use[piece].get()]
        if not kinds:
            raise ValueError("Turn on the 3D box, or the cartridge or the disc.")
        output  = self._output_var.get().strip()
        pieces  = [self._control.pipeline(kind, output) for kind in kinds]
        workers = self._workers()
        covers, marquees = self._control.folders
        screens = self._screens_var.get().strip()
        return MixPipeline(
            pieces          = pieces,
            covers_dir      = Path(covers),
            output_dir      = Path(output),
            options         = MixOptions(
                shadow        = self._shadow_var.get(),
                frame         = self._frame_var.get(),
                output_format = self._format_var.get(),   # type: ignore[arg-type]
                output_size   = size_percent(self._size_var.get()),
                skip_existing = self._skip_var.get(),
                workers       = workers,
                dry_run       = self._dry_var.get(),
            ),
            marquees_dir    = Path(marquees) if marquees and self._use["marquee"].get() else None,
            screenshots_dir = Path(screens) if screens and self._use["screenshot"].get() else None,
            only            = only,
            subfolder       = "" if only else self._control.subfolder,
        )

    def _title(self, pipeline: MixPipeline) -> str:
        return f"Mix: {' + '.join(p.profile.name for p in pipeline.pieces)}"

    def _restore_config(self) -> None:
        super()._restore_config()
        if self._media_var.get() not in _MEDIA:
            self._media_var.set("Cartridge")
