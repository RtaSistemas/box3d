"""
gui/mix_tab.py — Mix tab
==================================
One picture for each game: its box, its cartridge or disc, its marquee and a screenshot.

The Control tab has the covers, the marquees, the profiles and the options of the box, the
cartridge and the disc.  This tab uses them; it has only what belongs to the mix.
"""
from __future__ import annotations

import logging
import os
import queue
import threading
from collections.abc import Callable
from pathlib import Path
from tkinter import messagebox

import customtkinter as ctk
from PIL import Image

from cli.bootstrap import _DATA
from core.models import CoverResult, MixOptions, RenderSummary
from core.pipeline import MixPipeline, scan_covers

from .batch_panel import BatchPanel, clock
from .config import load_config, save_config as _save_config_file
from .constants import _BG, _BORDER, _DIM, _ERROR, _OK, _PANEL, _TEXT, _WARN
from .control_tab import ControlTab
from .fonts import F, get_scale, on_scale
from .forms import SIZES, size_percent
from .jobs import in_background
from .widgets import (
    CoverList, PreviewPane, browse_folder, button, count_covers, dropdown, fitted, path_row, row,
    section, set_active, show_file, switch, switches,
)

log = logging.getLogger(__name__)

_MEDIA = {"Cartridge": "cartridge", "Disc": "disc"}


class MixCovers(CoverList):
    """The covers, with a note for each one without a screenshot."""

    _FILTERS = ("All", "No screenshot", "No marquee", "Failed")

    def __init__(self, *args, **options) -> None:
        self.screenshots: dict[Path, Path | None] = {}
        super().__init__(*args, **options)

    def _matches(self, cover: Path, which: str) -> bool:
        if which == "No screenshot":
            return self.screenshots.get(cover) is None
        return super()._matches(cover, which)

    def _texts(self, cover: Path) -> tuple[str, str]:
        name, _ = super()._texts(cover)
        missing = "" if self.screenshots.get(cover) else "no screenshot"
        return name, self._RESULTS.get(self.results.get(cover, ""), missing)

    def _tag(self, cover: Path) -> str:
        return super()._tag(cover) or ("" if cover in self.results or self.screenshots.get(cover) else "warn")


