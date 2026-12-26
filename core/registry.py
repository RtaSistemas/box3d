"""
core/registry.py — Profile registry
=====================================
Discovers, loads, and caches profiles from the ``profiles/`` directory.

Each profile lives in its own subdirectory and must contain:

    profiles/<name>/
        profile.json     ← geometry + layout JSON
        template.png     ← RGBA box template
        cover_mask.png   ← optional: where the cover shows
"""

from __future__ import annotations

import json
import logging
import re
from pathlib import Path

from .models import (
    LogoSlot, Profile, ProfileGeometry, Quad,
    SpineLayout,
)

log = logging.getLogger("box3d.registry")


class ProfileError(Exception):
    """Raised when a profile directory or JSON is invalid."""


class ProfileRegistry:
    """
    Auto-discovers profiles from a root directory.

    Call :meth:`load` once; the registry does not change after that.
    """

    def __init__(self, profiles_dir: str | Path) -> None:
        self._dir     = Path(profiles_dir)
        self._profiles: dict[str, Profile] = {}
        self.skipped:   dict[str, str]     = {}   # directory name → why it cannot be used

    def load(self) -> "ProfileRegistry":
        if not self._dir.is_dir():
            raise ProfileError(f"Profiles directory not found: {self._dir}")

        loaded = 0
        for entry in sorted(self._dir.iterdir()):
            if not entry.is_dir():
                continue
            json_path     = entry / "profile.json"
            template_path = entry / "template.png"

            if not json_path.exists():
                log.debug("Skipping %s — no profile.json", entry.name)
                continue
            if not template_path.exists():
                self._skip(entry.name, "no template.png")
                continue

            try:
                profile = _load_profile(entry, json_path)
                if profile.name in self._profiles:
                    raise ProfileError(f"The profile folder {self._profiles[profile.name].root.name} "
                                       f"already has the name {profile.name!r}")
                self._profiles[profile.name] = profile
                log.info("Loaded profile: %s (%dx%d)",
                         profile.name,
                         profile.geometry.template_w,
                         profile.geometry.template_h)
                loaded += 1
            except (ProfileError, OSError, ValueError) as exc:
                self._skip(entry.name, str(exc))

        log.info("Registry: %d profile(s) loaded from %s", loaded, self._dir)
        return self

    def _skip(self, name: str, reason: str) -> None:
        self.skipped[name] = reason
        log.warning("Skipping %s — %s", name, reason)

    def get(self, name: str) -> Profile:
        if name not in self._profiles:
            available = list(self._profiles)
            raise KeyError(
                f"Profile {name!r} not found.  "
                f"Available: {available}"
            )
        return self._profiles[name]

    def names(self) -> list[str]:
        return sorted(self._profiles)

    def all(self) -> list[Profile]:
        return [self._profiles[n] for n in self.names()]

    def __len__(self) -> int:
        return len(self._profiles)

    def __contains__(self, name: object) -> bool:
        return name in self._profiles


# ---------------------------------------------------------------------------
# JSON loader
# ---------------------------------------------------------------------------

def _load_profile(directory: Path, json_path: Path) -> Profile:
    try:
        data = json.loads(json_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ProfileError(f"Invalid JSON in {json_path}: {exc}") from exc

    return parse_profile(data, directory)


def parse_profile(data: object, directory: Path) -> Profile:
    """The profile described by the contents of its ``profile.json``, kept in *directory*."""
    json_path = directory / "profile.json"
    if not isinstance(data, dict):
        raise ProfileError(f"{json_path} must contain a JSON object")

    raw_name = data.get("name", directory.name)

    # Path traversal protection: only safe characters.
    if not isinstance(raw_name, str) or not re.fullmatch(r"[a-zA-Z0-9_-]+", raw_name):
        raise ProfileError(f"Invalid profile name '{raw_name}' in {json_path}. Name must match ^[a-zA-Z0-9_-]+$")
    name = raw_name

    try:
        geometry = _parse_geometry(data)
        layout   = _parse_layout(data, geometry.spine_h)
        _check_layout(layout, geometry.spine_h)
    except (KeyError, TypeError, ValueError) as exc:
        raise ProfileError(f"Schema error in {json_path}: {exc}") from exc

    return Profile(name=name, root=directory,
                   geometry=geometry, layout=layout)


def _parse_geometry(data: dict) -> ProfileGeometry:
    tmpl = data["template_size"]
    # A cartridge has no spine: then both keys are absent.
    has_spine = "spine" in data or "spine_quad" in data
    sp   = data["spine"] if has_spine else {"width": 0, "height": 0}
    cv   = data["cover"]

    def _quad(d: dict) -> Quad:
        return Quad(
            tl=tuple(int(x) for x in d["tl"]),
            tr=tuple(int(x) for x in d["tr"]),
            br=tuple(int(x) for x in d["br"]),
            bl=tuple(int(x) for x in d["bl"]),
        )

    # ProfileGeometry checks the 8192 px limit in __post_init__
    return ProfileGeometry(
        template_w = int(tmpl["width"]),
        template_h = int(tmpl["height"]),
        spine_w    = int(sp["width"]),
        spine_h    = int(sp["height"]),
        cover_w    = int(cv["width"]),
        cover_h    = int(cv["height"]),
        spine_quad = _quad(data["spine_quad"]) if has_spine else None,
        cover_quad = _quad(data["cover_quad"]),
        spine_source_frac = float(data.get("spine_source_frac", 0.20)),
        spine_source      = data.get("spine_source", "left"),
        cover_fit         = data.get("cover_fit", "stretch"),
        cover_aspect      = float(data["cover_aspect"]) if data.get("cover_aspect") is not None else None,
        spine_color       = data.get("spine_color"),
        spine_darken      = int(data.get("spine_darken", 180)),
        cover_logo        = _slot(data["cover_logo"]) if data.get("cover_logo") is not None else None,
    )


def _check_layout(layout: SpineLayout, spine_h: int) -> None:
    """Reject what ``build_spine`` would refuse on every cover."""
    if not 0.0 <= layout.logo_alpha <= 1.0:
        raise ValueError(f"logo_alpha={layout.logo_alpha} is out of bounds [0, 1]")
    for name in ("game", "top", "bottom"):
        slot = getattr(layout, name)
        if slot.max_w < 1 or slot.max_h < 1:
            raise ValueError(f"spine_layout.{name}: max_w and max_h must be positive")
        if not 0 <= slot.center_y <= spine_h:
            raise ValueError(f"spine_layout.{name}: center_y={slot.center_y} is outside "
                             f"the spine (0 to {spine_h})")


def _slot(d: dict) -> LogoSlot:
    return LogoSlot(
        max_w    = int(d["max_w"]),
        max_h    = int(d["max_h"]),
        center_y = int(d["center_y"]),
        rotate   = int(d.get("rotate", 0)),
    )


def _parse_layout(data: dict, spine_h: int) -> SpineLayout:
    sl = data.get("spine_layout")
    if sl is None:
        sl = {}
    elif not isinstance(sl, dict):
        raise TypeError(f"spine_layout must be a JSON object, not {type(sl).__name__}")

    def _y(fraction: float) -> int:
        return round(spine_h * fraction)

    return SpineLayout(
        game   = _slot(sl.get("game",   {"max_w": 80, "max_h": 320, "center_y": _y(0.52)})),
        top    = _slot(sl.get("top",    {"max_w": 80, "max_h": 120, "center_y": _y(0.17)})),
        bottom = _slot(sl.get("bottom", {"max_w": 80, "max_h": 80,  "center_y": _y(0.89)})),
        logo_alpha = float(sl.get("logo_alpha", 0.85)),
    )
