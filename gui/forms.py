"""
gui/forms.py — The options of one type of profile
===================================================
Boxes, cartridges and discs have separate profiles, options and output folders.  Each
type has one ``Form``: the text and the switches that the Control tab shows.
"""
from __future__ import annotations

from pathlib import Path

import customtkinter as ctk


class Form:

    def __init__(self, kind: str, title: str, plural: str, output: Path) -> None:
        text, flag = ctk.StringVar, ctk.BooleanVar
        self.kind, self.title, self.plural = kind, title, plural
        box = kind == "box"

        self.make    = flag(value=box)      # the next batch makes this type
        self.profile = text()
        self.output  = text(value=str(output))

        self.blur         = text(value="20")
        self.darken       = text(value="auto")   # auto = profile default
        self.opacity      = text(value="100")
        self.rgb          = [text(value="1.00") for _ in "RGB"]   # for a profile without plastic_color
        self.plastic      = text(value="auto")   # "#rrggbb"; auto = the color of the profile
        self.fit          = text(value="auto")
        self.spine_source = text(value="auto")   # the spine is only on a box
        self.spine_art    = flag(value=True)
        self.title_text   = flag(value=kind == "cartridge")  # the title when there is no logo
        self.logos        = {slot: flag(value=True) for slot in (("top", "game", "bottom") if box else ("game",))}
        self.shadow       = flag(value=False)
        self.reflection   = flag(value=False)

        # Key in the config file → variable.  The keys of the box have no prefix: they are
        # the ones of the versions that made only boxes.
        self.prefix = "" if box else f"{kind}_"
        self.saved: dict[str, ctk.Variable] = {self.prefix + key: var for key, var in {
            "make":             self.make,
            "output_dir":       self.output,
            "blur":             self.blur,
            "spine_darken":     self.darken,   # "darken" in old files is just the old default
            "template_opacity": self.opacity,
            "fit":              self.fit,      # "cover_fit" in old files is just the old default
            "shadow":           self.shadow,
            "reflection":       self.reflection,
            "spine_title":      self.title_text,
            **{f"use_logo_{slot}": var for slot, var in self.logos.items()},
            "plastic_color":    self.plastic,
            **({"spine_source": self.spine_source, "spine_art": self.spine_art} if box else {}),
        }.items()}

    @property
    def variables(self) -> list[ctk.Variable]:
        """All that changes the picture."""
        return [var for key, var in self.saved.items() if not key.endswith("make")] + self.rgb

    def rgb_values(self) -> list[float]:
        return [float(var.get()) for var in self.rgb]

    def rgb_matrix(self) -> str | None:
        if self.rgb_values() == [1, 1, 1]:
            return None
        r, g, b = self.rgb_values()
        return f"{r:.4f} 0 0  0 {g:.4f} 0  0 0 {b:.4f}"

    def plastic_color(self) -> str | None:
        text = self.plastic.get().strip()
        return None if text in ("", "auto") else "#" + text.lstrip("#")

    def reset_rgb(self) -> None:
        for var in self.rgb:
            var.set("1.00")

    def restore(self, cfg: dict) -> None:
        """Take the values of the last session."""
        self.profile.set(cfg.get(f"{self.prefix}last_profile", ""))
        for channel, var in zip("rgb", self.rgb):
            try:
                var.set(f"{min(max(float(cfg[f'{self.prefix}rgb_{channel}']), 0), 5):.2f}")
            except (KeyError, TypeError, ValueError):
                pass

    def store(self, cfg: dict) -> None:
        cfg[f"{self.prefix}last_profile"] = self.profile.get()
        cfg.update({f"{self.prefix}rgb_{c}": v for c, v in zip("rgb", self.rgb_values())})
