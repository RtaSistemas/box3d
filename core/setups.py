"""
core/setups.py — What each button does in each game
=====================================================
The texts are in one CSV file, which a spreadsheet program can open: one line for
each game and one column for each button.  A line without a game is the setup of
the system, for all its games without a line of their own.  Pure logic;
``core.pipeline`` reads and writes the file.
"""

from __future__ import annotations

import csv
import io
import unicodedata

from .models import BUTTONS

_FIRST = ("system", "game")


def _key(text: str) -> str:
    # macOS stores accents as separate characters
    return " ".join(unicodedata.normalize("NFC", text).casefold().split())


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
        # A spreadsheet program can write ";" or a tab: that depends on the language of the computer.
        self._delimiter = max(",;\t", key=lines[0].count)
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
