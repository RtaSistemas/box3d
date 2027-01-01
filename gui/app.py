"""
gui/app.py — Box3D Desktop GUI entry point
===========================================
Thin shell: window chrome, header (with inline tab nav + font scale controls),
and one content frame for each tab.

    Control  → gui/control_tab.py  (ControlTab)
    Designer → gui/designer_tab.py (DesignerTab)
    Mix      → gui/mix_tab.py      (MixTab)

Run directly::

    python -m gui.app

Or via the installed entrypoint::

    box3d-gui
"""
from __future__ import annotations

import re
import sys
from functools import partial
from pathlib import Path

try:
    from tkinter import messagebox

    import customtkinter as ctk
    from PIL import Image, ImageDraw, ImageFont
except ImportError as exc:
    sys.exit(f"The window of box3d cannot start: {exc}.\n"
             "It needs Tk (package python3-tk or python3-tkinter) and CustomTkinter (pip install \".[gui]\").\n"
             "The programs on the Releases page include everything: https://github.com/RtaSistemas/box3d/releases")

# ── Path bootstrap (works from both installed package and `python -m`) ────────
_ROOT = Path(__file__).parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from cli.bootstrap import (                                 # noqa: E402
    _bootstrap_data_dir, _bootstrap_instructions,
)
from cli.imagemagick import ensure_imagemagick               # noqa: E402

ensure_imagemagick()   # the tabs below import the engine, which needs the library

from gui.config import load_config, save_config             # noqa: E402
from gui.constants import (                                 # noqa: E402
    _VERSION, _BG, _PANEL, _PANEL2, _BORDER, _FILL, _OUTLINE, _ACCENT, _ACCENT2, _OK, _TEXT, _DIM,
)
from engine.title import DEFAULT_FONT                        # noqa: E402
from gui import fonts, menu_entry                           # noqa: E402
from gui.fonts import F                                     # noqa: E402
from gui.control_tab  import ControlTab                     # noqa: E402
from gui.designer_tab import DesignerTab                    # noqa: E402
from gui.mix_tab      import MixTab                         # noqa: E402
from gui.gamepad_tab  import GamepadTab                     # noqa: E402
from gui.widgets      import MenuQuestion, set_icon         # noqa: E402

ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")
for _field in ("CTkEntry", "CTkComboBox"):   # as the buttons
    ctk.ThemeManager.theme[_field]["corner_radius"] = 8
ctk.ThemeManager.theme["CTkScrollbar"]["border_spacing"] = 5   # thin, because the color is bright


def name_picture(size: int) -> ctk.CTkImage:
    """
    The cube and the name of the program, for letters of *size* pixels.

    A picture, because Tk can use a font file only after a copy to the folder of the user (ADR-027).
    """
    sharp = 3   # for screens with a display scaling
    font  = ImageFont.truetype(str(DEFAULT_FONT), size * sharp)
    cube, gap = round(size * 1.2) * sharp, round(size * .4) * sharp
    first = font.getlength("BOX")
    image = Image.new("RGBA", (round(cube + gap + first + font.getlength("3D")) + sharp, cube))
    with Image.open(Path(__file__).with_name("icon.png")) as icon:
        image.paste(icon.convert("RGBA").resize((cube, cube), Image.Resampling.LANCZOS))
    paint = ImageDraw.Draw(image)
    top, bottom = font.getbbox("BOX3D")[1::2]
    y = (cube - top - bottom) / 2
    paint.text((cube + gap, y), "BOX", font=font, fill=_ACCENT)
    paint.text((cube + gap + first, y), "3D", font=font, fill=_ACCENT2)
    return ctk.CTkImage(image, size=(image.width / sharp, image.height / sharp))


