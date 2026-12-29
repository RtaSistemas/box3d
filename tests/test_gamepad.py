"""
tests/test_gamepad.py — One picture with what each button does
================================================================
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

from cli.main import build_parser, cmd_gamepad, cmd_profiles_list            # noqa: E402
from core.models import BUTTONS, GamepadOptions, MixOptions, RenderOptions   # noqa: E402
from core.pipeline import (                                                  # noqa: E402
    GamepadPipeline, MixPipeline, RenderPipeline, copy_setups, read_hotkeys, read_setups, save_hotkeys, save_setup,
)
from core.registry import ProfileRegistry                                    # noqa: E402
from core.setups import Hotkey, Setups, hotkeys_text, parse_hotkeys                                       # noqa: E402
from engine.gamepad import SIZE, Callout, Mark, compose_gamepad, Hotkey as Combination                    # noqa: E402
from tests.helpers import load, pixels, px, solid                            # noqa: E402

ASSETS = ROOT / "tests" / "assets"
RED, GREEN, BLUE = (255, 0, 0, 255), (0, 255, 0, 255), (0, 0, 255, 255)
TABLE = "system,game,button_bottom,dpad,start\nSNES,,Jump,Move,Pause\nSNES,Own,Fire,,\nNES,,Run,,\n"


@pytest.fixture(scope="module")
def registry():
    return ProfileRegistry(ROOT / "profiles").load()


def differs(a, b):
    """True for each pixel that is not the same in two pictures."""
    return (abs(pixels(a).astype(int) - pixels(b)) > 3).any(axis=2)


class TestSetups:

    def test_a_game_has_its_own_line_or_the_one_of_the_system(self):
        setups = Setups(TABLE)
        assert setups.systems == ["NES", "SNES"]
        assert setups.actions("snes ", "OWN") == {"button_bottom": "Fire"}     # all of it, not a mixture
        assert setups.actions("SNES", "other") == {"dpad": "Move", "button_bottom": "Jump", "start": "Pause"}
        assert setups.own("SNES", "other") is None and setups.actions("Saturn", "x") == {}

    @pytest.mark.parametrize("delimiter", [",", ";", "\t"])
    def test_the_file_of_a_spreadsheet_program_stays_the_same(self, delimiter):
        text   = "\ufeffGame;System;Notes;Button bottom\r\nA;SNES;my note;Jump, then \"fire\"\r\n".replace(";", delimiter)
        text   = text.replace('Jump, then "fire"', '"Jump, then ""fire"""')
        setups = Setups(text)
        assert setups.own("snes", "a") == {"button_bottom": 'Jump, then "fire"'}
        setups.put("SNES", "B", {"dpad": "Move"})
        written = setups.text()
        assert written.startswith(delimiter.join(("game", "system", "notes", "button_bottom")))
        again = Setups(written)
        assert again == setups and "my note" in written
        assert again.own("SNES", "A") == {"button_bottom": 'Jump, then "fire"'}

    def test_empty_actions_remove_the_line(self):
        setups = Setups(TABLE)
        setups.put("SNES", "Own", dict.fromkeys(BUTTONS, ""))
        assert setups.own("SNES", "Own") is None and "Own" not in setups.text()
        assert Setups("").text() == ",".join(("system", "game", *BUTTONS)) + "\r\n"

    @pytest.mark.parametrize("text", ["a,b\n1,2\n", "<html></html>", "\x00\x01"])
    def test_another_file_is_refused(self, text):
        with pytest.raises(ValueError):
            Setups(text)

    def test_files(self, tmp_path):
        path = tmp_path / "new" / "setups.csv"
        assert read_setups(path) == Setups()
        save_setup(path, "SNES", "Ação", {"dpad": "Mover à direita"})
        assert path.read_bytes().startswith(b"\xef\xbb\xbf") and list(path.parent.iterdir()) == [path]
        # The file can be changed by another program between two changes of ours.
        path.write_text(path.read_text("utf-8-sig") + "NES,,Up\n", "cp1252")
        setups = save_setup(path, "SNES", "", {"dpad": "Move"})
        assert setups.systems == ["NES", "SNES"]
        assert read_setups(path) == setups and setups.own("snes", "AÇÃO") == {"dpad": "Mover à direita"}

    def test_copy(self, tmp_path):
        """All setups, the changes and the hotkeys go to the new file; hotkeys that are there stay."""
        old, new, other = (tmp_path / name / "all.csv" for name in ("old", "new", "other"))
        old.parent.mkdir()
        old.write_text("system,game,dpad,notes\nSNES,,Move,mine\nNES,x,Up,\n")
        before, mine, theirs = old.read_bytes(), [Hotkey(("select",), "Menu")], [Hotkey(("start",), "Exit")]
        assert copy_setups(old, new, {("SNES", "a"): {"dpad": "Walk"}}, mine)
        setups = read_setups(new)
        assert setups.own("SNES", "a") == {"dpad": "Walk"} and setups.systems == ["NES", "SNES"] and "mine" in setups.text()
        assert read_hotkeys(new) == mine and old.read_bytes() == before
        save_hotkeys(other, theirs)
        assert not copy_setups(old, other, {}, mine) and read_hotkeys(other) == theirs
        assert copy_setups(new, new.with_name("two.csv"), {}, mine)
        with pytest.raises(ValueError, match="hotkeys"):
            copy_setups(old, new.with_name("Hotkeys.csv"), {}, mine)

    def test_a_wrong_file_is_never_replaced(self, tmp_path):
        path = tmp_path / "list.csv"
        path.write_text("name,price\nx,1\n")
        with pytest.raises(ValueError, match="list.csv"):
            save_setup(path, "SNES", "", {"dpad": "Move"})
        assert path.read_text() == "name,price\nx,1\n"


