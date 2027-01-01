"""
gui/prepare_question.py — The question before box3d changes the images of the user
====================================================================================
Shows one image of the folder with the frame of the crop.  ``core.pipeline`` changes the files.
"""
from __future__ import annotations

import math
import statistics
import tkinter as tk
from collections.abc import Iterable
from pathlib import Path

import customtkinter as ctk
from PIL import Image, ImageDraw, ImageOps, ImageTk

from core.models import Crop, PrepareOptions, PreparePlan
from core.pipeline import plan_prepare

from .constants import (
    _ACCENT, _ACCENT_HOVER, _BG, _DIM, _EMPTY, _ERROR, _ON_ACCENT, _OUTLINE, _PANEL, _TEXT, _WARN,
)
from .fonts import F
from .jobs import in_background
from .widgets import Choice, Question, button, megabytes, set_active, switch

_FORMATS = ("PNG", "JPEG", "WEBP", "BMP", "TIFF")
_SIDES   = ("left", "right", "top", "bottom")
_SPACE   = 240, 300   # for the image, in pixels
_NEAR    = 9          # a click this close to the frame takes it
_EDGE    = 6          # around the image: the frame can be at its edge


def odd_ones_first(paths: Iterable[Path]) -> list[Path]:
    """
    The images that can be read, those with the most unusual proportions first.

    The same crop is probably wrong for them.  Reads only the start of each file.
    """
    ratios = {}
    for path in paths:
        try:
            with Image.open(path, formats=_FORMATS) as img:
                width, height = img.size
                if img.getexif().get(0x0112, 1) >= 5:   # a photo that lies on its side
                    width, height = height, width
            ratios[path] = math.log(width / height)
        except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
            continue   # box3d names it in the log
    if not ratios:
        return []
    middle = statistics.median(ratios.values())
    return sorted(ratios, key=lambda path: (-round(abs(ratios[path] - middle), 2), path.as_posix().lower()))


