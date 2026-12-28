"""
engine/gamepad.py — One picture with the controls of a game
=============================================================
A dark picture: the gamepad in the center, a line from each button to its
action, the marquee above and one piece of the game below.  All numbers are
pixels of that picture.
"""

from __future__ import annotations

from math import sqrt
from pathlib import Path
from typing import Literal, NamedTuple

from wand.color import Color
from wand.drawing import Drawing
from wand.image import Image

from engine.blending import describe, is_rgba
from engine.pieces import draw_shadow, fitted
from engine.title import DEFAULT_FONT, text_width

SIZE = (1920, 1080)

_CENTER, _EDGE   = "#232833", "#0b0d11"            # background
_CUBE            = "rgba(143, 160, 200, 0.055)"    # the large cubes in it
_CUBES           = (500, 760)
_LEFT, _RIGHT    = "#3fd0e4", "#b98be0"            # lines without a color of their own
_CORNERS         = "#3fd0e4", "#e25fc6"            # above the two texts in the corners
_TEXT, _NOTE     = "#f1f4f8", "#9aa5b6"
_CAP, _INK       = "#c3ccd8", "#11141a"            # the mark of a button, and what is on it
_HALO            = "#0b0d11"
_NONE            = "#ffffff00"                    # not black: ImageMagick 6 writes that one as the name "none"

_TAG_WIDTH, _TAG_HEIGHT = 376, 50
_TAG_LEFT, _TAG_RIGHT   = 436, 1484                # where the lines meet the texts
_TEXT_SIZE              = 33
_STRIP                  = 8                        # width of one step of the fading tag
_MARQUEE, _MARQUEE_TOP  = (600, 140), 34
_PIECE, _FLOOR          = (520, 226), 1050
_MARGIN, _NOTE_LINE     = 60, 1043
_HOTKEYS_BOTTOM         = 990                      # of the panel, which grows to the top
_HOTKEY_ROW, _HOTKEY_TITLE, _HOTKEY_TEXT = 38, 34, 27


class Mark(NamedTuple):
    """A button as a small drawing beside a text."""
    kind:  Literal["round", "key", "stick", "dpad"] = "key"
    label: str = ""                                        # can be the name of a symbol
    color: str | None = None                               # of a round mark


class Hotkey(NamedTuple):
    """Buttons that do something together, in all games."""
    text:  str
    marks: tuple[Mark, ...]


class Callout(NamedTuple):
    """The action of one button."""
    text:  str
    line:  tuple[tuple[int, int], ...]                     # from the button to the height of the text
    mark:  Literal["round", "key", "stick", "dpad"] = "key"
    label: str = ""                                        # on the mark; can be the name of a symbol
    color: str | None = None                               # of the line and of a round mark


def compose_gamepad(
    gamepad:  Image,
    position: tuple[int, int],
    callouts: list[Callout],
    *,
    marquee:  Image | None = None,
    piece:    Image | None = None,
    notes:    tuple[str, str] = ("", ""),
    hotkeys:  list[Hotkey] | None = None,
    font:     Path | None = None,
) -> Image:
    """
    Return the picture of the controls of one game.

    *gamepad* is the drawing, with the used buttons on, and *position* its place.
    *piece* is the box, the cartridge or the disc.  *notes* are the texts in the two
    lower corners.  A text is on the side where its line goes.  *hotkeys* are in a panel
    above the right corner.
    """
    for name, img in (("gamepad", gamepad), ("marquee", marquee), ("piece", piece)):
        assert img is None or is_rgba(img), f"{name} must be RGBA, got {describe(img)}"
    assert all(c.line for c in callouts), "each callout must have a line"

    path = str(font or DEFAULT_FONT)
    out  = _background()
    out.composite(gamepad, left=position[0], top=position[1], operator="over")
    with Drawing() as draw:
        draw.font = path
        for callout in callouts:
            _draw_callout(draw, callout, path)
        if hotkeys:
            _draw_hotkeys(draw, hotkeys, path)
        for note, color, side in zip(notes, _CORNERS, (-1, 1)):
            if note:
                x = _MARGIN if side < 0 else SIZE[0] - _MARGIN
                _box(draw, x, _NOTE_LINE - 37, x - side * 34, _NOTE_LINE - 33, 2, color)
                _write(draw, x, _NOTE_LINE, note, 25, _NOTE, "left" if side < 0 else "right")
        draw(out)

    for img, area, top in ((marquee, _MARQUEE, _MARQUEE_TOP), (piece, _PIECE, None)):
        if img is not None:
            with fitted(img, *area) as small:
                left = (SIZE[0] - small.width) // 2
                y    = _FLOOR - small.height if top is None else top + (area[1] - small.height) // 2
                draw_shadow(out, small, left, y)
                out.composite(small, left=left, top=y, operator="over")
    return out


