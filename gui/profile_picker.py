"""
gui/profile_picker.py — Choose a profile by its picture
=========================================================
Covers the tab where it was opened.
"""
from __future__ import annotations

import tkinter as tk
from collections.abc import Callable

import customtkinter as ctk
from PIL import Image

from core.models import Profile

from .constants import _ACCENT, _BG, _BORDER, _DIM, _PANEL2, _TEXT, _WARN
from .fonts import F
from .widgets import button, fitted

_TILE = 172   # width of the picture area


class ProfilePicker(ctk.CTkFrame):

    def __init__(
        self, parent: tk.Misc, title: str, groups: dict[str, dict[str, Profile]], skipped: dict[str, str], current: str,
        on_choose: Callable[[str], None], on_edit: Callable[[], None] | None, on_reload: Callable[[], None],
    ) -> None:
        """*groups*: a heading, or nothing, and the profiles below it."""
        super().__init__(parent, fg_color=_BG, corner_radius=0)
        self._tiles: dict[str, ctk.CTkButton] = {}
        self._groups: list[tuple[ctk.CTkLabel | None, list[ctk.CTkButton]]] = []
        self._columns = 0
        self.reload = on_reload

        head = ctk.CTkFrame(self, fg_color="transparent")
        head.pack(fill="x", padx=24, pady=(16, 8))
        ctk.CTkLabel(head, text=title, font=F(17, "bold"), text_color=_TEXT).pack(side="left")
        button(head, "Close", self.close).pack(side="right", padx=(8, 0))
        if on_edit:
            button(head, "Edit in Designer", on_edit).pack(side="right", padx=(8, 0))
        button(head, "↻ Reload", on_reload).pack(side="right", padx=(8, 0))

        for name, reason in skipped.items():
            ctk.CTkLabel(self, text=f"⚠  {name} cannot be used: {reason}", font=F(12),
                         text_color=_WARN).pack(anchor="w", padx=24)

        self._grid = ctk.CTkScrollableFrame(self, fg_color=_BG, corner_radius=0)
        self._grid.pack(fill="both", expand=True, padx=12, pady=(0, 12))
        for heading, profiles in groups.items():
            if not profiles:
                continue
            for name, profile in profiles.items():
                geom = profile.geometry
                self._tiles[name] = ctk.CTkButton(
                    self._grid, text=f"{name}\n{geom.template_w} × {geom.template_h} px",
                    compound="top", width=_TILE + 20, height=_TILE + 50, corner_radius=8,
                    fg_color=_PANEL2, hover_color=_BORDER, text_color=_TEXT, font=F(12), border_width=2,
                    border_color=_ACCENT if name == current else _PANEL2,
                    command=lambda n=name: (self.close(), on_choose(n)),
                )
            label = ctk.CTkLabel(self._grid, text=heading, font=F(14, "bold"), text_color=_DIM) if heading else None
            self._groups.append((label, [self._tiles[name] for name in profiles]))
        self._grid.bind("<Configure>", self._arrange)
        self._escape = self.winfo_toplevel().bind("<Escape>", lambda _e: self.close(), add="+")

        self.place(x=0, y=0, relwidth=1, relheight=1)
        self.lift()

    def _arrange(self, event: tk.Event) -> None:
        tile    = (_TILE + 32) * ctk.ScalingTracker.get_widget_scaling(self)
        columns = max(1, int(event.width // tile))
        if columns == self._columns:
            return
        for column in range(max(columns, self._columns)):
            self._grid.grid_columnconfigure(column, weight=1 if column < columns else 0)
        self._columns = columns
        top = 0
        for label, tiles in self._groups:
            if label is not None:
                label.grid(row=top, column=0, columnspan=columns, sticky="w", padx=8, pady=(10, 2))
                top += 1
            for i, tile_button in enumerate(tiles):
                tile_button.grid(row=top + i // columns, column=i % columns, padx=6, pady=6, sticky="nsew")
            top += -(-len(tiles) // columns)

    def set_picture(self, name: str, image: Image.Image) -> None:
        if name in self._tiles:
            self._tiles[name].configure(image=fitted(image, _TILE, _TILE))

    def close(self) -> None:
        if self.winfo_exists():
            self.winfo_toplevel().unbind("<Escape>", self._escape)
            self.destroy()
