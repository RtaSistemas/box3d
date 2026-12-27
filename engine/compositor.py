"""
engine/compositor.py — Per-cover compositor
============================================
``compose_cover`` is the single public entry point for compositing one
cover image into a finished 3-D box.

Zero I/O: all inputs are pre-loaded RGBA images.  No reads, no
writes, no disk access of any kind occur in this module.  All I/O is
concentrated in ``core/pipeline.py``.
"""

from __future__ import annotations

import dataclasses

from wand.color import Color
from wand.image import Image

from core.models import LogoSlot, Profile, ProfileGeometry, RenderOptions, SpineLayout
from engine.blending import (
    apply_color_matrix, describe, is_rgba, scale_alpha, screen_over,
)
from engine.ground import add_ground
from engine.perspective import fit_box, warp
from engine.spine_builder import build_cover_logos, build_label, build_spine
from engine.title import render_title


def compose_cover(
    cover_img:    Image,
    profile:      Profile,
    options:      RenderOptions,
    game_logo:    Image | None = None,
    top_logo:     Image | None = None,
    bottom_logo:  Image | None = None,
    template_img: Image | None = None,
    title:        str | None = None,
    mask_img:     Image | None = None,
    spine_art:    Image | None = None,
) -> Image:
    """
    Compose a complete 3-D box, a cartridge or a disc, from pre-loaded images.

    *title* is written on the spine, or on the label, when there is no *game_logo*.
    The alpha channel of *mask_img* tells where the cover and the spine show (``None`` = everywhere).
    *spine_art* is a picture of the complete spine, which takes the place of the blurred cover.

    Pure function: no disk I/O, no side effects.
    Returns the final composited RGBA image.
    """
    # Contract assertions — validate inputs at the public boundary
    assert cover_img is not None, "cover_img must not be None"
    assert is_rgba(cover_img), \
        f"cover_img must be RGBA mode, got {describe(cover_img)}"
    assert cover_img.width > 0 and cover_img.height > 0, \
        f"cover_img dimensions must be positive, got {cover_img.size}"
    if template_img is not None:
        assert is_rgba(template_img), \
            f"template_img must be RGBA mode, got {describe(template_img)}"

    geom   = _effective_geometry(profile, options)
    layout = _effective_layout(profile, options)

    spine_strip: Image | None = None
    if geom.spine_quad is not None and not options.no_spine:
        if game_logo is None and title and spine_art is None:
            game_logo = _title_for(
                layout.game, title, options,
                # On a plain spine, dark or white letters stand out without an outline.
                color   = "#58585c" if geom.spine_color and _is_light(geom.spine_color) else "white",
                outline = geom.spine_color is None,
            )
        spine_strip = build_spine(
            cover        = cover_img,
            geom         = geom,
            layout       = layout,
            blur_radius  = options.blur_radius,
            darken_alpha = geom.spine_darken,
            game_logo    = game_logo,
            top_logo     = top_logo,
            bottom_logo  = bottom_logo,
            art          = spine_art,
        )

    if (slot := geom.cover_logo) is not None and options.art != "cover":
        logo = game_logo or (_title_for(slot, title, options) if title else None)
        if logo is not None:   # otherwise the label shows the cover itself
            cover_img = build_label(cover_img, geom, options.blur_radius, geom.spine_darken, logo)

    result = _composite(
        cover_img         = cover_img,
        spine_img         = spine_strip,
        geom              = geom,
        rgb_matrix        = options.rgb_matrix,
        template_opacity  = options.template_opacity,
        template_img      = template_img,
        warp_kernel       = options.warp_kernel,
        mask_img          = mask_img,
        logos_img         = build_cover_logos(geom, top_logo, bottom_logo) if geom.spine_quad is None else None,
    )
    if options.shadow or options.reflection:
        result = add_ground(result, shadow=options.shadow, reflection=options.reflection)
    return result


# ---------------------------------------------------------------------------
# Composite pipeline
# ---------------------------------------------------------------------------

def _composite(
    cover_img:        Image,
    spine_img:        Image | None,
    geom:             ProfileGeometry,
    rgb_matrix:       str | None,
    template_img:     Image,
    template_opacity: float = 1.0,
    warp_kernel:      str = "robidoux",
    mask_img:         Image | None = None,
    logos_img:        Image | None = None,
) -> Image:
    """Spine warp → cover warp → template Screen blend.

    The output silhouette is the union of the three layers, which is what the
    ``over`` operator produces; no separate clipping mask is needed.
    *spine_img* is ``None`` in ``--no-spine`` mode and for profiles without a spine.
    """
    assert template_img is not None, (
        "template_img is required — engine/ must not perform disk I/O. "
        "Pre-load the template in the pipeline layer."
    )
    tw, th = template_img.size
    canvas = Image(width=tw, height=th, background=Color("transparent"))

    if spine_img is not None:
        with warp(spine_img, tw, th, geom.spine_quad.as_list(), kernel=warp_kernel) as face:
            canvas.composite(face, operator="over")

    aspect = geom.cover_aspect or geom.cover_w / geom.cover_h
    box = fit_box(*cover_img.size, aspect, 1, geom.cover_fit)
    with warp(cover_img, tw, th, geom.cover_quad.as_list(), box, kernel=warp_kernel) as face:
        if logos_img is not None:
            with warp(logos_img, tw, th, geom.cover_quad.as_list(), kernel=warp_kernel) as logos:
                face.composite(logos, operator="over")
        canvas.composite(face, operator="over")
    if mask_img is not None:
        canvas.composite(mask_img, operator="dst_in")

    template = template_img
    if rgb_matrix:
        template = apply_color_matrix(template, rgb_matrix)
    if template_opacity < 1.0:
        template = scale_alpha(template, template_opacity)
    return screen_over(canvas, template)


# ---------------------------------------------------------------------------
# Effective geometry / layout (CLI overrides applied)
# ---------------------------------------------------------------------------

def _title_for(slot: LogoSlot, title: str, options: RenderOptions, **style) -> Image | None:
    """The title in the size of *slot*, which is measured upright; the text can run along it."""
    along = slot.rotate % 180 == 90
    return render_title(title, width=slot.max_h if along else slot.max_w,
                        height=slot.max_w if along else slot.max_h, font=options.title_font, **style)


def _is_light(color: str) -> bool:
    """True when dark text reads better than white on *color* (``#rrggbb``)."""
    r, g, b = (int(color[i:i + 2], 16) for i in (1, 3, 5))
    return 0.299 * r + 0.587 * g + 0.114 * b > 128


def _effective_geometry(profile: Profile, options: RenderOptions) -> ProfileGeometry:
    """Return a geometry object with any CLI overrides applied."""
    geom = profile.geometry
    overrides = {}
    if options.cover_fit    is not None: overrides["cover_fit"]    = options.cover_fit
    if options.spine_source is not None: overrides["spine_source"] = options.spine_source
    if options.darken_alpha is not None: overrides["spine_darken"] = options.darken_alpha
    return dataclasses.replace(geom, **overrides) if overrides else geom


def _effective_layout(profile: Profile, options: RenderOptions) -> SpineLayout:
    """Return a layout object with any CLI overrides applied."""
    layout = profile.layout
    if options.no_rotate:
        layout = dataclasses.replace(
            layout,
            game   = dataclasses.replace(layout.game,   rotate=0),
            top    = dataclasses.replace(layout.top,     rotate=0),
            bottom = dataclasses.replace(layout.bottom,  rotate=0),
        )
    return layout
