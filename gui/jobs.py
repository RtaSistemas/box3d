"""
gui/jobs.py — Work outside the window's thread
================================================
"""
from __future__ import annotations

import os
import queue
import sys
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


def system_environment() -> dict[str, str]:
    """
    The environment for a program of the system.

    The executable has its own libraries, and PyInstaller puts them in the search
    path.  A file manager that loads them does not start.
    """
    env = dict(os.environ)
    if getattr(sys, "frozen", False):
        for name in ("LD_LIBRARY_PATH", "DYLD_LIBRARY_PATH"):
            env.pop(name, None)
            if original := env.pop(f"{name}_ORIG", None):
                env[name] = original
        for name in [n for n in env if n.startswith("MAGICK_") or n in ("TCL_LIBRARY", "TK_LIBRARY")]:
            del env[name]
    return env
