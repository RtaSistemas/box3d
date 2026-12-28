#!/usr/bin/env python3
"""
tools/make_doc_images.py — Pictures for the documentation
===========================================================
Renders the example boxes in ``docs/images/`` with the current program and
profiles.  Start it again after a change to the output or to a profile::

    python tools/make_doc_images.py                 # all pictures
    python tools/make_doc_images.py blur profiles   # some pictures

The screenshots (``gui-*.webp``) are not made here.
"""

from __future__ import annotations

import shutil
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

from wand.color import Color
from wand.drawing import Drawing
from wand.image import Image

from core.models import GamepadOptions, RenderOptions
from core.pipeline import GamepadPipeline, RenderPipeline, _load_mask, load_template
from core.registry import ProfileRegistry
from core.setups import Setups, parse_hotkeys
from engine.compositor import compose_cover
from engine.mix import compose_mix
from engine.spine_builder import build_spine
from engine.perspective import fit_box, warp
from engine.title import DEFAULT_FONT, render_title
from tests.helpers import load

ASSETS   = ROOT / "tests" / "assets"
OUT      = ROOT / "docs" / "images"
REGISTRY = ProfileRegistry(ROOT / "profiles").load()

_PAPER, _INK, _DIM, _ACCENT = "#eceff3", "#1d2530", "#5b6675", "#c2185b"
_GAP = 24


def art() -> Image:
    """The sample artwork: the test cover without its frame."""
    cover = load(ASSETS / "cover.webp")
    cover.crop(62, 193, width=726, height=935)
    cover.reset_coords()
    return cover


def box(profile: str = "mvs", cover: Image | None = None, logos: bool | tuple[str, ...] = True,
        title: str | None = None, plastic: str | None = None, spine: Image | None = None, **options) -> Image:
    """One finished box.  *logos* names the logos to draw: top, game, bottom."""
    prof  = REGISTRY.get(profile)
    names = ("top", "game", "bottom") if logos is True else logos or ()
    files = {"top": "logo_top.png", "game": "marquee.webp", "bottom": "logo_bottom.png"}
    logo  = {n: load(ASSETS / files[n]) if n in names else None for n in files}
    options.setdefault("cover_fit", "crop")
    return compose_cover(
        cover_img=cover or art(), profile=prof, options=RenderOptions(**options), game_logo=logo["game"],
        top_logo=logo["top"], bottom_logo=logo["bottom"], template_img=load_template(prof, plastic), title=title,
        mask_img=_load_mask(prof), spine_art=spine)


def write(img: Image, x: float, y: float, text: str, size: int, color: str = _INK,
          align: str = "center", font: str | None = str(DEFAULT_FONT)) -> None:
    with Drawing() as draw:
        draw.font, draw.font_size, draw.text_alignment = font, size, align
        draw.fill_color = Color(color)
        draw.text(round(x), round(y), text)
        draw(img)


def fitted(img: Image, width: int, height: int) -> Image:
    scale = min(width / img.width, height / img.height, 1)
    img.resize(max(1, round(img.width * scale)), max(1, round(img.height * scale)), filter="lanczos")
    return img


