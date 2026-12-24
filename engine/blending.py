"""
engine/blending.py — Image blending operations
================================================
All blending functions are pure, stateless, and operate on Pillow images
with NumPy arrays.  They have no knowledge of profiles or the pipeline.

Blend operations implemented:
    alpha_weighted_screen   — Screen blend weighted by source alpha (template blend)
    dst_in                  — silhouette clip (alpha only)
    apply_color_matrix      — diagonal RGB scale
    build_silhouette_mask   — union of alpha channels

Why sRGB and not linear light?
------------------------------
The profile templates were authored in an image editor that blends in sRGB.
Their low-alpha highlights only look right under the same arithmetic: blending
them in linear light lifted the arcade/dvd cover face from ~80 to ~99 mean
level (0-255), washing out the artwork.  See ADR-009.
"""

from __future__ import annotations

import numpy as np
from PIL import Image


# ---------------------------------------------------------------------------
# Public blend operations
# ---------------------------------------------------------------------------

def alpha_weighted_screen(dst: Image.Image, src: Image.Image) -> Image.Image:
    """
    Screen blend weighted by the source alpha channel, computed in sRGB.

    For each pixel::

        screen  = 1 − (1 − dst_rgb) × (1 − src_rgb)
        result  = dst_rgb × (1 − src_alpha) + screen × src_alpha

    The output alpha is max(dst_alpha, src_alpha) — a union of both
    silhouettes.  This is intentional: the template image has opaque pixels
    outside the spine/cover warp area, and those pixels must survive the
    subsequent dst_in clip or the template overlay disappears entirely.
    See ADR-004 for the full rationale.
    """
    assert dst.mode == "RGBA", f"dst must be RGBA, got {dst.mode!r}"
    dst_arr = np.array(dst, dtype=np.uint8)
    src_arr = np.array(src.convert("RGBA"), dtype=np.uint8)

    dst_rgb = dst_arr[:, :, :3].astype(np.float32) / 255.0
    src_rgb = src_arr[:, :, :3].astype(np.float32) / 255.0
    src_a   = src_arr[:, :, 3:4].astype(np.float32) / 255.0  # (H, W, 1)

    screen  = 1.0 - (1.0 - dst_rgb) * (1.0 - src_rgb)
    blended = dst_rgb * (1.0 - src_a) + screen * src_a

    result = np.empty_like(dst_arr)
    result[:, :, :3] = np.clip(np.round(blended * 255.0), 0, 255).astype(np.uint8)
    # Alpha: union of dst and src so the template silhouette survives dst_in.
    result[:, :, 3]  = np.maximum(dst_arr[:, :, 3], src_arr[:, :, 3])

    return Image.fromarray(result, "RGBA")


def dst_in(dst: Image.Image, mask: Image.Image) -> Image.Image:
    """
    DstIn compositing: multiply *dst* alpha by *mask*.
    """
    dst_arr  = np.array(dst, dtype=np.float32, copy=True)
    mask_arr = np.array(mask, dtype=np.float32)

    dst_arr[:, :, 3] = np.clip(dst_arr[:, :, 3] * (mask_arr / 255.0), 0, 255)
    return Image.fromarray(dst_arr.astype(np.uint8), "RGBA")


def apply_color_matrix(img: Image.Image, matrix_str: str) -> Image.Image:
    """
    Apply a diagonal RGB multiplier matrix to *img*.

    Operates in sRGB space by convention — the matrix coefficients are
    typically authored relative to sRGB channel values (e.g. ``--rgb 0.9,0.9,1.1``
    means "reduce red/green by 10 %, boost blue by 10 %").
    """
    parts   = matrix_str.split()
    r, g, b = float(parts[0]), float(parts[4]), float(parts[8])

    rgba_img = img.convert("RGBA")
    alpha    = rgba_img.getchannel("A")

    matrix = (
        r, 0.0, 0.0, 0.0,
        0.0, g, 0.0, 0.0,
        0.0, 0.0, b, 0.0,
    )

    rgb_scaled = rgba_img.convert("RGB").convert("RGB", matrix)
    return Image.merge("RGBA", (*rgb_scaled.split(), alpha))


def build_silhouette_mask(*alpha_sources: Image.Image) -> Image.Image:
    """
    Compute the union of the alpha channels of all *alpha_sources*.
    """
    assert all(src.mode == "RGBA" for src in alpha_sources), \
        "build_silhouette_mask: all sources must be RGBA"
    arrays = [
        np.array(src.getchannel("A"), dtype=np.float32)
        for src in alpha_sources
    ]

    union = arrays[0]
    for a in arrays[1:]:
        union = np.maximum(union, a)

    return Image.fromarray(np.clip(union, 0, 255).astype(np.uint8), "L")
