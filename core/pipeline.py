"""
core/pipeline.py — Rendering pipeline
=======================================
``RenderPipeline`` makes a box, a cartridge or a disc from each cover.
``MixPipeline`` puts all the pieces of a game in one picture.

This module is the **sole I/O boundary** for disk reads.  All image
assets (covers, logos, marquees, templates) are opened here with
OOM Hardening applied, then passed as in-memory ImageMagick (Wand)
images to the rendering engine.

Circuit Breaker: if consecutive errors exceed 10 or total errors
exceed 20% of the batch, the pipeline aborts with a critical log.
"""

from __future__ import annotations

import json
import logging
import os
import time
from collections import Counter
from collections.abc import Callable, Iterable, Iterator
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import contextmanager
from dataclasses import replace
from datetime import datetime
from functools import cached_property, lru_cache
from pathlib import Path
from threading import Event, Lock
from typing import IO, TYPE_CHECKING, TypeVar
from zipfile import ZIP_DEFLATED, ZipFile

from wand.exceptions import WandException
from wand.image import Image
from wand.resource import limits

from core.models import (
    ArchiveFile, ArchivePlan, ArchiveReport, ArtMode, CoverResult, Gamepad, GamepadOptions, MixOptions, PrepareOptions,
    PreparePlan, PrepareReport, Profile, RenderOptions, RenderSummary,
)
from core.registry import parse_profile
from core.setups import HOTKEYS_FILE, Hotkey, Setups, hotkeys_text, parse_hotkeys
from core.titles import read_names, title_from_stem
from core.triage import CoverStats, TriageReport, build_report

if TYPE_CHECKING:
    from engine.gamepad import Mark

_T = TypeVar("_T")

log = logging.getLogger("box3d.pipeline")

