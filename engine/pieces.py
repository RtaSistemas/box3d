"""
engine/pieces.py — Finished pieces on a larger picture
========================================================
What a mix and a picture of the controls do with a box, a cartridge, a disc or a marquee.
"""

from __future__ import annotations

from wand.color import Color
from wand.image import Image

from engine.blending import alpha_bytes, scale_alpha, soft_blur
from engine.ground import transparent

_SHADOW_X, _SHADOW_Y = 6, 13
_SHADOW_BLUR         = 13
_SHADOW_OPACITY      = 0.6


def fitted(img: Image, width: int, height: int) -> Image:
    """A copy without its transparent border, as large as the space allows."""
    out   = cropped(img)
    scale = min(width / out.width, height / out.height)
    out.resize(max(1, round(out.width * scale)), max(1, round(out.height * scale)))
    return out


def cropped(img: Image) -> Image:
    """A copy without its transparent border."""
    out = img.clone()
    out.crop(*_visible(out))
    out.reset_coords()
    return out


def _visible(img: Image) -> tuple[int, int, int, int]:
    """The rectangle (left, top, right, bottom) with all that is not transparent."""
    w, h = img.size
    alpha = alpha_bytes(img)
    rows = [y for y in range(h) if any(alpha[y * w:(y + 1) * w])]
    if not rows:
        return 0, 0, w, h
    columns = [x for x in range(w) if any(alpha[x::w])]
    return columns[0], rows[0], columns[-1] + 1, rows[-1] + 1


def draw_shadow(out: Image, piece: Image, left: int, top: int) -> None:
    """Put a soft black copy of *piece* on *out*, a little below its place."""
    pad = 3 * _SHADOW_BLUR
    with transparent(piece.width + 2 * pad, piece.height + 2 * pad) as layer, \
         Image(width=layer.width, height=layer.height, background=Color("#000000")) as black:
        layer.composite(piece, left=pad, top=pad, operator="over")
        black.alpha_channel = "set"
        black.composite(layer, operator="dst_in")
        soft_blur(black, _SHADOW_BLUR, keep=3)
        with scale_alpha(black, _SHADOW_OPACITY) as soft:
            out.composite(soft, left=left - pad + _SHADOW_X, top=top - pad + _SHADOW_Y, operator="over")
