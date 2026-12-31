"""
tests/test_v2.py — Test suite for box3d v2 architecture
=========================================================
Covers: registry loading, profile parsing, geometry models,
rendering engine helpers, and the full render pipeline.

Run::

    pytest tests/test_v2.py -v
"""

from __future__ import annotations

import dataclasses
import json
import shutil
import sys
import tempfile
from pathlib import Path

import numpy as np
import pytest
from wand.color import Color
from wand.image import Image

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

from core.models    import CoverShape, LogoSlot, ProfileGeometry, Quad, RenderOptions, SpineLayout
from core.pipeline  import RenderPipeline, load_template, template_problem
from core.registry  import ProfileRegistry, ProfileError, _load_profile, parse_profile
from engine.blending    import apply_color_matrix, is_rgba, scale_alpha, screen_over
from engine.perspective import fit_box, warp
from tests.helpers      import load, pixels, px, solid, solid_rgb
from engine.spine_builder import build_spine

ASSETS   = ROOT / "tests" / "assets"
PROFILES = ROOT / "profiles"
CARTRIDGES = ("snes-cart", "n64-cart", "nes-cart", "mega-cart", "gb-cart", "gba-cart", "ds-cart", "3ds-cart",
              "switch-cart", "neogeo-cart", "tg16-cart", "sfc-cart", "atomiswave-cart")   # profiles without a spine


# ===========================================================================
# core/models
# ===========================================================================

class TestModels:

    def test_quad_as_list(self):
        q = Quad(tl=(0,0), tr=(100,0), br=(100,200), bl=(0,200))
        lst = q.as_list()
        assert lst[0] == (0, 0)
        assert lst[2] == (100, 200)

    def test_render_options_defaults(self):
        opts = RenderOptions()
        assert opts.blur_radius  == 20
        assert opts.darken_alpha is None      # the profile decides
        assert opts.output_format == "webp"
        assert opts.workers == 4
        assert opts.no_rotate is False

    def test_render_options_invalid_opacity_raises(self):
        """template_opacity outside [0.0, 1.0] must raise ValueError."""
        with pytest.raises(ValueError, match="template_opacity"):
            RenderOptions(template_opacity=2.0)
        with pytest.raises(ValueError, match="template_opacity"):
            RenderOptions(template_opacity=-0.1)

    def test_render_options_invalid_kernel_raises(self):
        """warp_kernel not in the valid set must raise ValueError."""
        with pytest.raises(ValueError, match="warp_kernel"):
            RenderOptions(warp_kernel="invalid")
        with pytest.raises(ValueError, match="warp_kernel"):
            RenderOptions(warp_kernel="")

    def test_render_options_valid_kernels_accepted(self):
        """All valid warp_kernel values must be accepted without raising."""
        for kernel in ("robidoux", "catrom"):
            opts = RenderOptions(warp_kernel=kernel)
            assert opts.warp_kernel == kernel

    def test_render_options_opacity_boundary_values_accepted(self):
        """template_opacity at exactly 0.0 and 1.0 must be accepted."""
        assert RenderOptions(template_opacity=0.0).template_opacity == 0.0
        assert RenderOptions(template_opacity=1.0).template_opacity == 1.0

    def test_spine_layout_logo_slots(self):
        layout = SpineLayout(
            game   = LogoSlot(max_w=80,  max_h=320, center_y=453, rotate=-90),
            top    = LogoSlot(max_w=80,  max_h=120, center_y=150),
            bottom = LogoSlot(max_w=80,  max_h=80,  center_y=780),
        )
        assert layout.game.max_h == 320
        assert layout.game.rotate == -90
        assert layout.top.rotate  == 0     # default
        assert layout.logo_alpha  == 0.85


# ===========================================================================
# core/registry
# ===========================================================================

DRAWN_PROFILES = ["dvd", "bluray", "switch", "wii", "wii-red", "superfamicom", "snes", "gba",
                  "cd", "saturn", "ds", "3ds", "neogeo", "megadrive"]


