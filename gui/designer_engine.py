"""
gui/designer_engine.py — Box3D Designer canvas engine
======================================================
Pure interaction logic for the visual profile geometry designer.
Manages objects, selection, drag/resize, zoom/pan, and canvas rendering.

Zero application state — two callbacks bridge engine ↔ UI:
    on_change_cb()     — called when an object or a logo space is moved/resized
    on_select_cb()     — called when the selection changes
    on_zoom_cb()       — called when the drawing was made with another zoom

The spine and the cover are quads in template pixels.  The three logo spaces are
rectangles on the *flat* spine, as ``profile.json`` keeps them; they are drawn on
the spine in perspective, where the finished box shows the logos.
"""
from __future__ import annotations

import copy
import math
from dataclasses import asdict
from typing import TYPE_CHECKING, Callable, Protocol, runtime_checkable

if TYPE_CHECKING:
    import tkinter as tk

from PIL import Image, ImageDraw

try:
    from PIL import ImageTk
except ImportError as _itk_err:
    raise ImportError(
        "PIL.ImageTk is unavailable — tkinter may be missing from the bundle. "
        f"Original error: {_itk_err}"
    ) from _itk_err


@runtime_checkable
class CanvasProtocol(Protocol):
    """Structural interface satisfied by tkinter.Canvas (and test doubles)."""

    def create_image(self, x: float, y: float, **kwargs) -> int: ...
    def create_rectangle(self, x0: float, y0: float, x1: float, y1: float, **kwargs) -> int: ...
    def create_line(self, *coords, **kwargs) -> int: ...
    def create_polygon(self, *coords, **kwargs) -> int: ...
    def cget(self, key: str) -> str: ...
    def create_text(self, x: float, y: float, **kwargs) -> int: ...
    def bbox(self, *args) -> tuple[int, int, int, int]: ...
    def tag_lower(self, *args) -> None: ...
    def delete(self, *args) -> None: ...
    def bind(self, sequence: str, func, add: bool = False) -> None: ...
    def winfo_width(self) -> int: ...
    def winfo_height(self) -> int: ...

from core.models import COVER_SLOTS, CoverShape, default_cover_slot
from engine.shape import Plane, outlines

from .constants import (
    _BG, _BORDER, _DIM, _DSN_COLORS, _FONT_UI, _HANDLE_SIZE, _MIN_DIM,
)

CORNERS = ("tl", "tr", "br", "bl")
SLOTS   = ("top", "game", "bottom")

# The corners where the cover and the spine meet: (of the cover, of the spine).
_JOINTS = (("tl", "tr"), ("bl", "br"))

_LENS      = 170   # px (canvas space): size of the magnifier
_LENS_ZOOM = 4.0
_CLICK     = 3     # px (canvas space): a click may move the mouse this much


