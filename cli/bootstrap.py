"""
cli/bootstrap.py — Runtime path resolution and first-run bootstrap
===================================================================
Handles two concerns that must be resolved before any other import:

1. **Path roots** — ``_BUNDLE`` (read-only assets) and ``_DATA``
   (user-writable data directory) with correct semantics for both
   PyInstaller frozen bundles and normal Python execution.

2. **First-run bootstrap** — create the ``data/`` directory tree,
   copy profiles next to the executable, and write ``instructions.txt``.
"""

from __future__ import annotations

import hashlib
import json
import logging
import shutil
import sys
from pathlib import Path

from core.models import GAMEPAD_FOLDER, KIND_FOLDERS


# ---------------------------------------------------------------------------
# Runtime path roots
# ---------------------------------------------------------------------------

def _bundle_dir() -> Path:
    """Read-only asset root.

    Frozen (PyInstaller --onefile): ``sys._MEIPASS`` — the temporary
    directory where the bundle is extracted at startup.

    Development / pip install: project root (two levels above ``cli/``),
    which contains ``profiles/``, ``engine/``, etc.
    """
    if getattr(sys, "frozen", False):
        return Path(sys._MEIPASS)           # type: ignore[attr-defined]
    return Path(__file__).parent.parent


def _data_dir() -> Path:
    """User-writable data root.

    Frozen (PyInstaller --onefile): ``<folder containing the exe>/data``.
    This folder is next to the binary and persists between runs.

    Development / pip install: ``<project root>/data``.
    """
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent / "data"
    return Path(__file__).parent.parent / "data"


_BUNDLE = _bundle_dir()   # profiles/, templates — read-only
_DATA   = _data_dir()     # covers, output, logs — writable


# ---------------------------------------------------------------------------
# Bootstrap — create data/ tree on first run
# ---------------------------------------------------------------------------

def _bootstrap_data_dir() -> None:
    """Ensure the user-writable data tree exists.

    Creates the directory structure silently if absent.  All mkdir calls
    use ``exist_ok=True`` so the function is fully idempotent.

    Structure created::

        <_DATA>/
          inputs/
            covers/      <- drop cover images here
            marquees/    <- optional per-cover game marquees
            spines/      <- optional per-cover spines, for boxes
            labels/      <- optional per-cover labels, for cartridges
            discs/       <- optional per-cover art, for discs
            screenshots/ <- optional per-cover screenshots, for mixes
            setups.csv   <- written by the Gamepad tab
            hotkeys.csv  <- written by the Gamepad tab
          output/
            3dboxes/     <- rendered 3-D box art written here
            cartridges/  <- rendered cartridges written here
            discs/       <- rendered discs written here
            mixes/       <- mixes written here
            gamepads/    <- pictures of the controls written here
            archives/    <- ZIP files of the subfolders that are complete
            logs/        <- log files when --log-file="" is used
    """
    old, new = _DATA / "output" / "converted", _DATA / "output" / "3dboxes"   # the name up to v3.1.0
    if old.is_dir() and not new.exists():
        try:
            old.rename(new)
        except OSError as exc:   # for example open in another program; the window goes on with the old folder
            logging.getLogger("box3d.cli").warning("Cannot give %s its new name, 3dboxes: %s", old, exc)
    for sub in (
        "inputs/covers",
        "inputs/marquees",
        "inputs/spines",
        "inputs/labels",
        "inputs/discs",
        "inputs/screenshots",
        "output/3dboxes",
        "output/cartridges",
        "output/discs",
        "output/mixes",
        "output/gamepads",
        "output/archives",
        "output/logs",
    ):
        (_DATA / sub).mkdir(parents=True, exist_ok=True)


# Built-in profiles as shipped by every release up to v3.0.7RC, which kept no record.
_OLD_BUILTINS = {
    "arcade": "0b851936ec9c87ceb01238df3209102f7e276909af5827d2e98862aab6088bc8",
    "dvd":    "1dac35fc1a2066c8a734fd395b5b186c46597f94a7a2571102d4f053cef5a968",
    "mvs":    "4071984cd168624682f499e01f4d404092488a6f59558191c90451bb58a8d29d",
}


def _profile_digest(directory: Path) -> str:
    """Hash of the profile without its assets, which are the user's to add."""
    gamepad = directory / "gamepad.json"
    try:
        # Windows builds may carry the JSON with CRLF line endings.
        if gamepad.exists():
            spec = gamepad.read_bytes().replace(b"\r\n", b"\n")
            return hashlib.sha256(spec + b"".join(p.read_bytes() for p in sorted(directory.glob("*.png")))).hexdigest()
        spec = (directory / "profile.json").read_bytes().replace(b"\r\n", b"\n")
        more = (directory / name for name in ("cover_mask.png", "light.png"))
        return hashlib.sha256(spec + (directory / "template.png").read_bytes()
                              + b"".join(p.read_bytes() for p in more if p.exists())).hexdigest()
    except OSError:
        return ""