class MixTab:
    """Builds its widgets in *parent*."""

    def __init__(self, parent: ctk.CTkFrame, control: ControlTab,
                 on_status_change: Callable[[str, str], None]) -> None:
        self._parent    = parent
        self._control   = control
        self._on_status = on_status_change

        self._rendering    = False
        self._cancel_event = threading.Event()
        self._queue: queue.Queue[dict] = queue.Queue()
        self._failed: dict[str, str] = {}         # CoverResult.stem → reason
        self._stems: dict[str, list[Path]] = {}   # CoverResult.stem → covers in the list
        self._last_output: Path | None = None
        self._format      = "webp"                # of the batch at work

        self._timers: dict[str, str] = {}
        self._scan_number     = 0                 # an older scan of the folders is ignored
        self._last_scan: tuple | None = None
        self._preview_running = False
        self._preview_stale   = False             # something changed while it could not be drawn

        self._make_variables()
        parent.grid_columnconfigure(1, weight=1)
        parent.grid_rowconfigure(0, weight=1)
        self._build_left(parent)
        self._build_centre(parent)
        self._build_right(parent)
        on_scale(self._fit_columns)
        self._restore_config()
        self._show_media()

        control.on_picture = lambda _name: self._show_profiles()
        self._screens_var.trace_add("write", lambda *_: self._later("scan", 400, self._start_scan))
        window = parent.winfo_toplevel()
        window.bind("<FocusIn>", lambda event: event.widget is window and parent.winfo_ismapped()
                    and self._later("scan", 400, self._start_scan), add="+")
        for var in (*self._use.values(), self._media_var, self._shadow_var, self._frame_var, self._size_var):
            var.trace_add("write", self._request_preview)
        self._size_var.trace_add("write", self._show_size)
        self._media_var.trace_add("write", self._show_media)

    def _make_variables(self) -> None:
        text, flag = ctk.StringVar, ctk.BooleanVar
        self._screens_var = text(value=str(_DATA / "inputs" / "screenshots"))
        self._output_var  = text(value=str(_DATA / "output" / "mixes"))
        self._use         = {piece: flag(value=True) for piece in ("box", "media", "marquee", "screenshot")}
        self._media_var   = text(value="Cartridge")
        self._shadow_var  = flag(value=True)
        self._frame_var   = flag(value=True)
        self._format_var  = text(value="webp")
        self._size_var    = text(value=SIZES[0])
        self._workers_var = text(value="4")
        self._skip_var    = flag(value=False)
        self._dry_var     = flag(value=False)
        # Key in the config file → variable
        self._saved: dict[str, ctk.Variable] = {f"mix_{key}": var for key, var in {
            "screenshots_dir": self._screens_var,
            "output_dir":      self._output_var,
            **{f"use_{piece}": var for piece, var in self._use.items()},
            "media":           self._media_var,
            "shadow":          self._shadow_var,
            "frame":           self._frame_var,
            "output_format":   self._format_var,
            "output_size":     self._size_var,
            "workers":         self._workers_var,
            "skip_existing":   self._skip_var,
            "dry_run":         self._dry_var,
        }.items()}

    # =========================================================================
    # Widgets
    # =========================================================================

    def _build_left(self, parent: ctk.CTkFrame) -> None:
        left = self._left = ctk.CTkFrame(parent, fg_color=_PANEL, corner_radius=0)
        left.grid(row=0, column=0, sticky="nsew")
        left.pack_propagate(False)

        card = section(left, "Paths")
        path_row(card, "Screenshots", self._screens_var, browse_folder, width=78)
        path_row(card, "Output",      self._output_var,  browse_folder, width=78)
        ctk.CTkLabel(card, text="Covers and marquees: from the Control tab", font=F(11), text_color=_DIM,
                     height=18).pack(anchor="w", padx=12, pady=(0, 6))

        ctk.CTkLabel(left, text="Covers", font=F(12, "bold"), text_color=_DIM).pack(
            anchor="w", padx=12, pady=(8, 4))
        self._covers = MixCovers(left, on_select=self._cover_chosen)
        self._covers.pack(fill="both", expand=True, padx=12, pady=(0, 10))

    def _build_centre(self, parent: ctk.CTkFrame) -> None:
        centre = ctk.CTkFrame(parent, fg_color=_BG, corner_radius=0)
        centre.grid(row=0, column=1, sticky="nsew")
        centre.grid_rowconfigure(0, weight=1)
        centre.grid_columnconfigure(0, weight=1)
        self._preview = PreviewPane(centre, margin=44)
        self._preview.grid(row=0, column=0, sticky="nsew", padx=12, pady=12)
        self._bar = BatchPanel(centre, self._start_render, self._cancel_render, self._retry_failed,
                               lambda: self._last_output or Path(self._output_var.get()), log_height=70)
        self._bar.grid(row=1, column=0, sticky="ew", padx=12, pady=(0, 12))

    def _build_right(self, parent: ctk.CTkFrame) -> None:
        right = self._right = ctk.CTkScrollableFrame(
            parent, fg_color=_PANEL, corner_radius=0,
            scrollbar_button_color=_BORDER, scrollbar_button_hover_color=_DIM)
        right.grid(row=0, column=2, sticky="nsew")

        card = section(right, "Pieces")
        self._pictures: dict[str, ctk.CTkLabel] = {}
        self._notes:    dict[str, ctk.CTkLabel] = {}
        self._piece_row(card, "box", "3D box", lambda: self._change("box"))
        self._piece_row(card, "media", None, lambda: self._change(_MEDIA[self._media_var.get()]))
        self._piece_row(card, "marquee", "Marquee")
        self._piece_row(card, "screenshot", "Screenshot")
        self._notes["box"].configure(textvariable=self._control.form("box").profile)
        ctk.CTkLabel(card, text="The box, the cartridge and the disc use\ntheir options of the Control tab.",
                     justify="left", font=F(11), text_color=_DIM).pack(anchor="w", padx=12, pady=8)

        _, frame = self._effects = switches(section(right, "Effects"), ("Shadow", self._shadow_var), ("Frame on screen", self._frame_var))
        screen   = self._use["screenshot"]   # without a screenshot there is no frame
        screen.trace_add("write", lambda *_: set_active(frame, screen.get()))

        card = section(right, "Output")
        line = row(card)
        line.grid_columnconfigure((0, 1), weight=1, uniform="pair")
        dropdown(line, "Format", self._format_var, ["webp", "png"]).grid(row=0, column=0, sticky="ew")
        dropdown(line, "Size", self._size_var, SIZES).grid(row=0, column=1, sticky="ew", padx=(8, 0))
        dropdown(line, "Workers", self._workers_var, ["auto", "1", "2", "4", "8"], True).grid(
            row=1, column=0, sticky="ew", pady=(8, 0))
        switches(card, ("Skip existing", self._skip_var), ("Dry run", self._dry_var))

    def _piece_row(self, parent: ctk.CTkFrame, piece: str, title: str | None,
                   change: Callable[[], None] | None = None) -> None:
        """One piece: a switch, its picture and its name.  Without *title*: cartridge or disc."""
        card = ctk.CTkFrame(parent, corner_radius=8, border_width=1, fg_color=_PANEL, border_color=_BORDER)
        card.pack(fill="x", padx=6, pady=(6, 0))
        line = row(card)
        switch(line, "", self._use[piece]).pack(side="left")
        picture = self._pictures[piece] = ctk.CTkLabel(line, text="", width=56, height=44, font=F(11),
                                                       text_color=_DIM)
        picture.pack(side="left")
        if change:
            button(line, "Change", change).pack(side="right")
        names = ctk.CTkFrame(line, fg_color="transparent")
        names.pack(side="left", fill="x", expand=True, padx=8)
        if title:
            ctk.CTkLabel(names, text=title, font=F(13, "bold"), text_color=_TEXT, anchor="w",
                         height=20).pack(fill="x")
        else:
            ctk.CTkSegmentedButton(
                names, values=list(_MEDIA), variable=self._media_var, height=22, font=F(11), fg_color=_BG,
                unselected_color=_BG, unselected_hover_color=_BORDER, selected_color="#0d5563",
                selected_hover_color="#0d5563", text_color=_TEXT).pack(anchor="w")
        note = self._notes[piece] = ctk.CTkLabel(names, text="", font=F(12), text_color=_DIM, anchor="w", height=18)
        note.pack(fill="x")

    def _fit_columns(self) -> None:
        """Wider side columns for larger text."""
        grow = 1 + max(0, get_scale() - 1) * .7
        self._left.configure(width=round(316 * grow))
        self._right.configure(width=round(344 * grow))

    def _later(self, name: str, delay: int, action: Callable[[], None]) -> None:
        """Run *action* after *delay* ms without another call for the same *name*."""
        if name in self._timers:
            self._parent.after_cancel(self._timers[name])

        def run() -> None:
            del self._timers[name]
            action()

        self._timers[name] = self._parent.after(delay, run)

    # =========================================================================
    # Pieces
    # =========================================================================

    def shown(self) -> None:
        """The tab is in front again.  The Control tab may have other folders and options now."""
        self._show_profiles()
        self._start_scan()
        self._request_preview()

    def _change(self, kind: str) -> None:
        title = {"box": "3D box"}.get(kind, kind)
        self._control.show_picker(self._parent, f"Choose the {title}", self._chosen, kind=kind)

    def _chosen(self, name: str) -> None:
        self._control.choose_profile(name)
        self._show_profiles()
        self._request_preview()

    def _show_media(self, *_) -> None:
        self._notes["media"].configure(
            textvariable=self._control.form(_MEDIA[self._media_var.get()]).profile)
        self._show_profiles()

    def _show_profiles(self) -> None:
        """The pictures of the chosen profiles.  The Control tab draws them."""
        for piece, kind in (("box", "box"), ("media", _MEDIA[self._media_var.get()])):
            image = self._control.picture(self._control.form(kind).profile.get())
            self._pictures[piece].configure(image=fitted(image, 56, 44) if image else "")

    def _show_files(self) -> None:
        """The marquee and the screenshot of the chosen cover, and how many covers have one."""
        for piece, files in (("marquee", self._covers.marquees), ("screenshot", self._covers.screenshots)):
            found = sum(path is not None for path in files.values())
            self._notes[piece].configure(text=f"{found} of {count_covers(len(files))}")
            show_file(self._pictures[piece], files.get(self._covers.selected), 56, 44)

    def _cover_chosen(self, _cover: Path) -> None:
        self._show_files()
        self._request_preview()

    # =========================================================================
    # Covers, marquees and screenshots
    # =========================================================================

    def _start_scan(self) -> None:
        """Read the folders in a thread: large or network ones would freeze the window."""
        self._scan_number += 1
        number = self._scan_number
        covers, marquees = self._control.folders
        screens = self._screens_var.get().strip()

        def work() -> tuple[dict, dict]:
            if not covers or not Path(covers).is_dir():
                raise ValueError("Choose the folder with the covers in the Control tab")
            return scan_covers(Path(covers), *(Path(folder) if folder else None for folder in (marquees, screens)))

        def done(answer: object) -> None:
            if number != self._scan_number:
                return
            failed = isinstance(answer, Exception)
            found  = covers, marquees, screens, str(answer) if failed else answer
            if found == self._last_scan:
                return
            self._last_scan = found
            with_marquee, self._covers.screenshots = ({}, {}) if failed else answer
            self._covers.set_covers(with_marquee)
            self._stems = {}   # two covers can differ only in the extension
            for cover in with_marquee:
                self._stems.setdefault(str(cover.with_suffix("")), []).append(cover)
            self._show_files()
            if not self._rendering:
                number_of = len(with_marquee)
                self._bar.head.configure(text=str(answer) if failed else (
                    f"{count_covers(number_of)}: {number_of} mix{'' if number_of == 1 else 'es'}"))
                self._show_size()
                self._warn()
            self._request_preview()

        in_background(self._parent, work, done, daemon=True)   # a network folder may not answer

    def _show_size(self, *_) -> None:
        if not self._rendering:
            percent = size_percent(self._size_var.get())
            self._bar.note.configure(text=f"{1440 * percent // 100} × {1080 * percent // 100} px")

    def _warn(self) -> None:
        """Say what happens to the covers without a screenshot."""
        missing = sum(path is None for path in self._covers.screenshots.values())
        if missing and self._use["screenshot"].get():
            has, its = ("has", "its") if missing == 1 else ("have", "their")
            self._bar.log(f"⚠  {count_covers(missing)} {has} no screenshot: {its} pieces go to the center", "warn")

    # =========================================================================
    # Preview: the mix of the chosen cover
    # =========================================================================

    def _request_preview(self, *_) -> None:
        if self._rendering or self._preview_running:
            self._preview_stale = True
        else:
            self._later("preview", 300, self._start_preview)

    def _start_preview(self) -> None:
        if self._rendering or self._preview_running:
            self._preview_stale = True
            return
        self._preview_stale = False
        cover = self._covers.selected
        if cover is None:
            self._preview.say("No covers in this folder")
            return
        try:
            pipeline = self._build_pipeline()
        except ValueError as exc:
            self._preview.say(str(exc))
            return

        def done(answer: object) -> None:
            self._preview_running = False
            if self._rendering:   # the batch shows its own mixes
                return
            if isinstance(answer, Exception):
                self._preview.say(f"{cover.name}\n{answer}")
            else:
                self._preview.show(Image.frombytes("RGBA", *answer), cover.stem)
            if self._preview_stale:
                self._request_preview()

        self._preview_running = True
        self._preview.say("Drawing…", keep=True)
        in_background(self._parent, lambda: pipeline.render_preview(cover.as_posix()), done)

    # =========================================================================
    # Render
    # =========================================================================

    def _build_pipeline(self, only: set[str] | None = None) -> MixPipeline:
        """Read the tab.  Raises ``ValueError`` with a message for the user."""
        kinds = [kind for piece, kind in (("box", "box"), ("media", _MEDIA[self._media_var.get()]))
                 if self._use[piece].get()]
        if not kinds:
            raise ValueError("Turn on the 3D box, or the cartridge or the disc.")
        output  = self._output_var.get().strip()
        pieces  = [self._control.pipeline(kind, output) for kind in kinds]
        workers = self._workers_var.get().strip()
        if workers != "auto" and not (workers.isdecimal() and int(workers) > 0):
            raise ValueError("Workers must be a positive number or 'auto'.")
        covers, marquees = self._control.folders
        screens = self._screens_var.get().strip()
        return MixPipeline(
            pieces          = pieces,
            covers_dir      = Path(covers),
            output_dir      = Path(output),
            options         = MixOptions(
                shadow        = self._shadow_var.get(),
                frame         = self._frame_var.get(),
                output_format = self._format_var.get(),   # type: ignore[arg-type]
                output_size   = size_percent(self._size_var.get()),
                skip_existing = self._skip_var.get(),
                workers       = os.cpu_count() or 1 if workers == "auto" else int(workers),
                dry_run       = self._dry_var.get(),
            ),
            marquees_dir    = Path(marquees) if marquees and self._use["marquee"].get() else None,
            screenshots_dir = Path(screens) if screens and self._use["screenshot"].get() else None,
            only            = only,
        )

    def _start_render(self, only: set[str] | None = None) -> None:
        if self._rendering:
            return
        try:
            pipeline = self._build_pipeline(only)
            used = {Path(text).resolve() for kind in ("box", "cartridge", "disc")
                    if (text := self._control.form(kind).output.get().strip())}
            if pipeline.output_dir.resolve() in used:
                raise ValueError("The mixes would replace the files of the Control tab: they have the same "
                                 "names. Choose a different output folder.")
        except ValueError as exc:
            messagebox.showerror("Error", str(exc))
            return

        self._rendering   = True
        self._last_output = pipeline.output_dir
        self._format      = pipeline.options.output_format
        self._failed      = {}
        self._cancel_event.clear()
        if only is None:   # a retry keeps the results of the other covers
            self._covers.clear_results()
        self._on_status("● RENDERING", _WARN)
        self._bar.begin()
        self._bar.offer_retry(0)
        self._bar.log(f"▶  Mix: {' + '.join(p.profile.name for p in pipeline.pieces)}  →  {pipeline.output_dir}")
        if only is None:
            self._warn()
        threading.Thread(target=self._run, args=(pipeline,)).start()
        self._parent.after(100, self._poll_queue)

    def _run(self, pipeline: MixPipeline) -> None:
        def on_progress(done: int, total: int, result: CoverResult) -> None:
            self._queue.put({"done": done, "total": total, "result": result})

        try:
            self._queue.put({"report": pipeline.run(on_progress=on_progress, stop_event=self._cancel_event)})
        except Exception as exc:
            self._queue.put({"fatal": str(exc)})

    def _retry_failed(self) -> None:
        self._start_render(set(self._failed))

    @property
    def busy(self) -> bool:
        return self._rendering

    def stop(self) -> None:
        """Start no more covers; the ones in progress still finish."""
        self._cancel_event.set()

    def _cancel_render(self) -> None:
        self.stop()
        self._bar.show_cancelling()
        self._on_status("● CANCELLING…", _WARN)

    def _poll_queue(self) -> None:
        latest: str | None = None
        try:
            while True:
                event = self._queue.get_nowait()
                if "result" in event:
                    self._show_result(event["result"])
                    self._bar.set_progress(event["done"], event["total"])
                    latest = event["result"].stem if event["result"].status == "ok" else latest
                elif "report" in event:
                    self._show_summary(event["report"])
                else:
                    self._set_idle()
                    self._bar.head.configure(text="Stopped")
                    self._bar.log(f"✘  {event['fatal']}", "error")
                    self._on_status("● ERROR", _ERROR)
        except queue.Empty:
            pass
        if self._rendering:
            if latest is not None:   # only the latest: reading every mix would hold the window back
                self._show_finished(latest)
            self._bar.show_time()
            self._parent.after(100, self._poll_queue)

    def _set_idle(self) -> None:
        self._rendering = False
        self._bar.show_start()
        if self._preview_stale:
            self._request_preview()

    def _show_result(self, result: CoverResult) -> None:
        if result.status == "error":
            self._failed[result.stem] = result.error
            self._bar.failed.configure(text=f"{len(self._failed)} failed")
            self._bar.log(f"✘  {result.stem}: {result.error}", "error")
        else:
            icon = {"ok": "✔", "skip": "⊘", "dry": "◌"}[result.status]
            took = f"  ({result.elapsed:.1f} s)" if result.elapsed else ""
            self._bar.log(f"{icon}  {result.stem}{took}")
        for cover in self._stems.get(result.stem, ()):
            self._covers.set_result(cover, result.status)

    def _show_finished(self, stem: str) -> None:
        self._preview_stale = True   # afterwards, back to the cover chosen in the list
        path = self._last_output / f"{stem}.{self._format}"
        try:
            self._preview.show(Image.open(path).convert("RGBA"), Path(stem).name)
        except OSError as exc:
            log.warning("Cannot show %s: %s", path, exc)

    def _show_summary(self, report: RenderSummary) -> None:
        self._set_idle()
        cancelled = self._cancel_event.is_set()
        parts = [f"{n} {what}" for n, what in (
            (report.succeeded, "ready"), (report.skipped, "skipped"), (report.dry, "dry run")) if n]
        self._bar.head.configure(text=", ".join(parts) or "Nothing rendered")
        self._bar.note.configure(text=f"{report.total} in total, {'cancelled' if cancelled else 'finished'} "
                                      f"in {clock(report.elapsed_time)}")
        if not report.total:   # the batch could not start: the reasons were not logged yet
            for problem in report.errors:
                self._bar.log(f"✘  {problem}", "error")
        if report.breaker_tripped:
            self._bar.log("⚡ Too many errors: the batch was stopped.", "error")
        self._bar.offer_retry(len(self._failed))
        if cancelled:
            self._on_status("● CANCELLED", _WARN)
            return
        self._bar.fill()
        ok = not (report.errors or report.breaker_tripped)
        self._on_status("● DONE" if ok else "● DONE (ERRORS)", _OK if ok else _ERROR)

    # =========================================================================
    # Config persistence
    # =========================================================================

    def _restore_config(self) -> None:
        cfg = load_config()
        for key, var in self._saved.items():
            if (value := cfg.get(key)) is not None:
                var.set(bool(value) if isinstance(var, ctk.BooleanVar) else str(value))
        if self._media_var.get() not in _MEDIA:
            self._media_var.set("Cartridge")
        if self._size_var.get() not in SIZES:
            self._size_var.set(SIZES[0])
        self._preview.set_background(cfg.get("mix_background", ""))

    def save_config(self) -> None:
        """Merge the settings of this tab into the shared config file."""
        cfg = load_config()
        cfg |= {key: var.get() for key, var in self._saved.items()}
        cfg["mix_background"] = self._preview.background
        _save_config_file(cfg)
