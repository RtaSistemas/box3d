"""
core/registry.py — Profile registry
=====================================
Discovers, loads, and caches profiles from the ``profiles/`` directory.

The type of a profile is the folder that it is in.  Each profile lives in its
own subdirectory and must contain:

    profiles/boxes/<name>/   profiles/cartridges/<name>/   profiles/discs/<name>/
        profile.json     ← geometry + layout JSON
        template.png     ← RGBA box template
        cover_mask.png   ← optional: where the cover and the spine show
        light.png        ← optional: the reflections on the plastic

The drawings of the gamepads are in the same directory:

    profiles/gamepads/<name>/
        gamepad.json     ← position, labels and lines of the buttons
        base.png         ← the gamepad with all buttons off
        <button>.png     ← one button on, for each button
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import replace
from pathlib import Path

from .models import (
    BUTTONS, COVER_SLOTS, GAMEPAD_FOLDER, KIND_FOLDERS, MAX_DIM, CoverShape, Gamepad, GamepadButton, LogoSlot, Profile,
    ProfileGeometry, Quad, SpineLayout, default_cover_slot,
)

log = logging.getLogger("box3d.registry")


class ProfileError(Exception):
    """Raised when a profile directory or JSON is invalid."""


# What a wrong value in a JSON file can raise.  One bad profile must not stop the others.
_WRONG_VALUE = (ArithmeticError, AttributeError, LookupError, TypeError, ValueError)


class ProfileRegistry:
    """
    Auto-discovers profiles from a root directory.

    Call :meth:`load` once; the registry does not change after that.
    """

    def __init__(self, profiles_dir: str | Path) -> None:
        self._dir     = Path(profiles_dir)
        self._profiles: dict[str, Profile] = {}
        self.gamepads:  dict[str, Gamepad] = {}
        self.skipped:   dict[str, str]     = {}   # directory name → why it cannot be used

    def load(self) -> "ProfileRegistry":
        if not self._dir.is_dir():
            raise ProfileError(f"Profiles directory not found: {self._dir}")

        folders = {self._dir / folder: kind for kind, folder in KIND_FOLDERS.items()}
        for entry in sorted(self._dir.iterdir()):
            if entry not in folders and (entry / "profile.json").exists():
                self._skip(entry.name, "move it to " + " or ".join(f"{self._dir.name}/{folder}" for folder in KIND_FOLDERS.values()))

        found = [(entry, kind) for folder, kind in folders.items() if folder.is_dir()
                 for entry in sorted(folder.iterdir()) if entry.is_dir()]
        for entry, kind in found:
            json_path     = entry / "profile.json"
            template_path = entry / "template.png"

            if not json_path.exists():
                log.debug("Skipping %s — no profile.json", entry.name)
                continue
            if not template_path.exists():
                self._skip(entry.name, "no template.png")
                continue

            try:
                profile = _load_profile(entry, json_path, kind)
                if profile.name in self._profiles:
                    other = self._profiles[profile.name].root
                    raise ProfileError(f"The profile folder {other.parent.name}/{other.name} "
                                       f"already has the name {profile.name!r}")
                self._profiles[profile.name] = profile
                log.info("Loaded profile: %s (%s, %dx%d)",
                         profile.name, kind,
                         profile.geometry.template_w,
                         profile.geometry.template_h)
            except (ProfileError, OSError, ValueError) as exc:
                self._skip(entry.name, str(exc))

        for path in sorted((self._dir / GAMEPAD_FOLDER).glob("*/gamepad.json")):
            try:
                gamepad = _load_gamepad(path)
                self.gamepads[gamepad.name] = gamepad
            except (ProfileError, OSError, ValueError) as exc:
                self._skip(path.parent.name, str(exc))

        log.info("Registry: %d profile(s) and %d gamepad(s) loaded from %s", len(self), len(self.gamepads), self._dir)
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

    def names(self, kind: str | None = None) -> list[str]:
        """Names of all profiles, or of the ones of one type."""
        return sorted(n for n, p in self._profiles.items() if kind in (None, p.kind))

    def all(self) -> list[Profile]:
        return [self._profiles[n] for n in self.names()]

    def __len__(self) -> int:
        return len(self._profiles)

    def __contains__(self, name: object) -> bool:
        return name in self._profiles


# ---------------------------------------------------------------------------
# JSON loader
# ---------------------------------------------------------------------------

def _load_profile(directory: Path, json_path: Path, kind: str) -> Profile:
    return parse_profile(_read_json(json_path), directory, kind)


def _read_json(path: Path) -> object:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ProfileError(f"Invalid JSON in {path}: {exc}") from exc


def _checked_name(data: object, path: Path) -> str:
    """The name in the contents of *path*, or the one of its folder."""
    if not isinstance(data, dict):
        raise ProfileError(f"{path} must contain a JSON object")
    name = data.get("name", path.parent.name)
    # Path traversal protection: only safe characters.
    if not isinstance(name, str) or not re.fullmatch(r"[a-zA-Z0-9_-]+", name):
        raise ProfileError(f"Invalid profile name '{name}' in {path}. Name must match ^[a-zA-Z0-9_-]+$")
    return name


def _load_gamepad(path: Path) -> Gamepad:
    data = _read_json(path)
    name = _checked_name(data, path)
    try:
        if unknown := set(data["buttons"]) - set(BUTTONS):
            raise ValueError(f"unknown buttons: {', '.join(sorted(unknown))}")
        x, y    = data["position"]
        gamepad = Gamepad(
            name=name, title=str(data.get("title", name)), root=path.parent, position=(int(x), int(y)),
            buttons={button: GamepadButton(
                label=str(given.get("label", "")), color=given.get("color"),
                line=tuple((int(px), int(py)) for px, py in given["line"]),
            ) for button in BUTTONS if (given := data["buttons"].get(button)) is not None})
    except _WRONG_VALUE as exc:
        raise ProfileError(f"Schema error in {path}: {exc}") from exc
    if missing := [button for button in ("base", *gamepad.buttons) if not gamepad.picture(button).exists()]:
        raise ProfileError(f"no {missing[0]}.png")
    return gamepad


def parse_profile(data: object, directory: Path, kind: str | None = None) -> Profile:
    """
    The profile described by the contents of its ``profile.json``, kept in *directory*.

    Without *kind*, a profile that has a spine is a box and one without is a cartridge:
    only the folder tells that it is a disc.
    """
    json_path = directory / "profile.json"
    name = _checked_name(data, json_path)

    try:
        geometry = _parse_geometry(data)
        layout   = _parse_layout(data, geometry.spine_h)
        _check_layout(layout, geometry.spine_h)
    except _WRONG_VALUE as exc:
        raise ProfileError(f"Schema error in {json_path}: {exc}") from exc

    has_spine = geometry.spine_quad is not None
    kind = kind or ("box" if has_spine else "cartridge")
    if has_spine != (kind == "box"):
        raise ProfileError("it has no spine, so it is not a box: move it to cartridges or discs" if kind == "box" else
                           "it has a spine, so it is a box: move it to boxes")

    return Profile(name=name, root=directory,
                   geometry=geometry, layout=layout, kind=kind)


def _parse_geometry(data: dict) -> ProfileGeometry:
    tmpl = data["template_size"]
    # Cartridges and discs have no spine: then both keys are absent.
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
        real_height       = float(data["real_height"]) if data.get("real_height") is not None else None,
        spine_color       = data.get("spine_color"),
        plastic_color     = data.get("plastic_color"),
        spine_darken      = int(data.get("spine_darken", 180)),
        cover_shape       = _cover_shape(data.get("cover_shape")),
        **_cover_slots(data, int(cv["width"]), int(cv["height"]), has_spine),
    )


def _cover_shape(given: dict | None) -> CoverShape | None:
    if given is None:
        return None
    if not isinstance(given, dict):
        raise TypeError(f"cover_shape must be a JSON object, not {type(given).__name__}")
    return CoverShape(given["kind"], float(given.get("radius", 0)), float(given.get("hole", 0)))


def _cover_slots(data: dict, w: int, h: int, has_spine: bool) -> dict[str, LogoSlot]:
    """The logo spaces on the cover.  Older profiles have no space for the top and bottom logos."""
    slots = {}
    for name, key in COVER_SLOTS.items():
        if (given := data.get(key)) is not None:
            x = given.get("center_x")
            slots[key] = replace(_slot(given), center_x=None if x is None else int(x))
        elif name != "game" and not has_spine:
            slots[key] = default_cover_slot(name, w, h)
    return slots


def _check_layout(layout: SpineLayout, spine_h: int) -> None:
    """Reject what ``build_spine`` would refuse on every cover."""
    if not 0.0 <= layout.logo_alpha <= 1.0:
        raise ValueError(f"logo_alpha={layout.logo_alpha} is out of bounds [0, 1]")
    for name in ("game", "top", "bottom"):
        slot = getattr(layout, name)
        if not (1 <= slot.max_w <= MAX_DIM and 1 <= slot.max_h <= MAX_DIM):
            raise ValueError(f"spine_layout.{name}: max_w and max_h must be from 1 to {MAX_DIM}")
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
