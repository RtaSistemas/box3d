"""
gui/gamepad_tab.py — Gamepad tab
==================================
One picture for each game with what each button of a gamepad does.

The texts are in a CSV file: one setup for the system and, for the games that need it,
their own.  The tab saves them while the user types.  The covers, the marquees and the
piece at the bottom come from the Control tab.
"""
from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from tkinter import filedialog

import customtkinter as ctk
from PIL import Image

from cli.bootstrap import _DATA
from core.models import BUTTONS, GAMEPAD_CANVAS, GamepadButton, GamepadOptions, SYMBOLS
from core.pipeline import (
    GamepadPipeline, copy_setups, read_hotkeys, read_setups, save_hotkeys, save_setup, scan_covers,
)
from core.setups import HOTKEY_BUTTONS, Hotkey, MAX_HOTKEYS, Setups

from .batch_tab import BatchTab
from .constants import _ACCENT, _BG, _BORDER, _DIM, _ERROR, _PANEL, _PANEL2, _TEXT
from .fonts import F
from .forms import size_percent
from .widgets import (
    Choice, CoverList, browse_folder, button, count_covers, fitted, path_row, row, section, set_active,
    show_file, switch,
)

_PIECES = {"none": "Nothing", "cartridge": "Cartridge", "disc": "Disc", "box": "3D box"}
_NAMES  = {"dpad": "D-pad", "left_stick": "Left stick", "right_stick": "Right stick"}   # without a label


class GamepadCovers(CoverList):
    """The covers, with a note for each one without a setup of its own."""

    _FILTERS = ("All", "Own setup", "System setup", "Failed")

    def __init__(self, *args, **options) -> None:
        self.own: set[Path] = set()
        self.system_setup   = False    # the system has a setup
        super().__init__(*args, **options)

    def _matches(self, cover: Path, which: str) -> bool:
        if which.endswith("setup"):
            return (cover in self.own) == (which == "Own setup")
        return super()._matches(cover, which)

    def _texts(self, cover: Path) -> tuple[str, str]:
        name, _ = super()._texts(cover)
        setup   = "own setup" if cover in self.own else "system setup" if self.system_setup else "no setup"
        return name, self._RESULTS.get(self.results.get(cover, ""), setup)

    def _tag(self, cover: Path) -> str:
        without = cover not in self.own and not self.system_setup
        return super()._tag(cover) or ("warn" if without and cover not in self.results else "")

    def set_setups(self, setups: Setups, system: str) -> None:
        own    = {cover for cover in self.marquees if setups.own(system, cover.stem)}
        common = setups.own(system, "") is not None
        if (own, common) != (self.own, self.system_setup):
            self.own, self.system_setup = own, common
            self._fill()


def _label(name: str, spec: GamepadButton) -> str:
    """The name of a button in the window."""
    return _NAMES.get(name) or (spec.label.capitalize() if spec.label in SYMBOLS else spec.label)


