"""
cli/imagemagick.py — Automatic ImageMagick installation (Linux x86-64)
========================================================================
When the system has no ImageMagick library, download the official AppImage,
check its SHA-256 and extract it to ``data/tools/``.  Wand then loads the
library from inside it; the AppImage itself is never mounted, so FUSE is not
needed.  The standalone executables already bundle ImageMagick and never get here.
"""

from __future__ import annotations

import hashlib
import importlib
import logging
import os
import platform
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

from cli.bootstrap import _DATA

log = logging.getLogger("box3d.cli")

# Update the version and the hash together, then run the full test suite.
_VERSION = "7.1.2-35"
_SHA256  = "f111044ed06b68cfb478df724c5a32d35145afa21073242f888d234a2f8cc002"
_URL     = ("https://github.com/ImageMagick/ImageMagick/releases/download/"
            f"{_VERSION}/ImageMagick-{_VERSION}-gcc-x86_64.AppImage")
_TOOLS   = _DATA / "tools"


def ensure_imagemagick() -> None:
    """
    Make the ImageMagick library loadable, downloading it when it is missing.

    Must run before anything imports ``core.pipeline`` or ``engine``.  Failures
    are logged, not raised: ``imagemagick_error()`` is what stops a render.
    """
    if _library_loads() or not _can_install():
        return

    home = _TOOLS / f"imagemagick-{_VERSION}"
    if not home.is_dir():
        log.warning("ImageMagick not found. Downloading %s (33 MB) to %s", _VERSION, home)
        try:
            _install(home)
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            log.error("Could not install ImageMagick: %s", exc)
            return

    usr     = home / "usr"
    configs = [*usr.glob("etc/ImageMagick-*"), *usr.glob("lib/ImageMagick-*/config-*")]
    os.environ["MAGICK_HOME"]           = str(usr)
    os.environ["MAGICK_CONFIGURE_PATH"] = os.pathsep.join(map(str, configs))


def _library_loads() -> bool:
    try:
        importlib.import_module("wand.api")
        return True
    except ImportError:
        # Wand keeps half-initialised modules after a failure; drop them so
        # that the next import starts over.
        for name in [m for m in sys.modules if m.split(".")[0] == "wand"]:
            del sys.modules[name]
        return False


def _can_install() -> bool:
    return (sys.platform == "linux" and platform.machine() == "x86_64"
            and not getattr(sys, "frozen", False))


def _install(home: Path) -> None:
    """Download, verify and extract; *home* appears only when complete."""
    _TOOLS.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=_TOOLS) as tmp:
        appimage = Path(tmp) / "magick.AppImage"
        with urllib.request.urlopen(_URL, timeout=60) as response:
            data = response.read()
        if hashlib.sha256(data).hexdigest() != _SHA256:
            raise ValueError("the downloaded file does not match the expected SHA-256")
        appimage.write_bytes(data)
        appimage.chmod(0o755)
        subprocess.run([str(appimage), "--appimage-extract"], cwd=tmp, check=True,
                       stdout=subprocess.DEVNULL, timeout=300)
        (Path(tmp) / "squashfs-root").rename(home)
