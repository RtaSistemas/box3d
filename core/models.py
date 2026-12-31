"""
core/models.py — Domain models
================================
Pure dataclasses that describe every object in the system.
No rendering logic, no I/O.  These are the shared language between
the core engine, the rendering engine, and the profile registry.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, get_args


# ---------------------------------------------------------------------------
# Primitive geometry
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Quad:
    """
    Four corner points (clockwise: TL → TR → BR → BL) in template
    pixel coordinates.  Used for perspective warp targets.
    """
    tl: tuple[int, int]
    tr: tuple[int, int]
    br: tuple[int, int]
    bl: tuple[int, int]

    def as_list(self) -> list[tuple[int, int]]:
        return [self.tl, self.tr, self.br, self.bl]

    @property
    def is_convex(self) -> bool:
        """False when two corners changed places or one is pushed inward: no picture can lie on that shape."""
        p = self.as_list()
        turns = [(p[i - 1][0] - p[i - 2][0]) * (p[i][1] - p[i - 1][1]) - (p[i - 1][1] - p[i - 2][1]) * (p[i][0] - p[i - 1][0])
                 for i in range(4)]
        return min(turns) > 0 or max(turns) < 0


# ---------------------------------------------------------------------------
# Logo placement
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class LogoSlot:
    """
    A named slot on the spine strip, or on the flat cover, where a logo is composited.

    Coordinates are in the space of that flat picture (not template space).
    ``rotate`` is a counter-clockwise angle in degrees (negative = clockwise).
    Default 0 = no rotation.
    """
    max_w:    int    # maximum logo width  after rotation
    max_h:    int    # maximum logo height
    center_y: int    # vertical centre in the flat picture (px)
    rotate:   int = 0  # rotation angle in degrees (negative = clockwise)
    center_x: int | None = None   # horizontal centre, only on the cover; None = the middle


# ---------------------------------------------------------------------------
# Profile definition
# ---------------------------------------------------------------------------

# Logo on a label or a disc → its space in ``profile.json`` and in ``ProfileGeometry``.
MAX_DIM = 8192   # px, width or height: a larger picture can use all the memory

COVER_SLOTS = {"top": "cover_top", "game": "cover_logo", "bottom": "cover_bottom"}


def default_cover_slot(name: str, w: int, h: int) -> LogoSlot:
    """The space of a logo on a flat cover of that size, for a profile that does not tell."""
    width, height, y = {"top": (.4, .12, .1), "game": (.8, .5, .5), "bottom": (.4, .12, .9)}[name]
    return LogoSlot(max(1, round(w * width)), max(1, round(h * height)), round(h * y))


SpineSource = Literal["left", "right", "center"]
CoverFit    = Literal["stretch", "fit", "crop"]
OutFormat   = Literal["webp", "png"]
ShapeKind   = Literal["rounded", "disc"]

# Width and height of the finished picture, in percent; the first is the default.
OUTPUT_SIZES: tuple[int, ...] = (100, 75, 50, 25)


def _check_color(label: str, color: str | None) -> None:
    if color is not None and not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
        raise ValueError(f"{label}={color!r} is not a #rrggbb color")


@dataclass(frozen=True)
class CoverShape:
    """A cover that is not a plain rectangle.  The numbers are fractions, so they fit any size."""
    kind:   ShapeKind
    radius: float = 0.0   # rounded: radius of the corners ÷ width of the cover
    hole:   float = 0.0   # disc: diameter of the hole ÷ diameter of the disc

    def __post_init__(self) -> None:
        if self.kind not in get_args(ShapeKind):
            raise ValueError(f"cover_shape: {self.kind!r} is not one of {', '.join(get_args(ShapeKind))}")
        if self.kind == "rounded" and not 0 < self.radius <= .5:
            raise ValueError(f"cover_shape: radius={self.radius} is out of bounds (0, 0.5]")
        if not 0 <= self.hole < 1:
            raise ValueError(f"cover_shape: hole={self.hole} is out of bounds [0, 1)")


@dataclass(frozen=True)
class ProfileGeometry:
    """
    Full geometric description of one box profile.
    Loaded from profile.json and used by the rendering engine.
    """
    # Template canvas
    template_w: int
    template_h: int

    # Spine strip dimensions; 0 when the profile has no spine
    spine_w: int
    spine_h: int

    # Cover face dimensions (before warp)
    cover_w: int
    cover_h: int

    # Warp targets on the template canvas
    spine_quad: Quad | None   # None = only a cover face: a cartridge or a disc
    cover_quad: Quad

    # Sampling behaviour
    spine_source_frac: float       = 0.20
    spine_source:      SpineSource = "left"
    cover_fit:         CoverFit    = "stretch"

    # Real width / height of the printed cover.  The quad cannot tell: its
    # width is foreshortened by the perspective.  None = cover_w / cover_h.
    cover_aspect:      float | None = None

    # Height in mm of the real box, cartridge or disc.  A mix uses it to keep the proportions.
    real_height:       float | None = None

    # "#rrggbb": plain spine in this colour instead of the blurred cover.
    spine_color:       str | None = None

    # "#rrggbb": color of the plastic of a case or a cartridge.  The template is then a neutral gray.
    plastic_color:     str | None = None

    # Opacity of the black layer over the blurred cover on the spine (0–255).
    spine_darken:      int = 180

    # Space for the game logo on a label or a disc; the cover is then a blurred background.
    # On a label it is used only when the shape of the cover does not suit it.
    cover_logo:        LogoSlot | None = None

    # Spaces for the top and bottom logos on a label or a disc.  On a box they are on the spine.
    cover_top:         LogoSlot | None = None
    cover_bottom:      LogoSlot | None = None

    # Round corners or a disc.  None = cover_mask.png, or else the plain shape of the quad.
    cover_shape:       CoverShape | None = None

    def __post_init__(self):
        """Reject values that would exhaust the memory or fail on every cover."""
        for label, w, h in (("template", self.template_w, self.template_h),
                            ("spine",    self.spine_w,    self.spine_h),
                            ("cover",    self.cover_w,    self.cover_h)):
            if label == "spine" and self.spine_quad is None:
                continue
            if w < 1 or h < 1:
                raise ValueError(f"{label} size {w}x{h} must be positive")
        for label, value, valid in (("spine_source", self.spine_source, get_args(SpineSource)),
                                    ("cover_fit",    self.cover_fit,    get_args(CoverFit))):
            if value not in valid:
                raise ValueError(f"{label}={value!r} is not one of {', '.join(valid)}")
        if self.template_w > MAX_DIM or self.template_h > MAX_DIM:
            raise ValueError(
                f"Template resolution {self.template_w}x{self.template_h} "
                f"exceeds hard limit of {MAX_DIM}px."
            )
        if self.spine_w > MAX_DIM or self.spine_h > MAX_DIM:
            raise ValueError("Spine resolution exceeds hard limit.")
        if self.cover_w > MAX_DIM or self.cover_h > MAX_DIM:
            raise ValueError("Cover resolution exceeds hard limit.")
        for label, quad in (("spine", self.spine_quad), ("cover", self.cover_quad)):
            if quad is not None and not quad.is_convex:
                raise ValueError(f"two corners of the {label} are in the wrong place")
        if self.cover_aspect is not None and not 0.1 <= self.cover_aspect <= 10:
            raise ValueError(f"cover_aspect={self.cover_aspect} is out of bounds [0.1, 10]")
        if self.real_height is not None and not 5 <= self.real_height <= 2000:
            raise ValueError(f"real_height={self.real_height} is out of bounds [5, 2000] mm")
        for label, color in (("spine_color", self.spine_color), ("plastic_color", self.plastic_color)):
            _check_color(label, color)
        if self.cover_shape and self.cover_shape.kind == "disc" and self.spine_quad is not None:
            raise ValueError("cover_shape: a box cannot be a disc")
        if not 0 <= self.spine_darken <= 255:
            raise ValueError(f"spine_darken={self.spine_darken} is out of bounds [0, 255]")
        for key in COVER_SLOTS.values():
            if (slot := getattr(self, key)) is None:
                continue
            if not (1 <= slot.max_w <= MAX_DIM and 1 <= slot.max_h <= MAX_DIM):
                raise ValueError(f"{key}: max_w and max_h must be from 1 to {MAX_DIM}")
            for axis, value, size in (("center_x", slot.center_x, self.cover_w), ("center_y", slot.center_y, self.cover_h)):
                if value is not None and not 0 <= value <= size:
                    raise ValueError(f"{key}: {axis}={value} is outside the cover (0 to {size})")


@dataclass(frozen=True)
class SpineLayout:
    """Logo placement on the spine strip (spine-space coordinates)."""
    game:   LogoSlot
    top:    LogoSlot
    bottom: LogoSlot

    logo_alpha: float = 0.85


# Type of a profile → its folder in ``profiles/``.  Each profile has one type.
KIND_FOLDERS: dict[str, str] = {"box": "boxes", "cartridge": "cartridges", "disc": "discs"}


@dataclass(frozen=True)
class Profile:
    """
    Complete, self-contained profile.

    Loaded by the registry from a profile directory.  The ``root``
    attribute points to the directory so the engine can resolve
    ``template.png`` and ``assets/`` relative to it.
    """
    name:     str
    root:     Path
    geometry: ProfileGeometry
    layout:   SpineLayout
    kind:     str = "box"   # a key of KIND_FOLDERS

    @property
    def template_path(self) -> Path:
        return self.root / "template.png"

    @property
    def mask_path(self) -> Path:
        """Optional: white where the cover shows, black where it does not.  Not used with a ``cover_shape``."""
        return self.root / "cover_mask.png"

    @property
    def light_path(self) -> Path:
        """Optional: the reflections on the plastic.  They keep their color when the plastic changes."""
        return self.root / "light.png"


# ---------------------------------------------------------------------------
# Runtime options
# ---------------------------------------------------------------------------

# ImageMagick EWA filters for the perspective warp; the first is the default.
WarpKernel = Literal["robidoux", "catrom"]
WARP_KERNELS: tuple[str, ...] = get_args(WarpKernel)

# picture: the real art of the game, or "logo" when there is none.  logo: the blurred cover with the logo or the title.
# cover: the cover itself; a box has it on its front already, so its spine is as with "logo".
ArtMode = Literal["picture", "logo", "cover"]
ART_MODES: tuple[str, ...] = get_args(ArtMode)

MissingLogo = Literal["title", "fallback", "nothing"]
MISSING_LOGO: tuple[str, ...] = get_args(MissingLogo)


def _check_size(percent: int) -> None:
    if percent not in OUTPUT_SIZES:
        raise ValueError(f"output_size={percent!r} is not valid. Valid values: {list(OUTPUT_SIZES)}")


@dataclass
class RenderOptions:
    """
    Rendering parameters supplied by the caller (CLI, API, …).
    Separated from the profile so that geometry stays immutable.
    """
    blur_radius:      int        = 20
    darken_alpha:     int | None = None      # overrides profile default (spine_darken)
    rgb_matrix:       str | None = None      # only for a profile without plastic_color
    plastic_color:    str | None = None      # overrides profile default
    template_opacity: float      = 1.0       # 0.0 = no lighting, 1.0 = full (default)
    cover_fit:        CoverFit | None   = None   # overrides profile default
    spine_source:     SpineSource | None = None  # overrides profile default
    warp_kernel:      WarpKernel = "robidoux"    # one of WARP_KERNELS
    no_rotate:        bool = False               # force rotate=0 on all slots
    no_spine:         bool = False               # skip spine strip entirely
    shadow:           bool = False               # soft shadow under the box
    reflection:       bool = False               # mirrored, fading reflection on the ground
    art:              ArtMode = "picture"        # what is on the spine, on the label or on the disc
    missing_logo:     MissingLogo | None = None  # for a game without a marquee; None = the fallback logo, or a title on labels
    title_font:       Path | None = None         # None = the bundled font
    title_names:      Path | None = None         # gamelist.xml or MAME DAT; None = file names

    output_format:  OutFormat = "webp"
    output_size:    int       = 100              # one of OUTPUT_SIZES; the pieces of a mix do not use it
    skip_existing:  bool      = False
    workers:        int       = 4
    dry_run:        bool      = False

    def __post_init__(self) -> None:
        _check_color("plastic_color", self.plastic_color)
        _check_size(self.output_size)
        if not (0.0 <= self.template_opacity <= 1.0):
            raise ValueError(
                f"template_opacity={self.template_opacity!r} is out of bounds [0.0, 1.0]"
            )
        if self.warp_kernel not in WARP_KERNELS:
            raise ValueError(
                f"warp_kernel={self.warp_kernel!r} is not valid. "
                f"Valid values: {list(WARP_KERNELS)}"
            )
        if self.art not in ART_MODES:
            raise ValueError(f"art={self.art!r} is not valid. Valid values: {list(ART_MODES)}")
        if self.missing_logo not in (None, *MISSING_LOGO):
            raise ValueError(f"missing_logo={self.missing_logo!r} is not valid. Valid values: {list(MISSING_LOGO)}")


@dataclass
class MixOptions:
    """Parameters of a mix.  Its box, cartridge or disc has ``RenderOptions`` of its own."""
    shadow:         bool      = True    # soft shadow behind each piece
    frame:          bool      = True    # light frame around the screenshot

    output_format:  OutFormat = "webp"
    output_size:    int       = 100     # one of OUTPUT_SIZES
    skip_existing:  bool      = False
    workers:        int       = 4
    dry_run:        bool      = False

    def __post_init__(self) -> None:
        _check_size(self.output_size)


@dataclass
class GamepadOptions:
    """Parameters of a picture of the controls."""
    system:         str       = ""      # the lines of the setups to use, and the text in the corner
    title_names:    Path | None = None  # full names for the titles of games without a marquee
    title_font:     Path | None = None  # for all texts, in place of the font of the program

    output_format:  OutFormat = "webp"
    output_size:    int       = 100     # one of OUTPUT_SIZES
    skip_existing:  bool      = False
    workers:        int       = 4
    dry_run:        bool      = False

    def __post_init__(self) -> None:
        _check_size(self.output_size)


# ---------------------------------------------------------------------------
# Gamepads
# ---------------------------------------------------------------------------

GAMEPAD_FOLDER = "gamepads"      # beside the folders of the profiles
GAMEPAD_CANVAS = (1920, 1080)    # the lines of a gamepad are in pixels of this picture

# The buttons by their position, so that a setup is good for every gamepad.
BUTTONS: tuple[str, ...] = (
    "dpad", "left_stick", "l3", "right_stick", "r3",
    "button_bottom", "button_right", "button_left", "button_top",
    "l1", "r1", "l2", "r2", "l4", "r4", "select", "start",
)
SYMBOLS: tuple[str, ...] = ("triangle", "circle", "cross", "square")   # labels that are drawn


@dataclass(frozen=True)
class GamepadButton:
    """One button of a gamepad and the line from it to its text."""
    label: str                           # as on the gamepad; "" for the d-pad and the sticks
    line:  tuple[tuple[int, int], ...]   # from the button to the height of the text
    color: str | None = None             # "#rrggbb" of a round button

    def __post_init__(self) -> None:
        w, h = GAMEPAD_CANVAS
        if not self.line or not all(0 <= x <= w and 0 <= y <= h for x, y in self.line):
            raise ValueError(f"line must have points inside {w} × {h}, got {list(self.line)}")
        if self.color is not None and not re.fullmatch(r"#[0-9a-fA-F]{6}", self.color):
            raise ValueError(f"color={self.color!r} is not a color. Example: #c02020")


@dataclass(frozen=True)
class Gamepad:
    """
    A drawing of a controller: ``base.png`` with all buttons off, and one picture
    for each button, with its name, that shows it on.
    """
    name:     str
    title:    str
    root:     Path
    position: tuple[int, int]            # of the drawing in the picture
    buttons:  dict[str, GamepadButton]   # some or all of BUTTONS, in that order

    def picture(self, button: str = "base") -> Path:
        return self.root / f"{button}.png"


@dataclass
class CoverResult:
    """Outcome record for a single cover processed by the pipeline."""
    stem:    str
    status:  Literal["ok", "skip", "error", "dry"]
    elapsed: float
    error:   str = ""


@dataclass
class RenderSummary:
    """
    Structured result returned by ``RenderPipeline.run()``.

    Replaces the old ``dict[str, int]`` so that callers (CLI,
    desktop GUI) can consume structured data instead of parsing log strings.
    """
    total:           int
    succeeded:       int
    skipped:         int
    failed:          int
    dry:             int
    elapsed_time:    float
    errors:          list[str]   # "<stem>: <message>" per failed cover
    breaker_tripped: bool = False


# ---------------------------------------------------------------------------
# Archive of a subfolder
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class ArchiveFile:
    path:   Path
    name:   str    # in the archive, for example "inputs/covers/snes/Contra.png"
    size:   int
    linked: bool   # behind a link: it belongs to a different program and is never deleted


@dataclass(frozen=True)
class ArchivePlan:
    """The files of one subfolder, before they go in an archive."""
    subfolder: str
    folder:    Path                      # where the archive goes
    files:     tuple[ArchiveFile, ...]
    empty:     tuple[Path, ...]          # folders that have no files afterwards

    def group(self, top: str) -> tuple[list[str], int, int]:
        """What is in *top*, ``"inputs"`` or ``"output"``: the names of the folders, the number of files, the bytes."""
        files = [file for file in self.files if file.name.startswith(f"{top}/")]
        return list(dict.fromkeys(file.name.split("/")[1] for file in files)), len(files), sum(f.size for f in files)

    @property
    def size(self) -> int:
        return sum(file.size for file in self.files)

    @property
    def kept(self) -> list[str]:
        """The folders with files that are not deleted."""
        return list(dict.fromkeys(file.path.parent.as_posix() for file in self.files if file.linked))

    def outside(self, home: Path) -> list[str]:
        """The folders that lose files and are not in *home*, the data folder of box3d: other programs can use them."""
        lost = [folder.absolute() for folder in self.empty if folder.parent not in self.empty
                and any(file.path.is_relative_to(folder) for file in self.files if not file.linked)]
        return [folder.as_posix() for folder in lost if not folder.resolve().is_relative_to(home.resolve())]


@dataclass(frozen=True)
class ArchiveReport:
    path:     Path
    size:     int
    deleted:  int
    problems: list[str]   # files that could not be deleted


# ---------------------------------------------------------------------------
# Preparation of the images of the user
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Crop:
    """What to cut off each side of an image, in percent of its width or height."""
    left:   float = 0
    top:    float = 0
    right:  float = 0
    bottom: float = 0

    def __post_init__(self) -> None:
        if not all(0 <= side <= 90 for side in (self.left, self.top, self.right, self.bottom)):
            raise ValueError("Each side of the crop must be a number from 0 to 90 %.")
        if self.left + self.right > 90 or self.top + self.bottom > 90:
            raise ValueError("The crop must keep 10 % of the image or more.")

    def __bool__(self) -> bool:
        return any((self.left, self.top, self.right, self.bottom))

    def box(self, width: int, height: int) -> tuple[int, int, int, int]:
        """The part that stays of an image of this size: left, top, right and bottom, in pixels."""
        x0, y0 = round(width * self.left / 100), round(height * self.top / 100)
        return (x0, y0, max(x0 + 1, width - round(width * self.right / 100)),
                max(y0 + 1, height - round(height * self.bottom / 100)))


@dataclass(frozen=True)
class PrepareOptions:
    convert: bool = True      # to WebP
    crop:    Crop = Crop()


@dataclass(frozen=True)
class PreparePlan:
    """The images of one folder, before they change."""
    folder: Path
    files:  dict[Path, int]      # that can change → size in bytes
    linked: tuple[Path, ...]     # behind a link: they belong to a different program and never change
    twins:  tuple[Path, ...]     # two files with one name, for example a.png and a.webp: they stay too

    @property
    def size(self) -> int:
        return sum(self.files.values())

    def chosen(self, options: PrepareOptions) -> list[Path]:
        """The files that *options* change."""
        return [path for path in self.files if options.crop or options.convert and path.suffix.lower() != ".webp"]


@dataclass(frozen=True)
class PrepareReport:
    changed:  int
    kept:     int         # WebP does not make them smaller
    before:   int         # bytes of the changed files
    after:    int
    problems: list[str]   # files that stay as they were, and why
    stopped:  bool