VALID_EXT: tuple[str, ...] = (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tiff")

# Circuit Breaker thresholds
_CB_MAX_CONSECUTIVE = 10
_CB_PCT_THRESHOLD   = 0.20


# ---------------------------------------------------------------------------
# OOM-safe asset loader
# ---------------------------------------------------------------------------

_MAX_DIM = 8192   # hard limit for each side of a decoded image

# Accepted formats, detected from content.  The decoder is always named
# explicitly: left to itself ImageMagick would also run its script, document
# and URL readers (MVG, MSL, SVG, PS, …) on a file merely *named* ``.png``.
_SIGNATURES: tuple[tuple[bytes, str], ...] = (
    (b"\x89PNG\r\n\x1a\n", "png"),
    (b"\xff\xd8\xff",        "jpeg"),
    (b"BM",                   "bmp"),
    (b"II*\x00",              "tiff"),
    (b"MM\x00*",              "tiff"),
)


def _detect_format(data: bytes) -> str:
    """Return the ImageMagick format name for *data*, or raise ValueError."""
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    for magic, fmt in _SIGNATURES:
        if data.startswith(magic):
            return fmt
    raise ValueError("not a supported image (PNG, JPEG, WebP, BMP or TIFF)")


def _safe_open(path: Path) -> Image:
    """Load an image from disk: see ``_decode``."""
    return _decode(path.read_bytes(), path.name)


def _open_part(path: Path) -> Image:
    """Load a picture of the profile.  All covers need it, so the error tells which file it is."""
    try:
        return _safe_open(path)
    except Exception as exc:
        raise ValueError(f"{path} cannot be read: {exc}") from exc


def _decode(data: bytes, name: str) -> Image:
    """
    Decode the contents of an image file as sRGB + alpha, applying OOM Hardening.

    Raises ``ValueError`` for everything that is not a good image: the errors of
    ImageMagick have many types, and some are neither ``ValueError`` nor ``OSError``.
    """
    fmt = _detect_format(data)
    try:
        return _read(data, name, fmt)
    except WandException as exc:
        raise ValueError(f"damaged or too large image ({exc})") from exc


def _read(data: bytes, name: str, fmt: str) -> Image:
    """
    Dimensions are read from the header first.  Oversized JPEGs are then
    decoded at reduced scale; other formats are downscaled right after decode.
    """

    # ImageMagick 6 decodes a truncated JPEG without any error, so require an
    # end-of-image marker after the last start-of-scan marker.
    if fmt == "jpeg" and data.rfind(b"\xff\xd9") < data.rfind(b"\xff\xda"):
        raise ValueError("truncated JPEG file")

    with Image.ping(blob=data, format=fmt) as header:
        width, height = header.size
    oversized = max(width, height) > _MAX_DIM

    img = Image()
    if oversized:
        log.warning("OOM Hardening: downscaling %s (%dx%d → ≤%dpx)",
                    name, width, height, _MAX_DIM)
        img.options["jpeg:size"] = f"{_MAX_DIM}x{_MAX_DIM}"
    img.read(blob=data, format=fmt)

    if len(img.sequence) > 1:   # animation / multi-page: keep the first frame
        first = Image(image=img.sequence[0])
        img.close()
        img = first
    if oversized:
        img.transform(resize=f"{_MAX_DIM}x{_MAX_DIM}>")

    img.auto_orient()   # photos: apply the rotation that the camera only wrote down
    img.reset_coords()
    img.transform_colorspace("srgb")
    img.alpha_channel = "set"
    img.strip()
    return img


def template_problem(profile: Profile) -> str | None:
    """Why one of the template pictures does not fit the profile, or ``None`` when it does."""
    geom = profile.geometry
    for path in (profile.template_path, profile.mask_path, profile.light_path):
        if path != profile.template_path and not path.exists() or path == profile.mask_path and geom.cover_shape:
            continue
        try:
            with _share_cpu(), _safe_open(path) as img:
                size = img.size
        except Exception as exc:
            return f"{path.name} cannot be read: {exc}"
        if size != (geom.template_w, geom.template_h):
            return (f"{path.name} is {size[0]}x{size[1]}, but template_size says "
                    f"{geom.template_w}x{geom.template_h}")
    return None


def load_template(profile: Profile, color: str | None = None, data: bytes | None = None) -> Image:
    """
    The template, with the plastic in *color* or in the color of the profile.

    *data* is an image file already in memory, for a template not saved yet.
    """
    from engine.blending import paint_plastic

    body  = _decode(data, "template") if data else _open_part(profile.template_path)
    color = color or profile.geometry.plastic_color
    if color is None:
        return body
    with body:
        if not profile.light_path.exists():
            return paint_plastic(body, color)
        with _open_part(profile.light_path) as light:
            if light.size == body.size:
                return paint_plastic(body, color, light)
        # They are for the template that was here before, and would be in the wrong place.
        log.warning("%s is not used: it does not have the size of the template", profile.light_path)
        return paint_plastic(body, color)


def _load_mask(profile: Profile, data: bytes | None = None, saved: bool = True) -> Image | None:
    """
    The mask of the cover, when the profile has a shape or a picture of it.

    *data* is an image file already in memory.  Not *saved*: the one on the disk does not count.
    """
    from engine.blending import grey_to_alpha
    from engine.shape import shape_mask

    if profile.geometry.cover_shape:
        return shape_mask(profile.geometry)
    if data is None and not (saved and profile.mask_path.exists()):
        return None
    with _decode(data, "mask") if data else _open_part(profile.mask_path) as img:
        return grey_to_alpha(img)


def _encode(img: Image, output_format: str) -> bytes:
    """Encode an image as WebP or 8-bit PNG, or in another format of ``_SIGNATURES``."""
    img.depth = 8
    if output_format == "webp":
        img.compression_quality = 95
        img.options["webp:method"] = "4"
        return img.make_blob("webp")
    if output_format != "png":   # only a file of the user that stays in its format
        img.compression_quality = 95
        return img.make_blob(output_format)
    img.options["png:exclude-chunks"] = "date,time"
    return img.make_blob("png32")


def _index_assets(directory: Path) -> dict[str, Path]:
    """Map the lower-case path in *directory*, without the extension, of every image to its (first) file."""
    index: dict[str, Path] = {}
    for f in _find_covers(directory):
        index.setdefault(_asset_key(f.relative_to(directory)), f)
    return index


def _asset_key(rel: Path) -> str:
    return rel.with_suffix("").as_posix().lower()


def _asset_of(index: dict[str, Path], cover: Path) -> Path | None:
    """The file for *cover*, a path in the covers folder: from the same subfolder, or else from the main folder."""
    return index.get(_asset_key(cover)) or index.get(cover.stem.lower())


def scan_covers(covers_dir: Path, *folders: Path | None, subfolder: str = "") -> tuple[dict[Path, Path | None], ...]:
    """
    For each of *folders*: every cover, relative to *covers_dir*, with its file there or ``None``.

    With *subfolder*, only the covers in that subfolder.
    """
    covers = [cover.relative_to(covers_dir) for cover in _find_covers(covers_dir, subfolder)]
    found  = []
    for folder in folders:
        index = _index_assets(folder) if folder else {}
        found.append({cover: _asset_of(index, cover) for cover in covers})
    return tuple(found)


def profile_logo(profile: Profile, slot: str) -> Path | None:
    """The logo saved in the profile for *slot*: ``top``, ``bottom`` or ``game`` (fallback)."""
    return _index_assets(profile.root / "assets").get(f"logo_{slot}")


def save_profile_logo(profile: Profile, slot: str, source: Path | None) -> None:
    """
    Save the image *source* as the logo of *slot*, or remove the logo when it is ``None``.

    Raises when *source* cannot be used; the logo in place then stays.
    """
    assets = profile.root / "assets"
    target = assets / f"logo_{slot}.png"
    if source is not None:
        with _share_cpu(), _safe_open(source) as img:
            data = _encode(img, "png")
        assets.mkdir(exist_ok=True)
        write_atomic(target, data, f".{target.name}.tmp")
    for old in list(assets.glob("*")):
        if old.stem.lower() == f"logo_{slot}" and old.suffix.lower() in VALID_EXT \
                and (source is None or old != target):
            old.unlink()


def save_profile(directory: Path, data: dict, template: bytes | None, mask: bytes | None) -> None:
    """
    Write ``profile.json`` and, when given, ``template.png`` to *directory*.

    *mask* is the picture with the shape of the cover.  ``None``: the profile has none, and an old one is removed.

    Raises ``ProfileError``, before writing anything, when *data* is not a usable profile.
    """
    parse_profile(data, directory)
    directory.mkdir(parents=True, exist_ok=True)
    if template is not None:
        write_atomic(directory / "template.png", template, ".template.png.tmp")
    write_atomic(directory / "profile.json", json.dumps(data, indent=2, ensure_ascii=False).encode("utf-8"),
                 ".profile.json.tmp")
    if mask is not None:
        write_atomic(directory / "cover_mask.png", mask, ".cover_mask.png.tmp")
    else:
        (directory / "cover_mask.png").unlink(missing_ok=True)


def smooth_template(template: bytes) -> bytes:
    """The image file *template* with softer edges in its alpha channel, as PNG."""
    from engine.blending import smooth_alpha

    with _share_cpu():
        return _encode(smooth_alpha(_decode(template, "template")), "png")


def cut_template(template: bytes, profile: Profile, mask: bytes | None = None) -> bytes:
    """The image file *template* with holes where the cover and the spine of *profile* show, as PNG."""
    from engine.shape import cut_faces

    with _share_cpu():
        return _encode(cut_faces(_decode(template, "template"), profile.geometry,
                                 _load_mask(profile, mask, saved=False)), "png")


def _is_font(path: Path) -> bool:
    if not path.is_file():
        return False
    with path.open("rb") as f:
        return f.read(4) in (b"\x00\x01\x00\x00", b"true", b"OTTO", b"ttcf")


@lru_cache(maxsize=1)
def _read_names(path: Path, _modified: int) -> dict[str, str]:
    """Keep the last list: the preview needs it again and again, and a MAME DAT is large."""
    with path.open("rb") as f:
        return read_names(f)


def _find_covers(directory: Path, subfolder: str = "") -> list[Path]:
    """All files under *directory*, or only in its *subfolder*, with an image extension, sorted."""
    return sorted(f for _, _, files in _walk(directory / subfolder) for f in files if f.suffix.lower() in VALID_EXT)


def subfolders(covers: Iterable[Path]) -> list[str]:
    """The first folder of each of the *covers*, which are relative to the covers folder: one for each system."""
    return sorted({cover.parts[0] for cover in covers if len(cover.parts) > 1}, key=str.lower)


def find_subfolder(covers_dir: Path, name: str) -> str:
    """The subfolder with covers called *name*, as it is on the disk.  Raises ``ValueError`` when there is none."""
    names = subfolders(cover.relative_to(covers_dir) for cover in _find_covers(covers_dir))
    found = [n for n in names if n == name] or [n for n in names if n.lower() == name.lower()]
    if not found:
        raise ValueError(f"No subfolder '{name}' with covers in {covers_dir}.  "
                         f"Available: {', '.join(names) or 'none'}")
    return found[0]


def _walk(directory: Path) -> Iterator[tuple[Path, Path, list[Path]]]:
    """
    Each folder in *directory*, itself included: its path, its real path and its files.

    Follows links, which ``Path.rglob`` does not: a subfolder can be a link to the
    collection of a system.  A link to a folder above it is not followed.
    """
    waiting: list[tuple[Path, tuple[Path, ...]]] = [(directory, ())]
    while waiting:
        folder, above = waiting.pop()
        real = folder.resolve()
        if real in above:
            continue
        files = []
        try:
            for entry in os.scandir(folder):
                path = folder / entry.name
                # A link can be broken or point to itself: os.path then says False, and DirEntry can raise.
                if os.path.isdir(path) if entry.is_symlink() else entry.is_dir():
                    waiting.append((path, (*above, real)))
                elif os.path.isfile(path) if entry.is_symlink() else entry.is_file():
                    files.append(path)
        except OSError as exc:
            if folder != directory:
                log.warning("Cannot read the folder %s: %s", folder, exc)
        yield folder, real, files


def _is_current(output: Path, sources: list[Path | None]) -> bool:
    """True when *output* exists and none of the *sources* was changed after it."""
    try:
        made = output.stat().st_mtime_ns
        return all(made >= path.stat().st_mtime_ns for path in sources if path is not None)
    except OSError:
        return False


def _stem(cover: Path, covers_dir: Path) -> str:
    """Name of a cover in the results: its path in *covers_dir* without the extension."""
    return str(cover.relative_to(covers_dir).with_suffix(""))


def render_thumbnail(
    profile: Profile, cover: Path, size: int,
    template: bytes | None = None, logos: dict[str, Path] | None = None, mask: bytes | None = None,
) -> tuple[tuple[int, int], bytes]:
    """
    The box of *profile* with *cover*, at most *size* pixels: ``(size, RGBA pixels)``.

    *template* and *mask* are image files already in memory, for a profile not saved yet.
    *logos* maps ``top``, ``game`` and ``bottom`` to image files.
    """
    from engine.compositor import compose_cover

    with _share_cpu():
        box = compose_cover(
            _safe_open(cover), profile, RenderOptions(),
            template_img=load_template(profile, data=template),
            mask_img=_load_mask(profile, mask, saved=template is None),
            **{f"{slot}_logo": _safe_open(path) for slot, path in (logos or {}).items()})
        box.transform(resize=f"{size}x{size}>")
        box.depth = 8
        return box.size, box.make_blob("rgba")


def _pick_cover(directory: Path, name: str, subfolder: str = "") -> Path:
    """The cover called *name* (or containing it); the first one when *name* is empty."""
    covers = _find_covers(directory, subfolder)
    if not covers:
        raise ValueError(f"No cover images found in {directory / subfolder}")
    wanted = name.strip().lower()
    for cover in covers:
        if wanted == cover.relative_to(directory).as_posix().lower():
            return cover
    for cover in covers:
        if wanted in (cover.stem.lower(), cover.name.lower()):
            return cover
    for cover in covers:
        if wanted in cover.relative_to(directory).as_posix().lower():
            return cover
    raise ValueError(f"No cover matches '{name.strip()}' in {directory / subfolder}")


def read_setups(path: Path) -> Setups:
    """The setups in the file *path*; none when there is no file yet.  Raises ``ValueError`` for a bad file."""
    return _read_table(path, Setups)


def read_hotkeys(setups: Path) -> list[Hotkey]:
    """The hotkeys in the file beside the file *setups*; none when there is no file.  Raises ``ValueError``."""
    return _read_table(setups.with_name(HOTKEYS_FILE), parse_hotkeys)


def save_hotkeys(setups: Path, hotkeys: list[Hotkey]) -> None:
    """Write the file with the hotkeys beside the file *setups*."""
    _write_table(setups.with_name(HOTKEYS_FILE), hotkeys_text(hotkeys))


def _read_table(path: Path, parse: Callable[[str], _T]) -> _T:
    try:
        data = path.read_bytes()
    except FileNotFoundError:
        data = b""
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:   # Excel saves "CSV" in the code page of Windows
        text = data.decode("cp1252", errors="replace")
    try:
        return parse(text)
    except ValueError as exc:
        raise ValueError(f"{path}: {exc}") from exc


def _write_table(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    # Excel knows by the first bytes (BOM) that the text is UTF-8.
    write_atomic(path, text.encode("utf-8-sig"), f"{path.name}.tmp")


def save_setup(path: Path, system: str, game: str, actions: dict[str, str]) -> Setups:
    """
    Write the actions of one game, or with an empty *game* of the system.  Returns all setups.

    The file is read again first: it can be open in a spreadsheet program too.
    """
    setups = read_setups(path)
    setups.put(system, game, actions)
    _write_table(path, setups.text())
    return setups


def copy_setups(old: Path, new: Path, changes: dict[tuple[str, str], dict[str, str]], hotkeys: list[Hotkey]) -> bool:
    """
    Write the setups of the file *old*, with *changes* ((system, game) → actions), to the file *new*.

    The hotkeys go with them.  Returns ``False`` when the folder of *new* has different ones: those stay.
    """
    if new.name.casefold() == HOTKEYS_FILE:
        raise ValueError(f"{HOTKEYS_FILE} is the name of the file with the hotkeys")
    setups = read_setups(old)
    for key, actions in changes.items():
        setups.put(*key, actions)
    there = read_hotkeys(new)
    _write_table(new, setups.text())
    if hotkeys and not there:
        save_hotkeys(new, hotkeys)
    return not there or there == hotkeys


def write_atomic(path: Path, data: bytes, tmp_name: str) -> None:
    """Write through a temporary file, so that a crash never leaves a partial image."""
    tmp_path = path.with_name(tmp_name)
    try:
        tmp_path.write_bytes(data)
        tmp_path.replace(path)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise


# ---------------------------------------------------------------------------
# Archive of a subfolder
# ---------------------------------------------------------------------------

def _same_path(a: Path, b: Path) -> bool:
    return os.path.normcase(a) == os.path.normcase(b)


def _is_link(folder: Path) -> bool:
    """True when *folder* itself is a link, or a junction of Windows.  A link above it does not count."""
    folder = folder.absolute()
    return not _same_path(folder.resolve(), folder.parent.resolve() / folder.name)


def plan_archive(subfolder: str, inputs: dict[str, Path], outputs: dict[str, Path], archives: Path) -> ArchivePlan:
    """
    Find all files of *subfolder*, for ``make_archive``.  Nothing is written.

    *inputs* and *outputs* map the name of a folder in the archive to the folder on the
    disk; ``inputs["covers"]`` tells which subfolders there are.  Raises ``ValueError``
    when the subfolder cannot be deleted without a risk for other files.
    """
    covers    = inputs["covers"]
    subfolder = find_subfolder(covers, subfolder)
    folders   = {f"inputs/{name}": path for name, path in inputs.items()} | {
                 f"output/{name}": path for name, path in outputs.items()}
    used      = [path.resolve() for path in (*folders.values(), archives)]
    files:   list[ArchiveFile] = []
    empty:   list[Path]        = []   # folders to remove afterwards, each one before those in it
    planned: set[Path]         = set()

    for group, parent in folders.items():
        try:
            # The files of a cover are found without regard to upper and lower case: see _asset_key.
            names = sorted(entry.name for entry in os.scandir(parent)
                           if entry.name.lower() == subfolder.lower() and os.path.isdir(parent / entry.name))
        except FileNotFoundError:
            continue
        if parent == covers and len(names) > 1:
            raise ValueError(f"The covers folder has {' and '.join(names)}. Their files cannot be told apart: "
                             "rename one of the folders.")
        for top in names:
            if (real := (parent / top).resolve()) in planned:
                continue   # two folders of the user are the same one
            planned.add(real)
            if any(path.is_relative_to(real) for path in used):
                raise ValueError(f"box3d uses a folder inside {parent / top}. Choose a different folder in the paths.")
            seen = {parent: (parent.resolve(), _is_link(parent))}   # folder → its real path, behind a link
            for folder, real, found in _walk(parent / top):
                above, linked = seen[folder.parent]
                linked = linked or not _same_path(real, above / folder.name)
                seen[folder] = real, linked
                if not linked:
                    empty.append(folder)
                files += [ArchiveFile(path, f"{group}/{path.relative_to(parent).as_posix()}", path.stat().st_size,
                                      linked or path.is_symlink()) for path in sorted(found)]
    return ArchivePlan(subfolder, archives, tuple(files), tuple(empty))


def make_archive(
    plan:        ArchivePlan,
    on_progress: Callable[[int, int], None] | None = None,
    stop_event:  Event | None = None,
) -> ArchiveReport | None:
    """
    Put the files of *plan* in one ZIP file and compare it with them; only then delete them.

    A file behind a link is copied and stays.  Files that came after the plan stay too.
    When something fails, this raises and deletes nothing.  ``None``: stopped by *stop_event*.
    """
    total = 2 * len(plan.files)
    done  = 0

    def step() -> bool:
        """After each file: tell the progress.  False: stop."""
        nonlocal done
        done += 1
        if on_progress is not None:
            on_progress(done, total)
        return stop_event is None or not stop_event.is_set()

    plan.folder.mkdir(parents=True, exist_ok=True)
    now   = datetime.now()
    names = (plan.subfolder, f"{plan.subfolder}-{now:%Y-%m-%d}", f"{plan.subfolder}-{now:%Y-%m-%d-%H%M%S}")
    path  = next((p for name in names if not (p := plan.folder / f"{name}.zip").exists()), None)
    if path is None:
        raise ValueError(f"There is already an archive with this name in {plan.folder}")
    # A collection does not fit in the memory: the file grows on the disk under a temporary name.
    tmp   = path.with_name(f".{path.name}.tmp")
    try:
        with tmp.open("wb") as out:
            # The pictures are already compressed: more work makes the file no smaller.
            with ZipFile(out, "w", ZIP_DEFLATED, compresslevel=1, strict_timestamps=False) as archive:
                for file in plan.files:
                    archive.write(file.path, file.name)
                    if not step():
                        return None
            out.flush()
            os.fsync(out.fileno())
        with ZipFile(tmp) as archive:
            for file in plan.files:
                with archive.open(file.name) as copy, file.path.open("rb") as original:
                    if not _same_contents(copy, original):
                        raise ValueError(f"The copy is not the same as the file: {file.path}")
                if not step():
                    return None
        size = tmp.stat().st_size
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)

    deleted, problems = 0, []
    for file in reversed(plan.files):   # the covers last: while they are there, the subfolder can be chosen
        if not file.linked:
            try:
                file.path.unlink()
                deleted += 1
            except OSError as exc:
                problems.append(f"{file.path}: {exc.strerror or exc}")
    for folder in reversed(plan.empty):
        try:
            folder.rmdir()
        except OSError:
            pass   # it has a link, a new file or one that was not deleted
    return ArchiveReport(path, size, deleted, problems)


def _same_contents(a: IO[bytes], b: IO[bytes]) -> bool:
    while True:
        block = a.read(1 << 20)
        if block != b.read(1 << 20):
            return False
        if not block:
            return True


# ---------------------------------------------------------------------------
# Preparation of the images of the user
# ---------------------------------------------------------------------------

def plan_prepare(folder: Path, subfolder: str = "") -> PreparePlan:
    """
    Find the images of *folder*, or only of its *subfolder*, for ``prepare_images``.  Nothing is written.

    Raises ``ValueError`` when there is no such folder.
    """
    if not folder.is_dir():
        raise ValueError(f"Folder not found: {folder}")
    # A cover and its marquee are found without regard to upper and lower case: see _asset_key.
    tops = [entry.name for entry in os.scandir(folder) if entry.name.lower() == subfolder.lower()
            and os.path.isdir(folder / entry.name)] if subfolder else [""]
    if not tops:
        raise ValueError(f"No subfolder '{subfolder}' in {folder}")

    found  = [path for top in sorted(tops) for path in _find_covers(folder, top)]
    names  = Counter(path.with_suffix("").as_posix().lower() for path in found)
    home, all_linked = folder.resolve(), _is_link(folder)
    files:  dict[Path, int] = {}
    linked: list[Path]      = []
    twins:  list[Path]      = []
    for path in found:
        # Behind a link, the real path is not the one that the name gives.
        if all_linked or not _same_path(path.resolve(), home / path.relative_to(folder)):
            linked.append(path)
        elif names[path.with_suffix("").as_posix().lower()] > 1:
            twins.append(path)
        else:
            files[path] = path.stat().st_size
    return PreparePlan(folder, files, tuple(linked), tuple(twins))


def prepare_images(
    plan:        PreparePlan,
    options:     PrepareOptions,
    workers:     int = 4,
    on_progress: Callable[[int, int], None] | None = None,
    stop_event:  Event | None = None,
) -> PrepareReport:
    """
    Convert the files of *plan* to WebP, crop them, or both.  The new files replace the old ones.

    Each file is complete before the next one: after an error or a stop, a file is the
    old one or the new one.  box3d reads the new file again before it deletes the old one.
    """
    chosen   = plan.chosen(options)
    problems: list[str]             = []
    sizes:    list[tuple[int, int]] = []   # of the changed files: before, after
    kept     = done = 0

    def work(path: Path) -> tuple[int, int] | None:
        if stop_event is not None and stop_event.is_set():
            raise InterruptedError
        return _prepare_image(path, options)

    with _share_cpu(workers), ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(work, path): path for path in chosen}
        for future in as_completed(futures):
            try:
                if changed := future.result():
                    sizes.append(changed)
                else:
                    kept += 1
            except InterruptedError:
                continue
            except Exception as exc:
                problems.append(f"{futures[future].relative_to(plan.folder)}: {str(exc).strip()}")
            done += 1
            if on_progress is not None:
                on_progress(done, len(chosen))
    return PrepareReport(len(sizes), kept, sum(old for old, _ in sizes), sum(new for _, new in sizes),
                         sorted(problems), stopped=done < len(chosen))