class TestRegistry:

    def test_load_all_builtin_profiles(self):
        reg = ProfileRegistry(PROFILES).load()
        assert set(reg.names()) == {"mvs", "arcade", *DRAWN_PROFILES, *CARTRIDGES, *TestDiscs.NAMES}

    def test_mask_of_a_box_cuts_the_cover_and_the_spine(self):
        from core.pipeline import _load_mask, load_template
        from engine.compositor import compose_cover
        p = ProfileRegistry(PROFILES).load().get("neogeo")
        base, mask = load_template(p), pixels(load(p.mask_path))[..., 0]
        out = pixels(compose_cover(solid((300, 300), (255, 255, 255, 255)), p, RenderOptions(darken_alpha=0),
                                   template_img=base, mask_img=_load_mask(p))).astype(int)
        assert abs(out - pixels(base).astype(int))[mask == 0].max() <= 1   # no art on the plastic
        inside = np.s_[:, 10:p.geometry.cover_quad.tr[0] - 2]
        assert out[inside][mask[inside] == 255][:, 3].min() >= 250         # no hole at the curves or the corner
        assert (out[1000, 40:140, 0] > 100).all()                          # the spine is there

    @pytest.mark.parametrize("name", DRAWN_PROFILES)
    def test_drawn_profile_shows_the_whole_cover(self, name):
        """The template matches its JSON, frames the box and leaves the cover visible."""
        from core.pipeline import load_template
        from engine.compositor import compose_cover
        p = ProfileRegistry(PROFILES).load().get(name)
        g = p.geometry
        template = load_template(p)
        assert template.size == (g.template_w, g.template_h)
        for x, y in g.cover_quad.as_list() + g.spine_quad.as_list():
            assert 0 <= x <= g.template_w and 0 <= y <= g.template_h

        out = pixels(compose_cover(solid((300, 300), (200, 40, 40, 255)), p,
                                   RenderOptions(), template_img=template))
        assert out[0, 0, 3] == 0                              # outside the box
        pts = g.cover_quad.as_list()
        for u in (0.1, 0.5, 0.9):
            for v in (0.1, 0.5, 0.9):
                x, y = (sum(w * p_[i] for w, p_ in zip(
                    ((1-u)*(1-v), u*(1-v), u*v, (1-u)*v), pts)) for i in (0, 1))
                r, gr, _, a = (int(c) for c in out[int(y), int(x)])
                assert a == 255 and r - gr > 80               # still clearly red

    def test_get_mvs_geometry(self):
        reg = ProfileRegistry(PROFILES).load()
        p   = reg.get("mvs")
        assert (p.geometry.template_w, p.geometry.template_h) == (1406, 2000)
        assert p.geometry.spine_w == 199 and p.geometry.plastic_color == "#121010"

    def test_get_arcade_geometry(self):
        reg = ProfileRegistry(PROFILES).load()
        p   = reg.get("arcade")
        assert (p.geometry.template_w, p.geometry.template_h) == (1321, 2000)
        assert p.geometry.spine_w == 225 and p.geometry.cover_w == 1060

    def test_get_dvd_geometry(self):
        reg = ProfileRegistry(PROFILES).load()
        p   = reg.get("dvd")
        assert p.geometry.spine_w == 136

    def test_a_cover_with_the_real_proportions_is_not_cut(self):
        """The on-screen size is foreshortened; crop and fit must not use it."""
        for p in ProfileRegistry(PROFILES).load().all():
            aspect = p.geometry.cover_aspect
            w      = aspect * 1000
            for mode in ("crop", "fit"):
                x0, y0, x1, y1 = fit_box(w, 1000, aspect, 1, mode)
                assert abs(x0) < 1 and abs(y0) < 1 and abs(x1 - w) < 1 and abs(y1 - 1000) < 1

    def test_crop_and_fit_equal_stretch_for_a_matching_cover(self):
        from core.pipeline import load_template
        from engine.compositor import compose_cover
        p     = ProfileRegistry(PROFILES).load().get("dvd")
        cover = solid((round(p.geometry.cover_aspect * 1000), 1000), (200, 60, 60, 255))
        a, b, c = (pixels(compose_cover(cover, p, RenderOptions(cover_fit=m),
                                        template_img=load_template(p))).astype(int)
                   for m in ("stretch", "crop", "fit"))
        assert abs(a - b).max() <= 2 and abs(a - c).max() <= 2

    @pytest.mark.parametrize("value, ok", [(None, True), (0.7, True), (0, False), (-1, False), ("x", False)])
    def test_cover_aspect_is_optional_and_validated(self, tmp_path, value, ok):
        import json, shutil
        shutil.copytree(PROFILES / "boxes" / "dvd", tmp_path / "boxes" / "dvd")
        path = tmp_path / "boxes" / "dvd" / "profile.json"
        data = json.loads(path.read_text()) | {"cover_aspect": value}
        path.write_text(json.dumps(data))
        registry = ProfileRegistry(tmp_path).load()
        assert ("dvd" in registry) is ok
        if ok:
            assert registry.get("dvd").geometry.cover_aspect == value

    def test_every_profile_has_its_real_height(self):
        registry = ProfileRegistry(PROFILES).load()
        assert all(30 <= registry.get(name).geometry.real_height <= 250 for name in registry.names())

    @pytest.mark.parametrize("value, ok", [(None, True), (190, True), (62.5, True), (0, False), (5000, False), ("high", False)])
    def test_real_height_is_optional_and_validated(self, value, ok):
        import json
        from core.registry import ProfileError, parse_profile
        folder = PROFILES / "boxes" / "dvd"
        data   = json.loads((folder / "profile.json").read_text()) | {"real_height": value}
        if ok:
            assert parse_profile(data, folder).geometry.real_height == value
        else:
            with pytest.raises(ProfileError, match="real_height|high"):
                parse_profile(data, folder)

    @pytest.mark.parametrize("name", ["mvs", "arcade", *DRAWN_PROFILES])
    def test_no_gap_between_the_spine_and_the_cover(self, name):
        """The two faces overlap a little, or the background shows as a thin line at the corner."""
        from core.pipeline import _load_mask, load_template
        from engine.compositor import compose_cover
        p = ProfileRegistry(PROFILES).load().get(name)
        template = load_template(p)
        out = pixels(compose_cover(solid((300, 300), (200, 40, 40, 255)), p, RenderOptions(),
                                   template_img=template, mask_img=_load_mask(p)))[..., 3]
        own, s, c = pixels(template)[..., 3], p.geometry.spine_quad, p.geometry.cover_quad
        for v in (0.1, 0.5, 0.9):
            y = int(c.tl[1] + v * (c.bl[1] - c.tl[1]))
            a, b = (q[0] + v * (r[0] - q[0]) for q, r in ((s.tr, s.br), (c.tl, c.bl)))
            row = np.s_[y, int(min(a, b)) - 5:int(max(a, b)) + 6]
            assert (out[row] >= np.where(own[row] > 225, own[row], 240)).all()   # clear plastic is clear

    @pytest.mark.parametrize("name", ["dvd", "wii", "wii-red", "ds", "3ds"])
    def test_no_gap_between_the_art_and_an_opaque_frame(self, name):
        """The art must reach under the frame, or the background shows as a thin line."""
        from engine.compositor import compose_cover
        profile = ProfileRegistry(PROFILES).load().get(name)
        box = compose_cover(solid((400, 400), (120, 120, 120, 255)), profile, RenderOptions(),
                            template_img=load_template(profile))
        for q in (profile.geometry.cover_quad, profile.geometry.spine_quad):
            x      = (q.bl[0] + q.br[0]) // 2
            y      = (q.bl[1] + q.br[1]) // 2
            column = pixels(box)[y - 20:y + 5, x, 3]
            assert column.min() >= 200

    def test_missing_cover_aspect_warns_only_for_fit_and_crop(self, tmp_path, caplog):
        import shutil
        from dataclasses import replace
        from core.pipeline import RenderPipeline
        p = ProfileRegistry(PROFILES).load().get("dvd")
        p = replace(p, geometry=replace(p.geometry, cover_aspect=None))
        covers = tmp_path / "covers"
        covers.mkdir()
        shutil.copy(ASSETS / "cover.webp", covers / "c.webp")
        for mode, warned in ((None, False), ("crop", True)):
            caplog.clear()
            RenderPipeline(p, covers, tmp_path / "out",
                           RenderOptions(dry_run=True, cover_fit=mode)).run()
            assert ("no cover_aspect" in caplog.text) is warned

    @pytest.mark.parametrize("value, ok", [
        (None, True), ("#d5111b", True), ("red", False), ("#fff", False), (5, False)])
    def test_spine_color_is_optional_and_validated(self, tmp_path, value, ok):
        import json, shutil
        shutil.copytree(PROFILES / "boxes" / "dvd", tmp_path / "boxes" / "dvd")
        path = tmp_path / "boxes" / "dvd" / "profile.json"
        path.write_text(json.dumps(json.loads(path.read_text()) | {"spine_color": value}))
        assert ("dvd" in ProfileRegistry(tmp_path).load()) is ok

    @pytest.mark.parametrize("value, ok", [(0, True), (255, True), (-1, False), (256, False), ("x", False)])
    def test_spine_darken_is_validated(self, tmp_path, value, ok):
        import json, shutil
        shutil.copytree(PROFILES / "boxes" / "dvd", tmp_path / "boxes" / "dvd")
        path = tmp_path / "boxes" / "dvd" / "profile.json"
        path.write_text(json.dumps(json.loads(path.read_text()) | {"spine_darken": value}))
        assert ("dvd" in ProfileRegistry(tmp_path).load()) is ok

    @pytest.mark.parametrize("profile, option, used", [
        ("dvd", None, 180), ("gba", None, 60), ("gba", 200, 200), ("gba", 0, 0)])
    def test_the_profile_sets_the_spine_darkness_unless_overridden(self, monkeypatch, profile, option, used):
        from core.pipeline import load_template
        from engine import compositor
        p, seen = ProfileRegistry(PROFILES).load().get(profile), {}
        def spy(**kw):
            seen.update(kw)
            return build_spine(**kw)
        monkeypatch.setattr(compositor, "build_spine", spy)
        compositor.compose_cover(solid((30, 40), (9, 9, 9, 255)), p, RenderOptions(darken_alpha=option),
                                 template_img=load_template(p))
        assert seen["darken_alpha"] == used

    def test_spine_color_replaces_the_cover_and_keeps_logos(self):
        from dataclasses import replace
        p    = ProfileRegistry(PROFILES).load().get("dvd")
        geom = replace(p.geometry, spine_color="#d5111b")
        logo = solid((40, 40), (255, 255, 255, 255))
        out  = pixels(build_spine(solid((300, 400), (0, 200, 0, 255)), geom, p.layout,
                                  20, 180, logo, None, None))
        assert tuple(out[2, 2]) == (0xd5, 0x11, 0x1b, 255)
        assert out[p.layout.game.center_y, geom.spine_w // 2, 1] > 150

    @pytest.mark.parametrize("color, dark, outlined", [
        (None, False, True), ("#d5111b", False, False), ("#f4f4f5", True, False)])
    def test_title_style_depends_on_the_spine(self, monkeypatch, color, dark, outlined):
        from dataclasses import replace
        from core.pipeline import load_template
        from engine import compositor
        p = ProfileRegistry(PROFILES).load().get("dvd")
        p = replace(p, geometry=replace(p.geometry, spine_color=color))
        seen = {}
        monkeypatch.setattr(compositor, "render_title", lambda *a, **k: seen.update(k))
        compositor.compose_cover(solid((30, 40), (9, 9, 9, 255)), p, RenderOptions(),
                                 template_img=load_template(p), title="Go")
        assert seen["outline"] is outlined
        assert (seen["color"] != "#ffffff") is dark

    def test_get_unknown_raises(self):
        reg = ProfileRegistry(PROFILES).load()
        with pytest.raises(KeyError):
            reg.get("nonexistent_profile")

    def test_template_exists_for_all_profiles(self):
        reg = ProfileRegistry(PROFILES).load()
        for profile in reg.all():
            assert profile.template_path.exists(), \
                f"template.png missing for profile {profile.name!r}"

    def test_invalid_profiles_dir_raises(self):
        with pytest.raises(ProfileError):
            ProfileRegistry("/nonexistent/path").load()

    def test_missing_json_skipped(self, tmp_path):
        """Directory without profile.json is silently skipped."""
        (tmp_path / "boxes" / "incomplete").mkdir(parents=True)
        (tmp_path / "boxes" / "incomplete" / "template.png").touch()
        reg = ProfileRegistry(tmp_path).load()
        assert len(reg) == 0

    @pytest.mark.parametrize("change", [
        {"cover_quad": {"tl": [12], "tr": [9, 0], "br": [9, 9], "bl": [0, 9]}},
        {"cover_logo": 5}, {"cover": []}, {"spine_darken": 1e999}, {"spine_layout": {"top": {"max_w": 1e9}}},
        {"spine_layout": {"top": {"max_w": 9000, "max_h": 90, "center_y": 90}}},
    ])
    def test_a_wrong_value_skips_only_this_profile(self, tmp_path, change):
        """A corner with one number stopped the program, also for all the other profiles."""
        import shutil
        for name in ("mvs", "dvd"):
            shutil.copytree(PROFILES / "boxes" / name, tmp_path / "boxes" / name)
        path = tmp_path / "boxes" / "dvd" / "profile.json"
        path.write_text(json.dumps(json.loads(path.read_text(encoding="utf-8")) | change), encoding="utf-8")
        reg = ProfileRegistry(tmp_path).load()
        assert reg.names() == ["mvs"] and list(reg.skipped) == ["dvd"]

    def test_a_wrong_value_skips_only_this_gamepad(self, tmp_path):
        import shutil
        for name in ("xbox360", "8bitdo-pro3"):
            shutil.copytree(PROFILES / "gamepads" / name, tmp_path / "gamepads" / name)
        path = tmp_path / "gamepads" / "xbox360" / "gamepad.json"
        path.write_text(json.dumps(json.loads(path.read_text(encoding="utf-8")) | {"position": [1e999, 0]}), encoding="utf-8")
        reg = ProfileRegistry(tmp_path).load()
        assert list(reg.gamepads) == ["8bitdo-pro3"] and list(reg.skipped) == ["xbox360"]

    def test_custom_profile_loaded(self, tmp_path):
        """A custom profile.json is loaded correctly."""
        prof_dir = tmp_path / "boxes" / "custom"
        prof_dir.mkdir(parents=True)
        (prof_dir / "template.png").touch()
        data = {
            "name": "custom",
            "template_size": {"width": 500, "height": 700},
            "spine": {"width": 80, "height": 600},
            "cover": {"width": 380, "height": 600},
            "spine_quad": {"tl":[0,0],"tr":[80,0],"br":[80,600],"bl":[0,600]},
            "cover_quad": {"tl":[80,0],"tr":[460,0],"br":[460,600],"bl":[80,600]},
        }
        (prof_dir / "profile.json").write_text(json.dumps(data))
        reg = ProfileRegistry(tmp_path).load()
        assert "custom" in reg
        assert reg.get("custom").geometry.template_w == 500

    def test_contains_operator(self):
        reg = ProfileRegistry(PROFILES).load()
        assert "mvs"       in reg
        assert "unknown"   not in reg

    @pytest.mark.parametrize("name", ["mvs","arcade","dvd"])
    def test_spine_layout_loaded(self, name):
        reg = ProfileRegistry(PROFILES).load()
        layout = reg.get(name).layout
        assert layout.game.max_w > 0
        assert layout.top.max_h  > 0
        assert 0.0 < layout.logo_alpha <= 1.0
        assert layout.game.rotate == -90  # per-slot rotation from JSON


# ===========================================================================
# engine/perspective
# ===========================================================================

class TestPerspective:

    def test_warp_output_size(self):
        img = solid((100, 200), (255,0,0,255))
        dst = [(0,0),(300,0),(300,500),(0,500)]
        out = warp(img, 400, 600, dst)
        assert out.size == (400, 600)

    def test_a_strong_perspective_leaves_the_rest_of_the_canvas_empty(self):
        """The part of the canvas behind the horizon was gray."""
        with solid((60, 90), (200, 40, 40, 255)) as img:
            out = warp(img, 1000, 1200, [(300, 100), (420, 300), (420, 900), (300, 1100)])
        with out:
            assert out[360, 600].alpha == 1.0
            for x, y in ((10, 10), (500, 600), (700, 600), (990, 1190)):
                assert out[x, y].alpha == 0.0

    @pytest.mark.parametrize("quad", [
        [(300, 0), (400, 0), (400, 90), (300, 90)], [(-90, -90), (-20, -90), (-20, -20), (-90, -20)]])
    def test_a_quad_outside_the_canvas_draws_nothing(self, quad):
        with solid((60, 90), (200, 40, 40, 255)) as img, warp(img, 200, 300, quad) as out:
            assert out.size == (200, 300) and out[199, 40].alpha == 0.0

    def test_warp_output_is_rgba(self):
        img = solid((50,100), (0,255,0,200))
        out = warp(img, 200, 300, [(0,0),(200,0),(200,300),(0,300)])
        assert is_rgba(out)

    def test_fit_box_stretch_uses_whole_source(self):
        assert fit_box(400, 200, 200, 200, "stretch") == (0, 0, 400, 200)

    def test_fit_box_crop_is_centred_inside_source(self):
        assert fit_box(400, 200, 200, 200, "crop") == (100, 0, 300, 200)

    def test_fit_box_fit_extends_past_source(self):
        assert fit_box(400, 200, 200, 200, "fit") == (0, -100, 400, 300)

    def test_crop_keeps_only_the_centre(self):
        """Red | green | red source: 'crop' must show green only."""
        src = solid((300, 100), (255, 0, 0, 255))
        src.composite(solid((100, 100), (0, 255, 0, 255)), left=100, top=0)
        out = warp(src, 120, 120, [(10,10),(110,10),(110,110),(10,110)],
                   fit_box(300, 100, 100, 100, "crop"))
        for x in (13, 60, 106):
            assert px(out, x, 60) == (0, 255, 0, 255)
        assert px(out, 5, 60)[3] == 0, "cropped-away pixels spilled past the quad"

    def test_fit_letterbox_is_transparent(self):
        src = solid((400, 100), (200, 0, 0, 255))
        out = warp(src, 200, 200, [(0,0),(200,0),(200,200),(0,200)],
                   fit_box(400, 100, 200, 200, "fit"))
        assert px(out, 100, 10)[3] == 0
        assert px(out, 100, 100) == (200, 0, 0, 255)

    @pytest.mark.parametrize("name", ["mvs","arcade","dvd"])
    def test_warp_all_profiles_no_crash(self, name):
        reg  = ProfileRegistry(PROFILES).load()
        p    = reg.get(name)
        g    = p.geometry
        img  = solid((g.cover_w, g.cover_h), (100,150,200,255))
        out  = warp(img, g.template_w, g.template_h, g.cover_quad.as_list())
        assert out.size == (g.template_w, g.template_h)


# ===========================================================================
# engine/blending
# ===========================================================================

class TestBlending:

    def test_screen_over_black_src_no_change(self):
        """Screen with opaque black source must leave dest unchanged (±1 rounding)."""
        dst = solid((10,10), (80,120,200,255))
        src = solid((10,10), (0,0,0,255))
        out = screen_over(dst, src)
        r, g, b, _ = px(out, 5, 5)
        assert abs(r-80)<=1 and abs(g-120)<=1 and abs(b-200)<=1

    def test_screen_over_low_alpha_subtle(self):
        """Near-white source with alpha≈12 must not wash out a dark cover."""
        dst = solid((10,10), (80,80,80,255))
        src = solid((10,10), (246,246,246,12))
        out = screen_over(dst, src)
        r, _, _, _ = px(out, 5, 5)
        assert r < 120, "cover was washed out"

    def test_screen_over_alpha_union(self):
        """Alpha result is union(dst, src) — ADR-004.

        Template pixels outside the spine/cover warp area must survive.
        Two partial alphas combine as coverage: 1 - (1-a)(1-b).
        """
        # src alpha (255) > dst alpha (128) → result must be 255
        dst = solid((10,10), (100,100,100,128))
        src = solid((10,10), (200,200,200,255))
        out = screen_over(dst, src)
        assert px(out, 5, 5)[3] == 255, "alpha union failed: src alpha must win"

        # 200 over 64 → 255 × (1 − (1 − 200/255)(1 − 64/255)) ≈ 214
        dst2 = solid((10,10), (100,100,100,200))
        src2 = solid((10,10), (200,200,200,64))
        out2 = screen_over(dst2, src2)
        assert abs(px(out2, 5, 5)[3] - 214) <= 1

    def test_screen_over_transparent_dst_returns_src(self):
        """Template frame pixels outside the faces keep their own colour.

        ImageMagick 6 and 7 differ on this for a plain ``screen`` composite.
        """
        out = screen_over(solid((10,10), (0,0,0,0)), solid((10,10), (200,100,50,128)))
        r, g, b, a = px(out, 5, 5)
        assert abs(r-200)<=1 and abs(g-100)<=1 and abs(b-50)<=1 and abs(a-128)<=1

    def test_blend_ops_do_not_modify_inputs(self):
        """The template is shared by all workers, so it must never change."""
        dst, src = solid((10,10), (80,80,80,255)), solid((10,10), (200,100,50,128))
        before = pixels(dst).tolist(), pixels(src).tolist()
        screen_over(dst, src)
        scale_alpha(src, 0.5)
        apply_color_matrix(src, "2 0 0  0 2 0  0 0 2")
        assert (pixels(dst).tolist(), pixels(src).tolist()) == before

    def test_smooth_alpha_antialiases_edge_and_keeps_rgb(self):
        from engine.blending import smooth_alpha
        img = solid((40, 40), (0, 0, 0, 0))
        img.composite(solid((20, 40), (10, 120, 230, 255)), left=20, top=0)
        out = pixels(smooth_alpha(img))
        assert out[20, 5, 3] == 0 and out[20, 35, 3] == 255
        assert 0 < out[20, 19, 3] < 128 < out[20, 21, 3] < 255
        assert tuple(out[20, 21, :3]) == (10, 120, 230)

    def test_scale_alpha_leaves_rgb(self):
        r, g, b, a = px(scale_alpha(solid((4,4), (42,84,168,200)), 0.5), 1, 1)
        assert (r, g, b) == (42, 84, 168) and abs(a - 100) <= 1

    def test_apply_color_matrix_scales_channel(self):
        img = solid((10,10), (100,100,100,255))
        out = apply_color_matrix(img, "1.5 0 0  0 1.0 0  0 0 0.8")
        r, g, b, _ = px(out, 5, 5)
        assert abs(r-150) <= 1 and g == 100 and abs(b-80) <= 1

    def test_apply_color_matrix_clips_at_255(self):
        img = solid((10,10), (200,100,100,255))
        out = apply_color_matrix(img, "2.0 0 0  0 1.0 0  0 0 1.0")
        assert px(out, 5, 5)[0] == 255

    def test_screen_over_blends_in_srgb(self):
        """Screen(128, 128) must be the sRGB value (~192), not linear-light (~169)."""
        dst = solid((10, 10), (128, 128, 128, 255))
        src = solid((10, 10), (128, 128, 128, 255))
        r, _, _, _ = px(screen_over(dst, src), 5, 5)
        assert abs(r - 192) <= 1

    def test_low_alpha_highlight_matches_srgb_value(self):
        """Regression: v3.0.2-v3.0.7 lifted a dark cover (30) to ~67 here."""
        dst = solid((10, 10), (30, 30, 30, 255))
        src = solid((10, 10), (246, 246, 246, 12))
        r, _, _, _ = px(screen_over(dst, src), 5, 5)
        assert abs(r - 40) <= 1


# ===========================================================================
# engine/spine_builder
# ===========================================================================

class TestSpineBuilder:

    def _geom(self, name="mvs"):
        return ProfileRegistry(PROFILES).load().get(name).geometry

    def _layout(self, name="mvs"):
        return ProfileRegistry(PROFILES).load().get(name).layout

    def test_output_is_rgba(self):
        cover = load(ASSETS / "cover.webp")
        strip = build_spine(cover, self._geom(), self._layout(),
                            blur_radius=10, darken_alpha=100,
                            game_logo=None, top_logo=None, bottom_logo=None)
        assert is_rgba(strip)

    @pytest.mark.parametrize("name", ["mvs","arcade","dvd"])
    def test_output_dimensions(self, name):
        cover = load(ASSETS / "cover.webp")
        geom  = self._geom(name)
        strip = build_spine(cover, geom, self._layout(name),
                            blur_radius=10, darken_alpha=100,
                            game_logo=None, top_logo=None, bottom_logo=None)
        assert strip.size == (geom.spine_w, geom.spine_h)

    def test_darken_zero_brighter(self):
        import numpy as np
        cover = load(ASSETS / "cover.webp")
        dark  = build_spine(cover, self._geom(), self._layout(),
                            blur_radius=10, darken_alpha=220,
                            game_logo=None, top_logo=None, bottom_logo=None)
        light = build_spine(cover, self._geom(), self._layout(),
                            blur_radius=10, darken_alpha=0,
                            game_logo=None, top_logo=None, bottom_logo=None)
        assert pixels(light).mean() > pixels(dark).mean()

    def test_with_logos(self):
        cover = load(ASSETS / "cover.webp")
        strip = build_spine(cover, self._geom(), self._layout(),
                            blur_radius=10, darken_alpha=100,
                            game_logo    = load(ASSETS / "marquee.webp"),
                            top_logo     = load(ASSETS / "logo_top.png"),
                            bottom_logo  = load(ASSETS / "logo_bottom.png"))
        assert is_rgba(strip)

    def test_missing_logo_skipped(self):
        """Passing None for a logo slot is silently accepted."""
        cover = load(ASSETS / "cover.webp")
        strip = build_spine(cover, self._geom(), self._layout(),
                            blur_radius=5, darken_alpha=0,
                            game_logo   = None,
                            top_logo    = None,
                            bottom_logo = None)
        assert is_rgba(strip)


# ===========================================================================
# Full pipeline (end-to-end)
# ===========================================================================

class TestPipeline:

    def test_render_mvs_produces_output(self, tmp_path):
        (tmp_path / "covers").mkdir()
        (tmp_path / "output").mkdir()
        (tmp_path / "temp").mkdir()
        import shutil
        shutil.copy(ASSETS / "cover.webp", tmp_path / "covers" / "cover.webp")

        reg     = ProfileRegistry(PROFILES).load()
        profile = reg.get("mvs")
        opts    = RenderOptions(blur_radius=20, darken_alpha=180, workers=1)

        from core.pipeline import RenderPipeline
        stats = RenderPipeline(
            profile      = profile,
            covers_dir   = tmp_path / "covers",
            output_dir   = tmp_path / "output",
            options      = opts,
            logo_paths   = {"top": None, "bottom": None},
            marquees_dir = tmp_path / "nonexistent",
        ).run()

        assert stats.succeeded    == 1
        assert stats.failed == 0
        out = tmp_path / "output" / "cover.webp"
        assert out.exists() and out.stat().st_size > 0

    def test_render_output_has_cover_content(self, tmp_path):
        """Cover face must contain image data (not blank/white)."""
        import numpy as np, shutil
        (tmp_path / "covers").mkdir(); (tmp_path / "temp").mkdir()
        shutil.copy(ASSETS / "cover.webp", tmp_path / "covers" / "cover.webp")
        reg     = ProfileRegistry(PROFILES).load()
        profile = reg.get("mvs")
        opts    = RenderOptions(workers=1, dry_run=False)
        from core.pipeline import RenderPipeline
        RenderPipeline(
            profile=profile, covers_dir=tmp_path/"covers",
            output_dir=tmp_path,
            options=opts, logo_paths={}, marquees_dir=tmp_path/"m",
        ).run()
        result = load(tmp_path / "cover.webp")
        arr    = pixels(result)
        cy, cx = result.height//2, result.width//2
        face   = arr[cy-80:cy+80, cx-40:cx+80, :3]
        assert face.std() > 5, "cover face is blank"

    def test_dry_run_no_output(self, tmp_path):
        import shutil
        (tmp_path / "covers").mkdir(); (tmp_path / "temp").mkdir()
        shutil.copy(ASSETS / "cover.webp", tmp_path / "covers" / "cover.webp")
        reg  = ProfileRegistry(PROFILES).load()
        opts = RenderOptions(workers=1, dry_run=True)
        from core.pipeline import RenderPipeline
        stats = RenderPipeline(
            profile=reg.get("mvs"), covers_dir=tmp_path/"covers",
            output_dir=tmp_path/"output",
            options=opts, logo_paths={}, marquees_dir=tmp_path/"m",
        ).run()
        assert stats.dry == 1
        out_dir = tmp_path / "output"
        assert not out_dir.exists() or not any(out_dir.iterdir())

    @pytest.mark.parametrize("name", ["mvs","arcade","dvd"])
    def test_render_all_profiles(self, tmp_path, name):
        import shutil
        (tmp_path / "covers").mkdir(); (tmp_path / "temp").mkdir()
        shutil.copy(ASSETS / "cover.webp", tmp_path / "covers" / "cover.webp")
        reg  = ProfileRegistry(PROFILES).load()
        opts = RenderOptions(workers=1)
        from core.pipeline import RenderPipeline
        stats = RenderPipeline(
            profile=reg.get(name), covers_dir=tmp_path/"covers",
            output_dir=tmp_path/"out",
            options=opts, logo_paths={}, marquees_dir=tmp_path/"m",
        ).run()
        assert stats.succeeded == 1
    def test_game_logo_fallback_uses_profile_asset(self, tmp_path):
        """When marquees_dir has no match, logo_game.* in profile assets/ is used."""
        import shutil, dataclasses
        covers = tmp_path / "covers"; covers.mkdir()
        shutil.copy(ASSETS / "cover.webp", covers / "cover.webp")

        # Create a patched profile root with logo_game.webp in assets/
        assets_dir = tmp_path / "assets"; assets_dir.mkdir()
        shutil.copy(ASSETS / "marquee.webp", assets_dir / "logo_game.webp")
        # Also provide template.png at the patched root
        reg     = ProfileRegistry(PROFILES).load()
        profile = reg.get("mvs")
        shutil.copy(profile.root / "template.png", tmp_path / "template.png")
        patched = dataclasses.replace(profile, root=tmp_path)

        from core.pipeline import RenderPipeline
        stats = RenderPipeline(
            profile=patched, covers_dir=covers,
            output_dir=tmp_path / "out",
            options=RenderOptions(workers=1), logo_paths={},
            marquees_dir=tmp_path / "empty_marquees",
        ).run()
        assert stats.succeeded == 1 and stats.failed == 0

    def test_game_logo_dynamic_preferred_over_fallback(self, tmp_path):
        """Dynamic marquee in marquees_dir takes priority over logo_game in assets/."""
        import shutil
        covers   = tmp_path / "covers";   covers.mkdir()
        marquees = tmp_path / "marquees"; marquees.mkdir()
        shutil.copy(ASSETS / "cover.webp",   covers   / "cover.webp")
        shutil.copy(ASSETS / "marquee.webp", marquees / "cover.webp")  # stem matches

        from core.pipeline import RenderPipeline
        stats = RenderPipeline(
            profile=ProfileRegistry(PROFILES).load().get("mvs"),
            covers_dir=covers,
            output_dir=tmp_path / "out",
            options=RenderOptions(workers=1), logo_paths={},
            marquees_dir=marquees,
        ).run()
        assert stats.succeeded == 1

    def test_game_logo_none_when_both_missing(self, tmp_path):
        """Neither marquee nor logo_game → render succeeds with game_logo=None."""
        import shutil
        covers = tmp_path / "covers"; covers.mkdir()
        shutil.copy(ASSETS / "cover.webp", covers / "cover.webp")

        from core.pipeline import RenderPipeline
        stats = RenderPipeline(
            profile=ProfileRegistry(PROFILES).load().get("mvs"),
            covers_dir=covers,
            output_dir=tmp_path / "out",
            options=RenderOptions(workers=1), logo_paths={},
            marquees_dir=tmp_path / "no_marquees",
        ).run()
        # profiles/mvs/assets/ has no logo_game.* — runs fine with None
        assert stats.succeeded == 1

    def test_no_logos_suppresses_game_logo(self, tmp_path):
        """no_logos=True must prevent _load_game_logo() from being called.
        Regression test for BUG-02: with_logos field was dead; no_logos had no effect.
        """
        import shutil
        from unittest.mock import patch
        covers = tmp_path / "covers"; covers.mkdir()
        shutil.copy(ASSETS / "cover.webp", covers / "cover.webp")

        from core.pipeline import RenderPipeline
        pipeline = RenderPipeline(
            profile=ProfileRegistry(PROFILES).load().get("mvs"),
            covers_dir=covers,
            output_dir=tmp_path / "out",
            options=RenderOptions(workers=1),
            logo_paths={},
            marquees_dir=tmp_path / "marquees",
            no_logos=True,
        )
        with patch.object(pipeline, "_load_game_logo") as mock_load:
            stats = pipeline.run()
        assert stats.succeeded == 1
        mock_load.assert_not_called()  # no_logos=True must bypass game logo lookup

    def test_no_logos_flag_absent_loads_game_logo(self, tmp_path):
        """no_logos=False (default) must still attempt game logo resolution."""
        import shutil
        from unittest.mock import patch
        covers = tmp_path / "covers"; covers.mkdir()
        shutil.copy(ASSETS / "cover.webp", covers / "cover.webp")

        from core.pipeline import RenderPipeline
        pipeline = RenderPipeline(
            profile=ProfileRegistry(PROFILES).load().get("mvs"),
            covers_dir=covers,
            output_dir=tmp_path / "out",
            options=RenderOptions(workers=1),
            logo_paths={},
            marquees_dir=tmp_path / "marquees",
            no_logos=False,
        )
        with patch.object(pipeline, "_load_game_logo", return_value=None) as mock_load:
            stats = pipeline.run()
        assert stats.succeeded == 1
        mock_load.assert_called_once()  # must be called when no_logos=False


# ===========================================================================
# TASK-ENGINE-IO-PURGE-01 — engine/compositor.py
# ===========================================================================

class TestCompositor:
    """Validate all changes introduced by TASK-ENGINE-IO-PURGE-01."""

    # ------------------------------------------------------------------
    # Public API: compose_cover()
    # ------------------------------------------------------------------

    def test_compose_cover_importable(self):
        from engine.compositor import compose_cover
        assert callable(compose_cover)

    def test_render_cover_removed(self):
        """render_cover() must not exist in engine.compositor (HIGH-1)."""
        import engine.compositor as ec
        assert not hasattr(ec, "render_cover"), (
            "render_cover must be removed from engine.compositor — HIGH-1"
        )

    def test_compose_cover_returns_rgba_image(self):
        from engine.compositor import compose_cover
        profile  = ProfileRegistry(PROFILES).load().get("mvs")
        cover    = load(ASSETS / "cover.webp")
        template = load(profile.template_path)
        result   = compose_cover(
            cover_img=cover, profile=profile, options=RenderOptions(),
            template_img=template,
        )
        assert isinstance(result, Image)
        assert is_rgba(result)

    def test_compose_cover_output_size_matches_template(self):
        from engine.compositor import compose_cover
        profile  = ProfileRegistry(PROFILES).load().get("mvs")
        cover    = load(ASSETS / "cover.webp")
        template = load(profile.template_path)
        result   = compose_cover(
            cover_img=cover, profile=profile, options=RenderOptions(),
            template_img=template,
        )
        assert result.size == template.size

    def test_compose_cover_with_all_logos(self):
        from engine.compositor import compose_cover
        profile  = ProfileRegistry(PROFILES).load().get("mvs")
        cover    = load(ASSETS / "cover.webp")
        template = load(profile.template_path)
        result   = compose_cover(
            cover_img    = cover,
            profile      = profile,
            options      = RenderOptions(),
            game_logo    = load(ASSETS / "marquee.webp"),
            top_logo     = load(ASSETS / "logo_top.png"),
            bottom_logo  = load(ASSETS / "logo_bottom.png"),
            template_img = template,
        )
        assert is_rgba(result)
        assert result.size == template.size

    def test_compose_cover_game_logo_none_accepted(self):
        """All logo params are optional — None must not crash."""
        from engine.compositor import compose_cover
        profile  = ProfileRegistry(PROFILES).load().get("mvs")
        cover    = load(ASSETS / "cover.webp")
        template = load(profile.template_path)
        result   = compose_cover(
            cover_img=cover, profile=profile, options=RenderOptions(),
            game_logo=None, top_logo=None, bottom_logo=None,
            template_img=template,
        )
        assert is_rgba(result)

    def test_compose_cover_none_template_raises(self):
        """compose_cover with template_img=None must raise AssertionError."""
        from engine.compositor import compose_cover
        profile = ProfileRegistry(PROFILES).load().get("mvs")
        cover   = load(ASSETS / "cover.webp")
        with pytest.raises(AssertionError):
            compose_cover(
                cover_img=cover, profile=profile, options=RenderOptions(),
                template_img=None,
            )

    @pytest.mark.parametrize("name", ["mvs", "arcade", "dvd"])
    def test_compose_cover_all_profiles(self, name):
        """compose_cover must succeed for every built-in profile."""
        from engine.compositor import compose_cover
        profile  = ProfileRegistry(PROFILES).load().get(name)
        cover    = load(ASSETS / "cover.webp")
        template = load(profile.template_path)
        result   = compose_cover(
            cover_img=cover, profile=profile, options=RenderOptions(),
            template_img=template,
        )
        assert result.size == (profile.geometry.template_w, profile.geometry.template_h)

    def test_compose_cover_rgb_matrix_changes_output(self):
        """rgb_matrix override must visibly alter pixel values."""
        import numpy as np
        from engine.compositor import compose_cover
        profile  = ProfileRegistry(PROFILES).load().get("mvs")
        cover    = load(ASSETS / "cover.webp")
        template = load(profile.template_path)

        neutral = compose_cover(
            cover_img=cover, profile=profile,
            options=RenderOptions(rgb_matrix=None), template_img=template,
        )
        warm = compose_cover(
            cover_img=cover, profile=profile,
            options=RenderOptions(rgb_matrix="1.4 0 0  0 1.0 0  0 0 0.6"),
            template_img=template,
        )
        assert not (pixels(neutral) == pixels(warm)).all(), (
            "rgb_matrix had no effect on output pixels"
        )

    def test_compose_cover_no_rotate_override(self):
        """no_rotate=True produces valid RGBA output without crash."""
        from engine.compositor import compose_cover
        profile  = ProfileRegistry(PROFILES).load().get("arcade")
        cover    = load(ASSETS / "cover.webp")
        template = load(profile.template_path)
        result   = compose_cover(
            cover_img=cover, profile=profile,
            options=RenderOptions(no_rotate=True), template_img=template,
        )
        assert is_rgba(result)

    # ------------------------------------------------------------------
    # _composite() signature / contract
    # ------------------------------------------------------------------

    def test_composite_template_path_param_removed(self):
        """_composite() must not accept template_path (vestigial arg gone)."""
        import inspect
        from engine.compositor import _composite
        sig = inspect.signature(_composite)
        assert "template_path" not in sig.parameters, (
            "_composite() still has template_path — it was supposed to be removed"
        )

    def test_composite_none_template_raises_assertion(self):
        """_composite() with template_img=None must raise AssertionError."""
        from engine.compositor import _composite
        reg  = ProfileRegistry(PROFILES).load()
        geom = reg.get("mvs").geometry
        w, h = geom.spine_w, geom.spine_h
        with pytest.raises(AssertionError):
            _composite(
                cover_img    = solid((w, h), (100, 150, 200, 255)),
                spine_img    = solid((w, h), (80,  80,  80,  255)),
                geom         = geom,
                rgb_matrix   = None,
                template_img = None,
            )

    # ------------------------------------------------------------------
    # Zero-I/O contract
    # ------------------------------------------------------------------

    def test_compose_cover_performs_no_disk_read(self):
        """compose_cover must not read any file — engine is zero I/O."""
        from unittest.mock import patch
        from engine.compositor import compose_cover
        profile  = ProfileRegistry(PROFILES).load().get("mvs")
        cover    = load(ASSETS / "cover.webp")
        template = load(profile.template_path)

        with patch("builtins.open") as mock_open, \
             patch.object(Image, "read") as mock_read:
            compose_cover(
                cover_img=cover, profile=profile, options=RenderOptions(),
                template_img=template,
            )
            mock_open.assert_not_called()
            mock_read.assert_not_called()

    def test_compositor_module_has_no_path_import(self):
        """engine.compositor must not import Path (removed with render_cover)."""
        import ast, inspect, engine.compositor as ec
        src  = inspect.getsource(ec)
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                if node.module == "pathlib":
                    names = [a.name for a in node.names]
                    assert "Path" not in names, (
                        "from pathlib import Path found in engine.compositor — dead import"
                    )
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert alias.name != "time", (
                        "import time found in engine.compositor — dead import"
                    )

    def test_compositor_module_no_coverresult_import(self):
        """engine.compositor must not import CoverResult (removed with render_cover)."""
        import ast, inspect, engine.compositor as ec
        src  = inspect.getsource(ec)
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                src_line = ast.get_source_segment(src, node) or ""
                assert "CoverResult" not in src_line, (
                    "CoverResult still imported in engine.compositor — dead import"
                )

    def test_template_opacity_zero_blanks_template(self):
        """template_opacity=0.0 must render with zero template contribution."""
        import numpy as np
        from engine.compositor import compose_cover
        profile  = ProfileRegistry(PROFILES).load().get("mvs")
        cover    = load(ASSETS / "cover.webp")
        template = load(profile.template_path)

        result_zero = compose_cover(
            cover_img=cover, profile=profile,
            options=RenderOptions(template_opacity=0.0), template_img=template,
        )
        result_full = compose_cover(
            cover_img=cover, profile=profile,
            options=RenderOptions(template_opacity=1.0), template_img=template,
        )
        arr_zero = pixels(result_zero)
        arr_full = pixels(result_full)
        # With opacity=0 template has no effect; outputs must differ from opacity=1
        assert not np.array_equal(arr_zero, arr_full), (
            "template_opacity=0.0 produced the same output as template_opacity=1.0"
        )

    def test_template_opacity_half_is_between_zero_and_full(self):
        """template_opacity=0.5 output must differ from both 0.0 and 1.0."""
        import numpy as np
        from engine.compositor import compose_cover
        profile  = ProfileRegistry(PROFILES).load().get("mvs")
        cover    = load(ASSETS / "cover.webp")
        template = load(profile.template_path)

        r0 = pixels(compose_cover(cover_img=cover, profile=profile,
                                    options=RenderOptions(template_opacity=0.0),
                                    template_img=template))
        r5 = pixels(compose_cover(cover_img=cover, profile=profile,
                                    options=RenderOptions(template_opacity=0.5),
                                    template_img=template))
        r1 = pixels(compose_cover(cover_img=cover, profile=profile,
                                    options=RenderOptions(template_opacity=1.0),
                                    template_img=template))
        assert not np.array_equal(r0, r5), "opacity=0.5 matches opacity=0.0"
        assert not np.array_equal(r5, r1), "opacity=0.5 matches opacity=1.0"

    @pytest.mark.parametrize("name", ["arcade", "dvd"])
    def test_cover_face_is_not_washed_out(self, name):
        """The template may lift the cover face only slightly (was +25% in v3.0.2+)."""
        import numpy as np
        from engine.compositor import compose_cover
        profile  = ProfileRegistry(PROFILES).load().get(name)
        cover    = load(ASSETS / "cover.webp")
        template = load_template(profile)
        tl, br   = profile.geometry.cover_quad.tl, profile.geometry.cover_quad.br
        w, h     = br[0] - tl[0], br[1] - tl[1]

        def face(opacity: float) -> float:
            out = compose_cover(cover_img=cover, profile=profile, template_img=template,
                                options=RenderOptions(template_opacity=opacity))
            return float(pixels(out)[tl[1] + h // 5:br[1] - h // 5, tl[0] + w // 10:br[0] - w // 10, :3].mean())

        assert face(1.0) - face(0.0) < 15

    def test_warp_kernel_propagated_through_options(self):
        """compose_cover must pass warp_kernel from options down to the warp call."""
        from unittest.mock import patch, call
        from engine.compositor import compose_cover
        import engine.compositor as ec
        profile  = ProfileRegistry(PROFILES).load().get("mvs")
        cover    = load(ASSETS / "cover.webp")
        template = load(profile.template_path)

        called_kernels: list[str | None] = []
        original_warp = ec.warp

        def recording_warp(*args, kernel=None, **kwargs):
            called_kernels.append(kernel)
            return original_warp(*args, kernel=kernel, **kwargs)

        with patch.object(ec, "warp", side_effect=recording_warp):
            compose_cover(
                cover_img=cover, profile=profile,
                options=RenderOptions(warp_kernel="catrom"), template_img=template,
            )

        assert all(k == "catrom" for k in called_kernels), (
            f"Expected kernel='catrom' in all warp calls, got: {called_kernels}"
        )


# ===========================================================================
# TASK-ENGINE-IO-PURGE-01 — HIGH-2 template via _safe_open
# ===========================================================================

class TestPipelineEngineIoPurge:

    def test_template_loaded_via_safe_open(self, tmp_path):
        """HIGH-2: template must be loaded through _safe_open."""
        import shutil
        from unittest.mock import patch
        from core.pipeline import RenderPipeline

        covers = tmp_path / "covers"; covers.mkdir()
        shutil.copy(ASSETS / "cover.webp", covers / "cover.webp")
        profile = ProfileRegistry(PROFILES).load().get("mvs")

        # Record every path passed to _safe_open
        from core import pipeline as _pipeline_mod
        original = _pipeline_mod._safe_open
        recorded: list[Path] = []

        def recording_safe_open(path: Path):
            recorded.append(path)
            return original(path)

        with patch.object(_pipeline_mod, "_safe_open", side_effect=recording_safe_open):
            stats = RenderPipeline(
                profile=profile, covers_dir=covers,
                output_dir=tmp_path / "out",
                options=RenderOptions(workers=1), logo_paths={},
                marquees_dir=tmp_path / "m",
            ).run()

        assert any(p == profile.template_path for p in recorded), (
            "template was NOT passed to _safe_open — HIGH-2 not fixed"
        )
        assert stats.succeeded == 1

    @pytest.mark.parametrize("fmt", ["png", "jpeg", "webp", "bmp", "tiff"])
    def test_safe_open_supported_formats(self, tmp_path, fmt):
        path = tmp_path / f"img.{fmt}"
        path.write_bytes(solid_rgb((40, 30), (200, 100, 50)).make_blob(fmt))
        img = load(path)
        assert is_rgba(img) and img.size == (40, 30)
        assert all(abs(a - b) <= 4 for a, b in zip(px(img, 20, 15), (200, 100, 50, 255)))

    def test_safe_open_converts_grayscale(self, tmp_path):
        gray = solid_rgb((10, 10), (90, 90, 90))
        gray.transform_colorspace("gray")
        path = tmp_path / "gray.png"
        path.write_bytes(gray.make_blob("png"))
        assert is_rgba(load(path)) and px(load(path), 5, 5) == (90, 90, 90, 255)

    def test_safe_open_uses_first_frame_of_animation(self, tmp_path):
        anim = solid((20, 20), (255, 0, 0, 255))
        anim.sequence.append(solid((20, 20), (0, 0, 255, 255)))
        path = tmp_path / "anim.webp"
        path.write_bytes(anim.make_blob("webp"))
        r, _, b, _ = px(load(path), 10, 10)
        assert r > 200 and b < 50

    @pytest.mark.parametrize("payload", [
        b"push graphic-context\nviewbox 0 0 640 480\nimage over 0,0 0,0 '/etc/passwd'\n",
        b"<?xml version='1.0'?><image><read filename='/etc/passwd'/></image>",
        b"<svg xmlns='http://www.w3.org/2000/svg' width='9' height='9'/>",
        b"%!PS-Adobe-3.0\n",
        b"",
    ])
    def test_safe_open_rejects_script_formats(self, tmp_path, payload):
        """A script renamed to .png must never reach an ImageMagick interpreter."""
        path = tmp_path / "evil.png"
        path.write_bytes(payload)
        with pytest.raises(ValueError, match="not a supported image"):
            load(path)

    @pytest.mark.parametrize("fmt", ["png", "jpeg", "webp"])
    def test_safe_open_rejects_truncated_file(self, tmp_path, fmt):
        """ImageMagick 6 decodes half a JPEG without complaint; we must not."""
        with load(ASSETS / "cover.webp") as img:
            blob = img.make_blob(fmt)
        path = tmp_path / "half.img"
        path.write_bytes(blob[:len(blob) // 2])
        with pytest.raises(ValueError):
            load(path)

    def test_safe_open_accepts_jpeg_with_trailing_data(self, tmp_path):
        path = tmp_path / "motion.jpg"
        path.write_bytes(solid_rgb((40, 30), (9, 9, 9)).make_blob("jpeg") + bytes(200_000))
        assert load(path).size == (40, 30)

    def test_stop_event_cancels_pipeline_cooperatively(self, tmp_path):
        """stop_event set before run() skips pending covers without raising exceptions."""
        import threading
        from core.pipeline import RenderPipeline
        from core.models import RenderOptions
        from core.registry import ProfileRegistry

        covers = tmp_path / "covers"
        covers.mkdir()
        # Create two covers so we have something to process
        for name in ("a.png", "b.png"):
            (covers / name).write_bytes(solid((100, 100), (1, 2, 3, 255)).make_blob("png"))

        out = tmp_path / "out"
        profile = ProfileRegistry(PROFILES).load().get("mvs")

        stop = threading.Event()
        stop.set()   # pre-set: _process_one checks event before starting work

        pipeline = RenderPipeline(
            profile=profile, covers_dir=covers, output_dir=out,
            options=RenderOptions(workers=1), logo_paths={},
        )
        report = pipeline.run(stop_event=stop)

        # With stop pre-set, every cover returns "skip" — none should error
        assert report.failed == 0
        assert report.succeeded == 0

    @pytest.mark.parametrize("module", ["blending", "compositor", "perspective", "spine_builder"])
    def test_engine_module_has_no_file_access(self, module):
        """Engine sources must not open, read or save files, nor use os/pathlib."""
        import re
        src = (ROOT / "engine" / f"{module}.py").read_text(encoding="utf-8")
        assert not re.search(r"\bopen\(|filename=|\.save\(|\.read\(|^(import|from) (os|pathlib)\b",
                             src, re.M)

    def test_skip_existing_returns_skip_status(self, tmp_path):
        """_process_one with skip_existing=True must skip pre-existing output."""
        import shutil
        from core.pipeline import RenderPipeline

        covers = tmp_path / "covers"; covers.mkdir()
        out    = tmp_path / "out";    out.mkdir()
        shutil.copy(ASSETS / "cover.webp", covers / "cover.webp")
        # Pre-create the output so it already exists
        (out / "cover.webp").write_bytes(b"already_rendered")

        stats = RenderPipeline(
            profile=ProfileRegistry(PROFILES).load().get("mvs"),
            covers_dir=covers, output_dir=out,
            options=RenderOptions(workers=1, skip_existing=True),
            logo_paths={}, marquees_dir=tmp_path / "m",
        ).run()

        assert stats.skipped == 1
        assert stats.succeeded == 0
        # Pre-existing file must not be overwritten
        assert (out / "cover.webp").read_bytes() == b"already_rendered"

    def test_process_one_dry_run_no_output_file(self, tmp_path):
        """_process_one with dry_run=True must not write any file."""
        import shutil
        from core.pipeline import RenderPipeline

        covers = tmp_path / "covers"; covers.mkdir()
        shutil.copy(ASSETS / "cover.webp", covers / "cover.webp")

        stats = RenderPipeline(
            profile=ProfileRegistry(PROFILES).load().get("mvs"),
            covers_dir=covers, output_dir=tmp_path / "out",
            options=RenderOptions(workers=1, dry_run=True),
            logo_paths={}, marquees_dir=tmp_path / "m",
        ).run()

        assert stats.dry == 1
        out_dir = tmp_path / "out"
        assert not out_dir.exists() or not any(out_dir.iterdir())


# ===========================================================================
# BLOCO 2 — Internal engine asserts
# ===========================================================================

class TestEngineAsserts:
    """Verify that asserts in engine/ fire correctly on invalid inputs."""

    # ------------------------------------------------------------------
    # compose_cover() — public boundary asserts
    # ------------------------------------------------------------------

    def test_compose_cover_rejects_none_cover(self):
        profile  = ProfileRegistry(PROFILES).load().get("mvs")
        template = load(profile.template_path)
        with pytest.raises(AssertionError, match="cover_img must not be None"):
            from engine.compositor import compose_cover
            compose_cover(
                cover_img=None, profile=profile,
                options=RenderOptions(), template_img=template,
            )

    def test_compose_cover_rejects_non_rgba_cover(self):
        from engine.compositor import compose_cover
        profile  = ProfileRegistry(PROFILES).load().get("mvs")
        template = load(profile.template_path)
        rgb_cover = solid_rgb((100, 200), (100, 150, 200))
        with pytest.raises(AssertionError, match="RGBA mode"):
            compose_cover(
                cover_img=rgb_cover, profile=profile,
                options=RenderOptions(), template_img=template,
            )

    def test_compose_cover_rejects_non_rgba_template(self):
        from engine.compositor import compose_cover
        profile = ProfileRegistry(PROFILES).load().get("mvs")
        cover   = load(ASSETS / "cover.webp")
        rgb_tpl = solid_rgb((703, 1000), (0, 0, 0))
        with pytest.raises(AssertionError, match="RGBA mode"):
            compose_cover(
                cover_img=cover, profile=profile,
                options=RenderOptions(), template_img=rgb_tpl,
            )

    # ------------------------------------------------------------------
    # build_spine() — geometry and layout asserts
    # ------------------------------------------------------------------

    def _base_geom(self, name="mvs"):
        return ProfileRegistry(PROFILES).load().get(name).geometry

    def _base_layout(self, name="mvs"):
        return ProfileRegistry(PROFILES).load().get(name).layout

    def test_build_spine_rejects_negative_blur(self):
        from engine.spine_builder import build_spine
        cover = load(ASSETS / "cover.webp")
        with pytest.raises(AssertionError, match="blur_radius"):
            build_spine(
                cover=cover, geom=self._base_geom(), layout=self._base_layout(),
                blur_radius=-1, darken_alpha=180,
                game_logo=None, top_logo=None, bottom_logo=None,
            )

    def test_build_spine_rejects_darken_out_of_range(self):
        from engine.spine_builder import build_spine
        cover = load(ASSETS / "cover.webp")
        with pytest.raises(AssertionError, match="darken_alpha"):
            build_spine(
                cover=cover, geom=self._base_geom(), layout=self._base_layout(),
                blur_radius=20, darken_alpha=300,
                game_logo=None, top_logo=None, bottom_logo=None,
            )

    def test_build_spine_rejects_darken_negative(self):
        from engine.spine_builder import build_spine
        cover = load(ASSETS / "cover.webp")
        with pytest.raises(AssertionError, match="darken_alpha"):
            build_spine(
                cover=cover, geom=self._base_geom(), layout=self._base_layout(),
                blur_radius=20, darken_alpha=-1,
                game_logo=None, top_logo=None, bottom_logo=None,
            )

    def test_build_spine_rejects_invalid_logo_alpha(self):
        import dataclasses
        from engine.spine_builder import build_spine
        cover  = load(ASSETS / "cover.webp")
        layout = dataclasses.replace(self._base_layout(), logo_alpha=1.5)
        with pytest.raises(AssertionError, match="logo_alpha"):
            build_spine(
                cover=cover, geom=self._base_geom(), layout=layout,
                blur_radius=20, darken_alpha=180,
                game_logo=None, top_logo=None, bottom_logo=None,
            )

    def test_build_spine_rejects_center_y_out_of_bounds(self):
        import dataclasses
        from core.models import LogoSlot
        from engine.spine_builder import build_spine
        cover  = load(ASSETS / "cover.webp")
        geom   = self._base_geom()
        # Place game logo center_y way beyond spine height
        bad_slot = dataclasses.replace(
            self._base_layout().game, center_y=geom.spine_h + 500
        )
        layout = dataclasses.replace(self._base_layout(), game=bad_slot)
        with pytest.raises(AssertionError, match="center_y"):
            build_spine(
                cover=cover, geom=geom, layout=layout,
                blur_radius=20, darken_alpha=180,
                game_logo=None, top_logo=None, bottom_logo=None,
            )

    def test_build_spine_valid_boundary_passes(self):
        """Asserts must not fire for correctly configured inputs."""
        import dataclasses
        from core.models import LogoSlot
        from engine.spine_builder import build_spine
        cover  = load(ASSETS / "cover.webp")
        geom   = self._base_geom()
        # center_y exactly at spine boundary — must pass
        edge_slot = dataclasses.replace(self._base_layout().game, center_y=geom.spine_h)
        layout    = dataclasses.replace(self._base_layout(), game=edge_slot)
        result = build_spine(
            cover=cover, geom=geom, layout=layout,
            blur_radius=0, darken_alpha=0,
            game_logo=None, top_logo=None, bottom_logo=None,
        )
        assert is_rgba(result)


# ===========================================================================
# Circuit Breaker — BUG-03 + BUG-04 regression tests
# ===========================================================================

class TestCircuitBreaker:
    """Regression tests for circuit breaker threshold and on_progress ordering."""

    def _make_pipeline(self, tmp_path, covers_dir, no_logos=False):
        from core.pipeline import RenderPipeline
        reg = ProfileRegistry(PROFILES).load()
        return RenderPipeline(
            profile      = reg.get("mvs"),
            covers_dir   = covers_dir,
            output_dir   = tmp_path / "out",
            options      = RenderOptions(workers=1),
            logo_paths   = {},
            marquees_dir = tmp_path / "m",
            no_logos     = no_logos,
        )

    @pytest.mark.parametrize("level, shown", [("INFO", False), ("DEBUG", True)])
    def test_a_bad_file_shows_its_cause_without_program_code(self, tmp_path, caplog, level, shown):
        """The terminal showed a Python traceback for each bad file; only --verbose does now."""
        covers = tmp_path / "covers"; covers.mkdir()
        (covers / "bad.webp").write_bytes(b"not an image")
        caplog.set_level(level, logger="box3d")
        self._make_pipeline(tmp_path, covers).run()
        assert "bad.webp: not a supported image" in caplog.text
        assert ("Traceback" in caplog.text) == shown

    def test_single_bad_file_in_3_cover_batch_does_not_trip(self, tmp_path):
        """BUG-03: 1 corrupt file out of 3 must NOT trip the circuit breaker.
        Previously error_threshold=max(1, int(3*0.20))=1, so a single error
        would abort the batch and skip the remaining 2 valid covers.
        """
        import shutil
        covers = tmp_path / "covers"; covers.mkdir()
        shutil.copy(ASSETS / "cover.webp", covers / "good1.webp")
        shutil.copy(ASSETS / "cover.webp", covers / "good2.webp")
        (covers / "bad.webp").write_bytes(b"not an image")  # corrupt

        pipeline = self._make_pipeline(tmp_path, covers)
        stats = pipeline.run()
        # 2 should succeed, 1 should fail, breaker must NOT trip
        assert stats.succeeded == 2
        assert stats.failed    == 1
        assert stats.breaker_tripped is False

    def test_all_bad_files_trips_breaker(self, tmp_path):
        """All 5 files corrupt → total errors (5) > threshold (3) → breaker trips."""
        # 5 bad files: error_threshold = max(3, int(5*0.20)) = 3.
        # After 4 errors total_errors > 3 → breaker trips; 5th is cancelled.
        covers = tmp_path / "covers"; covers.mkdir()
        for i in range(5):
            (covers / f"bad{i}.webp").write_bytes(b"not an image")

        pipeline = self._make_pipeline(tmp_path, covers)
        stats = pipeline.run()
        assert stats.breaker_tripped is True

    def test_20pct_threshold_trips_on_large_batch(self, tmp_path):
        """BUG-03: 4 errors out of 15 covers (>20%) must trip the breaker."""
        import shutil
        covers = tmp_path / "covers"; covers.mkdir()
        for i in range(11):
            shutil.copy(ASSETS / "cover.webp", covers / f"good{i}.webp")
        for i in range(4):
            (covers / f"bad{i}.webp").write_bytes(b"not an image")

        pipeline = self._make_pipeline(tmp_path, covers)
        stats = pipeline.run()
        assert stats.breaker_tripped is True

    def test_on_progress_called_for_trip_item(self, tmp_path):
        """BUG-04: on_progress must be called for the item that trips the breaker.
        Previously the break happened before the on_progress call, leaving the
        UI progress bar stuck on the last successfully-reported cover.
        """
        import shutil
        covers = tmp_path / "covers"; covers.mkdir()
        # 3 good + enough bad to trip (consecutive errors > 10 needs many, but
        # total errors > max(3, ...) is enough here with 11 bad out of 14)
        for i in range(3):
            shutil.copy(ASSETS / "cover.webp", covers / f"good{i}.webp")
        for i in range(11):
            (covers / f"bad{i}.webp").write_bytes(b"not an image")

        progress_calls: list[tuple[int, int, object]] = []
        pipeline = self._make_pipeline(tmp_path, covers)
        stats = pipeline.run(
            on_progress=lambda done, total, result: progress_calls.append(
                (done, total, result)
            )
        )
        assert stats.breaker_tripped is True
        # on_progress must have been called for every item that completed,
        # including the trip item (BUG-04 fix: call before break, not after).
        # With workers=1 total_processed = succeeded + failed.
        total_processed = stats.succeeded + stats.failed
        assert len(progress_calls) == total_processed
        # done values must be contiguous 1..N with no gap
        reported_done = [c[0] for c in progress_calls]
        assert reported_done == list(range(1, total_processed + 1))


# ===========================================================================
# engine/perspective — quality and thread safety
# ===========================================================================

class TestWarpQuality:

    _QUAD = [(80,60),(480,40),(500,440),(60,460)]

    def _warp(self, **kwargs):
        return warp(solid((400, 300), (200, 100, 50, 255)), 600, 500, self._QUAD, **kwargs)

    def test_outside_quad_is_transparent(self):
        out = self._warp()
        for x, y in ((0, 0), (599, 0), (0, 499), (599, 499), (300, 20)):
            assert px(out, x, y)[3] == 0

    def test_solid_colour_is_preserved(self):
        assert px(self._warp(), 280, 250) == (200, 100, 50, 255)

    def test_edges_are_antialiased(self):
        """The slanted edges must have intermediate alpha values, no stair steps."""
        alpha = pixels(self._warp())[:, :, 3]
        partial = (alpha > 0) & (alpha < 255)
        assert partial.sum() > 500
        assert partial[250].sum() <= 6, "edge is blurred over too many pixels"

    def test_edge_has_no_colour_fringe(self):
        """Transparent surroundings must not darken the edge pixels."""
        arr  = pixels(self._warp()).astype(int)
        edge = arr[(arr[:, :, 3] > 30) & (arr[:, :, 3] < 225)][:, :3]
        assert abs(edge - [200, 100, 50]).max() <= 6

    def test_corners_land_on_the_quad(self):
        alpha = pixels(self._warp())[:, :, 3]
        assert alpha[250:, :].max(axis=0).nonzero()[0].max() in range(494, 502)
        assert alpha.max(axis=1).nonzero()[0].min() in range(37, 42)

    def test_every_kernel_changes_the_result(self):
        """ImageMagick 7 ignores filters selected by name; ours must apply."""
        with load(ASSETS / "cover.webp") as cover:
            renders = {k: pixels(warp(cover, 600, 500, self._QUAD, kernel=k)).tobytes()
                       for k in ("robidoux", "catrom")}
        assert len(set(renders.values())) == 2

    def test_filters_match_the_model_options(self):
        from core.models import WARP_KERNELS
        from engine.perspective import _FILTERS
        assert tuple(_FILTERS) == WARP_KERNELS

    def test_backend_label_names_version_and_filter(self):
        from engine.perspective import get_backend_label
        label = get_backend_label("catrom")
        assert label.startswith("ImageMagick ") and "filter=catrom" in label

    def test_concurrent_warps_match_sequential(self):
        from concurrent.futures import ThreadPoolExecutor
        with load(ASSETS / "cover.webp") as cover:
            def job(i: int) -> bytes:
                quad = [(x + i, y) for x, y in self._QUAD]
                return pixels(warp(cover, 600, 500, quad)).tobytes()
            expected = [job(i) for i in range(8)]
            with ThreadPoolExecutor(8) as pool:
                assert list(pool.map(job, range(8))) == expected

    def test_minimum_source_size(self):
        assert warp(solid((1, 1), (255, 0, 0, 255)), 50, 50,
                    [(0,0),(50,0),(50,50),(0,50)]).size == (50, 50)

    def test_warp_does_not_modify_source(self):
        src = solid((40, 30), (1, 2, 3, 255))
        warp(src, 60, 50, [(5,5),(50,5),(50,45),(5,45)], (10, 0, 30, 30))
        assert src.size == (40, 30)


# ===========================================================================
# Input validation (F-04, F-05, F-08 remediation coverage)
# ===========================================================================

class TestInputValidation:

    def test_parse_rgb_str_rejects_negative_channel(self):
        """parse_rgb_str must return None for negative channel values."""
        from cli.utils import parse_rgb_str
        assert parse_rgb_str("-0.1,1.0,1.0") is None

    def test_parse_rgb_str_rejects_value_above_5(self):
        """parse_rgb_str must return None for channel values above 5.0."""
        from cli.utils import parse_rgb_str
        assert parse_rgb_str("6.0,1.0,1.0") is None

    def test_parse_rgb_str_accepts_boundary_values(self):
        """parse_rgb_str must accept exactly 0.0 and 5.0."""
        from cli.utils import parse_rgb_str
        assert parse_rgb_str("0.0,5.0,1.0") is not None

    def test_parse_rgb_str_rejects_wrong_count(self):
        """parse_rgb_str must return None for fewer or more than 3 values."""
        from cli.utils import parse_rgb_str
        assert parse_rgb_str("1.0,1.0") is None
        assert parse_rgb_str("1.0,1.0,1.0,1.0") is None

    def test_parse_rgb_str_valid_returns_matrix_string(self):
        """parse_rgb_str with valid input must return the diagonal matrix string."""
        from cli.utils import parse_rgb_str
        result = parse_rgb_str("1.1,1.0,0.9")
        assert result is not None
        assert "1.1" in result and "1.0" in result and "0.9" in result

    def test_version_is_consistent(self):
        """core/version.__version__ must match the string in bootstrap._VERSION."""
        from core.version import __version__
        from cli.bootstrap import _VERSION
        assert __version__ == _VERSION, (
            f"Version mismatch: core.version={__version__!r}, "
            f"bootstrap._VERSION={_VERSION!r}"
        )


# ---------------------------------------------------------------------------
# cli/diagnostics.py
# ---------------------------------------------------------------------------

class TestDiagnostics:
    """Tests for cli.diagnostics."""

    def test_writes_report_and_creates_directory(self, tmp_path):
        from cli.diagnostics import write_imagemagick_diagnostic
        path = write_imagemagick_diagnostic(tmp_path / "sub" / "logs")
        text = path.read_text(encoding="utf-8")
        assert path == write_imagemagick_diagnostic(tmp_path / "sub" / "logs")   # one file, replaced
        assert [f.name for f in path.parent.iterdir()] == ["imagemagick_diagnostic.log"]
        for section in ("[PLATFORM]", "[PYINSTALLER]", "[ENVIRONMENT]", "[IMAGEMAGICK]"):
            assert section in text
        assert "Version : ImageMagick" in text and "Status  : OK" in text

    def test_disk_error_is_only_a_warning(self, tmp_path, capsys):
        from unittest.mock import patch
        from cli.diagnostics import write_imagemagick_diagnostic
        with patch("pathlib.Path.write_text", side_effect=OSError("disk full")):
            assert isinstance(write_imagemagick_diagnostic(tmp_path), Path)
        assert "disk full" in capsys.readouterr().err

    def test_missing_library_is_reported(self, tmp_path):
        """Without ImageMagick the report is still written and names the problem."""
        from unittest.mock import patch
        from cli.diagnostics import imagemagick_error, write_imagemagick_diagnostic
        with patch.dict(sys.modules, {"wand.api": None}):
            assert "not available" in imagemagick_error()
            text = write_imagemagick_diagnostic(tmp_path).read_text(encoding="utf-8")
        assert "Status  : ImageMagick is not available" in text

    def test_missing_format_is_reported(self):
        from unittest.mock import patch
        from cli.diagnostics import imagemagick_error
        with patch("wand.version.formats", lambda f: [] if f == "WEBP" else [f]):
            assert imagemagick_error().endswith("WEBP")

    def test_cli_render_exits_cleanly_without_imagemagick(self, tmp_path, caplog):
        from unittest.mock import patch
        from cli import main as cli_main
        with patch.object(sys, "argv", ["box3d", "render", "--profile", "mvs"]), \
             patch.object(cli_main, "_DATA", tmp_path), \
             patch.object(cli_main, "imagemagick_error", lambda: "ImageMagick is not available"), \
             pytest.raises(SystemExit) as exc:
            cli_main.main()
        assert exc.value.code == 1


class TestImageMagickInstall:
    """Tests for cli.imagemagick (no network: the download is faked)."""

    _FAKE = b"""#!/bin/sh
mkdir -p squashfs-root/usr/lib/ImageMagick-7.1.2/config-Q16HDRI squashfs-root/usr/etc/ImageMagick-7
"""

    @pytest.fixture
    def im(self, tmp_path, monkeypatch):
        import hashlib, io
        import cli.imagemagick as im
        self.downloads = []

        def urlopen(url, timeout):
            self.downloads.append(url)
            return io.BytesIO(self._FAKE)

        monkeypatch.setattr(im, "_TOOLS", tmp_path / "tools")
        monkeypatch.setattr(im, "_SHA256", hashlib.sha256(self._FAKE).hexdigest())
        monkeypatch.setattr(im.urllib.request, "urlopen", urlopen)
        monkeypatch.setattr(im, "_library_loads", lambda: False)
        monkeypatch.setattr(im, "_can_install", lambda: True)
        # setenv first, so monkeypatch restores both variables afterwards
        monkeypatch.setenv("MAGICK_HOME", "unset")
        monkeypatch.setenv("MAGICK_CONFIGURE_PATH", "unset")
        return im

    def test_nothing_is_downloaded_when_the_library_loads(self, im, monkeypatch):
        import os
        monkeypatch.setattr(im, "_library_loads", lambda: True)
        im.ensure_imagemagick()
        assert self.downloads == [] and os.environ["MAGICK_HOME"] == "unset"

    @pytest.mark.skipif(sys.platform == "win32", reason="the fake AppImage is a shell script")
    def test_installs_once_and_points_wand_at_it(self, im):
        import os
        im.ensure_imagemagick()
        im.ensure_imagemagick()
        usr = im._TOOLS / f"imagemagick-{im._VERSION}" / "usr"
        assert len(self.downloads) == 1
        assert os.environ["MAGICK_HOME"] == str(usr)
        assert "config-Q16HDRI" in os.environ["MAGICK_CONFIGURE_PATH"]
        assert [p.name for p in im._TOOLS.iterdir()] == [f"imagemagick-{im._VERSION}"]

    def test_wrong_hash_is_never_executed(self, im, monkeypatch, caplog):
        import os
        monkeypatch.setattr(im, "_SHA256", "0" * 64)
        monkeypatch.setattr(im.subprocess, "run", lambda *a, **k: pytest.fail("executed"))
        im.ensure_imagemagick()
        assert "SHA-256" in caplog.text
        assert list(im._TOOLS.iterdir()) == [] and os.environ["MAGICK_HOME"] == "unset"

    def test_offline_is_reported_without_raising(self, im, monkeypatch, caplog):
        def offline(url, timeout):
            raise OSError("network unreachable")
        monkeypatch.setattr(im.urllib.request, "urlopen", offline)
        im.ensure_imagemagick()
        assert "network unreachable" in caplog.text


# ---------------------------------------------------------------------------
# Shadow and reflection
# ---------------------------------------------------------------------------

class TestGround:
    """Tests for engine.ground (--shadow / --reflection)."""

    @staticmethod
    def _slanted_box():
        """100x200 canvas; opaque box whose bottom edge drops from y=150 to y=199."""
        box = solid((100, 200), (0, 0, 0, 0))
        for x in range(100):
            box.composite(solid((1, 130 + x // 2), (200, 0, 0, 255)), left=x, top=20)
        # A green line just above the ground makes the mirroring measurable.
        for x in range(100):
            box.composite(solid((1, 4), (0, 200, 0, 255)), left=x, top=146 + x // 2)
        return box

    def test_reflection_touches_the_slanted_ground_line_everywhere(self):
        from engine.ground import add_ground
        out = pixels(add_ground(self._slanted_box(), shadow=False, reflection=True)).astype(int)
        for x in (0, 30, 60, 99):
            ground = 150 + x // 2
            below  = out[ground + 1, x]
            assert below[3] > 90, f"gap under the box at column {x}"
            assert below[1] > 150 and below[0] < 50, "nearest rows must mirror the green line"
            assert out[ground + 10, x][0] > 150, "further rows must mirror the red body"
            assert out[ground + 10, x][3] < below[3], "the reflection must fade"

    def test_box_itself_is_unchanged(self):
        import numpy as np
        from engine.ground import add_ground
        box = self._slanted_box()
        before = pixels(box).copy()
        out = pixels(add_ground(box, shadow=True, reflection=True))
        side = (out.shape[1] - 100) // 2
        opaque = before[..., 3] == 255
        assert np.array_equal(out[:200, side:side + 100][opaque], before[opaque])
        assert np.array_equal(pixels(box), before), "the argument must not be modified"

    def test_shadow_is_black_and_follows_the_line(self):
        from engine.ground import add_ground
        out  = pixels(add_ground(self._slanted_box(), shadow=True, reflection=False))
        side = (out.shape[1] - 100) // 2
        for x in (10, 90):
            r, g, b, a = out[150 + x // 2 + 1, side + x]
            assert a > 60 and max(r, g, b) < 5
        assert out[60, 0][3] == 0, "no shadow far above the ground"

    def test_canvas_growth(self):
        from engine.ground import add_ground
        box = self._slanted_box()
        assert add_ground(box, shadow=True,  reflection=False).size == (120, 210)
        assert add_ground(box, shadow=False, reflection=True).size  == (100, 244)
        assert add_ground(box, shadow=True,  reflection=True).size  == (120, 244)

    def test_canvas_never_exceeds_the_limit(self, monkeypatch):
        import engine.ground as ground
        monkeypatch.setattr(ground, "_MAX_DIM", 205)
        out = ground.add_ground(self._slanted_box(), shadow=True, reflection=True)
        assert out.size == (120, 205)

    def test_empty_render(self):
        from engine.ground import add_ground
        out = add_ground(solid((50, 50), (0, 0, 0, 0)), shadow=True, reflection=True)
        assert pixels(out).max() == 0

    @pytest.mark.parametrize("flags, size", [
        ([], (1406, 2000)), (["--shadow"], (1606, 2100)), (["--reflection"], (1406, 2440)),
    ])
    def test_cli_flags_reach_the_render(self, tmp_path, flags, size):
        import shutil
        from cli.main import build_parser, cmd_render
        covers = tmp_path / "covers"; covers.mkdir()
        shutil.copy(ASSETS / "cover.webp", covers / "cover.webp")
        args = build_parser().parse_args([
            "render", "-p", "mvs", "-i", str(covers), "-o", str(tmp_path / "out"), *flags])
        assert cmd_render(args, ProfileRegistry(PROFILES).load()) == 0
        assert load(tmp_path / "out" / "cover.webp").size == size


# ---------------------------------------------------------------------------
# Pre-batch cover check
# ---------------------------------------------------------------------------

class TestCoverCheck:
    """Tests for engine.measure, core.triage and ``box3d check``."""

    @pytest.fixture(scope="class")
    @classmethod
    def covers(cls, tmp_path_factory):
        """One cover of every kind the check must tell apart."""
        from core.pipeline import _encode
        d = tmp_path_factory.mktemp("check")
        cover = load(ASSETS / "cover.webp")
        (d / "good.webp").write_bytes((ASSETS / "cover.webp").read_bytes())
        (d / "sub").mkdir()
        with cover.clone() as img:
            img.transform(resize="700x")
            (d / "sub" / "copy.png").write_bytes(_encode(img, "png"))
        with load(ASSETS / "marquee.webp") as img:
            img.resize(200, 280)
            (d / "tiny.png").write_bytes(_encode(img, "png"))
        with load(PROFILES / "boxes" / "mvs" / "template.png") as img:
            # Enlarged from very few pixels: large enough, but out of focus.
            img.resize(24, 36)
            img.resize(800, 1200)
            (d / "soft.png").write_bytes(_encode(img, "png"))
        (d / "flat.png").write_bytes(_encode(solid((800, 1200), (200, 30, 30, 255)), "png"))
        (d / "broken.jpg").write_bytes(b"not an image")
        (d / "broken.png").write_bytes((d / "flat.png").read_bytes())
        return d

    @pytest.fixture(scope="class")
    @classmethod
    def registry(cls, tmp_path_factory):
        """The mvs box at half its size: the test cover is large enough for it."""
        root, half = tmp_path_factory.mktemp("half"), lambda v: v // 2
        data = json.loads((PROFILES / "boxes" / "mvs" / "profile.json").read_text(encoding="utf-8"))
        for key in ("template_size", "spine", "cover"):
            data[key] = {k: half(v) for k, v in data[key].items()}
        for key in ("spine_quad", "cover_quad"):
            data[key] = {k: [half(v) for v in p] for k, p in data[key].items()}
        for slot in ("game", "top", "bottom"):
            data["spine_layout"][slot]["center_y"] //= 2
        (root / "boxes" / "mvs").mkdir(parents=True)
        (root / "boxes" / "mvs" / "profile.json").write_text(json.dumps(data), encoding="utf-8")
        with Image(width=703, height=1000) as img:
            img.save(filename=str(root / "boxes" / "mvs" / "template.png"))
        return ProfileRegistry(root).load()

    @pytest.fixture(scope="class")
    @classmethod
    def report(cls, covers, registry):
        from core.pipeline import check_covers
        return check_covers(covers, registry.get("mvs"), workers=2)

    def test_each_problem_is_found(self, report):
        assert report.total == 7 and not report.clean
        assert set(report.problems) == {
            "tiny.png", "soft.png", "flat.png", "broken.jpg", "broken.png"}
        assert report.problems["tiny.png"][0].startswith("small (200x280")
        assert report.problems["soft.png"] == ["blurry"]
        assert report.problems["flat.png"] == ["blank"]
        assert report.problems["broken.jpg"][0].startswith("unreadable (")

    def test_resized_copy_is_a_look_alike_and_blanks_are_not(self, report):
        assert report.similar == [["good.webp", "sub/copy.png"]]

    def test_two_covers_with_one_output_name(self, report):
        assert report.conflicts == [["broken.jpg", "broken.png"]]

    def test_lines_mention_every_finding(self, report):
        text = "\n".join(report.lines())
        for name in ("tiny.png", "soft.png", "sub/copy.png", "broken.jpg"):
            assert name in text
        assert "7 cover(s) checked" in report.lines()[-1]

    def test_calm_but_sharp_artwork_is_not_blurry(self):
        """The dvd template is mostly flat areas; relative sharpness must accept it."""
        from core.triage import _MIN_SHARPNESS
        from engine.measure import measure
        assert measure(load(PROFILES / "boxes" / "dvd" / "template.png"))[1] > _MIN_SHARPNESS

    def test_small_depends_on_the_profile(self, registry):
        from dataclasses import replace
        from core.triage import CoverStats, build_report
        geom  = registry.get("mvs").geometry
        stats = {Path("a.png"): CoverStats(600, 900, 0.2, 0.4, 1)}
        assert build_report(stats, {}, geom).clean
        q = geom.cover_quad
        big = replace(q, **{k: tuple(3 * v for v in getattr(q, k)) for k in ("tl", "tr", "br", "bl")})
        assert not build_report(stats, {}, replace(geom, cover_quad=big)).clean

    @pytest.mark.parametrize("size, found", [
        ((1410, 2000), None), ((1300, 2000), None), ((1550, 2000), None),
        ((2000, 2000), "too wide"), ((1000, 2000), "too tall"),
    ])
    def test_cover_of_another_format_is_reported(self, registry, size, found):
        """A square cover in a tall box is stretched; small differences between scans are not."""
        from dataclasses import replace
        from core.triage import CoverStats, build_report
        geom  = registry.get("mvs").geometry
        stats = {Path("a.png"): CoverStats(*size, 0.2, 0.4, 1)}
        problems = build_report(stats, {}, geom).problems.get("a.png", [])
        assert [p for p in problems if "wrong shape" in p and found in p] if found else not problems
        assert build_report(stats, {}, replace(geom, cover_aspect=None)).clean

    def test_stop_event_ends_the_check_early(self, registry, covers):
        from threading import Event
        from core.pipeline import check_covers
        stop = Event(); stop.set()
        report = check_covers(covers, registry.get("mvs"),
                              workers=1, stop_event=stop)
        assert report.total == 1

    def test_small_covers_are_copied_once(self, registry, covers, tmp_path):
        """A second check must not put the small original beside its enlarged version."""
        import shutil
        from core.pipeline import check_covers
        profile = registry.get("mvs")
        src, dest = tmp_path / "in", tmp_path / "small"
        shutil.copytree(covers, src)
        (src / "sub" / "tiny.png").write_bytes((src / "tiny.png").read_bytes())
        before = {p: p.read_bytes() for p in src.rglob("*") if p.is_file()}

        def files():
            return sorted(p.relative_to(dest).as_posix() for p in dest.rglob("*") if p.is_file())

        assert "2 small cover(s) copied" in check_covers(src, profile, copy_small=dest).copied
        assert files() == ["sub/tiny.png", "tiny.png"]
        assert (dest / "tiny.png").read_bytes() == before[src / "tiny.png"]
        (dest / "tiny.png").unlink()
        (dest / "tiny.webp").write_bytes(b"enlarged")
        report = check_covers(src, profile, copy_small=dest)
        assert "0 small cover(s) copied" in report.copied and "2 already there" in report.copied
        assert files() == ["sub/tiny.png", "tiny.webp"]
        assert report.copied in report.lines()
        assert before == {p: p.read_bytes() for p in src.rglob("*") if p.is_file()}

    def test_small_covers_cannot_go_into_the_covers_directory(self, registry, covers):
        from cli.main import build_parser, cmd_check
        from core.pipeline import check_covers
        for dest in (covers, covers / "small"):
            with pytest.raises(ValueError, match="outside"):
                check_covers(covers, registry.get("mvs"), copy_small=dest)
        assert cmd_check(build_parser().parse_args(
            ["check", "-p", "mvs", "-i", str(covers), "--copy-small", str(covers / "small")]), registry) == 1
        assert not (covers / "small").exists()

    def test_cancelled_check_copies_nothing(self, registry, covers, tmp_path):
        from threading import Event
        from core.pipeline import check_covers
        stop = Event(); stop.set()
        check_covers(covers, registry.get("mvs"),
                     stop_event=stop, copy_small=tmp_path / "small")
        assert not (tmp_path / "small").exists()

    def test_cli_exit_codes(self, registry, covers, tmp_path, capsys):
        import shutil
        from cli.main import build_parser, cmd_check

        def run(directory):
            return cmd_check(build_parser().parse_args(
                ["check", "-p", "mvs", "-i", str(directory)]), registry)

        assert run(covers) == 1
        assert "blurry" in capsys.readouterr().out
        shutil.copy(ASSETS / "cover.webp", tmp_path / "cover.webp")
        assert run(tmp_path) == 0
        assert run(tmp_path / "missing") == 1


# ---------------------------------------------------------------------------
# Spine title
# ---------------------------------------------------------------------------

class TestSpineTitle:
    """Tests for engine.title and --spine-title / --title-font."""

    @pytest.mark.parametrize("stem, title", [
        ("Street Fighter II (USA) [!]",               "Street Fighter II"),
        ("Legend of Zelda, The - Oracle (Europe)",    "The Legend of Zelda - Oracle"),
        ("King of Fighters, The (Japan)",             "The King of Fighters"),
        ("Hello, The Game",                           "Hello, The Game"),
        ("super_mario_world",                         "super mario world"),
        ("Poke\u0301mon",                             "Pok\u00e9mon"),
        ("(USA)",                                     "(USA)"),
        ("Super Mario World-01",                      "Super Mario World"),
        ("Iron Lion, The (USA)-02",                   "The Iron Lion"),
        ("F-15",                                      "F-15"),
        ("Area-88",                                   "Area-88"),
        ("-01",                                       "-01"),
    ])
    def test_title_from_file_name(self, stem, title):
        from core.titles import title_from_stem
        assert title_from_stem(stem) == title

    @pytest.mark.parametrize("text", ["Go", "Street Fighter II", "The King of Fighters 98 - The Slugfest"])
    def test_covers_the_slot_so_that_it_is_only_ever_shrunk(self, text):
        from engine.title import render_title
        img = render_title(text, 281, 79)
        assert img.width >= 281 or img.height >= 79

    def test_two_lines_only_when_letters_get_larger(self):
        from engine.title import render_title
        short, long = render_title("Final Fight", 281, 79), render_title("Teenage Mutant Ninja Turtles", 281, 79)
        assert short.width / short.height > 3
        assert long.width / long.height < 3

    def test_dash_is_dropped_at_the_line_break(self, monkeypatch):
        import engine.title as title
        drawn = []
        monkeypatch.setattr(title, "_draw", lambda text, font, size, *_: drawn.append(text))
        title.render_title("Metal Slug X - Super Vehicle-001", 281, 79)
        assert drawn == ["Metal Slug X\nSuper Vehicle-001"]

    def test_white_letters_with_dark_outline(self):
        from engine.title import render_title
        a = pixels(render_title("Go", 281, 79))
        opaque = a[a[..., 3] == 255][:, :3]
        assert (opaque.min(1) > 250).any() and (opaque.max(1) < 5).any()

    def test_special_characters_are_literal(self, tmp_path, monkeypatch):
        """ImageMagick reads '@file' and expands '%w' in some text operators."""
        from engine.title import render_title
        monkeypatch.chdir(tmp_path)
        (tmp_path / "x").write_text("a much longer text than the name of the file")
        assert render_title("@x", 281, 79).width < 2 * render_title("ox", 281, 79).width
        assert render_title("%w", 281, 79).signature != render_title("1", 281, 79).signature

    def test_missing_glyphs_are_reported(self, caplog):
        from engine.title import render_title
        assert render_title("ドラゴン 3", 281, 79) is None
        assert "--title-font" in caplog.text
        assert render_title("Ação é Coração", 281, 79) is not None

    def _render(self, tmp_path, *flags, marquee=False):
        import shutil
        from cli.main import build_parser, cmd_render
        for name in ("covers", "marquees"):
            (tmp_path / name).mkdir(exist_ok=True)
        shutil.copy(ASSETS / "cover.webp", tmp_path / "covers" / "Game (USA).webp")
        if marquee:
            shutil.copy(ASSETS / "marquee.webp", tmp_path / "marquees" / "Game (USA).webp")
        out  = tmp_path / "out"
        args = build_parser().parse_args([
            "render", "-p", "mvs", "-f", "png", "-i", str(tmp_path / "covers"),
            "-o", str(out), "--marquees-dir", str(tmp_path / "marquees"), *flags])
        code = cmd_render(args, ProfileRegistry(PROFILES).load())
        files = list(out.glob("*.png"))
        return code, load(files[0]).signature if files else None

    def test_title_appears_only_without_a_logo(self, tmp_path):
        plain  = self._render(tmp_path)
        titled = self._render(tmp_path, "--spine-title")
        assert plain[0] == titled[0] == 0 and plain != titled
        for flag in ("--no-logos", "--no-game-logo", "--no-spine"):
            assert self._render(tmp_path, flag) == self._render(tmp_path, flag, "--spine-title")
        assert self._render(tmp_path, marquee=True) == \
            self._render(tmp_path, "--spine-title", marquee=True)

    _DAT = b"""<?xml version="1.0"?>
<!DOCTYPE datafile PUBLIC "-//X//DTD//EN" "http://example.invalid/datafile.dtd">
<datafile><header><name>FinalBurn Neo</name><description>Header</description></header>
<game name="kof98"><description>The King of Fighters '98 - The Slugfest / King of Fighters '98 - Dream Match (NGM-2420)</description><rom name="a.p1"/></game>
<machine name="aerofgt"><description>Aero Fighters (World / USA + Canada) (newer)</description></machine>
</datafile>"""
    _GAMELIST = """<gameList><game id="7"><path>./sub/KOF98.zip</path>
<name>King of Fighters '98, The</name><image>./images/kof98-image.png</image></game>
<game><path>.\\mslugx.zip</path><name>Metal Slug X</name></game>
<game><path>./empty.zip</path></game></gameList>""".encode()

    def test_names_from_mame_dat(self):
        import io
        from core.titles import read_names
        assert read_names(io.BytesIO(self._DAT)) == {
            "kof98": "The King of Fighters '98 - The Slugfest", "aerofgt": "Aero Fighters"}

    def test_names_from_gamelist(self):
        import io
        from core.titles import read_names
        assert read_names(io.BytesIO(self._GAMELIST)) == {
            "kof98": "The King of Fighters '98", "mslugx": "Metal Slug X",
            "kof98-image": "The King of Fighters '98"}

    @pytest.mark.parametrize("data", [b"", b"clrmamepro ( name x )", b"<a><b/></a>", b"<gameList><game>"])
    def test_unusable_names_list(self, data):
        import io
        from core.titles import read_names
        with pytest.raises(ValueError):
            read_names(io.BytesIO(data))

    def test_names_list_reaches_the_spine(self, tmp_path, caplog):
        """A listed cover gets the list's title; an unlisted one keeps its file name."""
        listed = tmp_path / "list.dat"
        listed.write_text('<datafile><game name="game (usa)"><description>Metal Slug X'
                          "</description></game></datafile>")
        by_list = self._render(tmp_path, "--title-names", str(listed))
        assert by_list[0] == 0 and by_list != self._render(tmp_path, "--spine-title")

        listed.write_text('<datafile><game name="other"><description>X</description></game></datafile>')
        assert self._render(tmp_path, "--title-names", str(listed)) == \
            self._render(tmp_path, "--spine-title")
        assert "Not in the names list" in caplog.text

    @pytest.mark.parametrize("flag", ["--title-names", "--title-font"])
    def test_bad_file_stops_the_batch_with_an_error_code(self, tmp_path, flag):
        bad = tmp_path / "bad"; bad.write_bytes(b"neither")
        assert self._render(tmp_path, flag, str(bad)) == (1, None)
        assert self._render(tmp_path, flag, str(tmp_path / "missing")) == (1, None)

    def test_title_font_implies_title_and_is_validated(self, tmp_path):
        from engine.title import DEFAULT_FONT
        titled = self._render(tmp_path, "--spine-title")
        assert self._render(tmp_path, "--title-font", str(DEFAULT_FONT)) == titled
        fake = tmp_path / "fake.ttf"; fake.write_bytes(b"not a font")
        from core.pipeline import _is_font
        assert _is_font(DEFAULT_FONT) and not _is_font(fake) and not _is_font(tmp_path / "none.ttf")


# ---------------------------------------------------------------------------
# --no-spine and granular logo flags
# ---------------------------------------------------------------------------

class TestNoSpineAndGranularLogos:
    """Tests for --no-spine (RenderOptions.no_spine) and granular logo flags
    (no_game_logo / no_fixed_logos on RenderPipeline)."""

    # ── no_spine ──────────────────────────────────────────────────────────────

    def test_no_spine_renders_without_error(self, tmp_path):
        """RenderOptions(no_spine=True) must produce a successful render."""
        import shutil
        covers = tmp_path / "covers"; covers.mkdir()
        shutil.copy(ASSETS / "cover.webp", covers / "cover.webp")

        from core.pipeline import RenderPipeline
        stats = RenderPipeline(
            profile=ProfileRegistry(PROFILES).load().get("mvs"),
            covers_dir=covers,
            output_dir=tmp_path / "out",
            options=RenderOptions(workers=1, no_spine=True),
            logo_paths={},
            marquees_dir=tmp_path / "nomarq",
        ).run()
        assert stats.succeeded == 1

    def test_no_spine_result_differs_from_default(self, tmp_path):
        """A no-spine render must produce a pixel-different result from the normal render."""
        import shutil, numpy as np
        covers = tmp_path / "covers"; covers.mkdir()
        shutil.copy(ASSETS / "cover.webp", covers / "cover.webp")

        registry = ProfileRegistry(PROFILES).load()
        common = dict(
            profile=registry.get("mvs"),
            covers_dir=covers,
            logo_paths={},
            marquees_dir=tmp_path / "nomarq",
        )

        from core.pipeline import RenderPipeline

        out_normal = tmp_path / "normal"; out_normal.mkdir()
        RenderPipeline(
            output_dir=out_normal,
            options=RenderOptions(workers=1, no_spine=False),
            **common,
        ).run()

        out_nospine = tmp_path / "nospine"; out_nospine.mkdir()
        RenderPipeline(
            output_dir=out_nospine,
            options=RenderOptions(workers=1, no_spine=True),
            **common,
        ).run()

        img_normal  = pixels(load(next(out_normal.glob("*.webp"))))
        img_nospine = pixels(load(next(out_nospine.glob("*.webp"))))
        assert not np.array_equal(img_normal, img_nospine), \
            "no_spine render should differ from normal render"

    def test_no_spine_skips_build_spine(self, tmp_path):
        """With no_spine=True, build_spine must never be called."""
        import shutil
        from unittest.mock import patch
        covers = tmp_path / "covers"; covers.mkdir()
        shutil.copy(ASSETS / "cover.webp", covers / "cover.webp")

        from core.pipeline import RenderPipeline
        from engine import compositor as ec

        with patch.object(ec, "build_spine", wraps=ec.build_spine) as mock_bs:
            RenderPipeline(
                profile=ProfileRegistry(PROFILES).load().get("mvs"),
                covers_dir=covers,
                output_dir=tmp_path / "out",
                options=RenderOptions(workers=1, no_spine=True),
                logo_paths={},
                marquees_dir=tmp_path / "nomarq",
            ).run()

        mock_bs.assert_not_called()

    # ── granular logo flags ───────────────────────────────────────────────────

    def test_no_game_logo_suppresses_marquee_only(self, tmp_path):
        """no_game_logo=True must skip _load_game_logo; fixed logos are still loaded."""
        import shutil
        from unittest.mock import patch
        covers = tmp_path / "covers"; covers.mkdir()
        shutil.copy(ASSETS / "cover.webp", covers / "cover.webp")

        from core.pipeline import RenderPipeline
        pipeline = RenderPipeline(
            profile=ProfileRegistry(PROFILES).load().get("mvs"),
            covers_dir=covers,
            output_dir=tmp_path / "out",
            options=RenderOptions(workers=1),
            logo_paths={},
            marquees_dir=tmp_path / "nomarq",
            no_game_logo=True,
        )
        with patch.object(pipeline, "_load_game_logo") as mock_game, \
             patch.object(pipeline, "_load_logo") as mock_fixed:
            pipeline.run()

        mock_game.assert_not_called()
        mock_fixed.assert_called()  # top/bottom logos still attempted

    def test_no_fixed_logos_suppresses_system_logos_only(self, tmp_path):
        """no_fixed_logos=True must skip top/bottom logos; game marquee is still loaded."""
        import shutil
        from unittest.mock import patch
        covers = tmp_path / "covers"; covers.mkdir()
        shutil.copy(ASSETS / "cover.webp", covers / "cover.webp")

        from core.pipeline import RenderPipeline
        pipeline = RenderPipeline(
            profile=ProfileRegistry(PROFILES).load().get("mvs"),
            covers_dir=covers,
            output_dir=tmp_path / "out",
            options=RenderOptions(workers=1),
            logo_paths={},
            marquees_dir=tmp_path / "nomarq",
            no_fixed_logos=True,
        )
        with patch.object(pipeline, "_load_game_logo") as mock_game, \
             patch.object(pipeline, "_load_logo") as mock_fixed:
            pipeline.run()

        mock_fixed.assert_not_called()
        mock_game.assert_called()  # game logo still attempted

    def test_no_logos_still_suppresses_all(self, tmp_path):
        """Backward compat: no_logos=True must still suppress game logo + fixed logos."""
        import shutil
        from unittest.mock import patch
        covers = tmp_path / "covers"; covers.mkdir()
        shutil.copy(ASSETS / "cover.webp", covers / "cover.webp")

        from core.pipeline import RenderPipeline
        pipeline = RenderPipeline(
            profile=ProfileRegistry(PROFILES).load().get("mvs"),
            covers_dir=covers,
            output_dir=tmp_path / "out",
            options=RenderOptions(workers=1),
            logo_paths={},
            marquees_dir=tmp_path / "nomarq",
            no_logos=True,
        )
        with patch.object(pipeline, "_load_game_logo") as mock_game, \
             patch.object(pipeline, "_load_logo") as mock_fixed:
            pipeline.run()

        mock_game.assert_not_called()
        mock_fixed.assert_not_called()

    def test_no_spine_and_no_logos_combined(self, tmp_path):
        """no_spine=True + no_logos=True must render successfully without any logos or spine."""
        import shutil
        covers = tmp_path / "covers"; covers.mkdir()
        shutil.copy(ASSETS / "cover.webp", covers / "cover.webp")

        from core.pipeline import RenderPipeline
        stats = RenderPipeline(
            profile=ProfileRegistry(PROFILES).load().get("mvs"),
            covers_dir=covers,
            output_dir=tmp_path / "out",
            options=RenderOptions(workers=1, no_spine=True),
            logo_paths={},
            marquees_dir=tmp_path / "nomarq",
            no_logos=True,
        ).run()
        assert stats.succeeded == 1


# ===========================================================================
# TestAuditFixes — regression tests for the June 2026 audit
# ===========================================================================

class TestAuditFixes:
    """Regression tests for every critical finding of the June 2026 audit."""

    # -----------------------------------------------------------------------
    # HV-04 — blending RGBA mode assertions
    # -----------------------------------------------------------------------

    def test_screen_over_rejects_rgb_dst(self):
        """screen_over must assert-fail when dst is RGB, not silently IndexError."""
        dst_rgb = solid_rgb((10, 10), (128, 64, 32))
        src     = solid((10, 10), (200, 100, 50, 128))
        with pytest.raises(AssertionError, match="dst must be RGBA"):
            screen_over(dst_rgb, src)

    def test_screen_over_accepts_rgba_dst(self):
        """Sanity: screen_over must succeed when dst is RGBA."""
        dst = solid((10, 10), (128, 64, 32, 255))
        src = solid((10, 10), (200, 100, 50, 128))
        result = screen_over(dst, src)
        assert is_rgba(result)

    # -----------------------------------------------------------------------
    # RD-02 — Atomic delivery: temp+rename
    # -----------------------------------------------------------------------

    def test_atomic_delivery_no_tmp_files_on_success(self, tmp_path):
        """No .tmp files must survive in output_dir after a successful render."""
        import shutil
        covers = tmp_path / "covers"; covers.mkdir()
        shutil.copy(ASSETS / "cover.webp", covers / "cover.webp")

        from core.pipeline import RenderPipeline
        out = tmp_path / "out"
        RenderPipeline(
            profile=ProfileRegistry(PROFILES).load().get("mvs"),
            covers_dir=covers,
            output_dir=out,
            options=RenderOptions(workers=1),
        ).run()

        tmp_files = list(out.rglob("*.tmp"))
        assert tmp_files == [], f"Unexpected .tmp files found: {tmp_files}"

    def test_atomic_delivery_cleanup_on_save_error(self, tmp_path):
        """On save failure the .tmp file must be deleted (no partial files left)."""
        import shutil
        from unittest.mock import patch
        covers = tmp_path / "covers"; covers.mkdir()
        shutil.copy(ASSETS / "cover.webp", covers / "cover.webp")
        out = tmp_path / "out"; out.mkdir()

        from core.pipeline import RenderPipeline
        pipeline = RenderPipeline(
            profile=ProfileRegistry(PROFILES).load().get("mvs"),
            covers_dir=covers,
            output_dir=out,
            options=RenderOptions(workers=1),
        )

        # Simulate the disk filling up half-way through the .tmp file
        real_write = Path.write_bytes

        def boom(self, data):
            if self.suffix == ".tmp":
                real_write(self, data[:100])
                raise OSError("simulated disk full")
            return real_write(self, data)

        with patch.object(Path, "write_bytes", boom):
            summary = pipeline.run()

        # The cover must be recorded as an error (not ok)
        assert summary.failed == 1
        # No .tmp file must remain
        tmp_files = list(out.rglob("*.tmp"))
        assert tmp_files == [], f"Temp file not cleaned up: {tmp_files}"

    # -----------------------------------------------------------------------
    # PF-01 / RD-01 — _safe_open: thumbnail before convert
    # -----------------------------------------------------------------------

    @pytest.mark.parametrize("fmt", ["png", "jpeg"])
    def test_safe_open_downscales_large_image(self, tmp_path, fmt):
        """_safe_open must return an image ≤8192px even for inputs >8192px."""
        from core.pipeline import _safe_open
        # Create an image slightly over the 8192px limit
        big_path = tmp_path / f"big.{fmt}"
        big_path.write_bytes(solid_rgb((9000, 500), (200, 100, 50)).make_blob(fmt))

        result = _safe_open(big_path)
        assert result.width in (8191, 8192)
        assert abs(result.height - 455) <= 1   # aspect ratio kept
        assert is_rgba(result)

    def test_safe_open_accepts_100_megapixels(self, tmp_path):
        """A 10000×10000 input must be downscaled, not rejected."""
        path = tmp_path / "huge.png"
        path.write_bytes(solid_rgb((10_000, 10_000), (100, 150, 200)).make_blob("png"))
        assert load(path).size == (8192, 8192)

    # -----------------------------------------------------------------------
    # HV-03 — parse_rgb_str only catches ValueError
    # -----------------------------------------------------------------------

    def test_parse_rgb_str_returns_none_on_bad_format(self):
        """parse_rgb_str must return None (not raise) for malformed input."""
        from cli.utils import parse_rgb_str
        assert parse_rgb_str("not,numbers,here") is None
        assert parse_rgb_str("1.0,2.0")          is None   # only 2 values
        assert parse_rgb_str("1.0,2.0,99.9")     is None   # out of [0..5] range

    def test_parse_rgb_str_valid_input(self):
        """parse_rgb_str must return a matrix string for valid R,G,B input."""
        from cli.utils import parse_rgb_str
        result = parse_rgb_str("1.0,0.9,1.1")
        assert result is not None
        assert "1.0" in result and "0.9" in result and "1.1" in result

    # -----------------------------------------------------------------------
    # Spine logos
    # -----------------------------------------------------------------------

    def _paste(self, logo, *, rotate=0, alpha=1.0, max_w=50, max_h=50, center_y=100):
        from engine.spine_builder import _paste_logo
        canvas = solid((60, 200), (0, 0, 0, 0))
        _paste_logo(canvas, logo, LogoSlot(max_w=max_w, max_h=max_h,
                                           center_y=center_y, rotate=rotate), alpha)
        return pixels(canvas)

    def test_spine_logo_alpha_applied_correctly(self):
        """logo_alpha=0.5 must halve the logo's own alpha (200 → 100)."""
        arr = self._paste(solid((40, 40), (255, 255, 255, 200)), alpha=0.5)
        assert abs(int(arr[100, 30, 3]) - 100) <= 1

    @pytest.mark.parametrize("rotate, red_row", [(90, 110), (-90, 90)])
    def test_spine_logo_rotation_direction(self, rotate, red_row):
        """Profile angles are counter-clockwise: at +90 the left half ends at the bottom."""
        logo = solid((40, 20), (0, 0, 255, 255))
        logo.composite(solid((20, 20), (255, 0, 0, 255)), left=0, top=0)
        arr = self._paste(logo, rotate=rotate)
        assert arr[red_row, 30, 0] == 255
        assert arr[200 - red_row, 30, 2] == 255

    def test_small_spine_logo_grows_to_its_space(self):
        ys, xs = self._paste(solid((10, 5), (255, 0, 0, 255)))[:, :, 3].nonzero()
        assert (xs.min(), xs.max(), ys.min(), ys.max()) == (5, 54, 88, 112)

    def test_spine_logo_is_shrunk_and_kept_inside(self):
        ys, xs = self._paste(solid((100, 100), (255, 0, 0, 255)), center_y=0)[:, :, 3].nonzero()
        assert xs.max() - xs.min() + 1 == 50
        assert ys.min() == 2, "logo must keep the 2 px margin"


# ===========================================================================
# Imports inside functions — the GUI cannot be opened in CI
# ===========================================================================

def _first_party_imports() -> list[tuple[str, str, str]]:
    import ast
    found = []
    for package in ("cli", "core", "engine", "gui"):
        for path in sorted((ROOT / package).glob("*.py")):
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                if isinstance(node, ast.ImportFrom) and node.level == 0 \
                        and node.module.split(".")[0] in ("cli", "core", "engine"):
                    found += [(f"{package}/{path.name}", node.module, a.name) for a in node.names]
    return found


@pytest.mark.parametrize("where, module, name", _first_party_imports())
def test_first_party_import_resolves(where, module, name):
    """Catches names removed from core/engine but still imported lazily."""
    import importlib
    assert hasattr(importlib.import_module(module), name), f"{where} imports {module}.{name}"


class TestVisualReport:
    """tests/run_visual_tests.py — the page used to approve profiles by eye."""

    def test_every_profile_and_group_is_in_the_report(self):
        from tests.run_visual_tests import GROUP_LABELS, OPTION_VARIANTS, profile_variants
        registry = ProfileRegistry(PROFILES).load()
        variants = profile_variants(registry) + OPTION_VARIANTS
        assert {v.profile for v in variants if v.group == "1_profiles"} == set(registry.names())
        assert {v.group for v in variants} == set(GROUP_LABELS)
        assert len({v.id for v in variants}) == len(variants)

    def test_report_uses_the_given_cover(self, tmp_path):
        import shutil
        from tests.run_visual_tests import main
        (tmp_path / "covers" / "mvs").mkdir(parents=True)
        shutil.copy(ASSETS / "cover.webp", tmp_path / "covers" / "mvs" / "Fish & Chips.webp")
        assert main(["--out", str(tmp_path), "--covers", str(tmp_path / "covers"), "--groups", "1_profiles"]) == 0
        html = (tmp_path / "report.html").read_text(encoding="utf-8")
        assert "Fish &amp; Chips" in html and "{{" not in html
        assert html.count("data:image/webp;base64,") == len(ProfileRegistry(PROFILES).load())


class TestTestCover:
    """RenderPipeline.render_test — one cover before the batch."""

    @pytest.fixture
    def covers(self, tmp_path):
        import shutil
        d = tmp_path / "covers"
        (d / "sub").mkdir(parents=True)
        for name in ("Alpha.webp", "Beta 2.webp", "sub/Beta.webp"):
            shutil.copy(ASSETS / "cover.webp", d / name)
        return d

    def _pipeline(self, covers, out, **options):
        from core.pipeline import RenderPipeline
        return RenderPipeline(ProfileRegistry(PROFILES).load().get("mvs"), covers, out,
                              RenderOptions(**options))

    def test_same_image_as_the_batch_and_nothing_written(self, covers, tmp_path):
        out  = tmp_path / "out"
        pipe = self._pipeline(covers, out, output_format="png", missing_logo="title", shadow=True)
        name, data = pipe.render_test()
        assert name == "Alpha.webp" and not out.exists()
        pipe.run()
        assert data == (out / "Alpha.png").read_bytes()

    def test_preview_has_the_pixels_of_the_test(self, covers, tmp_path):
        pipe = self._pipeline(covers, tmp_path / "out", output_format="png", shadow=True)
        size, data = pipe.render_preview("sub/Beta.webp")
        with Image(blob=pipe.render_test("sub/Beta.webp")[1]) as img:
            assert size == img.size and data == pixels(img).tobytes()

    def test_cover_is_chosen_by_name(self, covers, tmp_path):
        from core.pipeline import _pick_cover
        assert _pick_cover(covers, "").name == "Alpha.webp"
        assert _pick_cover(covers, "beta").name == "Beta.webp"      # the exact name wins
        assert _pick_cover(covers, "sub/Beta.webp").parent.name == "sub"
        assert _pick_cover(covers, "ta 2").name == "Beta 2.webp"
        assert _pick_cover(covers, "Beta.webp").name == "Beta.webp"
        with pytest.raises(ValueError, match="No cover matches 'zelda'"):
            _pick_cover(covers, "zelda")
        with pytest.raises(ValueError, match="No cover images"):
            _pick_cover(tmp_path / "missing", "")

    def test_bad_assets_raise(self, covers, tmp_path):
        with pytest.raises(ValueError, match="Names list .*none.xml"):
            self._pipeline(covers, tmp_path, missing_logo="title",
                           title_names=tmp_path / "none.xml").render_test()

    def test_cli_writes_only_the_test_file(self, covers, tmp_path):
        from cli.main import build_parser, cmd_render
        registry, out = ProfileRegistry(PROFILES).load(), tmp_path / "out"

        def run(*extra):
            return cmd_render(build_parser().parse_args(
                ["render", "-p", "mvs", "-i", str(covers), "-o", str(out), *extra]), registry)

        assert run("--test", "zelda") == 1
        assert run("--test") == 0
        assert run("--test", "beta", "-f", "png") == 0
        assert sorted(f.name for f in out.iterdir()) == ["box3d-test.png", "box3d-test.webp"]


class TestReviewFixes:
    """Regression tests for the faults found by the review of December 2026."""

    @pytest.fixture
    def covers(self, tmp_path):
        import shutil
        d = tmp_path / "covers"
        d.mkdir()
        shutil.copy(ASSETS / "cover.webp", d / "game.webp")
        return d

    @pytest.mark.parametrize("sub", ["", "out", "a/b"])
    def test_output_inside_the_covers_is_refused(self, covers, sub):
        """game.webp was replaced by its own box."""
        from core.pipeline import RenderPipeline
        before = (covers / "game.webp").read_bytes()
        pipe   = RenderPipeline(ProfileRegistry(PROFILES).load().get("mvs"), covers,
                                covers / sub, RenderOptions())
        report = pipe.run()
        assert report.total == 0 and "outside the covers directory" in report.errors[0]
        with pytest.raises(ValueError, match="outside the covers directory"):
            pipe.render_test()
        assert [f.name for f in covers.rglob("*")] == ["game.webp"]
        assert (covers / "game.webp").read_bytes() == before

    def test_photo_rotation_is_applied(self, tmp_path):
        """Photos taken with the phone upright were rendered lying down."""
        import struct
        from core.pipeline import _safe_open
        with solid_rgb((60, 40), (255, 0, 0)) as img:
            data = img.make_blob("jpeg")
        exif = b"Exif\0\0MM\0*" + struct.pack(">IHHHIHHI", 8, 1, 0x0112, 3, 1, 6, 0, 0)
        path = tmp_path / "photo.jpg"
        path.write_bytes(data[:2] + b"\xff\xe1" + struct.pack(">H", len(exif) + 2) + exif + data[2:])
        with _safe_open(path) as img:
            assert img.size == (40, 60)

    @pytest.mark.parametrize("change, reason", [
        (None,                                                    "JSON object"),
        ({"cover_fit": "wide"},                                   "cover_fit"),
        ({"spine_source": "top"},                                 "spine_source"),
        ({"cover": {"width": 0, "height": 880}},                  "must be positive"),
        ({"spine_layout": {"top": {"max_w": 80, "max_h": 90, "center_y": 9999}}}, "center_y=9999"),
        ({"spine_layout": {"logo_alpha": 2}},                     "logo_alpha"),
        ({"cover_quad": {"tl": [247, 43], "tr": [1249, 1777], "br": [1290, 223], "bl": [247, 1954]}},
         "two corners of the cover"),                             # corners changed places
        ({"spine_quad": {"tl": [10, 10], "tr": [60, 900], "br": [90, 900], "bl": [10, 990]}},
         "two corners of the spine"),                             # one corner pushed inward: one box took a minute
        ({"template_size": {"width": 300, "height": 300}},        "template.png is 1406x2000"),
    ])
    def test_bad_profile_is_reported_and_the_others_still_load(
        self, tmp_path, caplog, change, reason,
    ):
        """A list in profile.json stopped the program; the others failed on every cover."""
        import shutil
        from cli.main import cmd_profiles_validate
        for name in ("mvs", "bad"):
            shutil.copytree(PROFILES / "boxes" / "mvs", tmp_path / "boxes" / name)
        path = tmp_path / "boxes" / "bad" / "profile.json"
        data = json.loads(path.read_text(encoding="utf-8")) | {"name": "bad"}
        path.write_text(json.dumps([] if change is None else data | change), encoding="utf-8")

        registry = ProfileRegistry(tmp_path).load()
        assert "mvs" in registry
        assert cmd_profiles_validate(registry) == 1
        assert reason in caplog.text

    def test_builtin_profiles_pass_validation(self):
        from cli.main import cmd_profiles_validate
        assert cmd_profiles_validate(ProfileRegistry(PROFILES).load()) == 0

    def test_report_survives_an_output_without_unicode(self, tmp_path):
        """`box3d check > report.txt` stopped with UnicodeEncodeError on Windows."""
        import os, subprocess
        with solid_rgb((60, 90), (255, 0, 0)) as img:
            (tmp_path / "tiny.png").write_bytes(img.make_blob("png"))
        done = subprocess.run(
            [sys.executable, "-m", "cli.main", "check", "-p", "mvs", "-i", str(tmp_path)],
            cwd=ROOT, env=os.environ | {"PYTHONIOENCODING": "cp1252"}, capture_output=True)
        assert b"1 cover(s) checked" in done.stdout and b"Traceback" not in done.stderr

    def test_update_replaces_only_builtin_profiles_never_edited(self, tmp_path, monkeypatch):
        """After an update the folder kept the old built-in profiles for ever."""
        import shutil
        import cli.bootstrap as bs
        src, dest = tmp_path / "src", tmp_path / "dest"
        for name in ("mvs", "dvd", "arcade"):
            shutil.copytree(PROFILES / "boxes" / name, src / "boxes" / name)
        shutil.copytree(src, dest)
        old = b"old template"
        for name in ("mvs", "dvd"):
            (dest / "boxes" / name / "template.png").write_bytes(old)
        (dest / "boxes" / "dvd" / "profile.json").write_bytes(
            (dest / "boxes" / "dvd" / "profile.json").read_bytes().replace(b"\n", b"\r\n"))
        (dest / "boxes" / "dvd" / "assets" / "logo_top.png").write_bytes(b"mine")
        # dvd is as an old release shipped it; mvs is not, so the user edited it.
        monkeypatch.setattr(bs, "_OLD_BUILTINS", {"dvd": bs._profile_digest(dest / "boxes" / "dvd"), "mvs": "x"})
        new = (src / "boxes" / "dvd" / "template.png").read_bytes()

        bs._sync_profiles(src, dest)
        assert (dest / "boxes" / "dvd" / "template.png").read_bytes() == new
        assert (dest / "boxes" / "dvd" / "assets" / "logo_top.png").read_bytes() == b"mine"
        assert (dest / "boxes" / "mvs" / "template.png").read_bytes() == old

        # The next release changes arcade, and the record tells that it was not edited.
        (src / "boxes" / "arcade" / "template.png").write_bytes(b"newer")
        shutil.rmtree(dest / "boxes" / "dvd")
        bs._sync_profiles(src, dest)
        assert (dest / "boxes" / "arcade" / "template.png").read_bytes() == b"newer"
        assert (dest / "boxes" / "mvs" / "template.png").read_bytes() == old
        assert (dest / "boxes" / "dvd" / "template.png").read_bytes() == new

    def test_fast_shadow_blur_looks_like_the_exact_one(self):
        from engine.blending import soft_blur
        with solid((400, 300), (0, 0, 0, 0)) as exact:
            with solid((200, 40), (0, 0, 0, 255)) as band:
                exact.composite(band, left=100, top=130)
            with exact.clone() as fast:
                soft_blur(fast, 20, keep=3)
                exact.blur(radius=0, sigma=20)
                assert fast.size == exact.size
                difference = pixels(fast).astype(int) - pixels(exact)
        assert abs(difference[..., 3]).max() <= 4

    @pytest.mark.parametrize("sigma", [1, 8, 20, 100])
    def test_fast_blur_of_a_cover_looks_like_the_exact_one(self, sigma):
        from core.pipeline import _safe_open
        from engine.blending import soft_blur
        with _safe_open(ASSETS / "cover.webp") as exact:
            exact.virtual_pixel = "edge"
            with exact.clone() as fast:
                soft_blur(fast, sigma)
                exact.blur(radius=0, sigma=sigma)
                difference = abs(pixels(fast).astype(int) - pixels(exact))
        assert difference.mean() < 1 and difference.max() <= 24   # the corners, at the largest blur

    def test_alpha_bytes(self):
        from engine.blending import alpha_bytes
        with solid((3, 2), (10, 20, 30, 0)) as img, solid((1, 1), (9, 9, 9, 128)) as dot:
            img.composite(dot, left=2, top=1)
            assert alpha_bytes(img) == bytes([0, 0, 0, 0, 0, 128])

    def test_marquees_folder_is_listed_once(self, covers, tmp_path, monkeypatch):
        """Listing it for every cover took minutes with thousands of marquees."""
        import shutil
        import core.pipeline as cp
        marquees = tmp_path / "marquees"
        marquees.mkdir()
        shutil.copy(ASSETS / "marquee.webp", marquees / "GAME.webp")
        for name in ("a", "b"):
            shutil.copy(covers / "game.webp", covers / f"{name}.webp")
        profile = ProfileRegistry(PROFILES).load().get("mvs")
        names = [Path(f"{n}.webp") for n in ("a", "b", "game")]
        assert cp.scan_covers(covers, marquees, None) == (
            {names[0]: None, names[1]: None, names[2]: marquees / "GAME.webp"}, dict.fromkeys(names))

        listed, index = [], cp._index_assets
        monkeypatch.setattr(cp, "_index_assets", lambda d: listed.append(d) or index(d))
        report = cp.RenderPipeline(profile, covers, tmp_path / "out", RenderOptions(workers=1),
                                   marquees_dir=marquees).run()
        assert report.succeeded == 3 and listed.count(marquees) == 1

class TestFilesInSubfolders:
    """ES-DE and LaunchBox keep covers and logos in subfolders."""

    @pytest.fixture
    def folders(self, tmp_path):
        import shutil
        for name in ("covers/USA/Game.webp", "covers/Japan/Game.webp", "covers/Game.webp", "covers/USA/Other.webp"):
            (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(ASSETS / "cover.webp", tmp_path / name)
        for name in ("marquees/usa/game.webp", "marquees/Game.webp", "marquees/Japan/Other.webp"):
            (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(ASSETS / "marquee.webp", tmp_path / name)
        return tmp_path

    def test_the_same_subfolder_comes_first_then_the_main_folder(self, folders):
        from core.pipeline import scan_covers
        marquees = folders / "marquees"
        assert scan_covers(folders / "covers", marquees)[0] == {
            Path("USA/Game.webp"):   marquees / "usa" / "game.webp",
            Path("Japan/Game.webp"): marquees / "Game.webp",
            Path("Game.webp"):       marquees / "Game.webp",
            Path("USA/Other.webp"):  None}   # the logo of a different subfolder can be another game

    def test_the_box_uses_the_logo_of_the_subfolder(self, folders):
        import shutil
        from core.pipeline import RenderPipeline
        profile = ProfileRegistry(PROFILES).load().get("dvd")

        def render():
            return RenderPipeline(profile, folders / "covers", folders / "out", RenderOptions(),
                                  marquees_dir=folders / "marquees").render_preview(str(Path("USA") / "Other"))
        without = render()
        shutil.copy(ASSETS / "marquee.webp", folders / "marquees" / "usa" / "Other.webp")
        assert render() != without

    def test_the_label_of_the_subfolder(self, folders):
        from core.pipeline import RenderPipeline
        profile = ProfileRegistry(PROFILES).load().get("snes-cart")

        def render(labels):
            return RenderPipeline(profile, folders / "covers", folders / "out", RenderOptions(),
                                  marquees_dir=folders / "none", art_dir=labels).render_preview(str(Path("USA") / "Game"))
        assert render(folders / "marquees") != render(None)

    def test_skip_existing_makes_a_replaced_cover_again(self, folders):
        import os
        from core.pipeline import RenderPipeline
        profile = ProfileRegistry(PROFILES).load().get("dvd")

        def run():
            return RenderPipeline(profile, folders / "covers", folders / "out", RenderOptions(skip_existing=True),
                                  marquees_dir=folders / "marquees").run()
        assert run().succeeded == 4
        assert run().skipped == 4
        box = folders / "out" / "USA" / "Game.webp"
        os.utime(folders / "covers" / "USA" / "Game.webp", (box.stat().st_mtime + 5,) * 2)
        again = run()
        assert (again.succeeded, again.skipped) == (1, 3)

    @pytest.mark.parametrize("name, options, folder, made", [
        ("dvd",       {},                      "marquees", 1),
        ("dvd",       {},                      "art",      1),
        ("dvd",       {"art": "logo"},         "art",      0),   # the picture does not use it
        ("snes-cart", {},                      "art",      1),
        ("snes-cart", {"art": "cover"},        "marquees", 0),
        ("cd-disc",   {},                      "art",      1)])
    def test_skip_existing_sees_a_new_marquee_and_new_art(self, tmp_path, name, options, folder, made):
        import os, shutil
        from core.pipeline import RenderPipeline
        profile = ProfileRegistry(PROFILES).load().get(name)
        for sub in ("covers", "marquees", "art"):
            (tmp_path / sub).mkdir()
        for game in ("one", "two"):
            shutil.copy(ASSETS / "cover.webp", tmp_path / "covers" / f"{game}.webp")

        def run():
            return RenderPipeline(profile, tmp_path / "covers", tmp_path / "out",
                                  RenderOptions(skip_existing=True, output_size=25, **options),
                                  marquees_dir=tmp_path / "marquees", art_dir=tmp_path / "art").run()
        assert run().succeeded == 2 and run().skipped == 2
        new = tmp_path / folder / "one.webp"
        shutil.copy(ASSETS / "marquee.webp", new)
        os.utime(new, ((tmp_path / "out" / "one.webp").stat().st_mtime + 5,) * 2)
        again = run()
        assert (again.succeeded, again.skipped) == (made, 2 - made)


class TestOutputOverTheInputs:
    """A finished picture has the name of its cover: in the folder of the marquees it replaced the marquee."""

    COMMANDS = {"render": ("render", "-p", "dvd"), "mix": ("mix", "--box", "dvd"),
                "gamepad": ("gamepad", "-p", "ps4", "--system", "X", "--no-marquee")}

    @pytest.fixture
    def run(self, tmp_path, monkeypatch):
        import shutil
        from cli import main as cli
        inputs = tmp_path / "inputs"
        for name in ("covers", "marquees", "spines", "labels", "discs", "screenshots", "mine"):
            (inputs / name).mkdir(parents=True)
            shutil.copy(ASSETS / "cover.webp", inputs / name / "Game.webp")
        (inputs / "setups.csv").write_text("system,dpad\nX,Move\n")
        monkeypatch.setattr(cli, "_DATA", tmp_path)
        registry = ProfileRegistry(PROFILES).load()

        def run(command, folder, *more):
            args = cli.build_parser().parse_args([*self.COMMANDS[command], "-o", str(inputs / folder), *more])
            code = getattr(cli, f"cmd_{command}")(args, registry)
            return code, (inputs / folder / "Game.webp").read_bytes() == (ASSETS / "cover.webp").read_bytes()
        return run

    @pytest.mark.parametrize("command", list(COMMANDS))
    @pytest.mark.parametrize("folder", ["marquees", "spines", "labels", "discs", "screenshots"])
    def test_the_command_line_refuses_it(self, run, caplog, command, folder):
        assert run(command, folder) == (1, True)
        assert f"in the directory of the {folder}" in caplog.text

    def test_the_folders_of_the_options(self, run, tmp_path):
        assert run("render", "mine", "--marquees-dir", str(tmp_path / "inputs" / "covers" / ".." / "mine")) == (1, True)
        assert run("render", "mine") == (0, False)   # a folder that is no input

    def test_the_subfolder_of_a_system(self, run, tmp_path):
        """With one subfolder for each system, the wrong choice is "marquees/snes"."""
        import shutil
        system = tmp_path / "inputs" / "marquees" / "snes"
        system.mkdir()
        shutil.copy(ASSETS / "cover.webp", system / "Game.webp")
        assert run("render", "marquees/snes") == (1, True)


@pytest.mark.skipif(sys.platform == "win32", reason="links need special rights")
class TestLinks:
    """covers/snes can be a link to the collection of a frontend."""

    @pytest.fixture
    def linked(self, tmp_path):
        import shutil
        for name in ("covers", "marquees"):
            (tmp_path / "es-de" / "snes" / name).mkdir(parents=True)
            (tmp_path / name).mkdir()
            (tmp_path / name / "snes").symlink_to(tmp_path / "es-de" / "snes" / name)
        shutil.copy(ASSETS / "cover.webp", tmp_path / "es-de" / "snes" / "covers" / "Game.webp")
        shutil.copy(ASSETS / "marquee.webp", tmp_path / "es-de" / "snes" / "marquees" / "Game.webp")
        return tmp_path

    def pipeline(self, root, out="out"):
        from core.pipeline import RenderPipeline
        return RenderPipeline(ProfileRegistry(PROFILES).load().get("dvd"), root / "covers", root / out,
                              RenderOptions(output_size=25), marquees_dir=root / "marquees")

    def test_covers_and_marquees_are_found(self, linked):
        from core.pipeline import scan_covers
        assert scan_covers(linked / "covers", linked / "marquees")[0] == {
            Path("snes/Game.webp"): linked / "marquees" / "snes" / "Game.webp"}
        assert self.pipeline(linked).run().succeeded == 1
        assert (linked / "out" / "snes" / "Game.webp").is_file()

    def test_bad_links_do_no_harm(self, linked):
        from core.pipeline import _find_covers
        (linked / "covers" / "above").symlink_to(linked / "covers")
        (linked / "covers" / "self").symlink_to(linked / "covers" / "self")
        (linked / "covers" / "gone.webp").symlink_to(linked / "nothing.webp")
        (linked / "covers" / "one.webp").symlink_to(ASSETS / "cover.webp")
        assert _find_covers(linked / "covers") == [linked / "covers" / "one.webp", linked / "covers" / "snes" / "Game.webp"]

    def test_the_output_does_not_replace_files_behind_a_link(self, linked):
        assert self.pipeline(linked).replaces({"marquees": linked / "marquees"}) == []
        # The subfolder of the output is a link too, to the wrong place
        (linked / "out").mkdir()
        (linked / "out" / "snes").symlink_to(linked / "es-de" / "snes" / "covers")
        assert "outside the covers" in self.pipeline(linked).run().errors[0]
        (linked / "out" / "snes").unlink()
        (linked / "out" / "snes").symlink_to(linked / "es-de" / "snes" / "marquees")
        assert self.pipeline(linked).replaces({"marquees": linked / "marquees", "spines": linked}) == ["marquees", "spines"]

    def test_the_folder_above_the_covers_is_allowed(self, linked):
        assert not self.pipeline(linked, "").replaces({"covers": linked / "covers", "marquees": linked / "marquees"})


class TestOldOutputFolder:
    """The folder of the boxes was "converted" up to v3.1.0."""

    def test_the_first_start_gives_it_the_new_name(self, tmp_path, monkeypatch):
        import cli.bootstrap as bs
        monkeypatch.setattr(bs, "_DATA", tmp_path)
        old, new = tmp_path / "output" / "converted", tmp_path / "output" / "3dboxes"
        (old / "snes").mkdir(parents=True)
        (old / "snes" / "Game.webp").write_bytes(b"box")
        bs._bootstrap_data_dir()
        assert (new / "snes" / "Game.webp").read_bytes() == b"box" and not old.exists()
        old.mkdir()   # both: nothing is moved
        bs._bootstrap_data_dir()
        assert old.is_dir() and (new / "snes" / "Game.webp").exists()


class TestRealSpines:
    """A picture of the complete spine takes the place of the blurred cover and of the logos."""

    RED, GREEN, BLUE, WHITE = (200, 0, 0, 255), (0, 200, 0, 255), (0, 0, 200, 255), (255, 255, 255, 255)

    def spine(self, tmp_path, monkeypatch, art, name="dvd", options=None, **kwargs):
        """The flat spine of one box.  *art*: the upper part is green, the lower part is blue."""
        from core.pipeline import RenderPipeline
        from engine import compositor
        for folder in ("covers", "spines", "marquees"):
            (tmp_path / folder).mkdir(exist_ok=True)
        solid((700, 1000), self.RED).save(filename=str(tmp_path / "covers" / "Game.png"))
        solid((300, 100), self.WHITE).save(filename=str(tmp_path / "marquees" / "Game.png"))
        if art is not None:
            art.save(filename=str(tmp_path / "spines" / "game.png"))
        strips, build = [], compositor.build_spine
        monkeypatch.setattr(compositor, "build_spine", lambda **k: strips.append(build(**k)) or strips[-1])
        logos = {slot: tmp_path / "marquees" / "Game.png" for slot in ("top", "bottom")}
        RenderPipeline(ProfileRegistry(PROFILES).load().get(name), tmp_path / "covers", tmp_path / "out",
                       options or RenderOptions(missing_logo="title"), logo_paths=logos,
                       marquees_dir=tmp_path / "marquees", art_dir=tmp_path / "spines", **kwargs).render_test()
        return pixels(strips[0]).astype(int) if strips else None

    def two_colors(self, w, h, on_its_side=False):
        img = solid((w, h), self.GREEN)
        if on_its_side:   # the top of a spine is at the left when the text reads from left to right
            img.composite(solid((w - w // 2, h), self.BLUE), left=w // 2, top=0)
        else:
            img.composite(solid((w, h - h // 2), self.BLUE), left=0, top=h // 2)
        return img

    @pytest.mark.parametrize("name", ["dvd", "snes", "mvs"])
    @pytest.mark.parametrize("size, side", [((60, 800), False), ((140, 700), False), ((800, 60), True)])
    def test_it_fills_the_spine_without_logos(self, tmp_path, monkeypatch, name, size, side):
        out = self.spine(tmp_path, monkeypatch, self.two_colors(*size, on_its_side=side), name)
        half = out.shape[0] // 2
        assert (abs(out[:half - 40] - self.GREEN) <= 3).all() and (abs(out[half + 40:] - self.BLUE) <= 3).all()

    def test_without_a_picture_the_spine_is_as_before(self, tmp_path, monkeypatch):
        out = self.spine(tmp_path, monkeypatch, None)
        assert (out[..., :3] > 250).all(axis=2).any() and out[10, 10, 0] < 150   # the marquee, on the dark cover

    def test_the_cover_shows_behind_a_transparent_part(self, tmp_path, monkeypatch):
        out = self.spine(tmp_path, monkeypatch, solid((60, 800), (0, 0, 0, 0)))
        assert (out[..., 3] == 255).all() and out[..., 0].max() > 20

    def test_no_spine_does_not_read_it(self, tmp_path, monkeypatch):
        (tmp_path / "spines").mkdir()
        (tmp_path / "spines" / "game.webp").write_bytes(b"not an image")
        assert self.spine(tmp_path, monkeypatch, None, options=RenderOptions(no_spine=True)) is None
        with pytest.raises(ValueError, match="game.webp"):
            self.spine(tmp_path, monkeypatch, None)

    def test_the_command_line_uses_the_folder(self, tmp_path, monkeypatch):
        from cli import main as cli
        monkeypatch.setattr(cli, "_DATA", tmp_path)
        seen = []
        monkeypatch.setattr(cli, "_run", lambda args, pipeline: seen.append(pipeline) or 0)
        (tmp_path / "inputs" / "covers").mkdir(parents=True)
        registry = ProfileRegistry(PROFILES).load()
        cli.cmd_render(cli.build_parser().parse_args(["render", "-p", "dvd"]), registry)
        cli.cmd_render(cli.build_parser().parse_args(["render", "-p", "dvd", "--spines-dir", "x"]), registry)
        cli.cmd_mix(cli.build_parser().parse_args(["mix", "--box", "dvd", "--cartridge", "snes-cart"]), registry)
        inputs = tmp_path / "inputs"
        assert [p.art_dir for p in seen[:2]] == [inputs / "spines", Path("x")]
        assert [p.art_dir for p in seen[2].pieces] == [inputs / "spines", inputs / "labels"]


class TestCoreForTheGui:
    """What the Control tab needs from core.pipeline."""

    @pytest.fixture
    def covers(self, tmp_path):
        import shutil
        d = tmp_path / "covers"
        (d / "sub").mkdir(parents=True)
        for name in ("a.webp", "b.webp", "sub/a.webp"):
            shutil.copy(ASSETS / "cover.webp", d / name)
        return d

    def test_render_only_some_covers(self, covers, tmp_path):
        from core.pipeline import RenderPipeline
        out, seen = tmp_path / "out", []
        report = RenderPipeline(
            ProfileRegistry(PROFILES).load().get("mvs"), covers, out, RenderOptions(),
            only={"b", str(Path("sub/a"))},
        ).run(on_progress=lambda done, total, result: seen.append(result.stem))
        assert report.total == report.succeeded == 2
        assert sorted(seen) == ["b", str(Path("sub/a"))]
        assert sorted(f.relative_to(out).as_posix() for f in out.rglob("*.webp")) == ["b.webp", "sub/a.webp"]

    @pytest.fixture
    def profile(self, tmp_path):
        import shutil
        shutil.copytree(PROFILES / "boxes" / "mvs", tmp_path / "profiles" / "boxes" / "mvs")
        return ProfileRegistry(tmp_path / "profiles").load().get("mvs")

    @pytest.mark.parametrize("slot", ["top", "bottom", "game"])
    def test_logo_is_saved_replaced_and_removed(self, profile, tmp_path, slot):
        from cli.bootstrap import _profile_digest
        from cli.utils import auto_logo
        from core.pipeline import profile_logo, save_profile_logo
        digest, assets = _profile_digest(profile.root), profile.root / "assets"
        assert profile_logo(profile, slot) is None
        (assets / f"logo_{slot}.WEBP").write_bytes((ASSETS / "marquee.webp").read_bytes())

        jpg = tmp_path / "new.jpg"
        with solid((60, 30), (255, 0, 0, 255)) as img:
            img.format = "jpeg"
            img.save(filename=str(jpg))
        save_profile_logo(profile, slot, jpg)
        saved = assets / f"logo_{slot}.png"
        assert profile_logo(profile, slot) == auto_logo(assets, f"logo_{slot}") == saved
        assert [f for f in assets.iterdir() if f.name != ".gitkeep"] == [saved]
        with Image(filename=str(saved)) as img:
            assert img.format == "PNG" and img.size == (60, 30)
        save_profile_logo(profile, slot, saved)   # chosen again: still there
        assert saved.is_file()

        bad = tmp_path / "bad.png"
        bad.write_bytes(b"not an image")
        with pytest.raises(ValueError):
            save_profile_logo(profile, slot, bad)
        assert saved.is_file()
        # The profile still counts as not edited, so new versions go on updating it.
        assert _profile_digest(profile.root) == digest
        save_profile_logo(profile, slot, None)
        assert profile_logo(profile, slot) is None and jpg.is_file()

    @pytest.mark.parametrize("name", ProfileRegistry(PROFILES).load().names())
    def test_thumbnail(self, name):
        from core.pipeline import render_thumbnail
        profile = ProfileRegistry(PROFILES).load().get(name)
        (w, h), data = render_thumbnail(profile, ASSETS / "cover.webp", 140)
        assert max(w, h) == 140 and len(data) == w * h * 4
        geom = profile.geometry
        assert w / h == pytest.approx(geom.template_w / geom.template_h, abs=.02)

    def test_work_at_the_same_time(self, covers, tmp_path):
        """
        The GUI draws previews and thumbnails while a batch may start.  Each job sets the
        number of ImageMagick threads, and changing it under a running one was a crash.
        """
        import subprocess
        import sys
        code = f'''
import sys, threading
sys.path.insert(0, {str(PROFILES.parent)!r})
from pathlib import Path
from core.models import RenderOptions
from core.pipeline import RenderPipeline, check_covers, render_thumbnail
from core.registry import ProfileRegistry
covers  = Path({str(covers)!r})
profile = ProfileRegistry({str(PROFILES)!r}).load().get("mvs")
def pipe(n): return RenderPipeline(profile, covers, covers.parent / f"out{{n}}", RenderOptions(workers=n))
jobs = [lambda: render_thumbnail(profile, covers / "a.webp", 100), lambda: pipe(1).render_preview("a.webp"),
        lambda: pipe(4).run(), lambda: check_covers(covers, profile, workers=2)]
threads = [threading.Thread(target=lambda j=j: [j() for _ in range(4)]) for j in jobs]
for t in threads: t.start()
for t in threads: t.join()
print("done")
'''
        result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=120)
        assert result.stdout == "done\n", result.stderr[-2000:]

    def test_the_executables_have_every_coder(self, covers, tmp_path):
        """
        ``hooks/hook-wand.py`` bundles only some of the ImageMagick modules.  A format
        missing there works everywhere but in the published executables.
        """
        import os
        import re
        import subprocess
        import sys
        import wand.api   # noqa: F401  (maps the library into this process)

        maps    = Path("/proc/self/maps")
        library = re.search(r"/\S*/libMagickCore\S*", maps.read_text()) if maps.exists() else None
        found   = list(Path(library[0]).parent.glob("ImageMagick-*/modules-*/coders")) if library else []
        if not found:
            pytest.skip("this ImageMagick has no separate modules")
        hook = (PROFILES.parent / "hooks" / "hook-wand.py").read_text(encoding="utf-8")
        for coder in re.findall(r'"(\w+)"', re.search(r"_CODERS = (.*)", hook)[1]):
            for end in (".la", ".so"):
                (tmp_path / (coder + end)).symlink_to(found[0] / (coder + end))
        code = f'''
import sys
sys.path.insert(0, {str(PROFILES.parent)!r})
from pathlib import Path
from core.models import RenderOptions
from core.pipeline import RenderPipeline, render_thumbnail
from core.registry import ProfileRegistry
covers  = Path({str(covers)!r})
profile = ProfileRegistry({str(PROFILES)!r}).load().get("mvs")
render_thumbnail(profile, covers / "a.webp", 100)
for fmt in ("png", "webp"):
    pipe = RenderPipeline(profile, covers, covers.parent / "out", RenderOptions(
        output_format=fmt, missing_logo="title", shadow=True, reflection=True))
    pipe.render_preview("a.webp")
    pipe.render_test("a.webp")
print("done")
'''
        result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=120,
                                env=os.environ | {"MAGICK_CODER_MODULE_PATH": str(tmp_path)})
        assert result.stdout == "done\n", result.stderr[-2000:]

    def test_box_of_a_profile_not_saved_yet(self, covers, tmp_path):
        from core.pipeline import render_thumbnail, save_profile, smooth_template
        from core.registry import parse_profile
        source   = PROFILES / "boxes" / "cd"
        data     = json.loads((source / "profile.json").read_text(encoding="utf-8")) | {"name": "mine"}
        template = (source / "template.png").read_bytes()
        profile  = parse_profile(data, tmp_path / "boxes" / "mine")
        cover    = covers / "a.webp"
        box      = render_thumbnail(profile, cover, 200, template)
        assert box == render_thumbnail(ProfileRegistry(PROFILES).load().get("cd"), cover, 200)
        logo = Path(__file__).parent / "assets" / "marquee.webp"
        assert render_thumbnail(profile, cover, 200, template, {"game": logo}) != box

        assert not profile.root.exists()
        with pytest.raises(ProfileError):
            save_profile(profile.root, data | {"name": "../out"}, template, None)
        assert not profile.root.exists()
        save_profile(profile.root, data, template, None)
        assert [f.name for f in sorted(profile.root.iterdir())] == ["profile.json", "template.png"]
        assert render_thumbnail(ProfileRegistry(tmp_path).load().get("mine"), cover, 200) == box

        from wand.image import Image
        with Image(blob=smooth_template(template)) as smooth, Image(blob=template) as sharp:
            assert smooth.format == "PNG" and smooth.size == sharp.size

class TestRegistryNames:
    """Each profile name belongs to one folder."""

    def test_second_profile_with_the_same_name_is_reported(self, tmp_path):
        shutil.copytree(PROFILES / "boxes" / "mvs", tmp_path / "boxes" / "mvs")
        shutil.copytree(PROFILES / "boxes" / "mvs", tmp_path / "boxes" / "my-copy")   # "name" not changed
        reg = ProfileRegistry(tmp_path).load()
        assert reg.get("mvs").root == tmp_path / "boxes" / "mvs"
        assert "boxes/mvs already has the name 'mvs'" in reg.skipped["my-copy"]

    def test_name_with_a_line_break_is_rejected(self, tmp_path):
        from core.registry import ProfileError, parse_profile
        data = json.loads((PROFILES / "boxes" / "mvs" / "profile.json").read_text(encoding="utf-8"))
        with pytest.raises(ProfileError, match="Invalid profile name"):
            parse_profile(data | {"name": "mvs\n"}, tmp_path)

class TestProfileTypes:
    """The folder of a profile is its type; the options of one type do not reach the other."""

    def test_each_type_has_its_folder(self):
        reg = ProfileRegistry(PROFILES).load()
        assert set(reg.names("cartridge")) == set(CARTRIDGES)
        assert reg.names("disc") == TestDiscs.NAMES
        assert sorted(reg.names("box") + reg.names("cartridge") + reg.names("disc")) == reg.names()
        assert all(p.root.parent.name == {"box": "boxes", "cartridge": "cartridges", "disc": "discs"}[p.kind] for p in reg.all())

    def test_a_profile_in_the_wrong_place_is_reported(self, tmp_path):
        for source, target in (("boxes/mvs", "cartridges/a"), ("cartridges/n64-cart", "boxes/b"), ("boxes/dvd", "dvd")):
            shutil.copytree(PROFILES / source, tmp_path / target)
        reg = ProfileRegistry(tmp_path).load()
        assert len(reg) == 0
        assert "move it to boxes" in reg.skipped["a"] and "move it to cartridges" in reg.skipped["b"]
        assert "/boxes or" in reg.skipped["dvd"]

    def test_profiles_of_older_versions_move_to_their_folder(self, tmp_path):
        from cli.bootstrap import _sort_profiles
        old = {"mvs": PROFILES / "boxes" / "mvs", "mine": PROFILES / "boxes" / "dvd",
               "label": PROFILES / "cartridges" / "n64-cart"}
        for name, source in old.items():
            shutil.copytree(source, tmp_path / name)
            path = tmp_path / name / "profile.json"
            path.write_text(json.dumps(json.loads(path.read_text(encoding="utf-8")) | {"name": name}))
        (tmp_path / "mine" / "assets").mkdir(exist_ok=True)
        (tmp_path / "mine" / "assets" / "logo_top.png").write_bytes(b"my logo")
        (tmp_path / "broken").mkdir()
        (tmp_path / "broken" / "profile.json").write_text("[]")
        for _ in range(2):   # the second start finds nothing to do
            _sort_profiles(tmp_path)
            reg = ProfileRegistry(tmp_path).load()
            assert reg.names("box") == ["mine", "mvs"] and reg.names("cartridge") == ["label"]
            assert (tmp_path / "boxes" / "mine" / "assets" / "logo_top.png").read_bytes() == b"my logo"
            assert list(reg.skipped) == ["broken"]

        # git moved the profile, but not a logo of the user; and nothing is replaced
        (tmp_path / "mvs" / "assets").mkdir(parents=True)
        (tmp_path / "mvs" / "assets" / "logo_bottom.png").write_bytes(b"left behind")
        (tmp_path / "mine" / "assets").mkdir(parents=True)
        (tmp_path / "mine" / "assets" / "logo_top.png").write_bytes(b"other")
        _sort_profiles(tmp_path)
        assert (tmp_path / "boxes" / "mvs" / "assets" / "logo_bottom.png").read_bytes() == b"left behind"
        assert (tmp_path / "boxes" / "mine" / "assets" / "logo_top.png").read_bytes() == b"my logo"
        assert (tmp_path / "mine" / "assets" / "logo_top.png").read_bytes() == b"other"

    @pytest.mark.parametrize("profile, option, refused", [
        ("snes-cart", ["--no-spine"], True), ("snes-cart", ["--spine-source", "left"], True),
        ("snes-cart", ["--no-rotate"], True), ("snes-cart", ["--no-fixed-logos"], False), ("snes-cart", ["--no-logos"], False),
        ("cd-disc", ["--top-logo", str(ASSETS / "logo_top.png")], False),
        ("mvs", ["--labels-dir", "x"], True), ("mvs", ["--no-spine"], False),
        ("cd-disc", ["--discs-dir", "x"], False), ("cd-disc", ["--labels-dir", "x"], True), ("cd-disc", ["--no-spine"], True),
        ("mvs", ["--spines-dir", "x"], False), ("snes-cart", ["--spines-dir", "x"], True),
        ("cd-disc", ["--spines-dir", "x"], True),
        ("mvs", ["--discs-dir", "x"], True), ("snes-cart", ["--discs-dir", "x"], True)])
    def test_options_of_the_other_type_are_refused(self, tmp_path, caplog, profile, option, refused):
        from cli.main import build_parser, cmd_render
        args = build_parser().parse_args(["render", "-p", profile, "-i", str(ASSETS), "-o", str(tmp_path / "out"),
                                          "--dry-run", *option])
        assert cmd_render(args, ProfileRegistry(PROFILES).load()) == int(refused)
        assert ("These options are only for a" in caplog.text and option[0] in caplog.text) is refused

    def test_the_types_do_not_share_the_output_folder(self, tmp_path, monkeypatch):
        """The box and the cartridge of a game have the same file name: one replaced the other."""
        import cli.main as cm
        monkeypatch.setattr(cm, "_DATA", tmp_path)
        (tmp_path / "in").mkdir()
        shutil.copy(ASSETS / "cover.webp", tmp_path / "in" / "game.webp")
        for profile in ("mvs", "nes-cart", "cd-disc"):
            args = cm.build_parser().parse_args(["render", "-p", profile, "-i", str(tmp_path / "in")])
            assert cm.cmd_render(args, ProfileRegistry(PROFILES).load()) == 0
        assert (tmp_path / "output" / "3dboxes" / "game.webp").exists()
        assert (tmp_path / "output" / "cartridges" / "game.webp").exists()
        assert (tmp_path / "output" / "discs" / "game.webp").exists()


class TestLogoFormats:
    def test_the_box_shows_every_logo_that_the_gui_shows(self, tmp_path):
        """The GUI showed logo_top.jpg as "saved in the profile", but no box had it."""
        from cli.utils import auto_logo
        from core.pipeline import VALID_EXT, profile_logo
        profile = dataclasses.replace(ProfileRegistry(PROFILES).load().get("mvs"), root=tmp_path)
        (tmp_path / "assets").mkdir()
        for ext in VALID_EXT:
            logo = tmp_path / "assets" / f"logo_top{ext}"
            logo.touch()
            assert auto_logo(tmp_path / "assets", "logo_top") == profile_logo(profile, "top") == logo
            logo.unlink()


class TestDiscs:
    """A round face with a hole: the marquee, or the cover, or the real art."""

    RED, BLUE = (200, 30, 30, 255), (30, 30, 200, 255)
    NAMES = ["cd-disc", "dvd-disc", "mini-disc", "umd-disc"]

    def render(self, tmp_path, name="cd-disc", size=(700, 1000), **kwargs):
        from core.pipeline import RenderPipeline, _decode
        (tmp_path / "covers").mkdir(exist_ok=True)
        solid(size, self.RED).save(filename=str(tmp_path / "covers" / "game.png"))
        options = kwargs.pop("options", RenderOptions(output_format="png"))
        pipe = RenderPipeline(ProfileRegistry(PROFILES).load().get(name), tmp_path / "covers", tmp_path / "out",
                              options, marquees_dir=tmp_path / "marquees", **kwargs)
        return pixels(_decode(pipe.render_test()[1], "test")).astype(int)

    @pytest.mark.parametrize("name", ["cd-disc", "dvd-disc", "mini-disc"])
    def test_the_disc_is_round_and_has_a_hole(self, tmp_path, name):
        out = self.render(tmp_path, name)
        h, w = out.shape[:2]
        assert w == h and out[h // 2, w // 2, 3] == 0 and out[30, 30, 3] == 0
        art = out[h // 2, w - 200]
        assert art[3] == 255 and art[0] > 180 and art[1] < 90           # the sharp cover, not darkened
        ring = out[h // 2, w // 2 + round(w / 2 * (9 / (40 if name == "mini-disc" else 60)))]
        assert 100 < ring[3] < 255 and np.ptp(ring[:3]) < 30            # clear plastic
        # Without the light, the picture is the same on both sides.
        assert abs(out[..., 3] - out[:, ::-1, 3]).max() <= 3 and abs(out[..., 3] - out[::-1, :, 3]).max() <= 3

    def test_the_umd_is_in_a_shell_with_a_cap(self, tmp_path):
        """The cap has the color of the plastic, and its letters keep their own color."""
        q     = ProfileRegistry(PROFILES).load().get("umd-disc").geometry.cover_quad
        x, y  = (q.tl[0] + q.br[0]) // 2, (q.tl[1] + q.br[1]) // 2
        white = self.render(tmp_path, "umd-disc")
        green = self.render(tmp_path, "umd-disc", options=RenderOptions(output_format="png", plastic_color="#208030"))
        assert white[30, 30, 3] == 0 and white[y, x, 3] == 255              # round shell, no hole
        art = white[y, q.br[0] - 200]
        assert art[0] > 180 and art[1] < 90                                # the sharp cover
        cap = y + 200, x
        assert white[cap][:3].min() > 200 and green[cap][1] > green[cap][0] + 60
        blue = [img[y - 100:y + 100, x - 250:x + 250] for img in (white, green)]
        ink  = blue[0][..., 2] > blue[0][..., 0] + 80
        assert ink.sum() > 5000 and abs(blue[0] - blue[1])[ink].max() <= 40
        # The cover does not change with the color of the plastic.
        assert (white[y, q.br[0] - 300:q.br[0] - 100] == green[y, q.br[0] - 300:q.br[0] - 100]).all()

    def test_the_marquee_goes_over_every_cover(self, tmp_path):
        """A square cover fits a label, but the hole of a disc would cut its title."""
        (tmp_path / "marquees").mkdir()
        solid((400, 100), self.BLUE).save(filename=str(tmp_path / "marquees" / "game.png"))
        for size in ((700, 1000), (1000, 1000)):
            out = self.render(tmp_path, size=size)
            blue = out[..., 2] > 150
            blue &= out[..., 0] < 100
            rows = np.flatnonzero(blue.any(axis=1))
            assert 40 < rows[0] and rows[-1] < 820 - 18 / 60 * 800      # above the clear ring
            assert out[1200, 820, 0] < 160                              # the cover is darker behind it

    def test_the_title_only_when_it_is_asked_for(self, tmp_path):
        plain  = self.render(tmp_path)
        titled = self.render(tmp_path, options=RenderOptions(output_format="png", missing_logo="title"))
        assert (titled[100:560, 500:1100, :3].min(axis=2) > 240).any()
        assert not (plain[100:560, 500:1100, :3].min(axis=2) > 240).any()

    def test_the_real_art_replaces_the_cover(self, tmp_path):
        for folder in ("art", "marquees"):
            (tmp_path / folder).mkdir()
        solid((900, 900), self.BLUE).save(filename=str(tmp_path / "art" / "GAME.png"))
        solid((400, 100), (255, 255, 255, 255)).save(filename=str(tmp_path / "marquees" / "game.png"))
        out = self.render(tmp_path, art_dir=tmp_path / "art")
        assert out[1200, 820, 2] > 180 and out[1200, 820, 0] < 90
        assert not (out[100:560, 500:1100, :3].min(axis=2) > 240).any()   # no marquee on it

    def test_the_ring_has_the_color_that_was_asked_for(self, tmp_path):
        own  = self.render(tmp_path)
        blue = self.render(tmp_path, options=RenderOptions(output_format="png", plastic_color="#2030a0"))
        assert blue[820, 820 + 170, 2] > blue[820, 820 + 170, 0] + 60
        assert (own[820, 1200:1500] == blue[820, 1200:1500]).all()        # the art does not change

    def test_the_check_looks_at_the_cover(self, tmp_path):
        """Without a marquee, the disc shows the cover itself."""
        from core.pipeline import check_covers
        with Image(width=70, height=100, pseudo="gradient:red-blue") as cover:
            cover.save(filename=str(tmp_path / "game.png"))
        report = check_covers(tmp_path, ProfileRegistry(PROFILES).load().get("cd-disc"))
        assert "small" in report.problems["game.png"][0]


class TestCartridges:
    """Profiles without a spine: a label with a mask, the logo space and the real labels."""

    RED, BLUE = (200, 30, 30, 255), (30, 30, 200, 255)

    @staticmethod
    def profile(name):
        return ProfileRegistry(PROFILES).load().get(name)

    def pipeline(self, tmp_path, name, size, **kwargs):
        from core.pipeline import RenderPipeline
        (tmp_path / "covers").mkdir(exist_ok=True)
        solid(size, self.RED).save(filename=str(tmp_path / "covers" / "Iron Lion (USA).png"))
        options = kwargs.pop("options", RenderOptions(output_format="png"))
        return RenderPipeline(self.profile(name), tmp_path / "covers", tmp_path / "out", options,
                              marquees_dir=tmp_path / "marquees", **kwargs)

    def label(self, pipe):
        """Pixels of the finished label, without its edge."""
        from core.pipeline import _decode
        q   = pipe.profile.geometry.cover_quad
        out = pixels(_decode(pipe.render_test()[1], "test"))
        return out[q.tl[1] + 60:q.br[1] - 60, q.tl[0] + 60:q.br[0] - 60, :3].astype(int)

    @pytest.mark.parametrize("name", CARTRIDGES)
    def test_the_cover_stays_inside_the_label(self, name):
        from core.pipeline import _load_mask, load_template, template_problem
        from engine.compositor import compose_cover
        p = self.profile(name)
        assert p.geometry.spine_quad is None and template_problem(p) is None
        template = load_template(p)
        out  = pixels(compose_cover(solid((400, 400), self.RED), p, RenderOptions(),
                                    template_img=template, mask_img=_load_mask(p))).astype(int)
        base = pixels(template).astype(int)
        mask = pixels(load(p.mask_path))[..., 0]
        plastic = (mask == 0) & (base[..., 3] == 255)
        assert abs(out[plastic] - base[plastic]).max() <= 1       # the plastic does not change
        assert abs(out[mask == 0] - base[mask == 0])[:, 3].max() <= 1
        assert (out[mask > 240][:, 0] > 180).all()                # the art is there
        q = p.geometry.cover_quad
        assert mask[q.bl[1] - 3, q.bl[0] + 3] == 0                # rounded corner
        assert (out[mask > 0][:, 3] >= 254).all()                 # no transparent line around the label

    # ── Color of the plastic ─────────────────────────────────────────────────

    def test_paint_plastic(self):
        from engine.blending import NEUTRAL, paint_plastic
        with solid((4, 4), (NEUTRAL,) * 3 + (128,)) as body, solid_rgb((4, 4), (0, 0, 0)) as dark, \
             solid_rgb((4, 4), (100, 100, 100)) as light:
            assert px(paint_plastic(body, "#c02040"), 1, 1) == (0xc0, 0x20, 0x40, 128)
            assert px(paint_plastic(body, "#c02040", dark), 1, 1) == (0xc0, 0x20, 0x40, 128)
            lit = px(paint_plastic(body, "#000000", light), 1, 1)   # black plastic shines, in white
            assert lit == (100, 100, 100, 128) and px(body, 1, 1) == (NEUTRAL,) * 3 + (128,)

    @pytest.mark.parametrize("name", CARTRIDGES)
    def test_the_plastic_has_the_color_that_was_asked_for(self, name):
        from core.pipeline import load_template
        p = self.profile(name)
        own, red = (pixels(load_template(p, c)).astype(int) for c in (None, "#c02020"))
        mask  = pixels(load(p.mask_path))[..., 0]
        plain = (mask == 0) & (own[..., 3] == 255) & (pixels(load(p.template_path))[..., 0] > 0)   # not the black parts
        for img, color in ((own, p.geometry.plastic_color), (red, "#c02020")):
            asked = [int(color[i:i + 2], 16) for i in (1, 3, 5)]
            assert abs(np.median(img[plain][:, :3], axis=0) - asked).max() < 20
        assert (own[mask == 255] == red[mask == 255]).all()       # the label does not change
        assert (own[..., 3] == red[..., 3]).all()

    @pytest.mark.parametrize("name", ["dvd", "bluray", "switch", "wii", "wii-red", "ds", "3ds", "neogeo", "megadrive"])
    def test_a_case_has_the_color_that_was_asked_for(self, name):
        """The color is only on the frame: the reflections on the art stay white."""
        from core.pipeline import load_template
        p = ProfileRegistry(PROFILES).load().get(name)
        own, red = (pixels(load_template(p, c)).astype(int) for c in (None, "#c02020"))
        q     = p.geometry.cover_quad
        left, right = max(q.tl[0], q.bl[0]) + 12, min(q.tr[0], q.br[0]) - 12
        top, bottom = max(q.tl[1], q.tr[1]) + 12, min(q.bl[1], q.br[1]) - 12
        gloss = np.s_[top:bottom, left:right]
        assert (own[gloss] == red[gloss]).all() and (own[..., 3] == red[..., 3]).all()
        lit   = red[gloss][red[gloss][..., 3] > 8]
        assert len(lit) and np.ptp(lit[:, :3], axis=1).max() <= 2
        frame = red[red[..., 3] > 200].astype(int)
        r, g, b = np.median(frame[:, :3], axis=0)
        assert r > g + 60 and r > b + 60

    def test_plastic_color_in_a_render(self, tmp_path):
        from core.pipeline import RenderPipeline
        corner = lambda pipe: self.whole(pipe)[-60, 200, :3]
        assert np.ptp(corner(self.pipeline(tmp_path, "mega-cart", (700, 1000)))) < 6
        r, g, b = corner(self.pipeline(tmp_path, "mega-cart", (700, 1000), options=RenderOptions(plastic_color="#c02020")))
        assert r > g + 90 and r > b + 90
        pipe  = self.pipeline(tmp_path, "mega-cart", (700, 1000), options=RenderOptions(plastic_color="#c02020"))
        plain = dataclasses.replace(pipe.profile, geometry=dataclasses.replace(pipe.profile.geometry, plastic_color=None))
        report = RenderPipeline(plain, pipe.covers_dir, pipe.output_dir, pipe.options).run()
        assert not report.total and "no plastic_color" in report.errors[0]
        pipe.options = RenderOptions(rgb_matrix="1 0 0  0 1 0  0 0 2")
        assert "--plastic-color in place of --rgb" in pipe.run().errors[0]

    @staticmethod
    def whole(pipe):
        from core.pipeline import _decode
        return pixels(_decode(pipe.render_test()[1], "test")).astype(int)

    def test_a_wrong_color_or_light_is_reported(self, tmp_path):
        from core.pipeline import template_problem
        with pytest.raises(ValueError, match="plastic_color='red'"):
            RenderOptions(plastic_color="red")
        shutil.copytree(self.profile("gb-cart").root, tmp_path / "gb-cart")
        solid((9, 9), self.RED).save(filename=str(tmp_path / "gb-cart" / "light.png"))
        assert "light.png is 9x9" in template_problem(dataclasses.replace(self.profile("gb-cart"), root=tmp_path / "gb-cart"))

    @pytest.mark.parametrize("args, code", [
        (["-p", "gb-cart", "--plastic-color", "c02020"], 0), (["-p", "gb-cart", "--plastic-color", "#c02020"], 0),
        (["-p", "gb-cart", "--plastic-color", "red"], 1), (["-p", "cd", "--plastic-color", "c02020"], 1),
        (["-p", "mvs", "--plastic-color", "c02020"], 0), (["-p", "arcade", "--rgb", "1,1,2"], 1),
        (["-p", "dvd", "--plastic-color", "f0f0f0"], 0), (["-p", "dvd", "--rgb", "1,1,2"], 1),
        (["-p", "gb-cart", "--rgb", "1,1,2"], 1), (["-p", "snes", "--rgb", "1,1,2"], 0)])
    def test_plastic_color_on_the_command_line(self, tmp_path, args, code):
        import cli.main as cm
        self.pipeline(tmp_path, "gb-cart", (300, 300))
        args = cm.build_parser().parse_args(["render", *args, "--dry-run", "-i", str(tmp_path / "covers"),
                                             "-o", str(tmp_path / "out")])
        assert cm.cmd_render(args, ProfileRegistry(PROFILES).load()) == code

    @pytest.mark.parametrize("name", ["switch-cart", "gb-cart", "snes-cart", "cd-disc"])
    def test_the_choice_does_not_depend_on_the_cover(self, tmp_path, name):
        """What is chosen is what every game gets: a cover with the shape of the label is no exception."""
        from core.pipeline import _decode
        (tmp_path / "marquees").mkdir()
        (tmp_path / "labels").mkdir()
        solid((400, 100), self.BLUE).save(filename=str(tmp_path / "marquees" / "Iron Lion (USA).png"))
        solid((500, 500), (20, 200, 40, 255)).save(filename=str(tmp_path / "labels" / "Iron Lion (USA).png"))
        geom = self.profile(name).geometry

        def colors(size, **options):
            """Whether the red of the cover, the blue marquee and the green picture are there."""
            pipe = self.pipeline(tmp_path, name, size, art_dir=tmp_path / "labels",
                                 options=RenderOptions(output_format="png", darken_alpha=180, **options))
            out  = pixels(_decode(pipe.render_test()[1], "test")).astype(int)
            q    = geom.cover_quad
            out  = out[q.tl[1]:q.br[1], q.tl[0]:q.br[0]]
            return [bool(((out[..., c] > 150) & (out[..., :3].sum(axis=2) - out[..., c] < 150)).sum() > 5000) for c in (0, 2, 1)]

        same_shape = round(1000 * (geom.cover_aspect or geom.cover_w / geom.cover_h)), 1000
        assert colors(same_shape, art="logo") == [False, True, False]
        assert colors((1500, 300), art="cover") == [True, False, False]
        assert colors(same_shape) == [False, False, True]

    @pytest.mark.parametrize("missing, fallback, title", [
        (None, True, False), ("title", False, True), ("fallback", True, False), ("nothing", False, False)])
    @pytest.mark.parametrize("name", ["dvd", "snes-cart"])
    def test_a_game_without_a_marquee(self, tmp_path, monkeypatch, name, missing, fallback, title):
        import shutil
        from core import registry
        from engine import compositor
        kind = self.profile(name).root.parent.name
        shutil.copytree(self.profile(name).root, tmp_path / "profiles" / kind / name)
        assets = tmp_path / "profiles" / kind / name / "assets"
        assets.mkdir(exist_ok=True)
        solid((50, 20), self.BLUE).save(filename=str(assets / "logo_game.png"))
        monkeypatch.setattr(self.__class__, "profile", lambda _s, n: registry.ProfileRegistry(tmp_path / "profiles").load().get(n))
        seen, compose = [], compositor.compose_cover
        monkeypatch.setattr(compositor, "compose_cover", lambda **k: seen.append(k) or compose(**k))
        self.pipeline(tmp_path, name, (700, 1000), options=RenderOptions(missing_logo=missing)).render_test()
        logo = seen[0]["game_logo"] is not None
        assert (logo, seen[0]["title"] is not None and not logo) == (fallback, title)   # a logo hides the title

    @pytest.mark.parametrize("options, art, missing", [
        ([], "picture", None), (["--art", "logo"], "logo", None), (["--spine-title"], "picture", "title"),
        (["--title-names", "x"], "picture", "title"), (["--spine-title", "--missing-logo", "nothing"], "picture", "nothing")])
    def test_the_choices_on_the_command_line(self, options, art, missing):
        from cli.main import _shared_options, build_parser
        found = _shared_options(build_parser().parse_args(["render", "-p", "dvd", *options]))
        assert (found["art"], found["missing_logo"]) == (art, missing)

    def test_the_cover_is_no_choice_for_a_spine(self, tmp_path, caplog):
        from cli.main import build_parser, cmd_render
        self.pipeline(tmp_path, "dvd", (70, 100))
        args = ["render", "--art", "cover", "--dry-run", "-i", str(tmp_path / "covers"), "-o", str(tmp_path / "out"), "-p"]
        registry = ProfileRegistry(PROFILES).load()
        assert cmd_render(build_parser().parse_args([*args, "dvd"]), registry) == 1 and "--no-spine" in caplog.text
        assert cmd_render(build_parser().parse_args([*args, "snes-cart"]), registry) == 0

    @pytest.mark.parametrize("bad", [{"art": "empty"}, {"missing_logo": "logo"}])
    def test_a_wrong_choice_is_refused(self, bad):
        with pytest.raises(ValueError, match=next(iter(bad))):
            RenderOptions(**bad)

    def test_marquee_then_title_then_cover(self, tmp_path):
        (tmp_path / "marquees").mkdir()
        size = (700, 1000)
        title = self.label(self.pipeline(tmp_path, "snes-cart", size))
        assert (title.min(axis=2) > 240).any()                    # white letters, without an option
        solid((40, 10), self.BLUE).save(filename=str(tmp_path / "marquees" / "iron lion (usa).png"))
        logo = self.label(self.pipeline(tmp_path, "snes-cart", size))
        blue = logo[..., 2] > 150
        assert blue[:, blue.shape[1] // 2].any() and blue.any(axis=0).sum() > 800   # a small logo grows
        plain = self.label(self.pipeline(tmp_path, "snes-cart", size, no_logos=True))
        empty = self.label(self.pipeline(tmp_path, "snes-cart", size, options=RenderOptions(missing_logo="nothing")))
        assert abs(empty - title).max() > 100   # the title can be turned off
        assert np.ptp(plain[..., 0]) < 16 and plain[..., 0].min() > 180             # sharp cover, not darkened

    # ── Top and bottom logos ─────────────────────────────────────────────────

    GREEN = (20, 200, 40, 255)

    def fixed(self, tmp_path, **slots):
        """Green top logo and blue bottom logo, for ``pipeline()``; and where they are."""
        for name, color in (("top", self.GREEN), ("bottom", self.BLUE)):
            solid((40, 10), color).save(filename=str(tmp_path / f"{name}.png"))
        return {name: tmp_path / f"{name}.png" for name in ("top", "bottom")}

    @staticmethod
    def spot(pipe, channel):
        """Edges (left, top, right, bottom) of one color, on the flat cover."""
        from core.pipeline import _decode
        q   = pipe.profile.geometry.cover_quad
        out = pixels(_decode(pipe.render_test()[1], "test")).astype(int)[q.tl[1]:q.br[1], q.tl[0]:q.br[0]]
        rest = [c for c in range(3) if c != channel]
        ys, xs = np.nonzero((out[..., channel] > 140) & (out[..., rest].max(axis=2) < 90) & (out[..., 3] > 250))
        return (xs.min(), ys.min(), xs.max(), ys.max()) if len(xs) else None

    @pytest.mark.parametrize("name", ["snes-cart", "n64-cart", "cd-disc", "dvd-disc", "mini-disc", "umd-disc"])
    def test_the_fixed_logos_are_in_their_spaces(self, tmp_path, name):
        """Small logos grow to fill the space; the cover behind can be sharp or blurred."""
        pipe = self.pipeline(tmp_path, name, (700, 1000), logo_paths=self.fixed(tmp_path))
        geom = pipe.profile.geometry
        for channel, slot in ((1, geom.cover_top), (2, geom.cover_bottom)):
            x0, y0, x1, y1 = self.spot(pipe, channel)
            assert (x0 + x1) / 2 == pytest.approx(geom.cover_w / 2, abs=3)
            assert (y0 + y1) / 2 == pytest.approx(slot.center_y, abs=3)
            assert min(abs(x1 - x0 - slot.max_w), abs(y1 - y0 - slot.max_h)) < 5

    def test_a_logo_can_be_at_the_side(self, tmp_path):
        pipe = self.pipeline(tmp_path, "snes-cart", (700, 1000), logo_paths=self.fixed(tmp_path))
        geom = pipe.profile.geometry
        side = dataclasses.replace(geom.cover_bottom, center_x=900)
        pipe.profile = dataclasses.replace(pipe.profile, geometry=dataclasses.replace(geom, cover_bottom=side))
        x0, _, x1, _ = self.spot(pipe, 2)
        assert (x0 + x1) / 2 == pytest.approx(900, abs=3)

    def test_no_fixed_logos_on_a_real_label_or_when_they_are_off(self, tmp_path):
        logos = self.fixed(tmp_path)
        assert self.spot(self.pipeline(tmp_path, "snes-cart", (700, 1000), logo_paths=logos, no_fixed_logos=True), 1) is None
        (tmp_path / "labels").mkdir()
        solid((1000, 450), self.RED).save(filename=str(tmp_path / "labels" / "iron lion (usa).png"))
        for name in ("snes-cart", "cd-disc"):
            pipe = self.pipeline(tmp_path, name, (700, 1000), logo_paths=logos, art_dir=tmp_path / "labels")
            assert self.spot(pipe, 1) is None and self.spot(pipe, 2) is None

    def test_a_profile_without_the_spaces_gets_the_default_ones(self):
        """The profiles of version 3.0.9RC have only cover_logo; a box has all its logos on the spine."""
        from core.registry import parse_profile
        data = json.loads((PROFILES / "cartridges" / "snes-cart" / "profile.json").read_text(encoding="utf-8"))
        old  = {k: v for k, v in data.items() if k not in ("cover_top", "cover_bottom")}
        assert parse_profile(old, Path("x")).geometry == parse_profile(data, Path("x")).geometry
        assert self.profile("dvd").geometry.cover_top is None

    def test_a_title_can_run_along_the_label(self, tmp_path, monkeypatch):
        from engine import compositor
        seen = []
        monkeypatch.setattr(compositor, "render_title", lambda text, width, height, **k: seen.append((width, height)))
        pipe = self.pipeline(tmp_path, "snes-cart", (700, 1000))
        geom = pipe.profile.geometry
        slot = dataclasses.replace(geom.cover_logo, rotate=90)
        pipe.profile = dataclasses.replace(pipe.profile, geometry=dataclasses.replace(geom, cover_logo=slot))
        pipe.render_test()
        assert seen == [(slot.max_h, slot.max_w)]

    def test_the_title_uses_the_names_list(self, tmp_path, monkeypatch):
        from engine import compositor
        names, seen = tmp_path / "gamelist.xml", []
        names.write_text("<gameList><game><path>./Iron Lion (USA).zip</path><name>The Full Name</name>"
                         "</game></gameList>", encoding="utf-8")
        monkeypatch.setattr(compositor, "render_title", lambda text, *a, **k: seen.append(text))
        self.pipeline(tmp_path, "snes-cart", (700, 1000), options=RenderOptions(title_names=names)).render_test()
        assert seen == ["The Full Name"]

    def test_a_real_label_replaces_the_cover(self, tmp_path):
        labels = tmp_path / "labels"
        labels.mkdir()
        solid((1000, 450), self.BLUE).save(filename=str(labels / "iron lion (usa).png"))
        out = self.label(self.pipeline(tmp_path, "snes-cart", (700, 1000), art_dir=labels))
        assert (out[..., 2] > 180).all() and (out[..., 0] < 60).all()               # no title on it

    def test_batch_and_spine_options(self, tmp_path):
        options = RenderOptions(workers=2, no_spine=True, no_rotate=True, shadow=True, reflection=True)
        assert self.pipeline(tmp_path, "n64-cart", (900, 1000), options=options).run().succeeded == 1

    def test_the_check_knows_labels(self):
        from core.triage import CoverStats, build_report
        cover  = {Path("a.png"): CoverStats(700, 500, .2, .05, 1)}   # small, blurry, wide
        assert build_report(cover, {}, self.profile("snes-cart").geometry).clean
        # A label that shows the cover itself needs a good one, but its shape does not matter.
        shown  = dataclasses.replace(self.profile("n64-cart").geometry, cover_logo=None)
        report = build_report({Path("a.png"): CoverStats(300, 340, .2, .3, 1)}, {}, shown)
        assert "small" in report.problems["a.png"][0] and len(report.problems["a.png"]) == 1


    def test_the_check_of_a_label_that_shows_the_cover(self, tmp_path):
        from core.pipeline import check_covers
        (tmp_path / "covers").mkdir()
        with load(ASSETS / "cover.webp") as small:
            small.resize(200, 320)
            small.save(filename=str(tmp_path / "covers" / "a.png"))
        found = [check_covers(tmp_path / "covers", self.profile("switch-cart"), art=art).small for art in ("logo", "cover")]
        assert [len(files) for files in found] == [0, 1]

    @pytest.mark.parametrize("change,message", [
        ({"cover_logo": {"max_w": 0, "max_h": 5, "center_y": 5}},    "cover_logo"),
        ({"cover_logo": {"max_w": 5, "max_h": 5, "center_y": 9999}}, "center_y=9999"),
        ({"cover_logo": {"max_w": 5}},                               "max_h"),
        ({"cover_top": {"max_w": 5, "max_h": 0, "center_y": 5}},     "cover_top"),
        ({"cover_bottom": {"max_w": 5, "max_h": 5, "center_y": 5, "center_x": -1}}, "cover_bottom: center_x=-1"),
        ({"spine": {"width": 10, "height": 10}},                     "spine_quad")])
    def test_bad_values_are_refused(self, change, message):
        from core.registry import parse_profile
        data = json.loads((PROFILES / "cartridges" / "n64-cart" / "profile.json").read_text(encoding="utf-8"))
        with pytest.raises(ProfileError, match=message):
            parse_profile(data | change, Path("x"))

    def test_validate_reports_a_bad_mask(self, tmp_path):
        from core.pipeline import template_problem
        shutil.copytree(PROFILES / "cartridges" / "n64-cart", tmp_path / "cartridges" / "n64-cart")
        solid((10, 10), (255, 255, 255, 255)).save(filename=str(tmp_path / "cartridges" / "n64-cart" / "cover_mask.png"))
        problem = template_problem(ProfileRegistry(tmp_path).load().get("n64-cart"))
        assert problem.startswith("cover_mask.png is 10x10")

    def test_a_new_mask_is_an_update(self, tmp_path):
        from cli.bootstrap import _profile_digest
        shutil.copytree(PROFILES / "cartridges" / "n64-cart", tmp_path / "p")
        before = _profile_digest(tmp_path / "p")
        (tmp_path / "p" / "cover_mask.png").write_bytes(b"x")
        assert _profile_digest(tmp_path / "p") != before


class TestOutputSize:
    """The percentage is of the width and the height of the finished picture."""

    def render(self, tmp_path, **options):
        from core.pipeline import RenderPipeline
        profile = ProfileRegistry(PROFILES).load().get("snes-cart")
        (tmp_path / "covers").mkdir(exist_ok=True)
        (tmp_path / "covers" / "a.webp").write_bytes((ASSETS / "cover.webp").read_bytes())
        pipe = RenderPipeline(profile, tmp_path / "covers", tmp_path / "out", RenderOptions(**options))
        assert pipe.run().succeeded == 1
        with Image(filename=str(tmp_path / "out" / f"a.{options['output_format']}")) as img:
            assert pipe.render_preview()[0] == img.size   # the preview has the size of the file
            return img.size

    @pytest.mark.parametrize("fmt", ["png", "webp"])
    def test_the_batch_and_the_preview(self, tmp_path, fmt):
        w, h  = self.render(tmp_path, output_format=fmt)
        files = [(tmp_path / "out" / f"a.{fmt}").stat().st_size]
        for percent in (75, 50, 25):
            assert self.render(tmp_path, output_format=fmt, output_size=percent) == (
                round(w * percent / 100), round(h * percent / 100))
            files.append((tmp_path / "out" / f"a.{fmt}").stat().st_size)
        assert files == sorted(files, reverse=True) and files[-1] < files[0] / 4

    def test_scaled_keeps_the_picture_and_the_transparent_edge(self):
        """No dark or light line where the box ends."""
        from engine.blending import scaled
        with Image(width=80, height=40, background=Color("none")) as img:
            with Image(width=40, height=40, background=Color("#c08040")) as half:
                img.composite(half, 0, 0)
            before = img.make_blob("rgba")
            with scaled(img, 25) as small, scaled(img, 100) as same:
                assert small.size == (20, 10) and same.make_blob("rgba") == before
                small.depth = 8
                data = small.make_blob("rgba")
            assert img.make_blob("rgba") == before
        for i in range(0, len(data), 4):
            if data[i + 3] > 8:
                assert all(abs(a - b) <= 3 for a, b in zip(data[i:i + 3], (0xc0, 0x80, 0x40)))

    def test_wrong_size(self):
        from core.models import MixOptions
        for options in (RenderOptions, MixOptions):
            with pytest.raises(ValueError, match="output_size=33"):
                options(output_size=33)


class TestCoverShape:
    """Round corners, discs, and holes in the template: ``cover_shape`` and ``cut_template``."""

    @staticmethod
    def profile(root, shape=None, spine=False, kind=None):
        def quad(x0, x1):
            return {"tl": [x0, 20], "tr": [x1, 20], "br": [x1, 380], "bl": [x0, 380]}
        data = {"name": "p", "template_size": {"width": 400, "height": 400},
                "cover": {"width": 300, "height": 360}, "cover_quad": quad(80, 380)}
        if spine:
            data |= {"spine": {"width": 60, "height": 360}, "spine_quad": quad(20, 80)}
        if shape:
            data["cover_shape"] = shape
        return parse_profile(data, root, kind)

    @staticmethod
    def alpha(img):
        from engine.blending import alpha_bytes
        return np.frombuffer(alpha_bytes(img), np.uint8).reshape(img.height, img.width)

    def shown(self, profile):
        """What the mask leaves of a full picture.  ImageMagick 7 does not write the alpha of the mask itself."""
        from engine.shape import shape_mask
        full = solid((400, 400), (255, 0, 0, 255))
        full.composite(shape_mask(profile.geometry), operator="dst_in")
        return self.alpha(full)

    @pytest.mark.parametrize("shape, reason", [
        ({"kind": "star"}, "star"), ({"kind": "rounded", "radius": 0}, "radius"), ({"kind": "rounded", "radius": .6}, "radius"),
        ({"kind": "disc", "hole": 1}, "hole"), ({}, "kind"), ("disc", "JSON object"), ({"kind": "rounded", "radius": float("nan")}, "radius"),
    ])
    def test_a_wrong_shape_is_refused(self, tmp_path, shape, reason):
        data = {"name": "p", "template_size": {"width": 9, "height": 9}, "cover": {"width": 9, "height": 9},
                "cover_quad": {"tl": [0, 0], "tr": [9, 0], "br": [9, 9], "bl": [0, 9]}, "cover_shape": shape}
        with pytest.raises(ProfileError, match=reason):
            parse_profile(data, tmp_path)

    def test_a_box_is_no_disc(self, tmp_path):
        with pytest.raises(ProfileError, match="disc"):
            self.profile(tmp_path, {"kind": "disc"}, spine=True)

    def test_round_corners(self, tmp_path):
        a = self.shown(self.profile(tmp_path, {"kind": "rounded", "radius": .1}))   # 30 px
        for y, x in ((22, 82), (22, 377), (377, 82), (377, 377)):
            assert a[y, x] == 0
        for y, x in ((22, 115), (55, 82), (32, 92), (200, 82), (20, 200)):   # the sides and what is in the arc
            assert a[y, x] == 255

    def test_the_corners_beside_the_spine_stay_square(self, tmp_path):
        a = self.shown(self.profile(tmp_path, {"kind": "rounded", "radius": .1}, spine=True))
        assert (a[:, :340] == 255).all() and a[22, 377] == a[377, 377] == 0

    def test_corners_are_round_on_the_real_cover(self, tmp_path):
        """A flat cover drawn at half its real width: the corner is two times higher than wide."""
        from engine.shape import Plane, outlines
        plane = Plane([(0, 0), (100, 0), (100, 400), (0, 400)], 100, 400)
        [line] = outlines(CoverShape("rounded", radius=.1), plane, aspect=.5)
        assert min(y for x, y in line if x == 0) == pytest.approx(20)
        assert min(x for x, y in line if y == 0) == pytest.approx(10)

    def test_disc_with_a_hole(self, tmp_path):
        a = self.shown(self.profile(tmp_path, {"kind": "disc", "hole": .2}, kind="disc"))
        assert a[200, 230] == a[200, 255] == 0 and a[200, 265] == 255   # radius of the hole: 30 px
        assert a[25, 90] == 0 and a[25, 230] == 255
        assert (a > 127).sum() == pytest.approx(np.pi * 150 * 180 * .96, rel=.01)

    def test_the_render_uses_the_shape_and_not_the_picture(self, tmp_path):
        solid((400, 400), (0, 0, 0, 0)).save(filename=str(tmp_path / "template.png"))
        solid((10, 10), (0, 0, 0, 255)).save(filename=str(tmp_path / "cover_mask.png"))   # hides all, and has a wrong size
        profile = self.profile(tmp_path, {"kind": "disc"}, kind="disc")
        assert template_problem(profile) is None
        (tmp_path / "in").mkdir()
        solid((60, 72), (255, 0, 0, 255)).save(filename=str(tmp_path / "in" / "a.png"))
        RenderPipeline(profile, tmp_path / "in", tmp_path / "out", options=RenderOptions(output_format="png")).run()
        with Image(filename=str(tmp_path / "out" / "a.png")) as img:
            a = self.alpha(img)
        assert a[25, 90] == 0 and a[200, 230] == 255

    @pytest.mark.parametrize("spine", [True, False])
    def test_a_white_photo_becomes_a_template(self, tmp_path, spine):
        """The photo hid the cover.  With the holes the cover shows, and there is no gap at any edge."""
        from core.pipeline import cut_template, render_thumbnail
        photo = solid((400, 400), (255, 255, 255, 255)).make_blob("png")
        red   = tmp_path / "red.png"
        solid((300, 360), (255, 0, 0, 255)).save(filename=str(red))
        profile = self.profile(tmp_path, {"kind": "rounded", "radius": .1}, spine)

        def drawn(template):
            size, pixels = render_thumbnail(profile, red, 400, template)
            return np.frombuffer(pixels, np.uint8).reshape(*size[::-1], 4)

        assert (drawn(photo)[..., :3] == 255).all()
        cut = cut_template(photo, profile)
        box = drawn(cut)
        assert tuple(box[200, 230]) == (255, 0, 0, 255)
        assert (box[..., 3] == 255).all()                       # no gap
        assert tuple(box[22, 377]) == (255, 255, 255, 255)      # the round corner is still the photo
        assert (box[200, 50, 0] < 200) == spine                 # the dark spine, or the photo
        with Image(blob=cut) as img:
            a = self.alpha(img)
        assert a[200, 230] == 0 and a[10, 10] == 255 and a[200, 81] == 255   # a thin edge stays

    def test_the_picture_of_a_shape_is_saved_and_removed(self, tmp_path):
        from core.pipeline import render_thumbnail, save_profile
        data     = json.loads((PROFILES / "discs" / "cd-disc" / "profile.json").read_text())
        template = (PROFILES / "discs" / "cd-disc" / "template.png").read_bytes()
        mask     = (PROFILES / "discs" / "cd-disc" / "cover_mask.png").read_bytes()
        folder   = tmp_path / "discs" / "p"
        profile  = parse_profile(data, folder, "disc")
        cover    = ASSETS / "cover.webp"
        new      = render_thumbnail(profile, cover, 200, template, mask=mask)
        save_profile(folder, data, template, mask)
        assert profile.mask_path.read_bytes() == mask
        assert render_thumbnail(profile, cover, 200) == new
        assert render_thumbnail(profile, cover, 200, template) != new   # not saved: the file does not count
        save_profile(folder, data, None, None)
        assert not profile.mask_path.exists() and profile.template_path.exists()



class TestDamagedProfileFiles:
    """A picture of the profile that is not complete, for example after a copy that stopped."""

    @pytest.mark.parametrize("name, file", [
        ("dvd", "template.png"), ("dvd", "light.png"), ("snes-cart", "cover_mask.png")])
    def test_the_batch_tells_which_file_it_is(self, tmp_path, name, file):
        import shutil
        source = ProfileRegistry(PROFILES).load().get(name).root
        root   = tmp_path / "profiles" / source.parent.name / name
        shutil.copytree(source, root)
        if not (root / file).exists():
            shutil.copy(root / "template.png", root / file)
        (root / file).write_bytes((root / file).read_bytes()[:400])
        covers = tmp_path / "covers"
        covers.mkdir()
        shutil.copy(ASSETS / "cover.webp", covers)
        report = RenderPipeline(ProfileRegistry(tmp_path / "profiles").load().get(name), covers,
                                tmp_path / "out", RenderOptions()).run()
        assert report.total == 0 and len(report.errors) == 1
        assert file in report.errors[0] and "damaged" in report.errors[0]

    def test_a_damaged_drawing_of_a_gamepad(self, tmp_path):
        import shutil
        from core.models import GamepadOptions
        from core.pipeline import GamepadPipeline
        from core.setups import Setups
        root = tmp_path / "profiles" / "gamepads" / "xbox360"
        shutil.copytree(PROFILES / "gamepads" / "xbox360", root)
        (root / "base.png").write_bytes((root / "base.png").read_bytes()[:400])
        (tmp_path / "covers").mkdir()
        shutil.copy(ASSETS / "cover.webp", tmp_path / "covers")
        report = GamepadPipeline(
            gamepad=ProfileRegistry(tmp_path / "profiles").load().gamepads["xbox360"],
            setups=Setups("system,game,button_bottom\nSNES,,Jump\n"), covers_dir=tmp_path / "covers",
            output_dir=tmp_path / "out", options=GamepadOptions(system="SNES")).run()
        assert len(report.errors) == 1 and "base.png" in report.errors[0]

    def test_reflections_for_a_template_of_another_size_are_not_used(self, tmp_path):
        import shutil
        from core.pipeline import load_template
        shutil.copytree(PROFILES / "cartridges" / "snes-cart", tmp_path / "cartridges" / "snes-cart")
        profile = ProfileRegistry(tmp_path).load().get("snes-cart")
        shutil.copy(PROFILES / "boxes" / "dvd" / "light.png", profile.light_path)
        with load_template(profile) as other:
            profile.light_path.unlink()
            with load_template(profile) as none:
                assert other.make_blob("rgba") == none.make_blob("rgba")
