"""
engine/title.py — Game title for spines without a logo
========================================================
ImageMagick loads fonts by path only, so the font file is the one thing the
engine lets it read from disk.
"""

from __future__ import annotations

import logging
from pathlib import Path

from wand.color import Color
from wand.drawing import Drawing
from wand.image import Image

log = logging.getLogger("box3d.title")

# Barlow Condensed Bold, SIL Open Font License (see BarlowCondensed-OFL.txt).
DEFAULT_FONT = Path(__file__).parent / "fonts" / "BarlowCondensed-Bold.ttf"

_LINE_HEIGHT = 1.2    # of the font size
_OUTLINE     = 0.08   # of the font size; keeps white text readable on a light spine
_OVERSIZE    = 2      # drawn larger than the slot; pasting the logo shrinks it to fit


def render_title(text: str, width: int, height: int, font: Path | None = None,
                 color: str = "#ffffff", outline: bool = True) -> Image | None:
    """
    Return *text* as a *color*, optionally outlined, transparent image for a *width* × *height* slot.

    The text is broken into two lines when that allows larger letters.  The
    image is larger than the slot, never smaller, so shrinking it to fit fills
    the slot.  Returns ``None`` when *font* has no glyph for some character.
    """
    assert text.strip(), "text must not be empty"
    assert width > 0 and height > 0, f"slot must be positive, got {width}x{height}"
    path = str(font or DEFAULT_FONT)

    if missing := missing_glyphs(text, path):
        log.warning("No spine title for %r: the font has no %s (choose another with --title-font)",
                    text, " ".join(missing))
        return None

    words  = text.split()
    splits = [" ".join(words)] + [
        # A dash between name and subtitle is not needed when the line breaks there.
        " ".join(words[:i]).removesuffix(" -") + "\n" + " ".join(words[i:])
        for i in range(1, len(words)) if words[i] != "-"]
    # Largest letters first; among equals, the split with the shortest longest line.
    size, _, lines = max(_fitting_size(s, path, width, height) + (s,) for s in splits)
    return _draw(lines, path, size * _OVERSIZE, color, outline)


def _drawing(font: str, size: float) -> Drawing:
    draw = Drawing()
    draw.font           = font
    draw.font_size      = size
    draw.fill_color     = Color("#ffffff")
    draw.text_alignment = "center"
    return draw


def text_width(text: str, font: str, size: float) -> float:
    with Image(width=1, height=1, background=Color("#000000")) as probe, _drawing(font, size) as draw:
        return max(draw.get_font_metrics(probe, line).text_width for line in text.split("\n"))


def _fitting_size(text: str, font: str, width: int, height: int) -> tuple[float, float]:
    """Return ``(font size that fits the slot, minus the text width)``."""
    lines  = text.count("\n") + 1
    needed = max(1.0, text_width(text, font, 100))
    return min(100 * width / needed, height / (lines * _LINE_HEIGHT)), -needed


def _draw(text: str, font: str, size: float, color: str, outlined: bool) -> Image:
    margin = round(size)
    lines  = text.split("\n")
    img = Image(width=round(text_width(text, font, size)) + 2 * margin,
                height=round(len(lines) * _LINE_HEIGHT * size) + 2 * margin,
                background=Color("#00000000"))
    for outline in (True, False) if outlined else (False,):   # the outline goes below every letter
        with _drawing(font, size) as draw:
            draw.fill_color = Color(color)
            if outline:
                draw.stroke_color = draw.fill_color = Color("#000000")
                draw.stroke_width = 2 * _OUTLINE * size
                draw.stroke_line_join = "round"
            for i, line in enumerate(lines):
                draw.text(img.width // 2, round(margin + size * (1 + i * _LINE_HEIGHT)), line)
            draw(img)
    img.trim()
    img.reset_coords()
    return img


def missing_glyphs(text: str, font: str) -> list[str]:
    """Characters that *font* draws the same way as one that no font has."""
    def drawn(char: str) -> str:
        with Image(width=60, height=60, background=Color("#000000")) as img, \
                _drawing(font, 30) as draw:
            draw.text(30, 40, char)
            draw(img)
            return img.signature

    unknown = drawn("\uffff")
    return [c for c in sorted(set(text)) if not c.isspace() and drawn(c) == unknown]
