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

from engine.blending import describe, is_rgba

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
        with _reflection(box, side, line, canvas_w, canvas_h, length) as layer:
            out.composite(layer, operator="dst_over")
    return out


def transparent(width: int, height: int) -> Image:
    return Image(width=width, height=height, background=Color("transparent"))


def _ground_line(img: Image) -> list[int]:
    """Return, per column, the y just below the lowest opaque pixel (0 = empty column)."""
    with img.clone() as copy:
        copy.depth = 8
        alpha = bytes(copy.export_pixels(channel_map="A", storage="char"))
    solid = alpha.translate(bytes(int(a >= 128) for a in range(256)))
    return [solid[x::img.width].rfind(1) + 1 for x in range(img.width)]


def _shift_columns(img: Image, offsets: list[int]) -> None:
    """Move every column of *img* down by its own offset (negative = up), in place."""
    reach  = max(1, *(abs(o) for o in offsets))
    levels = [round((0.5 - o / (2 * reach)) * 65535) for o in offsets]
    with Image(width=img.width, height=1, background=Color("black")) as row:
        row.import_pixels(width=img.width, height=1, channel_map="I",
                          storage="short", data=levels)
        row.sample(img.width, img.height)
        img.virtual_pixel = "transparent"
        img.composite(row, operator="displace", arguments=f"0x{reach}")


def soft_blur(img: Image, sigma: float) -> None:
    """Gaussian blur in place, at reduced size: the result looks the same and is much faster."""
    size   = img.size
    factor = max(1, int(sigma // 3))   # keeps 3 px or more of blur, which hides the resizing
    if factor > 1:
        img.resize(*(max(1, side // factor) for side in size), filter="triangle")
    img.blur(radius=0, sigma=sigma / factor)
    if factor > 1:
        img.resize(*size, filter="triangle")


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
        with Image(width=right - left, height=thickness, background=Color("black")) as band:
            strip.composite(band, left=left, top=0, operator="over")
        _shift_columns(strip, [y - top - thickness // 2 if y else 0 for y in line])
        soft_blur(strip, sigma)
        strip.evaluate("multiply", opacity, channel="alpha")
        with transparent(*out.size) as layer:
            layer.composite(strip, left=0, top=top, operator="over")
            out.composite(layer, operator="dst_over")


def _reflection(
    box: Image, side: int, line: list[int], width: int, height: int, length: int,
) -> Image:
    """The box mirrored about the ground line, fading to nothing after *length* pixels."""
    layer = transparent(width, height)
    with box.clone() as mirrored:
        mirrored.flip()
        layer.composite(mirrored, left=side, top=0, operator="over")
    # Row 0 of the mirrored box is its last row; the line sits (box.height - y) below it.
    _shift_columns(layer, [2 * y - box.height if y else 0 for y in line])

    with transparent(width, height) as fade:
        strong = Color(f"rgba(0,0,0,{_REFLECTION_OPACITY})")
        with Image() as ramp:
            ramp.pseudo(width, length, f"gradient:{strong.string}-rgba(0,0,0,0)")
            fade.composite(ramp, left=0, top=0, operator="copy")
        _shift_columns(fade, line)
        layer.composite(fade, operator="dst_in")
    return layer