class TestHotkeys:

    def test_the_file(self, tmp_path):
        setups = tmp_path / "in" / "setups.csv"
        assert read_hotkeys(setups) == []
        hotkeys = [Hotkey(("select", "r1"), "Save, então"), Hotkey(("l3",), "Menu")]
        save_hotkeys(setups, hotkeys)
        assert read_hotkeys(setups) == hotkeys and [p.name for p in setups.parent.iterdir()] == ["hotkeys.csv"]
        assert parse_hotkeys("Buttons;Action\n Select + Button left ; Fast  forward\nl1;\n;\n") == [
            Hotkey(("select", "button_left"), "Fast forward")]
        assert parse_hotkeys(hotkeys_text([])) == []

    @pytest.mark.parametrize("text, reason", [
        ("name,price\n", "first line"),
        ("buttons,action\nselect+turbo,x\n", "'turbo' is not a button"),
        ("buttons,action\ndpad,x\n", "'dpad' is not a button"),
        ("buttons,action\nl1+r1+start,x\n", "more than two"),
        ("buttons,action\n" + "l1,x\n" * 5, "space for 4"),
    ])
    def test_a_wrong_file(self, tmp_path, text, reason):
        (tmp_path / "hotkeys.csv").write_text(text)
        with pytest.raises(ValueError, match="hotkeys.csv.*" + reason):
            read_hotkeys(tmp_path / "setups.csv")


class TestGamepadFolders:

    def test_the_included_gamepads(self, registry):
        assert set(registry.gamepads) == {"xbox360", "ps4", "8bitdo-pro3", "8bitdo-m30", "arcade-stick"} and not registry.skipped
        assert not set(registry.gamepads) & set(registry.names())
        for gamepad in registry.gamepads.values():
            assert set(BUTTONS) - set(gamepad.buttons) <= {"l4", "r4", "l3", "r3", "left_stick", "right_stick"}
            base, sides = load(gamepad.picture()), {-1: [], 1: []}
            for name, button in gamepad.buttons.items():
                light = load(gamepad.picture(name))
                assert light.size == base.size and 0 < (pixels(light)[..., 3] > 0).mean() < 0.1
                x, y = button.line[-1]
                sides[1 if x > 960 else -1].append(y)
            assert max(sides[1]) <= 780                                     # the hotkeys are below
            for rows in sides.values():
                rows.sort()
                assert min(b - a for a, b in zip(rows, rows[1:])) >= 50     # the height of a text
                assert 180 < rows[0] and rows[-1] < 980

    @pytest.mark.parametrize("change, text", [
        (lambda d: d.update(name="../x"), "Invalid profile name"),
        (lambda d: d["buttons"].update(turbo={"line": [[1, 1]]}), "unknown buttons: turbo"),
        (lambda d: d["buttons"]["dpad"].update(line=[]), "line must have points"),
        (lambda d: d["buttons"]["dpad"].update(line=[[5000, 1]]), "line must have points"),
        (lambda d: d["buttons"]["button_top"].update(color="red"), "is not a color"),
        (lambda d: d.pop("position"), "Schema error"),
        (lambda d: d.update(buttons=[]), "Schema error"),
        (lambda d: d["buttons"].update(l4={"line": [[900, 300]]}), "no l4.png"),
    ])
    def test_a_wrong_folder_is_reported_and_the_others_stay(self, tmp_path, change, text):
        shutil.copytree(ROOT / "profiles" / "gamepads", tmp_path / "gamepads")
        path = tmp_path / "gamepads" / "ps4" / "gamepad.json"
        data = json.loads(path.read_text())
        change(data)
        path.write_text(json.dumps(data))
        found = ProfileRegistry(tmp_path).load()
        assert set(found.gamepads) == {"xbox360", "8bitdo-pro3", "8bitdo-m30", "arcade-stick"} and text in found.skipped["ps4"]

    def test_profiles_list_shows_them(self, registry, capsys):
        cmd_profiles_list(registry)
        assert "Xbox 360" in capsys.readouterr().out.split("Gamepads:")[1]


