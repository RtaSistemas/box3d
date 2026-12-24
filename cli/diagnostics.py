"""
cli/diagnostics.py — ImageMagick runtime check and diagnostic report
======================================================================
ImageMagick is a native library, so it can be missing or incomplete even
when the Python packages are installed.  This module detects that and writes
a report to ``data/output/logs/`` on every startup, so that loading failures
can be diagnosed without source access.
"""

from __future__ import annotations

import logging
import os
import platform
import sys
import traceback
from datetime import datetime
from pathlib import Path

_log = logging.getLogger("box3d.cli")

# Formats the pipeline reads or writes; each needs its ImageMagick coder.
_REQUIRED_FORMATS = ("PNG", "JPEG", "WEBP", "BMP", "TIFF")


def imagemagick_error() -> str | None:
    """Return why rendering is impossible, or ``None`` when ImageMagick is usable."""
    try:
        import wand.api   # noqa: F401  (wand.version alone imports without the library)
        from wand.version import formats
    except ImportError as exc:
        return f"ImageMagick is not available: {exc}"
    missing = [f for f in _REQUIRED_FORMATS if f not in formats(f)]
    if missing:
        return f"ImageMagick was built without support for: {', '.join(missing)}"
    return None


def write_imagemagick_diagnostic(log_dir: Path) -> Path:
    """
    Write *log_dir*/imagemagick_diagnostic_<ts>.log and return its path.

    Always writes (success and failure) so both states are archived.
    Never raises on a disk error: diagnostics must not block a render.
    """
    now      = datetime.now()
    out_path = log_dir / f"imagemagick_diagnostic_{now:%Y%m%d_%H%M%S}.log"

    lines = [
        f"box3d ImageMagick diagnostic — {now.isoformat()}",
        "",
        "[PLATFORM]",
        f"  Python   : {sys.version}",
        f"  Platform : {platform.platform()} ({platform.machine()})",
        "",
        "[PYINSTALLER]",
        f"  sys.frozen   : {getattr(sys, 'frozen', False)}",
        f"  sys._MEIPASS : {getattr(sys, '_MEIPASS', None)}",
        "",
        "[ENVIRONMENT]",
        *(f"  {k}={v}" for k, v in sorted(os.environ.items()) if k.startswith("MAGICK_")),
        f"  PATH={os.environ.get('PATH', '')}",
        "",
        "[IMAGEMAGICK]",
    ]
    try:
        import wand.version
        from wand.api import library
        lines += [
            f"  Version : {wand.version.MAGICK_VERSION}",
            f"  Library : {library._name}",
            f"  Wand    : {wand.version.VERSION}",
        ]
    except Exception:
        lines += [f"  {line}" for line in traceback.format_exc().splitlines()]
    lines.append(f"  Status  : {imagemagick_error() or 'OK'}")

    try:
        log_dir.mkdir(parents=True, exist_ok=True)
        out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        _log.debug("ImageMagick diagnostic written to %s", out_path)
    except OSError as exc:
        print(f"WARNING: could not write ImageMagick diagnostic: {exc}", file=sys.stderr)
    return out_path