class HotkeyFields(ctk.CTkFrame):
    """One line for each hotkey: a button, a second button or nothing, and the text."""

    _ALONE = "–"

    def __init__(self, parent: ctk.CTkFrame, on_change: Callable[[], None]) -> None:
        super().__init__(parent, fg_color="transparent")
        self._on_change = on_change
        self._filling   = False                                   # the program changes the fields, not the user
        self._labels    = {name: name.upper() for name in HOTKEY_BUTTONS}
        self._buttons   = [["select", ""] for _ in range(MAX_HOTKEYS)]   # "": no second button
        self._texts     = [ctk.StringVar() for _ in range(MAX_HOTKEYS)]
        self._boxes: list[list[ctk.CTkComboBox]] = []
        for i, text in enumerate(self._texts):
            text.trace_add("write", self._changed)
            line  = row(self)
            boxes = []
            for side in (0, 1):
                if side:
                    ctk.CTkLabel(line, text="+", width=14, font=F(12), text_color=_DIM).pack(side="left")
                box = ctk.CTkComboBox(
                    line, values=[], width=84, height=26, state="readonly", fg_color=_BG, button_color=_BORDER,
                    border_color=_BORDER, border_width=1, text_color=_TEXT, dropdown_fg_color=_PANEL2, font=F(12),
                    command=lambda label, i=i, side=side: self._choose(i, side, label))
                box.pack(side="left")
                boxes.append(box)
            ctk.CTkEntry(line, textvariable=text, height=26, fg_color=_BG, border_color=_BORDER, border_width=1,
                         text_color=_TEXT, font=F(12)).pack(side="left", fill="x", expand=True, padx=(6, 0))
            self._boxes.append(boxes)

    @property
    def hotkeys(self) -> list[Hotkey]:
        """The lines with a text."""
        return [Hotkey(tuple(name for name in names if name), " ".join(text.get().split()))
                for names, text in zip(self._buttons, self._texts) if text.get().strip()]

    def show(self, hotkeys: list[Hotkey]) -> None:
        if hotkeys == self.hotkeys:
            return   # a button that is chosen before its text is written stays
        self._filling = True
        for i, text in enumerate(self._texts):
            hotkey = hotkeys[i] if i < len(hotkeys) else Hotkey(("select",), "")
            self._buttons[i] = [*hotkey.buttons, ""][:2]
            text.set(hotkey.action)
        self._filling = False
        self._show_labels()

    def set_gamepad(self, buttons: dict[str, GamepadButton]) -> None:
        """Use the names that the buttons have on this gamepad."""
        self._labels = {name: _label(name, buttons[name]) for name in HOTKEY_BUTTONS if name in buttons}
        self._show_labels()

    def _show_labels(self) -> None:
        for names, boxes in zip(self._buttons, self._boxes):
            for side, (name, box) in enumerate(zip(names, boxes)):
                box.configure(values=[self._ALONE] * side + list(self._labels.values()))
                box.set(self._labels.get(name, name.upper()) if name else self._ALONE)

    def _choose(self, i: int, side: int, label: str) -> None:
        self._buttons[i][side] = next((name for name, text in self._labels.items() if text == label), "")
        self._changed()

    def _changed(self, *_) -> None:
        if not self._filling:
            self._on_change()


