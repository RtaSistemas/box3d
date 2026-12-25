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
    def tab(self, app, tmp_path):
        tab = app._control_tab
        for name in ("covers", "marquees"):
            (tmp_path / name).mkdir()
        for name in ("a", "b"):
            shutil.copy(ASSETS / "cover.webp", tmp_path / "covers" / f"{name}.webp")
        tab._profile_var.set("mvs")
        tab._covers_var.set(str(tmp_path / "covers"))
        tab._output_var.set(str(tmp_path / "out"))
        tab._marquees_var.set(str(tmp_path / "marquees"))
        return tab

    def test_typing_a_path_does_not_wait_for_the_folder(self, app, tab, tmp_path, monkeypatch):
        """Every key pressed listed the covers and froze the window."""
        import gui.control_tab as ct
        shutil.copy(ASSETS / "marquee.webp", tmp_path / "marquees" / "A.WEBP")
        calls, real = [], ct.missing_marquees

        def slow(*args):
            calls.append(args)
            time.sleep(0.3)
            return real(*args)

        monkeypatch.setattr(ct, "missing_marquees", slow)
        start = time.monotonic()
        for end in ("", "x", ""):
            tab._covers_var.set(str(tmp_path / "covers") + end)
        assert time.monotonic() - start < 0.2
        wait(app, lambda: "1/2" in tab._marq_summary_lbl.cget("text"))
        assert len(calls) == 1
        assert tab._marq_detail_box.get("1.0", "end").strip() == "✘ b"

    def test_cover_fit_follows_the_profile_unless_chosen(self, app, tab):
        assert tab._build_pipeline().options.cover_fit is None
        tab._cover_fit_var.set("crop")
        assert tab._build_pipeline().options.cover_fit == "crop"
        tab._cover_fit_var.set("auto")

    def test_saved_default_of_older_versions_is_ignored(self, app, tab):
        import gui.config as config
        config.save_config({"cover_fit": "stretch"})
        tab._restore_config()
        assert tab._cover_fit_var.get() == "auto"

    def test_render_from_the_window(self, app, tab, tmp_path):
        tab._start_render()
        wait(app, lambda: not tab._rendering)
        assert sorted(f.name for f in (tmp_path / "out").iterdir()) == ["a.webp", "b.webp"]
        assert "2 ok" in tab._log_box.get("1.0", "end")

    def test_cancel(self, app, tab):
        tab._workers_var.set("1")
        tab._start_render()
        tab._cancel_render()
        wait(app, lambda: not tab._rendering)
        assert "cancelled" in tab._log_box.get("1.0", "end")

    def test_reason_reaches_the_user_when_the_batch_cannot_start(self, app, tab, monkeypatch):
        shown = []
        monkeypatch.setattr(tab, "_show_summary", shown.append)
        tab._output_var.set(tab._covers_var.get())
        tab._start_render()
        wait(app, lambda: not tab._rendering)
        assert "outside the covers directory" in shown[0]["errors"][0]

    def test_log_keeps_the_reason_of_an_error(self, app, tab, tmp_path):
        (tmp_path / "covers" / "bad.png").write_bytes(b"not an image")
        tab._start_render()
        wait(app, lambda: not tab._rendering)
        assert "✘  bad: not a supported image" in tab._log_box.get("1.0", "end")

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

    def test_time_elapsed_and_left(self, app, tab, monkeypatch):
        import gui.control_tab as ct
        assert [ct._clock(s) for s in (0, 12.9, 75, 3725)] == ["0:00", "0:12", "1:15", "1:02:05"]
        monkeypatch.setattr(ct.time, "monotonic", lambda: tab._started + 30)
        monkeypatch.setattr(tab, "_rendering", True)
        monkeypatch.setattr(tab, "_progress", (10, 40))
        tab._show_time()
        assert tab._elapsed_lbl.cget("text") == "0:30  ·  about 1:30 left"
        monkeypatch.setattr(tab, "_rendering", False)
        tab._show_time()
        assert tab._elapsed_lbl.cget("text") == "0:30"

    def test_window_size_is_remembered(self, app, monkeypatch):
        import gui.config as config
        monkeypatch.setattr(app, "destroy", lambda: None)
        app.geometry("1100x700")
        wait(app, lambda: app.winfo_width() == 1100)
        app._on_close()
        assert config.load_config()["window_size"] == "1100x700"
        asked = []
        monkeypatch.setattr(app, "geometry", asked.append)
        monkeypatch.setattr(app, "winfo_screenwidth",  lambda: 1920)
        monkeypatch.setattr(app, "winfo_screenheight", lambda: 1080)
        app._restore_size()
        config.save_config({"window_size": "99999x99999"})
        app._restore_size()
        config.save_config({"window_size": "broken"})
        app._restore_size()
        assert asked == ["1100x700", "1920x1080", "1360x820"]
