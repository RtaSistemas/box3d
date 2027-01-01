"""
tests/test_colors.py — Colors of the window
===========================================
Measures the contrast of ``gui/constants.py`` with the formula of WCAG 2.  It needs no display.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from gui import constants as c

GUI = Path(__file__).parent.parent / "gui"


def contrast(one: str, other: str) -> float:
    def light(color: str) -> float:
        parts = [int(color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        r, g, b = (v / 12.92 if v <= .04045 else ((v + .055) / 1.055) ** 2.4 for v in parts)
        return .2126 * r + .7152 * g + .0722 * b
    high, low = sorted((light(one), light(other)), reverse=True)
    return (high + .05) / (low + .05)


def test_the_formula():
    assert contrast("#000000", "#ffffff") == pytest.approx(21)
    assert contrast("#767676", "#ffffff") == pytest.approx(4.54, abs=.01)


@pytest.mark.parametrize("back", ["_BG", "_PANEL", "_PANEL2"])
def test_the_outline_of_fields_and_buttons_is_visible(back):
    assert contrast(c._OUTLINE, getattr(c, back)) >= 3


@pytest.mark.parametrize("back", ["_BG", "_PANEL", "_PANEL2", "_SELECTED", "_FILL"])
@pytest.mark.parametrize("text", ["_TEXT", "_DIM", "_ACCENT", "_WARN", "_OK", "_ERROR"])
def test_texts_are_easy_to_read(text, back):
    assert contrast(getattr(c, text), getattr(c, back)) >= 4.5


@pytest.mark.parametrize("piece", c._DSN_COLORS)
def test_the_names_in_the_drawing_are_easy_to_read(piece):
    assert contrast(c._DSN_COLORS[piece], c._BG) >= 4.5


@pytest.mark.parametrize("back", ["_ACCENT", "_ACCENT_HOVER"])
def test_the_text_of_the_main_button_is_easy_to_read(back):
    assert contrast(c._ON_ACCENT, getattr(c, back)) >= 4.5


def test_the_colors_are_in_one_file():
    """Only black, white and the grays behind a picture can be in the other modules."""
    allowed = {"#ffffff", "#000000", "#c9ced6"}
    found   = [f"{path.name}:{number} {color}" for path in sorted(GUI.glob("*.py")) if path.name != "constants.py"
               for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
               for color in re.findall(r"[\"'](#[0-9a-fA-F]{6})[\"']", line) if color.lower() not in allowed]
    assert not found


def test_both_builds_of_the_window_have_the_files_of_the_name():
    """The top bar reads them at the start: without one of them, the window cannot open."""
    text   = (GUI.parent / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
    builds = [step for step in text.split("- name:") if "gui/app.py" in step and "pyinstaller" in step]
    assert len(builds) == 2
    for build in builds:
        assert re.search(r"gui/icon\.png[:;]gui", build) and re.search(r"engine/fonts[:;]engine/fonts", build)


def test_the_start_file_reads_no_file_beside_itself():
    """In the executable, ``gui/app.py`` is not in the folder ``gui``."""
    assert (GUI / "app.py").read_text(encoding="utf-8").count("__file__") == 1   # only the path for the imports