class TestComposeGamepad:

    def compose(self, *callouts, **options):
        return compose_gamepad(solid((200, 100), BLUE), (860, 500), list(callouts), **options)

    def test_places(self):
        out = self.compose(marquee=solid((600, 100), RED), piece=solid((400, 400), GREEN))
        assert out.size == SIZE == (1920, 1080)
        a = pixels(out)
        assert (a[..., 3] == 255).all()                       # it has a background
        for color, box in ((BLUE, (860, 500, 1060, 600)), (RED, (660, 54, 1260, 154)), (GREEN, (847, 824, 1073, 1050))):
            ys, xs = (a == color).all(axis=2).nonzero()
            assert (xs.min(), ys.min(), xs.max() + 1, ys.max() + 1) == box
        assert max(px(out, 5, 5)[:3]) < 40                    # dark

    def test_a_text_is_on_the_side_of_its_line(self):
        plain = self.compose()
        for x, inside in ((700, slice(0, 960)), (1300, slice(960, 1920))):
            changed = differs(plain, self.compose(Callout("Jump", ((960, 550), (x, 300)), "round", "A", "#5fb95a")))
            assert changed[:, inside].any()
            rows = changed[:, :436].any(axis=1) if x == 700 else changed[:, 1484:].any(axis=1)
            assert rows.nonzero()[0].min() >= 274 and rows.nonzero()[0].max() <= 326
            assert not (changed[:, 1484:] if x == 700 else changed[:, :436]).any()

    def end_of_text(self, text, line):
        """The last column with bright pixels in the row of the text."""
        out = pixels(self.compose(Callout(text, line)))[280:320, 1490:, :3]
        return 1490 + int((out.min(axis=2) > 180).any(axis=0).nonzero()[0].max())

    def test_a_long_text_becomes_smaller(self):
        line  = ((960, 550), (1300, 300))
        for text in ("A text that is much too long for the space beside the gamepad", "W" * 90):
            assert self.end_of_text(text, line) <= 1484 + 390

    @pytest.mark.parametrize("text", ["100%", "%w x %h", r"C:\new", "@/etc/hostname", "'\"", "50 % {off} <b>"])
    def test_the_text_is_never_a_command(self, text):
        line = ((960, 550), (1300, 300))
        from engine.title import DEFAULT_FONT, text_width
        longer = text_width(text, str(DEFAULT_FONT), 33) - text_width("Jump", str(DEFAULT_FONT), 33)
        assert abs(self.end_of_text(text, line) - self.end_of_text("Jump", line) - longer) < 6

    @pytest.mark.parametrize("mark, labels", [
        ("round", ["triangle", "circle", "cross", "square", "A"]), ("key", ["L1", "OPTIONS"]), ("stick", "LR"), ("dpad", [""])])
    def test_each_mark_is_different(self, mark, labels):
        line = ((960, 550), (1300, 300))
        made = [pixels(self.compose(Callout("x", line, mark, label)))[270:330, 1490:1620].tobytes() for label in labels]
        assert len(set(made)) == len(labels)

    def test_the_corners(self):
        changed = differs(self.compose(), self.compose(notes=("Super Nintendo", "Xbox 360")))
        assert changed[1000:, :300].any() and changed[1000:, 1700:].any() and not changed[:1000].any()

    @pytest.mark.parametrize("count", [1, 4])
    def test_the_hotkeys_are_in_a_panel_at_the_lower_right(self, count):
        marks = Mark("key", "SELECT"), Mark("round", "triangle", "#00ff00")
        with compose_gamepad(solid((10, 10), RED), (0, 0), []) as empty, \
             compose_gamepad(solid((10, 10), RED), (0, 0), [], hotkeys=[Combination("W" * 60, marks)] * count) as out:
            rows, columns = differs(out, empty).nonzero()
        assert columns.min() >= 1481 and columns.max() <= 1861
        assert rows.min() == pytest.approx(990 - 34 - 38 * count, abs=1) and rows.max() <= 991

    def test_only_rgba(self):
        with pytest.raises(AssertionError, match="marquee must be RGBA"):
            self.compose(marquee=_rgb())