def _prepare_image(path: Path, options: PrepareOptions) -> tuple[int, int] | None:
    """Change one file.  Returns its old and its new size, or ``None`` when it stays because WebP is not smaller."""
    old    = path.read_bytes()
    before = path.stat()
    fmt    = _detect_format(old)
    with Image.ping(blob=old, format=fmt) as header:
        if len(header.sequence) > 1:
            raise ValueError("the file has more than one picture")
    with _decode(old, path.name) as img:
        if options.crop:
            x0, y0, x1, y1 = options.crop.box(*img.size)
            img.crop(x0, y0, x1, y1)
            img.reset_coords()
        size = img.size
        target = path
        if options.convert:
            fmt = "webp"
            if path.suffix.lower() != ".webp":   # "A.WEBP" and "A.webp" can be the same file
                target = path.with_suffix(".webp")
        new = _encode(img, fmt)
    if not options.crop and len(new) >= len(old):
        return None

    tmp = path.with_name(f".{path.name}.tmp")
    try:
        with tmp.open("wb") as out:
            out.write(new)
            out.flush()
            os.fsync(out.fileno())
        written = tmp.read_bytes()
        with _decode(written, path.name) as check:
            if written != new or check.size != size:
                raise ValueError("the new file is not good")
        if not options.crop:   # the same picture: --skip-existing does not make the boxes again
            os.utime(tmp, ns=(before.st_atime_ns, before.st_mtime_ns))
        if path.stat().st_mtime_ns != before.st_mtime_ns or target != path and target.exists():
            raise ValueError("the file changed during the work")
        tmp.replace(target)
        if target != path:
            try:
                path.unlink()
            except OSError:   # for example open in another program: the old one is still the only one
                target.unlink()
                raise
    finally:
        tmp.unlink(missing_ok=True)
    return len(old), len(new)


