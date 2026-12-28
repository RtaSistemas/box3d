"""
tests/test_mix.py — One picture with all the pieces of a game
===============================================================
"""

from __future__ import annotations

import logging
import os
import shutil
import sys
from dataclasses import replace
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

from cli.main import build_parser, cmd_mix                                   # noqa: E402
from core.models import MixOptions, RenderOptions                            # noqa: E402
from core.pipeline import MixPipeline, RenderPipeline                        # noqa: E402
from core.registry import ProfileRegistry                                    # noqa: E402
from engine.mix import SIZE, compose_mix                                     # noqa: E402
from tests.helpers import load, pixels, px, solid, solid_rgb                 # noqa: E402

ASSETS   = ROOT / "tests" / "assets"
RED, GREEN, BLUE, WHITE = (255, 0, 0, 255), (0, 255, 0, 255), (0, 0, 255, 255), (255, 255, 255, 255)


@pytest.fixture(scope="module")
def registry():
    return ProfileRegistry(ROOT / "profiles").load()


def bounds(img, color):
    """Left, top, right and bottom of the pixels with exactly this color."""
    ys, xs = (pixels(img) == color).all(axis=2).nonzero()
    return int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1


class TestComposeMix:

    def test_places_with_a_screenshot(self):
        out = compose_mix(box=solid((300, 400), RED), media=solid((400, 200), GREEN),
                          marquee=solid((600, 100), BLUE), screenshot=solid((400, 300), WHITE), shadow=False)
        assert out.size == SIZE == (1440, 1080)
        assert px(out, 5, 5)[3] == 0                          # transparent around the pieces
        left, top, _, bottom = bounds(out, RED)
        assert left == 47 and bottom == 1027                  # box: bottom left
        assert bounds(out, GREEN)[2:] == (1393, 1027)         # cartridge: bottom right
        assert bounds(out, BLUE)[1:3] == (36, 1393)           # marquee: over the top right corner
        assert px(out, 1370, 60)[:3] == BLUE[:3] and px(out, 700, 300)[:3] == WHITE[:3]

    def test_without_a_screenshot_the_pieces_are_larger_and_in_the_center(self):
        pieces = dict(box=solid((300, 400), RED), media=solid((400, 200), GREEN), marquee=solid((600, 100), BLUE))
        small  = compose_mix(**pieces, screenshot=solid((400, 300), WHITE), shadow=False)
        out    = compose_mix(**pieces, shadow=False)
        box, media, marquee = (bounds(out, color) for color in (RED, GREEN, BLUE))
        assert box[3] == media[3] == 1017 and box[2] < media[0]
        assert abs(box[0] - (1440 - media[2])) <= 1 and abs(marquee[0] - (1440 - marquee[2])) <= 1
        assert marquee[3] < box[1]
        before = bounds(small, RED)
        assert box[3] - box[1] > before[3] - before[1]

    @pytest.mark.parametrize("screen", [True, False])
    @pytest.mark.parametrize("box, media, scale", [
        ((300, 400), (300, 300), 0.42), ((587, 576), (300, 300), 0.96), ((300, 400), (1000, 300), 0.6)])
    def test_the_two_pieces_have_their_real_proportion(self, screen, box, media, scale):
        shot = solid((400, 300), WHITE) if screen else None
        out  = compose_mix(box=solid(box, RED), media=solid(media, GREEN), screenshot=shot, shadow=False,
                           media_scale=scale)
        a, b = bounds(out, RED), bounds(out, GREEN)
        assert abs((b[3] - b[1]) / (a[3] - a[1]) - scale) < 0.01
        assert a[3] == b[3] and a[0] >= 46 and a[2] < b[0] and b[2] <= 1394      # side by side, in the picture
        assert abs((b[2] - b[0]) / (b[3] - b[1]) - media[0] / media[1]) < 0.02

    def test_a_very_small_card_has_a_minimum_size(self):
        out = compose_mix(box=solid((300, 400), RED), media=solid((210, 310), GREEN),
                          screenshot=solid((400, 300), WHITE), shadow=False, media_scale=0.1)
        _, top, _, bottom = bounds(out, GREEN)
        assert bottom - top == 180                                               # half of its area

    def test_only_a_cartridge_gets_the_space_of_the_box(self):
        left, _, right, _ = bounds(compose_mix(media=solid((400, 200), GREEN), shadow=False), GREEN)
        assert right - left == 777 and abs(left - (1440 - right)) <= 1

    @pytest.mark.parametrize("size", [(1600, 900), (224, 320), (400, 300), (100, 800)])
    def test_the_screenshot_keeps_its_shape_and_stays_in_its_area(self, size):
        left, top, right, bottom = bounds(
            compose_mix(screenshot=solid(size, BLUE), shadow=False, frame=False), BLUE)
        assert left >= 294 and top >= 51 and right <= 1380 and bottom <= 869
        assert right - left == 1086 or bottom - top == 818
        assert abs((right - left) / (bottom - top) - size[0] / size[1]) < 0.01

    def test_the_frame_and_the_round_corners(self):
        shot   = solid((400, 300), BLUE)
        framed = compose_mix(screenshot=shot, shadow=False)
        plain  = compose_mix(screenshot=shot, shadow=False, frame=False)
        middle = 460
        x = next(x for x in range(1440) if px(framed, x, middle)[3])
        assert px(framed, x + 3, middle) == (242, 244, 248, 255) and px(framed, x + 9, middle) == BLUE
        assert bounds(plain, BLUE)[0] == 294 and px(plain, 294, 53)[3] < 255   # the corner is cut

    def test_the_pixels_of_an_old_console_stay_sharp(self):
        shot = solid((256, 192), (0, 0, 0, 255))
        with solid((128, 192), WHITE) as half:
            shot.composite(half, left=128, top=0)
        line = pixels(compose_mix(screenshot=shot, shadow=False, frame=False))[460, 300:1370, 0]
        assert ((line > 20) & (line < 235)).sum() <= 2

    def test_the_transparent_border_of_a_piece_does_not_count(self):
        box = solid((300, 400), (0, 0, 0, 0))
        with solid((150, 200), RED) as inner:
            box.composite(inner, left=100, top=20)
        out = compose_mix(box=box, screenshot=solid((400, 300), WHITE), shadow=False)
        left, top, right, bottom = bounds(out, RED)
        assert left == 47 and bottom == 1027 and bottom - top == 663

    def test_the_shadow_is_soft_and_below_the_piece(self):
        box = solid((300, 400), RED)
        out = compose_mix(box=box)
        _, _, right, bottom = bounds(out, RED)
        middle = 720
        below  = px(out, middle, bottom + 8)
        assert below[:3] == (0, 0, 0) and 40 < below[3] < 160
        assert px(out, middle, bottom + 30)[3] < below[3]
        assert px(compose_mix(box=box, shadow=False), middle, bottom + 8)[3] == 0

    def test_a_transparent_marquee_is_accepted(self):
        out = compose_mix(box=solid((30, 40), RED), marquee=solid((50, 20), (0, 0, 0, 0)))
        assert out.size == SIZE

    def test_the_pieces_do_not_change_and_must_be_rgba(self):
        box = solid((300, 400), RED)
        before = pixels(box).copy()
        compose_mix(box=box, screenshot=solid((40, 30), WHITE))
        assert box.size == (300, 400) and (pixels(box) == before).all()
        with pytest.raises(AssertionError, match="screenshot must be RGBA"):
            compose_mix(screenshot=solid_rgb((40, 30), (1, 2, 3)))