def _rgb():
    img = solid((10, 10), RED)
    img.alpha_channel = "remove"
    img.alpha_channel = False
    return img


class TestColorNames:
    """ImageMagick 6 can fail to find the name of a color while other threads look for one."""

    def test_the_engine_uses_only_numbers(self, folders, registry, monkeypatch):
        import wand.color
        names, init = set(), wand.color.Color.__init__

        def spy(self, string=None, *args, **options):
            if isinstance(string, str) and not string.startswith(("#", "rgb")):
                names.add(string)
            init(self, string, *args, **options)

        monkeypatch.setattr(wand.color.Color, "__init__", spy)
        covers, marquees, out = folders / "covers", folders / "marquees", folders / "out"
        effects = RenderOptions(shadow=True, reflection=True, missing_logo="title")
        for name in ("mvs", "snes", "snes-cart", "cd-disc"):
            RenderPipeline(registry.get(name), covers, out, effects, marquees_dir=marquees).render_preview("other.webp")
        pieces = [RenderPipeline(registry.get(n), covers, out, effects, marquees_dir=marquees) for n in ("snes", "snes-cart")]
        MixPipeline(pieces, covers, out, MixOptions(), marquees, covers).render_preview("own.webp")
        pipeline(folders, registry, piece="snes").render_preview("own.webp")
        assert names == set()

    def test_many_pictures_at_the_same_time(self):
        line = ((960, 550), (1300, 300))
        one  = lambda _: compose_gamepad(solid((50, 50), BLUE), (900, 500), [Callout("Jump", line)]).size
        with ThreadPoolExecutor(8) as pool:
            assert set(pool.map(one, range(24))) == {SIZE}


@pytest.fixture
def folders(tmp_path):
    """Two covers, "own" with a marquee, and the setups of ``TABLE``."""
    for name in ("covers", "marquees"):
        (tmp_path / name).mkdir()
    for name in ("own", "other"):
        shutil.copy(ASSETS / "cover.webp", tmp_path / "covers" / f"{name}.webp")
    shutil.copy(ASSETS / "marquee.webp", tmp_path / "marquees" / "own.webp")
    (tmp_path / "setups.csv").write_text(TABLE)
    return tmp_path


def pipeline(folders, registry, gamepad="xbox360", piece=None, marquees="marquees", options=None, **more):
    covers, out = folders / "covers", folders / "out"
    return GamepadPipeline(
        registry.gamepads[gamepad], more.pop("setups", None) or read_setups(folders / "setups.csv"), covers, out,
        options or GamepadOptions(system="SNES"),
        piece=RenderPipeline(registry.get(piece), covers, out, RenderOptions(shadow=True)) if piece else None,
        marquees_dir=folders / marquees if marquees else None, **more)


def draw(*args, cover="own.webp", **options):
    size, data = pipeline(*args, **options).render_preview(cover)
    import numpy as np
    return np.frombuffer(data, np.uint8).reshape(size[1], size[0], 4).astype(int)