_jobs      = 0        # jobs using ImageMagick now
_jobs_lock = Lock()


@contextmanager
def _share_cpu(workers: int = 1) -> Iterator[None]:
    """
    Split the CPU between our workers and ImageMagick's own OpenMP threads.

    Every job that uses ImageMagick runs inside it.  ImageMagick crashes when the number
    of threads changes during an operation, so a job that starts beside another (the GUI
    draws a preview and thumbnails together) keeps the number already set.
    """
    global _jobs
    with _jobs_lock:
        if _jobs == 0:
            limits["thread"] = max(1, (os.cpu_count() or 1) // workers)
        _jobs += 1
    try:
        yield
    finally:
        with _jobs_lock:
            _jobs -= 1


# ---------------------------------------------------------------------------
# Pre-batch check
# ---------------------------------------------------------------------------

def check_covers(
    covers_dir:  Path,
    profile:     Profile,
    workers:     int = 4,
    on_progress: Callable[[int, int], None] | None = None,
    stop_event:  Event | None = None,
    copy_small:  Path | None = None,
    art:         ArtMode = "picture",
    subfolder:   str = "",
) -> TriageReport:
    """
    Read every cover, or only those in *subfolder*, and report the ones that would render badly (see ``core.triage``).

    When *stop_event* is set, the report covers only what was read so far.
    *copy_small* is a directory that receives a copy of the small covers, to be
    enlarged with another program.  With *art* ``"cover"``, a label shows the cover
    itself: it must be good.  Raises ``ValueError`` when it is inside *covers_dir*.
    """
    from engine.measure import measure

    def _measure(path: Path) -> CoverStats:
        with _safe_open(path) as img:
            return CoverStats(img.width, img.height, *measure(img))

    if copy_small is not None and copy_small.resolve().is_relative_to(covers_dir.resolve()):
        raise ValueError("The directory for the small covers must be outside the covers directory")

    covers = _find_covers(covers_dir, subfolder)
    stats:      dict[Path, CoverStats] = {}
    unreadable: dict[Path, str]        = {}

    with _share_cpu(workers), ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(_measure, path): path.relative_to(covers_dir) for path in covers}
        for done, future in enumerate(as_completed(futures), start=1):
            rel = futures[future]
            try:
                stats[rel] = future.result()
            except Exception as exc:
                log.debug("Cannot read %s", rel, exc_info=True)
                unreadable[rel] = str(exc).strip()
            if on_progress is not None:
                on_progress(done, len(covers))
            if stop_event is not None and stop_event.is_set():
                pool.shutdown(wait=False, cancel_futures=True)
                break

    geom = profile.geometry
    if profile.kind == "disc" or art == "cover":   # without a marquee, the disc shows the cover itself: it must be good
        geom = replace(geom, cover_logo=None)
    report = build_report(stats, unreadable, geom)
    if copy_small is not None and not (stop_event is not None and stop_event.is_set()):
        report.copied = _copy_small(report.small, covers_dir, copy_small)
    return report


