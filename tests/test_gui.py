"""
tests/test_gui.py — Desktop GUI
=================================
Opens the real window, so it needs the ``[gui]`` extra and a display; it is
skipped without them.  On a server: ``xvfb-run -a pytest tests/test_gui.py``.
"""

from __future__ import annotations

import io
import json
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

pytest.importorskip("tkinter")
pytest.importorskip("customtkinter")
import tkinter   # noqa: E402
from PIL import Image as PILImage   # noqa: E402

try:
    tkinter.Tk().destroy()
except tkinter.TclError:
    pytest.skip("no display", allow_module_level=True)

from core.registry import ProfileError, ProfileRegistry, parse_profile   # noqa: E402
from core.version import __version__ as version             # noqa: E402

ASSETS   = ROOT / "tests" / "assets"
PROFILES = ROOT / "profiles"
ROOTS    = {p.name: p.root for p in ProfileRegistry(PROFILES).load().all()}


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    import gui.config as config
    config._CONFIG_PATH = tmp_path_factory.mktemp("cfg") / "gui_config.json"
    from gui.app import App
    window = App()
    yield window
    window.destroy()


@pytest.fixture(autouse=True)
def dialogs(monkeypatch):
    """Record the message boxes, which would wait for a click for ever."""
    from tkinter import messagebox
    shown: list[str] = []
    for name in ("showerror", "showwarning", "showinfo", "askyesno"):
        monkeypatch.setattr(messagebox, name, lambda title, text: shown.append(text) or True)
    return shown


@pytest.fixture
def replace(monkeypatch):
    """What the user answers to "Replace your marquees?"."""
    import gui.control_tab as control
    box = SimpleNamespace(value=None, asked=[])
    monkeypatch.setattr(control, "ReplaceQuestion", lambda parent, name, folder: SimpleNamespace(
        answer=lambda: box.asked.append(name) or box.value))
    return box


def wait(app, done, seconds=30):
    end = time.monotonic() + seconds
    while not done():
        assert time.monotonic() < end, "timed out"
        app.update()
        time.sleep(0.02)


class Mouse:
    """Clicks and drags on the drawing, in template pixels."""

    def __init__(self, engine):
        self.engine = engine

    def event(self, x, y):
        cx, cy = self.engine.to_canvas(x, y)
        return SimpleNamespace(x=cx, y=cy)

    def drag(self, start, end):
        self.engine._lmb_down(self.event(*start))
        self.engine._lmb_move(self.event(*end))
        self.engine._lmb_up(None)


class TestLook:
    def test_the_line_is_below_the_open_tab(self, app):
        for name in ("Mix", "Control"):
            app._switch_tab(name)
            app.update()
            line, tab = app._nav_line, app._nav[name]
            assert (line.winfo_x(), line.winfo_width()) == (tab.winfo_x(), tab.winfo_width())

    def test_the_name_grows_with_the_text(self, app):
        from gui import fonts
        brand = next(w for w in app._nav_line.master.winfo_children() if getattr(w, "_image", None))
        small = brand.cget("image").cget("size")[1]
        fonts.set_scale(1.5)
        try:
            assert brand.cget("image").cget("size")[1] > small
        finally:
            fonts.set_scale(1)

    def test_the_main_button_is_not_cut(self, app):
        """A long text beside the buttons moves them to their own line."""
        from gui.batch_panel import BatchPanel
        window = tkinter.Toplevel(app)
        window.geometry("660x240")
        panel = BatchPanel(window, *[lambda: None] * 3, folder=Path)
        panel.pack(fill="x")
        try:
            row = lambda: int(panel._actions.grid_info()["row"])
            wait(app, lambda: panel.winfo_width() == 660 and row() == 0)
            for times in (2, 3, 4):   # the fonts of two computers are not equally wide
                panel.head.configure(text="Choose the folder with the covers in the Control tab. " * times)
                wait(app, lambda: row() == 2)
                for _ in range(20):
                    app.update()
                for part in (panel._btn_render, panel.log_box):
                    assert part.winfo_rootx() + part.winfo_width() <= window.winfo_rootx() + 660
        finally:
            window.destroy()

    def test_only_the_chosen_value_is_bright(self, app):
        import tkinter as tk
        from gui.constants import _ACCENT, _TEXT
        from gui.widgets import Choice
        import customtkinter as ctk
        var    = ctk.StringVar(app, "a")
        choice = Choice(tk.Frame(app), var, {"a": "One", "b": "Two"})
        colors = lambda: [choice._buttons_dict[n].cget("text_color") for n in ("One", "Two")]
        assert colors() == [_ACCENT, _TEXT]
        var.set("b")
        assert colors() == [_TEXT, _ACCENT]


