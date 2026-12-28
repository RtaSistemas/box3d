"""
gui/menu_entry.py — box3d in the application menu of a Linux desktop
====================================================================
A Linux program is one file and cannot have an icon.  The menu, the taskbar and
the file manager take the name and the icon from a ``.desktop`` file.  It is
outside the folder of box3d, thus the window asks before it writes the file.
"""
from __future__ import annotations

import logging
import os
import re
import shutil
import sys
from pathlib import Path

log = logging.getLogger(__name__)

ICON     = Path(__file__).with_name("icon.png")
WM_CLASS = "Box3d"   # the class of the window: with it, the taskbar finds the icon


def _data_home() -> Path:
    home = Path(os.environ.get("XDG_DATA_HOME", ""))
    return home if home.is_absolute() else Path.home() / ".local" / "share"


def entry_file() -> Path:
    return _data_home() / "applications" / "box3d.desktop"


def _program_of_entry() -> Path | None:
    """The program that the entry in the menu starts."""
    try:
        found = re.search(r"^TryExec=(.+)$", entry_file().read_text(encoding="utf-8"), re.M)
    except (OSError, UnicodeDecodeError):
        return None
    return Path(found[1].replace("\\\\", "\\")) if found else None


def write_entry(program: Path) -> bool:
    """Put *program* in the menu; ``False`` if the files cannot be written."""
    icon = _data_home() / "icons" / "hicolor" / "256x256" / "apps" / "box3d.png"
    path = str(program)
    # Rules of the Desktop Entry Specification: quotes for the command line, then the backslashes of the file.
    command = re.sub(r'(["`$\\])', r"\\\1", path).replace("%", "%%").replace("\\", "\\\\")
    text = ("[Desktop Entry]\n"
            "Type=Application\n"
            "Name=box3d\n"
            "Comment=3D box art from flat game covers\n"
            f"TryExec={path.replace(chr(92), chr(92) * 2)}\n"
            f'Exec="{command}"\n'
            f"Icon={icon}\n"
            f"StartupWMClass={WM_CLASS}\n"
            "Categories=Graphics;\n")
    try:
        for folder in (icon.parent, entry_file().parent):
            folder.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ICON, icon)
        entry_file().write_text(text, encoding="utf-8")
    except OSError as exc:
        log.warning("Cannot add box3d to the menu: %s", exc)
        return False
    return True


def must_ask(answered: bool) -> bool:
    """Ask "Add box3d to the menu?"  Corrects the entry without a question if the program is in a new folder."""
    if sys.platform != "linux" or not getattr(sys, "frozen", False):
        return False
    program, listed = Path(sys.executable), _program_of_entry()
    if listed == program:
        return False
    if listed and not listed.exists():   # the user agreed before, and then moved the program
        write_entry(program)
        return False
    return not answered