class PrepareQuestion(Question):
    """Convert or crop the images of a folder?  The answer is ``(plan, options)``, or ``None``."""

    def __init__(self, parent: tk.Misc, folders: dict[str, Path], subfolder: str, home: Path) -> None:
        """*folders*: name in the window → folder.  *home* is the data folder of box3d."""
        super().__init__(parent, "Prepare images",
                         "Makes the images of one folder smaller. The finished pictures do not change.")
        self._folders, self._subfolder, self._home = folders, subfolder, home
        self._plan: PreparePlan | None = None
        self._images: list[Path] = []   # to look at
        self._index  = 0
        self._number = 0                # an older reading of a folder is ignored
        self._size   = (1, 1)           # of the image, in its own pixels
        self._small: Image.Image | None = None
        self._photo: ImageTk.PhotoImage | None = None
        self._held: tuple[str, ...] = ()   # the sides that the mouse moves

        self._folder  = ctk.StringVar(value=next(iter(folders)))
        self._convert = ctk.BooleanVar(value=True)
        self._cut     = ctk.BooleanVar(value=False)
        self._sides   = {side: ctk.StringVar(value="0") for side in _SIDES}

        body = ctk.CTkFrame(self, fg_color="transparent")
        body.pack(fill="x", padx=28, pady=(14, 0))
        left = ctk.CTkFrame(body, fg_color="transparent")
        left.pack(side="left", fill="y")
        self._build_options(left)
        self._build_view(body)
        self._note = ctk.CTkLabel(self, text="", font=F(13), text_color=_WARN, justify="left", wraplength=620)
        self._note.pack(anchor="w", padx=28, pady=(12, 0))

        line = ctk.CTkFrame(self, fg_color="transparent")
        line.pack(anchor="e", padx=28, pady=(16, 22))
        self.buttons["Prepare"] = button(line, "Prepare", self._accept, height=30, text_color=_ERROR)
        self.buttons["Cancel"]  = button(line, "Cancel", lambda: self._close(None), height=30,
                                         fg_color=_ACCENT, text_color=_ON_ACCENT, hover_color=_ACCENT_HOVER)
        for choice in self.buttons.values():
            choice.pack(side="left", padx=(8, 0))
        self._key("<Return>", None)

        self._folder.trace_add("write", self._other_folder)
        for var in (self._convert, self._cut, *self._sides.values()):
            var.trace_add("write", self._changed)
        self._read()

    # =========================================================================
    # Widgets
    # =========================================================================

    def _build_options(self, left: ctk.CTkFrame) -> None:
        def title(text: str) -> None:
            ctk.CTkLabel(left, text=text, font=F(12, "bold"), text_color=_TEXT, height=20).pack(anchor="w", pady=(0, 4))

        title("Folder")
        Choice(left, self._folder, {name: name for name in self._folders}).pack(fill="x")
        self._found = ctk.CTkLabel(left, text="", font=F(12), text_color=_TEXT, justify="left", wraplength=330)
        self._found.pack(anchor="w", pady=(6, 10))

        title("What to do")
        card = ctk.CTkFrame(left, fg_color=_PANEL, corner_radius=8)
        card.pack(fill="x")
        switch(card, "Convert to WebP", self._convert).pack(anchor="w", padx=12, pady=(10, 0))
        ctk.CTkLabel(card, text="Without a crop, a file stays as it is\nwhen WebP does not make it smaller.",
                     font=F(11), text_color=_DIM, justify="left").pack(anchor="w", padx=50, pady=(0, 8))
        switch(card, "Crop all the images", self._cut).pack(anchor="w", padx=12)
        ctk.CTkLabel(card, text="Drag the frame on the image.", font=F(11), text_color=_DIM).pack(anchor="w", padx=50)
        self._fields = ctk.CTkFrame(card, fg_color="transparent")
        self._fields.pack(anchor="w", padx=50, pady=(2, 10))
        for i, side in enumerate(_SIDES):
            place = {"row": i // 2, "pady": 3}
            ctk.CTkLabel(self._fields, text=side.capitalize(), font=F(12), text_color=_DIM, width=48,
                         anchor="w").grid(column=i % 2 * 3, **place)
            field = ctk.CTkEntry(self._fields, textvariable=self._sides[side], width=52, height=26, justify="center",
                                 fg_color=_BG, border_color=_OUTLINE, border_width=1, text_color=_TEXT, font=F(12))
            field.grid(column=i % 2 * 3 + 1, **place)
            field.bind("<Escape>", lambda _e: self._close(None))   # it has the focus now, not the question
            ctk.CTkLabel(self._fields, text="%", font=F(12), text_color=_DIM, width=26).grid(column=i % 2 * 3 + 2, **place)

    def _build_view(self, body: ctk.CTkFrame) -> None:
        card = ctk.CTkFrame(body, fg_color=_BG, corner_radius=8)
        card.pack(side="left", padx=(18, 0), anchor="n")
        self._view = tk.Canvas(card, width=_SPACE[0] + 2 * _EDGE, height=_SPACE[1] + 2 * _EDGE, bg=_BG, highlightthickness=0)
        self._view.pack(padx=8, pady=(8, 2))
        self._view.bind("<Button-1>", self._press)
        self._view.bind("<B1-Motion>", self._drag)
        self._view.bind("<ButtonRelease-1>", lambda _e: setattr(self, "_held", ()))
        self._view.bind("<Motion>", self._hover)
        line = ctk.CTkFrame(card, fg_color="transparent")
        line.pack(fill="x", padx=8, pady=(0, 8))
        self.back = button(line, "‹", lambda: self._look(-1), height=24)
        self.back.pack(side="left")
        self.next = button(line, "›", lambda: self._look(1), height=24)
        self.next.pack(side="right")
        self._caption = ctk.CTkLabel(line, text="", font=F(11), text_color=_DIM, width=180)
        self._caption.pack(fill="x", expand=True)

    # =========================================================================
    # The folder
    # =========================================================================

    def _other_folder(self, *_) -> None:
        """The crop was for the images of the last folder."""
        self._cut.set(False)
        for var in self._sides.values():
            var.set("0")
        self._read()

    def _read(self) -> None:
        """Find the images in a thread: there can be thousands of them."""
        self._number += 1
        number, folder = self._number, self._folders[self._folder.get()]
        self._plan, self._images, self._small = None, [], None
        self._found.configure(text="Reading the folder…")
        self._changed()

        def work() -> tuple[PreparePlan, list[Path]]:
            plan = plan_prepare(folder, self._subfolder)
            return plan, odd_ones_first(plan.files)

        def done(answer: object) -> None:
            if number != self._number or not self.winfo_exists():
                return
            if isinstance(answer, Exception):
                self._found.configure(text=str(answer))
                return
            self._plan, self._images = answer
            place = f"Subfolder {self._subfolder}" if self._subfolder else "All subfolders"
            text  = f"{place}:  {len(self._plan.files)} images, {megabytes(self._plan.size)}"
            if self._plan.linked:
                text += f"\nBehind a link, these do not change: {len(self._plan.linked)}"
            if self._plan.twins:
                text += f"\nTwo files with the same name, these do not change: {len(self._plan.twins)}"
            self._found.configure(text=text)
            self._index = 0
            self._look(0)

        in_background(self.master, work, done, daemon=True)

    def _look(self, step: int) -> None:
        """Show the next image, or the one before."""
        self._small = None
        if self._images:
            self._index = (self._index + step) % len(self._images)
            try:
                with Image.open(self._images[self._index], formats=_FORMATS) as img:
                    img.draft("RGB", (_SPACE[0] * 2, _SPACE[1] * 2))   # a large JPEG: faster
                    whole = ImageOps.exif_transpose(img).convert("RGBA")
                with Image.open(self._images[self._index], formats=_FORMATS) as img:
                    turned = img.getexif().get(0x0112, 1) >= 5
                    self._size = img.size[::-1] if turned else img.size
                # A small logo grows too: the frame must be easy to put in the correct place.
                small = ImageOps.contain(whole, _SPACE)
                self._small = Image.new("RGB", small.size, _EMPTY)
                self._small.paste(small, mask=small.getchannel("A"))
            except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
                pass   # it is gone or damaged: the other images can still be seen
        self._changed()

    # =========================================================================
    # The crop
    # =========================================================================

    def options(self) -> PrepareOptions:
        """What the window shows.  Raises ``ValueError`` with a message for the user."""
        if not self._cut.get():
            return PrepareOptions(self._convert.get())
        try:
            sides = {side: float(var.get().strip().replace(",", ".") or 0) for side, var in self._sides.items()}
        except ValueError:
            raise ValueError("Each side of the crop must be a number from 0 to 90 %.") from None
        return PrepareOptions(self._convert.get(), Crop(**sides))

    def _changed(self, *_) -> None:
        set_active(self._fields, self._cut.get())
        number, note = 0, ""
        try:
            options = self.options()
        except ValueError as exc:
            options, note = None, str(exc)
        if options and self._plan:
            number = len(self._plan.chosen(options))
            note   = ("The new files replace the old ones, and the quality can go down a little. You cannot undo it.\n"
                      "box3d reads each new file again before it deletes the old one.")
            folder = self._plan.folder
            if not folder.resolve().is_relative_to(self._home.resolve()):
                note += f"\nThis folder is outside the box3d folder. Other programs can use it:\n{folder}"
        self._note.configure(text=note if number or not options else "")
        self.buttons["Prepare"].configure(text=f"Prepare {number} image{'' if number == 1 else 's'}",
                                          state="normal" if number else "disabled")
        for arrow in (self.back, self.next):
            arrow.configure(state="normal" if len(self._images) > 1 else "disabled")
        self._paint(options.crop if options and self._cut.get() else None)

    def _frame(self, crop: Crop) -> tuple[int, int, int, int]:
        """The frame on the canvas."""
        width, height = self._small.size
        x, y = self._corner
        x0, y0, x1, y1 = crop.box(width, height)
        return x + x0, y + y0, x + x1, y + y1

    @property
    def _corner(self) -> tuple[int, int]:
        """The place of the image on the canvas."""
        return _EDGE + (_SPACE[0] - self._small.width) // 2, _EDGE + (_SPACE[1] - self._small.height) // 2

    def _paint(self, crop: Crop | None) -> None:
        self._view.delete("all")
        if self._small is None:
            self._caption.configure(text="" if self._plan is None else "No image")
            return
        image, (x, y) = self._small, self._corner
        text = "{} × {} px".format(*self._size)
        if crop is not None:
            part  = crop.box(*image.size)
            image = image.point(lambda v: v * .3)
            image.paste(self._small.crop(part), part[:2])
            ImageDraw.Draw(image).rectangle((part[0], part[1], part[2] - 1, part[3] - 1), outline=_ACCENT)
            x0, y0, x1, y1 = crop.box(*self._size)
            text += f"  →  {x1 - x0} × {y1 - y0} px"
        self._photo = ImageTk.PhotoImage(image, master=self)
        self._view.create_image(x, y, image=self._photo, anchor="nw")
        if crop is not None:
            x0, y0, x1, y1 = self._frame(crop)
            for px in (x0, (x0 + x1) // 2, x1):
                for py in (y0, (y0 + y1) // 2, y1):
                    if (px, py) != ((x0 + x1) // 2, (y0 + y1) // 2):
                        self._view.create_rectangle(px - 3, py - 3, px + 3, py + 3, fill=_ACCENT, outline="#000000")
        name = self._images[self._index].name
        self._caption.configure(text=f"{name if len(name) < 30 else name[:28] + '…'}\n{text}\n"
                                  f"{self._index + 1} of {len(self._images)}, unusual shapes first")

    def _sides_at(self, x: int, y: int) -> tuple[str, ...]:
        """The sides of the frame at a point: two at a corner."""
        if self._small is None or not self._cut.get():
            return ()
        try:
            x0, y0, x1, y1 = self._frame(self.options().crop)
        except ValueError:
            return ()
        if not (x0 - _NEAR <= x <= x1 + _NEAR and y0 - _NEAR <= y <= y1 + _NEAR):
            return ()
        near = []
        for a, b, at, names in ((x0, x1, x, ("left", "right")), (y0, y1, y, ("top", "bottom"))):
            distance, name = min((abs(at - a), names[0]), (abs(at - b), names[1]))
            if distance <= _NEAR:
                near.append(name)
        return tuple(near)

    def _hover(self, event: tk.Event) -> None:
        sides = self._sides_at(event.x, event.y)
        self._view.configure(cursor="" if not sides else "fleur" if len(sides) == 2 else
                             "sb_h_double_arrow" if sides[0] in ("left", "right") else "sb_v_double_arrow")

    def _press(self, event: tk.Event) -> None:
        self._held = self._sides_at(event.x, event.y)

    def _drag(self, event: tk.Event) -> None:
        if not self._held or self._small is None:
            return
        try:
            now = self.options().crop
        except ValueError:
            return
        x, y  = self._corner
        w, h  = self._small.size
        part  = {"left": (event.x - x) / w, "right": 1 - (event.x - x) / w,
                 "top":  (event.y - y) / h, "bottom": 1 - (event.y - y) / h}
        other = {"left": now.right, "right": now.left, "top": now.bottom, "bottom": now.top}
        for side in self._held:
            self._sides[side].set(f"{min(max(part[side] * 100, 0), 90 - other[side]):.1f}")

    def _accept(self) -> None:
        self._answer = self._plan, self.options()
        self.destroy()
