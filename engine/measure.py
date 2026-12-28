"""
engine/measure.py — Cover measurements for the pre-batch check
================================================================
Pure functions; ``core/triage.py`` decides what the numbers mean.
"""

from __future__ import annotations

from wand.color import Color
from wand.image import Image

from engine.blending import describe, is_rgba


def measure(img: Image) -> tuple[float, float, int]:
    """
    Return ``(contrast, sharpness, fingerprint)`` of *img*.

    contrast:    standard deviation of the grey values, 0–1 (0 = one flat colour).
    sharpness:   how much a slight blur changes the picture, relative to its contrast,
                 so that calm artwork is not mistaken for a blurred one (0 = blurred).
    fingerprint: 64-bit dHash; similar pictures differ in few bits.
    """
    assert is_rgba(img), f"img must be RGBA, got {describe(img)}"
    # Same scale for every cover, so that the numbers are comparable.
    with Image(width=img.width, height=img.height, background=Color("#000000")) as grey:
        grey.composite(img, operator="over")
        grey.transform(resize="512x512>")
        grey.transform_colorspace("gray")
        with grey.clone() as blurred:
            blurred.gaussian_blur(radius=0, sigma=2)
            pixels = _grey_bytes(grey)
            soft   = _grey_bytes(blurred)
        grey.resize(9, 8)
        tiny = _grey_bytes(grey)

    count     = len(pixels)
    mean      = sum(pixels) / count
    contrast  = (sum((p - mean) ** 2 for p in pixels) / count) ** 0.5 / 255
    detail    = (sum((p - s) ** 2 for p, s in zip(pixels, soft)) / count) ** 0.5 / 255
    sharpness = detail / contrast if contrast else 0.0

    fingerprint = 0
    for i in range(72):
        if i % 9 != 8:
            fingerprint = fingerprint << 1 | (tiny[i] > tiny[i + 1])
    return contrast, sharpness, fingerprint


def _grey_bytes(img: Image) -> bytes:
    img.depth = 8
    return bytes(img.export_pixels(channel_map="I", storage="char"))