class TestDesigner:

    @pytest.fixture
    def tab(self, app, tmp_path, monkeypatch):
        import gui.control_tab as control
        import gui.designer_tab as designer
        profiles = tmp_path / "profiles"
        for name in ("mvs", "cd"):
            shutil.copytree(PROFILES / "boxes" / name, profiles / "boxes" / name)
        for module in (designer, control):
            monkeypatch.setattr(module, "_PROFILES", profiles)
        app._control_tab.reload_profiles()
        tab = app._designer_tab
        tab.new_type = "box"   # the answer to "What do you want to make?"
        monkeypatch.setattr(designer, "TypeQuestion", lambda parent: SimpleNamespace(answer=lambda: tab.new_type))
        app._switch_tab("Designer")
        app.update()
        tab._view_var.set("Drawing")   # without the finished box, which takes a second or two
        tab._show_view()
        tab._new()
        tab.root  = profiles
        tab.mouse = Mouse(tab._engine)
        assert not tab._snap_var.get()   # corners go to exact pixels
        yield tab
        wait(app, lambda: not tab._preview_running)
        tab._commit()
        tab._saved = tab._history[tab._position]   # the next test starts without a question
        tab.new_type = "box"
        tab._new()
        app._switch_tab("Control")

    @pytest.fixture
    def answer(self, monkeypatch):
        """What the user answers to "Save the changes?": Save, Don't save, Cancel."""
        import gui.designer_tab as designer
        box = SimpleNamespace(value=True, asked=[])
        monkeypatch.setattr(designer, "SaveQuestion", lambda parent, name: SimpleNamespace(
            answer=lambda: box.asked.append(name) or box.value))
        return box

    def choose(self, monkeypatch, path, save=False):
        from tkinter import filedialog
        monkeypatch.setattr(filedialog, "asksaveasfilename" if save else "askopenfilename",
                            lambda **_: str(path))

    def drawn(self, app, tab):
        tab._view_var.set("Side by side")
        tab._show_view()
        app.update()
        wait(app, lambda: not (tab._preview_running or tab._preview_stale or tab._commit_timer))
        return tab._box.image

    def parsed(self, tab):
        return parse_profile(tab._data(), tab.root / "x")

    # ── Shape of the cover, and holes in the template ────────────────────────

    def test_a_new_disc_is_round(self, app, tab):
        tab.new_type = "disc"
        tab._new()
        tab._set_template((PROFILES / "discs" / "cd-disc" / "template.png").read_bytes())
        tab._engine.add_object("cover")
        tab._commit()
        cover = tab._engine.find("cover")
        assert cover["w"] == cover["h"]                    # a circle, not an ellipse
        assert len(tab._engine.cover_lines()) == 2         # with its hole
        assert tab._data()["cover_shape"] == {"kind": "disc", "hole": .125}
        assert tab._shape_choice.cget("values") == ["Straight", "Rounded", "Disc", "Image"]
        assert tab._save() and tab.dirty is False
        folder = tab.root / "discs" / "my_profile"
        assert not (folder / "cover_mask.png").exists()    # the numbers are sufficient
        tab._form["cover_hole"].set("20")
        assert tab.dirty
        tab.undo()
        tab.load_profile(folder / "profile.json")
        assert (tab._form["cover_shape"].get(), tab._form["cover_hole"].get()) == ("disc", "12.5")
        assert not tab.dirty

    def test_round_corners_of_a_box(self, app, tab):
        tab.load_profile(tab.root / "boxes" / "mvs" / "profile.json")
        assert "cover_shape" not in tab._data() and not tab._engine.cover_lines()
        tab._engine.select("cover")
        assert tab._shape_choice.cget("values") == ["Straight", "Rounded", "Image"]   # a box is no disc
        assert tab._parts["shape"].winfo_manager()
        tab._form["cover_shape"].set("rounded")
        tab._form["cover_radius"].set("8,5")
        tab._commit()
        assert tab._data()["cover_shape"] == {"kind": "rounded", "radius": .085}
        assert len(tab._engine.cover_lines()) == 1
        assert [n for n, line in tab._shape_lines.items() if line.winfo_manager()] == ["rounded"]
        tab._form["cover_radius"].set("80")
        tab._commit()
        with pytest.raises(ProfileError, match="radius"):
            self.parsed(tab)
        tab._engine.select("spine")
        assert not tab._parts["shape"].winfo_manager()

    def test_a_picture_of_the_shape(self, app, tab, tmp_path, monkeypatch, dialogs):
        tab.load_profile(tab.root / "boxes" / "mvs" / "profile.json")
        size, wrong, right = (tab._engine.template_w, tab._engine.template_h), tmp_path / "w.png", tmp_path / "r.png"
        PILImage.new("L", (9, 9)).save(wrong)
        PILImage.new("L", size, 255).save(right)

        self.choose(monkeypatch, "")                       # Cancel: the shape does not change
        tab._form["cover_shape"].set("image")
        assert tab._form["cover_shape"].get() == "straight" and not tab.dirty
        self.choose(monkeypatch, wrong)
        tab._form["cover_shape"].set("image")
        assert "9 × 9" in str(dialogs) and tab._form["cover_shape"].get() == "straight"
        dialogs.clear()

        self.choose(monkeypatch, right)
        tab._form["cover_shape"].set("image")
        assert tab._form["cover_shape"].get() == "image" and tab.dirty
        tab._form["name"].set("mine")
        assert tab._save()
        mask = tab.root / "boxes" / "mine" / "cover_mask.png"
        assert mask.read_bytes() == right.read_bytes()
        tab.load_profile(mask.with_name("profile.json"))
        assert tab._form["cover_shape"].get() == "image" and tab._mask == right.read_bytes()

        tab._form["cover_shape"].set("straight")
        tab._commit()
        tab._form["cover_shape"].set("image")              # it is still in the memory: no question
        tab._form["cover_shape"].set("straight")
        assert tab._save() and not mask.exists()
        assert not dialogs

    def test_cut_out_and_undo(self, app, tab, dialogs):
        assert tab._btn_cut.cget("state") == "disabled"
        tab.load_profile(tab.root / "boxes" / "mvs" / "profile.json")
        assert tab._btn_cut.cget("text") == "Cut out the cover and the spine"
        photo = io.BytesIO()
        PILImage.new("RGBA", (tab._engine.template_w, tab._engine.template_h), "white").save(photo, "PNG")
        tab._set_template(photo.getvalue())
        tab._cut_out()
        q    = tab._engine.quad_of(tab._engine.find("cover"))
        x, y = (sum(p[i] for p in q.values()) / 4 for i in (0, 1))
        assert tab._engine.template_img.getpixel((round(x), round(y)))[3] == 0
        assert tab._engine.template_img.getpixel((0, 0))[3] == 255
        tab.undo()
        assert tab._template == photo.getvalue()
        assert not dialogs

    # ── Open, import, export ─────────────────────────────────────────────────

    @pytest.mark.parametrize("name", list(ROOTS))
    def test_import_and_export_change_nothing(self, tab, tmp_path, monkeypatch, dialogs, name):
        """The spine of cd went from 194 to 44 px wide and its title was cut."""
        source = ROOTS[name] / "profile.json"
        self.choose(monkeypatch, source)
        tab._import_profile()
        self.choose(monkeypatch, tmp_path / "out.json", save=True)
        tab._export_profile()
        before = parse_profile(json.loads(source.read_text(encoding="utf-8")), tmp_path)
        after  = parse_profile(json.loads((tmp_path / "out.json").read_text(encoding="utf-8")), tmp_path)
        assert (after.geometry, after.layout) == (before.geometry, before.layout)
        assert tab._template == (ROOTS[name] / "template.png").read_bytes()
        assert not dialogs and not tab.dirty

    def test_the_whole_template_is_visible(self, app, tab):
        """A large profile was drawn cut, at the zoom of the one before."""
        tab.load_profile(PROFILES / "boxes" / "mvs" / "profile.json")
        tab.load_profile(PROFILES / "boxes" / "cd" / "profile.json")
        e = tab._engine
        for view in ("Drawing", "Side by side"):
            tab._view_var.set(view)
            tab._show_view()
            app.update()
            (x0, y0), (x1, y1) = e.to_canvas(0, 0), e.to_canvas(e.template_w, e.template_h)
            assert 0 <= x0 < x1 <= e.canvas.winfo_width() and 0 <= y0 < y1 <= e.canvas.winfo_height()

    def test_open_with_pictures(self, app, tab):
        tab._open()
        picker = app._control_tab._picker
        assert picker.master is app._frames["Designer"] and list(picker._tiles) == ["cd", "mvs"]
        picker._tiles["mvs"].invoke()
        assert tab._form["name"].get() == "mvs" and not picker.winfo_exists()
        assert app._status_label.cget("text") == "✔ Saved"

    def test_a_broken_file_changes_nothing(self, tab, tmp_path, dialogs):
        tab.load_profile(tab.root / "boxes" / "mvs" / "profile.json")
        before = tab._state()
        for text in ("{", "[]", '{"name": "x"}'):
            (tmp_path / "profile.json").write_text(text)
            tab.load_profile(tmp_path / "profile.json")
        assert len(dialogs) == 3 and tab._state() == before

    # ── Drawing ──────────────────────────────────────────────────────────────

    def test_fields_move_the_quad_and_set_the_flat_size(self, tab):
        tab.load_profile(PROFILES / "boxes" / "cd" / "profile.json")
        before = self.parsed(tab).geometry
        tab._engine.select("spine")
        assert tab._prop_vars["w"].get() == "194"
        tab._prop_vars["x"].set(str(int(tab._prop_vars["x"].get()) + 10))
        tab._prop_vars["w"].set("200")
        tab._quad_vars["br"]["y"].set("1500")
        tab._quad_vars["tl"]["x"].set("not a number")
        after = self.parsed(tab).geometry
        assert after.spine_w == 200 and after.spine_h == before.spine_h
        assert after.spine_quad.tl == (before.spine_quad.tl[0] + 10, before.spine_quad.tl[1])
        assert after.spine_quad.br[1] == 1500

    def test_drag_a_corner_and_a_piece(self, tab):
        tab.load_profile(PROFILES / "boxes" / "mvs" / "profile.json")
        before = self.parsed(tab).geometry.cover_quad
        x = sum(p[0] for p in (before.tl, before.br)) / 2
        y = sum(p[1] for p in (before.tl, before.br)) / 2
        tab.mouse.drag((x, y), (x - 20, y + 5))
        moved = self.parsed(tab).geometry.cover_quad
        assert tab._engine.selected == "cover"
        for old, new in zip((before.tl, before.tr, before.br, before.bl), (moved.tl, moved.tr, moved.br, moved.bl)):
            assert new == pytest.approx((old[0] - 20, old[1] + 5), abs=1)
        tab.mouse.drag(moved.tr, (moved.tr[0] - 30, moved.tr[1]))
        assert self.parsed(tab).geometry.cover_quad.tr == pytest.approx((moved.tr[0] - 30, moved.tr[1]), abs=1)

    def test_a_photo_that_the_camera_rotated(self, tab):
        """The drawing had its sides swapped, but not the finished box."""
        photo, data = PILImage.new("RGB", (60, 40), "#888888"), io.BytesIO()
        exif = photo.getexif()
        exif[0x0112] = 6
        photo.save(data, "JPEG", exif=exif)
        tab._set_template(data.getvalue())
        assert (tab._engine.template_w, tab._engine.template_h) == tab._engine.template_img.size == (40, 60)

    def test_a_template_of_another_size_needs_another_shape(self, app, tab, dialogs):
        """It was saved, and the cover was cut in the wrong place."""
        tab.load_profile(PROFILES / "cartridges" / "snes-cart" / "profile.json")
        tab._set_template((PROFILES / "cartridges" / "gb-cart" / "template.png").read_bytes())
        self.drawn(app, tab)
        assert "1813 × 1163" in tab._box._message.cget("text")
        assert not tab._save() and "1813 × 1163" in dialogs[-1]
        tab._form["cover_shape"].set("rounded")
        tab._commit()
        assert self.drawn(app, tab) is not None

    def test_the_box_is_drawn_again_only_when_it_changes(self, app, tab, monkeypatch):
        import gui.designer_tab as designer
        made, real = [], designer.render_thumbnail
        monkeypatch.setattr(designer, "render_thumbnail", lambda *args: made.append(1) or real(*args))
        tab.load_profile(PROFILES / "boxes" / "mvs" / "profile.json")
        tab._engine.select("cover")
        self.drawn(app, tab)
        made.clear()
        tab._engine.select("cover", "tl")
        self.drawn(app, tab)
        assert not made
        tab._engine._key(SimpleNamespace(keysym="Left", state=0))
        self.drawn(app, tab)
        assert made

    # ── Exact corners ────────────────────────────────────────────────────────

    @pytest.fixture
    def quads(self, tab):
        def corners():
            geom = self.parsed(tab).geometry
            return geom.cover_quad, geom.spine_quad
        return corners

    def test_a_group_moves_the_corners_that_touch(self, app, tab, quads):
        tab.load_profile(PROFILES / "boxes" / "wii" / "profile.json")
        e = tab._engine
        cover, spine = quads()
        e.select("cover")
        assert tab._group_var.get() and tab._group_switch.winfo_manager()
        x, y = cover.tl
        tab.mouse.drag((x, y), (x + 40, y + 20))
        cover2, spine2 = quads()
        assert cover2.tl == pytest.approx((x + 40, y + 20), abs=1)
        assert spine2.tr == pytest.approx((spine.tr[0] + 40, spine.tr[1] + 20), abs=1)
        assert (spine2.tl, spine2.br, spine2.bl) == (spine.tl, spine.br, spine.bl)

        e.select("spine")                          # a typed number and an arrow key too
        tab._quad_vars["br"]["y"].set(str(spine2.br[1] - 30))
        assert quads()[0].bl == (cover2.bl[0], cover2.bl[1] - 30)
        e.select("spine", "br")
        e._key(SimpleNamespace(keysym="Left", state=0))
        assert quads()[0].bl == (cover2.bl[0] - 1, cover2.bl[1] - 30)
        e.select("spine", "tl")                    # not a corner between the two
        cover3 = quads()[0]
        e._key(SimpleNamespace(keysym="Left", state=0))
        assert quads()[0] == cover3

    @pytest.mark.parametrize("name", ["mvs", "cd"])   # the cd has a hinge between the two pieces
    def test_a_group_moves_as_one(self, app, tab, quads, name):
        """Both keep their shape.  Without the group, each piece moves alone."""
        tab.load_profile(PROFILES / "boxes" / name / "profile.json")
        before = quads()
        moved  = lambda quad, dx: [(x + dx, y) for x, y in (quad.tl, quad.tr, quad.br, quad.bl)]   # noqa: E731
        points = lambda quad: moved(quad, 0)                                                       # noqa: E731
        tab._engine.select("cover")
        tab._engine._key(SimpleNamespace(keysym="Right", state=1))
        assert [points(q) for q in quads()] == [moved(q, 10) for q in before]
        tab._prop_vars["x"].set(str(int(tab._prop_vars["x"].get()) - 10))
        assert quads() == before
        tab._group_switch.toggle()
        assert quads() == before and not tab.dirty   # the switch itself changes nothing
        tab._engine._key(SimpleNamespace(keysym="Right", state=1))
        assert points(quads()[0]) == moved(before[0], 10) and quads()[1] == before[1]
        tab._group_switch.toggle()

    def test_a_corner_leaves_a_piece_that_it_does_not_touch(self, tab, quads):
        tab.load_profile(PROFILES / "boxes" / "cd" / "profile.json")
        spine = quads()[1]
        tab._engine.select("cover", "tl")
        tab._engine._key(SimpleNamespace(keysym="Down", state=1))
        assert quads()[1] == spine

    @pytest.mark.parametrize("first, second", [("cover", "spine"), ("spine", "cover")])
    def test_a_new_piece_touches_the_other_one(self, tab, first, second):
        e = tab._engine
        e.add_object(first)
        assert not tab._group_switch.winfo_manager()
        x, y = e.quad_of(e.find(first))["tl"]
        tab.mouse.drag((x, y), (x + 5, y - 60))
        e.add_object(second)
        cover, spine = e.quad_of(e.find("cover")), e.quad_of(e.find("spine"))
        assert (cover["tl"], cover["bl"]) == (spine["tr"], spine["br"])
        assert all(0 <= p[0] <= e.template_w for q in (cover, spine) for p in q.values())
        w = e.slots["game"]["max_w"]
        tab.mouse.drag(cover["tl"], (cover["tl"][0] + 80, cover["tl"][1]))
        assert e.slots["game"]["max_w"] > w        # the spine became wider with it

    def test_the_arrows_move_the_chosen_corner(self, app, tab):
        tab.load_profile(PROFILES / "boxes" / "mvs" / "profile.json")
        e, before = tab._engine, self.parsed(tab).geometry.cover_quad
        e.select("cover")
        tab.mouse.drag(before.tr, (before.tr[0] + 1, before.tr[1] + 1))   # a click with an unsteady hand
        assert not tab.dirty and tab._selected_lbl.cget("text") == "Selected: Cover › Top right corner"
        assert len(e.canvas.find_withtag("lens")) == 2
        e._key(SimpleNamespace(keysym="Right", state=0))
        e._key(SimpleNamespace(keysym="Down", state=1))
        after = self.parsed(tab).geometry.cover_quad
        assert after.tr == (before.tr[0] + 1, before.tr[1] + 10)
        assert (after.tl, after.br, after.bl) == (before.tl, before.br, before.bl)
        tab.undo()
        assert e.corner == "tr" and self.parsed(tab).geometry.cover_quad == before

        e.set_zoom(4)                              # large enough without the magnifier
        assert not e.canvas.find_withtag("lens")
        e.fit_to_screen()
        tab.mouse.drag((before.tl[0] + 300, before.tl[1] + 700), (before.tl[0] + 300, before.tl[1] + 700))
        assert e.corner is None and e.selected == "cover" and not e.canvas.find_withtag("lens")

    def test_the_arrows_move_a_piece_of_the_list(self, app, tab):
        tab.load_profile(PROFILES / "boxes" / "mvs" / "profile.json")
        tab._items["cover"].invoke()
        app.update()
        assert tab._engine.selected == "cover" and app.focus_lastfor() == tab._engine.canvas

    def test_arrows(self, tab):
        tab.load_profile(PROFILES / "boxes" / "mvs" / "profile.json")
        before = self.parsed(tab)
        tab._engine.select("spine")
        tab._engine._key(SimpleNamespace(keysym="Right", state=0))
        tab._engine._key(SimpleNamespace(keysym="Down", state=1))   # Shift
        after = self.parsed(tab)
        assert after.geometry.spine_quad.tl == (before.geometry.spine_quad.tl[0] + 1,
                                                before.geometry.spine_quad.tl[1] + 10)
        tab._engine.select("top")
        tab._engine._key(SimpleNamespace(keysym="Up", state=0))
        assert self.parsed(tab).layout.top.center_y == before.layout.top.center_y - 1

    def test_drag_a_logo_space(self, tab):
        """It moves along the spine only, and a corner changes its size around the centre."""
        tab.load_profile(PROFILES / "boxes" / "superfamicom" / "profile.json")
        e = tab._engine
        middle = lambda q: tuple(sum(p[i] for p in q.values()) / 4 for i in (0, 1))   # noqa: E731
        old  = dict(e.slots["game"])
        x, y = middle(e.slot_quad("game"))
        tab.mouse.drag((x, y), (x + 60, y + 100))
        new = e.slots["game"]
        assert e.selected == "game" and 90 < new["center_y"] - old["center_y"] < 120
        assert (new["max_w"], new["max_h"]) == (old["max_w"], old["max_h"])
        assert tab._slot_vars["game"]["center_y"].get() == str(new["center_y"])
        old, corner = dict(new), e.slot_quad("game")["br"]
        tab.mouse.drag(corner, (corner[0] - 20, corner[1] - 50))
        new = e.slots["game"]
        assert new["max_w"] < old["max_w"] and new["max_h"] < old["max_h"]
        assert new["center_y"] == old["center_y"]
        tab.mouse.drag(e.slot_quad("game")["br"], (2000, 1500))   # far outside
        assert e.slots["game"]["max_w"] == e.flat_size(e.find("spine"))[0]
        assert self.parsed(tab).layout.game.max_h == e.slots["game"]["max_h"]

    def test_logo_spaces_are_where_the_box_shows_them(self, tab):
        """The drawing and ImageMagick must use the same perspective."""
        from wand.image import Image

        from engine.perspective import warp
        tab.load_profile(PROFILES / "boxes" / "superfamicom" / "profile.json")
        e, geom = tab._engine, self.parsed(tab).geometry
        s = e.slots["game"]
        with Image(width=geom.spine_w, height=geom.spine_h, background="transparent") as flat, \
                Image(width=s["max_w"], height=s["max_h"], background="red") as space:
            flat.alpha_channel = "set"
            flat.composite(space, (geom.spine_w - s["max_w"]) // 2, s["center_y"] - s["max_h"] // 2)
            q = geom.spine_quad
            with warp(flat, geom.template_w, geom.template_h, [q.tl, q.tr, q.br, q.bl]) as warped:
                warped.trim(color="transparent")
                box = (warped.page_x, warped.page_y, warped.page_x + warped.width, warped.page_y + warped.height)
        points = e.slot_quad("game").values()
        expected = (min(p[0] for p in points), min(p[1] for p in points),
                    max(p[0] for p in points), max(p[1] for p in points))
        assert box == pytest.approx(expected, abs=3)

    def test_the_names_in_the_drawing_have_a_dark_plate(self, tab):
        """The drawing below a name can have any color."""
        from gui.constants import _BG
        tab.load_profile(ROOTS["arcade"] / "profile.json")
        canvas = tab._engine.canvas
        names  = canvas.find_withtag("name")
        assert {canvas.itemcget(name, "text") for name in names} >= {"Cover", "Top", "Game", "Bottom"}
        order = canvas.find_all()
        for name in names:
            x1, y1, x2, y2 = canvas.bbox(name)
            plate = order[order.index(name) - 1]   # directly below the text
            a, b, c, d = canvas.coords(plate)
            assert canvas.itemcget(plate, "fill") == _BG and a < x1 and b < y1 and c > x2 and d > y2

    def test_new_object_takes_the_size_drawn(self, tab):
        for kind in ("spine", "cover"):
            tab._btn_add[kind].invoke()
            assert tab._btn_add[kind].cget("state") == "disabled"
        e = tab._engine
        spine = e.find("spine")
        assert tab._data()["spine"] == {"width": spine["w"], "height": spine["h"]}
        logo = dict(e.slots["game"])
        x, y = e.quad_of(spine)["br"]
        e.select("spine")
        tab.mouse.drag((x, y), (x + 100, y + 200))
        assert tab._data()["spine"] == pytest.approx({"width": spine["w"], "height": spine["h"]})
        assert e.slots["game"]["max_w"] > logo["max_w"] and e.slots["game"]["center_y"] > logo["center_y"]

    def test_remove(self, tab):
        tab.load_profile(PROFILES / "boxes" / "mvs" / "profile.json")
        tab._engine.select("game")
        assert tab._btn_remove.cget("state") == "disabled"
        tab._engine._key(SimpleNamespace(keysym="Delete", state=0))
        assert tab._engine.find("spine")
        tab._engine.select("spine")
        tab._btn_remove.invoke()
        assert not tab._engine.slots and tab._items["game"].cget("state") == "disabled"
        tab._commit()
        assert not {"spine", "cover_logo"} & json.loads(tab._json_box.get("1.0", "end")).keys()   # still a box
        tab._engine.select("cover")
        tab._btn_remove.invoke()
        tab._commit()
        assert "needs a cover" in tab._json_box.get("1.0", "end")
        tab.undo()
        tab.undo()
        assert tab._engine.find("spine") and set(tab._engine.slots) == {"top", "game", "bottom"}

    def test_a_cartridge_keeps_its_mask_and_logo_space(self, tab, tmp_path, monkeypatch):
        import gui.designer_tab as module
        monkeypatch.setattr(module, "_PROFILES", tmp_path)
        source = PROFILES / "cartridges" / "snes-cart"
        tab.load_profile(source / "profile.json")
        tab._form["name"].set("mine")
        assert tab._save()
        new, old = ProfileRegistry(tmp_path).load().get("mine"), ProfileRegistry(PROFILES).load().get("snes-cart")
        assert new.geometry.cover_logo == old.geometry.cover_logo and new.geometry.spine_quad is None
        assert new.mask_path.read_bytes() == old.mask_path.read_bytes()
        assert new.light_path.read_bytes() == old.light_path.read_bytes()
        assert new.geometry.plastic_color == old.geometry.plastic_color
        assert new.root == tmp_path / "cartridges" / "mine"

    @pytest.mark.parametrize("folder, name, title", [("cartridges", "snes-cart", "label"), ("discs", "cd-disc", "disc")])
    def test_the_logos_of_a_label_and_a_disc(self, app, tab, folder, name, title):
        """Without a spine, the three spaces are on the cover, and they move sideways too."""
        tab.load_profile(PROFILES / folder / name / "profile.json")
        e = tab._engine
        middle = lambda q: tuple(sum(p[i] for p in q.values()) / 4 for i in (0, 1))   # noqa: E731
        old, (x, y) = dict(e.slots["bottom"]), middle(e.slot_quad("bottom"))
        tab.mouse.drag((x, y), (x + 100, y - 40))
        new = dict(e.slots["bottom"])
        assert e.selected == "bottom" and tab._selected_lbl.cget("text") == "Selected: Cover › Bottom logo"
        assert (new["center_x"], new["center_y"]) == pytest.approx((old["center_x"] + 100, old["center_y"] - 40), abs=6)
        corner = e.slot_quad("bottom")["br"]
        tab.mouse.drag(corner, (corner[0] - 40, corner[1]))
        assert e.slots["bottom"]["max_w"] < old["max_w"] and e.slots["bottom"]["center_x"] == new["center_x"]
        e._key(SimpleNamespace(keysym="Right", state=0))
        tab._slot_vars["top"]["center_x"].set("300")
        geom = self.parsed(tab).geometry
        assert (geom.cover_top.center_x, geom.cover_bottom.center_x) == (300, new["center_x"] + 1)
        assert geom.cover_logo.center_x is None   # still in the middle
        app.update()
        assert tab._logos_title.cget("text") == f"Logos on the {title}"
        assert all(part.winfo_manager() for part in tab._x_column) and not tab._opacity_line.winfo_manager()
        tab._commit()
        tab.load_profile(PROFILES / "boxes" / "mvs" / "profile.json")
        e.select("spine")
        assert tab._logos_title.cget("text") == "Logos on the spine" and tab._opacity_line.winfo_manager()
        assert not any(part.winfo_manager() for part in tab._x_column) and "center_x" not in e.slots["game"]

    @pytest.mark.parametrize("kind", ["cartridge", "disc"])
    def test_a_new_cartridge_or_disc(self, tab, kind):
        tab.new_type = kind
        tab._new()
        assert tab._type_lbl.cget("text") == kind.capitalize()
        assert tab._btn_add["spine"].cget("state") == "disabled"
        tab._btn_add["cover"].invoke()
        geom = self.parsed(tab).geometry
        assert geom.cover_logo and geom.cover_top and geom.cover_bottom
        size, (x, y) = dict(tab._engine.slots["game"]), tab._engine.quad_of(tab._engine.find("cover"))["br"]
        tab._engine.select("cover")
        tab.mouse.drag((x, y), (x + 100, y + 100))
        slot = tab._engine.slots["game"]
        assert slot["max_w"] > size["max_w"] and slot["center_x"] > size["center_x"]
        tab._set_template((PROFILES / "discs" / "cd-disc" / "template.png").read_bytes())
        assert tab._save()
        assert ProfileRegistry(tab.root).load().get("my_profile").kind == kind

    def test_a_new_box_needs_a_spine(self, tab, dialogs):
        """The logos of a box were on its cover until it had a spine, and it was saved as a cartridge."""
        assert tab._type_lbl.cget("text") == "3D box"
        tab._btn_add["cover"].invoke()
        assert not tab._engine.slots and "cover_logo" not in tab._data()
        tab._set_template((PROFILES / "boxes" / "mvs" / "template.png").read_bytes())
        assert not tab._save() and "needs a spine" in dialogs[0]
        tab._btn_add["spine"].invoke()
        assert tab._save() and (tab.root / "boxes" / "my_profile").is_dir()

    def test_cancel_new(self, tab):
        tab.load_profile(tab.root / "boxes" / "mvs" / "profile.json")
        tab.new_type = None
        tab._new()
        assert tab._form["name"].get() == "mvs" and tab._engine.find("spine")

    @pytest.mark.parametrize("text, value", [("box", "box"), ("disc", "disc"), ("Cancel", None)])
    def test_the_question_about_the_type(self, app, text, value):
        from gui.widgets import TypeQuestion
        question = TypeQuestion(app._designer_tab._parent)
        app.after(50, question.buttons[text].invoke)
        assert question.answer() == value

    def test_a_copy_of_a_disc_is_a_disc(self, tab, tmp_path, monkeypatch):
        import gui.designer_tab as module
        monkeypatch.setattr(module, "_PROFILES", tmp_path)
        tab.load_profile(PROFILES / "discs" / "cd-disc" / "profile.json")
        tab._form["name"].set("mine")
        assert tab._save()
        new = ProfileRegistry(tmp_path).load().get("mine")
        assert new.kind == "disc" and new.root == tmp_path / "discs" / "mine" and new.mask_path.is_file()

    def test_one_name_is_not_a_box_and_a_cartridge(self, tab, dialogs):
        tab.load_profile(PROFILES / "cartridges" / "snes-cart" / "profile.json")
        tab._form["name"].set("mvs")
        assert not tab._save() and "The box “mvs” already has this name" in dialogs[0]
        assert not (tab.root / "cartridges").exists()

    def test_the_two_types_are_separate_groups(self, app, tab):
        shutil.copytree(PROFILES / "cartridges" / "snes-cart", tab.root / "cartridges" / "snes-cart")
        app._control_tab.reload_profiles()
        tab._open()
        picker = app._control_tab._picker
        wait(app, lambda: picker._columns)
        assert [(label.cget("text"), len(tiles)) for label, tiles in picker._groups] == [
            ("3D boxes", 2), ("Cartridges", 1)]
        rows = [int(tile.grid_info()["row"]) for tile in picker._tiles.values()]
        assert rows[2] > max(rows[:2]) + 1   # the heading is between them
        picker.close()

    # ── Undo ─────────────────────────────────────────────────────────────────

    def test_undo_and_redo(self, tab, tmp_path, monkeypatch):
        tab.load_profile(PROFILES / "boxes" / "mvs" / "profile.json")
        states = [tab._state()]
        assert tab._btn_undo.cget("state") == "disabled"
        self.choose(monkeypatch, ASSETS / "template_arcade.png")
        for change in (lambda: tab._form["cover_fit"].set("crop"),
                       lambda: tab._slot_vars["top"]["max_h"].set("55"),
                       lambda: tab._engine.select("cover") or tab._prop_vars["x"].set("50"),
                       tab._load_template,
                       tab._fix_alpha):
            change()
            tab._commit()
            states.append(tab._state())
        assert states[4]["size"] == (665, 907) and states[4]["template"] != states[5]["template"]
        for state in states[-2::-1]:
            tab.undo()
            assert tab._state() == state
        assert not tab.dirty and tab._btn_undo.cget("state") == "disabled"
        tab.undo()
        for state in states[1:]:
            tab.redo()
            assert tab._state() == state
        tab.undo()
        tab._form["name"].set("other")
        tab._commit()
        assert tab._btn_redo.cget("state") == "disabled"   # another way was taken

    def test_a_drag_is_one_step(self, app, tab):
        tab.load_profile(PROFILES / "boxes" / "mvs" / "profile.json")
        before, e = tab._state(), tab._engine
        x, y = 400, 500
        e._lmb_down(tab.mouse.event(x, y))
        for i in range(8):
            e._lmb_move(tab.mouse.event(x + 4 * i, y))
            app.update()
            time.sleep(.06)
        assert len(tab._history) == 1
        e._lmb_up(None)
        tab.undo()
        assert tab._state() == before and len(tab._history) == 2

    def test_keyboard(self, app, tab):
        tab.load_profile(PROFILES / "boxes" / "mvs" / "profile.json")
        tab._form["name"].set("other")
        tab._canvas.focus_force()
        app.update()
        tab._canvas.event_generate("<Control-z>")
        assert tab._form["name"].get() == "mvs"
        tab._canvas.event_generate("<Control-y>")
        assert tab._form["name"].get() == "other"

    # ── Finished box ─────────────────────────────────────────────────────────

    def test_the_box_follows_the_drawing(self, app, tab, monkeypatch):
        tab.load_profile(PROFILES / "boxes" / "mvs" / "profile.json")
        first = self.drawn(app, tab).tobytes()
        tab._form["spine_darken"].set("0")
        second = self.drawn(app, tab).tobytes()
        assert second != first
        tab._engine.select("game")   # sample logos appear in the spaces
        third = self.drawn(app, tab).tobytes()
        assert third != second
        self.choose(monkeypatch, ASSETS / "cover.webp")
        tab._choose_cover()
        assert self.drawn(app, tab).tobytes() != third
        assert "Cover: cover" in tab._btn_cover.cget("text")
        tab._use_cover(None)

    def test_what_is_missing_is_said(self, app, tab):
        assert self.drawn(app, tab) is None
        for kind in ("spine", "cover"):
            tab._engine.add_object(kind)
        self.drawn(app, tab)
        assert "template" in tab._box._message.cget("text")
        tab._form["spine_darken"].set("dark")
        self.drawn(app, tab)
        assert "Spine darken" in tab._box._message.cget("text")

    def test_corners_in_the_wrong_place(self, app, tab):
        tab.load_profile(tab.root / "boxes" / "mvs" / "profile.json")
        cover = tab._engine.find("cover")
        cover["quad"]["tr"], cover["quad"]["br"] = cover["quad"]["br"], cover["quad"]["tr"]
        self.drawn(app, tab)
        assert "two corners of the cover" in tab._box._message.cget("text")

    # ── Save ─────────────────────────────────────────────────────────────────

    def test_the_real_height_is_kept_and_can_change(self, app, tab, dialogs):
        file   = tab.root / "boxes" / "mvs" / "profile.json"
        height = lambda: ProfileRegistry(tab.root).load().get("mvs").geometry.real_height
        tab.load_profile(file)
        assert tab._save() and height() == 222
        tab._form["real_height"].set("200,5")
        assert tab.dirty and tab._save() and height() == 200.5
        tab._form["real_height"].set("")
        assert tab._save() and height() is None

    def test_save(self, app, tab, dialogs):
        file = tab.root / "boxes" / "mvs" / "profile.json"
        tab.load_profile(file)
        tab._form["cover_fit"].set("crop")
        assert tab.dirty and app._status_label.cget("text") == "⚠ Not saved"
        assert tab._save() and not dialogs   # its own file: no question
        assert app._status_label.cget("text") == "✔ Saved" and app._active_tab == "Designer"
        assert ProfileRegistry(tab.root).load().get("mvs").geometry.cover_fit == "crop"
        assert app._control_tab._profiles_map["mvs"].geometry.cover_fit == "crop"
        tab.undo()
        assert tab.dirty
        tab.redo()
        assert not tab.dirty

    def test_save_as_another_profile(self, app, tab, dialogs, monkeypatch):
        from tkinter import messagebox
        assets = tab.root / "boxes" / "mvs" / "assets"
        assets.mkdir(exist_ok=True)
        shutil.copy(ASSETS / "logo_top.png", assets)
        tab.load_profile(tab.root / "boxes" / "mvs" / "profile.json")
        for bad in ("", "../out", "a b"):
            tab._form["name"].set(bad)
            assert not tab._save()
        assert len(dialogs) == 3 and sorted(f.name for f in (tab.root / "boxes").iterdir()) == ["cd", "mvs"]
        old = (tab.root / "boxes" / "cd" / "profile.json").read_bytes()
        monkeypatch.setattr(messagebox, "askyesno", lambda title, text: dialogs.append(text))   # No
        tab._form["name"].set("cd")
        assert not tab._save() and "already exists" in dialogs[-1]
        assert (tab.root / "boxes" / "cd" / "profile.json").read_bytes() == old
        tab._form["name"].set("mine")
        tab._use_in_control()
        assert app._active_tab == "Control" and app._control_tab._form.profile.get() == "mine"
        assert (tab.root / "boxes" / "mine" / "template.png").read_bytes() == \
            (tab.root / "boxes" / "mvs" / "template.png").read_bytes()
        assert (tab.root / "boxes" / "mine" / "assets" / "logo_top.png").is_file()

    def test_question_before_losing_changes(self, app, tab, answer):
        tab.load_profile(tab.root / "boxes" / "mvs" / "profile.json")
        assert tab.confirm_discard() and not answer.asked
        tab._form["description"].set("changed")

        answer.value = None   # Cancel
        app._on_close()
        app.edit_profile(tab.root / "boxes" / "cd" / "profile.json")
        for action in (tab._new, tab._open, tab._import_profile):
            action()
        assert len(answer.asked) == 5 and answer.asked[0] == "mvs"
        assert tab._form["description"].get() == "changed"

        answer.value = False   # Don't save
        app.edit_profile(tab.root / "boxes" / "cd" / "profile.json")
        assert tab._form["name"].get() == "cd"
        assert "changed" not in (tab.root / "boxes" / "mvs" / "profile.json").read_text(encoding="utf-8")

        tab._form["description"].set("changed")
        answer.value = True   # Save
        tab._new()
        assert tab._form["name"].get() == "my_profile" and not tab.dirty
        assert "changed" in (tab.root / "boxes" / "cd" / "profile.json").read_text(encoding="utf-8")

    @pytest.mark.parametrize("text, value", [("Save", True), ("Don't save", False), ("Cancel", None)])
    def test_the_question(self, app, tab, monkeypatch, text, value):
        import gui.designer_tab as designer
        real, answers = designer.SaveQuestion, []

        def ask(parent, name):
            question = real(parent, name)
            app.after(50, app._on_close)   # the X of the window: the question stays
            app.after(150, question.buttons[text].invoke)
            return SimpleNamespace(answer=lambda: answers.append(question.answer()) or answers[0])

        monkeypatch.setattr(designer, "SaveQuestion", ask)
        monkeypatch.setattr(tab, "_save", lambda: True)
        tab._form["name"].set("changed")
        assert tab.confirm_discard() is (value is not None)
        assert answers == [value] and app.winfo_exists()

    def test_narrow_window(self, app, tab):
        for width, stacked in ((1120, False), (400, True), (1120, False)):
            tab._bar.winfo_width = lambda w=width: w
            tab._view_var.set("Side by side")
            tab._show_view()
            tab._fit_centre()
            assert tab._stacked is stacked
            assert (int(tab._box.grid_info()["row"]) == 1) is stacked
        del tab._bar.winfo_width


class TestControl:

    @pytest.fixture
    def tab(self, app, tmp_path, monkeypatch):
        """The Control tab over two covers, a and b, and a copy of the mvs profile."""
        import gui.control_tab as ct
        tab = app._control_tab
        for name in ("covers", "marquees"):
            (tmp_path / name).mkdir()
        for name in ("a", "b"):
            shutil.copy(ASSETS / "cover.webp", tmp_path / "covers" / f"{name}.webp")
        for name in ("mvs", "cd"):
            shutil.copytree(PROFILES / "boxes" / name, tmp_path / "profiles" / "boxes" / name)
        monkeypatch.setattr(ct, "_PROFILES", tmp_path / "profiles")
        wait(app, lambda: not tab._preview_running)
        tab.reload_profiles(select="mvs")
        tab._covers_var.set(str(tmp_path / "covers"))
        tab._form.output.set(str(tmp_path / "out"))
        tab._marquees_var.set(str(tmp_path / "marquees"))
        tab._start_scan()
        wait(app, lambda: [c.name for c in tab._covers.marquees] == ["a.webp", "b.webp"])
        self.settle(app, tab)
        yield tab
        wait(app, lambda: not tab._rendering)
        self.settle(app, tab)
        for key, value in [("blur", "20"), ("spine_darken", "auto"), ("fit", "auto"), ("workers", "4"),
                           ("dry_run", False), ("skip_existing", False), ("art", "logo"),
                           ("missing_logo", "fallback")]:
            tab._saved[key].set(value)
        for var in tab._form.logos.values():
            var.set(True)
        tab._form.reset_rgb()

    @staticmethod
    def settle(app, tab):
        """Wait until the preview shows the current options."""
        wait(app, lambda: not (tab._timers or tab._preview_running or tab._preview_stale))

    @staticmethod
    def render(app, tab):
        tab._start_render()
        wait(app, lambda: not tab._rendering)

    def log(self, tab):
        return tab._bar.log_box.get("1.0", "end")

    # ── Preview ──────────────────────────────────────────────────────────────

    def test_preview_is_the_box_and_follows_the_options(self, app, tab, tmp_path):
        from PIL import Image
        self.render(app, tab)
        self.settle(app, tab)
        tab._request_preview()
        self.settle(app, tab)
        before = tab._preview.image
        tab._format_var.set("png")
        self.render(app, tab)
        tab._format_var.set("webp")
        assert Image.open(tmp_path / "out" / "a.png").tobytes() == before.tobytes()
        tab._form.art.set("empty")
        self.settle(app, tab)
        assert tab._preview.image.tobytes() != before.tobytes()

    def test_changes_during_a_preview_are_drawn_afterwards(self, app, tab):
        tab._start_preview()
        assert tab._preview_running
        tab._form.blur.set("50")
        assert tab._preview_stale
        old = tab._preview.image
        self.settle(app, tab)
        assert tab._preview.image is not old

    def test_preview_says_why_there_is_no_box(self, app, tab, tmp_path):
        (tmp_path / "covers" / "a.webp").write_bytes(b"not an image")
        tab._request_preview()
        self.settle(app, tab)
        assert tab._preview.image is None
        assert "not a supported image" in tab._preview._message.cget("text")
        tab._covers_var.set(str(tmp_path / "nowhere"))
        self.settle(app, tab)
        wait(app, lambda: "No covers" in tab._preview._message.cget("text"))

    # ── Covers ───────────────────────────────────────────────────────────────

    def test_typing_a_path_does_not_wait_for_the_folder(self, app, tab, tmp_path, monkeypatch):
        """Every key pressed listed the covers and froze the window."""
        import gui.control_tab as ct
        shutil.copy(ASSETS / "marquee.webp", tmp_path / "marquees" / "A.WEBP")
        calls, real = [], ct.scan_covers

        def slow(*args):
            calls.append(args)
            time.sleep(1)
            return real(*args)

        monkeypatch.setattr(ct, "scan_covers", slow)
        start = time.monotonic()
        for end in ("", "x", ""):
            tab._covers_var.set(str(tmp_path / "covers") + end)
        assert time.monotonic() - start < 0.9
        wait(app, lambda: tab._logo_rows["box"]["game"]["note"].cget("text") == "marquee: 1 of 2")
        assert len(calls) == 1

    def rows(self, tab):
        tree = tab._covers.tree
        return {iid: tree.set(iid, "note") for iid in tree.get_children()}

    def test_search_filters_and_notes(self, app, tab, tmp_path):
        shutil.copy(ASSETS / "marquee.webp", tmp_path / "marquees" / "b.webp")
        tab._start_scan()
        wait(app, lambda: self.rows(tab) == {"a.webp": "", "b.webp": "marquee"})
        tab._covers._choose_filter("No marquee 1")
        assert list(self.rows(tab)) == ["a.webp"]
        tab._covers._choose_filter("All 2")
        tab._covers._search.set("B")
        assert list(self.rows(tab)) == ["b.webp"]
        tab._covers._search.set("")
        self.settle(app, tab)

    def test_check_marks_the_small_covers_and_copies_them(self, app, tab, tmp_path, monkeypatch):
        from tkinter import filedialog
        from PIL import Image
        for name, size in (("a", (1190, 1688)), ("b", (85, 120))):
            Image.open(ASSETS / "cover.webp").resize(size).save(tmp_path / "covers" / f"{name}.webp")
        monkeypatch.setattr(filedialog, "askdirectory", lambda **_: str(tmp_path / "small"))
        tab._copy_small()
        wait(app, lambda: not tab._rendering)
        assert self.rows(tab) == {"a.webp": "", "b.webp": "small"}
        assert [f.name for f in (tmp_path / "small").iterdir()] == ["b.webp"]
        tab._covers._choose_filter("Small 1")
        assert list(self.rows(tab)) == ["b.webp"]
        tab._covers._choose_filter("All 2")
        tab._select_profile("cd")   # what is small depends on the profile
        assert self.rows(tab) == {"a.webp": "", "b.webp": ""}

    # ── Options ──────────────────────────────────────────────────────────────

    def test_every_option_reaches_the_pipeline(self, tab, tmp_path):
        tab._select_profile("cd")   # without plastic: it has the RGB tint
        options = tab._build_pipeline().options
        assert (options.cover_fit, options.spine_source, options.darken_alpha) == (None, None, None)
        undo    = []
        for var, value in [
            (tab._form.fit, "crop"), (tab._form.spine_source, "right"), (tab._form.darken, "7"),
            (tab._form.blur, "3"), (tab._form.opacity, "40"), (tab._warp_kernel_var, "catrom"),
            (tab._format_var, "png"), (tab._size_var, "75 %"), (tab._workers_var, "3"), (tab._names_var, "x.xml"),
            (tab._form.art, "empty"), (tab._form.missing, "title"), (tab._form.shadow, True),
            (tab._form.reflection, True), (tab._skip_var, True), (tab._dry_var, True),
            (tab._form.rgb[1], "0.50"),
        ]:
            undo.append((var, var.get()))
            var.set(value)
        o = tab._build_pipeline().options
        for var, old in undo:
            var.set(old)
        assert (o.cover_fit, o.spine_source, o.darken_alpha, o.blur_radius) == ("crop", "right", 7, 3)
        assert (o.template_opacity, o.warp_kernel, o.output_format, o.output_size, o.workers) == (
            .4, "catrom", "png", 75, 3)
        assert o.title_names == Path("x.xml") and o.rgb_matrix.split()[4] == "0.5000"
        assert o.no_spine and o.missing_logo == "title" and o.shadow and o.reflection and o.skip_existing and o.dry_run

    # ── The choices ──────────────────────────────────────────────────────────

    @staticmethod
    def active(tab, kind):
        """What reacts in the options of one type."""
        parts, rows = tab._art[kind], tab._logo_rows[kind]
        on = lambda part: any(w.cget("state") != "disabled" for w in part.winfo_children() if hasattr(w, "cget")
                              and type(w).__name__ in ("CTkButton", "CTkSwitch", "CTkSegmentedButton", "CTkSlider", "CTkEntry"))
        found = {name for name in ("top", "bottom") if on(rows[name]["line"])}
        found |= {"background"} if on(parts["sliders"][0]) else set()
        found |= {"missing"} if any(on(line) for line in parts["missing"].winfo_children()) else set()
        return found | ({"folder"} if on(tab._path_rows[{"box": "Spines", "cartridge": "Labels"}[kind]]) else set())

    def test_only_what_the_choice_uses_reacts(self, app, tab):
        form, reasons = tab._form, lambda: [tab._art["box"][part].reason.cget("text") for part in ("background", "logos")]
        assert self.active(tab, "box") == {"background", "top", "missing", "bottom"} and reasons() == ["", ""]
        form.art.set("picture")
        assert self.active(tab, "box") == {"folder"} and reasons() == ["only for Cover + logo"] * 2
        form.art.set("empty")
        assert self.active(tab, "box") == set()
        form.art.set("logo")
        form.logos["game"].set(False)
        assert self.active(tab, "box") == {"background", "top", "bottom"}
        form.logos["game"].set(True)
        assert self.active(tab, "box") == {"background", "top", "missing", "bottom"}

    def test_what_was_off_looks_as_before(self, app, tab):
        slider, entry = tab._art["box"]["sliders"][0].slider, tab._art["box"]["sliders"][0].entry
        look = lambda: (slider.cget("progress_color"), entry.cget("text_color"), entry.cget("state"))
        before = look()
        tab._form.art.set("empty")
        faded = look()
        tab._form.art.set("picture")   # off already
        tab._form.blur.set("35")
        assert look() == faded and not set(faded) & set(before)
        tab._form.art.set("logo")
        assert look() == before and entry.get() == "35"

    def test_a_plain_spine_has_no_background_options(self, app, tab):
        tab._select_profile("cd")
        assert self.active(tab, "box") == {"top", "missing", "bottom"}
        assert tab._art["box"]["background"].reason.cget("text") == "plain color in this profile"

    def test_the_fallback_logo_is_there_only_when_it_is_used(self, tab):
        line = tab._logo_rows["box"]["fallback"]["line"]
        assert line.winfo_manager()
        tab._form.missing.set("title")
        assert not line.winfo_manager()

    def test_my_spines(self, app, tab, tmp_path):
        """The window counts the pictures, points to them, and uses them only when they are chosen."""
        notes = lambda: [tab._art["box"][name].cget("text") for name in ("note", "warning")]
        (tmp_path / "spines").mkdir()
        shutil.copy(ASSETS / "marquee.webp", tmp_path / "spines" / "A.webp")
        before, folder = tab._preview.image.tobytes(), tab._art_vars["box"].get()
        tab._art_vars["box"].set(str(tmp_path / "spines"))
        try:
            self.settle(app, tab)
            wait(app, lambda: "1 of your pictures" in notes()[1])
            assert tab._preview.image.tobytes() == before
            tab._form.art.set("picture")
            assert notes() == ["Your pictures in the folder Spines: 1 of 2", "The other 1 get “Cover + logo”."]
            self.settle(app, tab)
            assert tab._preview.image.tobytes() != before
        finally:
            tab._art_vars["box"].set(folder)

    def test_slider_and_field_agree(self, app, tab):
        darken, var = tab._art["box"]["sliders"][1], tab._form.darken
        assert (var.get(), darken.entry.get()) == ("auto", "180")   # the default of the profile

        def write(text):
            darken.entry.delete(0, "end")
            darken.entry.insert(0, text)
            darken._typed()

        write("180")
        assert var.get() == "auto"
        write("90")
        assert var.get() == "90" and darken.slider.get() == 90
        write("999")
        assert var.get() == "90"
        darken._finish()
        assert darken.entry.get() == "90"
        darken._auto.invoke()
        assert (var.get(), darken.entry.get()) == ("auto", "180")

    def test_settings_are_kept(self, app, tab):
        import gui.config as config
        for key, var in tab._saved.items():
            if key.startswith("use_logo"):
                var.set(False)
        tab._form.art.set("picture")
        tab._form.missing.set("nothing")
        tab._form.rgb[0].set("1.25")
        tab._form.blur.set("33")
        tab.save_config()
        saved = config.load_config()
        tab._form.reset_rgb()
        for var in tab._form.logos.values():
            var.set(True)
        tab._form.art.set("logo")
        tab._form.blur.set("20")
        tab._restore_config()
        assert tab._form.rgb[0].get() == "1.25" and tab._form.blur.get() == "33"
        assert not any(v.get() for v in tab._form.logos.values())
        assert (tab._form.art.get(), tab._form.missing.get()) == ("picture", "nothing")
        assert saved["last_profile"] == "mvs"

    @pytest.mark.parametrize("old, off", [
        ({"no_spine": True},       {"art"}),
        ({"spine_art": False, "spine_title": True}, {"art", "missing_logo"}),
        ({"art": "?", "missing_logo": 5}, set()),
        ({"no_game_logo": True},   {"use_logo_game"}),
        ({"no_fixed_logos": True}, {"use_logo_top", "use_logo_bottom"}),
        ({"no_logos": True},       {"use_logo_top", "use_logo_game", "use_logo_bottom"}),
        ({"cover_fit": "stretch", "darken": "180", "no_spine": False}, set()),
    ])
    def test_settings_of_older_versions(self, app, tab, old, off):
        import gui.config as config
        config.save_config(old | {"last_profile": "mvs"})
        tab._restore_config()
        new = {"art": "logo", "missing_logo": "fallback", "use_logo_top": True, "use_logo_game": True, "use_logo_bottom": True}
        assert {k for k, usual in new.items() if tab._saved[k].get() != usual} == off
        assert tab._form.fit.get() == tab._form.darken.get() == "auto"

    # ── Logos and profiles ───────────────────────────────────────────────────

    def test_logos_are_saved_in_the_profile(self, app, tab, tmp_path, monkeypatch, dialogs):
        from tkinter import filedialog
        monkeypatch.setattr(filedialog, "askopenfilename", lambda **_: str(ASSETS / "marquee.webp"))
        assets, before = tmp_path / "profiles" / "boxes" / "mvs" / "assets", tab._preview.image.tobytes()
        for slot in ("top", "fallback", "bottom"):
            tab._change_logo(slot)
            assert tab._logo_rows["box"][slot]["button"].cget("text") == "Remove"
        assert {f.name for f in assets.glob("*.png")} == {"logo_top.png", "logo_game.png", "logo_bottom.png"}
        assert tab._build_pipeline().logo_paths["top"] == assets / "logo_top.png"
        self.settle(app, tab)
        with_logos = tab._preview.image.tobytes()
        assert with_logos != before

        tab._form.logos["top"].set(False)   # off is not removed
        assert list(tab._build_pipeline().logo_paths) == ["bottom"]
        tab._form.logos["top"].set(True)
        for var in tab._form.logos.values():
            var.set(False)
        self.settle(app, tab)
        assert tab._preview.image.tobytes() == before
        for var in tab._form.logos.values():
            var.set(True)
        for slot in ("top", "fallback", "bottom"):
            tab._change_logo(slot)
        assert not list(assets.glob("*.png")) and len(dialogs) == 3   # each removal asks

    @pytest.mark.parametrize("data", [b"not an image", (PROFILES / "boxes/mvs/template.png").read_bytes()[:5000]])
    def test_a_file_that_is_no_logo_is_refused(self, app, tab, tmp_path, monkeypatch, dialogs, data):
        from tkinter import filedialog
        (tmp_path / "bad.png").write_bytes(data)
        monkeypatch.setattr(filedialog, "askopenfilename", lambda **_: str(tmp_path / "bad.png"))
        tab._change_logo("top")
        assert "Cannot use this logo" in dialogs[0]
        assert tab._logo_rows["box"]["top"]["note"].cget("text") == "no logo yet"

    def test_choose_reload_and_edit_a_profile(self, app, tab, tmp_path):
        tab._open_picker("box")
        assert list(tab._picker._tiles) == ["cd", "mvs"]
        wait(app, lambda: set(tab._pictures) == {"cd", "mvs"})
        shutil.copytree(PROFILES / "boxes" / "dvd", tmp_path / "profiles" / "boxes" / "dvd")
        (tmp_path / "profiles" / "boxes" / "broken").mkdir()
        (tmp_path / "profiles" / "boxes" / "broken" / "profile.json").write_text("{}")
        tab._picker.reload()
        assert list(tab._picker._tiles) == ["cd", "dvd", "mvs"] and "broken" in tab._skipped
        tab._picker._tiles["dvd"].invoke()
        assert tab._form.profile.get() == "dvd" and not tab._picker.winfo_exists()
        tab._open_picker("box")
        tab._edit_profile()
        assert app._active_tab == "Designer" and app._designer_tab._form["name"].get() == "dvd"
        app._switch_tab("Control")

    # ── Boxes and cartridges ─────────────────────────────────────────────────

    @pytest.fixture
    def both(self, app, tab, tmp_path):
        """Boxes and cartridges are on; the window shows the cartridge."""
        for name in ("snes-cart", "nes-cart"):
            shutil.copytree(PROFILES / "cartridges" / name, tmp_path / "profiles" / "cartridges" / name)
        tab.reload_profiles(select="nes-cart")
        tab._form.output.set(str(tmp_path / "carts"))
        self.settle(app, tab)
        yield tab
        tab._forms["cartridge"].make.set(False)
        tab._forms["box"].make.set(True)
        tab._forms["cartridge"].blur.set("20")
        tab._forms["cartridge"].art.set("logo")
        tab._art_vars["cartridge"].set("")
        tab._show_kind("box")

    def test_each_type_has_its_profile_and_options(self, app, both):
        tab = both
        assert (tab._kind, tab._profile.name) == ("cartridge", "nes-cart")
        assert tab._bar.head.cget("text") == "2 covers: 2 boxes, 2 cartridges"
        assert not tab._right["box"].winfo_ismapped() and tab._path_rows["Labels"].winfo_manager()
        assert not tab._path_rows["Spines"].winfo_manager()
        assert set(tab._logo_rows["cartridge"]) == {"top", "game", "fallback", "bottom"}
        tab._form.blur.set("44")
        tab._show_kind("box")
        self.settle(app, tab)
        assert tab._profile.name == "mvs" and tab._form.blur.get() == "20"
        assert tab._right["box"].winfo_ismapped() and not tab._path_rows["Labels"].winfo_manager()
        assert tab._path_rows["Spines"].winfo_manager() and tab._build_pipeline().art_dir.name == "spines"
        assert tab._path_rows["Outputbox"].winfo_manager() and not tab._path_rows["Outputcartridge"].winfo_manager()
        cart = tab._build_pipeline(tab._forms["cartridge"])
        assert (cart.options.blur_radius, tab._build_pipeline().options.blur_radius) == (44, 20)
        assert set(cart.logo_paths) == {"top", "bottom"} and cart.options.missing_logo == "title"
        assert tab._build_pipeline().options.missing_logo == "fallback"

    def test_the_cover_on_the_label(self, app, both):
        """The top and bottom logos stay; the marquee and the title do not."""
        tab = both
        tab._form.art.set("cover")
        assert self.active(tab, "cartridge") == {"top", "bottom"}
        assert tab._logo_rows["cartridge"]["game"]["note"].cget("text") == "only for Cover + logo"
        options = tab._build_pipeline().options
        assert options.art == "cover" and not options.no_spine

    def test_the_disc_has_its_own_options(self, app, both, tmp_path):
        tab = both
        shutil.copytree(PROFILES / "discs" / "cd-disc", tmp_path / "profiles" / "discs" / "cd-disc")
        (tmp_path / "art").mkdir()
        tab.reload_profiles(select="cd-disc")
        tab._art_vars["disc"].set(str(tmp_path / "art"))
        tab._form.output.set(str(tmp_path / "discs"))
        try:
            self.settle(app, tab)
            assert tab._bar.head.cget("text") == "2 covers: 2 boxes, 2 cartridges, 2 discs"
            assert tab._path_rows["Disc art"].winfo_manager() and not tab._path_rows["Labels"].winfo_manager()
            disc, cart = tab._build_pipeline(), tab._build_pipeline(tab._forms["cartridge"])
            assert disc.art_dir == tmp_path / "art" and cart.art_dir != disc.art_dir
            assert disc.options.missing_logo == "fallback" and set(tab._logo_rows["disc"]) == {"top", "game", "fallback", "bottom"}
            self.render(app, tab)
            assert (tmp_path / "discs" / "a.webp").is_file()
            assert tab._bar.head.cget("text") == "2 boxes, 2 cartridges, 2 discs ready"
        finally:
            tab._forms["disc"].make.set(False)
            tab._art_vars["disc"].set("")
            tab._show_kind("cartridge")

    def test_color_of_the_plastic(self, app, both, tmp_path, monkeypatch):
        import gui.widgets as widgets
        tab, form, asked = both, both._form, []
        parts, own = tab._colors["cartridge"], tab._profile.geometry.plastic_color
        field = parts["field"]
        asks  = lambda: tab._build_pipeline().options.plastic_color
        assert field.color == own == field.swatch.cget("fg_color") and asks() is None
        for answer in ("#c02020", None):   # None: the user closed the window
            monkeypatch.setattr(widgets.colorchooser, "askcolor",
                                lambda color, **_: asked.append(color) or (None, answer))
            field.swatch.invoke()
            assert field.color == "#c02020" == asks()
        assert asked == [own, "#c02020"]
        field.entry.delete(0, "end")
        field.entry.insert(0, "20c020")     # typed without "#"
        field._typed()
        assert field.entry.get() == "20c020" and field.color == "#20c020" == asks()
        form.plastic.set("20c0")            # not complete
        assert field.color is None
        with pytest.raises(ValueError, match="plastic_color"):
            tab._build_pipeline()
        field.auto.invoke()
        assert field.color == own == field.entry.get()
        field._typed()
        assert form.plastic.get() == "auto"
        form.plastic.set("#c02020")
        tab._select_profile("snes-cart")    # a different cartridge has its own color
        assert form.plastic.get() == "auto" and field.color == tab._profile.geometry.plastic_color

    def test_favorite_colors(self, app, both):
        """One list for all types; the star adds the color or removes it."""
        import gui.config as config
        tab, form = both, both._form
        field, box = tab._colors["cartridge"]["field"], tab._colors["box"]["field"]
        try:
            for color in ("#C02020", "#20c020"):
                form.plastic.set(color)
                field.star.invoke()
            assert list(field.squares) == list(box.squares) == ["#c02020", "#20c020"]
            assert field._list.winfo_manager()
            tab.save_config()
            assert config.load_config()["favorite_colors"] == "#c02020 #20c020"
            tab._select_profile("snes-cart")    # the color goes back to auto, the favorites stay
            field.squares["#c02020"].invoke()
            assert field.color == "#c02020" == tab._build_pipeline().options.plastic_color
            assert field.squares["#c02020"].cget("border_width") > field.squares["#20c020"].cget("border_width")
            field.star.invoke()
            assert list(box.squares) == ["#20c020"] and field.color == "#c02020"
            form.plastic.set("20c0")            # not complete
            assert field.star.cget("state") == "disabled"
            tab._favorites_var.set("red #12 #ABCDEF #abcdef")   # a file changed by hand
            assert list(field.squares) == ["#abcdef"]
        finally:
            tab._favorites_var.set("")
            form.plastic.set("auto")
        assert not field.squares and not field._list.winfo_manager()

    def test_a_profile_has_one_color_option(self, app, tab, tmp_path):
        """The color of the plastic, or the RGB tint when the template has its own colors."""
        shutil.copytree(PROFILES / "boxes" / "dvd", tmp_path / "profiles" / "boxes" / "dvd", dirs_exist_ok=True)
        tab.reload_profiles()
        parts = tab._colors["box"]
        shown = lambda: [name for name in ("plastic", "tint") if parts[name].winfo_manager()]
        form  = tab._forms["box"]
        tab._select_profile("cd")
        form.rgb[0].set("1.50")
        assert shown() == ["tint"] and tab._build_pipeline().options.rgb_matrix
        tab._select_profile("dvd")
        form.plastic.set("#f0f0f0")
        options = tab._build_pipeline().options
        assert shown() == ["plastic"] and options.plastic_color == "#f0f0f0" and options.rgb_matrix is None
        tab._select_profile("cd")
        form.plastic.set("#f0f0f0")
        options = tab._build_pipeline().options
        assert shown() == ["tint"] and options.plastic_color is None and options.rgb_matrix
        form.plastic.set("auto")
        form.reset_rgb()

    def test_the_picker_shows_one_type(self, app, both):
        tab = both
        tab._open_picker("cartridge")
        assert list(tab._picker._tiles) == ["nes-cart", "snes-cart"]
        tab._picker._tiles["snes-cart"].invoke()
        assert tab._forms["cartridge"].profile.get() == "snes-cart" and tab._forms["box"].profile.get() == "mvs"
        tab._open_picker("box")
        assert list(tab._picker._tiles) == ["cd", "mvs"] and tab._kind == "box"
        tab._picker.close()

    def test_both_types_in_one_batch(self, app, both, tmp_path):
        tab, seen = both, []
        show = tab._bar.set_progress
        tab._bar.set_progress = lambda done, total: (seen.append((done, total)), show(done, total))
        try:
            self.render(app, tab)
        finally:
            del tab._bar.set_progress
        for folder in ("out", "carts"):
            assert sorted(f.name for f in (tmp_path / folder).iterdir()) == ["a.webp", "b.webp"]
        assert (tmp_path / "out" / "a.webp").read_bytes() != (tmp_path / "carts" / "a.webp").read_bytes()
        assert seen == [(1, 4), (2, 4), (3, 4), (4, 4)]
        assert tab._bar.head.cget("text") == "2 boxes, 2 cartridges ready"
        assert "a [3D box]" in self.log(tab) and "a [Cartridge]" in self.log(tab)

        tab._forms["box"].make.set(False)
        assert tab._bar.head.cget("text") == "2 covers: 2 cartridges"
        shutil.rmtree(tmp_path / "out")
        self.render(app, tab)
        assert not (tmp_path / "out").exists() and tab._bar.head.cget("text") == "2 ready"

    def test_retry_only_the_type_that_failed(self, app, both, tmp_path):
        tab, labels = both, tmp_path / "labels"
        labels.mkdir()
        (labels / "a.webp").write_bytes(b"not an image")
        tab._art_vars["cartridge"].set(str(labels))
        tab._forms["cartridge"].art.set("picture")
        self.render(app, tab)
        assert list(tab._failed) == [("cartridge", "a")] and self.rows(tab)["a.webp"] == "failed"
        (labels / "a.webp").unlink()
        shutil.rmtree(tmp_path / "out")
        tab._bar.btn_retry.invoke()
        wait(app, lambda: not tab._rendering)
        assert (tmp_path / "carts" / "a.webp").is_file() and not (tmp_path / "out").exists()
        assert self.rows(tab)["a.webp"] == "✓"

    def test_a_batch_that_cannot_be_made_is_refused(self, app, both, tmp_path, dialogs):
        tab = both
        tab._form.output.set(str(tmp_path / "x" / ".." / "out"))
        tab._start_render()
        for form in tab._forms.values():
            form.make.set(False)
        tab._start_render()
        assert not tab._rendering and "different output folder" in dialogs[0] and "Turn on" in dialogs[1]
        assert tab._bar.head.cget("text") == "2 covers: nothing to make"

    def test_the_settings_of_each_type_are_kept(self, app, both):
        import gui.config as config
        tab, form = both, both._form
        form.blur.set("7")
        form.plastic.set("#c02020")
        tab.save_config()
        saved = config.load_config()
        assert (saved["cartridge_last_profile"], saved["last_profile"], saved["shown_type"]) == (
            "nes-cart", "mvs", "cartridge")
        form.blur.set("20")
        form.plastic.set("auto")
        tab._forms["cartridge"].make.set(False)
        tab._restore_config()
        assert form.blur.get() == "7" and form.plastic.get() == "#c02020" and form.make.get()
        assert tab._forms["box"].blur.get() == "20"
        form.plastic.set("auto")

    def test_covers_copied_while_the_window_is_open(self, app, tab, tmp_path):
        """They appear when the user comes back to the window; what was chosen stays."""
        tab._covers.tree.selection_set("b.webp")
        app.update()
        shutil.copy(ASSETS / "cover.webp", tmp_path / "covers" / "c.webp")
        app.event_generate("<FocusIn>")
        wait(app, lambda: len(tab._covers.marquees) == 3)
        assert tab._covers.selected.name == "b.webp"
        self.settle(app, tab)
        drawn = []
        tab._request_preview, real = lambda *_: drawn.append(1), tab._request_preview
        try:
            app.event_generate("<FocusIn>")   # nothing is new: nothing is drawn again
            wait(app, lambda: "scan" in tab._timers)
            wait(app, lambda: "scan" not in tab._timers)
            for _ in range(20):
                app.update()
                time.sleep(.01)
        finally:
            tab._request_preview = real
        tab._covers.tree.selection_set("a.webp")
        app.update()
        assert not drawn

    @pytest.mark.skipif(not sys.platform.startswith("linux"), reason="Tk already does this elsewhere")
    def test_select_all_and_paste(self, app, tab):
        field = next(w for w in tab._covers.winfo_children() if "entry" in str(w))
        field.insert(0, "old text")
        entry = field._entry
        app.clipboard_clear()
        app.clipboard_append("new")
        app.update()
        try:
            entry.focus_force()
            app.update()
            entry.event_generate("<Control-a>")
            assert entry.selection_get() == "old text"
            entry.event_generate("<Control-v>")
            assert entry.get() == "new"
        finally:
            entry.delete(0, "end")
            app.focus_force()

    def test_open_output(self, app, tab, tmp_path, monkeypatch):
        """The file manager must not get the libraries of the executable."""
        import gui.widgets as ct
        calls, errors = [], []
        monkeypatch.setattr(ct.platform, "system", lambda: "Linux")
        monkeypatch.setattr(ct.messagebox, "showerror", lambda _title, text: errors.append(text))
        monkeypatch.setattr(ct.subprocess, "run", lambda args, **options: calls.append((args, options["env"])))
        monkeypatch.setattr(sys, "frozen", True, raising=False)
        for name, value in {"LD_LIBRARY_PATH": "/bundle", "LD_LIBRARY_PATH_ORIG": "/mine",
                            "MAGICK_CONFIGURE_PATH": "/bundle/imagemagick"}.items():
            monkeypatch.setenv(name, value)
        (tmp_path / "out").mkdir()
        tab._last_output.clear()
        tab._bar.open_folder()
        wait(app, lambda: calls)
        (args, env), = calls
        assert args == ["xdg-open", str((tmp_path / "out").resolve())]
        assert env["LD_LIBRARY_PATH"] == "/mine" and not {"LD_LIBRARY_PATH_ORIG", "MAGICK_CONFIGURE_PATH"} & set(env)

        def broken(*_args, **_options):
            raise ct.subprocess.CalledProcessError(4, "xdg-open")
        monkeypatch.setattr(ct.subprocess, "run", broken)
        tab._bar.open_folder()
        wait(app, lambda: errors)
        assert "Cannot open the folder" in errors[0]

    def test_a_path_opens_its_folder(self, app, tab, tmp_path, monkeypatch):
        """The button after "…": a folder opens itself, a file opens the folder with it."""
        import gui.widgets as widgets
        opened, told = [], []
        monkeypatch.setattr(widgets.platform, "system", lambda: "Linux")
        monkeypatch.setattr(widgets.subprocess, "run", lambda args, **_: opened.append(args[1]))
        monkeypatch.setattr(widgets.messagebox, "showinfo", lambda _title, text: told.append(text))

        def press(name):
            next(w for w in tab._path_rows[name].winfo_children() if hasattr(w, "invoke") and w.cget("image")).invoke()
        press("Covers")
        wait(app, lambda: opened == [str((tmp_path / "covers").resolve())])
        before = tab._names_var.get()
        try:
            tab._names_var.set(str(tmp_path / "covers" / "gamelist.xml"))
            press("Names list")
            wait(app, lambda: len(opened) == 2)
            assert opened[1] == opened[0]
            tab._names_var.set("")
            press("Names list")
            assert told == ["Select a file or a folder first."]
        finally:
            tab._names_var.set(before)
        monkeypatch.setattr(tab._forms["box"].output, "get", lambda: str(tmp_path / "not there"))
        press("Outputbox")
        assert "not found" in told[1] and len(opened) == 2

    # ── Batch ────────────────────────────────────────────────────────────────

    def test_render_from_the_window(self, app, tab, tmp_path):
        self.render(app, tab)
        assert sorted(f.name for f in (tmp_path / "out").iterdir()) == ["a.webp", "b.webp"]
        assert tab._bar.head.cget("text") == "2 ready"
        self.settle(app, tab)
        assert tab._preview._name_lbl.cget("text") == "a"   # again the one chosen in the list
        assert self.rows(tab) == {"a.webp": "✓", "b.webp": "✓"}
        tab._skip_var.set(True)
        self.render(app, tab)
        assert tab._bar.head.cget("text") == "2 skipped"

    def test_last_cover_and_the_end_arrive_together(self, app, tab, monkeypatch):
        """The preview then waited for ever to go back to the chosen cover."""
        monkeypatch.setattr(tab, "_poll_queue", lambda: None)
        tab._start_render()
        events = []
        while not events or events[-1]["type"] != "done":
            events.append(tab._queue.get(timeout=30))
        for event in events:
            tab._queue.put(event)
        type(tab)._poll_queue(tab)
        assert not tab._rendering
        self.settle(app, tab)
        assert tab._preview._name_lbl.cget("text") == "a"

    def test_retry_only_the_failed(self, app, tab, tmp_path):
        bad = tmp_path / "covers" / "sub" / "bad.webp"
        bad.parent.mkdir()
        bad.write_bytes(b"not an image")
        tab._start_scan()
        wait(app, lambda: len(tab._covers.marquees) == 3)
        self.render(app, tab)
        assert tab._bar.failed.cget("text") == "1 failed"
        assert "bad: not a supported image" in self.log(tab)
        assert self.rows(tab) == {"a.webp": "✓", "b.webp": "✓", "sub/bad.webp": "failed"}
        assert tab._bar.btn_retry.winfo_manager()

        shutil.copy(ASSETS / "cover.webp", bad)
        (tmp_path / "out" / "a.webp").unlink()
        tab._bar.btn_retry.invoke()
        wait(app, lambda: not tab._rendering)
        assert (tmp_path / "out" / "sub" / "bad.webp").is_file()
        assert not (tmp_path / "out" / "a.webp").exists()
        assert set(self.rows(tab).values()) == {"✓"} and not tab._bar.btn_retry.winfo_manager()
        assert not [label for label in tab._covers._labels if "Failed" in label]

    def test_the_list_shows_all_covers_when_the_last_failed_one_is_ready(self, app, tab):
        covers = list(tab._covers.marquees)
        tab._covers.set_result(covers[0], "error")
        tab._covers._choose_filter("Failed 1")
        assert len(tab._covers.tree.get_children()) == 1
        tab._covers.set_result(covers[0], "success")
        assert len(tab._covers.tree.get_children()) == len(covers) > 1
        tab._covers.clear_results()

    def test_render_this_cover(self, app, tab, tmp_path):
        """Only the chosen cover, for each type that is on, also when "Skip existing" would keep it."""
        out  = tmp_path / "out"
        good = (tmp_path / "covers" / "b.webp").read_bytes()
        (tmp_path / "covers" / "b.webp").write_bytes(b"not an image")
        self.render(app, tab)
        self.settle(app, tab)
        (out / "a.webp").write_bytes(b"old")
        tab._skip_var.set(True)
        assert tab._covers.selected == Path("a.webp")
        tab._preview.btn_render.invoke()
        assert tab._rendering and tab._preview.btn_render.cget("state") == "disabled"
        wait(app, lambda: not tab._rendering)
        assert tab._preview.btn_render.cget("state") == "normal"
        assert (out / "a.webp").read_bytes() != b"old" and tab._bar.head.cget("text") == "1 ready"
        assert self.rows(tab) == {"a.webp": "✓", "b.webp": "failed"}
        # The cover that failed before can still be retried
        (tmp_path / "covers" / "b.webp").write_bytes(good)
        assert tab._bar.btn_retry.winfo_manager()
        tab._bar.btn_retry.invoke()
        wait(app, lambda: not tab._rendering)
        assert (out / "b.webp").is_file() and not tab._bar.btn_retry.winfo_manager()

    def test_cancel(self, app, tab):
        tab._workers_var.set("1")
        tab._start_render()
        tab._cancel_render()
        wait(app, lambda: not tab._rendering)
        assert "cancelled" in tab._bar.note.cget("text")

    def test_reason_reaches_the_user_when_the_batch_cannot_start(self, app, tab, dialogs):
        tab._form.output.set(tab._covers_var.get())
        self.render(app, tab)
        assert "outside the covers directory" in self.log(tab)
        tab._form.output.set(" ")
        tab._start_render()
        assert not tab._rendering and dialogs == ["Output directory cannot be empty."]

    def test_a_question_before_files_of_the_user_are_replaced(self, app, tab, replace, tmp_path, monkeypatch):
        marquee = tmp_path / "marquees" / "a.webp"
        shutil.copy(ASSETS / "marquee.webp", marquee)
        before = marquee.read_bytes()
        tab._form.output.set(str(tmp_path / "marquees"))
        tab._start_render()
        assert not tab._rendering and replace.asked == ["marquees"] and marquee.read_bytes() == before
        tab._dry_var.set(True)   # writes nothing: no question
        self.render(app, tab)
        assert len(replace.asked) == 1 and marquee.read_bytes() == before
        tab._dry_var.set(False)
        replace.value = True
        self.render(app, tab)
        assert len(replace.asked) == 2 and marquee.read_bytes() != before
        # Also a folder that this type does not use
        replace.value = None
        monkeypatch.setitem(tab.inputs, "discs", tkinter.StringVar(value=str(tmp_path / "discs")))
        tab._form.output.set(str(tmp_path / "discs"))
        tab._start_render()
        assert not tab._rendering and replace.asked[-1] == "discs"

    def test_the_question_cancels_by_default(self, app, tab, tmp_path):
        from gui.widgets import ReplaceQuestion

        def answer(act):
            question = ReplaceQuestion(tab._parent, "marquees", tmp_path)
            app.after(100, lambda: act(question))
            late = app.after(5000, lambda: question._close("late"))
            try:
                return question.answer()
            finally:
                app.after_cancel(late)
        assert answer(lambda q: q.event_generate("<Return>")) is None
        assert answer(lambda q: q.event_generate("<Escape>")) is None
        assert answer(lambda q: q.buttons["Cancel"].invoke()) is None
        assert answer(lambda q: q.buttons["Replace"].invoke()) is True

    def test_the_old_name_of_the_output_folder(self, tab, tmp_path, monkeypatch):
        import gui.control_tab as ct
        monkeypatch.setattr(ct, "_DATA", tmp_path)
        old = tmp_path / "output" / "converted"
        old.mkdir(parents=True)
        output = tab._forms["box"].output
        for saved, exists, wanted in ((old, True, old), (old, False, old.with_name("3dboxes")),
                                      (tmp_path / "converted", False, tmp_path / "converted")):
            if not exists and old.exists():
                old.rmdir()
            monkeypatch.setattr(ct, "load_config", lambda: {"output_dir": str(saved)})
            tab._restore_config()
            assert output.get() == str(wanted)

    def test_closing_during_a_render_asks_and_stops_it(self, app, tab, monkeypatch):
        """The batch went on to the end without a window."""
        from tkinter import messagebox
        closed = []
        monkeypatch.setattr(app, "destroy", lambda: closed.append(True))
        tab._start_render()
        monkeypatch.setattr(messagebox, "askyesno", lambda *_: False)
        app._on_close()
        assert not closed and not tab._cancel_event.is_set()
        monkeypatch.setattr(messagebox, "askyesno", lambda *_: True)
        app._on_close()
        assert closed and tab._cancel_event.is_set()
        wait(app, lambda: not tab._rendering)

    def test_the_program_waits_for_a_box_being_drawn(self, app, tab):
        """Ending it with ImageMagick at work crashed: the library was already closed."""
        import threading
        tab._start_preview()
        drawing = [t for t in threading.enumerate() if "run" in t.name]
        assert drawing and not any(t.daemon for t in drawing)

    def test_the_log_is_saved(self, app, tab, tmp_path, monkeypatch, dialogs):
        from tkinter import filedialog
        self.render(app, tab)
        before, asked = self.log(tab), []
        for answer in ("", str(tmp_path / "log.txt"), str(tmp_path / "missing" / "log.txt")):
            monkeypatch.setattr(filedialog, "asksaveasfilename", lambda **kw: asked.append(kw) or answer)
            tab._bar.save_log()
            if not answer:
                assert self.log(tab) == before   # the user closed the dialog
        saved = (tmp_path / "log.txt").read_text(encoding="utf-8")
        assert saved.startswith(f"box3d v{version}") and before.strip() in saved
        assert "Log saved" in self.log(tab) and len(dialogs) == 1
        assert asked[0]["initialfile"].endswith(".txt")

    def test_time_elapsed_and_left(self, app, tab, monkeypatch):
        import gui.batch_panel as ct
        assert [ct.clock(s) for s in (0, 12.9, 75, 3725)] == ["0:00", "0:12", "1:15", "1:02:05"]
        monkeypatch.setattr(tab._bar, "started", 100.0)
        monkeypatch.setattr(ct.time, "monotonic", lambda: 130.0)
        monkeypatch.setattr(tab._bar, "progress", (10, 40))
        tab._bar.show_time()
        assert tab._bar.note.cget("text") == "0:30  ·  about 1:30 left"

    def test_window_size_is_remembered(self, app, monkeypatch):
        import gui.config as config
        monkeypatch.setattr(app, "destroy", lambda: None)
        app.geometry("1200x700")
        wait(app, lambda: app.winfo_width() == 1200)
        app._on_close()
        assert config.load_config()["window_size"] == "1200x700"
        asked = []
        monkeypatch.setattr(app, "geometry", asked.append)
        monkeypatch.setattr(app, "winfo_screenwidth",  lambda: 1920)
        monkeypatch.setattr(app, "winfo_screenheight", lambda: 1080)
        app._restore_size()
        config.save_config({"window_size": "99999x99999"})
        app._restore_size()
        config.save_config({"window_size": "broken"})
        app._restore_size()
        assert asked == ["1200x700", "1920x1080", "1360x820"]

    @pytest.mark.parametrize("text, settings", [
        ('["a list"]', {}), ("{", {}), ('{"a": null, "b": [1], "c": {}, "d": "x", "e": 0, "f": false}',
                                        {"d": "x", "e": 0, "f": False})])
    def test_a_damaged_file_does_not_stop_the_window(self, tmp_path, monkeypatch, text, settings):
        import gui.config as config
        monkeypatch.setattr(config, "_CONFIG_PATH", tmp_path / "gui_config.json")
        config._CONFIG_PATH.write_text(text, encoding="utf-8")
        assert config.load_config() == settings

    def test_a_field_with_a_slider_ignores_what_is_no_number(self, app):
        field = app._control_tab._form.blur
        for text in ("nan", "inf", "x"):
            field.set(text)      # an error in here goes to the test
        field.set("20")

    def test_a_failed_write_keeps_the_settings(self, monkeypatch):
        import gui.config as config
        config.save_config({"window_size": "1200x700"})
        monkeypatch.setattr(Path, "replace", lambda self, target: (_ for _ in ()).throw(OSError("disk full")))
        config.save_config({"window_size": "1x1"})
        assert config.load_config() == {"window_size": "1200x700"}


class TestIconAndMenu:

    @pytest.fixture
    def program(self, app, tmp_path, monkeypatch):
        """box3d as one file on Linux, in a folder with characters that the menu must not misread."""
        import gui.config as config
        old = config.load_config()
        config.save_config({k: v for k, v in old.items() if k != "menu_entry"})
        file = tmp_path / 'my "games" $1 100%' / "box3d-gui-linux-x64"
        file.parent.mkdir()
        file.write_text("#!/bin/sh\n")
        monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "share"))
        monkeypatch.setattr(sys, "platform", "linux")
        monkeypatch.setattr(sys, "frozen", True, raising=False)
        monkeypatch.setattr(sys, "executable", str(file))
        yield file
        config.save_config(old)

    @pytest.fixture
    def answer(self, monkeypatch):
        import gui.app as module
        box = SimpleNamespace(value=True, asked=0)

        def ask(parent):
            box.asked += 1
            return SimpleNamespace(answer=lambda: box.value)
        monkeypatch.setattr(module, "MenuQuestion", ask)
        return box

    def test_the_window_has_the_icon_and_the_class_of_the_menu_entry(self, app):
        from gui.menu_entry import WM_CLASS
        assert app.winfo_class() == WM_CLASS

    def test_the_icon_has_all_sizes_for_windows(self):
        from PIL import Image
        with Image.open(ROOT / "gui" / "icon.ico") as icon:
            assert {16, 24, 32, 48, 256} <= {w for w, _h in icon.ico.sizes()}

    def test_yes_writes_the_entry_and_asks_only_once(self, app, program, answer):
        from gui import menu_entry
        app.offer_menu_entry()
        app.offer_menu_entry()
        assert answer.asked == 1
        text = menu_entry.entry_file().read_text()
        assert "StartupWMClass=Box3d" in text
        assert r'\\"games\\" \\$1 100%%/box3d-gui-linux-x64"' in text   # Exec
        assert Path(re.search("^Icon=(.+)$", text, re.M)[1]).read_bytes() == menu_entry.ICON.read_bytes()
        if shutil.which("desktop-file-validate"):
            subprocess.run(["desktop-file-validate", menu_entry.entry_file()], check=True)

    def test_no_writes_nothing_and_escape_asks_again(self, app, program, answer):
        from gui import menu_entry
        answer.value = None
        app.offer_menu_entry()
        answer.value = False
        app.offer_menu_entry()
        app.offer_menu_entry()
        assert answer.asked == 2
        assert not menu_entry.entry_file().exists()

    def test_the_entry_follows_the_program(self, app, program, answer):
        from gui import menu_entry
        app.offer_menu_entry()
        new = program.with_name("moved")
        program.rename(new)
        sys.executable = str(new)
        app.offer_menu_entry()
        assert "/moved" in menu_entry.entry_file().read_text()
        menu_entry.entry_file().unlink()        # the user removed it: it stays removed
        app.offer_menu_entry()
        assert answer.asked == 1 and not menu_entry.entry_file().exists()

    def test_only_the_linux_program_asks(self, app, program, answer, monkeypatch):
        monkeypatch.setattr(sys, "platform", "win32")
        app.offer_menu_entry()
        monkeypatch.setattr(sys, "platform", "linux")
        monkeypatch.delattr(sys, "frozen")
        app.offer_menu_entry()
        assert not answer.asked

    def test_an_error_is_shown(self, app, program, answer, dialogs, tmp_path):
        (tmp_path / "share").write_text("a file, not a folder")
        app.offer_menu_entry()
        assert "box3d.desktop" in dialogs[0]
        app.offer_menu_entry()
        assert answer.asked == 2   # it did not work: ask again

    def test_the_question_has_two_answers(self, app):
        from gui.widgets import MenuQuestion
        for text, value in (("Add", True), ("No", False)):
            question = MenuQuestion(app)
            app.after(50, question.buttons[text].invoke)
            assert question.answer() is value