def _copy_small(small: list[Path], covers_dir: Path, dest: Path) -> str:
    """Copy the covers, keeping subfolders; one already there may be enlarged and stays."""
    def key(rel: Path) -> str:
        return rel.with_suffix("").as_posix().lower()   # enlarging can change the extension

    present = {key(p.relative_to(dest)) for p in _find_covers(dest)}
    copied  = 0
    for rel in small:
        if key(rel) in present:
            continue
        target = dest / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        write_atomic(target, (covers_dir / rel).read_bytes(), f".{rel.name}.tmp")
        present.add(key(rel))
        copied += 1
    kept = len(small) - copied
    return f"→  {copied} small cover(s) copied to {dest}" + (f", {kept} already there" if kept else "")


class _Batch:
    """
    One picture for each cover of a folder: the files, the order of the work and the errors.

    A subclass says what to draw: ``_prepare`` reads what all covers share, ``_draw``
    makes the picture of one cover, and ``_validate`` finds what prevents the start.
    """

    def __init__(
        self,
        covers_dir: Path,
        output_dir: Path,
        options:    RenderOptions | MixOptions | GamepadOptions,
        only:       set[str] | None = None,   # CoverResult.stem of the covers to render
        subfolder:  str = "",                 # only the covers in this subfolder of covers_dir
    ) -> None:
        self.covers_dir = covers_dir
        self.output_dir = output_dir
        self.options    = options
        self.subfolder  = subfolder
        self._only      = only

    def _describe(self) -> list[tuple[str, str]]:
        """Lines for the start of the log: ``(name, value)``."""
        raise NotImplementedError

    def _prepare(self, covers: list[Path]) -> None:
        raise NotImplementedError

    def _draw(self, cover_path: Path) -> Image:
        raise NotImplementedError

    def _sources(self, cover_path: Path) -> list[Path | None]:
        """The files of the user in the picture of one cover: a newer one makes the picture old."""
        raise NotImplementedError

    def _validate(self) -> list[str]:
        """Return the reasons why the batch cannot start; empty when it can."""
        problems = []
        if not self.covers_dir.exists():
            problems.append(f"Covers directory not found: {self.covers_dir}")
        elif self.replaces({"covers": self.covers_dir}):
            # The boxes would replace the covers, or be taken for covers next time.
            problems.append("The output directory must be outside the covers directory: "
                            f"{self.output_dir}")
        elif not _find_covers(self.covers_dir, self.subfolder):
            problems.append(f"No valid images in covers directory: {self.covers_dir / self.subfolder}")
        return problems

    def replaces(self, folders: dict[str, Path]) -> list[str]:
        """
        Names of the *folders* with files of the user in which this batch would write.

        A finished picture has the name of its cover, as a marquee or a label has: there it
        replaces the file of the user.  The caller refuses the output folder, or asks first.
        """
        # The output has the subfolders of the covers; each one can be a link to a different place.
        targets = {(self.output_dir / folder.relative_to(self.covers_dir)).resolve()
                   for folder, _, _ in _walk(self.covers_dir / self.subfolder)}
        return [name for name, folder in folders.items()
                if any(target.is_relative_to(real) for _, real, _ in _walk(folder) for target in targets)]

    def _collect(self) -> list[Path]:
        files = _find_covers(self.covers_dir, self.subfolder)
        if self._only is not None:
            files = [f for f in files if _stem(f, self.covers_dir) in self._only]
        log.info("Covers found: %d", len(files))
        return files

    # ------------------------------------------------------------------
    # Test cover
    # ------------------------------------------------------------------

    def render_test(self, name: str = "") -> tuple[str, bytes]:
        """
        Render one cover exactly as ``run`` would and return ``(file name, encoded image)``.

        Nothing is written: a test left in the output folder would be taken for a finished
        cover by ``skip_existing``.  Raises when the cover or an asset cannot be used.
        """
        with _share_cpu():
            cover, image = self._render_one(name)
            return cover.name, _encode(image, self.options.output_format)

    def render_preview(self, name: str = "") -> tuple[tuple[int, int], bytes]:
        """Like ``render_test``, but return ``(size, RGBA pixels)``: encoding takes longer."""
        with _share_cpu():
            _, image = self._render_one(name)
            image.depth = 8
            return image.size, image.make_blob("rgba")

    def _render_one(self, name: str) -> tuple[Path, Image]:
        cover = _pick_cover(self.covers_dir, name, self.subfolder)
        if problems := self._validate():
            raise ValueError("; ".join(problems))
        self._prepare([cover])
        return cover, self._finished(cover)

    def _finished(self, cover: Path) -> Image:
        """The picture of *cover* in the size of the output."""
        from engine.blending import scaled

        return scaled(self._draw(cover), self.options.output_size)

    # ------------------------------------------------------------------
    # Main run
    # ------------------------------------------------------------------

    def run(
        self,
        on_progress: Callable[[int, int, CoverResult], None] | None = None,
        stop_event: Event | None = None,
    ) -> RenderSummary:
        """
        Execute the full render batch.

        Parameters
        ----------
        on_progress:
            Optional callback invoked after each cover completes.
            Signature: ``(done: int, total: int, result: CoverResult) -> None``.
            Fired inside the ``as_completed`` loop so the caller receives
            real-time updates (useful for progress bars, WebSocket pushes, …).

        Returns
        -------
        RenderSummary
            Structured result with counters, timing, and per-error details.
        """
        t_start = time.perf_counter()
        errors: list[str] = []
        counts: Counter[str] = Counter()

        log.info("=" * 62)
        log.info("box3d pipeline — starting")
        for name, value in (*self._describe(),
                            ("Covers", str(self.covers_dir / self.subfolder)),
                            ("Output", f"{self.output_dir}  [{self.options.output_format}, {self.options.output_size} %]"),
                            ("Workers", str(self.options.workers))):
            log.info("  %-9s: %s", name, value)
        log.info("=" * 62)

        def not_started(reasons: list[str]) -> RenderSummary:
            return RenderSummary(total=0, succeeded=0, skipped=0, failed=0, dry=0,
                                 elapsed_time=time.perf_counter() - t_start, errors=reasons)

        if problems := self._validate():
            return not_started(problems)

        self.output_dir.mkdir(parents=True, exist_ok=True)

        covers = self._collect()
        if not covers:
            log.warning("No cover images found in %s", self.covers_dir / self.subfolder)
            return not_started([])

        total = len(covers)
        log.info("Processing %d cover(s) with %d thread(s)…", total, self.options.workers)

        with _share_cpu(self.options.workers), ThreadPoolExecutor(max_workers=self.options.workers) as pool:
            # --- Pre-load shared assets (once, before the threads need them) ---
            try:
                self._prepare(covers)
            except (OSError, ValueError) as exc:
                log.error("%s", exc)
                return not_started([str(exc)])

            # --- Circuit Breaker state ---
            consecutive_errors = 0
            # Minimum of 3 errors before the percentage branch activates, so a
            # single bad file in a small batch (≤5 covers) doesn't abort the run.
            error_threshold    = max(3, int(total * _CB_PCT_THRESHOLD))
            breaker_tripped    = False

            futures = {
                pool.submit(self._process_one, path, stop_event): path
                for path in covers
            }
            done = 0
            for future in as_completed(futures):
                result: CoverResult = future.result()
                done += 1
                counts[result.status] += 1

                if result.status == "error" and result.error:
                    errors.append(f"{result.stem}: {result.error}")

                # Notify caller BEFORE evaluating the circuit breaker so the
                # item that causes the trip is still reported to the UI (BUG-04).
                if on_progress is not None:
                    on_progress(done, total, result)

                # --- Cooperative stop: caller requested cancellation ---
                if stop_event is not None and stop_event.is_set():
                    cancelled = sum(1 for f in futures if f.cancel())
                    log.info("Stop event received — cancelled %d pending task(s).", cancelled)
                    break

                # --- Circuit Breaker logic ---
                if result.status == "error":
                    consecutive_errors += 1
                else:
                    consecutive_errors = 0

                if consecutive_errors > _CB_MAX_CONSECUTIVE or \
                   counts["error"] > error_threshold:
                    log.error("Too many errors: the batch was stopped "
                              "(%d consecutive, %d in total, limit %d).",
                              consecutive_errors, counts["error"], error_threshold)
                    cancelled = sum(1 for f in futures if f.cancel())
                    log.error("%d cover(s) were not started.", cancelled)
                    breaker_tripped = True
                    break

        return RenderSummary(
            total=total,
            succeeded=counts["ok"],
            skipped=counts["skip"],
            failed=counts["error"],
            dry=counts["dry"],
            elapsed_time=time.perf_counter() - t_start,
            errors=errors,
            breaker_tripped=breaker_tripped,
        )

    def _process_one(
        self,
        cover_path: Path,
        stop_event: Event | None = None,
    ) -> CoverResult:
        """
        Process one cover: open, draw, save.
        All disk I/O is concentrated here — engine/ is I/O-free.
        Checks stop_event before starting work for cooperative cancellation.
        """
        rel  = cover_path.relative_to(self.covers_dir)
        stem = _stem(cover_path, self.covers_dir)
        t0   = time.perf_counter()

        if stop_event is not None and stop_event.is_set():
            return CoverResult(stem=stem, status="skip", elapsed=0.0)

        output_path = self.output_dir / rel.with_suffix(f".{self.options.output_format}")

        if self.options.dry_run:
            log.info("[DRY-RUN] %s", rel)
            return CoverResult(stem=stem, status="dry", elapsed=0.0)

        if self.options.skip_existing and _is_current(output_path, self._sources(cover_path)):
            log.info("[SKIP]    %s — is up to date", rel)
            return CoverResult(stem=stem, status="skip", elapsed=0.0)

        try:
            output_path.parent.mkdir(parents=True, exist_ok=True)

            result_img = self._finished(cover_path)

            # --- Disk write: atomic temp+rename ---
            # A crash mid-write must never leave a partial file at output_path,
            # because --skip-existing would then accept it.
            write_atomic(output_path, _encode(result_img, self.options.output_format),
                         f"{cover_path.name}.tmp")

            elapsed = time.perf_counter() - t0
            log.info("✔  %-46s (%.2fs)", str(rel), elapsed)
            return CoverResult(stem=stem, status="ok", elapsed=elapsed)

        except Exception as exc:
            elapsed = time.perf_counter() - t0
            msg = str(exc).strip()
            log.error("✘  %s: %s", rel, msg)
            log.debug("Where the error occurred:", exc_info=True)   # --verbose
            return CoverResult(stem=stem, status="error", elapsed=elapsed, error=msg)


