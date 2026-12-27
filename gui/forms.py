"""
gui/forms.py — The options of one type of profile
===================================================
Boxes, cartridges and discs have separate profiles, options and output folders.  Each
type has one ``Form``: the text and the switches that the Control tab shows.
"""
from __future__ import annotations

from pathlib import Path

import customtkinter as ctk

from core.models import OUTPUT_SIZES

# Value of ``missing`` → its name in the window
MISSING_CHOICES = {"title": "Title", "fallback": "Fallback logo", "nothing": "Nothing"}
SIZES = [f"{percent} %" for percent in OUTPUT_SIZES]   # the choices of "Size"


def size_percent(text: str) -> int:
    """The number of one of ``SIZES``."""
    return OUTPUT_SIZES[SIZES.index(text)]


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
        # What the spine, the label or the disc shows, and what a game without a marquee shows.
        self.art          = text(value="logo")
        self.missing      = text(value="title" if kind == "cartridge" else "fallback")
        # A label without the game logo is the choice "cover", so only a box has a switch for it.
        self.logos        = {slot: flag(value=True) for slot in (("top", "game", "bottom") if box else ("top", "bottom"))}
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
            "art":              self.art,
            "missing_logo":     self.missing,
            **{f"use_logo_{slot}": var for slot, var in self.logos.items()},
            "plastic_color":    self.plastic,
            **({"spine_source": self.spine_source} if box else {}),
        }.items()}

    @property
    def art_choices(self) -> dict[str, str]:
        """Value of ``art`` → its name in the window."""
        return {"picture": "My picture", "logo": "Cover + logo"} | (
            {"empty": "Empty"} if self.kind == "box" else {"cover": "Cover"})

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
        # Files up to v3.0.10RC have switches in place of the two choices.
        if cfg.get("no_spine") or cfg.get("spine_art") is False:
            cfg.setdefault("art", "empty")
        if self.kind != "box" and cfg.get(f"{self.prefix}use_logo_game") is False:
            cfg.setdefault(f"{self.prefix}art", "cover")
        if (title := cfg.get(f"{self.prefix}spine_title")) is not None:
            cfg.setdefault(f"{self.prefix}missing_logo", "title" if title else "fallback")
        for key, choices in (("art", self.art_choices), ("missing_logo", MISSING_CHOICES)):
            if cfg.get(self.prefix + key) not in (None, *choices):
                del cfg[self.prefix + key]
        for channel, var in zip("rgb", self.rgb):
            try:
                var.set(f"{min(max(float(cfg[f'{self.prefix}rgb_{channel}']), 0), 5):.2f}")
            except (KeyError, TypeError, ValueError):
                pass

    def store(self, cfg: dict) -> None:
        cfg[f"{self.prefix}last_profile"] = self.profile.get()
        cfg.update({f"{self.prefix}rgb_{c}": v for c, v in zip("rgb", self.rgb_values())})
