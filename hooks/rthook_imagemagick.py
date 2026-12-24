"""
hooks/rthook_imagemagick.py — PyInstaller runtime hook
========================================================
Runs before the application and points Wand at the ImageMagick bundled by
``hook-wand.py``, never at one that happens to be installed on the machine.
"""

import ctypes.util
import os
import sys
from pathlib import Path

_root = Path(sys._MEIPASS)
_home = _root / "imagemagick"

os.environ["MAGICK_CONFIGURE_PATH"]    = str(_home)
os.environ["MAGICK_CODER_MODULE_PATH"] = str(_home / "coders")

if sys.platform == "win32":
    os.environ["MAGICK_HOME"] = str(_home)
    # Coder modules are loaded by ImageMagick itself, which searches PATH.
    os.environ["PATH"] = f"{_home}{os.pathsep}{os.environ.get('PATH', '')}"
else:
    os.environ.pop("MAGICK_HOME", None)
    _find_library = ctypes.util.find_library

    def _find_bundled(name: str) -> str | None:
        if not name.startswith("Magick"):
            return _find_library(name)
        return next((p.name for p in _root.glob(f"lib{name}.so.*")), None)

    ctypes.util.find_library = _find_bundled