def _sort_profiles(root: Path) -> None:
    """
    Move the profiles that are directly in *root* to the folder of their type.

    Up to v3.0.8RC there was one folder for all.  Nothing is replaced: a name
    that the folder of the type already has stays where it is.
    """
    log = logging.getLogger("box3d.cli")
    for old in sorted(p for p in root.iterdir() if p.is_dir() and p.name not in KIND_FOLDERS.values()):
        spec = old / "profile.json"
        if spec.exists():
            try:
                data = json.loads(spec.read_text(encoding="utf-8"))
            except ValueError:
                data = None
            if not isinstance(data, dict):
                continue   # the registry tells the user about it
            kind = "box" if "spine" in data or "spine_quad" in data else "cartridge"
            new  = root / KIND_FOLDERS[kind] / old.name
            if not new.exists():
                new.parent.mkdir(exist_ok=True)
                old.rename(new)
                log.info("Profile moved: %s → %s", old.name, new)
        elif (new := root / KIND_FOLDERS["box"] / old.name).is_dir() and (old / "assets").is_dir():
            # An update with git moves the profile, but not the logos that the user added.
            for logo in (old / "assets").iterdir():
                target = new / "assets" / logo.name
                if not target.exists():
                    target.parent.mkdir(exist_ok=True)
                    logo.rename(target)
                    log.info("Logo moved: %s → %s", logo, target)


def _sync_profiles(src: Path, dest: Path) -> None:
    """
    Add the built-in profiles missing in *dest* and update the ones never edited.

    ``.builtin.json`` records what was installed: a profile that no longer
    matches it was edited by the user and is left alone.
    """
    log    = logging.getLogger("box3d.cli")
    record = dest / ".builtin.json"
    try:
        installed = _OLD_BUILTINS | json.loads(record.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        installed = dict(_OLD_BUILTINS)
    builtin = {p.name: p for folder in (*KIND_FOLDERS.values(), GAMEPAD_FOLDER) for p in sorted((src / folder).glob("*/"))}
    current = {name: _profile_digest(p) for name, p in builtin.items()}

    for name, digest in current.items():
        target = dest / builtin[name].relative_to(src)
        if not target.exists():
            log.info("Built-in profile added: %s", name)
        elif (found := _profile_digest(target)) == digest or found != installed.get(name):
            continue
        else:
            log.info("Built-in profile updated: %s", name)
        shutil.copytree(builtin[name], target, dirs_exist_ok=True)

    if installed != current:
        record.write_text(json.dumps(current, indent=2), encoding="utf-8")


def _bootstrap_profiles() -> Path:
    """Ensure an editable profiles/ directory exists next to the executable.

    In a frozen PyInstaller bundle:
      - Destination: ``<exe-dir>/profiles/``  (persistent, user-editable)
      - Source:      ``sys._MEIPASS/profiles/``  (read-only, inside the bundle)
      - First run:   the entire profiles/ tree is copied from the bundle.
      - Later runs:  new built-in profiles are added and the ones the user
                     never edited are updated.  Edited profiles are **never
                     overwritten**.

    In development (not frozen):
      - Returns ``<project_root>/profiles/`` directly — no copying needed.

    In both, profiles from a version with one folder for all types are moved
    to the folder of their type.

    Returns the path that should be used as the default ``--profiles-dir``.
    """
    frozen = getattr(sys, "frozen", False)
    dest   = (Path(sys.executable).parent if frozen else _BUNDLE) / "profiles"
    try:
        dest.mkdir(exist_ok=True)
        _sort_profiles(dest)
        if frozen:   # in development they are already on disk, editable
            _sync_profiles(_BUNDLE / "profiles", dest)
    except OSError as exc:   # e.g. a read-only folder: what is there still works
        logging.getLogger("box3d.cli").warning("Could not update %s: %s", dest, exc)
    return dest


_PROFILES = _bootstrap_profiles()   # editable profiles/ — next to the exe


# ---------------------------------------------------------------------------
# Bootstrap — instructions.txt on first run
# ---------------------------------------------------------------------------

_INSTRUCTIONS_TEMPLATE = Path(__file__).parent / "instructions_template.txt"

from core.version import __version__ as _VERSION  # noqa: E402


def _bootstrap_instructions() -> None:
    """Write instructions.txt next to the executable on first run only.

    The file is never overwritten — the user may edit or delete it freely.
    In development mode the file is written to the project root (harmless;
    add it to .gitignore if unwanted).
    """
    dest = _DATA.parent / "instructions.txt"
    if dest.exists():
        return

    try:
        content = _INSTRUCTIONS_TEMPLATE.read_text(encoding="utf-8")
        content = content.replace("{{VERSION}}", _VERSION)
        dest.write_text(content, encoding="utf-8")
    except OSError as exc:
        logging.getLogger("box3d.cli").debug(
            "Could not write instructions.txt: %s", exc
        )
