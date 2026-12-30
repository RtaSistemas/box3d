"""
tests/test_subfolder.py — One subfolder: pictures of it only, and its archive
===============================================================================
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path
from threading import Event
from zipfile import ZipFile

import pytest

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

import core.pipeline as pipeline                                                          # noqa: E402
from cli.main import build_parser, cmd_archive, cmd_check, cmd_gamepad, cmd_mix, cmd_render   # noqa: E402
from core.models import RenderOptions                                                     # noqa: E402
from core.pipeline import (                                                               # noqa: E402
    RenderPipeline, find_subfolder, make_archive, plan_archive, scan_covers, subfolders,
)
from core.registry import ProfileRegistry                                                 # noqa: E402
from tests.helpers import solid                                                           # noqa: E402


@pytest.fixture(scope="module")
def registry():
    return ProfileRegistry(ROOT / "profiles").load()


@pytest.fixture
def data(tmp_path):
    """The data folder of a user with two systems and one cover outside them."""
    for i, name in enumerate(("covers/snes/a", "covers/snes/usa/b", "covers/famicom/a", "covers/loose",
                              "marquees/SNES/a", "marquees/famicom/a", "marquees/b")):
        path = tmp_path / "inputs" / f"{name}.png"
        path.parent.mkdir(parents=True, exist_ok=True)
        with solid((60, 80), (20 + 30 * i, 90, 120, 255)) as img:
            img.save(filename=str(path))
    (tmp_path / "inputs" / "setups.csv").write_text("system,game,start\nSNES,,Pause\n")
    for name in ("3dboxes/snes/a.webp", "3dboxes/famicom/a.webp", "3dboxes/loose.webp", "mixes/snes/a.webp"):
        path = tmp_path / "output" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(name.encode())
    return tmp_path


def files(folder: Path) -> set[str]:
    return {p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file()}


def plan(data: Path, name: str = "snes", **more: Path):
    inputs  = {n: data / "inputs" / n for n in ("covers", "marquees", "labels")} | more
    return plan_archive(name, inputs, {n: data / "output" / n for n in ("3dboxes", "mixes")},
                        data / "output" / "archives")


SNES = {"inputs/covers/snes/a.png", "inputs/covers/snes/usa/b.png", "inputs/marquees/SNES/a.png",
        "output/3dboxes/snes/a.webp", "output/mixes/snes/a.webp"}


class TestOneSubfolder:

    def test_names(self, data):
        covers = data / "inputs" / "covers"
        assert subfolders(scan_covers(covers, None)[0]) == ["famicom", "snes"]
        assert find_subfolder(covers, "SNES") == "snes"
        for name in ("..", "snes/usa", "nes", "loose", "."):
            with pytest.raises(ValueError, match="Available: famicom, snes"):
                find_subfolder(covers, name)

    def test_scan(self, data):
        found, = scan_covers(data / "inputs" / "covers", data / "inputs" / "marquees", subfolder="snes")
        assert {c.as_posix(): m and m.relative_to(data / "inputs/marquees").as_posix() for c, m in found.items()} == {
            "snes/a.png": "SNES/a.png", "snes/usa/b.png": "b.png"}   # one from the main folder

    def test_only_its_covers(self, data, registry):
        """The pictures go to the same place as in a batch with all covers."""
        def batch(**more):
            return RenderPipeline(registry.get("nes-cart"), data / "inputs/covers", data / "new",
                                  RenderOptions(output_size=25), subfolder="snes", **more)
        report = batch().run()
        assert (report.total, report.succeeded) == (2, 2) and files(data / "new") == {"snes/a.webp", "snes/usa/b.webp"}
        assert batch().render_test()[0] == "a.png"
        with pytest.raises(ValueError, match="No cover matches 'loose'"):
            batch().render_test("loose")

    def test_output_folder_of_the_user(self, data, registry):
        """Only the subfolder counts: the other one is a link to the marquees."""
        out = data / "new"
        out.mkdir()
        (out / "famicom").symlink_to(data / "inputs" / "marquees" / "famicom")
        for name, found in (("snes", []), ("famicom", ["marquees"]), ("", ["marquees"])):
            batch = RenderPipeline(registry.get("nes-cart"), data / "inputs/covers", out, RenderOptions(), subfolder=name)
            assert batch.replaces({"marquees": data / "inputs" / "marquees"}) == found

    @pytest.mark.parametrize("command", ["render", "mix", "gamepad"])
    def test_commands(self, data, registry, command):
        covers = ["--input", str(data / "inputs/covers"), "--output", str(data / "new"), "--size", "25",
                  "--marquees-dir", str(data / "inputs/marquees")]
        own, run = {"render":  (["-p", "nes-cart"], cmd_render), "mix": (["--cartridge", "nes-cart"], cmd_mix),
                    "gamepad": (["-p", "xbox360", "--setups", str(data / "inputs/setups.csv")], cmd_gamepad)}[command]
        parse = lambda name: build_parser().parse_args([command, *own, *covers, "--subfolder", name])
        assert run(parse("nes"), registry) == 1 and not (data / "new").exists()
        assert run(parse("Famicom"), registry) == 0 and files(data / "new") == {"famicom/a.webp"}

    def test_check(self, data, registry, capsys):
        args = ["check", "-p", "nes-cart", "--input", str(data / "inputs/covers"), "--subfolder"]
        cmd_check(build_parser().parse_args([*args, "snes"]), registry)
        text = capsys.readouterr().out
        assert "snes/a.png" in text and "famicom" not in text and "loose" not in text
        assert cmd_check(build_parser().parse_args([*args, "nes"]), registry) == 1


class TestArchive:

    def test_all_of_it_and_nothing_more(self, data):
        before  = {name: (data / name).read_bytes() for name in files(data)}
        found   = plan(data)
        assert {f.name for f in found.files} == SNES and files(data) == set(before)   # the plan writes nothing
        assert found.group("inputs")[:2] == (["covers", "marquees"], 3)
        assert found.group("output")[:2] == (["3dboxes", "mixes"], 2)
        steps  = []
        report = make_archive(found, on_progress=lambda *step: steps.append(step))
        assert report.path == data / "output/archives/snes.zip" and (report.deleted, report.problems) == (5, [])
        assert files(data) == set(before) - SNES | {"output/archives/snes.zip"}
        assert steps[-1] == (10, 10)
        for folder in ("inputs/covers/snes", "inputs/marquees/SNES", "output/3dboxes/snes"):
            assert not (data / folder).exists()
        with ZipFile(report.path) as archive:   # extracted in the data folder, all is back in its place
            assert {name: archive.read(name) for name in archive.namelist()} == {name: before[name] for name in SNES}

    def test_the_older_archive_stays(self, data):
        for number in range(1, 4):
            path = data / "inputs/covers/snes/new.png"
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(b"x")
            make_archive(plan(data))
            assert len(files(data / "output/archives")) == number
        with ZipFile(data / "output/archives/snes.zip") as archive:
            assert "inputs/covers/snes/new.png" in archive.namelist() and len(archive.namelist()) == 6

    @pytest.mark.parametrize("link", ["inputs/covers/snes", "inputs/covers/snes/usa", "inputs/covers",
                                      "inputs/covers/snes/a.png", "output/3dboxes/snes"])
    def test_behind_a_link(self, data, link):
        """The pictures of a frontend are in the archive, and still in the frontend."""
        theirs = data / "frontend" / Path(link).name
        theirs.parent.mkdir()
        (data / link).rename(theirs)
        (data / link).symlink_to(theirs)
        before = files(data / "frontend")
        found  = plan(data)
        report = make_archive(found)
        with ZipFile(report.path) as archive:
            assert set(archive.namelist()) == SNES
        assert files(data / "frontend") == before and (data / link).is_symlink()
        kept = {f.name for f in found.files if f.linked}
        assert kept == {name for name in SNES if name.startswith(link)} and report.deleted == len(SNES - kept)
        assert found.kept

    def test_a_link_above_the_data_folder_does_not_count(self, data, tmp_path_factory):
        """On Bazzite, /home is a link."""
        home = tmp_path_factory.mktemp("x") / "home"
        home.symlink_to(data)
        assert not plan(home).kept and make_archive(plan(home)).deleted == 5

    def test_folders_outside_the_data_folder(self, data, tmp_path_factory, capsys, monkeypatch):
        """The question names each folder that loses files; not one behind a link, and none for the usual paths."""
        assert plan(data).outside(data) == []
        other = tmp_path_factory.mktemp("theirs")
        for name in ("labels/snes/usa", "linked/snes"):
            (other / name).mkdir(parents=True)
            (other / name / "a.png").write_bytes(b"x")
        (data / "link").symlink_to(other / "linked")
        found = plan(data, labels=other / "labels", spines=data / "link")
        assert found.outside(data) == [(other / "labels/snes").as_posix()] and len(found.kept) == 1
        import cli.main
        monkeypatch.setattr(cli.main, "_DATA", other)
        cmd_archive(build_parser().parse_args(["archive", "--subfolder", "snes", "--inputs", str(data / "inputs"),
                                               "--outputs", str(data / "output")]))
        assert f"deleted too: {data / 'inputs/covers/snes'}" in capsys.readouterr().out

    def test_the_same_folder_twice(self, data):
        (data / "other").symlink_to(data / "inputs" / "marquees")
        found = plan(data, labels=data / "other", spines=data / "inputs" / "marquees")
        assert {f.name for f in found.files} == SNES

    def test_a_folder_that_box3d_uses(self, data):
        with pytest.raises(ValueError, match="uses a folder inside"):
            plan(data, labels=data / "inputs/covers/snes/usa")
        with pytest.raises(ValueError, match="uses a folder inside"):
            plan_archive("snes", {"covers": data / "inputs/covers"}, {}, data / "inputs/covers/snes/zip")

    @pytest.mark.skipif(sys.platform != "linux", reason="needs a disk that knows upper and lower case")
    def test_two_names_that_differ_only_in_case(self, data):
        (data / "inputs/covers/SNES").mkdir()
        with pytest.raises(ValueError, match="SNES and snes"):
            plan(data)

    @pytest.mark.parametrize("problem", ["write", "different", "gone", "cancel", "cancel late"])
    def test_nothing_is_deleted_when_it_fails(self, data, monkeypatch, problem):
        found, before, stop = plan(data), files(data), Event()
        if problem == "write":
            monkeypatch.setattr(ZipFile, "write", lambda *_: (_ for _ in ()).throw(OSError(28, "No space left")))
        elif problem == "different":
            monkeypatch.setattr(pipeline, "_same_contents", lambda *_: False)
        elif problem == "gone":
            before.discard("inputs/covers/snes/a.png")
            (data / "inputs/covers/snes/a.png").unlink()
        if problem.startswith("cancel"):
            late = 10 if problem == "cancel late" else 1
            assert make_archive(found, lambda done, _: done == late and stop.set(), stop) is None
        else:
            with pytest.raises((OSError, ValueError)):
                make_archive(found)
        assert files(data) == before

    def test_a_changed_file_is_not_the_same(self, data):
        with (data / "output/3dboxes/snes/a.webp").open("rb") as a, (data / "output/mixes/snes/a.webp").open("rb") as b:
            assert not pipeline._same_contents(a, b)

    def test_new_and_locked_files_stay(self, data, monkeypatch):
        found, unlink = plan(data), Path.unlink
        (data / "inputs/covers/snes/later.png").write_bytes(b"x")

        def locked(path, **options):
            if path.name == "b.png":
                raise PermissionError(13, "in use")
            unlink(path, **options)
        monkeypatch.setattr(Path, "unlink", locked)
        report = make_archive(found)
        assert report.deleted == 4 and len(report.problems) == 1 and "in use" in report.problems[0]
        assert files(data / "inputs/covers/snes") == {"later.png", "usa/b.png"}

    def test_command(self, data, capsys, caplog):
        args = ["archive", "--inputs", str(data / "inputs"), "--outputs", str(data / "output"), "--subfolder"]
        before = files(data)
        assert cmd_archive(build_parser().parse_args([*args, "snes"])) == 0
        assert files(data) == before and "add --yes" in capsys.readouterr().out
        with caplog.at_level(logging.ERROR, "box3d"):
            assert cmd_archive(build_parser().parse_args([*args, "nes", "--yes"])) == 1
        assert "Available: famicom, snes" in caplog.text
        assert cmd_archive(build_parser().parse_args([*args, "snes", "--yes"])) == 0
        assert "Deleted: 5 file(s)" in capsys.readouterr().out
        assert files(data) == before - SNES | {"output/archives/snes.zip"}