class App(ctk.CTk):
    """Main application window — header with inline tab switcher, no CTkTabview."""

    def __init__(self) -> None:
        super().__init__(className=menu_entry.WM_CLASS)

        set_icon(self)
        self.title(f"BOX3D v{_VERSION} — Desktop")
        self._restore_size()
        self.minsize(1120, 640)
        self.configure(fg_color=_BG)

        self.grid_rowconfigure(0, weight=0)   # header
        self.grid_rowconfigure(1, weight=1)   # content
        self.grid_columnconfigure(0, weight=1)

        self._build_header()
        self._build_content()
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self._fix_text_keys()

    def offer_menu_entry(self) -> None:
        """Linux, first start: ask before box3d writes in the menu of the desktop."""
        if not menu_entry.must_ask(load_config().get("menu_entry") is not None):
            return
        answer = MenuQuestion(self).answer()
        if answer is None:   # Escape: ask again on the next start
            return
        if answer and not menu_entry.write_entry(Path(sys.executable)):
            messagebox.showerror("Menu", f"box3d cannot write this file:\n{menu_entry.entry_file()}")
            return
        save_config(load_config() | {"menu_entry": answer})

    def _fix_text_keys(self) -> None:
        """On Linux, Tk keeps old habits: Ctrl+A goes to the line start and a paste keeps the selected text."""
        if self.tk.call("tk", "windowingsystem") != "x11":
            return
        for key in ("<Control-a>", "<Control-A>"):       # A: with Caps Lock
            self.event_delete("<<LineStart>>", key)
            self.event_add("<<SelectAll>>", key)
        paste = self.bind_class("Entry", "<<Paste>>")
        self.bind_class("Entry", "<<Paste>>",
                        "if {![catch {clipboard get}]} {catch {%W delete sel.first sel.last}}\n" + paste)

    # =========================================================================
    # Header — BOX3D title + version + inline tab nav + font scale + status
    # =========================================================================

    def _build_header(self) -> None:
        hdr = ctk.CTkFrame(self, fg_color=_PANEL, corner_radius=0, height=56)
        hdr.grid(row=0, column=0, sticky="ew")
        hdr.grid_propagate(False)
        hdr.grid_rowconfigure(0, weight=1)
        ctk.CTkFrame(hdr, fg_color=_BORDER, height=1, corner_radius=0).place(relx=0, rely=1, relwidth=1, anchor="sw")
        # col 7 expands to push right-side controls to the edge
        hdr.grid_columnconfigure(7, weight=1)

        # ── Logo ──────────────────────────────────────────────────────────────
        brand = ctk.CTkLabel(hdr, text="")
        brand.grid(row=0, column=0, columnspan=2, padx=(16, 8))
        fonts.on_scale(lambda: brand.configure(image=name_picture(round(25 * fonts.get_scale()))))

        ctk.CTkLabel(
            hdr, text=f"v{_VERSION}",
            font=F(10),
            text_color=_DIM,
        ).grid(row=0, column=2, padx=(0, 20))

        # ── Tab nav buttons ───────────────────────────────────────────────────
        # Store the two font objects so _switch_tab can reuse them without
        # creating new CTkFont instances on every tab switch (avoids registry growth).
        self._font_nav_active = F(13, "bold")
        self._font_nav_dim    = F(13)

        self._nav: dict[str, ctk.CTkButton] = {}
        self._nav_line = ctk.CTkFrame(hdr, fg_color=_ACCENT, width=1, height=3, corner_radius=0)   # below the open tab
        for column, (name, width) in enumerate((("Control", 96), ("Designer", 118), ("Mix", 80), ("Gamepad", 112)), start=3):
            self._nav[name] = ctk.CTkButton(
                hdr, text=name,
                width=width, height=50, corner_radius=0,
                fg_color="transparent", hover_color=_PANEL2,
                border_width=0,
                text_color=_TEXT if name == "Control" else _DIM,
                font=self._font_nav_active if name == "Control" else self._font_nav_dim,
                command=partial(self._switch_tab, name),
            )
            self._nav[name].grid(row=0, column=column)
        self._nav_line.grid(row=0, column=3, sticky="sew")

        # col 7 spacer
        ctk.CTkFrame(hdr, fg_color="transparent", width=0).grid(row=0, column=7, sticky="ew")

        # ── Font scale controls ───────────────────────────────────────────────
        self._scale_label = ctk.CTkLabel(
            hdr, text=f"{fonts.scale_pct()}%",
            font=F(10),
            text_color=_DIM,
            width=36,
        )

        ctk.CTkButton(
            hdr, text="A-",
            width=28, height=28, corner_radius=8,
            fg_color=_PANEL2, hover_color=_FILL,
            border_width=1, border_color=_OUTLINE,
            text_color=_TEXT,
            font=F(10),
            command=self._font_decrease,
        ).grid(row=0, column=8, padx=(0, 2))

        self._scale_label.grid(row=0, column=9, padx=2)

        ctk.CTkButton(
            hdr, text="A+",
            width=28, height=28, corner_radius=8,
            fg_color=_PANEL2, hover_color=_FILL,
            border_width=1, border_color=_OUTLINE,
            text_color=_TEXT,
            font=F(11),
            command=self._font_increase,
        ).grid(row=0, column=10, padx=(2, 12))

        # ── Status label ──────────────────────────────────────────────────────
        self._status_label = ctk.CTkLabel(
            hdr, text="✔ Ready",
            font=F(11),
            text_color=_OK,
        )
        self._status_label.grid(row=0, column=11, padx=16)

    # =========================================================================
    # Content area — three frames, one visible at a time
    # =========================================================================

    def _build_content(self) -> None:
        content = ctk.CTkFrame(self, fg_color=_BG, corner_radius=0)
        content.grid(row=1, column=0, sticky="nsew")
        content.grid_rowconfigure(0, weight=1)
        content.grid_columnconfigure(0, weight=1)

        self._frames: dict[str, ctk.CTkFrame] = {}
        for name in self._nav:
            self._frames[name] = ctk.CTkFrame(content, fg_color=_BG, corner_radius=0)
            self._frames[name].grid(row=0, column=0, sticky="nsew")
            if name != "Control":
                self._frames[name].grid_remove()

        self._active_tab = "Control"
        self._status: dict[str, tuple[str, str]] = {}   # the last one of each tab
        self._control_tab  = ControlTab(
            self._frames["Control"], on_status_change=partial(self._update_status, "Control"),
            on_edit_profile=self.edit_profile,
        )
        self._designer_tab = DesignerTab(
            self._frames["Designer"],
            on_save=lambda _name: self._control_tab.reload_profiles(),
            on_use=self.reload_and_select_profile,
            on_open=self._open_in_designer,
            on_status=partial(self._update_status, "Designer"),
            control_cover=lambda: self._control_tab.chosen_cover,
        )
        self._mix_tab = MixTab(
            self._frames["Mix"], self._control_tab,
            on_status_change=partial(self._update_status, "Mix"),
        )
        self._gamepad_tab = GamepadTab(
            self._frames["Gamepad"], self._control_tab,
            on_status_change=partial(self._update_status, "Gamepad"),
        )

    # =========================================================================
    # Tab switching
    # =========================================================================

    def _switch_tab(self, name: str) -> None:
        self._active_tab = name
        for other, frame in self._frames.items():
            active = other == name
            frame.grid() if active else frame.grid_remove()
            self._nav[other].configure(text_color=_TEXT if active else _DIM,
                                       font=self._font_nav_active if active else self._font_nav_dim)
        self._nav_line.grid(column=self._nav[name].grid_info()["column"])
        if name != "Control":
            self.update_idletasks()
            {"Designer": self._designer_tab, "Mix": self._mix_tab, "Gamepad": self._gamepad_tab}[name].shown()
        text, color = self._status.get(name, ("✔ Ready", _OK))
        self._status_label.configure(text=text, text_color=color)

    # =========================================================================
    # Font scale
    # =========================================================================

    def _font_increase(self) -> None:
        new = fonts.step_up()
        fonts.set_scale(new)
        self._scale_label.configure(text=f"{fonts.scale_pct()}%")
        self._persist_scale()

    def _font_decrease(self) -> None:
        new = fonts.step_down()
        fonts.set_scale(new)
        self._scale_label.configure(text=f"{fonts.scale_pct()}%")
        self._persist_scale()

    def _restore_size(self) -> None:
        cfg  = load_config()
        size = re.fullmatch(r"(\d+)x(\d+)", str(cfg.get("window_size", "")))
        w, h = (int(size[1]), int(size[2])) if size else (1360, 820)
        # The window may have been saved on a larger screen. geometry() takes sizes
        # before the display scaling (125 %, 150 %); the screen is in real pixels.
        scale = ctk.ScalingTracker.get_window_scaling(self)
        w = min(w, int(self.winfo_screenwidth()  / scale))
        h = min(h, int(self.winfo_screenheight() / scale))
        self.geometry(f"{w}x{h}")
        if cfg.get("window_maximized") and sys.platform == "win32":
            self.after(200, lambda: self.state("zoomed"))

    def _save_size(self) -> None:
        cfg = load_config()
        cfg["window_maximized"] = self.state() == "zoomed"
        if not cfg["window_maximized"]:   # keep the size to go back to
            cfg["window_size"] = self.geometry().split("+")[0]
        save_config(cfg)

    def _persist_scale(self) -> None:
        cfg = load_config()
        cfg["font_scale"] = fonts.get_scale()
        save_config(cfg)

    # =========================================================================
    # Callbacks
    # =========================================================================

    def _update_status(self, tab: str, text: str, color: str) -> None:
        self._status[tab] = (text, color)
        if tab == self._active_tab:
            self._status_label.configure(text=text, text_color=color)

    def edit_profile(self, path: Path) -> None:
        """Called by the profile picker: open the profile in the Designer."""
        if self._designer_tab.confirm_discard():
            self._designer_tab.load_profile(path)
            self._switch_tab("Designer")

    def _open_in_designer(self) -> None:
        self._control_tab.show_picker(
            self._frames["Designer"], "Open a profile in the Designer",
            lambda name: self._designer_tab.load_profile(self._control_tab.profile_file(name)))

    def reload_and_select_profile(self, name: str) -> None:
        """Called by DesignerTab after saving a profile: reload + switch tab."""
        self._control_tab.reload_profiles(select=name)
        self._switch_tab("Control")

    def _on_close(self) -> None:
        working = [tab for tab in (self._control_tab, self._mix_tab, self._gamepad_tab) if tab.busy]
        if working:
            if not messagebox.askyesno("Close", "Box3D is still working. Stop and close?"):
                return
        if not self._designer_tab.confirm_discard():
            return
        for tab in working:
            tab.stop()   # otherwise the batch would go on without a window
        self._save_size()
        self._control_tab.save_config()
        self._designer_tab.save_config()
        self._mix_tab.save_config()
        self._gamepad_tab.save_config()
        self.destroy()


# ─────────────────────────────────────────────────────────────────────────────
# Entry point
# ─────────────────────────────────────────────────────────────────────────────

def main() -> None:
    _bootstrap_data_dir()
    _bootstrap_instructions()
    cfg = load_config()
    try:
        fonts.init_scale(float(cfg.get("font_scale", 1.0)))
    except (ValueError, TypeError):
        fonts.init_scale(1.0)
    app = App()
    app.after(500, app.offer_menu_entry)
    app.mainloop()


if __name__ == "__main__":
    main()