class TestMix:

    settle = staticmethod(TestControl.settle)
    render = staticmethod(TestControl.render)

    @pytest.fixture
    def tab(self, app, tmp_path, monkeypatch):
        """The Mix tab over two covers; only "a" has a marquee and a screenshot."""
        import gui.control_tab as ct
        control, tab = app._control_tab, app._mix_tab
        for name in ("covers", "marquees", "screens"):
            (tmp_path / name).mkdir()
        for name in ("a", "b"):
            shutil.copy(ASSETS / "cover.webp", tmp_path / "covers" / f"{name}.webp")
        shutil.copy(ASSETS / "marquee.webp", tmp_path / "marquees" / "a.webp")
        shutil.copy(ASSETS / "cover.webp", tmp_path / "screens" / "a.webp")
        for name in ("snes", "cd", "snes-cart", "cd-disc"):
            shutil.copytree(ROOTS[name], tmp_path / "profiles" / ROOTS[name].parent.name / name)
        monkeypatch.setattr(ct, "_PROFILES", tmp_path / "profiles")
        wait(app, lambda: not control._preview_running)
        control.reload_profiles(select="snes")
        control._covers_var.set(str(tmp_path / "covers"))
        control._marquees_var.set(str(tmp_path / "marquees"))
        tab._screens_var.set(str(tmp_path / "screens"))
        tab._output_var.set(str(tmp_path / "out"))
        app._switch_tab("Mix")
        wait(app, lambda: tab._covers.screenshots.get(Path("a.webp")) == tmp_path / "screens" / "a.webp")
        self.settle(app, tab)
        yield tab
        wait(app, lambda: not tab._rendering)
        self.settle(app, tab)
        for var in (*tab._use.values(), tab._shadow_var, tab._frame_var):
            var.set(True)
        for var in (tab._skip_var, tab._dry_var):
            var.set(False)
        tab._format_var.set("webp")
        tab._workers_var.set("4")
        tab._media_var.set("Cartridge")
        app._switch_tab("Control")
        self.settle(app, tab)
        self.settle(app, control)

    def log(self, tab):
        return tab._bar.log_box.get("1.0", "end")

    def test_no_frame_without_a_screenshot(self, tab):
        shadow, frame = tab._effects
        assert frame.cget("state") == "normal"
        tab._use["screenshot"].set(False)
        assert (shadow.cget("state"), frame.cget("state")) == ("normal", "disabled")
        tab._use["screenshot"].set(True)
        assert frame.cget("state") == "normal"

    def test_list_and_counts(self, app, tab):
        tree = tab._covers.tree
        assert {i: tree.set(i, "note") for i in tree.get_children()} == {"a.webp": "", "b.webp": "no screenshot"}
        assert tab._covers._labels == ["All 2", "No screenshot 1", "No marquee 1"]
        tab._covers._choose_filter("No screenshot 1")
        assert tree.get_children() == ("b.webp",)
        tab._covers._choose_filter("All 2")
        assert tab._bar.head.cget("text") == "2 covers: 2 mixes"
        assert tab._notes["marquee"].cget("text") == tab._notes["screenshot"].cget("text") == "1 of 2 covers"
        assert "1 cover has no screenshot" in self.log(tab)

    def test_preview_follows_the_pieces_and_is_what_the_batch_makes(self, app, tab, tmp_path):
        from PIL import Image
        first = tab._preview.image
        assert first.size == (1440, 1080)
        tab._format_var.set("png")
        self.render(app, tab)
        assert Image.open(tmp_path / "out" / "a.png").tobytes() == first.tobytes()
        assert tab._bar.head.cget("text") == "2 ready"
        tab._size_var.set("50 %")
        self.settle(app, tab)
        assert tab._preview.image.size == (720, 540) and tab._bar.note.cget("text") == "720 × 540 px"
        tab._size_var.set("100 %")
        self.settle(app, tab)
        for var in (*tab._use.values(), tab._frame_var, tab._shadow_var):
            var.set(False)
            self.settle(app, tab)
            assert tab._preview.image.tobytes() != first.tobytes()
            var.set(True)

    def test_the_profiles_are_those_of_the_control_tab(self, app, tab):
        control = app._control_tab
        made    = control.form("disc").make.get()
        tab._media_var.set("Disc")
        assert tab._notes["media"].cget("textvariable") is not None
        tab._change("disc")
        assert list(control._picker._tiles) == ["cd-disc"]
        control._picker.close()
        tab._chosen("cd")
        assert control.form("box").profile.get() == "cd"
        assert control.form("disc").make.get() is made   # the Control tab makes what it made before
        self.settle(app, tab)
        before = tab._preview.image
        control.form("disc").plastic.set("#c02020")
        app._switch_tab("Control")
        app._switch_tab("Mix")
        self.settle(app, tab)
        assert tab._preview.image.tobytes() != before.tobytes()
        control.form("disc").plastic.set("auto")

    def test_nothing_to_draw(self, app, tab, dialogs):
        tab._use["box"].set(False)
        tab._use["media"].set(False)
        self.settle(app, tab)
        assert "Turn on" in tab._preview._message.cget("text")
        tab._start_render()
        assert not tab.busy and "Turn on" in dialogs[-1]

    @pytest.mark.parametrize("change, text", [
        (lambda app, tab: tab._workers_var.set("0"), "Workers"),
        (lambda app, tab: tab._output_var.set(" "), "Output directory cannot be empty"),
        (lambda app, tab: tab._output_var.set(app._control_tab.form("box").output.get()), "same names"),
    ])
    def test_wrong_options(self, app, tab, dialogs, change, text):
        change(app, tab)
        tab._start_render()
        assert not tab.busy and text in dialogs[-1]

    @pytest.mark.parametrize("folder", ["marquees", "screens"])
    def test_a_question_before_files_of_the_user_are_replaced(self, app, tab, replace, tmp_path, folder):
        tab._output_var.set(str(tmp_path / folder))
        tab._start_render()
        assert not tab.busy and replace.asked == [{"screens": "screenshots"}.get(folder, folder)]
        replace.value = True
        self.render(app, tab)
        assert tab._bar.head.cget("text") == "2 ready"

    def test_failed_covers_and_retry(self, app, tab, tmp_path):
        good = (tmp_path / "covers" / "b.webp").read_bytes()
        (tmp_path / "covers" / "b.webp").write_bytes(b"not an image")
        self.render(app, tab)
        assert tab._bar.head.cget("text") == "1 ready" and tab._bar.failed.cget("text") == "1 failed"
        assert tab._covers.tree.set("b.webp", "note") == "failed" and "not a supported image" in self.log(tab)
        (tmp_path / "covers" / "b.webp").write_bytes(good)
        tab._bar.btn_retry.invoke()
        wait(app, lambda: not tab._rendering)
        assert tab._bar.head.cget("text") == "1 ready" and not tab._bar.btn_retry.winfo_manager()
        assert (tmp_path / "out" / "b.webp").exists()

    def test_cancel_skip_and_dry_run(self, app, tab, tmp_path):
        tab._dry_var.set(True)
        self.render(app, tab)
        assert tab._bar.head.cget("text") == "2 dry run"
        tab._dry_var.set(False)
        tab._start_render()
        assert tab.busy
        tab._cancel_render()
        wait(app, lambda: not tab._rendering)
        assert "cancelled" in tab._bar.note.cget("text")
        for name in "ab":
            (tmp_path / "out" / f"{name}.webp").write_bytes(b"done")
        tab._skip_var.set(True)
        self.render(app, tab)
        assert tab._bar.head.cget("text") == "2 skipped"

    def test_render_this_cover(self, app, tab, tmp_path):
        tab._skip_var.set(True)
        (tmp_path / "out").mkdir()
        (tmp_path / "out" / "a.webp").write_bytes(b"old")
        tab._preview.btn_render.invoke()
        wait(app, lambda: not tab._rendering)
        assert (tmp_path / "out" / "a.webp").read_bytes() != b"old"
        assert tab._bar.head.cget("text") == "1 ready" and not (tmp_path / "out" / "b.webp").exists()

    def test_settings_are_kept(self, app, tab, tmp_path):
        import gui.config as config
        tab._media_var.set("Disc")
        tab._frame_var.set(False)
        tab.save_config()
        saved = config.load_config()
        assert saved["mix_media"] == "Disc" and saved["mix_frame"] is False
        assert saved["mix_screenshots_dir"] == str(tmp_path / "screens")
        tab._media_var.set("Cartridge")
        tab._frame_var.set(True)
        tab._restore_config()
        assert tab._media_var.get() == "Disc" and tab._frame_var.get() is False

    def test_closing_asks_while_a_mix_is_drawn(self, app, tab, dialogs, monkeypatch):
        from tkinter import messagebox
        monkeypatch.setattr(messagebox, "askyesno", lambda _title, text: dialogs.append(text) and False)
        tab._start_render()
        app._on_close()
        assert "still working" in dialogs[-1] and app.winfo_exists()


