"""
engine/perspective.py — Perspective warp
==========================================
Maps a source image onto a quadrilateral with ImageMagick's
``-distort Perspective``.

The distort samples the *original* source pixels once, using Elliptical
Weighted Average (EWA) resampling.  Resizing the source to the face size
first — as earlier versions did — resampled the artwork twice and lost detail.

Quad edges are anti-aliased by the distort itself, so no feathering is needed.
"""

from __future__ import annotations

import math

from wand.color import Color
from wand.image import Image
from wand.version import MAGICK_VERSION

# warp_kernel option → (B, C) coefficients of ImageMagick's cubic EWA filter.
# Set as coefficients, not by filter name: ImageMagick 7 silently ignores a
# name set through the "filter:filter" artifact when distorting.
_FILTERS: dict[str, tuple[str, str]] = {
    "robidoux": ("0.37821575509399867", "0.31089212245300067"),
    "catrom":   ("0", "0.5"),
}

Point = tuple[float, float]
Box   = tuple[float, float, float, float]


def get_backend_label(kernel: str) -> str:
    """Return a log label naming the ImageMagick build and the filter in use."""
    return f"{' '.join(MAGICK_VERSION.split()[:3])} — filter={kernel}"


def fit_box(src_w: int, src_h: int, target_w: float, target_h: float, mode: str) -> Box:
    """
    Return the region of the source, in source pixels, that fills the face.

    *target_w* : *target_h* is the real aspect ratio of the face, without perspective.

    ``"stretch"`` — the whole source.
    ``"crop"``    — the largest centred region with the face aspect ratio.
    ``"fit"``     — the smallest centred region with that ratio containing the
                    whole source; it extends past the source, and the excess
                    is transparent.
    """
    if mode == "stretch":
        return (0, 0, src_w, src_h)

    pick   = min if mode == "fit" else max
    scale  = pick(target_w / src_w, target_h / src_h)
    w, h   = target_w / scale, target_h / scale
    x0, y0 = (src_w - w) / 2, (src_h - h) / 2
    return (x0, y0, x0 + w, y0 + h)


def warp(
    src:      Image,
    canvas_w: int,
    canvas_h: int,
    dst_pts:  list[Point],
    box:      Box | None = None,
    kernel:   str = "robidoux",
) -> Image:
    """
    Return a transparent *canvas_w* × *canvas_h* image with *src* warped so its
    corners land on *dst_pts* (TL, TR, BR, BL order).

    *box* selects the source region to map (see :func:`fit_box`); parts of it
    outside the source are transparent.  *kernel* is a key of ``_FILTERS``.
    """
    x0, y0, x1, y1 = box or (0, 0, src.width, src.height)

    out = src.clone()

    # Pixels outside the box must not spill past the quad, so crop them away.
    left, top     = max(0, round(x0)), max(0, round(y0))
    right, bottom = min(src.width, round(x1)), min(src.height, round(y1))
    if (left, top, right, bottom) != (0, 0, src.width, src.height):
        out.crop(left, top, max(right, left + 1), max(bottom, top + 1))
        x0, y0, x1, y1 = x0 - left, y0 - top, x1 - left, y1 - top
    out.reset_coords()

    src_pts = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    out.virtual_pixel = "transparent"
    out.artifacts["filter:b"], out.artifacts["filter:c"] = _FILTERS[kernel]
    # With a strong perspective the canvas can reach behind the horizon, which is gray by default.
    out.matte_color = Color("#00000000")
    # Only the area of the quad: a spine is a small part of the canvas.  The soft edge of a small picture is larger.
    margin = 2 + math.ceil(max(
        max(math.dist(dst_pts[0], dst_pts[1]), math.dist(dst_pts[3], dst_pts[2])) / (x1 - x0),
        max(math.dist(dst_pts[0], dst_pts[3]), math.dist(dst_pts[1], dst_pts[2])) / (y1 - y0)))
    xs, ys = zip(*dst_pts)
    left, right = max(0, math.floor(min(xs)) - margin), min(canvas_w, math.ceil(max(xs)) + margin)
    top, bottom = max(0, math.floor(min(ys)) - margin), min(canvas_h, math.ceil(max(ys)) + margin)
    canvas = Image(width=canvas_w, height=canvas_h, background=Color("#00000000"))
    if left < right and top < bottom:
        out.artifacts["distort:viewport"] = f"{right - left}x{bottom - top}+{left}+{top}"
        out.distort("perspective", [
            float(v) for s, d in zip(src_pts, dst_pts) for v in (*s, *d)
        ])
        out.reset_coords()
        canvas.composite(out, left=left, top=top, operator="copy")
    out.close()
    return canvas
