"""
hooks/hook-wand.py — PyInstaller hook for Wand / ImageMagick
==============================================================
Wand loads ImageMagick with ctypes, which PyInstaller cannot trace.  This hook
bundles the library installed on the build machine together with its coder
modules (PNG, WebP, …) and configuration.  ``rthook_imagemagick.py`` makes the
frozen application use them.

Bundle layout::

    <root>/                Linux: libMagickWand / libMagickCore
    imagemagick/           Windows: DLLs; both: *.xml configuration
    imagemagick/coders/    coder modules

The build fails if a file is missing: a bundle without ImageMagick is useless.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

# Every format the pipeline reads or writes ("rgb" are the pixels for the GUI),
# "gradient" for the reflection, plus
# "magick": ImageMagick finds the coder directory by looking for that module.
_CODERS = ("magick", "png", "jpeg", "webp", "bmp", "tiff", "rgb", "gradient")

binaries: list[tuple[str, str]] = []
datas:    list[tuple[str, str]] = []


def _add(target: list[tuple[str, str]], files: list[Path], dest: str) -> None:
    missing = [str(f) for f in files if not f.is_file()]
    if missing or not files:
        raise SystemExit(f"hook-wand: ImageMagick files not found for {dest!r}: {missing}")
    target.extend((str(f), dest) for f in files)


def _collect_windows() -> None:
    home = Path(os.environ["MAGICK_HOME"])   # the "dll" installer's folder
    _add(binaries, sorted(home.glob("*.dll")), "imagemagick")
    _add(datas,    sorted(home.glob("*.xml")), "imagemagick")
    coders = home / "modules" / "coders"
    # On Windows the TIFF module does not load without the PSD module.
    _add(binaries, [coders / f"IM_MOD_RL_{c}_.dll" for c in (*_CODERS, "psd")], "imagemagick/coders")


def _collect_linux() -> None:
    import wand.api   # noqa: F401  (maps the library into this process)

    maps = Path("/proc/self/maps").read_text().splitlines()
    libs = {Path(line.split()[-1]) for line in maps if "/libMagick" in line}
    for lib in libs:
        # Bundle under the SONAME (libMagickCore-6.Q16.so.7), which is the
        # name the libraries use to find each other.
        soname = lib.name.split(".so.")[0] + ".so." + lib.name.split(".so.")[1].split(".")[0]
        _add(binaries, [lib.with_name(soname)], ".")

    lib_dir = next(iter(libs)).parent
    [coders] = lib_dir.glob("ImageMagick-*/modules-*/coders")
    # ImageMagick looks up the .la file, which names the .so to load.
    _add(binaries, [coders / f"{c}.so" for c in _CODERS], "imagemagick/coders")
    _add(datas,    [coders / f"{c}.la" for c in _CODERS], "imagemagick/coders")

    configs = [*Path("/etc").glob("ImageMagick-*/*.xml"),
               *lib_dir.glob("ImageMagick-*/config-*/*.xml")]
    _add(datas, configs, "imagemagick")


if sys.platform == "win32":
    _collect_windows()
elif sys.platform.startswith("linux"):
    _collect_linux()
