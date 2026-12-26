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
            labels/      <- optional per-cover labels, for cartridges
          output/
            converted/   <- rendered 3-D box art written here
            logs/        <- log files when --log-file="" is used
    """
    for sub in (
        "inputs/covers",
        "inputs/marquees",
        "inputs/labels",
        "output/converted",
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
    try:
        # Windows builds may carry the JSON with CRLF line endings.
        spec = (directory / "profile.json").read_bytes().replace(b"\r\n", b"\n")
        mask = directory / "cover_mask.png"
        return hashlib.sha256(spec + (directory / "template.png").read_bytes()
                              + (mask.read_bytes() if mask.exists() else b"")).hexdigest()
    except OSError:
        return ""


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
    current = {p.name: _profile_digest(p) for p in sorted(src.iterdir()) if p.is_dir()}

    for name, digest in current.items():
        target = dest / name
        if not target.exists():
            log.info("Built-in profile added: %s", name)
        elif (found := _profile_digest(target)) == digest or found != installed.get(name):
            continue
        else:
            log.info("Built-in profile updated: %s", name)
        shutil.copytree(src / name, target, dirs_exist_ok=True)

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

    Returns the path that should be used as the default ``--profiles-dir``.
    """
    if not getattr(sys, "frozen", False):
        return _BUNDLE / "profiles"          # dev: already on disk, editable

    dest = Path(sys.executable).parent / "profiles"
    try:
        dest.mkdir(exist_ok=True)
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
