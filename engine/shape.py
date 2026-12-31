"""
engine/shape.py — Shape of the cover
=====================================
The four corners of a cover make a shape with straight sides.  A ``CoverShape``
rounds the corners, or makes a disc of it.  ``outlines`` gives the lines, for the
Designer; ``shape_mask`` gives the picture that cuts the cover.
"""

from __future__ import annotations

import math

from wand.color import Color
from wand.drawing import Drawing
from wand.image import Image

from core.models import CoverShape, ProfileGeometry
from engine.blending import describe, grey_to_alpha, is_rgba

Point = tuple[float, float]

# Corner → its side: -1 is left or top, 1 is right or bottom.  In the order of a quad.
_SIDES = {"tl": (-1, -1), "tr": (1, -1), "br": (1, 1), "bl": (-1, 1)}


class Plane:
    """The perspective that puts a flat *w* × *h* rectangle on a quad (TL, TR, BR, BL)."""

    def __init__(self, quad: list[Point], w: float, h: float) -> None:
        (x0, y0), (x1, y1), (x2, y2), (x3, y3) = quad
        dx1, dx2, sx = x1 - x2, x3 - x2, x0 - x1 + x2 - x3
        dy1, dy2, sy = y1 - y2, y3 - y2, y0 - y1 + y2 - y3
        den = dx1 * dy2 - dx2 * dy1
        if not den or w <= 0 or h <= 0:
            raise ValueError("the quad has no area")
        g, i = (sx * dy2 - dx2 * sy) / den, (dx1 * sy - sx * dy1) / den
        self._m = (x1 - x0 + g * x1, x3 - x0 + i * x3, x0,
                   y1 - y0 + g * y1, y3 - y0 + i * y3, y0, g, i)
        self.w, self.h = w, h

    def to_quad(self, x: float, y: float) -> list[float]:
        a, b, c, d, e, f, g, i = self._m
        u, v = x / self.w, y / self.h
        z    = g * u + i * v + 1
        if z <= 0:
            raise ValueError("behind the horizon of the perspective")
        return [(a * u + b * v + c) / z, (d * u + e * v + f) / z]

    def to_flat(self, x: float, y: float) -> tuple[float, float]:
        a, b, c, d, e, f, g, i = self._m
        a, b, d, e = a - g * x, b - i * x, d - g * y, e - i * y
        den = a * e - b * d
        if not den:
            raise ValueError("on the horizon of the perspective")
        u, v = ((x - c) * e - b * (y - f)) / den, (a * (y - f) - (x - c) * d) / den
        return u * self.w, v * self.h


def outlines(shape: CoverShape, plane: Plane, aspect: float | None = None, spine: bool = False) -> list[list[Point]]:
    """
    The lines of *shape* on the template: the outer one, and the hole of a disc.

    *aspect* is the real width / height of the cover.  With a *spine*, the corners beside it stay square.
    """
    if shape.kind == "disc":
        return [_ellipse(plane, size) for size in (1, shape.hole) if size]
    line: list[Point] = []
    for corner, (sx, sy) in _SIDES.items():
        if spine and sx < 0:
            line.append(_at(plane, sx, sy))
        else:
            arc = _arc(plane, corner, shape.radius, aspect)
            line += arc[::-1] if sx * sy > 0 else arc   # all clockwise
    return [line]


def shape_mask(geom: ProfileGeometry) -> Image:
    """
    A picture of the size of the template whose alpha tells where the cover and the spine show.

    The straight sides are not in it: the perspective already makes their edges smooth, and
    to do it two times would show a line between the cover and the spine.
    """
    shape = geom.cover_shape
    assert shape is not None, "the profile has no cover_shape"
    plane = Plane(geom.cover_quad.as_list(), geom.cover_w, geom.cover_h)
    disc  = shape.kind == "disc"
    with Image(width=geom.template_w, height=geom.template_h, background=Color("#000000" if disc else "#ffffff")) as grey:
        if disc:
            for color, line in zip(("#ffffff", "#000000"), outlines(shape, plane)):
                _fill(grey, line, color)
        else:
            out = .01 * min(geom.cover_w, geom.cover_h)   # a little more than the corner
            for corner, (sx, sy) in _SIDES.items():
                if geom.spine_quad is not None and sx < 0:
                    continue
                arc    = _arc(plane, corner, shape.radius, geom.cover_aspect)
                rx, ry = _radii(plane, shape.radius, geom.cover_aspect)
                _fill(grey, [*arc, _at(plane, sx, sy, (out, -ry)), _at(plane, sx, sy, (out, out)),
                             _at(plane, sx, sy, (-rx, out))], "#000000")
        return grey_to_alpha(grey)


def cut_faces(template: Image, geom: ProfileGeometry, mask_img: Image | None = None) -> Image:
    """
    Return *template* with holes where the cover and the spine show.

    A hole is a few pixels smaller than its face.  Thus the edge of the template covers the edge
    of the picture, and there is no gap.  *mask_img* is the shape of the cover, as in ``compose_cover``.
    """
    assert is_rgba(template), f"template must be RGBA, got {describe(template)}"
    out = template.clone()
    # One hole for each face: where they touch, a thin edge of the template hides the joint.
    for quad in (geom.spine_quad, geom.cover_quad):
        if quad is None:
            continue
        with Image(width=template.width, height=template.height, background=Color("#000000")) as grey:
            _fill(grey, quad.as_list(), "#ffffff")
            face = grey_to_alpha(grey)
        with face:
            if mask_img is not None:
                face.composite(mask_img, operator="dst_in")
            face.alpha_channel = "extract"
            face.virtual_pixel = "edge"
            face.blur(radius=0, sigma=1.5)
            face.level(black=.9, white=.99)   # only what is well inside stays
            face.alpha_channel = "copy"
            out.composite(face, operator="dst_out")
    return out


# ---------------------------------------------------------------------------
# Lines
# ---------------------------------------------------------------------------

def _at(plane: Plane, sx: int, sy: int, off: Point = (0, 0)) -> Point:
    """The corner at the sides *sx* and *sy*, moved *off* flat pixels to the outside."""
    x, y = (plane.w if sx > 0 else 0) + sx * off[0], (plane.h if sy > 0 else 0) + sy * off[1]
    return tuple(plane.to_quad(x, y))


def _radii(plane: Plane, radius: float, aspect: float | None) -> Point:
    """The flat size is not always the real one: with *aspect*, the corners are round on the real cover."""
    real_w = aspect * plane.h if aspect else plane.w
    return min(radius, .5) * plane.w, min(radius * real_w, plane.h / 2)


def _arc(plane: Plane, corner: str, radius: float, aspect: float | None) -> list[Point]:
    """The round corner, from its horizontal side to its vertical one."""
    (sx, sy), (rx, ry) = _SIDES[corner], _radii(plane, radius, aspect)
    steps = [math.pi / 2 * i / 24 for i in range(25)]
    return [_at(plane, sx, sy, (rx * (math.sin(a) - 1), ry * (math.cos(a) - 1))) for a in steps]


def _ellipse(plane: Plane, size: float) -> list[Point]:
    turns = [math.tau * i / 360 for i in range(360)]
    return [tuple(plane.to_quad(plane.w / 2 * (1 + size * math.cos(a)), plane.h / 2 * (1 + size * math.sin(a))))
            for a in turns]


def _fill(img: Image, points: list[Point], color: str) -> None:
    with Drawing() as draw:
        draw.fill_color = Color(color)
        draw.polygon([(float(x), float(y)) for x, y in points])
        draw(img)
