"""
core/setups.py — What each button does in each game
=====================================================
The texts are in one CSV file, which a spreadsheet program can open: one line for
each game and one column for each button.  A line without a game is the setup of
the system, for all its games without a line of their own.  Pure logic;
``core.pipeline`` reads and writes the file.

A second, small file has the hotkeys: buttons that do the same in all games, such as
"save state".
"""

from __future__ import annotations

import csv
import io
import unicodedata
from typing import NamedTuple

from .models import BUTTONS

_FIRST = ("system", "game")

HOTKEYS_FILE = "hotkeys.csv"   # beside the file with the setups
MAX_HOTKEYS  = 4               # that the picture has space for
HOTKEY_BUTTONS = tuple(name for name in BUTTONS if name != "dpad" and not name.endswith("_stick"))


def _key(text: str) -> str:
    # macOS stores accents as separate characters
    return " ".join(unicodedata.normalize("NFC", text).casefold().split())


def _delimiter_of(line: str) -> str:
    # A spreadsheet program can write ";" or a tab: that depends on the language of the computer.
    return max(",;\t", key=line.count)


class Hotkey(NamedTuple):
    """What one button, or two buttons together, do in all games."""
    buttons: tuple[str, ...]
    action:  str


def parse_hotkeys(text: str) -> list[Hotkey]:
    """The hotkeys in the text of a CSV file.  Raises ``ValueError`` with the reason."""
    lines = [line for line in text.removeprefix("\ufeff").splitlines() if line.strip(" ,;\t")]
    if not lines:
        return []
    try:
        rows = list(csv.reader(lines, delimiter=_delimiter_of(lines[0])))
    except csv.Error as exc:
        raise ValueError(f"not a CSV file ({exc})") from exc
    if [_key(name) for name in rows[0][:2]] != ["buttons", "action"]:
        raise ValueError("the first line must be: buttons,action")
    hotkeys = []
    for row in rows[1:]:
        names  = tuple(_key(name).replace(" ", "_") for name in row[0].split("+"))
        action = " ".join(row[1].split()) if len(row) > 1 else ""
        if wrong := [name for name in names if name not in HOTKEY_BUTTONS]:
            raise ValueError(f"{wrong[0]!r} is not a button. Use one or two of: {', '.join(HOTKEY_BUTTONS)}")
        if len(names) > 2:
            raise ValueError(f"{row[0]!r} has more than two buttons")
        if action:
            hotkeys.append(Hotkey(names, action))
    if len(hotkeys) > MAX_HOTKEYS:
        raise ValueError(f"the picture has space for {MAX_HOTKEYS} hotkeys, not for {len(hotkeys)}")
    return hotkeys


def hotkeys_text(hotkeys: list[Hotkey]) -> str:
    """The contents of the file with *hotkeys*."""
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\r\n")
    writer.writerow(("buttons", "action"))
    writer.writerows(("+".join(hotkey.buttons), hotkey.action) for hotkey in hotkeys)
    return out.getvalue()


class Setups:
    """The lines of the file.  A button is known by its position: see ``BUTTONS``."""

    def __init__(self, text: str = "") -> None:
        """Raises ``ValueError`` when *text* has no column with the name of a button."""
        self._delimiter = ","
        self._columns   = [*_FIRST, *BUTTONS]
        self._rows: dict[tuple[str, str], dict[str, str]] = {}   # (system, game) → columns
        lines = text.removeprefix("\ufeff").splitlines(keepends=True)
        if not any(line.strip() for line in lines):
            return
        self._delimiter = _delimiter_of(lines[0])
        try:
            reader = csv.reader(lines, delimiter=self._delimiter)
            header = [_key(name).replace(" ", "_") for name in next(reader)]
            if not set(header) & set(BUTTONS):
                raise ValueError(f"the first line must have the names of the columns: {', '.join(self._columns)}")
            self._columns = [name for name in header if name] + [name for name in self._columns if name not in header]
            for cells in reader:
                row = {name: cell.strip() for name, cell in zip(header, cells) if name}
                if any(row.values()):
                    self._rows[_key(row.get("system", "")), _key(row.get("game", ""))] = row
        except csv.Error as exc:
            raise ValueError(f"not a CSV file ({exc})") from exc

    def __eq__(self, other: object) -> bool:
        def filled(setups: Setups) -> dict:
            return {key: {name: text for name, text in row.items() if text} for key, row in setups._rows.items()}

        return isinstance(other, Setups) and filled(self) == filled(other)

    __hash__ = None   # type: ignore[assignment]

    @property
    def systems(self) -> list[str]:
        """The names of the systems, as they are written in the file."""
        names: dict[str, str] = {}
        for (key, _), row in self._rows.items():
            if key:
                names.setdefault(key, row["system"])
        return sorted(names.values(), key=str.casefold)

    def own(self, system: str, game: str) -> dict[str, str] | None:
        """The actions of *game*, or with an empty *game* of the system; ``None`` when all are empty."""
        row = self._rows.get((_key(system), _key(game)), {})
        return {name: row[name] for name in BUTTONS if row.get(name)} or None

    def actions(self, system: str, game: str) -> dict[str, str]:
        """The actions that the picture of *game* shows: its own, or the ones of the system."""
        return self.own(system, game) or self.own(system, "") or {}

    def put(self, system: str, game: str, actions: dict[str, str]) -> None:
        """Set all the actions of *game*, or with an empty *game* of the system.  Without actions, the line goes."""
        key = _key(system), _key(game)
        if any(actions.values()):
            row = self._rows.setdefault(key, {"system": system.strip(), "game": game.strip()})
            row.update({name: " ".join(actions.get(name, "").split()) for name in BUTTONS})
        else:
            self._rows.pop(key, None)

    def text(self) -> str:
        """The contents of the file.  Other columns of the user stay."""
        out = io.StringIO()
        writer = csv.DictWriter(out, self._columns, restval="", delimiter=self._delimiter, lineterminator="\r\n")
        writer.writeheader()
        writer.writerows(self._rows[key] for key in sorted(self._rows))
        return out.getvalue()
