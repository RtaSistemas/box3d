"""gui/constants.py — Shared visual constants for the Box3D desktop GUI."""
from __future__ import annotations

import platform

from core.version import __version__ as _VERSION  # noqa: F401  (shown in the header)

# ── Colour palette ────────────────────────────────────────────────────────────
_BG      = "#0b0e14"
_PANEL   = "#12161e"
_PANEL2  = "#181d28"
_BORDER  = "#262e42"    # only lines that separate; what the user can click has _OUTLINE
_FILL    = "#262e42"    # under the pointer, and the empty part of a slider or a switch
_OUTLINE = "#6a789c"    # fields, buttons and menus: 3:1 or more (tests/test_colors.py)
_ACCENT  = "#00eaff"    # the main button, what is chosen and the focus
_ACCENT_HOVER = "#7df4ff"
_ON_ACCENT    = "#03191c"   # text on _ACCENT
_ACCENT2 = "#ff2bd6"    # only the name of the program
_SELECTED = "#123039"   # background of what is chosen
_SWITCH  = "#00a9b9"    # a switch that is on: the white knob must stay visible
_OFF     = "#4a5268"    # text of a button that is off
_DRAWN   = "#3a4256"    # body of the drawings of the types
_EMPTY   = "#5a6070"    # behind an image with transparent parts
_WARN    = "#ffb347"
_OK      = "#39ff7a"
_ERROR   = "#ff6472"    # an error, and what changes or deletes files
_TEXT    = "#d5dbe8"
_DIM     = "#a3aec8"

_FONT_UI   = {"Windows": "Segoe UI", "Darwin": "Helvetica Neue"}.get(platform.system(), "sans-serif")
_FONT_MONO = "Courier New" if platform.system() == "Windows" else "monospace"

# ── Designer canvas object colours ────────────────────────────────────────────
# Tkinter Canvas has no native alpha, so we use dark solid fills.
_DSN_COLORS: dict[str, str] = {
    "spine": "#ffd32a",
    "cover": "#2ed573",
    "slot":  "#00eaff",   # the spaces for the logos
}

_HANDLE_SIZE = 8   # px (canvas space)
_MIN_DIM     = 10  # minimum object dimension in template px

# Type of a profile → its name in the window.
KIND_TITLES = {"box": "3D box", "cartridge": "Cartridge", "disc": "Disc"}
