"""
engine/ground.py — Shadow and reflection under the finished box
=================================================================
Works on the composited render only, so it fits any profile: the line where
the box meets the ground is read from the alpha channel.

The ground line is slanted (perspective), so flipping the whole render would
leave a gap under it.  Instead every pixel column is moved by its own amount,
with ImageMagick's ``displace`` operator.
"""

from __future__ import annotations

from wand.color import Color
from wand.image import Image

from engine.blending import alpha_bytes, describe, is_rgba, soft_blur

# All sizes are fractions of the render height.
_REFLECTION_LENGTH  = 0.22
_REFLECTION_OPACITY = 0.45
# (blur, opacity): a dark line where the box touches the ground, and a soft halo.
_SHADOWS            = ((0.004, 0.75), (0.018, 0.55))
_SHADOW_MARGIN      = 0.05
_MAX_DIM            = 8192   # same ceiling as template and cover images


def add_ground(box: Image, *, shadow: bool, reflection: bool) -> Image:
    """
    Return *box* standing on a transparent ground, with the chosen effects.

    The canvas grows to make room: on the left, right and bottom for the
    shadow, on the bottom for the reflection.  The growth depends only on the
    size of *box*, so every render of a profile keeps the same dimensions; no
    side grows beyond the 8192 px limit.
    """
    assert is_rgba(box), f"box must be RGBA, got {describe(box)}"

    w, h   = box.size
    margin = round(h * _SHADOW_MARGIN) if shadow else 0
    length = round(h * _REFLECTION_LENGTH) if reflection else 0
    side   = min(margin, (_MAX_DIM - w) // 2)
    canvas_w, canvas_h = w + 2 * side, min(h + max(margin, length), _MAX_DIM)

    out = transparent(canvas_w, canvas_h)
    out.composite(box, left=side, top=0, operator="over")
    line = _ground_line(out)
    if not any(line):
        return out   # nothing opaque, nothing to stand on the ground

    if shadow:
        for blur, opacity in _SHADOWS:
            _draw_shadow(out, line, sigma=h * blur, opacity=opacity)
    if reflection:
        _draw_reflection(out, box, side, line, length)
    return out


def transparent(width: int, height: int) -> Image:
    return Image(width=width, height=height, background=Color("#00000000"))


def _ground_line(img: Image) -> list[int]:
    """Return, per column, the y just below the lowest opaque pixel (0 = empty column)."""
    alpha = alpha_bytes(img)
    solid = alpha.translate(bytes(int(a >= 128) for a in range(256)))
    return [solid[x::img.width].rfind(1) + 1 for x in range(img.width)]


def _shift_columns(img: Image, offsets: list[int]) -> None:
    """Move every column of *img* down by its own offset (negative = up), in place."""
    reach  = max(1, *(abs(o) for o in offsets))
    levels = [round((0.5 - o / (2 * reach)) * 65535) for o in offsets]
    with Image(width=img.width, height=1, background=Color("#000000")) as row:
        row.import_pixels(width=img.width, height=1, channel_map="I",
                          storage="short", data=levels)
        row.sample(img.width, img.height)
        img.virtual_pixel = "transparent"
        img.composite(row, operator="displace", arguments=f"0x{reach}")


def _draw_shadow(out: Image, line: list[int], *, sigma: float, opacity: float) -> None:
    """Put a blurred black band that follows the ground line behind the box."""
    thickness = max(2, round(2 * sigma))
    columns   = [x for x, y in enumerate(line) if y]
    left, right = columns[0], columns[-1] + 1
    # Only the strip around the line is blurred: blurring the whole canvas is slow.
    pad    = thickness + round(3 * sigma)
    top    = max(0, min(y for y in line if y) - pad)
    bottom = min(out.height, max(line) + pad)

    with transparent(out.width, bottom - top) as strip:
        with Image(width=right - left, height=thickness, background=Color("#000000")) as band:
            strip.composite(band, left=left, top=0, operator="over")
        _shift_columns(strip, [y - top - thickness // 2 if y else 0 for y in line])
        soft_blur(strip, sigma, keep=3)
        strip.evaluate("multiply", opacity, channel="alpha")
        out.composite(strip, left=0, top=top, operator="dst_over")


def _draw_reflection(out: Image, box: Image, side: int, line: list[int], length: int) -> None:
    """Put the box, mirrored about the ground line, below it.  It fades to nothing after *length* pixels."""
    # Only the rows from the highest ground point down can show it: the whole canvas is slow.
    top    = min(y for y in line if y)
    height = box.height - top + length
    with transparent(out.width, height) as strip, transparent(out.width, height) as fade:
        with box.clone() as mirrored:
            mirrored.flip()
            strip.composite(mirrored, left=side, top=0, operator="over")
        # Row 0 of the mirrored box is its last row; the line sits (box.height - y) below it.
        _shift_columns(strip, [2 * y - box.height - top if y else 0 for y in line])

        strong = Color(f"rgba(0,0,0,{_REFLECTION_OPACITY})")
        with Image() as ramp:
            ramp.pseudo(out.width, length, f"gradient:{strong.string}-rgba(0,0,0,0)")
            fade.composite(ramp, left=0, top=0, operator="copy")
        _shift_columns(fade, [y - top if y else 0 for y in line])
        strip.composite(fade, operator="dst_in")
        out.composite(strip, left=0, top=top, operator="dst_over")