@pytest.fixture
def folders(tmp_path):
    for name in ("covers", "marquees", "screens"):
        (tmp_path / name).mkdir()
    shutil.copy(ASSETS / "cover.webp", tmp_path / "covers" / "Game.webp")
    shutil.copy(ASSETS / "marquee.webp", tmp_path / "marquees" / "game.webp")
    with solid((256, 192), BLUE) as shot:
        shot.save(filename=str(tmp_path / "screens" / "GAME.png"))
    return tmp_path


def pipeline(folders, registry, names=("snes", "snes-cart"), piece=None, marquees="marquees", screens="screens",
             out="out", **options):
    covers = folders / "covers"
    return MixPipeline(
        [RenderPipeline(registry.get(n), covers, folders / out, RenderOptions(**(piece or {})),
                        marquees_dir=folders / "marquees") for n in names],
        covers, folders / out, MixOptions(output_format="png", workers=2, **options),
        folders / marquees if marquees else None, folders / screens if screens else None)


class TestMixPipeline:

    def test_batch_with_and_without_a_screenshot(self, folders, registry, caplog):
        (folders / "covers" / "sub").mkdir()
        shutil.copy(ASSETS / "cover.webp", folders / "covers" / "sub" / "Other.webp")
        caplog.set_level(logging.INFO, logger="box3d")
        seen   = []
        report = pipeline(folders, registry).run(lambda done, total, result: seen.append((done, total, result.status)))
        assert report.succeeded == 2 and not report.errors
        assert seen == [(1, 2, "ok"), (2, 2, "ok")]
        assert "1 cover(s) without a screenshot" in caplog.text
        with_shot, without = (load(folders / "out" / f) for f in ("Game.png", "sub/Other.png"))
        assert with_shot.size == without.size == SIZE
        assert px(with_shot, 700, 300)[:3] == BLUE[:3] and px(without, 700, 60)[3] == 0

    def test_test_and_preview_are_the_same_picture_and_write_nothing(self, folders, registry):
        mix = pipeline(folders, registry, names=["snes"])
        name, data = mix.render_test("game")
        size, preview = mix.render_preview()
        assert name == "Game.webp" and data[:4] == b"\x89PNG" and size == SIZE
        (folders / "t.png").write_bytes(data)
        assert pixels(load(folders / "t.png")).tobytes() == preview
        assert not (folders / "out").exists()

    def test_a_smaller_size(self, folders, registry):
        """The mix is smaller; the pieces are not smaller inside it."""
        full  = pipeline(folders, registry, names=["snes"])
        small = pipeline(folders, registry, names=["snes"], piece={"output_size": 25}, output_size=50)
        assert small.run().succeeded == 1
        with load(folders / "out" / "Game.png") as out, full._render_one("game")[1] as big:
            assert out.size == (720, 540)
            big.resize(720, 540, filter="lanczos")
            assert abs(pixels(out).astype(int) - pixels(big)).max() <= 1

    def test_the_proportion_comes_from_the_profiles(self, folders, registry, monkeypatch):
        """Without the height of one of the two, each piece fills its area."""
        import engine.mix
        seen = []
        monkeypatch.setattr(engine.mix, "compose_mix",
                            lambda **kwargs: seen.append(kwargs["media_scale"]) or solid((10, 10), RED))
        pipeline(folders, registry, ("dvd", "mini-disc")).render_preview()
        pipeline(folders, registry, ("mini-disc", "dvd")).render_preview()
        pipeline(folders, registry, ["dvd"]).render_preview()
        mix = pipeline(folders, registry, ("dvd", "mini-disc"))
        own = mix.pieces[0].profile
        mix.pieces[0].profile = replace(own, geometry=replace(own.geometry, real_height=None))
        mix.render_preview()
        assert seen == [80 / 190, 80 / 190, None, None]

    def test_the_pieces_have_no_ground_effects(self, folders, registry):
        """They have a shadow of the mix; two shadows and a cut reflection look bad."""
        plain   = pipeline(folders, registry, names=["snes"]).render_preview()
        effects = pipeline(folders, registry, names=["snes"], piece={"shadow": True, "reflection": True})
        assert effects.render_preview() == plain

    def test_a_piece_uses_its_options(self, folders, registry):
        plain = pipeline(folders, registry, names=["snes-cart"]).render_preview()
        red   = pipeline(folders, registry, names=["snes-cart"], piece={"plastic_color": "#c02020"})
        assert red.render_preview() != plain

    def test_a_screenshot_in_the_subfolder_of_the_cover(self, tmp_path, registry, caplog):
        for kind, asset in (("covers", "cover.webp"), ("screens", "screenshot.png")):
            (tmp_path / kind / "USA").mkdir(parents=True)
            shutil.copy(ASSETS / asset, tmp_path / kind / "USA" / f"game{Path(asset).suffix}")
        box = RenderPipeline(registry.get("dvd"), tmp_path / "covers", tmp_path / "out", RenderOptions())
        mix = MixPipeline([box], tmp_path / "covers", tmp_path / "out", MixOptions(), screenshots_dir=tmp_path / "screens")
        with caplog.at_level(logging.WARNING):
            size, data = mix.render_preview()
        assert "without a screenshot" not in caplog.text
        x, y = 1300, 100   # inside the screenshot; empty in a mix without one
        assert data[(y * size[0] + x) * 4 + 3] == 255

    def test_skip_existing_and_dry_run(self, folders, registry):
        assert pipeline(folders, registry, dry_run=True).run().dry == 1
        assert not list((folders / "out").rglob("*.png"))
        (folders / "out" / "Game.png").write_bytes(b"done")
        assert pipeline(folders, registry, skip_existing=True).run().skipped == 1

    @pytest.mark.parametrize("folder, file", [("screens", "GAME.png"), ("marquees", "game.webp")])
    def test_a_bad_picture_is_an_error_with_its_name(self, folders, registry, folder, file):
        (folders / folder / file).write_bytes(b"not an image")
        report = pipeline(folders, registry, names=["snes"]).run()
        assert report.failed == 1 and file in report.errors[0] and "not a supported image" in report.errors[0]

    @pytest.mark.parametrize("names", [(), ("snes", "cd"), ("snes-cart", "cd-disc")])
    def test_wrong_pieces(self, folders, registry, names):
        report = pipeline(folders, registry, names=names).run()
        assert not report.total and "needs a box" in report.errors[0]

    @pytest.mark.parametrize("folder, file", [
        ("screens", "GAME.png"), ("marquees", "game.webp"), ("covers", "Game.webp")])
    def test_skip_existing_sees_a_new_file(self, folders, registry, folder, file):
        def run():
            return pipeline(folders, registry, skip_existing=True).run()
        assert run().succeeded == 1 and run().skipped == 1
        os.utime(folders / folder / file, ((folders / "out" / "Game.png").stat().st_mtime + 5,) * 2)
        assert run().succeeded == 1

    def test_the_output_is_never_in_the_covers(self, folders, registry):
        report = pipeline(folders, registry, out="covers/new").run()
        assert not report.total and len(report.errors) == 1 and "outside the covers" in report.errors[0]

    def test_a_missing_folder_is_only_a_warning(self, folders, registry, caplog):
        report = pipeline(folders, registry, names=["snes"], screens="nowhere").run()
        assert report.succeeded == 1 and "screenshots was not found" in caplog.text

    def test_many_errors_stop_the_batch(self, folders, registry):
        for n in range(6):
            (folders / "covers" / f"bad{n}.webp").write_bytes(b"not an image")
        assert pipeline(folders, registry, names=["snes"]).run().breaker_tripped


