"""
gui/jobs.py — Work outside the window's thread
================================================
"""
from __future__ import annotations

import queue
import threading
import tkinter as tk
from collections.abc import Callable


def in_background(widget: tk.Misc, work: Callable[[], object], done: Callable[[object], None],
                  daemon: bool = False) -> None:
    """
    Run *work* in a thread and hand its result, or its exception, to *done* in this one.

    Only work without ImageMagick can be a *daemon*: when the program ends, the
    library closes, and a thread still drawing would crash it.  Others are waited for.
    """
    answer: queue.Queue = queue.Queue()

    def run() -> None:
        try:
            answer.put(work())
        except Exception as exc:
            answer.put(exc)

    def poll() -> None:
        try:
            result = answer.get_nowait()
        except queue.Empty:
            widget.after(40, poll)
        else:
            done(result)

    threading.Thread(target=run, daemon=daemon).start()
    widget.after(20, poll)
