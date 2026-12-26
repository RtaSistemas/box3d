"""gui/constants.py — Shared visual constants for the Box3D desktop GUI."""
from __future__ import annotations

import platform

from core.version import __version__ as _VERSION  # noqa: F401  (shown in the header)

# ── Colour palette ────────────────────────────────────────────────────────────
_BG      = "#0b0e14"
_PANEL   = "#12161e"
_PANEL2  = "#181d28"
_BORDER  = "#2a3348"
_ACCENT  = "#00eaff"
_ACCENT2 = "#ff2bd6"
_SELECTED = "#123039"   # background of what is chosen
_WARN    = "#ffb347"
_OK      = "#39ff7a"
_ERROR   = "#ff4757"
_TEXT    = "#c8d0e0"
_DIM     = "#8d97b0"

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
