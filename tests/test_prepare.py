"""
tests/test_prepare.py — Smaller images of the user: WebP and the same crop for all
====================================================================================
These functions replace files of the user, so most tests look at what must not change.
"""

from __future__ import annotations

import logging
import os
import sys
from pathlib import Path
from threading import Event

import pytest
from wand.image import Image

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

import core.pipeline as pipeline                                         # noqa: E402
from cli.main import build_parser, cmd_prepare                           # noqa: E402
from core.models import Crop, PrepareOptions, RenderOptions              # noqa: E402
from core.pipeline import RenderPipeline, plan_prepare, prepare_images   # noqa: E402
from core.registry import ProfileRegistry                                # noqa: E402
from tests.helpers import solid                                          # noqa: E402

ASSETS = ROOT / "tests" / "assets"


def picture(fmt: str, size: tuple[int, int] = (200, 280)) -> bytes:
    """A picture with a green border of 10 %, in the format *fmt*."""
    with Image(filename=str(ASSETS / "cover.webp")) as art, solid(size, (0, 255, 0, 255)) as img:
        w, h = size
        art.resize(w - 2 * (w // 10), h - 2 * (h // 10))
        img.composite(art, left=w // 10, top=h // 10)
        img.depth = 8
        return img.make_blob(fmt)


@pytest.fixture
def covers(tmp_path):
    folder = tmp_path / "inputs" / "covers"
    for name, fmt in (("snes/a.png", "png"), ("snes/usa/b.PNG", "png"), ("snes/c.webp", "webp"),
                      ("snes/d.jpg", "jpeg"), ("nes/a.png", "png"), ("loose.png", "png")):
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_bytes(picture(fmt))
    return folder


def contents(folder: Path) -> dict[str, bytes]:
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob("*") if p.is_file()}


def size_of(path: Path) -> tuple[str, tuple[int, int]]:
    with Image(filename=str(path)) as img:
        return img.format, img.size


CONVERT = PrepareOptions()
CROP    = Crop(10, 10, 10, 10)


class TestCrop:

    def test_box(self):
        assert Crop(10, 5, 20, 0).box(200, 400) == (20, 20, 160, 400)
        assert Crop().box(3, 3) == (0, 0, 3, 3) and not Crop() and Crop(top=1)
        x0, y0, x1, y1 = Crop(45, 45, 45, 45).box(1, 1)
        assert x1 > x0 and y1 > y0

    @pytest.mark.parametrize("sides", [(-1, 0, 0, 0), (50, 0, 41, 0), (0, 91, 0, 0), (float("nan"), 0, 0, 0)])
    def test_limits(self, sides):
        with pytest.raises(ValueError):
            Crop(*sides)


class TestPlan:

    def test_only_the_subfolder(self, covers):
        (covers / "SNES").mkdir(exist_ok=True)   # the same folder on Windows
        (covers / "SNES" / "z.png").write_bytes(picture("png"))
        found = plan_prepare(covers, "snes")
        assert {p.name for p in found.files} == {"a.png", "b.PNG", "c.webp", "d.jpg", "z.png"}
        assert {p.name for p in found.chosen(CONVERT)} == {"a.png", "b.PNG", "d.jpg", "z.png"}
        assert len(found.chosen(PrepareOptions(crop=CROP))) == 5
        assert found.chosen(PrepareOptions(convert=False)) == []
        assert len(plan_prepare(covers).files) == 7

    def test_wrong_folders(self, covers):
        for folder, name in ((covers, "gb"), (covers, ".."), (covers / "x", "")):
            with pytest.raises(ValueError):
                plan_prepare(folder, name)

    def test_two_files_with_one_name_stay(self, covers):
        (covers / "snes" / "A.webp").write_bytes(picture("webp"))
        found = plan_prepare(covers, "snes")
        assert {p.name for p in found.twins} == {"a.png", "A.webp"}
        assert not {p.name for p in found.files} & {"a.png", "A.webp"}

    def test_behind_a_link(self, covers, tmp_path):
        """A file, a folder in the folder, and the folder itself."""
        other = tmp_path / "frontend"
        other.mkdir()
        (other / "x.png").write_bytes(picture("png"))
        (covers / "gb").symlink_to(other)
        (covers / "one.png").symlink_to(other / "x.png")
        (tmp_path / "all").symlink_to(covers)
        found = plan_prepare(covers)
        assert {p.relative_to(covers).as_posix() for p in found.linked} == {"gb/x.png", "one.png"}
        assert not plan_prepare(tmp_path / "all").files
        before = contents(other)
        prepare_images(found, PrepareOptions(crop=CROP))
        assert contents(other) == before and (covers / "one.png").is_symlink()

    def test_a_link_above_the_folder_does_not_count(self, covers, tmp_path):
        """On some systems, /home is a link."""
        (tmp_path / "home").symlink_to(tmp_path / "inputs")
        assert len(plan_prepare(tmp_path / "home" / "covers").files) == 6


class TestPrepare:

    def test_convert(self, covers):
        before, times = contents(covers), {p.stem: p.stat().st_mtime_ns for p in (covers / "snes").rglob("*.*")}
        steps  = []
        report = prepare_images(plan_prepare(covers, "snes"), CONVERT, on_progress=lambda *s: steps.append(s))
        after  = contents(covers)
        assert set(after) == {"snes/a.webp", "snes/usa/b.webp", "snes/c.webp", "snes/d.webp", "nes/a.png", "loose.png"}
        assert (report.changed, report.kept, report.problems, report.stopped) == (3, 0, [], False)
        assert report.before == sum(len(before[n]) for n in ("snes/a.png", "snes/usa/b.PNG", "snes/d.jpg"))
        assert report.after  == sum(len(after[n]) for n in ("snes/a.webp", "snes/usa/b.webp", "snes/d.webp")) < report.before
        for name in ("snes/c.webp", "nes/a.png", "loose.png"):
            assert after[name] == before[name]
        assert size_of(covers / "snes/a.webp") == ("WEBP", (200, 280))
        # The pictures are the same, so --skip-existing must not make the boxes again.
        assert {p.stem: p.stat().st_mtime_ns for p in (covers / "snes").rglob("*.*")} == times
        assert steps[-1] == (3, 3)

    def test_transparent_parts_stay(self, covers):
        with solid((90, 60), (255, 0, 0, 255)) as img:
            with solid((30, 60), (0, 0, 0, 0)) as hole:
                img.composite(hole, operator="copy")
            img.depth = 8
            (covers / "logo.png").write_bytes(img.make_blob("png32") + bytes(5000))   # so that WebP is smaller
        prepare_images(plan_prepare(covers), CONVERT)
        with Image(filename=str(covers / "logo.webp")) as img:
            assert img[5, 30].alpha == 0 and img[60, 30].alpha == 1

    def test_crop_and_convert(self, covers):
        (covers / "snes" / "large.png").write_bytes(picture("png", (400, 560)))
        report = prepare_images(plan_prepare(covers, "snes"), PrepareOptions(crop=CROP))
        assert report.changed == 5 and not report.problems
        assert size_of(covers / "snes/a.webp") == size_of(covers / "snes/c.webp") == ("WEBP", (160, 224))
        assert size_of(covers / "snes/large.webp") == ("WEBP", (320, 448))
        with Image(filename=str(covers / "snes/a.webp")) as img, Image(filename=str(ASSETS / "cover.webp")) as art:
            art.resize(160, 224)
            assert img.compare(art, "root_mean_square")[1] < .06   # no border

    def test_crop_only_keeps_the_formats(self, covers):
        names = set(contents(covers))
        for fmt in ("bmp", "tiff"):
            (covers / "snes" / f"{fmt}.{fmt}").write_bytes(picture(fmt))
        prepare_images(plan_prepare(covers, "snes"), PrepareOptions(convert=False, crop=CROP))
        assert set(contents(covers)) == names | {"snes/bmp.bmp", "snes/tiff.tiff"}
        for name, fmt in (("a.png", "PNG"), ("c.webp", "WEBP"), ("d.jpg", "JPEG"), ("tiff.tiff", "TIFF")):
            assert size_of(covers / "snes" / name) == (fmt, (160, 224))
        assert (covers / "snes" / "bmp.bmp").read_bytes()[:2] == b"BM"

    def test_a_file_that_would_grow_stays(self, covers, monkeypatch):
        before, encode = contents(covers), pipeline._encode
        monkeypatch.setattr(pipeline, "_encode", lambda img, fmt: encode(img, fmt) + bytes(10 ** 6))
        report = prepare_images(plan_prepare(covers), CONVERT)
        assert (report.changed, report.kept, report.problems) == (0, 5, []) and contents(covers) == before

    def test_bad_files_stay(self, covers):
        good = covers.joinpath("nes/a.png").read_bytes()
        bad  = {"empty.png": b"", "text.png": b"hello", "cut.png": good[:len(good) // 2]}
        for name, data in bad.items():
            (covers / "nes" / name).write_bytes(data)
        report = prepare_images(plan_prepare(covers, "nes"), PrepareOptions(crop=CROP))
        assert report.changed == 1 and len(report.problems) == 3
        assert contents(covers / "nes") == {**bad, "a.webp": (covers / "nes/a.webp").read_bytes()}

    @pytest.mark.parametrize("problem", ["disk full", "other contents", "in use", "changed", "new file"])
    def test_the_old_file_stays_after_a_problem(self, covers, monkeypatch, problem):
        found, before = plan_prepare(covers, "nes"), contents(covers)
        path, encode  = covers / "nes" / "a.png", pipeline._encode
        if problem == "disk full":
            monkeypatch.setattr(os, "fsync", lambda _fd: (_ for _ in ()).throw(OSError(28, "No space left")))
        elif problem == "other contents":
            read = Path.read_bytes
            monkeypatch.setattr(Path, "read_bytes", lambda p: read(p)[:-9] if p.suffix == ".tmp" else read(p))
        elif problem == "in use":
            unlink = Path.unlink
            monkeypatch.setattr(Path, "unlink", lambda p, **more: (_ for _ in ()).throw(PermissionError(13, "in use"))
                                if p == path else unlink(p, **more))
        else:
            def late(img, fmt):
                other = path if problem == "changed" else path.with_suffix(".webp")
                other.write_bytes(b"new")
                os.utime(other, (5, 5))
                return encode(img, fmt)
            monkeypatch.setattr(pipeline, "_encode", late)
            before["nes/a.png" if problem == "changed" else "nes/a.webp"] = b"new"
        report = prepare_images(found, CONVERT)
        assert report.changed == 0 and len(report.problems) == 1
        assert contents(covers) == before

    def test_stop(self, covers):
        stop, before = Event(), contents(covers)
        report = prepare_images(plan_prepare(covers), CONVERT, 1, lambda *_: stop.set(), stop)
        assert report.stopped and 1 <= report.changed < 5
        assert len(contents(covers)) == len(before) and not list(covers.rglob("*.tmp"))
        stop.set()
        assert prepare_images(plan_prepare(covers), CONVERT, stop_event=stop).changed == 0

    def test_the_box_is_not_made_again_after_a_conversion(self, covers, tmp_path):
        profile = ProfileRegistry(ROOT / "profiles").load().get("gb-cart")

        def run() -> tuple[int, int]:
            done = RenderPipeline(profile, covers, tmp_path / "out", RenderOptions(skip_existing=True),
                                  subfolder="nes").run()
            return done.succeeded, done.skipped
        assert run() == (1, 0)
        prepare_images(plan_prepare(covers, "nes"), CONVERT)
        assert run() == (0, 1)
        prepare_images(plan_prepare(covers, "nes"), PrepareOptions(crop=CROP))
        os.utime(covers / "nes" / "a.webp")
        assert run() == (1, 0)


class TestCommand:

    @staticmethod
    def run(covers: Path, *args: str) -> int:
        return cmd_prepare(build_parser().parse_args(
            ["prepare", "--inputs", str(covers.parent), "--folder", "covers", *args]))

    def test_nothing_changes_without_yes(self, covers, capsys):
        before = contents(covers)
        assert self.run(covers, "--subfolder", "snes", "--crop", "1,2,3,4") == 0
        assert "To change: 4" in (out := capsys.readouterr().out) and "add --yes" in out
        assert contents(covers) == before

    def test_yes(self, covers, capsys):
        assert self.run(covers, "--subfolder", "SNES", "--yes") == 0
        assert "Ready: 3 file(s)" in capsys.readouterr().out
        assert self.run(covers, "--subfolder", "snes", "--yes") == 0
        assert "nothing to do" in capsys.readouterr().out
        (covers / "nes" / "bad.png").write_bytes(b"x")
        assert self.run(covers, "--subfolder", "nes", "--yes") == 1

    def test_wrong_options(self, covers, caplog):
        with caplog.at_level(logging.ERROR, "box3d"):
            assert self.run(covers, "--no-convert") == 1
            assert self.run(covers, "--subfolder", "gb") == 1
        assert "needs --crop" in caplog.text and "No subfolder 'gb'" in caplog.text
        for crop in ("1,2,3", "a,b,c,d", "60,0,60,0", "nan,0,0,0"):
            with pytest.raises(SystemExit):
                self.run(covers, "--crop", crop)
