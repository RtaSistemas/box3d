"""
cli/utils.py — Shared CLI utility functions
============================================
Small, pure helpers used by CLI command handlers.
No side effects, no I/O at import time.
"""

from __future__ import annotations

from pathlib import Path


def auto_logo(assets_dir: Path, stem: str) -> Path | None:
    """Return the first logo file called *stem* in *assets_dir*, or None."""
    for ext in (".png", ".webp", ".jpg", ".jpeg", ".bmp", ".tiff"):
        p = assets_dir / f"{stem}{ext}"
        if p.exists():
            return p
    return None


def parse_rgb_str(rgb_str: str) -> str | None:
    """Convert ``"R,G,B"`` to the diagonal matrix string used by
    :func:`~engine.blending.apply_color_matrix`.

    Returns None (silently) when parsing fails — callers are responsible
    for emitting user-facing error messages.
    """
    normalised = rgb_str.replace(";", ",")
    try:
        parts = [float(x.strip()) for x in normalised.split(",")]
        if len(parts) != 3:
            raise ValueError(f"expected 3 values, got {len(parts)}")
        r, g, b = parts
        for label, val in (("R", r), ("G", g), ("B", b)):
            if not (0.0 <= val <= 5.0):
                raise ValueError(f"channel {label} must be in [0.0, 5.0]")
        return f"{r} 0 0  0 {g} 0  0 0 {b}"
    except ValueError:
        return None