class TestMixCommand:

    def run(self, folders, registry, *args):
        return cmd_mix(build_parser().parse_args([
            "mix", "-i", str(folders / "covers"), "-o", str(folders / "out"),
            "--marquees-dir", str(folders / "marquees"), "--screenshots-dir", str(folders / "screens"), *args]), registry)

    def test_makes_the_picture(self, folders, registry):
        assert self.run(folders, registry, "--box", "dvd", "--cartridge", "snes-cart", "--box-color", "c02020") == 0
        assert load(folders / "out" / "Game.webp").size == SIZE

    def test_size(self, folders, registry):
        assert self.run(folders, registry, "--box", "dvd", "--size", "25") == 0
        assert load(folders / "out" / "Game.webp").size == (360, 270)

    def test_leaves_pieces_out(self, folders, registry):
        full = self.test(folders, registry)
        for option in ("--no-marquee", "--no-screenshot", "--no-shadow", "--no-frame", "--no-logos", "--box-rgb=1,1,2"):
            assert self.test(folders, registry, option) != full, option

    def test(self, folders, registry, *args):
        assert self.run(folders, registry, "--box", "snes", "--test", "-f", "png", *args) == 0
        return (folders / "out" / "box3d-test.png").read_bytes()

    test.__test__ = False

    @pytest.mark.parametrize("args, text", [
        ([],                                      "--box, --cartridge or --disc"),
        (["--box", "snes-cart"],                  "Use --cartridge"),
        (["--disc", "nothing"],                   "'nothing' not found"),
        (["--box", "snes", "--disc-color", "ff0000"], "--disc-color needs --disc"),
        (["--box", "snes", "--box-color", "red"], "is not a color"),
        (["--box", "snes", "--box-color", "c02020"], "Use --box-rgb"),
        (["--box", "dvd", "--box-rgb", "1,1,2"],  "Use --box-color"),
        (["--box", "snes", "--box-rgb", "red"],   "is not a color"),
        (["--disc", "cd-disc", "--box-rgb", "1,1,2"], "--box-rgb needs --box"),
        (["--box", "snes", "--darken", "300"],    "out of bounds"),
    ])
    def test_wrong_options(self, folders, registry, caplog, args, text):
        assert self.run(folders, registry, *args) == 1
        assert text in caplog.text and not (folders / "out").exists()

    def test_a_cartridge_or_a_disc(self, folders, registry, capsys):
        with pytest.raises(SystemExit):
            self.run(folders, registry, "--cartridge", "snes-cart", "--disc", "cd-disc")
        assert "not allowed with" in capsys.readouterr().err
