"""tests/helpers.py — Small Wand helpers shared by the test modules."""

from __future__ import annotations

import numpy as np
from wand.color import Color
from wand.image import Image

from core.pipeline import _safe_open as load  # noqa: F401  (same loader as production)


def solid(size: tuple[int, int], rgba: tuple[int, int, int, int]) -> Image:
    """Return a single-colour RGBA image; channel values are 0-255."""
    r, g, b, a = rgba
    with Color(f"rgba({r},{g},{b},{a / 255:.6f})") as color:
        return Image(width=size[0], height=size[1], background=color)


def solid_rgb(size: tuple[int, int], rgb: tuple[int, int, int]) -> Image:
    """Return a single-colour image without an alpha channel."""
    img = solid(size, (*rgb, 255))
    img.alpha_channel = False
    return img


def pixels(img: Image) -> np.ndarray:
    """Return the image as an (H, W, 4) uint8 array."""
    with img.clone() as copy:
        copy.depth = 8
        blob = copy.make_blob("rgba")
    return np.frombuffer(blob, np.uint8).reshape(img.height, img.width, 4)


def px(img: Image, x: int, y: int) -> tuple[int, int, int, int]:
    """Return one pixel as 0-255 RGBA integers."""
    return tuple(int(v) for v in pixels(img)[y, x])