class DesignerEngine:
    """Interactive canvas engine for Box3D profile geometry design.

    All object coordinates are stored in *template space* (original image px).
    The canvas display applies zoom/pan transforms on every redraw.
    """

    def __init__(
        self,
        canvas: CanvasProtocol,
        on_change_cb: Callable[[], None] | None = None,
        on_select_cb: Callable[[], None] | None = None,
        on_zoom_cb:   Callable[[], None] | None = None,
    ) -> None:
        self.canvas     = canvas
        self._on_change = on_change_cb or (lambda: None)
        self._on_select = on_select_cb or (lambda: None)

        self.objects:  list[dict]   = []
        self.has_spine = True                   # a box; False: a cartridge or a disc
        self.slots:    dict[str, dict] = {}     # logo spaces: on the spine of a box, else on the cover
        self.selected: str | None   = None      # "spine", "cover" or one of SLOTS
        self.corner:   str | None   = None      # of the selected piece: the arrow keys move only this one
        self.grouped = True                     # cover and spine move together; only here, not in the profile

        self.shape:  CoverShape | None = None   # of the cover; None: plain, or a picture has it
        self.aspect: float | None      = None   # real width / height of the cover

        self.zoom  = 1.0
        self.pan_x = 0.0
        self.pan_y = 0.0

        self.template_img: Image.Image | None      = None
        self._photo: ImageTk.PhotoImage | None = None
        self._lens:  ImageTk.PhotoImage | None = None
        self._base:  tuple[tuple, Image.Image] | None = None   # template as last drawn

        self.template_w = 703
        self.template_h = 1000

        self.grid_size    = 10
        self.snap_to_grid = False
        self.show_grid    = True

        self._on_zoom    = on_zoom_cb or (lambda: None)
        self._drawn_zoom = 0.0
        self._fitted     = True    # keep the whole template visible when the space changes
        self._drag:      dict | None  = None
        self._panning    = False
        self._pan_start: tuple | None = None
        self._space_down = False

        self._bind_events()
        self.redraw()

    # ── Coordinate transforms ─────────────────────────────────────────────────

    def to_canvas(self, tx: float, ty: float) -> tuple[float, float]:
        """Template space → canvas pixel coords."""
        return tx * self.zoom + self.pan_x, ty * self.zoom + self.pan_y

    def to_template(self, cx: float, cy: float) -> tuple[float, float]:
        """Canvas pixel coords → template space."""
        return (cx - self.pan_x) / self.zoom, (cy - self.pan_y) / self.zoom

    def _snap(self, v: float) -> float:
        if self.snap_to_grid and self.grid_size > 0:
            return round(v / self.grid_size) * self.grid_size
        return v

    # ── Template ─────────────────────────────────────────────────────────────

    def set_template(self, pil_img: Image.Image | None) -> None:
        """Another template; the caller sets ``template_w`` and ``template_h``."""
        self.template_img = pil_img
        self._base        = None
        self.redraw()

    # ── Objects ───────────────────────────────────────────────────────────────

    @property
    def dragging(self) -> bool:
        return self._drag is not None

    def find(self, obj_type: str | None) -> dict | None:
        return next((o for o in self.objects if o["type"] == obj_type), None)

    @property
    def current(self) -> dict | None:
        """The selected piece; the face when one of its logo spaces is selected."""
        return self.face if self.selected in SLOTS else self.find(self.selected)

    @property
    def face(self) -> dict | None:
        """The piece with the logos: the spine of a box, the cover of a cartridge or a disc."""
        return self.find("spine" if self.has_spine else "cover")

    def select(self, name: str | None, corner: str | None = None) -> None:
        self.selected = name if name in self.slots or self.find(name) else None
        self.corner   = corner if self.find(name) else None
        self.redraw()
        self._on_select()

    def add_object(self, obj_type: str) -> None:
        if self.find(obj_type):
            return
        w = max(_MIN_DIM, int(self.template_w * 0.35))
        h = max(_MIN_DIM, int(self.template_h * 0.40))
        if self.shape and self.shape.kind == "disc":
            w = h = min(w, h)
        obj = {
            "type": obj_type,
            "x": (self.template_w - w) // 2,
            "y": (self.template_h - h) // 2,
            "w": w, "h": h,
        }
        if self.grouped and self.objects:
            obj["quad"] = self._beside(self.quad_of(self.objects[0]), obj_type)
            self._update_bbox(obj)
            w, h = obj["w"], obj["h"]
        self.objects.append(obj)
        if obj_type == "spine":
            self.slots = default_slots(w, h)
        elif not self.has_spine:
            self.slots = cover_slots({}, w, h)
        self.select(obj_type)
        self._on_change()

    def remove_selected(self) -> None:
        """Remove the selected piece.  The logo spaces go only with their face."""
        if self.selected in SLOTS or not self.current:
            return
        if self.current is self.face:
            self.slots = {}
        self.objects = [o for o in self.objects if o is not self.current]
        self.select(None)
        self._on_change()

    # ── Cover and spine together ──────────────────────────────────────────────

    def _beside(self, quad: dict, obj_type: str) -> dict:
        """Corners of a new piece that touches the other one, which has the corners *quad*."""
        if obj_type == "spine":
            top, bottom = quad["tl"], quad["bl"]
            w = max(_MIN_DIM, min(self.template_w * .15, top[0], bottom[0]))
            return {"tl": [top[0] - w, top[1]], "tr": list(top), "br": list(bottom), "bl": [bottom[0] - w, bottom[1]]}
        top, bottom = quad["tr"], quad["br"]
        w = max(_MIN_DIM, min(self.template_w * .35, self.template_w - top[0], self.template_w - bottom[0]))
        return {"tl": list(top), "tr": [top[0] + w, top[1]], "br": [bottom[0] + w, bottom[1]], "bl": list(bottom)}

    def _quads(self) -> dict[str, dict]:
        return {o["type"]: copy.deepcopy(self.quad_of(o)) for o in self.objects}

    def _follow(self, obj: dict, before: dict[str, dict]) -> None:
        """
        *obj* changed: move the other piece of the group too.  *before* are the quads as they were.

        A piece that moves takes the whole other piece along.  A corner takes only the corner that it touches.
        """
        name  = "spine" if obj["type"] == "cover" else "cover"
        other = self.find(name)
        if not self.grouped or other is None:
            return
        old, new, quad = before[obj["type"]], self.quad_of(obj), copy.deepcopy(before[name])
        moves = {k: (new[k][0] - old[k][0], new[k][1] - old[k][1]) for k in CORNERS}
        if all(math.dist(moves[k], moves["tl"]) < 1e-6 for k in CORNERS):
            follow = moves
        else:
            joints = _JOINTS if name == "spine" else [joint[::-1] for joint in _JOINTS]
            follow = {theirs: moves[mine] for mine, theirs in joints
                      if math.dist(old[mine], quad[theirs]) <= self.template_h / 100}
        for corner, (dx, dy) in follow.items():
            if dx or dy:
                quad[corner] = [quad[corner][0] + dx, quad[corner][1] + dy]
        if quad != self.quad_of(other):
            other["quad"] = quad
            self._update_bbox(other)

    @staticmethod
    def flat_size(obj: dict) -> tuple[float, float]:
        """Size without perspective: given by the user, or as drawn."""
        return tuple(obj.get("size") or (obj["w"], obj["h"]))

    @staticmethod
    def quad_of(obj: dict) -> dict:
        if obj.get("quad"):
            return obj["quad"]
        x, y, w, h = obj["x"], obj["y"], obj["w"], obj["h"]
        return {"tl": [x, y], "tr": [x + w, y], "br": [x + w, y + h], "bl": [x, y + h]}

    def _plane(self) -> Plane | None:
        """The perspective of the logo spaces."""
        face = self.face
        try:
            return _plane_of(face) if face else None
        except ValueError:
            return None

    def slot_quad(self, name: str) -> dict | None:
        """Corners of a logo space in the template, or ``None`` when it cannot be drawn."""
        plane = self._plane()
        if plane is None or name not in self.slots:
            return None
        s      = self.slots[name]
        x      = s.get("center_x", plane.w / 2)
        x0, x1 = x - s["max_w"] / 2, x + s["max_w"] / 2
        y0, y1 = s["center_y"] - s["max_h"] / 2, s["center_y"] + s["max_h"] / 2
        try:
            return {k: plane.to_quad(x, y)
                    for k, x, y in (("tl", x0, y0), ("tr", x1, y0), ("br", x1, y1), ("bl", x0, y1))}
        except ValueError:
            return None

    def cover_lines(self) -> list[list[tuple[float, float]]]:
        """The shape of the cover in the template: its outer line, and the hole of a disc.  Empty: it is plain."""
        cover = self.find("cover")
        if cover is None or self.shape is None:
            return []
        try:
            return outlines(self.shape, _plane_of(cover), self.aspect, spine=self.find("spine") is not None)
        except ValueError:
            return []

    # ── Zoom / Pan ────────────────────────────────────────────────────────────

    def set_zoom(
        self,
        z: float,
        origin_cx: float | None = None,
        origin_cy: float | None = None,
    ) -> None:
        prev      = self.zoom
        self.zoom = max(0.05, min(8.0, z))
        if origin_cx is not None and prev > 0:
            r          = self.zoom / prev
            self.pan_x = origin_cx - (origin_cx - self.pan_x) * r
            self.pan_y = origin_cy - (origin_cy - self.pan_y) * r
        self._fitted = False
        self.redraw()

    def fit_to_screen(self) -> None:
        cw = self.canvas.winfo_width()
        ch = self.canvas.winfo_height()
        if cw < 10 or ch < 10:
            return
        z          = min(
            (cw - 40) / max(1, self.template_w),
            (ch - 40) / max(1, self.template_h),
            1.0,
        )
        self.zoom  = max(0.05, min(8.0, z))
        self.pan_x = round((cw - self.template_w * self.zoom) / 2)
        self.pan_y = round((ch - self.template_h * self.zoom) / 2)
        self._fitted = True
        self.redraw()

    def _resized(self, _e) -> None:
        if self._fitted:
            self.fit_to_screen()
        else:
            self.redraw()

    # ── Drawing ───────────────────────────────────────────────────────────────

    def redraw(self) -> None:
        self.canvas.delete("all")
        cw, ch = self.canvas.winfo_width(), self.canvas.winfo_height()
        if cw < 10 or ch < 10:
            return   # not on screen yet
        shapes = [(o["type"], self.quad_of(o)) for o in self.objects]
        shapes += [(name, q) for name in self.slots if (q := self.slot_quad(name))]
        shapes = [(name, {k: self.to_canvas(*q[k]) for k in CORNERS}) for name, q in shapes]

        lines  = [[self.to_canvas(*p) for p in line] for line in self.cover_lines()]

        picture = self._visible_template(cw, ch).copy()
        paint   = ImageDraw.Draw(picture, "RGBA")
        for name, quad in shapes:   # Tk cannot draw anything translucent
            alpha = "50" if name == self.selected else "28"
            area  = [quad[k] for k in CORNERS]
            if name == "cover" and lines:   # one path that goes around the hole too
                area = [p for line in lines for p in (*line, line[0])] + [lines[0][0]]
            paint.polygon(area, fill=self._color(name) + alpha)
        self._photo = ImageTk.PhotoImage(picture)
        self.canvas.create_image(0, 0, anchor="nw", image=self._photo)
        if self.template_img is None:
            self._draw_empty()
        if self.show_grid:
            self._draw_grid()
        for name, quad in shapes:
            self._draw_shape(name, quad)
        for line in lines:
            self.canvas.create_polygon([v for p in line for v in p], fill="", outline=self._color("cover"), width=2)
        if self.zoom != self._drawn_zoom:
            self._drawn_zoom = self.zoom
            self._on_zoom()
        # The handles come last: nothing may cover them.
        with_handles = {self.selected, self.current["type"]} if self.current else set()
        for name, quad in shapes:
            if name in with_handles:
                self._draw_handles(name, quad)
        if self.corner and self.current and self.zoom <= _LENS_ZOOM / 2:
            self._draw_lens(cw, ch)

    @staticmethod
    def _color(name: str) -> str:
        return _DSN_COLORS.get(name, _DSN_COLORS["slot"])

    def _visible_template(self, cw: int, ch: int) -> Image.Image:
        """The part of the template on the canvas: at 200 % the whole would be huge."""
        background = self.canvas.cget("bg")
        key = (cw, ch, self.zoom, self.pan_x, self.pan_y, background, self.template_w, self.template_h)
        if self._base is None or self._base[0] != key:
            self._base = (key, self._template_part(cw, ch, self.zoom, self.pan_x, self.pan_y, Image.BILINEAR))
        return self._base[1]

    def _template_part(self, w: int, h: int, zoom: float, x0: float, y0: float, resample: int) -> Image.Image:
        """The template at that zoom, with its top left corner at (*x0*, *y0*) of a picture of *w* × *h*."""
        base = Image.new("RGB", (w, h), self.canvas.cget("bg"))
        if self.template_img is not None:
            x1, y1 = x0 + self.template_w * zoom, y0 + self.template_h * zoom
            left, top     = max(0, round(x0)), max(0, round(y0))
            right, bottom = min(w, round(x1)), min(h, round(y1))
            if right > left and bottom > top:
                sx = self.template_img.width  / (x1 - x0)
                sy = self.template_img.height / (y1 - y0)
                box = (max(0, (left - x0) * sx), max(0, (top - y0) * sy),
                       min(self.template_img.width,  (right - x0) * sx),
                       min(self.template_img.height, (bottom - y0) * sy))
                part = self.template_img.resize((right - left, bottom - top), resample, box=box, reducing_gap=2)
                base.paste(part, (left, top), part)
        return base

    def _draw_lens(self, cw: int, ch: int) -> None:
        """The magnifier: the pixels around the selected corner, beside it."""
        x, y   = self.quad_of(self.current)[self.corner]
        cx, cy = self.to_canvas(x, y)
        if not (0 <= cx <= cw and 0 <= cy <= ch):
            return
        half, z = _LENS / 2, _LENS_ZOOM
        x0, y0  = half - x * z, half - y * z
        picture = self._template_part(_LENS, _LENS, z, x0, y0, Image.NEAREST)
        paint   = ImageDraw.Draw(picture)
        for obj in self.objects:
            quad  = self.quad_of(obj)
            lines = [[quad[k] for k in CORNERS]] + (self.cover_lines() if obj["type"] == "cover" else [])
            for line in lines:
                points = [(px * z + x0, py * z + y0) for px, py in line]
                paint.line([*points, points[0]], fill=self._color(obj["type"]), width=2)
        paint.ellipse((half - 5, half - 5, half + 5, half + 5), outline="#ffffff", width=2)
        self._lens = ImageTk.PhotoImage(picture)
        # Towards the middle of the drawing, where there is space.
        left = cx + 30 if cx < cw / 2 else cx - 30 - _LENS
        top  = cy + 30 if cy < ch / 2 else cy - 30 - _LENS
        left, top = max(4, min(left, cw - _LENS - 4)), max(4, min(top, ch - _LENS - 4))
        self.canvas.create_image(left, top, anchor="nw", image=self._lens, tags="lens")
        self.canvas.create_rectangle(left - 1, top - 1, left + _LENS, top + _LENS, fill="", tags="lens",
                                     outline=self._color(self.selected), width=2)

    def _draw_text(self, x: float, y: float, text: str, color: str, *font) -> None:
        """A text on a dark plate: the drawing below it can have any color."""
        item  = self.canvas.create_text(x, y, text=text, fill=color, font=(_FONT_UI, *font), justify="center", tags="name")
        x1, y1, x2, y2 = self.canvas.bbox(item)
        plate = self.canvas.create_rectangle(x1 - 4, y1 - 2, x2 + 4, y2 + 2, fill=_BG, width=0, tags="plate")
        self.canvas.tag_lower(plate, item)

    def _draw_empty(self) -> None:
        x1, y1 = self.to_canvas(0, 0)
        x2, y2 = self.to_canvas(self.template_w, self.template_h)
        self.canvas.create_rectangle(x1, y1, x2, y2, outline=_BORDER, width=2)
        if not self.objects:
            self._draw_text((x1 + x2) / 2, (y1 + y2) / 2, "Open a profile, or load\na template image to begin", _DIM, 11)

    def _draw_grid(self) -> None:
        """One line per step, or per 2, 5, 10… steps where they would be too close."""
        g = next(self.grid_size * self.zoom * 10 ** i * n for i in range(6) for n in (1, 2, 5)
                 if self.grid_size * self.zoom * 10 ** i * n >= 12)
        cw = self.canvas.winfo_width() or 800
        ch = self.canvas.winfo_height() or 600
        x1, y1 = self.to_canvas(0, 0)
        x2, y2 = self.to_canvas(self.template_w, self.template_h)
        dx1 = max(x1, 0);  dy1 = max(y1, 0)
        dx2 = min(x2, cw); dy2 = min(y2, ch)
        gx = x1 + math.ceil((dx1 - x1) / g) * g
        while gx <= dx2:
            self.canvas.create_line(gx, dy1, gx, dy2, fill=_BORDER, width=1)
            gx += g
        gy = y1 + math.ceil((dy1 - y1) / g) * g
        while gy <= dy2:
            self.canvas.create_line(dx1, gy, dx2, gy, fill=_BORDER, width=1)
            gy += g

    def _draw_shape(self, name: str, quad: dict) -> None:
        color    = self._color(name)
        selected = name in (self.selected, self.current and self.current["type"])
        plain    = name != "cover" or not self.cover_lines()   # else its shape has the full line
        points   = [quad[k] for k in CORNERS]
        self.canvas.create_polygon(
            [v for p in points for v in p], fill="", outline=color,
            width=2 if selected and plain else 1, dash=() if selected and plain else (4, 3),
        )
        if self.face is None or name != self.face["type"]:   # the logo spaces are written there
            self._draw_text(sum(p[0] for p in points) / 4, sum(p[1] for p in points) / 4, name.capitalize(), color, 9, "bold")

    def _draw_handles(self, name: str, quad: dict) -> None:
        hs = _HANDLE_SIZE / 2
        for corner, (x, y) in quad.items():
            chosen = name == self.selected and corner == self.corner
            self.canvas.create_rectangle(x - hs, y - hs, x + hs, y + hs, width=1, outline=_BG,
                                         fill="#ffffff" if chosen else self._color(name))

    # ── Hit testing ───────────────────────────────────────────────────────────

    def _hit_handle(self, tx: float, ty: float) -> tuple[str, str] | None:
        """Name and corner of the handle at that point: the logo space before its face."""
        hs = (_HANDLE_SIZE + 4) / 2 / self.zoom   # tolerance in template space
        for name in (self.selected, self.current and self.current["type"]):
            obj  = self.find(name)
            quad = self.quad_of(obj) if obj else self.slot_quad(name)
            for corner, (hx, hy) in (quad or {}).items():
                if abs(tx - hx) < hs and abs(ty - hy) < hs:
                    return name, corner
        return None

    @staticmethod
    def _point_in_poly(px: float, py: float, poly: list) -> bool:
        inside = False
        j = len(poly) - 1
        for i, (xi, yi) in enumerate(poly):
            xj, yj = poly[j]
            if (yi > py) != (yj > py) and px < (xj - xi) * (py - yi) / (yj - yi) + xi:
                inside = not inside
            j = i
        return inside

    def _hit_shape(self, tx: float, ty: float) -> str | None:
        shapes = [(name, self.slot_quad(name)) for name in self.slots]
        shapes += [(o["type"], self.quad_of(o)) for o in reversed(self.objects)]
        for name, quad in shapes:
            if quad and self._point_in_poly(tx, ty, [quad[k] for k in CORNERS]):
                return name
        return None

    def _update_bbox(self, obj: dict) -> None:
        q = obj.get("quad")
        if not q:
            return
        xs = [q[k][0] for k in ("tl", "tr", "br", "bl")]
        ys = [q[k][1] for k in ("tl", "tr", "br", "bl")]
        obj["x"] = min(xs); obj["y"] = min(ys)
        obj["w"] = max(xs) - obj["x"]
        obj["h"] = max(ys) - obj["y"]

    def set_property(self, obj: dict, key: str, value: float) -> None:
        """Set x, y, w or h.  With a quad, x and y move it; w and h are the flat size."""
        before = self._quads()
        if not obj.get("quad"):
            obj[key] = value
        elif key in ("x", "y"):
            axis = "xy".index(key)
            for corner in obj["quad"].values():
                corner[axis] += value - obj[key]
            self._update_bbox(obj)
        else:
            size = list(obj.get("size") or (obj["w"], obj["h"]))
            size["wh".index(key)] = value
            obj["size"] = size
        self._follow(obj, before)
        self.redraw()

    def set_corner(self, obj: dict, corner: str, axis: str, value: float) -> None:
        point = list(self.quad_of(obj)[corner])
        point["xy".index(axis)] = value
        self._set_corner(obj, corner, point)
        self.redraw()

    def _set_corner(self, obj: dict, corner: str, point: list[float]) -> None:
        before = self._quads()
        obj["quad"] = copy.deepcopy(self.quad_of(obj)) | {corner: point}
        self._update_bbox(obj)
        self._follow(obj, before)

    # ── Mouse / keyboard events ───────────────────────────────────────────────

    def _bind_events(self) -> None:
        c = self.canvas
        c.configure(takefocus=True)
        c.bind("<ButtonPress-1>",    self._lmb_down)
        c.bind("<B1-Motion>",        self._lmb_move)
        c.bind("<ButtonRelease-1>",  self._lmb_up)
        c.bind("<ButtonPress-2>",    self._mmb_down)
        c.bind("<B2-Motion>",        self._mmb_move)
        c.bind("<ButtonRelease-2>",  self._mmb_up)
        c.bind("<MouseWheel>",       self._wheel)   # Windows / macOS
        c.bind("<Button-4>",         self._wheel)   # Linux scroll up
        c.bind("<Button-5>",         self._wheel)   # Linux scroll down
        c.bind("<KeyPress>",         self._key)
        c.bind("<Configure>",        self._resized)
        c.bind("<KeyPress-space>",   lambda e: setattr(self, "_space_down", True))
        c.bind("<KeyRelease-space>", self._space_up)

    def _space_up(self, _e) -> None:
        self._space_down = False
        if not self._drag:
            self._panning   = False
            self._pan_start = None

    def _lmb_down(self, e) -> None:
        self.canvas.focus_set()
        cx, cy = float(e.x), float(e.y)
        if self._space_down:
            self._panning   = True
            self._pan_start = (cx, cy, self.pan_x, self.pan_y)
            return

        tx, ty = self.to_template(cx, cy)
        name, corner = self._hit_handle(tx, ty) or (self._hit_shape(tx, ty), None)
        self.select(name, corner)
        if name:
            self._drag = {
                "name": name, "corner": corner, "start": (tx, ty), "at": (cx, cy), "moved": False,
                "plane": self._plane(), "quads": self._quads(), "slots": copy.deepcopy(self.slots),
                "face": self.face and (self.face["w"], self.face["h"]),
            }

    def _lmb_move(self, e) -> None:
        cx, cy = float(e.x), float(e.y)
        if self._panning and self._pan_start:
            self._pan_to(cx, cy)
            return
        if not self._drag:
            return
        if not self._drag["moved"] and math.dist(self._drag["at"], (cx, cy)) < _CLICK:
            return   # a click on a corner must not move it
        self._drag["moved"] = True
        tx, ty = self.to_template(cx, cy)
        if self.find(self._drag["name"]):
            self._drag_object(tx, ty)
        else:
            self._drag_slot(tx, ty)
        self.redraw()
        self._on_change()

    def _drag_object(self, tx: float, ty: float) -> None:
        d    = self._drag
        obj  = self.find(d["name"])
        quad = copy.deepcopy(d["quads"][d["name"]])
        dx, dy = tx - d["start"][0], ty - d["start"][1]
        if d["corner"]:
            x, y = quad[d["corner"]]
            quad[d["corner"]] = [self._snap(x + dx), self._snap(y + dy)]
        else:
            dx, dy = self._snap(dx), self._snap(dy)
            quad   = {k: [x + dx, y + dy] for k, (x, y) in quad.items()}
        obj["quad"] = quad
        self._update_bbox(obj)
        self._follow(obj, d["quads"])
        face = self.face
        if face and not face.get("size"):
            # A new piece: its flat size is the size drawn, and the logo spaces follow it.
            fx, fy = face["w"] / max(1, d["face"][0]), face["h"] / max(1, d["face"][1])
            for name, s in d["slots"].items():
                self.slots[name] = s | {
                    "max_w": max(1, round(s["max_w"] * fx)), "max_h": max(1, round(s["max_h"] * fy)),
                    "center_y": round(s["center_y"] * fy)}
                if "center_x" in s:
                    self.slots[name]["center_x"] = round(s["center_x"] * fx)

    def _drag_slot(self, tx: float, ty: float) -> None:
        """A logo space keeps its centre when resized.  On a spine it moves only up and down."""
        d, plane = self._drag, self._drag["plane"]
        old, new = d["slots"][d["name"]], self.slots[d["name"]]
        try:
            x, y     = plane.to_flat(tx, ty)
            x0, y0   = plane.to_flat(*d["start"])
        except ValueError:
            return
        if d["corner"]:
            middle = old.get("center_x", plane.w / 2)
            new["max_w"] = round(min(max(_MIN_DIM, self._snap(2 * abs(x - middle))), plane.w))
            new["max_h"] = round(max(_MIN_DIM, self._snap(2 * abs(y - old["center_y"]))))
        else:
            new["center_y"] = round(min(max(0, old["center_y"] + self._snap(y - y0)), plane.h))
            if "center_x" in old:
                new["center_x"] = round(min(max(0, old["center_x"] + self._snap(x - x0)), plane.w))

    def _lmb_up(self, _e) -> None:
        self._drag = None
        if self._panning and not self._space_down:
            self._panning   = False
            self._pan_start = None

    def _pan_to(self, cx: float, cy: float) -> None:
        sx, sy, spx, spy = self._pan_start
        self.pan_x   = spx + (cx - sx)
        self.pan_y   = spy + (cy - sy)
        self._fitted = False
        self.redraw()

    def _mmb_down(self, e) -> None:
        self._panning   = True
        self._pan_start = (float(e.x), float(e.y), self.pan_x, self.pan_y)

    def _mmb_move(self, e) -> None:
        if self._panning and self._pan_start:
            self._pan_to(float(e.x), float(e.y))

    def _mmb_up(self, _e) -> None:
        self._panning   = False
        self._pan_start = None

    def _wheel(self, e) -> None:
        if e.num == 4 or (hasattr(e, "delta") and e.delta > 0):
            f = 1.1
        else:
            f = 1 / 1.1
        self.set_zoom(self.zoom * f, float(e.x), float(e.y))

    def _key(self, e) -> None:
        if not self.selected:
            return
        step = 10 if (e.state & 0x1) else 1
        dx = dy = 0
        if   e.keysym == "Left":                      dx = -step
        elif e.keysym == "Right":                     dx =  step
        elif e.keysym == "Up":                        dy = -step
        elif e.keysym == "Down":                      dy =  step
        elif e.keysym in ("Delete", "BackSpace"):
            self.remove_selected()
            return
        else:
            return
        if self.selected in SLOTS:
            slot = self.slots[self.selected]
            w, h = self.flat_size(self.face)
            slot["center_y"] = round(min(max(0, slot["center_y"] + dy), h))
            if "center_x" in slot:
                slot["center_x"] = round(min(max(0, slot["center_x"] + dx), w))
        elif self.corner:
            x, y = self.quad_of(self.current)[self.corner]
            self._set_corner(self.current, self.corner, [x + dx, y + dy])
        else:
            obj, before = self.current, self._quads()
            obj["quad"] = {k: [x + dx, y + dy] for k, (x, y) in self.quad_of(obj).items()}
            self._update_bbox(obj)
            self._follow(obj, before)
        self.redraw()
        self._on_change()

    # ── Profile I/O ──────────────────────────────────────────────────────────

    def import_profile(self, data: dict) -> None:
        """Load objects and template dimensions from a profile.json dict."""
        objects: list[dict] = []
        for qkey, skey, otype in (
            ("spine_quad", "spine", "spine"),
            ("cover_quad", "cover", "cover"),
        ):
            if data.get(qkey):
                q  = data[qkey]
                xs = [q[k][0] for k in ("tl", "tr", "br", "bl")]
                ys = [q[k][1] for k in ("tl", "tr", "br", "bl")]
                objects.append({
                    "type": otype,
                    "x": min(xs), "y": min(ys),
                    "w": max(xs) - min(xs), "h": max(ys) - min(ys),
                    "quad": {k: list(v) for k, v in q.items()},
                })
                # Flat size before the perspective, which the quad cannot tell.
                if size := data.get(skey):
                    objects[-1]["size"] = [size["width"], size["height"]]
            elif data.get(skey):
                s = data[skey]
                objects.append({
                    "type": otype, "x": 0, "y": 0,
                    "w": s["width"], "h": s["height"],
                })
        self.objects  = objects
        self.selected = self.corner = None
        self.slots    = {}
        spine = self.find("spine")
        self.has_spine = spine is not None
        if spine:
            given = data.get("spine_layout") or {}
            # Same values as core/registry.py for what the file leaves out.
            h = self.flat_size(spine)[1]
            for name, max_h, y in (("top", 120, .17), ("game", 320, .52), ("bottom", 80, .89)):
                s = given.get(name) or {}
                self.slots[name] = {
                    "max_w":    int(s.get("max_w", 80)), "max_h": int(s.get("max_h", max_h)),
                    "center_y": int(s.get("center_y", round(h * y))), "rotate": int(s.get("rotate", 0))}
        elif cover := self.find("cover"):
            self.slots = cover_slots(data, *self.flat_size(cover))
        ts = data.get("template_size", {})
        if ts:
            self.template_w = ts.get("width",  self.template_w)
            self.template_h = ts.get("height", self.template_h)
        self.redraw()
        self._on_select()

    def build_profile(self, name: str, extras: dict) -> dict:
        """Build a profile.json-compatible dict from current canvas state."""
        spine, cover = self.find("spine"), self.find("cover")
        if not cover:
            raise ValueError("The profile needs a cover")

        def sz(o: dict) -> dict:
            w, h = self.flat_size(o)
            return {"width": round(w), "height": round(h)}

        def rq(o: dict) -> dict:
            return {k: [round(x), round(y)] for k, (x, y) in self.quad_of(o).items()}

        out: dict = {
            "name":          name,
            "template_size": {"width": self.template_w, "height": self.template_h},
            "cover":         sz(cover),
            "cover_quad":    rq(cover),
            "cover_fit":     extras.get("cover_fit", "stretch"),
        }
        if spine:   # a cartridge has none
            out |= {
                "spine":             sz(spine),
                "spine_quad":        rq(spine),
                "spine_source":      extras.get("spine_source",      "left"),
                "spine_source_frac": extras.get("spine_source_frac", 0.20),
                "spine_layout": {name: dict(self.slots[name]) for name in SLOTS}
                                | {"logo_alpha": extras.get("logo_alpha", 0.85)},
            }
        else:
            middle = round(self.flat_size(cover)[0]) // 2
            for name, slot in self.slots.items():
                out[COVER_SLOTS[name]] = {k: v for k, v in slot.items() if (k, v) != ("center_x", middle)}
        if extras.get("cover_aspect"):
            out["cover_aspect"] = extras["cover_aspect"]
        if extras.get("real_height"):
            out["real_height"] = extras["real_height"]
        if extras.get("spine_color"):
            out["spine_color"] = extras["spine_color"]
        if extras.get("plastic_color"):
            out["plastic_color"] = extras["plastic_color"]
        if extras.get("spine_darken", 180) != 180:
            out["spine_darken"] = extras["spine_darken"]
        if extras.get("cover_shape") in ("rounded", "disc"):
            key = {"rounded": "radius", "disc": "hole"}[extras["cover_shape"]]
            out["cover_shape"] = {"kind": extras["cover_shape"], key: round(extras[f"cover_{key}"] / 100, 4)}
        if extras.get("description"):
            out["description"] = extras["description"]
        if extras.get("author") and extras["author"] != "box3d":
            out["author"] = extras["author"]
        return out


def _plane_of(obj: dict) -> Plane:
    quad = DesignerEngine.quad_of(obj)
    return Plane([quad[k] for k in CORNERS], *DesignerEngine.flat_size(obj))


def default_slots(w: float, h: float) -> dict[str, dict]:
    """Logo spaces for a new spine of that flat size."""
    return {name: {"max_w": max(1, round(w * .6)), "max_h": max(1, round(h * height)),
                   "center_y": round(h * y), "rotate": -90}
            for name, height, y in (("top", .3, .2), ("game", .34, .56), ("bottom", .14, .88))}


def cover_slots(data: dict, w: float, h: float) -> dict[str, dict]:
    """Logo spaces on the cover of a cartridge or a disc: the ones in *data*, else the default ones."""
    slots = {}
    for name, key in COVER_SLOTS.items():
        slot = asdict(default_cover_slot(name, round(w), round(h))) | {"center_x": round(w) // 2}
        slots[name] = slot | {k: int(v) for k, v in (data.get(key) or {}).items() if k in slot and v is not None}
    return slots