class TestGamepad:

    settle = staticmethod(TestControl.settle)
    render = staticmethod(TestControl.render)

    @pytest.fixture
    def tab(self, app, tmp_path, monkeypatch):
        """The Gamepad tab over three covers; SNES has a setup and "a" has its own."""
        import gui.control_tab as ct
        control, tab = app._control_tab, app._gamepad_tab
        for name in ("covers", "marquees"):
            (tmp_path / name).mkdir()
        for name in "abc":
            shutil.copy(ASSETS / "cover.webp", tmp_path / "covers" / f"{name}.webp")
        shutil.copy(ASSETS / "marquee.webp", tmp_path / "marquees" / "a.webp")
        (tmp_path / "setups.csv").write_text("system,game,dpad,button_bottom,l4\nSNES,,Move,Jump,\nSNES,a,Walk,Fire,Save\n")
        for name in ("snes", "snes-cart", "cd-disc"):
            shutil.copytree(ROOTS[name], tmp_path / "profiles" / ROOTS[name].parent.name / name)
        shutil.copytree(ROOT / "profiles" / "gamepads", tmp_path / "profiles" / "gamepads")
        monkeypatch.setattr(ct, "_PROFILES", tmp_path / "profiles")
        wait(app, lambda: not control._preview_running)
        control.reload_profiles(select="snes")
        control._covers_var.set(str(tmp_path / "covers"))
        control._marquees_var.set(str(tmp_path / "marquees"))
        tab._scope_var.set("system")
        tab._system_var.set("SNES")
        tab._setups_var.set(str(tmp_path / "setups.csv"))
        tab._output_var.set(str(tmp_path / "out"))
        app._switch_tab("Gamepad")
        wait(app, lambda: len(tab._covers.own) == 1)
        self.settle(app, tab)
        yield tab
        wait(app, lambda: not tab._rendering)
        self.settle(app, tab)
        tab._marquee_var.set(True)
        tab._piece_var.set("cartridge")
        tab._gamepad_var.set("xbox360")
        tab._format_var.set("webp")
        tab._size_var.set("100 %")
        app._switch_tab("Control")
        self.settle(app, tab)
        self.settle(app, control)

    def choose(self, app, tab, cover):
        tab._covers.tree.selection_set(cover)
        app.update()

    def test_list(self, app, tab):
        tree = tab._covers.tree
        assert [tree.set(i, "note") for i in tree.get_children()] == ["own setup", "system setup", "system setup"]
        assert tab._covers._labels == ["All 3", "Own setup 1", "System setup 2"]
        assert "2 covers have no setup of their own: they use the one of the system" in tab._bar.log_box.get("1.0", "end")
        assert tab._bar.head.cget("text") == "3 covers: 3 pictures" and tab._bar.note.cget("text") == "1920 × 1080 px"
        tab._system_var.set("Saturn")
        assert {tree.set(i, "note") for i in tree.get_children()} == {"no setup"}

    def test_open_csv(self, app, tab, tmp_path, monkeypatch):
        import gui.gamepad_tab as gt
        old, new, bad = (tmp_path / name for name in ("setups.csv", "saturn.csv", "bad.csv"))
        new.write_text("system,game,start\nSaturn,,Pause\n")
        bad.write_text("nothing,here\n1,2\n")
        answer = []
        monkeypatch.setattr(gt.filedialog, "askopenfilename", lambda **_: answer[-1])
        tab._actions["button_top"].set("Throw")     # not in the file yet
        for path in ("", str(bad)):
            answer.append(path)
            tab._open_csv(tab._setups_var)
            assert tab._setups_var.get() == str(old)
        assert "bad.csv" in tab._bar.log_box.get("1.0", "end")
        answer.append(str(new))
        tab._open_csv(tab._setups_var)
        assert "Throw" in old.read_text("utf-8-sig") and new.read_text() == "system,game,start\nSaturn,,Pause\n"
        assert tab._setups_var.get() == str(new) and tab._system_var.get() == "Saturn"
        wait(app, lambda: tab._actions["start"].get() == "Pause")
        assert tab._actions["button_top"].get() == ""

    def test_save_csv_as(self, app, tab, tmp_path, monkeypatch):
        """All setups go to the new file, with the last words, and the next changes too.  The old one stays."""
        import gui.gamepad_tab as gt
        from core.pipeline import read_hotkeys, read_setups, save_hotkeys
        from core.setups import Hotkey
        old, new = tmp_path / "setups.csv", tmp_path / "mine" / "all.csv"
        before   = old.read_bytes()
        hotkeys  = [Hotkey(("select", "r1"), "Save state")]
        save_hotkeys(old, hotkeys)
        tab._start_scan()
        wait(app, lambda: tab._hotkeys.hotkeys == hotkeys)
        monkeypatch.setattr(gt.filedialog, "asksaveasfilename", lambda **_: "")
        tab._save_csv_as()
        assert tab._setups_var.get() == str(old)
        monkeypatch.setattr(gt.filedialog, "asksaveasfilename", lambda **_: str(new))
        tab._scope_var.set("system")
        tab._actions["button_top"].set("Throw")
        tab._save_csv_as()
        assert old.read_bytes() == before and read_hotkeys(new) == hotkeys
        assert read_setups(new).own("SNES", "")["button_top"] == "Throw" and read_setups(new).own("SNES", "a")
        for _ in "at once", "after the new file is read":
            assert tab._actions["button_top"].get() == "Throw" and tab._scope_var.get() == "system"
            assert tab._hotkeys.hotkeys == hotkeys
            self.settle(app, tab)
        tab._actions["button_top"].set("Kick")
        wait(app, lambda: read_setups(new).own("SNES", "")["button_top"] == "Kick")
        assert old.read_bytes() == before

        def refuse(*_args):
            raise PermissionError("locked")
        monkeypatch.setattr(gt, "copy_setups", refuse)
        tab._save_csv_as()
        assert "not saved: locked" in tab._bar.log_box.get("1.0", "end")

    def test_the_log_repeats_no_warning_while_the_user_types(self, app, tab):
        tab._bar.begin()
        tab._bar.show_start()
        tab._warned = ""
        for text in ("Jump", "Jump high", "Jump higher"):
            tab._actions["button_top"].set(text)
            self.settle(app, tab)
        assert tab._bar.log_box.get("1.0", "end").count("no setup of their own") <= 1

    def test_the_size_can_be_empty_for_a_moment(self, app, tab, monkeypatch):
        """A list deletes the old text before it writes the new one."""
        errors = []
        monkeypatch.setattr(app, "report_callback_exception", lambda *error: errors.append(error))
        parts = [tab._right]
        while not (hasattr(parts[0], "_dropdown_callback") and "50 %" in parts[0].cget("values")):
            parts = parts[1:] + parts[0].winfo_children()
        box = parts[0]
        box._dropdown_callback("50 %")
        self.settle(app, tab)
        assert not errors and tab._bar.note.cget("text") == "960 × 540 px"

    def test_a_setup_for_one_game(self, app, tab, tmp_path):
        from core.pipeline import read_setups
        self.choose(app, tab, "a.webp")
        assert tab._scope_var.get() == "game" and tab._actions["dpad"].get() == "Walk"    # its own
        tab._scope_var.set("system")
        assert tab._actions["dpad"].get() == "Move"
        self.choose(app, tab, "b.webp")
        tab._scope_var.set("game")
        assert tab._actions["dpad"].get() == "Move" and "b uses the setup of the system" in tab._setup_note.cget("text")
        tab._actions["dpad"].set("Fly")
        assert tab._covers.tree.set("b.webp", "note") == "own setup"
        self.settle(app, tab)
        saved = read_setups(tmp_path / "setups.csv")
        assert saved.own("SNES", "b") == {"dpad": "Fly", "button_bottom": "Jump"}
        assert saved.own("SNES", "") == {"dpad": "Move", "button_bottom": "Jump"}
        assert saved.own("SNES", "a")["l4"] == "Save"
        for var in tab._actions.values():
            var.set("")
        self.settle(app, tab)
        assert read_setups(tmp_path / "setups.csv").own("SNES", "b") is None
        assert tab._covers.tree.set("b.webp", "note") == "system setup"

    def test_only_looking_changes_nothing(self, app, tab, tmp_path):
        before = (tmp_path / "setups.csv").read_bytes()
        for cover in ("a.webp", "b.webp"):
            self.choose(app, tab, cover)
            for scope in ("game", "system"):
                tab._scope_var.set(scope)
            for name in ("ps4", "8bitdo-pro3"):
                tab._gamepad_var.set(name)
        self.settle(app, tab)
        assert (tmp_path / "setups.csv").read_bytes() == before and not tab._unsaved

    def test_a_file_that_cannot_be_written_keeps_the_texts(self, app, tab, tmp_path, monkeypatch):
        import gui.gamepad_tab as gt
        from core.pipeline import read_setups
        def refuse(*_):
            raise PermissionError("locked")
        with monkeypatch.context() as patch:
            patch.setattr(gt, "save_setup", refuse)
            self.choose(app, tab, "c.webp")
            tab._scope_var.set("game")
            tab._actions["start"].set("Pause")
            self.settle(app, tab)
            assert "not saved: locked" in tab._bar.log_box.get("1.0", "end")
            tab._start_scan()
            self.settle(app, tab)
            assert tab._actions["start"].get() == "Pause" and tab._covers.tree.set("c.webp", "note") == "own setup"
        tab.save_config()                              # when the window closes
        assert read_setups(tmp_path / "setups.csv").own("SNES", "c")["start"] == "Pause"

    def test_changes_of_a_spreadsheet_program_appear(self, app, tab, tmp_path):
        (tmp_path / "setups.csv").write_text("system;game;dpad\nSNES;;Swim\nNES;;Run\n")
        tab._scope_var.set("system")
        tab._start_scan()
        wait(app, lambda: tab._actions["dpad"].get() == "Swim")
        assert list(tab._systems.cget("values")) == ["NES", "SNES"]

    def test_without_a_system_the_texts_are_off(self, app, tab):
        entry = tab._rows["dpad"][0].winfo_children()[-1]
        assert entry.cget("state") == "normal"
        tab._system_var.set("")
        assert entry.cget("state") == "disabled" and "First" in tab._setup_note.cget("text")
        tab._system_var.set("SNES")
        assert entry.cget("state") == "normal" and tab._actions["dpad"].get()

    def test_the_rows_are_the_buttons_of_the_gamepad(self, app, tab):
        assert set(tab._tiles) == {"xbox360", "ps4", "8bitdo-pro3", "8bitdo-m30", "arcade-stick"}
        names = lambda: [tab._rows[n][2].cget("text") for n in ("button_bottom", "l1", "select", "dpad")]
        assert names() == ["Button A", "LB", "BACK", "D-pad"] and not tab._rows["l4"][0].winfo_manager()
        tab._tiles["ps4"].invoke()
        assert names() == ["Cross", "L1", "SHARE", "D-pad"]
        tab._tiles["8bitdo-pro3"].invoke()
        assert names()[0] == "Button B" and tab._rows["l4"][0].winfo_manager()
        tab._tiles["arcade-stick"].invoke()
        assert names()[0] == "Button A" and not tab._rows["right_stick"][0].winfo_manager()

    def test_hotkeys(self, app, tab, tmp_path):
        from core.pipeline import read_hotkeys
        fields, first = tab._hotkeys, tab._preview.image
        boxes  = fields._boxes[0]
        assert [box.get() for box in boxes] == ["BACK", "–"] and fields.hotkeys == []
        assert "D-pad" not in boxes[0].cget("values") and "L4" not in boxes[0].cget("values")
        fields._choose(0, 1, "RB")
        tab._start_scan()                                   # the file has nothing yet: the choice stays
        self.settle(app, tab)
        assert fields._buttons[0] == ["select", "r1"]
        fields._texts[0].set("Save state")
        self.settle(app, tab)
        assert read_hotkeys(tmp_path / "setups.csv") == [(("select", "r1"), "Save state")]
        with_panel = tab._preview.image.tobytes()
        assert with_panel != first.tobytes()
        tab._gamepad_var.set("ps4")
        assert [box.get() for box in boxes] == ["SHARE", "R1"]
        tab._gamepad_var.set("xbox360")
        tab._hotkeys_var.set(False)
        assert boxes[0].cget("state") == "disabled"
        self.settle(app, tab)
        assert tab._preview.image.tobytes() == first.tobytes()
        tab._hotkeys_var.set(True)
        (tmp_path / "hotkeys.csv").write_text("buttons,action\nl3,Menu\n")
        tab._start_scan()
        wait(app, lambda: fields._texts[0].get() == "Menu")
        assert [box.get() for box in boxes] == ["L3", "–"]
        self.settle(app, tab)

    def test_preview_is_what_the_batch_makes(self, app, tab, tmp_path):
        from PIL import Image
        self.choose(app, tab, "a.webp")
        self.settle(app, tab)
        first = tab._preview.image
        assert first.size == (1920, 1080)
        tab._format_var.set("png")
        self.render(app, tab)
        assert Image.open(tmp_path / "out" / "a.png").convert("RGBA").tobytes() == first.tobytes()
        assert tab._bar.head.cget("text") == "3 ready"
        seen = {first.tobytes()}
        for change in (lambda: tab._marquee_var.set(False), lambda: tab._piece_var.set("none"),
                       lambda: tab._piece_var.set("box"), lambda: tab._gamepad_var.set("ps4"),
                       lambda: tab._actions["dpad"].set("Other")):
            change()
            self.settle(app, tab)
            seen.add(tab._preview.image.tobytes())
        assert len(seen) == 6

    def test_the_piece_of_the_control_tab(self, app, tab):
        change = tab._piece.winfo_children()[1]
        assert tab._piece_name.cget("text") == "snes-cart" and change.cget("state") == "normal"
        tab._piece_var.set("none")
        assert change.cget("state") == "disabled" and tab._piece_name.cget("text") == ""
        tab._piece_var.set("disc")
        assert tab._piece_name.cget("text") == "cd-disc" and change.cget("state") == "normal"

    def test_settings(self, app, tab):
        import gui.config as config
        tab._gamepad_var.set("ps4")
        tab._piece_var.set("box")
        tab.save_config()
        cfg = config.load_config()
        assert (cfg["gamepad_controller"], cfg["gamepad_piece"], cfg["gamepad_system"]) == ("ps4", "box", "SNES")
        tab._gamepad_var.set("xbox360")
        tab._restore_config()
        assert tab._gamepad_var.get() == "ps4"

    def test_no_gamepads(self, app, tab, monkeypatch, dialogs):
        monkeypatch.setattr(app._control_tab, "gamepads", {})
        tab._start_render()
        assert not tab.busy and "no drawing of a gamepad" in dialogs[-1]