class TestGamepadPipeline:

    def test_batch(self, folders, registry):
        report = pipeline(folders, registry, piece="snes-cart").run()
        assert (report.succeeded, report.errors) == (2, [])
        assert {p.name for p in (folders / "out").iterdir()} == {"own.webp", "other.webp"}
        assert load(folders / "out" / "own.webp").size == (1920, 1080)

    @pytest.mark.parametrize("gamepad", ["xbox360", "ps4", "8bitdo-pro3", "8bitdo-m30", "arcade-stick"])
    def test_only_the_used_buttons_are_on(self, folders, registry, gamepad):
        a     = draw(folders, registry, gamepad)                       # one button: "Fire"
        empty = draw(folders, registry, gamepad, setups=Setups("system,dpad\nother,x\n"))
        spec  = registry.gamepads[gamepad]
        changed = (abs(a - empty) > 3).any(axis=2)
        x0, y0  = spec.position
        light   = pixels(load(spec.picture("button_bottom")))[..., 3] > 128
        area    = changed[y0:y0 + light.shape[0], x0:x0 + light.shape[1]]
        assert area[light].mean() > 0.7
        off     = pixels(load(spec.picture("dpad")))[..., 3] > 128
        assert area[off].mean() < 0.02                                 # the light of a near button can touch it
        assert not changed[:, :436].any()                              # nothing on the left

    def test_a_setup_can_have_buttons_that_the_gamepad_does_not_have(self, folders, registry):
        setups = Setups("system,l4\nSNES,Save\n")
        nothing = Setups("system,l4\nx,Save\n")
        assert (draw(folders, registry, setups=setups) == draw(folders, registry, setups=nothing)).all()
        assert (draw(folders, registry, "8bitdo-pro3", setups=setups)
                != draw(folders, registry, "8bitdo-pro3", setups=nothing)).any()

    def test_marquee_title_or_nothing(self, folders, registry, tmp_path):
        top = lambda **options: draw(folders, registry, **options)[30:180, 640:1280].tobytes()
        names = tmp_path / "gamelist.xml"
        names.write_text("<gameList><game><path>./other.zip</path><name>Full Name</name></game></gameList>")
        full  = GamepadOptions(system="SNES", title_names=names)
        made  = [top(), top(cover="other.webp"), top(cover="other.webp", options=full), top(marquees=None)]
        assert len(set(made)) == 4

    def test_the_piece_has_no_shadow_of_its_own(self, folders, registry):
        a, b = (pipeline(folders, registry, piece=p) for p in ("snes", None))
        assert not a.piece.options.shadow
        with_piece, without = draw(folders, registry, piece="snes"), draw(folders, registry)
        changed = (with_piece != without).any(axis=2).nonzero()
        assert changed[0].min() > 750 and 600 < changed[1].min() and changed[1].max() < 1320
        assert b.piece is None

    def test_hotkeys(self, folders, registry):
        hotkeys = [Hotkey(("select", "r1"), "Save state"), Hotkey(("l3",), "Menu")]
        def make(name, hotkeys):
            made = pipeline(folders, registry, name, hotkeys=hotkeys)
            return made, made.render_preview("other.webp")[1]
        made, with_both = make("ps4", hotkeys)
        assert made.hotkeys == hotkeys and with_both != make("ps4", None)[1]
        made, without_l3 = make("8bitdo-m30", hotkeys)       # it has no sticks
        assert made.hotkeys == hotkeys[:1] and without_l3 == make("8bitdo-m30", hotkeys[:1])[1]

    def test_size_skip_and_dry_run(self, folders, registry):
        options = GamepadOptions(system="SNES", output_size=50, output_format="png", skip_existing=True)
        assert pipeline(folders, registry, options=options, only={"own"}).run().succeeded == 1
        assert load(folders / "out" / "own.png").size == (960, 540)
        report = pipeline(folders, registry, options=options).run()
        assert (report.succeeded, report.skipped) == (1, 1)
        assert pipeline(folders, registry, options=GamepadOptions(dry_run=True)).run().dry == 2

    @pytest.mark.parametrize("file", ["setups.csv", "hotkeys.csv"])
    def test_skip_existing_sees_new_texts(self, folders, registry, file):
        def run():
            return pipeline(folders, registry, options=GamepadOptions(system="SNES", output_size=25, skip_existing=True),
                            setups_file=folders / "setups.csv").run()
        assert run().succeeded == 2 and run().skipped == 2
        (folders / file).touch()
        os.utime(folders / file, ((folders / "out" / "own.webp").stat().st_mtime + 5,) * 2)
        assert run().succeeded == 2

    def test_covers_without_a_setup_are_a_warning(self, folders, registry, caplog):
        with caplog.at_level(logging.WARNING):
            assert pipeline(folders, registry, options=GamepadOptions(system="Saturn")).run().succeeded == 2
        assert "2 cover(s) without a setup" in caplog.text

    def test_letters_that_the_font_does_not_have_are_a_warning(self, folders, registry, caplog):
        with caplog.at_level(logging.WARNING):
            draw(folders, registry, setups=Setups("system,dpad\nSNES,移動\n"))
        assert "The font has no" in caplog.text

    def test_problems_before_the_start(self, folders, registry):
        found = pipeline(folders, registry, options=GamepadOptions(title_font=folders / "setups.csv")).run()
        assert "--title-font" in found.errors[0] and not found.total
        made = pipeline(folders, registry)
        made.output_dir = folders / "covers"
        assert made.run().errors

    def test_a_bad_marquee_is_an_error_with_its_name(self, folders, registry):
        (folders / "marquees" / "own.webp").write_text("no picture")
        report = pipeline(folders, registry).run()
        assert report.succeeded == 1 and "own.webp" in report.errors[0]


