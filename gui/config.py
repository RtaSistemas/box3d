"""
gui/config.py — Box3D GUI settings persistence
"""
from __future__ import annotations

import json
import logging
from pathlib import Path

from cli.bootstrap import _DATA

log = logging.getLogger(__name__)

_CONFIG_PATH: Path = _DATA / "gui_config.json"


def load_config() -> dict:
    """
    Return the saved settings, or {} when the file is missing or damaged.

    All settings are texts, numbers and switches.  Anything else is left out: it would keep the window from opening.
    """
    try:
        data = json.loads(_CONFIG_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {}
    return {k: v for k, v in data.items() if isinstance(v, (str, int, float))} if isinstance(data, dict) else {}


def save_config(data: dict) -> None:
    """Write GUI settings to disk; logs but does not raise on failure."""
    try:
        # A full disk or a crash while writing must not delete the settings.
        part = _CONFIG_PATH.with_name(_CONFIG_PATH.name + ".tmp")
        part.write_text(json.dumps(data, indent=2), encoding="utf-8")
        part.replace(_CONFIG_PATH)
    except Exception as exc:
        log.warning("Config save failed (%s): %s", _CONFIG_PATH, exc)