class TestSubfolder:
    """The covers folder has the subfolders "one" and "two", and a cover outside them."""

    settle = staticmethod(TestControl.settle)
    render = staticmethod(TestControl.render)
    log    = TestControl.log

    @pytest.fixture
    def tab(self, app, tmp_path, monkeypatch):
        import gui.control_tab as ct
        tab = app._control_tab
        for name in ("covers/one/a", "covers/one/b", "covers/two/a", "covers/loose", "marquees/one/a", "screens/one/a"):
            path = tmp_path / f"{name}.webp"
            path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(ASSETS / "cover.webp", path)
        for name in ("boxes/mvs", "cartridges/snes-cart", "gamepads"):
            shutil.copytree(PROFILES / name, tmp_path / "profiles" / name)
        monkeypatch.setattr(ct, "_PROFILES", tmp_path / "profiles")
        monkeypatch.setattr(ct, "_DATA", tmp_path)
        wait(app, lambda: not tab._preview_running)
        app._switch_tab("Control")
        tab.reload_profiles(select="mvs")
        tab._marquees_var.set(str(tmp_path / "marquees"))
        app._mix_tab._screens_var.set(str(tmp_path / "screens"))
        app._mix_tab._output_var.set(str(tmp_path / "mixes"))
        tab._form.output.set(str(tmp_path / "out"))
        tab._size_var.set("25 %")
        tab._covers_var.set(str(tmp_path / "covers"))
        tab._start_scan()
        wait(app, lambda: len(tab._covers.marquees) == 4)
        self.settle(app, tab)
        yield tab
        wait(app, lambda: not tab._rendering)
        tab._subfolder_var.set("All covers")
        tab._size_var.set("100 %")
        app._switch_tab("Control")
        self.settle(app, tab)

    def choose(self, app, tab, name, number):
        tab._subfolder_var.set(name)
        wait(app, lambda: len(tab._covers.marquees) == number)
        self.settle(app, tab)

    @staticmethod
    def files(folder):
        return {p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file()}

    @pytest.fixture
    def answer(self, monkeypatch):
        """What the user answers to the question about the archive."""
        import gui.control_tab as ct
        box = SimpleNamespace(value=None, plans=[])
        monkeypatch.setattr(ct, "ArchiveQuestion", lambda parent, plan, home: SimpleNamespace(
            answer=lambda: box.plans.append(plan) or box.value))
        return box

    def test_one_subfolder(self, app, tab, tmp_path):
        assert tab._subfolder_boxes[0].cget("values") == ["All covers", "one", "two"]
        assert tab._btn_archive.cget("state") == "disabled"
        self.choose(app, tab, "one", 2)
        assert tab._covers.tree.set("one/a.webp", "name") == "a" and tab._preview._title == "a"
        assert tab._bar.head.cget("text").startswith("one, 2 covers: 2 boxes")
        assert tab._btn_archive.cget("state") == "normal"
        tab._start_render()
        assert tab._subfolder_boxes[0].cget("state") == "disabled"
        wait(app, lambda: not tab._rendering)
        assert self.files(tmp_path / "out") == {"one/a.webp", "one/b.webp"}
        assert tab._subfolder_boxes[0].cget("state") == "readonly"
        tab._start_check()
        wait(app, lambda: not tab._rendering)
        assert tab._bar.head.cget("text") == "2 covers checked"

    def test_a_retry_after_a_different_choice(self, app, tab, tmp_path):
        good = (tmp_path / "covers/one/b.webp").read_bytes()
        (tmp_path / "covers/one/b.webp").write_bytes(b"not an image")
        self.choose(app, tab, "one", 2)
        self.render(app, tab)
        (tmp_path / "covers/one/b.webp").write_bytes(good)
        self.choose(app, tab, "two", 1)
        tab._bar.btn_retry.invoke()
        wait(app, lambda: not tab._rendering)
        assert self.files(tmp_path / "out") == {"one/a.webp", "one/b.webp"}

    def test_the_other_tabs_have_the_same_choice(self, app, tab, tmp_path):
        self.choose(app, tab, "one", 2)
        for name, other in (("Mix", app._mix_tab), ("Gamepad", app._gamepad_tab)):
            app._switch_tab(name)
            wait(app, lambda: len(other._covers.marquees) == 2)
            self.settle(app, other)
            assert other._build_pipeline().subfolder == "one" and other._covers.name_of(Path("one/a.webp")) == "a"
            assert other._bar.head.cget("text").startswith("one, 2 covers")
        tab._subfolder_var.set("two")   # the list of the tab in front follows
        wait(app, lambda: [c.as_posix() for c in app._gamepad_tab._covers.marquees] == ["two/a.webp"])
        self.settle(app, app._gamepad_tab)

    def test_a_folder_without_subfolders(self, app, tab, tmp_path):
        """The choice of the last folder does not stay, and the card is off."""
        self.choose(app, tab, "one", 2)
        (tmp_path / "flat").mkdir()
        shutil.copy(ASSETS / "cover.webp", tmp_path / "flat" / "x.webp")
        tab._covers_var.set(str(tmp_path / "flat"))
        wait(app, lambda: [c.name for c in tab._covers.marquees] == ["x.webp"])
        assert tab.subfolder == "" and [box.cget("state") for box in tab._subfolder_boxes] == ["disabled"] * 3
        assert tab._subfolder_card.reason.cget("text") == "none in this folder"

    def test_the_choice_is_saved(self, app, tab):
        import gui.config as config
        self.choose(app, tab, "two", 1)
        tab.save_config()
        assert config.load_config()["subfolder"] == "two"

    def test_archive(self, app, tab, answer, tmp_path):
        self.choose(app, tab, "one", 2)
        self.render(app, tab)
        (tmp_path / "mixes" / "one").mkdir(parents=True)
        (tmp_path / "mixes" / "one" / "a.webp").write_bytes(b"mix")
        before = self.files(tmp_path)
        tab._btn_archive.invoke()
        wait(app, lambda: answer.plans)
        assert not tab.busy and self.files(tmp_path) == before        # Cancel
        found = answer.plans[0]
        assert found.group("inputs")[:2] == (["covers", "marquees", "screenshots"], 4)
        assert found.group("output")[:2] == (["3dboxes", "mixes"], 3)
        answer.value = True
        tab._btn_archive.invoke()
        wait(app, lambda: tab.archiving)
        app._mix_tab._start_render()                                   # the files go away: not now
        assert not app._mix_tab.busy
        wait(app, lambda: not tab._rendering)
        wait(app, lambda: tab.subfolder == "" and Path("loose.webp") in tab._covers.marquees)
        assert tab._subfolder_boxes[0].cget("values") == ["All covers", "two"]
        gone = {name for name in before if "/one/" in name}
        assert self.files(tmp_path) == before - gone | {"output/archives/one.zip"} and len(gone) == 7
        assert "7 files of one deleted" in self.log(tab) and "one is archived: 7 files" in tab._bar.note.cget("text")

    def test_no_archive_beside_other_work_or_after_an_error(self, app, tab, answer, dialogs, monkeypatch, tmp_path):
        import gui.control_tab as ct
        self.choose(app, tab, "one", 2)
        before, answer.value = self.files(tmp_path), True
        monkeypatch.setattr(app._mix_tab, "_rendering", True)
        tab._btn_archive.invoke()
        assert "Wait" in dialogs[-1] and not answer.plans
        monkeypatch.setattr(app._mix_tab, "_rendering", False)

        def fail(*_args, **_options):
            raise OSError("disk full")
        monkeypatch.setattr(ct, "make_archive", fail)
        tab._btn_archive.invoke()
        wait(app, lambda: "disk full" in self.log(tab))
        assert "No file was deleted" in self.log(tab) and not tab.busy and self.files(tmp_path) == before
        monkeypatch.setattr(ct, "plan_archive", fail)
        tab._btn_archive.invoke()
        wait(app, lambda: dialogs[-1] == "disk full")
        assert tab._btn_archive.cget("state") == "normal"

    def test_question(self, app, tab, tmp_path):
        from core.pipeline import plan_archive
        from gui.widgets import ArchiveQuestion
        (tmp_path / "frontend").mkdir()
        (tmp_path / "out").mkdir()
        shutil.copy(ASSETS / "cover.webp", tmp_path / "frontend" / "a.webp")
        (tmp_path / "out" / "one").symlink_to(tmp_path / "frontend")
        found = plan_archive("one", {"covers": tmp_path / "covers"}, {"3dboxes": tmp_path / "out"}, tmp_path / "zip")
        for name, expected in (("Cancel", None), ("Archive", True)):
            question = ArchiveQuestion(app, found, tmp_path / "data")
            texts = [w.cget("text") for w in question.winfo_children() if hasattr(w, "_text")]
            assert any("Only the ZIP file has them" in t for t in texts)
            outside, = (t for t in texts if "outside the box3d folder" in t)
            assert outside.splitlines()[1:] == [str(tmp_path / "covers" / "one")]
            assert any("behind a link" in t and str(tmp_path / "out" / "one") in t for t in texts)
            app.after(50, question.buttons[name].invoke)
            assert question.answer() is expected