class TestGamepadCommand:

    def run(self, folders, registry, *args, controller="ps4"):
        given = [f"--{o}={folders / p}" for o, p in (
            ("input", "covers"), ("output", "out"), ("marquees-dir", "marquees"), ("setups", "setups.csv"))]
        return cmd_gamepad(build_parser().parse_args(
            ["gamepad", "--controller", controller, "--system", "SNES", *given, *args]), registry)

    @pytest.mark.parametrize("args", [
        (), ("--no-marquee",), ("--cartridge", "snes-cart", "--cartridge-color", "c02020"), ("--disc", "cd-disc"),
        ("--box", "snes", "--box-rgb", "1.1,1,0.9", "--size", "50")])
    def test_makes_the_pictures(self, folders, registry, args):
        assert self.run(folders, registry, *args) == 0
        assert len(list((folders / "out").iterdir())) == 2

    @pytest.mark.parametrize("args, text", [
        (("--box", "snes", "--cartridge", "snes-cart"), "space for one piece"),
        (("--box", "snes-cart"), "this profile is a cartridge"),
        (("--box", "none"), "none"),
        (("--disc-color", "ff0000"), "--disc-color needs --disc"),
        (("--setups", "missing.csv"), "Setups file not found"),
    ])
    def test_wrong_options(self, folders, registry, caplog, args, text):
        assert self.run(folders, registry, *args) == 1
        assert text in caplog.text and not (folders / "out").exists()

    def test_hotkeys(self, folders, registry, caplog):
        picture = folders / "out" / "own.webp"
        assert self.run(folders, registry) == 0
        without = picture.read_bytes()
        (folders / "hotkeys.csv").write_text("buttons,action\nselect+r1,Save state\n")
        assert self.run(folders, registry, "--no-hotkeys") == 0 and picture.read_bytes() == without
        assert self.run(folders, registry) == 0 and picture.read_bytes() != without
        (folders / "hotkeys.csv").write_text("buttons,action\nturbo,x\n")
        assert self.run(folders, registry) == 1 and "'turbo' is not a button" in caplog.text

    def test_wrong_controller(self, folders, registry, caplog):
        assert self.run(folders, registry, controller="wii") == 1
        assert "'xbox360'" in caplog.text


def test_new_versions_bring_the_gamepads(tmp_path):
    from cli.bootstrap import _sync_profiles
    src, dest = tmp_path / "src", tmp_path / "dest"
    shutil.copytree(ROOT / "profiles" / "gamepads" / "ps4", src / "gamepads" / "ps4")
    dest.mkdir()
    _sync_profiles(src, dest)
    copied = dest / "gamepads" / "ps4"
    assert (copied / "l1.png").exists()
    (src / "gamepads" / "ps4" / "l1.png").write_bytes(b"new")
    _sync_profiles(src, dest)
    assert (copied / "l1.png").read_bytes() == b"new"          # the user did not change it
    (copied / "base.png").write_bytes(b"mine")
    (src / "gamepads" / "ps4" / "l1.png").write_bytes(b"newer")
    _sync_profiles(src, dest)
    assert (copied / "base.png").read_bytes() == b"mine" and (copied / "l1.png").read_bytes() == b"new"
