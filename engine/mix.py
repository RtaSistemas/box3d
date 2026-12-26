"""
engine/mix.py — One picture with all the pieces of a game
===============================================================
The screenshot is behind; the box, the cartridge or the disc, and the marquee
are in front of it.  The canvas is transparent and always has the same size.
All numbers are pixels of that canvas.
"""

from __future__ import annotations

from math import ceil

from wand.color import Color
from wand.drawing import Drawing
from wand.image import Image

from engine.blending import describe, is_rgba, scale_alpha
from engine.ground import soft_blur, transparent

SIZE = (1440, 1080)

# With a screenshot: (left, top, width, height) of its area.  The pieces cover its corners.
_SCREEN        = (294, 51, 1086, 818)
_LEFT, _RIGHT  = 47, 1393        # left side of the box; right side of the medium and the marquee
_FLOOR         = 1027            # bottom of the box and of the medium
_BOX, _MEDIA   = (587, 663), (493, 360)     # largest size of each piece
_MARQUEE       = (606, 190)
_MARQUEE_TOP   = 36

# Without a screenshot the pieces are larger, in the center.
_BOX_ALONE, _MEDIA_ALONE = (777, 701), (493, 398)
_MARQUEE_ALONE           = (853, 227)
_MARQUEE_ALONE_TOP       = 51
_FLOOR_ALONE             = 1017
_GAP                     = 38    # between the box and the medium

_FRAME, _FRAME_COLOR   = 8, "#f2f4f8"
_RADIUS, _FRAME_RADIUS = 7, 13   # round corners of the screenshot and of its frame
_SHADOW_X, _SHADOW_Y   = 6, 13
_SHADOW_BLUR           = 13
_SHADOW_OPACITY        = 0.6


def compose_mix(
    *,
    box:        Image | None = None,
    media:      Image | None = None,
    marquee:    Image | None = None,
    screenshot: Image | None = None,
    shadow:     bool = True,
    frame:      bool = True,
) -> Image:
    """
    Return the mix of one game.  *media* is its cartridge or its disc.

    The place of a missing piece stays empty.  Without a screenshot, the box and
    the medium stand side by side in the center, below the marquee.
    """
    for name, img in (("box", box), ("media", media), ("marquee", marquee), ("screenshot", screenshot)):
        assert img is None or is_rgba(img), f"{name} must be RGBA, got {describe(img)}"

    out = transparent(*SIZE)

    def place(piece: Image, left: int, top: int) -> None:
        with piece:
            if shadow:
                _draw_shadow(out, piece, left, top)
            out.composite(piece, left=left, top=top, operator="over")

    if screenshot is not None:
        left, top, width, height = _SCREEN
        screen = _screen(screenshot, width, height, frame)
        place(screen, left + (width - screen.width) // 2, top + (height - screen.height) // 2)
        if box is not None:
            piece = _fitted(box, *_BOX)
            place(piece, _LEFT, _FLOOR - piece.height)
        if media is not None:
            piece = _fitted(media, *_MEDIA)
            place(piece, _RIGHT - piece.width, _FLOOR - piece.height)
        if marquee is not None:
            piece = _fitted(marquee, *_MARQUEE)
            place(piece, _RIGHT - piece.width, _MARQUEE_TOP)
        return out

    if marquee is not None:
        piece = _fitted(marquee, *_MARQUEE_ALONE)
        place(piece, (out.width - piece.width) // 2, _MARQUEE_ALONE_TOP)
    pieces = []
    if box is not None:
        pieces.append(_fitted(box, *_BOX_ALONE))
    if media is not None:   # the only piece gets the space of the box
        pieces.append(_fitted(media, *(_MEDIA_ALONE if pieces else _BOX_ALONE)))
    left = (out.width - sum(p.width for p in pieces) - _GAP * (len(pieces) - 1)) // 2
    for piece in pieces:
        width = piece.width
        place(piece, left, _FLOOR_ALONE - piece.height)
        left += width + _GAP
    return out


def _fitted(img: Image, width: int, height: int) -> Image:
    """A copy without its transparent border, as large as the space allows."""
    out = img.clone()
    out.crop(*_visible(out))
    out.reset_coords()
    scale = min(width / out.width, height / out.height)
    out.resize(max(1, round(out.width * scale)), max(1, round(out.height * scale)))
    return out


def _visible(img: Image) -> tuple[int, int, int, int]:
    """The rectangle (left, top, right, bottom) with all that is not transparent."""
    w, h = img.size
    with img.clone() as copy:
        copy.depth = 8
        alpha = bytes(copy.export_pixels(channel_map="A", storage="char"))
    rows = [y for y in range(h) if any(alpha[y * w:(y + 1) * w])]
    if not rows:
        return 0, 0, w, h
    columns = [x for x in range(w) if any(alpha[x::w])]
    return columns[0], rows[0], columns[-1] + 1, rows[-1] + 1


def _screen(screenshot: Image, width: int, height: int, frame: bool) -> Image:
    """The screenshot with round corners and, when *frame* is set, a light frame."""
    border = _FRAME if frame else 0
    width, height = width - 2 * border, height - 2 * border
    scale  = min(width / screenshot.width, height / screenshot.height)
    size   = [max(1, round(side * scale)) for side in screenshot.size]
    with screenshot.clone() as img:
        if scale >= 2:   # an old console: its pixels stay sharp
            img.sample(*(side * ceil(scale) for side in img.size))
        img.resize(*size)
        with _rounded(*size, _RADIUS, "white") as mask:
            img.composite(mask, operator="dst_in")
        out = _rounded(size[0] + 2 * border, size[1] + 2 * border, _FRAME_RADIUS, _FRAME_COLOR) \
            if frame else transparent(*size)
        out.composite(img, left=border, top=border, operator="over")
    return out


def _rounded(width: int, height: int, radius: int, color: str) -> Image:
    out = transparent(width, height)
    with Drawing() as draw, Color(color) as fill:
        draw.fill_color = fill
        draw.rectangle(left=0, top=0, width=width - 1, height=height - 1, radius=radius)
        draw(out)
    return out


def _draw_shadow(out: Image, piece: Image, left: int, top: int) -> None:
    """Put a soft black copy of *piece* on *out*, a little below its place."""
    pad = 3 * _SHADOW_BLUR
    with transparent(piece.width + 2 * pad, piece.height + 2 * pad) as layer, \
         Image(width=layer.width, height=layer.height, background=Color("black")) as black:
        layer.composite(piece, left=pad, top=pad, operator="over")
        black.alpha_channel = "set"
        black.composite(layer, operator="dst_in")
        soft_blur(black, _SHADOW_BLUR)
        with scale_alpha(black, _SHADOW_OPACITY) as soft:
            out.composite(soft, left=left - pad + _SHADOW_X, top=top - pad + _SHADOW_Y, operator="over")
