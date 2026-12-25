"""
tests/test_gui.py — Desktop GUI
=================================
Opens the real window, so it needs the ``[gui]`` extra and a display; it is
skipped without them.  On a server: ``xvfb-run -a pytest tests/test_gui.py``.
"""

from __future__ import annotations

import json
import shutil
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

pytest.importorskip("tkinter")
pytest.importorskip("customtkinter")
import tkinter   # noqa: E402

try:
    tkinter.Tk().destroy()
except tkinter.TclError:
    pytest.skip("no display", allow_module_level=True)

from core.registry import ProfileRegistry, _load_profile   # noqa: E402

ASSETS   = ROOT / "tests" / "assets"
PROFILES = ROOT / "profiles"
NAMES    = ProfileRegistry(PROFILES).load().names()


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


def wait(app, done, seconds=30):
    end = time.monotonic() + seconds
    while not done():
        assert time.monotonic() < end, "timed out"
        app.update()
        time.sleep(0.02)


class TestDesigner:

    @pytest.fixture
    def tab(self, app, monkeypatch):
        from tkinter import filedialog
        tab = app._designer_tab

        def load(path: Path) -> None:
            monkeypatch.setattr(filedialog, "askopenfilename", lambda **_: str(path))
            tab._import_profile()

        tab.load = load
        return tab

    def export(self, tab, tmp_path, name):
        data = tab._engine.build_profile(name, tab._gather_extras())
        (tmp_path / "profile.json").write_text(json.dumps(data), encoding="utf-8")
        return _load_profile(tmp_path, tmp_path / "profile.json")

    @pytest.mark.parametrize("name", NAMES)
    def test_import_and_export_change_nothing(self, tab, tmp_path, dialogs, name):
        """The spine of cd went from 194 to 44 px wide and its title was cut."""
        tab.load(PROFILES / name / "profile.json")
        before = _load_profile(tmp_path, PROFILES / name / "profile.json")
        after  = self.export(tab, tmp_path, name)
        assert (after.geometry, after.layout) == (before.geometry, before.layout)
        assert tab._template_path == PROFILES / name / "template.png"
        assert not dialogs

    def test_fields_move_the_quad_and_set_the_flat_size(self, tab, tmp_path):
        tab.load(PROFILES / "cd" / "profile.json")
        before = self.export(tab, tmp_path, "cd").geometry
        spine  = tab._engine.objects[0]
        tab._engine.selected = spine
        tab._on_select(spine)
        assert tab._prop_vars["w"].get() == "194"
        tab._prop_vars["x"].set(str(round(spine["x"]) + 10))
        tab._prop_vars["w"].set("200")
        after = self.export(tab, tmp_path, "cd").geometry
        assert after.spine_w == 200 and after.spine_h == before.spine_h
        assert after.spine_quad.tl == (before.spine_quad.tl[0] + 10, before.spine_quad.tl[1])

    def test_new_object_takes_the_size_drawn(self, tab):
        tab.load(PROFILES / "mvs" / "profile.json")
        tab._engine.clear_all()
        for kind in ("spine", "cover"):
            tab._add_object(kind)
        spine = tab._engine.objects[0]
        data  = tab._engine.build_profile("new", tab._gather_extras())
        assert data["spine"] == {"width": spine["w"], "height": spine["h"]}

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
            shutil.copytree(PROFILES / name, tmp_path / "profiles" / name)
        monkeypatch.setattr(ct, "_PROFILES", tmp_path / "profiles")
        wait(app, lambda: not tab._preview_running)
        tab.reload_profiles(select="mvs")
        tab._covers_var.set(str(tmp_path / "covers"))
        tab._output_var.set(str(tmp_path / "out"))
        tab._marquees_var.set(str(tmp_path / "marquees"))
        tab._start_scan()
        wait(app, lambda: [c.name for c in tab._covers.marquees] == ["a.webp", "b.webp"])
        self.settle(app, tab)
        yield tab
        wait(app, lambda: not tab._rendering)
        self.settle(app, tab)
        for key, value in [("blur", "20"), ("spine_darken", "auto"), ("fit", "auto"), ("workers", "4"),
                           ("dry_run", False), ("skip_existing", False), ("spine_art", True)]:
            tab._saved[key].set(value)
        for var in tab._logo_vars.values():
            var.set(True)
        tab._reset_rgb()

    @staticmethod
    def settle(app, tab):
        """Wait until the preview shows the current options."""
        wait(app, lambda: not (tab._timers or tab._preview_running or tab._preview_stale))

    @staticmethod
    def render(app, tab):
        tab._start_render()
        wait(app, lambda: not tab._rendering)

    def log(self, tab):
        return tab._log_box.get("1.0", "end")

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
        tab._spine_art_var.set(False)
        self.settle(app, tab)
        assert tab._preview.image.tobytes() != before.tobytes()

    def test_changes_during_a_preview_are_drawn_afterwards(self, app, tab):
        tab._start_preview()
        assert tab._preview_running
        tab._blur_var.set("50")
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
            time.sleep(0.3)
            return real(*args)

        monkeypatch.setattr(ct, "scan_covers", slow)
        start = time.monotonic()
        for end in ("", "x", ""):
            tab._covers_var.set(str(tmp_path / "covers") + end)
        assert time.monotonic() - start < 0.2
        wait(app, lambda: tab._logo_rows["game"]["note"].cget("text") == "marquee: 1 of 2")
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
        Image.open(ASSETS / "cover.webp").resize((85, 120)).save(tmp_path / "covers" / "b.webp")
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
        options = tab._build_pipeline().options
        assert (options.cover_fit, options.spine_source, options.darken_alpha) == (None, None, None)
        undo    = []
        for var, value in [
            (tab._cover_fit_var, "crop"), (tab._spine_source_var, "right"), (tab._darken_var, "7"),
            (tab._blur_var, "3"), (tab._opacity_var, "40"), (tab._warp_kernel_var, "catrom"),
            (tab._format_var, "png"), (tab._workers_var, "3"), (tab._names_var, "x.xml"),
            (tab._spine_art_var, False), (tab._spine_title_var, True), (tab._shadow_var, True),
            (tab._reflection_var, True), (tab._skip_var, True), (tab._dry_var, True),
            (tab._rgb_vars[1], "0.50"),
        ]:
            undo.append((var, var.get()))
            var.set(value)
        o = tab._build_pipeline().options
        for var, old in undo:
            var.set(old)
        assert (o.cover_fit, o.spine_source, o.darken_alpha, o.blur_radius) == ("crop", "right", 7, 3)
        assert (o.template_opacity, o.warp_kernel, o.output_format, o.workers) == (.4, "catrom", "png", 3)
        assert o.title_names == Path("x.xml") and o.rgb_matrix.split()[4] == "0.5000"
        assert o.no_spine and o.spine_title and o.shadow and o.reflection and o.skip_existing and o.dry_run

    def test_slider_and_field_agree(self, app, tab):
        darken, var = tab._darken, tab._darken_var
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
            if key.startswith("use_logo") or key == "spine_art":
                var.set(False)
        tab._rgb_vars[0].set("1.25")
        tab._blur_var.set("33")
        tab.save_config()
        saved = config.load_config()
        tab._reset_rgb()
        for var in (tab._spine_art_var, *tab._logo_vars.values()):
            var.set(True)
        tab._blur_var.set("20")
        tab._restore_config()
        assert tab._rgb_vars[0].get() == "1.25" and tab._blur_var.get() == "33"
        assert not any(v.get() for v in (tab._spine_art_var, *tab._logo_vars.values()))
        assert saved["last_profile"] == "mvs"

    @pytest.mark.parametrize("old, off", [
        ({"no_spine": True},       {"spine_art"}),
        ({"no_game_logo": True},   {"use_logo_game"}),
        ({"no_fixed_logos": True}, {"use_logo_top", "use_logo_bottom"}),
        ({"no_logos": True},       {"use_logo_top", "use_logo_game", "use_logo_bottom"}),
        ({"cover_fit": "stretch", "darken": "180", "no_spine": False}, set()),
    ])
    def test_settings_of_older_versions(self, app, tab, old, off):
        import gui.config as config
        config.save_config(old | {"last_profile": "mvs"})
        tab._restore_config()
        keys = ("spine_art", "use_logo_top", "use_logo_game", "use_logo_bottom")
        assert {k for k in keys if not tab._saved[k].get()} == off
        assert tab._cover_fit_var.get() == tab._darken_var.get() == "auto"

    # ── Logos and profiles ───────────────────────────────────────────────────

    def test_logos_are_saved_in_the_profile(self, app, tab, tmp_path, monkeypatch, dialogs):
        from tkinter import filedialog
        monkeypatch.setattr(filedialog, "askopenfilename", lambda **_: str(ASSETS / "marquee.webp"))
        assets, before = tmp_path / "profiles" / "mvs" / "assets", tab._preview.image.tobytes()
        for slot in ("top", "fallback", "bottom"):
            tab._change_logo(slot)
            assert tab._logo_rows[slot]["button"].cget("text") == "Remove"
        assert {f.name for f in assets.glob("*.png")} == {"logo_top.png", "logo_game.png", "logo_bottom.png"}
        assert tab._build_pipeline().logo_paths["top"] == assets / "logo_top.png"
        self.settle(app, tab)
        with_logos = tab._preview.image.tobytes()
        assert with_logos != before

        tab._logo_vars["top"].set(False)   # off is not removed
        assert list(tab._build_pipeline().logo_paths) == ["bottom"]
        tab._logo_vars["top"].set(True)
        tab._toggle_logos()
        self.settle(app, tab)
        assert tab._preview.image.tobytes() == before
        tab._toggle_logos()
        for slot in ("top", "fallback", "bottom"):
            tab._change_logo(slot)
        assert not list(assets.glob("*.png")) and len(dialogs) == 3   # each removal asks

    def test_a_file_that_is_no_logo_is_refused(self, app, tab, tmp_path, monkeypatch, dialogs):
        from tkinter import filedialog
        (tmp_path / "bad.png").write_bytes(b"not an image")
        monkeypatch.setattr(filedialog, "askopenfilename", lambda **_: str(tmp_path / "bad.png"))
        tab._change_logo("top")
        assert "Cannot use this logo" in dialogs[0]
        assert tab._logo_rows["top"]["note"].cget("text") == "no logo yet"

    def test_choose_reload_and_edit_a_profile(self, app, tab, tmp_path):
        tab._open_picker()
        assert list(tab._picker._tiles) == ["cd", "mvs"]
        wait(app, lambda: set(tab._pictures) == {"cd", "mvs"})
        shutil.copytree(PROFILES / "dvd", tmp_path / "profiles" / "dvd")
        (tmp_path / "profiles" / "broken").mkdir()
        (tmp_path / "profiles" / "broken" / "profile.json").write_text("{}")
        tab._reload_picker()
        assert list(tab._picker._tiles) == ["cd", "dvd", "mvs"] and "broken" in tab._skipped
        tab._picker._tiles["dvd"].invoke()
        assert tab._profile_var.get() == "dvd" and not tab._picker.winfo_exists()
        tab._open_picker()
        tab._edit_profile()
        assert app._active_tab == "Designer" and app._designer_tab._name_var.get() == "dvd"
        app._switch_tab("Control")

    # ── Batch ────────────────────────────────────────────────────────────────

    def test_render_from_the_window(self, app, tab, tmp_path):
        self.render(app, tab)
        assert sorted(f.name for f in (tmp_path / "out").iterdir()) == ["a.webp", "b.webp"]
        assert tab._head_lbl.cget("text") == "2 ready"
        self.settle(app, tab)
        assert tab._preview._name_lbl.cget("text") == "a"   # again the one chosen in the list
        assert self.rows(tab) == {"a.webp": "✓", "b.webp": "✓"}
        tab._skip_var.set(True)
        self.render(app, tab)
        assert tab._head_lbl.cget("text") == "2 skipped"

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
        assert tab._failed_lbl.cget("text") == "1 failed"
        assert "bad: not a supported image" in self.log(tab)
        assert self.rows(tab) == {"a.webp": "✓", "b.webp": "✓", "sub/bad.webp": "failed"}
        assert tab._btn_retry.winfo_manager()

        shutil.copy(ASSETS / "cover.webp", bad)
        (tmp_path / "out" / "a.webp").unlink()
        tab._btn_retry.invoke()
        wait(app, lambda: not tab._rendering)
        assert (tmp_path / "out" / "sub" / "bad.webp").is_file()
        assert not (tmp_path / "out" / "a.webp").exists()
        assert set(self.rows(tab).values()) == {"✓"} and not tab._btn_retry.winfo_manager()

    def test_cancel(self, app, tab):
        tab._workers_var.set("1")
        tab._start_render()
        tab._cancel_render()
        wait(app, lambda: not tab._rendering)
        assert "cancelled" in tab._elapsed_lbl.cget("text")

    def test_reason_reaches_the_user_when_the_batch_cannot_start(self, app, tab, dialogs):
        tab._output_var.set(tab._covers_var.get())
        self.render(app, tab)
        assert "outside the covers directory" in self.log(tab)
        tab._output_var.set(" ")
        tab._start_render()
        assert not tab._rendering and dialogs == ["Output directory cannot be empty."]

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

    def test_time_elapsed_and_left(self, app, tab, monkeypatch):
        import gui.control_tab as ct
        assert [ct._clock(s) for s in (0, 12.9, 75, 3725)] == ["0:00", "0:12", "1:15", "1:02:05"]
        monkeypatch.setattr(ct.time, "monotonic", lambda: tab._started + 30)
        monkeypatch.setattr(tab, "_progress", (10, 40))
        tab._show_time()
        assert tab._elapsed_lbl.cget("text") == "0:30  ·  about 1:30 left"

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
