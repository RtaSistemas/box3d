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

from engine.blending import alpha_bytes, describe, is_rgba, scale_alpha, soft_blur
from engine.ground import transparent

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
_MEDIA_MIN               = 0.5   # smallest height of a medium in proportion, as a part of its area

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
    media_scale: float | None = None,
) -> Image:
    """
    Return the mix of one game.  *media* is its cartridge or its disc.

    *media_scale* is the real height of the medium divided by the real height of
    the box: the two pieces then have their real proportion.  Only a very small
    medium is larger, because its label must stay legible.  Without it, each piece
    is as large as its area allows.

    The place of a missing piece stays empty.  Without a screenshot, the box and
    the medium stand side by side in the center, below the marquee.
    """
    for name, img in (("box", box), ("media", media), ("marquee", marquee), ("screenshot", screenshot)):
        assert img is None or is_rgba(img), f"{name} must be RGBA, got {describe(img)}"

    assert media_scale is None or media_scale > 0, f"media_scale={media_scale} must be positive"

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
        box, media = _sized(box, media, _BOX, _MEDIA, media_scale)
        if box is not None:
            place(box, _LEFT, _FLOOR - box.height)
        if media is not None:
            place(media, _RIGHT - media.width, _FLOOR - media.height)
        if marquee is not None:
            piece = _fitted(marquee, *_MARQUEE)
            place(piece, _RIGHT - piece.width, _MARQUEE_TOP)
        return out

    if marquee is not None:
        piece = _fitted(marquee, *_MARQUEE_ALONE)
        place(piece, (out.width - piece.width) // 2, _MARQUEE_ALONE_TOP)
    # The only piece gets the space of the box.
    sized  = _sized(box, media, _BOX_ALONE, _MEDIA_ALONE if box is not None else _BOX_ALONE, media_scale)
    pieces = [piece for piece in sized if piece is not None]
    left = (out.width - sum(p.width for p in pieces) - _GAP * (len(pieces) - 1)) // 2
    for piece in pieces:
        width = piece.width
        place(piece, left, _FLOOR_ALONE - piece.height)
        left += width + _GAP
    return out


def _sized(box: Image | None, media: Image | None, box_area: tuple[int, int], media_area: tuple[int, int],
           media_scale: float | None) -> tuple[Image | None, Image | None]:
    """Copies of the two pieces at their size in the mix."""
    box, media = (None if img is None else _cropped(img) for img in (box, media))
    box_factor, media_factor = (0 if img is None else min(area[0] / img.width, area[1] / img.height)
                                for img, area in ((box, box_area), (media, media_area)))
    if media_scale is not None and box is not None and media is not None:
        height       = max(box.height * box_factor * media_scale, media_area[1] * _MEDIA_MIN)
        media_factor = height / media.height
        # A large medium makes the two pieces smaller: they stay in proportion and side by side.
        shrink = min(1, box_area[1] / height,
                     (_RIGHT - _LEFT - _GAP) / (box.width * box_factor + media.width * media_factor))
        box_factor, media_factor = box_factor * shrink, media_factor * shrink
    for img, factor in ((box, box_factor), (media, media_factor)):
        if img is not None:
            img.resize(max(1, round(img.width * factor)), max(1, round(img.height * factor)))
    return box, media


def _fitted(img: Image, width: int, height: int) -> Image:
    """A copy without its transparent border, as large as the space allows."""
    out   = _cropped(img)
    scale = min(width / out.width, height / out.height)
    out.resize(max(1, round(out.width * scale)), max(1, round(out.height * scale)))
    return out


def _cropped(img: Image) -> Image:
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
        soft_blur(black, _SHADOW_BLUR, keep=3)
        with scale_alpha(black, _SHADOW_OPACITY) as soft:
            out.composite(soft, left=left - pad + _SHADOW_X, top=top - pad + _SHADOW_Y, operator="over")