def _background() -> Image:
    out = Image(width=SIZE[0], height=SIZE[1], pseudo=f"radial-gradient:{_CENTER}-{_EDGE}")
    out.alpha_channel = "set"
    cx, cy = SIZE[0] / 2, 560
    with Drawing() as draw:
        draw.fill_color   = Color(_NONE)
        draw.stroke_color = Color(_CUBE)
        draw.stroke_width = 2
        for r in _CUBES:
            x, y = r * sqrt(3) / 2, r / 2
            draw.polygon([(cx, cy - r), (cx + x, cy - y), (cx + x, cy + y), (cx, cy + r), (cx - x, cy + y), (cx - x, cy - y)])
            draw.polyline([(cx - x, cy - y), (cx, cy), (cx + x, cy - y)])
            draw.line((cx, cy), (cx, cy + r))
        draw(out)
    return out


def _draw_callout(draw: Drawing, callout: Callout, font: str) -> None:
    """The line, the tag that fades to the outside, the mark of the button and the text."""
    side  = 1 if callout.line[-1][0] > SIZE[0] / 2 else -1     # 1: to the right
    edge  = _TAG_RIGHT if side > 0 else _TAG_LEFT
    color = callout.color or (_RIGHT if side > 0 else _LEFT)
    y     = callout.line[-1][1]

    points = [*callout.line, (edge, y)]
    for stroke, width in ((_HALO, 7), (color, 2.4)):
        _pen(draw, _NONE, stroke, width)
        draw.stroke_opacity = 0.6 if stroke == _HALO else 0.9
        draw.polyline(points)
    draw.stroke_opacity = 1
    _pen(draw, color, _HALO, 2)
    _circle(draw, *points[0], 5)

    steps = _TAG_WIDTH // _STRIP
    for i in range(steps):
        _pen(draw, f"rgba(255, 255, 255, {0.09 * (1 - i / steps):.4f})")
        near, far = edge + side * i * _STRIP, edge + side * ((i + 1) * _STRIP - 1)
        draw.rectangle(left=min(near, far), right=max(near, far), top=y - _TAG_HEIGHT // 2, bottom=y + _TAG_HEIGHT // 2 - 1)
    _box(draw, edge - 2, y - 19, edge + 2, y + 19, 2, color)

    start = edge + side * 16
    width = _draw_mark(draw, Mark(callout.mark, callout.label, callout.color), start, y, side, font)
    start += side * (width + 14)
    size   = _size_for(callout.text, _TEXT_SIZE, _TAG_WIDTH - 16 - width - 14, font)
    _write(draw, start, y + 0.35 * size, callout.text, size, _TEXT, "left" if side > 0 else "right")


def _draw_hotkeys(draw: Drawing, hotkeys: list[Hotkey], font: str) -> None:
    """A panel with one line for each hotkey: its buttons with "+" between them, and the text."""
    right = _TAG_RIGHT + _TAG_WIDTH
    top   = _HOTKEYS_BOTTOM - _HOTKEY_TITLE - _HOTKEY_ROW * len(hotkeys)
    _box(draw, _TAG_RIGHT, top, right, _HOTKEYS_BOTTOM, 10, "rgba(255, 255, 255, 0.045)")
    _box(draw, _TAG_RIGHT - 2, top, _TAG_RIGHT + 2, _HOTKEYS_BOTTOM, 2, _LEFT)
    _write(draw, _TAG_RIGHT + 16, top + 25, "HOTKEYS", 20, _NOTE, "left")
    for i, hotkey in enumerate(hotkeys):
        x, y = _TAG_RIGHT + 16.0, top + _HOTKEY_TITLE + _HOTKEY_ROW * i + 17
        for n, mark in enumerate(hotkey.marks):
            if n:
                _write(draw, x + 12, y + 8, "+", 24, _NOTE)
                x += 24
            x += _draw_mark(draw, mark, x, y, 1, font)
        size = _size_for(hotkey.text, _HOTKEY_TEXT, right - 12 - x - 14, font)
        _write(draw, x + 14, y + 0.35 * size, hotkey.text, size, _TEXT, "left")


def _size_for(text: str, size: float, space: float, font: str) -> float:
    """*size*, or a smaller one with which *text* has the width *space*."""
    return min(size, 100 * space / max(1.0, text_width(text, font, 100)))


def _draw_mark(draw: Drawing, mark: Mark, x: float, y: float, side: int, font: str) -> float:
    """Draw the button as a small mark that starts at *x*.  Returns its width."""
    if mark.kind == "key":
        width = max(44, 16 + text_width(mark.label, font, 23))
        _box(draw, x, y - 16, x + side * width, y + 16, 7, _CAP)
        _write(draw, x + side * width / 2, y + 8, mark.label, 23, _INK)
        return width

    cx, r = x + side * 18, 18
    if mark.kind == "dpad":
        _box(draw, cx - 6, y - r, cx + 6, y + r, 2, _CAP)
        _box(draw, cx - r, y - 6, cx + r, y + 6, 2, _CAP)
    elif mark.kind == "stick":
        _pen(draw, "#1a1e26", _CAP, 2.4)
        _circle(draw, cx, y, 17)
        _pen(draw, _CAP)
        _circle(draw, cx, y, 11.5)
        _write(draw, cx, y + 7, mark.label, 19, _INK)
    else:
        _pen(draw, mark.color or _CAP)
        _circle(draw, cx, y, r)
        _pen(draw, _NONE, _INK, 2.6)
        q = r * 0.48
        if mark.label == "triangle":
            draw.polygon([(cx, y - 1.05 * q), (cx + q, y + 0.7 * q), (cx - q, y + 0.7 * q)])
        elif mark.label == "circle":
            _circle(draw, cx, y, q)
        elif mark.label == "square":
            draw.polygon([(cx + a * q, y + b * q) for a, b in ((-.8, -.8), (.8, -.8), (.8, .8), (-.8, .8))])
        elif mark.label == "cross":
            for b in (-.8, .8):
                draw.line((cx - .8 * q, y - b * q), (cx + .8 * q, y + b * q))
        else:
            _write(draw, cx, y + 7.5, mark.label, 21, _INK)
    return 2 * r


def _pen(draw: Drawing, fill: str, stroke: str = _NONE, width: float = 0) -> None:
    draw.fill_color, draw.stroke_color, draw.stroke_width = Color(fill), Color(stroke), width
    draw.stroke_line_join = draw.stroke_line_cap = "round"


def _circle(draw: Drawing, x: float, y: float, radius: float) -> None:
    draw.circle((x, y), (x + radius, y))


def _box(draw: Drawing, x1: float, y1: float, x2: float, y2: float, radius: float, color: str) -> None:
    _pen(draw, color)
    draw.rectangle(left=min(x1, x2), top=y1, right=max(x1, x2), bottom=y2, radius=radius)


def _write(draw: Drawing, x: float, y: float, text: str, size: float, color: str,
           align: str = "center") -> None:
    if text:   # a gamepad can have a button without a label
        _pen(draw, color)
        draw.font_size, draw.text_alignment = size, align
        draw.text(round(x), round(y), text)