class RenderPipeline(_Batch):
    """A box, a cartridge or a disc for each cover."""

    def __init__(
        self,
        profile:      Profile,
        covers_dir:   Path,
        output_dir:   Path,
        options:      RenderOptions,
        logo_paths:     dict[str, Path | None] | None = None,
        marquees_dir:   Path | None = None,
        art_dir:        Path | None = None,       # the real art: spines of boxes, labels of cartridges, discs
        no_logos:       bool = False,
        no_game_logo:   bool = False,
        no_fixed_logos: bool = False,
        only:           set[str] | None = None,   # CoverResult.stem of the covers to render
        subfolder:      str = "",
    ) -> None:
        super().__init__(covers_dir, output_dir, options, only, subfolder)
        self.profile      = profile
        self.logo_paths   = logo_paths or {}
        self.marquees_dir = marquees_dir or (profile.root / "assets")
        self.art_dir      = art_dir
        self._marquees_explicit  = marquees_dir is not None
        # no_logos is the coarse "disable all" shorthand; granular flags overlay it.
        self._skip_game_logo   = no_logos or no_game_logo
        self._skip_fixed_logos = no_logos or no_fixed_logos
        # Without the name of the game, a label with a blurred cover says nothing.  A disc shows the cover.
        missing = options.missing_logo
        self._use_fallback = missing in (None, "fallback")
        self._titles = missing == "title" or (missing is None and profile.kind == "cartridge")
        self._names: dict[str, str] = {}   # filled by _prepare() from options.title_names

    # ------------------------------------------------------------------
    # Pre-load shared assets (logos)
    # ------------------------------------------------------------------

    def _load_logo(self, key: str) -> Image | None:
        """Load a logo by key from logo_paths with OOM Hardening."""
        path = self.logo_paths.get(key)
        if path is None or not path.exists():
            return None
        try:
            return _safe_open(path)
        except Exception as exc:
            log.warning("Cannot open %s logo '%s': %s", key, path, exc)
            return None

    def _load_game_logo(self, cover: Path) -> Image | None:
        """Find and load the per-cover game logo with OOM Hardening.

        Resolution order
        ----------------
        1. <marquees_dir>/<path of the cover>.*, or <marquees_dir>/<stem>.*  — dynamic per-game marquee.
        2. <profile>/assets/logo_game.*  — profile-level fallback logo
           (e.g. the system manufacturer logo used when no specific marquee
           exists for the current cover), unless ``missing_logo`` asks for something else.
        3. None  — spine rendered without a game logo.
        """
        # Stage 1: dynamic marquee matched by cover filename stem
        path = _asset_of(self._marquees, cover)

        # Stage 2: profile-level fallback — logo_game.* inside assets/
        if path is None:
            return self._fallback_logo if self._use_fallback else None

        try:
            return _safe_open(path)
        except Exception as exc:
            log.warning("Cannot open game logo '%s': %s", path, exc)
            return None

    # Read once per pipeline: folders with thousands of marquees are slow to list.
    @cached_property
    def _marquees(self) -> dict[str, Path]:
        return _index_assets(self.marquees_dir)

    @cached_property
    def _art(self) -> dict[str, Path]:
        used = (self.art_dir is not None and self.options.art == "picture"
                and not (self.profile.kind == "box" and self.options.no_spine))
        return _index_assets(self.art_dir) if used else {}

    @cached_property
    def _mask(self) -> Image | None:
        return _load_mask(self.profile)

    @cached_property
    def _fallback_logo(self) -> Image | None:
        path = _index_assets(self.profile.root / "assets").get("logo_game")
        try:
            return _safe_open(path) if path else None
        except Exception as exc:
            log.warning("Cannot open game logo '%s': %s", path, exc)
            return None

    def _load_names(self, path: Path, covers: list[Path]) -> None:
        self._names = _read_names(path, path.stat().st_mtime_ns)
        unknown = [c.stem for c in covers if c.stem.lower() not in self._names]
        log.info("Names list: %d of %d cover(s) found in %s",
                 len(covers) - len(unknown), len(covers), path)
        if unknown:
            log.warning("Not in the names list, the file name is used instead: %s%s",
                        ", ".join(unknown[:10]), ", …" if len(unknown) > 10 else "")

    def _describe(self) -> list[tuple[str, str]]:
        from engine.perspective import get_backend_label

        geom = self.profile.geometry
        return [("Profile", f"{self.profile.name}  ({geom.template_w}x{geom.template_h})"),
                ("Warp", get_backend_label(self.options.warp_kernel))]

    def _prepare(self, covers: list[Path]) -> None:
        """Read the template, the logos of the profile and the list of names."""
        mode = self.options.cover_fit or self.profile.geometry.cover_fit
        if mode != "stretch" and self.profile.geometry.cover_aspect is None:
            log.warning("Profile %s has no cover_aspect: --cover-fit %s uses the on-screen "
                        "proportions, which perspective makes too narrow", self.profile.name, mode)
        if self._titles and self.options.title_names is not None:
            try:
                self._load_names(self.options.title_names, covers)
            except (OSError, ValueError) as exc:
                raise ValueError(f"Names list {self.options.title_names}: {exc}") from exc
        self._template    = load_template(self.profile, self.options.plastic_color)
        self._top_logo    = None if self._skip_fixed_logos else self._load_logo("top")
        self._bottom_logo = None if self._skip_fixed_logos else self._load_logo("bottom")
        self._mask   # read once, before the threads need it

    def _shows_logo(self, art: Path | None) -> bool:
        """True when the marquee or the title is on the piece.  *art*: the real art, which has it already."""
        return (art is None and not self._skip_game_logo
                and (self.profile.kind == "box" or self.options.art != "cover"))

    def _sources(self, cover_path: Path) -> list[Path | None]:
        rel = cover_path.relative_to(self.covers_dir)
        art = _asset_of(self._art, rel)
        return [cover_path, art, _asset_of(self._marquees, rel) if self._shows_logo(art) else None]

    def _draw(self, cover_path: Path) -> Image:
        """Read one cover with its game logo or title and build the box."""
        from engine.compositor import compose_cover

        # --- Disk read: cover + real art + game logo (OOM Hardened) ---
        rel           = cover_path.relative_to(self.covers_dir)
        art           = _asset_of(self._art, rel)
        is_spine      = self.profile.kind == "box"   # the art of a box is its spine; other art is in place of the cover
        with_logo     = self._shows_logo(art)
        try:
            art_img   = _safe_open(art) if art else None
        except Exception as exc:
            raise ValueError(f"{art}: {str(exc).strip()}") from exc
        cover_img     = _safe_open(cover_path) if art_img is None or is_spine else art_img
        game_logo_img = self._load_game_logo(rel) if with_logo else None

        title = None
        if with_logo and self._titles:
            title = self._names.get(cover_path.stem.lower()) or title_from_stem(cover_path.stem)

        # --- Pure composition (zero I/O) ---
        return compose_cover(
            cover_img    = cover_img,
            profile      = self.profile,
            options      = self.options,
            game_logo    = game_logo_img,
            top_logo     = None if art else self._top_logo,
            bottom_logo  = None if art else self._bottom_logo,
            template_img = self._template,
            title        = title,
            mask_img     = self._mask,
            spine_art    = art_img if is_spine else None,
        )

    def _validate(self) -> list[str]:
        """Return the reasons why the batch cannot start; empty when it can."""
        problems = super()._validate()
        if not self.profile.template_path.exists():
            problems.append(f"Template not found: {self.profile.template_path}")
        for label, path in self.logo_paths.items():
            if path is not None and not path.exists():
                problems.append(f"--{label}-logo: file not found: {path}")
        plastic = self.profile.geometry.plastic_color
        if self.options.plastic_color and not plastic:
            problems.append(f"The profile {self.profile.name} has no plastic_color: use --rgb")
        if self.options.rgb_matrix and plastic:
            problems.append(f"The profile {self.profile.name} has a plastic_color: "
                            "use --plastic-color in place of --rgb")
        font = self.options.title_font
        if font is not None and not _is_font(font):
            problems.append(f"--title-font: not a TTF or OTF font file: {font}")
        if self._marquees_explicit and self.marquees_dir and not self.marquees_dir.is_dir():
            log.warning("Marquees directory not found: %s — no game logos", self.marquees_dir)
        return problems


