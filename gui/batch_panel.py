"""
gui/batch_panel.py — Progress, log and buttons of a batch
===========================================================
The panel below the preview.  The Control, the Mix and the Gamepad tab have one each.
"""
from __future__ import annotations

import os
import platform
import subprocess
import time
import tkinter as tk
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox

import customtkinter as ctk

from core.version import __version__

from .constants import _ACCENT, _BG, _BORDER, _DIM, _ERROR, _PANEL, _PANEL2, _TEXT, _WARN
from .fonts import F, get_scale
from .jobs import in_background, system_environment
from .widgets import button


def clock(seconds: float) -> str:
    """12.3 → ``0:12``; 3725 → ``1:02:05``."""
    minutes, s = divmod(int(seconds), 60)
    hours, m   = divmod(minutes, 60)
    return f"{hours}:{m:02}:{s:02}" if hours else f"{m}:{s:02}"


class BatchPanel(ctk.CTkFrame):

    def __init__(
        self,
        parent:     tk.Misc,
        on_start:   Callable[[], None],
        on_cancel:  Callable[[], None],
        on_retry:   Callable[[], None],
        folder:     Callable[[], Path],
        log_height: int = 96,
    ) -> None:
        """*folder* gives the folder for the button "Open output"."""
        super().__init__(parent, fg_color=_PANEL, corner_radius=10)
        self._on_start, self._on_cancel, self._folder = on_start, on_cancel, folder
        self.started  = 0.0      # time.monotonic() when the work began
        self.progress = (0, 0)   # covers done, total
        self.grid_columnconfigure(1, weight=1)

        self.head = ctk.CTkLabel(self, text="", font=F(15, "bold"), text_color=_TEXT, height=24)
        self.head.grid(row=0, column=0, sticky="w", padx=(14, 8), pady=(10, 0))
        self.failed = ctk.CTkLabel(self, text="", font=F(15, "bold"), text_color=_ERROR, height=24)
        self.failed.grid(row=0, column=1, sticky="w", pady=(10, 0))
        self.note = ctk.CTkLabel(self, text="", font=F(12), text_color=_DIM, height=18)
        self.note.grid(row=1, column=0, columnspan=2, sticky="w", padx=14)

        self._actions = ctk.CTkFrame(self, fg_color="transparent")
        self._btn_render = ctk.CTkButton(
            self._actions, height=42, width=130, corner_radius=6, font=F(15, "bold"), border_width=1)
        self._btn_render.pack(side="right")
        button(self._actions, "Open output", self.open_folder, height=32).pack(side="right", padx=8)
        button(self._actions, "Save log…", self.save_log, height=32).pack(side="right")
        self.btn_retry = button(self, "", on_retry, height=32)
        self.btn_retry.grid(row=0, column=2, rowspan=2, padx=(0, 14), pady=(10, 0), sticky="e")
        self.btn_retry.grid_remove()
        self.bind("<Configure>", self._place_actions)

        self._bar = ctk.CTkProgressBar(self, height=6, progress_color=_ACCENT, fg_color=_BORDER)
        self._bar.set(0)
        self._bar.grid(row=3, column=0, columnspan=4, sticky="ew", padx=14, pady=10)

        self.log_box = ctk.CTkTextbox(
            self, height=log_height, fg_color=_BG, text_color=_DIM, border_width=1, border_color=_BORDER,
            corner_radius=6, wrap="none", state="disabled", font=F(12),
        )
        self.log_box.grid(row=4, column=0, columnspan=4, sticky="ew", padx=14, pady=(0, 12))
        self.log_box.tag_config("error", foreground=_ERROR)
        self.log_box.tag_config("warn",  foreground=_WARN)
        self.show_start()

    def _place_actions(self, _event: object = None) -> None:
        """Buttons beside the text, or below it when the window is narrow or the text large."""
        scale = ctk.ScalingTracker.get_widget_scaling(self)
        text  = 320 * get_scale() * scale
        if self.btn_retry.winfo_manager():
            text += self.btn_retry.winfo_reqwidth()
        if self.winfo_width() >= self._actions.winfo_reqwidth() + text:
            self._actions.grid(row=0, column=3, rowspan=2, columnspan=1, padx=(0, 14), pady=(10, 0), sticky="e")
        else:
            self._actions.grid(row=2, column=0, rowspan=1, columnspan=4, padx=14, pady=(6, 0), sticky="e")

    # ── The large button ─────────────────────────────────────────────────────

    def show_start(self) -> None:
        self._btn_render.configure(
            state="normal", text="Start render", command=self._on_start,
            fg_color=_ACCENT, hover_color="#7df4ff", border_color=_ACCENT, text_color="#06222a")

    def show_cancelling(self) -> None:
        self._btn_render.configure(state="disabled", text="Cancelling…")

    def offer_retry(self, number: int) -> None:
        """Show the button for the covers that failed; 0 hides it."""
        if number:
            self.btn_retry.configure(text=f"Retry failed ({number})")
            self.btn_retry.grid()
            self.update_idletasks()
        else:
            self.btn_retry.grid_remove()
        self._place_actions()

    # ── Progress ─────────────────────────────────────────────────────────────

    def begin(self) -> None:
        """Reset the panel and turn the render button into Cancel."""
        self._btn_render.configure(
            state="normal", text="Cancel", command=self._on_cancel,
            fg_color=_PANEL2, hover_color=_BORDER, border_color=_ERROR, text_color=_ERROR)
        self._bar.set(0)
        self.head.configure(text="Starting…")
        self.failed.configure(text="")
        self.started  = time.monotonic()
        self.progress = (0, 0)
        self.log_box.configure(state="normal")
        self.log_box.delete("1.0", "end")
        self.log_box.configure(state="disabled")

    def set_progress(self, done: int, total: int) -> None:
        self.progress = (done, total)
        self.head.configure(text=f"{done} / {total}  ·  {int(done / total * 100)}%")
        self._bar.set(done / total)

    def fill(self) -> None:
        self._bar.set(1.0)

    def show_time(self) -> None:
        """Time since the start and an estimate of what is left."""
        elapsed     = time.monotonic() - self.started
        done, total = self.progress
        text        = clock(elapsed)
        if 0 < done < total:
            text += f"  ·  about {clock(elapsed / done * (total - done))} left"
        self.note.configure(text=text)

    # ── Log ──────────────────────────────────────────────────────────────────

    def log(self, text: str, tag: str | None = None) -> None:
        self.log_box.configure(state="normal")
        self.log_box.insert("end", text + "\n", tag)
        self.log_box.see("end")
        self.log_box.configure(state="disabled")

    def save_log(self) -> None:
        """Write the messages to a text file; the next batch removes them from the window."""
        now    = datetime.now()
        chosen = filedialog.asksaveasfilename(
            title="Save the log", initialfile=f"box3d-log-{now:%Y-%m-%d-%H%M}.txt",
            defaultextension=".txt", filetypes=[("Text", "*.txt")])
        if not chosen:
            return
        head = f"box3d v{__version__}  ·  {platform.platform()}  ·  {now:%Y-%m-%d %H:%M}\n\n"
        try:
            Path(chosen).write_text(head + self.log_box.get("1.0", "end").strip() + "\n", encoding="utf-8")
        except OSError as exc:
            messagebox.showerror("Log not saved", str(exc))
            return
        self.log(f"✔  Log saved: {chosen}")

    # ── Output folder ────────────────────────────────────────────────────────

    def open_folder(self) -> None:
        path = self._folder()
        if not path.is_dir():
            messagebox.showinfo("Info", f"Directory not found:\n{path}")
            return
        path = path.resolve()

        def work() -> None:
            system = platform.system()
            if system == "Windows":
                os.startfile(str(path))                        # type: ignore[attr-defined]
            else:
                subprocess.run(["open" if system == "Darwin" else "xdg-open", str(path)], check=True,
                               env=system_environment(), stdin=subprocess.DEVNULL)

        def done(error: object) -> None:
            if error:
                messagebox.showerror("Error", f"Cannot open the folder:\n{path}\n\n{error}")

        in_background(self, work, done, daemon=True)   # it can wait until the folder is closed
