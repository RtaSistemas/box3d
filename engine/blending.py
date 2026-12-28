"""
engine/blending.py — Image blending operations
================================================
Stateless ImageMagick (Wand) operations.  They know nothing about profiles
or the pipeline, and never modify their arguments.

    screen_over         — alpha-weighted Screen blend (template lighting)
    scale_alpha         — multiply the alpha channel (opacity)
    apply_color_matrix  — diagonal RGB scale
    smooth_alpha        — anti-alias a hard template silhouette
    grey_to_alpha       — turn a black and white picture into a mask

Blending happens in sRGB because the profile templates were authored that
way; see ADR-009.

The engine gives all colors as numbers, never as names such as "black":
ImageMagick 6 can fail to find a name while other threads look for one.
"""

from __future__ import annotations

from wand.color import Color
from wand.image import Image


# Gray of the plain plastic in a neutral template.  There is space above it for lit edges.
NEUTRAL = 160


def is_rgba(img: Image) -> bool:
    """True when *img* is sRGB with an active alpha channel (engine contract)."""
    return img.colorspace == "srgb" and bool(img.alpha_channel)


def describe(img: Image) -> str:
    """Short pixel-format description for assertion messages."""
    return f"{img.colorspace}, alpha={bool(img.alpha_channel)}"


def screen_over(dst: Image, src: Image) -> Image:
    """
    Screen-blend *src* over *dst*, weighted by the alpha of *src*.

    Where *dst* is opaque::

        result = dst × (1 − src_a) + screen(dst, src) × src_a

    Where *dst* is transparent the result is simply *src*, so the template
    frame outside the warped faces keeps its own colour and alpha.

    ImageMagick 6 and 7 disagree on ``screen`` over transparent pixels.  The
    Screen step therefore runs on opaque images only, and alpha is applied by
    the final ``over``, which behaves identically in both versions.
    """
    assert is_rgba(dst), f"dst must be RGBA, got {describe(dst)}"
    assert is_rgba(src), f"src must be RGBA, got {describe(src)}"

    out = dst.clone()
    with Image(width=dst.width, height=dst.height, background=Color("#000000")) as backdrop, \
         src.clone() as lit:
        backdrop.composite(dst, operator="over")
        lit.alpha_channel = "off"
        lit.composite(backdrop, operator="screen")
        lit.alpha_channel = "set"
        lit.composite(src, operator="dst_in")   # restore the alpha of src
        out.composite(lit, operator="over")
    return out


def scale_alpha(img: Image, factor: float) -> Image:
    """Return a copy of *img* with its alpha channel multiplied by *factor*."""
    out = img.clone()
    out.evaluate("multiply", factor, channel="alpha")
    return out


def apply_color_matrix(img: Image, matrix_str: str) -> Image:
    """
    Return a copy of *img* with its RGB channels scaled by a diagonal matrix.

    *matrix_str* is the ``"R 0 0  0 G 0  0 0 B"`` string produced by
    :func:`cli.utils.parse_rgb_str`.  Alpha is unchanged.
    """
    v   = [float(x) for x in matrix_str.split()]
    out = img.clone()
    out.color_matrix([v[0:3], v[3:6], v[6:9]])
    out.clamp()   # HDRI builds (ImageMagick 7) keep values above white otherwise
    return out


def paint_plastic(body: Image, color: str, light: Image | None = None) -> Image:
    """
    Return the neutral template *body* in *color* (``"#rrggbb"``).

    The gray ``NEUTRAL`` becomes *color*; darker grays become its shadows.  *light* holds the
    reflections.  They are added after the color, so black plastic shines and red plastic
    has white reflections.  The alpha channel of *body* does not change.
    """
    assert is_rgba(body), f"body must be RGBA, got {describe(body)}"
    r, g, b = (int(color[i:i + 2], 16) / NEUTRAL for i in (1, 3, 5))
    out = apply_color_matrix(body, f"{r} 0 0  0 {g} 0  0 0 {b}")
    if light is not None:
        with light.clone() as shine:
            shine.alpha_channel = "off"
            out.alpha_channel   = "off"
            out.composite(shine, operator="screen")
            out.alpha_channel   = "set"
            out.composite(body, operator="dst_in")   # restore the alpha of body
    return out


def grey_to_alpha(img: Image) -> Image:
    """Return a mask whose alpha is the brightness of *img*; transparent parts count as black."""
    out = Image(width=img.width, height=img.height, background=Color("#000000"))
    out.composite(img, operator="over")
    out.alpha_channel = "copy"
    return out


def smooth_alpha(img: Image, radius: float = 1.5) -> Image:
    """
    Return a copy of *img* whose alpha edge is anti-aliased; RGB is unchanged.

    The alpha is thresholded at 50 % first, which removes stray semi-transparent
    pixels, then blurred with a Gaussian of sigma *radius*.
    """
    out = img.clone()
    out.alpha_channel = "off"
    out.alpha_channel = "set"          # opaque, original RGB everywhere
    with img.clone() as mask:
        mask.alpha_channel = "extract"
        mask.threshold(0.5)
        mask.virtual_pixel = "edge"
        mask.blur(radius=0, sigma=radius)
        mask.alpha_channel = "copy"    # grey level → alpha
        out.composite(mask, operator="dst_in")
    return out


def soft_blur(img: Image, sigma: float, keep: int = 8) -> None:
    """
    Gaussian blur in place, at reduced size: the result looks the same and is much faster.

    *keep* pixels or more of blur stay at the reduced size: they hide the resizing.
    A plain shadow needs fewer than a picture.
    """
    size   = img.size
    factor = max(1, int(sigma // keep))
    if factor > 1:
        img.resize(*(max(1, side // factor) for side in size), filter="triangle")
    img.blur(radius=0, sigma=sigma / factor)
    if factor > 1:
        img.resize(*size, filter="triangle")


def scaled(img: Image, percent: int) -> Image:
    """A copy of *img* with *percent* of its width and height."""
    out = img.clone()
    if percent != 100:
        out.resize(*(max(1, round(side * percent / 100)) for side in img.size), filter="lanczos")
    return out


def alpha_bytes(img: Image) -> bytes:
    """The alpha of each pixel, 0 to 255, row after row."""
    with img.clone() as copy:
        copy.depth = 8
        return copy.make_blob("rgba")[3::4]