class MixPipeline(_Batch):
    """
    One picture for each game, with its box, its cartridge or disc, its marquee and a screenshot.

    *pieces* are the pipelines of the box and of the cartridge or the disc: they draw
    those with their own options, except for the shadow and the reflection on the ground.
    A marquee and a screenshot belong to the cover with the same file name.  A folder
    that is ``None`` leaves its piece out.
    """

    def __init__(
        self,
        pieces:          list[RenderPipeline],
        covers_dir:      Path,
        output_dir:      Path,
        options:         MixOptions,
        marquees_dir:    Path | None = None,
        screenshots_dir: Path | None = None,
        only:            set[str] | None = None,
        subfolder:       str = "",
    ) -> None:
        super().__init__(covers_dir, output_dir, options, only, subfolder)
        self.pieces          = pieces
        self.marquees_dir    = marquees_dir
        self.screenshots_dir = screenshots_dir
        for piece in pieces:
            piece.options = replace(piece.options, shadow=False, reflection=False)

    def _describe(self) -> list[tuple[str, str]]:
        return [("Mix", " + ".join(p.profile.name for p in self.pieces)),
                ("Screens", str(self.screenshots_dir or "none"))]

    def _validate(self) -> list[str]:
        problems = super()._validate()
        kinds    = ["box" if p.profile.kind == "box" else "media" for p in self.pieces]
        if not kinds or len(set(kinds)) < len(kinds):
            problems.append("A mix needs a box, or a cartridge or a disc, or a box with one of the two")
        for name, folder in (("marquees", self.marquees_dir), ("screenshots", self.screenshots_dir)):
            if folder is not None and not folder.is_dir():
                log.warning("The folder for the %s was not found: %s", name, folder)
        for piece in self.pieces:
            problems += piece._validate()
        return list(dict.fromkeys(problems))   # the pieces have the same folders

    def _prepare(self, covers: list[Path]) -> None:
        for piece in self.pieces:
            piece._prepare(covers)
        self._marquees    = _index_assets(self.marquees_dir) if self.marquees_dir else {}
        self._screenshots = _index_assets(self.screenshots_dir) if self.screenshots_dir else {}
        without = sum(_asset_of(self._screenshots, cover.relative_to(self.covers_dir)) is None for cover in covers)
        if self.screenshots_dir and without:
            log.warning("%d cover(s) without a screenshot: their pieces go to the center", without)

    def _sources(self, cover_path: Path) -> list[Path | None]:
        rel = cover_path.relative_to(self.covers_dir)
        return [*(path for piece in self.pieces for path in piece._sources(cover_path)),
                _asset_of(self._marquees, rel), _asset_of(self._screenshots, rel)]

    def _draw(self, cover_path: Path) -> Image:
        from engine.mix import compose_mix

        def read(index: dict[str, Path]) -> Image | None:
            path = _asset_of(index, cover_path.relative_to(self.covers_dir))
            try:
                return _safe_open(path) if path else None
            except Exception as exc:
                raise ValueError(f"{path}: {str(exc).strip()}") from exc

        kinds   = {("box" if p.profile.kind == "box" else "media"): p for p in self.pieces}
        heights = [kinds[k].profile.geometry.real_height for k in ("media", "box") if k in kinds]
        return compose_mix(
            **{kind: piece._draw(cover_path) for kind, piece in kinds.items()},
            media_scale = heights[0] / heights[1] if len(heights) == 2 and all(heights) else None,
            marquee    = read(self._marquees),
            screenshot = read(self._screenshots),
            shadow     = self.options.shadow,
            frame      = self.options.frame,
        )


