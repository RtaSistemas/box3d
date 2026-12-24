"""
engine/spine_builder.py — 2-D spine strip builder
====================================================
Generates the flat spine strip that is later perspective-warped by the
compositor.  Uses ImageMagick through Wand — in memory, no disk I/O.

Pipeline:
    1. Sample a colour band from the cover (left / right / center), or fill the
       strip with the profile's ``spine_color`` and skip steps 2 and 3.
    2. Scale to spine dimensions and apply Gaussian blur.
    3. Optional dark overlay.
    4. Composite logos (top → game → bottom) with per-slot rotation.
    5. Return the finished RGBA strip.
"""

from __future__ import annotations

import logging

from wand.color import Color
from wand.image import Image

from core.models import LogoSlot, ProfileGeometry, SpineLayout
from engine.blending import scale_alpha

log = logging.getLogger("box3d.spine")


def build_spine(
    cover:        Image,
    geom:         ProfileGeometry,
    layout:       SpineLayout,
    blur_radius:  int,
    darken_alpha: int,
    game_logo:    Image | None,
    top_logo:     Image | None,
    bottom_logo:  Image | None,
) -> Image:
    """
    Build and return the flat 2-D spine strip as an RGBA image of size
    ``(geom.spine_w × geom.spine_h)``.

    All logo arguments are pre-loaded RGBA images (or None).
    No disk I/O occurs in this function.

    Args:
        cover:        Front cover as an RGBA image.
        geom:         Profile geometry (spine dimensions + source config).
        layout:       Logo slot positions and opacity.
        blur_radius:  Gaussian blur radius for the background (>= 0).
        darken_alpha: Opacity of the dark overlay (0–255, 0 = disabled).
        game_logo:    Pre-loaded game marquee image, or None.
        top_logo:     Pre-loaded top spine logo image, or None.
        bottom_logo:  Pre-loaded bottom spine logo image, or None.
    """
    sw, sh = geom.spine_w, geom.spine_h
    cw, ch = cover.size

    # ------------------------------------------------------------------
    # Contract assertions — fail fast on invalid engine state
    # ------------------------------------------------------------------
    assert sw > 0 and sh > 0, \
        f"spine dimensions must be positive, got {sw}x{sh}"
    assert cw > 0 and ch > 0, \
        f"cover dimensions must be positive, got {cw}x{ch}"
    assert blur_radius >= 0, \
        f"blur_radius must be >= 0, got {blur_radius}"
    assert 0 <= darken_alpha <= 255, \
        f"darken_alpha must be in [0, 255], got {darken_alpha}"
    assert 0.0 <= layout.logo_alpha <= 1.0, \
        f"logo_alpha must be in [0.0, 1.0], got {layout.logo_alpha}"
    for slot_name, slot in (
        ("top",    layout.top),
        ("game",   layout.game),
        ("bottom", layout.bottom),
    ):
        assert slot.max_w > 0 and slot.max_h > 0, \
            f"Logo slot '{slot_name}' dimensions must be positive: " \
            f"max_w={slot.max_w}, max_h={slot.max_h}"
        assert 0 <= slot.center_y <= sh, \
            f"Logo slot '{slot_name}' center_y={slot.center_y} " \
            f"is outside spine bounds [0, {sh}]"

    # ------------------------------------------------------------------
    # 1–2. Background: plain colour, or a blurred and darkened cover strip
    # ------------------------------------------------------------------
    if geom.spine_color:
        canvas = Image(width=sw, height=sh, background=Color(geom.spine_color))
        canvas.alpha_channel = "set"
    else:
        canvas = _cover_strip(cover, geom, blur_radius, darken_alpha)

    # ------------------------------------------------------------------
    # 3. Logos: top → game → bottom (per-slot rotation angle)
    # ------------------------------------------------------------------
    for logo, slot in (
        (top_logo,    layout.top),
        (game_logo,   layout.game),
        (bottom_logo, layout.bottom),
    ):
        if logo is not None:
            _paste_logo(canvas, logo, slot, layout.logo_alpha)
    return canvas


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _cover_strip(cover: Image, geom: ProfileGeometry, blur_radius: int, darken_alpha: int) -> Image:
    """Return the spine background sampled from *cover*: blurred, then darkened."""
    sw, sh = geom.spine_w, geom.spine_h
    cw, ch = cover.size
    src_w  = max(10, int(cw * geom.spine_source_frac))
    source = geom.spine_source

    _VALID_SOURCES = {"left", "right", "center"}
    if source not in _VALID_SOURCES:
        log.warning(
            "build_spine: invalid spine_source %r — must be one of %s. "
            "Falling back to 'center'.",
            source, sorted(_VALID_SOURCES),
        )
        source = "center"

    if source == "left":
        x0, x1 = 0, src_w
    elif source == "right":
        x0, x1 = cw - src_w, cw
    else:  # "center"
        x0, x1 = (cw - src_w) // 2, (cw + src_w) // 2
    x0, x1 = max(0, x0), min(cw, x1)

    canvas = cover.clone()
    canvas.crop(x0, 0, x1, ch)
    canvas.reset_coords()
    canvas.resize(sw, sh, filter="lanczos")
    if blur_radius > 0:
        canvas.virtual_pixel = "edge"
        canvas.blur(radius=0, sigma=blur_radius)

    if darken_alpha > 0:
        with Image(width=sw, height=sh,
                   background=Color(f"rgba(0,0,0,{darken_alpha / 255:.6f})")) as overlay:
            canvas.composite(overlay, operator="over")
    return canvas


def _paste_logo(canvas: Image, logo_img: Image, slot: LogoSlot, alpha: float) -> None:
    """
    Rotate, shrink to fit and composite one logo onto *canvas* (in place).

    *canvas* is the strip being built by :func:`build_spine`; *logo_img* is
    shared between threads and is never modified.
    """
    with scale_alpha(logo_img, alpha) as logo:
        if slot.rotate != 0:
            # Profile angles are counter-clockwise; ImageMagick's are clockwise.
            logo.rotate(-slot.rotate, background=Color("transparent"))
            logo.reset_coords()

        # Fit within (max_w × max_h), never upscale
        scale = min(slot.max_w / logo.width, slot.max_h / logo.height, 1.0)
        if scale < 1.0:
            logo.resize(max(1, int(logo.width * scale)),
                        max(1, int(logo.height * scale)), filter="lanczos")

        x = (canvas.width - logo.width) // 2
        y = max(2, min(slot.center_y - logo.height // 2,
                       canvas.height - logo.height - 2))
        canvas.composite(logo, left=x, top=y, operator="over")