class GamepadTab(BatchTab):

    PREFIX = "gamepad"
    NOUN   = "picture", "pictures"
    CANVAS = GAMEPAD_CANVAS
    LIST   = GamepadCovers

    def __init__(self, *args, **options) -> None:
        self._setups  = Setups()
        self._unsaved: dict[tuple[str, str], dict[str, str]] = {}   # (system, game) → actions
        self._hotkeys_unsaved = False
        self._edited  = "", ""          # the system and the game of the texts on the right
        self._cover: Path | None = None   # the last one that was chosen
        self._filling = False           # the program changes the texts, not the user
        super().__init__(*args, **options)
        self._show_piece()
        self._show_scope()
        self._setups_var.trace_add("write", self._other_file)
        self._system_var.trace_add("write", self._show_setup)
        self._scope_var.trace_add("write", self._show_setup)
        for var in (self._marquee_var, self._piece_var, self._gamepad_var, self._system_var, self._hotkeys_var):
            var.trace_add("write", self._request_preview)
        self._piece_var.trace_add("write", self._show_piece)
        self._gamepad_var.trace_add("write", self._show_gamepad)
        self._hotkeys_var.trace_add("write", self._show_hotkeys)
        self._show_hotkeys()

    def _make_variables(self) -> dict[str, ctk.Variable]:
        text = ctk.StringVar
        self._output_var.set(str(_DATA / "output" / "gamepads"))
        self._setups_var  = text(value=str(_DATA / "inputs" / "setups.csv"))
        self._gamepad_var = text(value="xbox360")
        self._marquee_var = ctk.BooleanVar(value=True)
        self._piece_var   = text(value="cartridge")
        self._hotkeys_var = ctk.BooleanVar(value=True)
        self._system_var  = text()
        self._scope_var   = text(value="system")
        self._actions     = {name: text() for name in BUTTONS}
        for var in self._actions.values():
            var.trace_add("write", self._typed)
        return {"setups_file": self._setups_var, "controller": self._gamepad_var, "marquee": self._marquee_var,
                "piece": self._piece_var, "system": self._system_var, "hotkeys": self._hotkeys_var}

    # =========================================================================
    # Widgets
    # =========================================================================

    def _build_paths(self, card: ctk.CTkFrame) -> None:
        path_row(card, "Setups", self._setups_var, None, width=78)
        line = row(card)
        line.grid_columnconfigure((0, 1), weight=1, uniform="csv")
        button(line, "Open CSV…", self._open_csv, height=26).grid(row=0, column=0, sticky="ew", padx=(0, 3))
        button(line, "Save CSV as…", self._save_csv_as, height=26).grid(row=0, column=1, sticky="ew", padx=(3, 0))
        path_row(card, "Output", self._output_var, browse_folder, width=78)

    def _build_options(self, right: ctk.CTkFrame) -> None:
        self._tiles_row = row(section(right, "Controller"))
        self._tiles: dict[str, ctk.CTkButton] = {}

        card = section(right, "Pieces")
        line = row(card)
        switch(line, "Marquee", self._marquee_var).pack(side="left")
        self._marquee = ctk.CTkLabel(line, text="", width=70, height=36, font=F(11), text_color=_DIM)
        self._marquee.pack(side="right")
        Choice(row(card), self._piece_var, _PIECES).pack(fill="x")
        self._piece = row(card)
        self._piece_picture = ctk.CTkLabel(self._piece, text="", width=56, height=44, text_color=_DIM)
        self._piece_picture.pack(side="left")
        button(self._piece, "Change", lambda: self._change(self._piece_var.get())).pack(side="right")
        self._piece_name = ctk.CTkLabel(self._piece, text="", font=F(12), text_color=_TEXT, anchor="w")
        self._piece_name.pack(side="left", fill="x", expand=True, padx=8)
        ctk.CTkLabel(card, text="It uses its options of the Control tab.", font=F(11), text_color=_DIM,
                     height=18).pack(anchor="w", padx=12, pady=(0, 6))

        card = section(right, "Setup")
        line = row(card)
        ctk.CTkLabel(line, text="System", font=F(12), text_color=_DIM, width=60, anchor="w").pack(side="left")
        self._systems = ctk.CTkComboBox(
            line, variable=self._system_var, values=[], height=26, fg_color=_BG, button_color=_BORDER,
            border_color=_BORDER, border_width=1, text_color=_TEXT, dropdown_fg_color=_PANEL2, font=F(12))
        self._systems.pack(side="left", fill="x", expand=True)
        self._setup = ctk.CTkFrame(card, fg_color="transparent")
        self._setup.pack(fill="x")
        Choice(row(self._setup), self._scope_var, {"system": "All games", "game": "This game"}).pack(fill="x")
        self._setup_note = ctk.CTkLabel(self._setup, text="", justify="left", font=F(11), text_color=_DIM, anchor="w")
        self._setup_note.pack(fill="x", padx=12)
        self._rows: dict[str, tuple[ctk.CTkFrame, ctk.CTkLabel, ctk.CTkLabel]] = {}
        for name in BUTTONS:
            line    = row(self._setup)
            picture = ctk.CTkLabel(line, text="", width=48, height=26, text_color=_DIM)
            picture.pack(side="left")
            label = ctk.CTkLabel(line, text="", width=74, font=F(12), text_color=_DIM, anchor="w")
            label.pack(side="left", padx=(6, 0))
            ctk.CTkEntry(line, textvariable=self._actions[name], height=26, fg_color=_BG, border_color=_BORDER,
                         border_width=1, text_color=_TEXT, font=F(12)).pack(side="left", fill="x", expand=True)
            self._rows[name] = line, picture, label
        ctk.CTkLabel(card, text="A button without a text is not used:\nit stays gray in the picture.",
                     justify="left", font=F(11), text_color=_DIM).pack(anchor="w", padx=12, pady=(2, 8))

        card = section(right, "Hotkeys")
        switch(row(card), "Show in the picture", self._hotkeys_var).pack(side="left")
        self._hotkeys = HotkeyFields(card, self._typed_hotkey)
        self._hotkeys.pack(fill="x")
        ctk.CTkLabel(card, text="The same for all games and all systems.\nExample: SELECT + START, Exit game",
                     justify="left", font=F(11), text_color=_DIM).pack(anchor="w", padx=12, pady=(2, 8))

    # =========================================================================
    # Gamepad and piece
    # =========================================================================

    def _show_profiles(self) -> None:
        self._show_gamepads()
        self._show_piece()

    def _show_gamepads(self) -> None:
        """One button for each drawing in the folder of the profiles."""
        gamepads = self._control.gamepads
        if list(gamepads) == list(self._tiles):
            return
        for tile in self._tiles.values():
            tile.destroy()
        self._tiles = {}
        self._tiles_row.grid_columnconfigure((0, 1, 2), weight=1, uniform="tile")
        for i, (name, gamepad) in enumerate(gamepads.items()):
            with Image.open(gamepad.picture()) as img:
                image = fitted(img.crop(img.getbbox()), 84, 56)
            tile = self._tiles[name] = ctk.CTkButton(
                self._tiles_row, text=gamepad.title, image=image, compound="top", height=88, width=90,
                corner_radius=8, border_width=1, fg_color=_PANEL, hover_color=_BORDER, font=F(11),
                command=lambda name=name: self._gamepad_var.set(name))
            tile.grid(row=i // 3, column=i % 3, sticky="ew", padx=2, pady=2)
        if gamepads and self._gamepad_var.get() not in gamepads:
            self._gamepad_var.set(next(iter(gamepads)))
        self._show_gamepad()

    def _show_gamepad(self, *_) -> None:
        """Mark the chosen drawing, and show its buttons beside the texts."""
        chosen = self._gamepad_var.get()
        for name, tile in self._tiles.items():
            tile.configure(border_color=_ACCENT if name == chosen else _BORDER,
                           text_color=_TEXT if name == chosen else _DIM)
        gamepad = self._control.gamepads.get(chosen)
        if gamepad is None:
            return
        for line, *_rest in self._rows.values():
            line.pack_forget()
        for name, spec in gamepad.buttons.items():
            line, picture, label = self._rows[name]
            with Image.open(gamepad.picture(name)) as img:
                picture.configure(image=fitted(img.crop(img.getbbox()), 48, 26))
            text = _label(name, spec)
            label.configure(text=f"Button {text}" if len(text) == 1 else text)
            line.pack(fill="x", padx=12, pady=2)
        self._hotkeys.set_gamepad(gamepad.buttons)

    def _show_piece(self, *_) -> None:
        kind = self._piece_var.get()
        set_active(self._piece, kind != "none")
        name  = self._control.form(kind).profile.get() if kind != "none" else ""
        image = self._control.picture(name)
        self._piece_picture.configure(image=fitted(image, 56, 44) if image else "")
        self._piece_name.configure(text=name)

    def _show_hotkeys(self, *_) -> None:
        set_active(self._hotkeys, self._hotkeys_var.get())

    # =========================================================================
    # Setups
    # =========================================================================

    _CSV = [("CSV files", "*.csv"), ("All files", "*")]

    def _open_csv(self) -> None:
        """Use the setups of a different file."""
        old    = Path(self._setups_var.get().strip())
        chosen = filedialog.askopenfilename(title="Open a file with setups", initialdir=str(old.parent), filetypes=self._CSV)
        if not chosen:
            return
        try:
            systems = read_setups(Path(chosen)).systems
        except (OSError, ValueError) as exc:
            self._bar.log(f"✘  The file is not open: {exc}", "error")
            return
        # The last words that the user wrote are for the old file.
        if (self._unsaved or self._hotkeys_unsaved) and not self._save_setups():
            return
        self._setups_var.set(chosen)
        if systems and self._system_var.get().strip().casefold() not in map(str.casefold, systems):
            self._system_var.set(systems[0])
        self._bar.log(f"✔  Setups open: {chosen}")

    def _save_csv_as(self) -> None:
        """Write all setups to a different file, and go on with that one."""
        old    = Path(self._setups_var.get().strip())
        chosen = filedialog.asksaveasfilename(
            title="Save the setups as", initialdir=str(old.parent), initialfile=old.name,
            defaultextension=".csv", filetypes=self._CSV)
        if not chosen:
            return
        try:
            if self._hotkeys_unsaved and Path(chosen).parent == old.parent:   # the two files have the same hotkeys
                save_hotkeys(old, self._hotkeys.hotkeys)
            hotkeys = self._hotkeys.hotkeys
            same    = copy_setups(old, Path(chosen), self._unsaved, hotkeys)
            setups  = read_setups(Path(chosen))
        except (OSError, ValueError) as exc:
            self._bar.log(f"✘  The setups are not saved: {exc}", "error")
            return
        self._setups_var.set(chosen)
        # The contents are the same: the user goes on at the same place.
        self._cover, self._setups = self._covers.selected, setups
        self._show_setup()
        if same:
            self._hotkeys.show(hotkeys)
        self._bar.log(f"✔  Setups saved: {chosen}. box3d now uses this file")
        if not same:
            self._bar.log("⚠  That folder has a different hotkeys.csv: box3d uses the hotkeys in it")

    def _other_file(self, *_) -> None:
        self._setups = Setups()
        self._unsaved.clear()      # they were for the other file
        self._hotkeys_unsaved = False
        self._hotkeys.show([])
        self._cover  = None
        self._show_setup()
        self._later("scan", 400, self._start_scan)

    def _show_setup(self, *_) -> None:
        """Put the texts of the system or of the chosen game in the fields."""
        system, cover = self._system_var.get().strip(), self._covers.selected
        game    = cover.stem if cover and self._scope_var.get() == "game" else ""
        self._edited = system, game
        # A game without a setup starts with the one of the system.
        actions = self._setups.actions(system, game)
        self._filling = True
        for name, var in self._actions.items():
            if var.get() != (text := actions.get(name, "")):
                var.set(text)
        self._filling = False
        self._show_scope()

    def _show_scope(self) -> None:
        """Say which pictures the texts are for."""
        system, game = self._edited
        set_active(self._setup, bool(system))
        short = game if len(game) < 36 else f"{game[:34]}…"
        if not system:
            note = "First, write the name of the system."
        elif not game:
            note = f"For all games of {system}\nwithout a setup of their own."
        elif self._setups.own(system, game):
            note = f"Only for {short}.\nEmpty all fields to use the one of the system."
        else:
            note = f"{short} uses the setup of the system.\nA change here makes one for this game only."
        self._setup_note.configure(text=note)
        self._covers.set_setups(self._setups, system)
        if self._systems.cget("values") != (names := self._setups.systems):
            self._systems.configure(values=names)

    def _typed(self, *_) -> None:
        system, _game = self._edited
        if self._filling or not system:
            return
        actions = {name: var.get().strip() for name, var in self._actions.items()}
        self._setups.put(*self._edited, actions)
        self._unsaved[self._edited] = actions
        self._show_scope()
        self._later("save", 600, self._save_setups)
        self._request_preview()

    def _typed_hotkey(self) -> None:
        self._hotkeys_unsaved = True
        self._later("save", 600, self._save_setups)
        self._request_preview()

    def _save_setups(self) -> bool:
        """Write the changed setups and hotkeys.  After a problem they stay in the window, for the next time."""
        path = Path(self._setups_var.get().strip())
        try:
            for key, actions in list(self._unsaved.items()):
                self._setups = save_setup(path, *key, actions)
                del self._unsaved[key]
            if self._hotkeys_unsaved:
                save_hotkeys(path, self._hotkeys.hotkeys)
                self._hotkeys_unsaved = False
        except (OSError, ValueError) as exc:
            self._bar.log(f"✘  The setups are not saved: {exc}. Is the file open in another program?", "error")
            self._on_status("● SETUPS NOT SAVED", _ERROR)
            return False
        finally:
            for key, actions in self._unsaved.items():
                self._setups.put(*key, actions)
        self._later("scan", 400, self._start_scan)   # one that is at work can have the old file
        return True

    # =========================================================================
    # Covers
    # =========================================================================

    def _scan_work(self) -> tuple[tuple, Callable[[], object]]:
        covers, marquees = self._control.folders
        setups = self._setups_var.get().strip()
        return (covers, marquees, setups), lambda: (
            *scan_covers(Path(covers), Path(marquees) if marquees else None), read_setups(Path(setups)),
            read_hotkeys(Path(setups)))

    def _scanned(self, answer: tuple[dict, Setups, list[Hotkey]] | None) -> dict[Path, Path | None]:
        with_marquee, self._setups, hotkeys = answer or ({}, Setups(), self._hotkeys.hotkeys)
        if not self._hotkeys_unsaved:
            self._hotkeys.show(hotkeys)
        for key, actions in self._unsaved.items():
            self._setups.put(*key, actions)
        if not self._system_var.get().strip() and len(self._setups.systems) == 1:
            self._system_var.set(self._setups.systems[0])
        return with_marquee

    def _show_files(self) -> None:
        show_file(self._marquee, self._covers.marquees.get(self._covers.selected), 70, 36)
        cover, before = self._covers.selected, self._cover
        self._cover = cover
        # A picture with its own setup does not change with the one of the system.
        if cover and cover != before and self._setups.own(self._system_var.get(), cover.stem):
            self._scope_var.set("game")
        self._show_setup()

    def _warn(self) -> None:
        """Say which setup the covers without their own have."""
        missing = len(self._covers.marquees) - len(self._covers.own)
        if missing:
            has, use = ("has", "it uses") if missing == 1 else ("have", "they use")
            self._warn_once(f"⚠  {count_covers(missing)} {has} no setup of {'its' if missing == 1 else 'their'} own: " + (
                f"{use} the one of the system" if self._covers.system_setup else "all buttons are gray"))

    # =========================================================================
    # Render
    # =========================================================================

    def _build_pipeline(self, only: set[str] | None = None) -> GamepadPipeline:
        gamepad = self._control.gamepads.get(self._gamepad_var.get())
        if gamepad is None:
            raise ValueError("There is no drawing of a gamepad in the folder of the profiles.")
        output  = self._output_var.get().strip()
        if not output:
            raise ValueError("Output directory cannot be empty.")
        kind    = self._piece_var.get()
        workers = self._workers()
        covers, marquees = self._control.folders
        if not covers:
            raise ValueError("Choose the folder with the covers in the Control tab.")
        return GamepadPipeline(
            gamepad      = gamepad,
            setups       = Setups(self._setups.text()),   # a copy: the user can go on typing
            covers_dir   = Path(covers),
            output_dir   = Path(output),
            options      = GamepadOptions(
                system        = self._system_var.get().strip(),
                title_names   = self._control.names_list,
                output_format = self._format_var.get(),   # type: ignore[arg-type]
                output_size   = size_percent(self._size_var.get()),
                skip_existing = self._skip_var.get(),
                workers       = workers,
                dry_run       = self._dry_var.get(),
            ),
            piece        = self._control.pipeline(kind, output) if kind != "none" else None,
            marquees_dir = Path(marquees) if marquees and self._marquee_var.get() else None,
            only         = only,
            hotkeys      = self._hotkeys.hotkeys if self._hotkeys_var.get() else None,
            setups_file  = Path(file) if (file := self._setups_var.get().strip()) else None,
        )

    def _title(self, pipeline: GamepadPipeline) -> str:
        return f"Gamepad: {pipeline.gamepad.title}, {pipeline.options.system or 'no system'}"

    # =========================================================================
    # Config persistence
    # =========================================================================

    def _restore_config(self) -> None:
        super()._restore_config()
        if self._piece_var.get() not in _PIECES:
            self._piece_var.set("none")

    def save_config(self) -> None:
        if self._unsaved or self._hotkeys_unsaved:
            self._save_setups()
        super().save_config()