class GamepadPipeline(_Batch):
    """
    One picture for each game, with what each button of a gamepad does.

    *setups* has the texts: a game without a line of its own shows the ones of
    ``options.system``.  *piece* is the pipeline of a box, a cartridge or a disc, which is
    drawn below the gamepad with its own options.  Without *marquees_dir* there is no
    marquee; a game that has no marquee there shows its title.  *hotkeys* are the same in
    all pictures.  *setups_file* is where the texts come from: ``skip_existing`` looks at
    its date and at the one of the hotkeys beside it.
    """

    def __init__(
        self,
        gamepad:      Gamepad,
        setups:       Setups,
        covers_dir:   Path,
        output_dir:   Path,
        options:      GamepadOptions,
        piece:        RenderPipeline | None = None,
        marquees_dir: Path | None = None,
        only:         set[str] | None = None,
        hotkeys:      list[Hotkey] | None = None,
        setups_file:  Path | None = None,
        subfolder:    str = "",
    ) -> None:
        super().__init__(covers_dir, output_dir, options, only, subfolder)
        self.gamepad      = gamepad
        self.setups       = setups
        self.piece        = piece
        self.marquees_dir = marquees_dir
        self.setups_file  = setups_file
        # One with a button that this gamepad does not have is not in the picture.
        self.hotkeys      = [hotkey for hotkey in hotkeys or [] if set(hotkey.buttons) <= set(gamepad.buttons)]
        if piece is not None:
            piece.options = replace(piece.options, shadow=False, reflection=False)

    def _describe(self) -> list[tuple[str, str]]:
        return [("Gamepad", self.gamepad.title),
                ("System", self.options.system or "none"),
                ("Piece", self.piece.profile.name if self.piece else "none")]

    def _validate(self) -> list[str]:
        problems = super()._validate()
        if self.marquees_dir is not None and not self.marquees_dir.is_dir():
            log.warning("Marquees directory not found: %s — the titles are used", self.marquees_dir)
        font = self.options.title_font
        if font is not None and not _is_font(font):
            problems.append(f"--title-font: not a TTF or OTF font file: {font}")
        if self.piece is not None:
            problems += self.piece._validate()
        return list(dict.fromkeys(problems))   # the piece has the same folders

    def _actions(self, cover: Path) -> dict[str, str]:
        """What the used buttons do.  A setup can have buttons that this gamepad does not have."""
        actions = self.setups.actions(self.options.system, cover.stem)
        return {button: actions[button] for button in self.gamepad.buttons if button in actions}

    def _prepare(self, covers: list[Path]) -> None:
        from engine.title import DEFAULT_FONT, missing_glyphs

        if self.piece is not None:
            self.piece._prepare(covers)
        self._marquees = _index_assets(self.marquees_dir) if self.marquees_dir else {}
        path = self.options.title_names
        try:
            self._names = _read_names(path, path.stat().st_mtime_ns) if path else {}
        except (OSError, ValueError) as exc:
            raise ValueError(f"Names list {path}: {exc}") from exc

        setups  = [self._actions(cover) for cover in covers]
        if without := sum(not actions for actions in setups):
            log.warning("%d cover(s) without a setup: all buttons are off", without)
        texts = "".join({self.options.system, *(text for actions in setups for text in actions.values()),
                         *(hotkey.action for hotkey in self.hotkeys)})
        if missing := missing_glyphs(texts, str(self.options.title_font or DEFAULT_FONT)):
            log.warning("The font has no %s: choose another with --title-font", " ".join(missing))

        self._base   = _open_part(self.gamepad.picture())
        self._lights = {}   # of each button that a cover uses: only the part that is not empty
        for button in self.gamepad.buttons:
            if any(button in actions for actions in setups):
                light = _open_part(self.gamepad.picture(button))
                light.trim()
                self._lights[button] = light

    def _sources(self, cover_path: Path) -> list[Path | None]:
        # One file has the texts of all games: after a change in it, all pictures are old.
        files = (self.setups_file, self.setups_file.with_name(HOTKEYS_FILE)) if self.setups_file else ()
        return [cover_path, *(self.piece._sources(cover_path) if self.piece else ()),
                _asset_of(self._marquees, cover_path.relative_to(self.covers_dir)),
                *(path for path in files if path.is_file())]

    def _mark(self, button: str) -> Mark:
        """The small drawing of *button* beside a text."""
        from engine.gamepad import Mark

        spec  = self.gamepad.buttons[button]
        stick = button.endswith("_stick")
        kind  = "dpad" if button == "dpad" else "stick" if stick else "round" if spec.color else "key"
        return Mark(kind, button[0].upper() if stick else spec.label, spec.color)

    def _draw(self, cover_path: Path) -> Image:
        from engine.gamepad import Callout, Hotkey as Combination, compose_gamepad
        from engine.title import render_title

        actions  = self._actions(cover_path)
        drawing  = self._base.clone()
        callouts = []
        for button, text in actions.items():
            light, spec = self._lights[button], self.gamepad.buttons[button]
            drawing.composite(light, left=light.page_x, top=light.page_y, operator="over")
            callouts.append(Callout(text, spec.line, *self._mark(button)))

        marquee = None
        if self.marquees_dir is not None:
            path = _asset_of(self._marquees, cover_path.relative_to(self.covers_dir))
            try:
                marquee = _safe_open(path) if path else render_title(
                    self._names.get(cover_path.stem.lower()) or title_from_stem(cover_path.stem),
                    600, 100, self.options.title_font, outline=False)
            except Exception as exc:
                raise ValueError(f"{path}: {str(exc).strip()}") from exc
        return compose_gamepad(
            drawing, self.gamepad.position, callouts,
            marquee = marquee,
            piece   = self.piece._draw(cover_path) if self.piece else None,
            hotkeys = [Combination(hotkey.action, tuple(map(self._mark, hotkey.buttons))) for hotkey in self.hotkeys],
            notes   = (self.options.system, self.gamepad.title),
            font    = self.options.title_font,
        )