class TestPrepare:
    """Convert and crop the images of the user.  The rules for the files are in tests/test_prepare.py."""

    settle = staticmethod(TestSubfolder.settle)
    log    = TestSubfolder.log
    choose = TestSubfolder.choose
    files  = staticmethod(TestSubfolder.files)
    tab    = TestSubfolder.tab

    @pytest.fixture
    def pngs(self, tmp_path):
        """Three more covers in "one"; the shape of one is unusual."""
        for name, size in (("p", (300, 420)), ("q", (300, 420)), ("wide", (500, 200))):
            PILImage.effect_noise(size, 60).convert("RGB").save(tmp_path / "covers" / "one" / f"{name}.png")

    @pytest.fixture
    def ask(self, app, tab, tmp_path, pngs):
        from gui.prepare_question import PrepareQuestion
        made = []

        def ask(home=tmp_path):
            made.append(PrepareQuestion(app, {"Covers": tmp_path / "covers", "Marquees": tmp_path / "marquees",
                                              "Spines": tmp_path / "gone"}, "one", home))
            wait(app, lambda: made[-1]._plan)
            return made[-1]
        yield ask
        for question in made:
            question.destroy()

    def test_unusual_shapes_first(self, tmp_path):
        from gui.prepare_question import odd_ones_first
        turned = PILImage.Exif()
        turned[0x0112] = 6
        for name, size in (("a.png", (100, 141)), ("b.png", (200, 280)), ("c.png", (300, 100)), ("d.png", (100, 120))):
            PILImage.new("RGB", size).save(tmp_path / name)
        PILImage.new("RGB", (280, 200)).save(tmp_path / "e.jpg", exif=turned)   # looks like the others
        (tmp_path / "bad.png").write_bytes(b"x")
        assert [p.name for p in odd_ones_first(sorted(tmp_path.iterdir()))] == ["c.png", "d.png", "a.png", "b.png", "e.jpg"]
        assert odd_ones_first([tmp_path / "bad.png"]) == []

    def test_the_folder_and_the_buttons(self, app, ask, tmp_path):
        question = ask()
        prepare  = question.buttons["Prepare"]
        assert "5 images" in question._found.cget("text") and prepare.cget("text") == "Prepare 3 images"
        assert question._caption.cget("text").startswith("wide.png\n500 × 200 px\n1 of 5")
        question.back.invoke()
        assert "5 of 5" in question._caption.cget("text")
        question.next.invoke()
        assert "outside" not in question._note.cget("text")
        question._convert.set(False)
        assert prepare.cget("state") == "disabled"
        question._cut.set(True)
        assert prepare.cget("state") == "disabled"           # nothing to cut off yet
        question._sides["left"].set("5")
        assert prepare.cget("text") == "Prepare 5 images"
        for wrong in ("x", "95", "-1"):
            question._sides["left"].set(wrong)
            assert prepare.cget("state") == "disabled" and "from 0 to 90" in question._note.cget("text")
        question._folder.set("Marquees")                     # the crop is not for these images
        assert not question._cut.get() and question._sides["left"].get() == "0"
        wait(app, lambda: question._plan)
        assert len(question._plan.files) == 1
        question._folder.set("Spines")
        wait(app, lambda: "not found" in question._found.cget("text"))
        assert prepare.cget("state") == "disabled"
        assert str(tmp_path / "covers") in ask(home=tmp_path / "data")._note.cget("text")

    def test_drag_the_frame(self, ask):
        question = ask()
        question.next.invoke()
        x0, y0, x1, y1 = question._frame(question.options().crop)

        def drag(start, end):
            question._press(SimpleNamespace(x=start[0], y=start[1]))
            question._drag(SimpleNamespace(x=end[0], y=end[1]))
            question._held = ()
        drag((x0, y0), (x0 + 20, y0 + 30))                   # the switch is off
        assert not question.options().crop
        question._cut.set(True)
        w, h = x1 - x0, y1 - y0
        drag((x0, y0), (x0 + 20, y0 + 30))                   # a corner
        crop = question.options().crop
        assert crop.left == pytest.approx(2000 / w, abs=.1) and crop.top == pytest.approx(3000 / h, abs=.1)
        assert crop.right == crop.bottom == 0
        drag((x1, y0 + h // 2), (x1 - 10, y0 + h // 2))      # a side
        assert question.options().crop.right == pytest.approx(1000 / w, abs=.1)
        drag((x0 + w // 2, y0 + h // 2), (x0, y0))           # not on the frame
        drag((x0 + 20, y0 + h // 2), (x1 + 500, y0 + h // 2))   # too far: 10 % of the image stays
        crop = question.options().crop
        assert crop.left + crop.right == pytest.approx(90, abs=.2)

    def test_answer(self, app, ask):
        for name in ("Cancel", "Prepare"):
            question = ask()
            app.after(50, question.buttons[name].invoke)
            answer = question.answer()
            assert (answer is None) == (name == "Cancel")
        plan, options = answer
        assert len(plan.chosen(options)) == 3 and options.convert and not options.crop

    @pytest.fixture
    def answer(self, monkeypatch):
        """What the user answers, as options; ``None`` is Cancel."""
        import gui.control_tab as ct
        from core.pipeline import plan_prepare
        box = SimpleNamespace(value=None, asked=[])

        def question(_parent, folders, subfolder, _home):
            box.asked.append((list(folders), subfolder))
            return SimpleNamespace(answer=lambda: box.value and (plan_prepare(folders["Covers"], subfolder), box.value))
        monkeypatch.setattr(ct, "PrepareQuestion", question)
        return box

    def test_prepare(self, app, tab, tmp_path, pngs, answer):
        from core.models import Crop, PrepareOptions
        self.choose(app, tab, "one", 5)
        before = self.files(tmp_path)
        tab._btn_prepare.invoke()
        assert answer.asked == [(["Covers", "Marquees", "Spines"], "one")]
        assert not tab.busy and self.files(tmp_path) == before
        answer.value = PrepareOptions()
        tab._btn_prepare.invoke()
        assert tab.busy and tab._btn_prepare.cget("state") == "disabled"
        app._mix_tab._start_render()                          # the files change: not now
        assert not app._mix_tab.busy
        wait(app, lambda: not tab.busy)
        assert "3 images ready" in self.log(tab) and tab._btn_prepare.cget("state") == "normal"
        wait(app, lambda: Path("one/p.webp") in tab._covers.marquees)
        assert self.files(tmp_path) == {name.replace(".png", ".webp") if "covers/one" in name else name for name in before}
        answer.value = PrepareOptions(crop=Crop(10, 10, 10, 10))
        tab._btn_prepare.invoke()
        wait(app, lambda: not tab.busy)
        with PILImage.open(tmp_path / "covers/one/p.webp") as image:
            assert image.size == (240, 336)

    def test_problems_and_other_work(self, app, tab, tmp_path, pngs, answer, dialogs, monkeypatch):
        from core.models import PrepareOptions
        self.choose(app, tab, "one", 5)
        monkeypatch.setattr(app._mix_tab, "_rendering", True)
        tab._btn_prepare.invoke()
        assert "Wait" in dialogs[-1] and not answer.asked
        monkeypatch.setattr(app._mix_tab, "_rendering", False)
        (tmp_path / "covers/one/bad.png").write_bytes(b"x")
        answer.value = PrepareOptions()
        tab._btn_prepare.invoke()
        wait(app, lambda: not tab.busy)
        assert "Not changed: one/bad.png" in self.log(tab).replace("\\", "/")
        assert (tmp_path / "covers/one/bad.png").read_bytes() == b"x"
        self.settle(app, tab)