def sheet(items: list[tuple[str, str, Image]], width: int = 260, height: int = 370, columns: int = 4) -> Image:
    """Pictures in rows, each with a name and a note below it."""
    columns = min(columns, len(items))
    rows    = -(-len(items) // columns)
    cell_w, cell_h = width + _GAP, height + 66 + _GAP
    page = Image(width=columns * cell_w + _GAP, height=rows * cell_h + _GAP, background=Color(_PAPER))
    for i, (name, note, img) in enumerate(items):
        x, y = _GAP + i % columns * cell_w, _GAP + i // columns * cell_h
        fitted(img, width, height)
        page.composite(img, left=x + (width - img.width) // 2, top=y + height - img.height)
        write(page, x + width / 2, y + height + 34, name, 27)
        write(page, x + width / 2, y + height + 59, note, 20, _DIM)
    return page


def variants(cases: list[tuple[str, str, dict]], **kwargs) -> Image:
    with ThreadPoolExecutor(4) as pool:
        images = list(pool.map(lambda case: box(**case[2]), cases))
    return sheet([(name, note, img) for (name, note, _), img in zip(cases, images)], **kwargs)


def line(draw: Drawing, color: str, points: list[tuple[float, float]], width: int = 3) -> None:
    draw.stroke_color, draw.stroke_width, draw.fill_color = Color(color), width, Color("transparent")
    draw.polyline(points)


# ---------------------------------------------------------------------------
# The pictures
# ---------------------------------------------------------------------------

def hero() -> Image:
    page  = Image(width=1400, height=620, background=Color(_PAPER))
    cover = fitted(art(), 330, 430)
    page.composite(cover, left=50, top=60)
    write(page, 50 + cover.width / 2, 602, "Flat cover", 34)
    with Drawing() as draw:
        draw.fill_color = Color(_ACCENT)
        draw.polygon([(400, 250), (450, 250), (450, 220), (500, 275), (450, 330), (450, 300), (400, 300)])
        draw(page)
    for name, x, height in (("mvs", 520, 480), ("snes", 815, 325), ("switch", 1155, 480)):
        img = fitted(box(name, logos=("game",), shadow=True, reflection=True), 400, height)
        page.composite(img, left=x, top=475 - round(img.height * .8))
    write(page, 950, 602, "3D boxes", 34)
    return page


def to_scale(cases: list[tuple[str, str, dict]], per_mm: float, **kwargs) -> Image:
    """Like ``variants()``, but the pieces have their real proportions."""
    items = []
    for name, note, options in cases:
        img    = box(**options)
        height = round(per_mm * REGISTRY.get(options["profile"]).geometry.real_height)
        items.append((name, note, fitted(img, img.width, height)))
    return sheet(items, **kwargs)


def profiles() -> Image:
    order = ["mvs", "neogeo", "megadrive", "arcade", "snes", "superfamicom", "gba", "dvd", "bluray",
             "switch", "wii", "wii-red", "cd", "saturn", "ds", "3ds"]
    cases = [(n, "{} × {} px".format(*load(REGISTRY.get(n).template_path).size),
              dict(profile=n, logos=(), title="Iron Lion"))
             for n in order]
    return to_scale(cases, 1.2, width=190, height=270)


def cartridges() -> Image:
    label = Image(width=1131, height=504, pseudo="gradient:#ffb347-#c2185b")
    write(label, 565, 320, "MY LABEL", 200, "#ffffff")
    wide = art()
    wide.crop(0, 190, width=726, height=520)
    wide.reset_coords()
    square = art()
    square.crop(0, 110, width=square.width, height=square.width)
    square.reset_coords()
    return to_scale([
        ("snes-cart", "Cover and marquee", dict(profile="snes-cart", logos=("game",))),
        ("snes-cart", "No marquee: title", dict(profile="snes-cart", logos=(), title="Iron Lion")),
        ("snes-cart", "Your label", dict(profile="snes-cart", logos=(), cover=label)),
        ("sfc-cart", "Cover and marquee", dict(profile="sfc-cart", logos=("game",))),
        ("n64-cart", "--art cover", dict(profile="n64-cart", art="cover", logos=())),
        ("n64-cart", "Cover and marquee", dict(profile="n64-cart", logos=("game",), cover=wide)),
        ("nes-cart", "--art cover", dict(profile="nes-cart", art="cover", logos=(), cover_fit=None)),
        ("mega-cart", "Cover and marquee", dict(profile="mega-cart", logos=("game",))),
        ("gb-cart", "--art cover", dict(profile="gb-cart", art="cover", logos=(), cover=square)),
        ("gba-cart", "Cover and marquee", dict(profile="gba-cart", logos=("game",), cover=square)),
        ("ds-cart", "--art cover", dict(profile="ds-cart", art="cover", logos=(), cover=square)),
        ("3ds-cart", "--art cover", dict(profile="3ds-cart", art="cover", logos=(), cover=square)),
        ("switch-cart", "--art cover", dict(profile="switch-cart", art="cover", logos=(), cover_fit=None)),
        ("neogeo-cart", "Cover and marquee", dict(profile="neogeo-cart", logos=("game",))),
        ("tg16-cart", "--art cover", dict(profile="tg16-cart", art="cover", logos=(), cover=square)),
        ("n64-cart", "--plastic-color d8a520", dict(profile="n64-cart", logos=(), plastic="#d8a520")),
    ], 330 / 190, width=330, height=240, columns=4)


def discs() -> Image:
    real = Image(width=1000, height=1000, pseudo="gradient:#ffb347-#c2185b")
    write(real, 500, 250, "MY DISC ART", 130, "#ffffff")
    return to_scale([
        ("cd-disc", "Cover and marquee", dict(profile="cd-disc", logos=("game",), cover_fit=None)),
        ("dvd-disc", "No marquee: cover", dict(profile="dvd-disc", logos=(), cover_fit=None)),
        ("mini-disc", "Your disc art", dict(profile="mini-disc", logos=(), cover=real, cover_fit=None)),
        ("umd-disc", "Cover and marquee", dict(profile="umd-disc", logos=("game",), cover_fit=None)),
        ("cd-disc", "--plastic-color 2a2f8f", dict(profile="cd-disc", logos=("game",), plastic="#2a2f8f", cover_fit=None)),
    ], 260 / 120, width=260, height=260, columns=5)


def mix() -> Image:
    shot, marquee = load(ASSETS / "screenshot.png"), load(ASSETS / "marquee.webp")
    game = ("game",)

    def scale(case: str, medium: str) -> float:
        return REGISTRY.get(medium).geometry.real_height / REGISTRY.get(case).geometry.real_height

    return sheet([
        ("Box and cartridge", "--box snes --cartridge snes-cart", compose_mix(
            media_scale=scale("snes", "snes-cart"), box=box("snes", logos=game), media=box("snes-cart", logos=game), marquee=marquee, screenshot=shot)),
        ("Box and disc", "--box cd --disc cd-disc", compose_mix(
            media_scale=scale("cd", "cd-disc"), box=box("cd", logos=game), media=box("cd-disc", logos=game, cover_fit=None), marquee=marquee, screenshot=shot)),
        ("No screenshot", "The pieces go to the center", compose_mix(
            media_scale=scale("dvd", "dvd-disc"), box=box("dvd", logos=game), media=box("dvd-disc", logos=game, cover_fit=None), marquee=marquee)),
        ("No marquee", "Its place stays empty", compose_mix(
            media_scale=scale("switch", "switch-cart"), box=box("switch", logos=(), title="Iron Lion"), media=box("switch-cart", logos=(), cover_fit=None),
            screenshot=shot)),
    ], width=640, height=480, columns=2)


def gamepad() -> Image:
    setups = Setups("""\
system,game,dpad,left_stick,l3,right_stick,r3,button_bottom,button_right,button_left,button_top,l1,r1,l2,r2,l4,r4,select,start
Super Nintendo,,Move,Move,Crouch,Look around,Center view,Jump,Special power,Attack,Throw,Previous weapon,Next weapon,Aim,Fire,Quick save,Quick load,Map,Pause
Neo Geo,,,Move,,,,Jump,Run,Attack,,,,,,,,,Pause
Mega Drive,,Move,,,,,Light kick,Medium kick,Light punch,Medium punch,Heavy punch,Heavy kick,Throw,Taunt,,,Mode,Pause
""")
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        for name, asset in (("covers", "cover.webp"), ("marquees", "marquee.webp")):
            (root / name).mkdir()
            shutil.copy(ASSETS / asset, root / name / "Iron Lion.webp")

        hotkeys = parse_hotkeys("buttons,action\nselect+r1,Save state\nselect+l1,Load state\nselect+start,Exit game\n")

        def draw(name: str, system: str, piece: str | None = None, marquee: bool = True) -> Image:
            folders  = root / "covers", root / "out"
            marquees = root / "marquees"
            made = GamepadPipeline(
                REGISTRY.gamepads[name], setups, *folders, GamepadOptions(system=system),
                piece=RenderPipeline(REGISTRY.get(piece), *folders, RenderOptions(cover_fit="crop"),
                                     marquees_dir=marquees) if piece else None,
                marquees_dir=marquees if marquee else root / "covers" / "none", hotkeys=hotkeys if marquee else None)
            (w, h), data = made.render_preview("Iron Lion.webp")
            img = Image(width=w, height=h, background=Color("#000000"))
            img.import_pixels(width=w, height=h, channel_map="RGBA", storage="char", data=data)
            return img

        return sheet([
            ("Xbox 360", "--controller xbox360 --cartridge snes-cart", draw("xbox360", "Super Nintendo", "snes-cart")),
            ("PS4", "--controller ps4 --box snes", draw("ps4", "Super Nintendo", "snes")),
            ("8BitDo Pro 3", "--controller 8bitdo-pro3 --disc cd-disc", draw("8bitdo-pro3", "Super Nintendo", "cd-disc")),
            ("8BitDo M30", "--controller 8bitdo-m30 --cartridge mega-cart", draw("8bitdo-m30", "Mega Drive", "mega-cart")),
            ("Arcade Stick", "--controller arcade-stick --box mvs", draw("arcade-stick", "Neo Geo", "mvs")),
            ("Only some buttons", "The others stay gray. No marquee: the title", draw("xbox360", "Neo Geo", marquee=False)),
        ], width=800, height=450, columns=2)


def options_blur() -> Image:
    return variants([(f"--blur-radius {n}", note, dict(blur_radius=n, darken_alpha=60, logos=False)) for n, note in
                     ((0, "No blur"), (8, "Light"), (20, "Default"), (60, "Strong"))])


def options_darken() -> Image:
    return variants([(f"--darken {n}", note, dict(darken_alpha=n, logos=False)) for n, note in
                     ((0, "Colors of the cover"), (60, "Light"), (180, "Usual default"), (230, "Almost black"))])


def options_source() -> Image:
    return variants([(f"--spine-source {side}", f"From the {side} of the cover",
                      dict(spine_source=side, blur_radius=6, darken_alpha=30, logos=False))
                     for side in ("left", "center", "right")])


def options_fit() -> Image:
    wide = art()
    wide.crop(0, 180, width=726, height=560)
    wide.reset_coords()
    items = variants([(f"--cover-fit {mode}", note, dict(profile="dvd", cover=wide.clone(), cover_fit=mode, logos=False))
                      for mode, note in (("stretch", "Changes the shape"), ("fit", "Shows the full cover"),
                                         ("crop", "Cuts the edges"))])
    page = Image(width=items.width + 284, height=items.height, background=Color(_PAPER))
    page.composite(items, left=284, top=0)
    fitted(wide, 240, 300)
    page.composite(wide, left=34, top=_GAP + 370 - wide.height)
    write(page, 34 + wide.width / 2, _GAP + 404, "Wide cover", 27)
    write(page, 34 + wide.width / 2, _GAP + 429, "The input", 20, _DIM)
    return page


def options_logos() -> Image:
    spine = dict(profile="arcade")
    return variants([
        ("All logos", "Default", spine),
        ("--no-game-logo", "Top and bottom logos stay", spine | dict(logos=("top", "bottom"))),
        ("--no-fixed-logos", "Game logo stays", spine | dict(logos=("game",))),
        ("--no-logos", "No logos", spine | dict(logos=False)),
        ("--no-rotate", "Logos stay upright", spine | dict(no_rotate=True)),
        ("--no-spine", "No spine artwork", spine | dict(no_spine=True)),
    ], columns=6, width=215, height=300)


def real_spine() -> Image:
    """A made-up picture of a complete spine."""
    spine = Image(width=1836, height=136, background=Color("#5b1230"))
    with Image(width=170, height=136, background=Color("#f2c230")) as band:
        spine.composite(band, left=0, top=0)
    for text, left, width, color in (("DVD", 20, 130, "#1a1440"), ("Iron Lion", 500, 836, "white"), ("BX-001", 1600, 200, "#f2c230")):
        with render_title(text, width=width, height=110, color=color, outline=False) as line:
            line.transform(resize=f"{width}x84")
            spine.composite(line, left=left + (width - line.width) // 2, top=(136 - line.height) // 2)
    spine.rotate(90)
    spine.reset_coords()
    return spine


def options_spines() -> Image:
    spine = real_spine()
    return sheet([
        ("iron-lion.png", "spines/", spine), ("Without the spine", "The marquee on the blurred cover", box("dvd", logos=("game",))),
        ("With the spine", "Your picture", box("dvd", logos=False, spine=spine))], columns=3)


def options_title() -> Image:
    long = "The Night of the Iron Lion - Second Storm"
    return variants([
        ("Short title", "One line", dict(logos=False, title="Iron Lion")),
        ("Long title", "Two lines", dict(logos=False, title=long)),
        ("Dark plain spine", "White letters", dict(profile="snes", logos=False, title="Iron Lion")),
        ("Light plain spine", "Gray letters", dict(profile="wii", logos=False, title=long)),
    ])


def options_ground() -> Image:
    return variants([
        ("No effect", "Default", {}), ("--shadow", "Soft shadow", dict(shadow=True)),
        ("--reflection", "Fades out", dict(reflection=True)),
        ("--shadow --reflection", "The two effects", dict(shadow=True, reflection=True))])


def options_rgb() -> Image:
    def rgb(*v: float) -> dict:
        return dict(profile="saturn", rgb_matrix="{} 0 0  0 {} 0  0 0 {}".format(*v))
    return variants([
        ("--rgb 1,1,1", "Default", rgb(1, 1, 1)), ("--rgb 1.6,1,0.5", "Warm", rgb(1.6, 1, .5)),
        ("--rgb 0.5,1,1.8", "Cool", rgb(.5, 1, 1.8)),
        ("--template-opacity 0.3", "Weak light", dict(profile="saturn", template_opacity=.3))])


def plastic() -> Image:
    return variants([(f"--plastic-color {color}", name, dict(profile=name, plastic=f"#{color}", logos=("game",)))
                     for name, color in (("dvd", "f0f0ee"), ("bluray", "1c1c1f"), ("wii", "2f6fd0"), ("switch", "e8344e"),
                                         ("3ds", "26262a"), ("ds", "d8a520"), ("gb-cart", "c8202c"), ("mega-cart", "e8e8e4"))])


def options_kernel() -> Image:
    def zoom(kernel: str) -> Image:
        img = box(warp_kernel=kernel, logos=False)
        img.crop(690, 540, width=130, height=130)
        img.reset_coords()
        img.sample(260, 260)
        return img
    return sheet([(k, note, zoom(k)) for k, note in (
        ("robidoux", "Default, most accurate"), ("catrom", "Sharpest"))], height=260)


def cover_check() -> Image:
    small = art()
    small.resize(90, 116)
    small.sample(240, 309)
    blurry = art()
    blurry.gaussian_blur(radius=0, sigma=12)
    wide = art()
    wide.crop(0, 180, width=726, height=430)
    wide.reset_coords()
    blank = Image(width=240, height=309, background=Color("#b8bec7"))
    return sheet([
        ("Good", "No message", art()), ("Small", "Fewer pixels than the box", small),
        ("Wrong shape", "The box stretches it", wide), ("Blurry", "No sharp edges", blurry),
        ("Blank", "One color", blank), ("Duplicate", "Same as a different file", art())],
        columns=6, width=215, height=277)


def game_files() -> Image:
    marquee = load(ASSETS / "marquee.webp")
    return sheet([
        ("iron-lion.webp", "covers/", art()), ("iron-lion.webp", "marquees/", marquee),
        ("iron-lion.webp", "converted/", box(logos=("game",)))], columns=3)


def spine_parts() -> Image:
    """The three logo spaces on the flat spine and on the box."""
    prof  = REGISTRY.get("arcade")
    geom, layout = prof.geometry, prof.layout
    logos = {n: load(ASSETS / f) for n, f in
             (("top_logo", "logo_top.png"), ("game_logo", "marquee.webp"), ("bottom_logo", "logo_bottom.png"))}
    strip = build_spine(art(), geom, layout, 20, 140, **logos)
    scale = 620 / strip.height
    strip.resize(round(strip.width * scale), 620)
    page = Image(width=1000, height=720, background=Color(_PAPER))
    left, top = 90, 40
    page.composite(strip, left=left, top=top)
    with Drawing() as draw:
        for slot in (layout.top, layout.game, layout.bottom):
            w, h   = slot.max_w * scale, slot.max_h * scale
            cx, cy = left + strip.width / 2, top + slot.center_y * scale
            line(draw, "#ff4f9a", [(cx - w / 2, cy - h / 2), (cx + w / 2, cy - h / 2), (cx + w / 2, cy + h / 2),
                                   (cx - w / 2, cy + h / 2), (cx - w / 2, cy - h / 2)])
            line(draw, _DIM, [(left + strip.width + 6, cy), (left + strip.width + 50, cy)], 2)
        draw(page)
    for name, note, slot in (("top", "assets/logo_top.png", layout.top),
                             ("game", "game logo, logo_game.png or title", layout.game),
                             ("bottom", "assets/logo_bottom.png", layout.bottom)):
        y = top + slot.center_y * scale
        write(page, left + strip.width + 60, y + 2, name, 32, align="left")
        write(page, left + strip.width + 60, y + 28, note, 22, _DIM, align="left")
    write(page, left + strip.width / 2, 700, "Flat spine", 30)
    img = fitted(box("arcade"), 420, 620)
    page.composite(img, left=560, top=40)
    write(page, 560 + img.width / 2, 700, "Finished box", 30)
    return page


def profile_points() -> Image:
    """The template of a profile with the corners of the spine and of the cover."""
    prof = REGISTRY.get("arcade")
    geom = prof.geometry
    checks = Image(width=geom.template_w, height=geom.template_h, background=Color("#cfd5dd"))
    checks.composite(load_template(prof), operator="over")
    scale = 760 / checks.height
    checks.resize(round(checks.width * scale), 760)
    page = Image(width=1000, height=860, background=Color(_PAPER))
    left, top = 220, 40
    page.composite(checks, left=left, top=top)
    for quad, color, name in ((geom.spine_quad, "#e6007e", "spine_quad"), (geom.cover_quad, "#0077ff", "cover_quad")):
        pts = [(left + x * scale, top + y * scale) for x, y in quad.as_list()]
        with Drawing() as draw:
            line(draw, color, [*pts, pts[0]], 4)
            draw.fill_color = Color(color)
            for x, y in pts:
                draw.circle((x, y), (x + 6, y))
            draw(page)
        side = name == "spine_quad"
        for label, (x, y), above in zip(("tl", "tr", "br", "bl"), pts, (True, True, False, False)):
            if side and label in ("tr", "br"):
                continue
            write(page, x + (-24 if label in ("tl", "bl") and side else 22 if side is False and label in ("tl", "bl") else 24),
                  y + (34 if above else -18), label, 30, color)
        write(page, 130 if side else 870, 420, name, 34, color)
        write(page, 130 if side else 870, 450, "4 corners", 24, _DIM)
    write(page, left + checks.width / 2, 840, f"template.png — {geom.template_w} × {geom.template_h} px", 30)
    return page


def steps() -> Image:
    """The layers of one box, in the sequence of the program."""
    prof = REGISTRY.get("mvs")
    geom, w, h = prof.geometry, prof.geometry.template_w, prof.geometry.template_h
    logo  = render_title("Iron Lion", prof.layout.game.max_h, prof.layout.game.max_w)
    strip = build_spine(art(), geom, prof.layout, 20, geom.spine_darken, logo, None, None)
    spine = warp(strip, w, h, geom.spine_quad.as_list())
    cover = art()
    face  = warp(cover, w, h, geom.cover_quad.as_list(),
                 fit_box(*cover.size, geom.cover_aspect or geom.cover_w / geom.cover_h, 1, "crop"))
    return sheet([
        ("1. Spine", "build_spine()", strip), ("2. Spine in position", "warp()", spine),
        ("3. Cover in position", "warp()", face), ("4. Template", "screen_over()", load_template(prof)),
        ("5. Shadow (option)", "add_ground()", box(logos=False, title="Iron Lion", shadow=True))],
        columns=5, width=230, height=330)


PICTURES = {
    "hero": hero, "profiles": profiles, "cartridges": cartridges, "discs": discs, "mix": mix, "gamepad": gamepad,
    "blur": options_blur, "darken": options_darken, "source": options_source,
    "fit": options_fit, "logos": options_logos, "spines": options_spines, "title": options_title, "ground": options_ground,
    "rgb": options_rgb, "plastic": plastic, "kernel": options_kernel, "check": cover_check, "files": game_files,
    "spine-parts": spine_parts, "profile-points": profile_points, "steps": steps,
}


def main(names: list[str]) -> int:
    if unknown := set(names) - set(PICTURES):
        print(f"Unknown pictures: {', '.join(sorted(unknown))}. Use: {', '.join(PICTURES)}", file=sys.stderr)
        return 1
    OUT.mkdir(parents=True, exist_ok=True)
    for name in names or PICTURES:
        with PICTURES[name]() as img:
            img.format, img.compression_quality = "webp", 88
            target = OUT / f"{name}.webp"
            target.write_bytes(img.make_blob())
            print(f"{target.relative_to(ROOT)}  {img.width}×{img.height}  {target.stat().st_size // 1024} KB")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
