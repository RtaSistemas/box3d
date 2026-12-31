"""
cli/main.py — Command-line interface
======================================
Entry point for all box3d CLI commands (render, mix, gamepad, check, profiles).

Path resolution and first-run bootstrap are handled by :mod:`cli.bootstrap`.
Shared utilities live in :mod:`cli.utils`.
"""

from __future__ import annotations

import argparse
import logging
import os
import re
import sys
from pathlib import Path
from typing import TYPE_CHECKING

from cli.bootstrap import (
    _DATA, _PROFILES,
    _bootstrap_data_dir, _bootstrap_instructions,
)
from cli.diagnostics import imagemagick_error, write_imagemagick_diagnostic
from cli.imagemagick import ensure_imagemagick
from cli.utils import auto_logo as _auto_logo, parse_rgb_str
from core.models   import (
    ART_MODES, Crop, CoverResult, GamepadOptions, MISSING_LOGO, MixOptions, OUTPUT_SIZES, PrepareOptions, Profile,
    RenderOptions, RenderSummary, WARP_KERNELS,
)
from core.registry import ProfileRegistry, ProfileError
from core.version  import __version__

if TYPE_CHECKING:   # it needs ImageMagick, which may not be there yet
    from core.pipeline import GamepadPipeline, MixPipeline, RenderPipeline

log = logging.getLogger("box3d.cli")


# ---------------------------------------------------------------------------
# CLI Parsers
# ---------------------------------------------------------------------------

def _workers_type(value: str) -> int:
    """argparse type for --workers: accepts a positive integer or 'auto'."""
    if value == "auto":
        return os.cpu_count() or 1
    try:
        n = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError(f"invalid workers value: '{value}'")
    if n < 1:
        raise argparse.ArgumentTypeError("--workers must be >= 1")
    return n


def _crop(value: str) -> Crop:
    try:
        left, top, right, bottom = (float(side) for side in value.split(","))
        return Crop(left, top, right, bottom)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"'{value}' is not four numbers with commas between them, or it cuts off "
                                         f"too much. Example: 3.3,3.5,3.3,3.5") from exc


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="box3d",
        description=f"box3d v{__version__} — makes 3D box pictures from flat game covers",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  box3d render -p mvs
  box3d render -p arcade -w 8 --plastic-color 2f6fd0
  box3d --profiles-dir ~/my-profiles render -p ps2
  box3d mix --box snes --cartridge snes-cart
  box3d gamepad --controller xbox360 --system "Super Nintendo" --cartridge snes-cart
  box3d render -p snes --subfolder snes
  box3d check -p mvs
  box3d prepare --folder covers --subfolder snes
  box3d archive --subfolder snes
  box3d profiles list

Put --profiles-dir, --verbose and --log-file before the command.
The program with windows is box3d-gui. It also has the profile editor.
"""
    )

    parser.add_argument(
        "--profiles-dir", default=str(_PROFILES),
        help="Folder with the profiles (default: profiles/ next to the program)",
    )
    parser.add_argument("--verbose", "-v", action="store_true",
                        help="Show more messages")
    parser.add_argument("--log-file", type=str, default=None,
                        help="Also write the messages to this file ('' = data/output/logs/box3d.log)")

    subparsers = parser.add_subparsers(dest="command", help="Commands")

    # --- Options of render and mix ---
    one = argparse.ArgumentParser(add_help=False)
    one.add_argument("--subfolder", metavar="NAME", default="",
                     help="Use only the covers in this subfolder of the covers folder, for example snes "
                          "(default: all covers)")
    shared = argparse.ArgumentParser(add_help=False, parents=[one])
    shared.add_argument("--input", "-i", type=str,
                        help="Folder with the covers (default: data/inputs/covers)")
    shared.add_argument("--marquees-dir", type=str,
                        help="Folder with the game logos (default: data/inputs/marquees)")
    shared.add_argument("--spines-dir", type=str,
                        help="Folder with pictures of complete spines, for boxes. A spine is used for the cover with "
                             "the same file name (default: data/inputs/spines)")
    shared.add_argument("--labels-dir", type=str,
                        help="Folder with real labels for cartridges. A label replaces the cover with the "
                             "same file name (default: data/inputs/labels)")
    shared.add_argument("--discs-dir", type=str,
                        help="Folder with the real art of discs. It replaces the cover with the "
                             "same file name (default: data/inputs/discs)")
    shared.add_argument("--blur-radius", "-b", type=int, default=20,
                        help="Blur of the spine background, 0-100 (default: 20)")
    shared.add_argument("--darken", "-d", type=int,
                        help="Dark layer on the spine background, 0-255 (default: set by the profile, usually 180)")
    shared.add_argument("--cover-fit", "-c", choices=["stretch", "fit", "crop"],
                        help="How the cover fills the front face (default: set by the profile)")
    shared.add_argument("--warp-kernel", choices=WARP_KERNELS,
                        default=WARP_KERNELS[0],
                        help="Filter for the perspective (default: robidoux, the most accurate; "
                             "catrom is the sharpest)")
    shared.add_argument("--template-opacity", type=float, default=1.0,
                        help="Strength of the box template, 0.0-1.0 (default: 1.0)")
    shared.add_argument("--no-logos", "-l", action="store_true",
                        help="Do not draw logos on the spine, the label or the disc")
    shared.add_argument("--no-game-logo", action="store_true",
                        help="Do not draw the game logo; keep the top and bottom logos")
    shared.add_argument("--no-fixed-logos", action="store_true",
                        help="Do not draw the top and bottom logos; keep the game logo")
    shared.add_argument("--art", choices=ART_MODES, default="picture",
                        help="What the spine, the label or the disc shows. picture: your picture from --spines-dir, "
                             "--labels-dir or --discs-dir, and \"logo\" for games without one. logo: the blurred cover "
                             "with the logo. cover: the cover itself, for cartridges and discs (default: picture)")
    shared.add_argument("--missing-logo", choices=MISSING_LOGO,
                        help="What a game without a marquee shows (default: the fallback logo of the profile; "
                             "a cartridge without one shows the title)")
    shared.add_argument("--spine-title", action="store_true",
                        help="Same as --missing-logo title")
    shared.add_argument("--title-names", type=str,
                        help="gamelist.xml or MAME DAT (XML) file with the full game names "
                             "(also sets --missing-logo title)")
    shared.add_argument("--title-font", type=str,
                        help="TTF or OTF font file for the title (also sets --missing-logo title)")
    shared.add_argument("--output-format", "-f", choices=["webp", "png"],
                        default="webp", help="File format of the pictures (default: webp)")
    shared.add_argument("--size", type=int, choices=OUTPUT_SIZES, default=OUTPUT_SIZES[0],
                        help="Width and height of the pictures, in percent. A smaller picture makes a smaller file "
                             "(default: 100)")
    shared.add_argument("--skip-existing", "-s", action="store_true",
                        help="Skip each cover that already has a picture in the output folder, "
                             "unless the cover, the marquee, the art, the screenshot or the setups file is newer")
    shared.add_argument("--workers", "-w", type=_workers_type, default=4,
                        help="Number of covers to render at the same time, or 'auto' for one per CPU core (default: 4)")
    shared.add_argument("--dry-run", action="store_true",
                        help="List the covers, but do not make pictures")
    shared.add_argument("--test", nargs="?", const="", metavar="GAME",
                        help="Render one cover to box3d-test.* in the output folder, then stop. Without GAME: "
                             "the first cover. With GAME: the cover with GAME in its file name")

    # --- Render ---
    render_p = subparsers.add_parser(
        "render", parents=[shared], help="Make a 3D box, a cartridge or a disc from each cover")
    render_p.add_argument("--profile", "-p", required=True,
                          help="Profile name. The profile sets the type: for example, snes makes boxes, "
                               "snes-cart makes cartridges and cd-disc makes discs (see: box3d profiles list)")
    render_p.add_argument("--output", "-o", type=str,
                          help="Output folder (default: data/output/3dboxes for boxes, "
                               "data/output/cartridges for cartridges, data/output/discs for discs)")
    render_p.add_argument("--rgb", "-R", type=str,
                          help="Color of a template without plastic, R,G,B from 0 to 5, for example 1.1,1.0,0.9 "
                               "(default: 1,1,1)")
    render_p.add_argument("--plastic-color", type=str, metavar="RRGGBB",
                          help="Color of the plastic of a case or a cartridge, or of the ring of a disc, for example c02020 "
                               "(default: set by the profile)")
    render_p.add_argument("--spine-source", choices=["left", "right", "center"],
                          help="Part of the cover that makes the spine background (default: set by the profile)")
    render_p.add_argument("--no-rotate", "-r", action="store_true",
                          help="Do not rotate the logos on the spine")
    render_p.add_argument("--no-spine", action="store_true",
                          help="Draw the box without the spine artwork")
    render_p.add_argument("--shadow", action="store_true",
                          help="Add a soft shadow on the ground (the picture becomes larger)")
    render_p.add_argument("--reflection", action="store_true",
                          help="Add a reflection below the box (the picture becomes larger)")
    render_p.add_argument("--top-logo",    type=str,
                          help="Picture for the top logo, in place of the logo from the profile")
    render_p.add_argument("--bottom-logo", type=str,
                          help="Picture for the bottom logo, in place of the logo from the profile")

    # --- Pieces of a mix or of a picture of the controls ---
    pieces = argparse.ArgumentParser(add_help=False)
    pieces.add_argument("--box", metavar="PROFILE", help="Profile of the box")
    media = pieces.add_mutually_exclusive_group()
    media.add_argument("--cartridge", metavar="PROFILE", help="Profile of the cartridge")
    media.add_argument("--disc", metavar="PROFILE", help="Profile of the disc")
    pieces.add_argument("--box-color", metavar="RRGGBB",
                        help="Color of the plastic of the box (default: set by the profile)")
    pieces.add_argument("--box-rgb", metavar="R,G,B",
                        help="Color of a box without plastic, from 0 to 5 each, for example 1.1,1.0,0.9 "
                             "(default: 1,1,1)")
    pieces.add_argument("--cartridge-color", metavar="RRGGBB",
                        help="Color of the plastic of the cartridge (default: set by the profile)")
    pieces.add_argument("--disc-color", metavar="RRGGBB",
                        help="Color of the ring of the disc (default: set by the profile)")

    # --- Mix ---
    mix_p = subparsers.add_parser(
        "mix", parents=[shared, pieces],
        help="Make one picture for each game: its box, its cartridge or disc, its marquee and a screenshot")
    mix_p.add_argument("--output", "-o", type=str,
                       help="Output folder (default: data/output/mixes)")
    mix_p.add_argument("--screenshots-dir", type=str,
                       help="Folder with the screenshots. A screenshot has the same file name as the cover "
                            "(default: data/inputs/screenshots)")
    mix_p.add_argument("--no-marquee", action="store_true",
                       help="Leave out the marquee; the pieces keep their logos")
    mix_p.add_argument("--no-screenshot", action="store_true",
                       help="Leave out the screenshot; the pieces go to the center")
    mix_p.add_argument("--no-shadow", action="store_true",
                       help="Do not draw a shadow behind the pieces")
    mix_p.add_argument("--no-frame", action="store_true",
                       help="Do not draw a frame around the screenshot")

    # --- Gamepad ---
    gamepad_p = subparsers.add_parser(
        "gamepad", parents=[shared, pieces],
        help="Make one picture for each game with what each button of a gamepad does")
    gamepad_p.add_argument("--controller", "-p", required=True, metavar="NAME",
                           help="Drawing of the gamepad: xbox360, ps4, 8bitdo-pro3, 8bitdo-m30 or arcade-stick "
                                "(see: box3d profiles list)")
    gamepad_p.add_argument("--system", default="", metavar="NAME",
                           help="Name of the system, for example \"Super Nintendo\". It selects the lines of the "
                                "setups file and is in the corner of the picture")
    gamepad_p.add_argument("--setups", type=str, metavar="FILE",
                           help="CSV file with the action of each button: one line for each game, and one line without "
                                "a game for all other games of the system (default: data/inputs/setups.csv)")
    gamepad_p.add_argument("--output", "-o", type=str,
                           help="Output folder (default: data/output/gamepads)")
    gamepad_p.add_argument("--no-marquee", action="store_true",
                           help="Leave out the marquee and the title")
    gamepad_p.add_argument("--no-hotkeys", action="store_true",
                           help="Leave out the hotkeys. They are in hotkeys.csv, beside the setups file")

    # --- Check ---
    check_p = subparsers.add_parser(
        "check", parents=[one], help="Find covers that give a bad result: small, wrong shape, blurry, blank, "
                      "unreadable or duplicate")
    check_p.add_argument("--profile", "-p", required=True,
                         help="Profile for the covers (sets the size that they need)")
    check_p.add_argument("--input", "-i", type=str,
                         help="Folder with the covers (default: data/inputs/covers)")
    check_p.add_argument("--workers", "-w", type=_workers_type, default=4,
                         help="Number of covers to read at the same time, or 'auto' for one per CPU core (default: 4)")
    check_p.add_argument("--copy-small", type=Path, metavar="DIR",
                         help="Copy the small covers to DIR. Then you can enlarge them with a different program. "
                              "Files that are already in DIR do not change")

    # --- Prepare ---
    prepare_p = subparsers.add_parser(
        "prepare", help="Make your images smaller: convert them to WebP, and cut the same part off all of them")
    prepare_p.add_argument("--folder", choices=("covers", "marquees", "spines"), required=True,
                           help="Which images to change")
    prepare_p.add_argument("--subfolder", metavar="NAME", default="",
                           help="Only the images in this subfolder of the folder, for example snes")
    prepare_p.add_argument("--inputs", type=Path, metavar="DIR", default=_DATA / "inputs",
                           help="Folder with covers, marquees and spines (default: data/inputs)")
    prepare_p.add_argument("--crop", type=_crop, metavar="L,T,R,B", default=Crop(),
                           help="Percent to cut off the left, the top, the right and the bottom of each image, "
                                "for example 3.3,3.5,3.3,3.5")
    prepare_p.add_argument("--no-convert", action="store_true",
                           help="Only crop: each file keeps its format")
    prepare_p.add_argument("--workers", "-w", type=_workers_type, default=4, metavar="N|auto",
                           help="Number of images at the same time (default: 4)")
    prepare_p.add_argument("--yes", action="store_true",
                           help="Replace the files. Without this option, the command only shows what it finds")

    # --- Archive ---
    archive_p = subparsers.add_parser(
        "archive", help="Put all files of one subfolder in a ZIP file and delete them: your covers and other files, "
                        "and the finished pictures")
    archive_p.add_argument("--subfolder", metavar="NAME", required=True,
                           help="Subfolder of the covers folder, for example snes. box3d takes the subfolder with this "
                                "name from each folder in --inputs and --outputs")
    archive_p.add_argument("--inputs", type=Path, metavar="DIR", default=_DATA / "inputs",
                           help="Folder with covers, marquees, spines, labels, discs and screenshots "
                                "(default: data/inputs)")
    archive_p.add_argument("--outputs", type=Path, metavar="DIR", default=_DATA / "output",
                           help="Folder with 3dboxes, cartridges, discs, mixes and gamepads. The ZIP file goes to "
                                "archives in this folder (default: data/output)")
    archive_p.add_argument("--yes", action="store_true",
                           help="Make the ZIP file and delete the files. Without this option, the command only shows "
                                "what it finds")

    # --- Profiles ---
    prof_p = subparsers.add_parser("profiles", help="List or examine the profiles")
    prof_p.add_argument("profiles_cmd", choices=["list", "validate"],
                        help="list: show the profiles. validate: find the profiles that have a problem")

    return parser


# ---------------------------------------------------------------------------
# Logging Setup
# ---------------------------------------------------------------------------

def _setup_logging(verbose: bool, log_file: str | None) -> None:
    root_log = logging.getLogger("box3d")
    root_log.setLevel(logging.DEBUG if verbose else logging.INFO)

    fmt = logging.Formatter("%(levelname)-8s | %(name)-14s | %(message)s")

    ch = logging.StreamHandler()
    ch.setLevel(logging.DEBUG if verbose else logging.INFO)
    ch.setFormatter(fmt)
    root_log.addHandler(ch)

    if log_file is not None:
        path = (
            _DATA / "output" / "logs" / "box3d.log"
            if log_file == ""
            else Path(log_file)
        )
        path.parent.mkdir(parents=True, exist_ok=True)
        fh = logging.FileHandler(path, encoding="utf-8")
        fh.setLevel(logging.DEBUG)
        fh.setFormatter(fmt)
        root_log.addHandler(fh)


# ---------------------------------------------------------------------------
# Command Handlers
# ---------------------------------------------------------------------------

def print_summary(report: RenderSummary, output_dir: Path) -> None:
    """Print the render summary to the terminal."""
    processed = report.succeeded + report.failed
    log.info("-" * 62)
    log.info("SUMMARY")
    log.info("  Total     : %d", report.total)
    log.info("  Succeeded : %d", report.succeeded)
    log.info("  Skipped   : %d", report.skipped)
    log.info("  Errors    : %d", report.failed)
    log.info("  Dry-run   : %d", report.dry)
    if report.breaker_tripped:
        log.info("  Stopped   : too many errors")
    log.info("  Time      : %.2fs  (~%.2fs/image processed)",
             report.elapsed_time, report.elapsed_time / max(processed, 1))
    log.info("  Output    : %s", output_dir)
    log.info("-" * 62)
    if report.failed:
        log.warning("%d error(s) — the messages above show the causes", report.failed)


# Options for only one type of profile: attribute of the arguments → option
_ONLY_FOR = {
    "box":       {"spine_source": "--spine-source", "no_spine": "--no-spine", "no_rotate": "--no-rotate",
                  "spines_dir": "--spines-dir"},
    "cartridge": {"labels_dir": "--labels-dir"},
    "disc":      {"discs_dir": "--discs-dir"},
}

# Default folder of each type in data/output
_OUTPUT = {"box": "3dboxes", "cartridge": "cartridges", "disc": "discs"}


def _bad_option(args: argparse.Namespace, covers_dir: Path) -> str | None:
    """What is wrong with the options that render and mix share."""
    if not covers_dir.exists():
        return (f"Input directory not found: {covers_dir}\n"
                "Put your covers in this folder, or set a different folder with --input.")
    if problem := _bad_subfolder(args, covers_dir):
        return problem
    if args.darken is not None and not (0 <= args.darken <= 255):
        return f"--darken {args.darken} is out of bounds (0-255)."
    if not (0 <= args.blur_radius <= 100):
        return f"--blur-radius {args.blur_radius} is out of bounds (0-100)."
    if not (0.0 <= args.template_opacity <= 1.0):
        return f"--template-opacity {args.template_opacity:.2f} is out of bounds (0.0-1.0)."
    return None


def _bad_subfolder(args: argparse.Namespace, covers_dir: Path) -> str | None:
    """Give --subfolder the name that it has on the disk.  Returns what is wrong with it."""
    from core.pipeline import find_subfolder

    if args.subfolder:
        try:
            args.subfolder = find_subfolder(covers_dir, args.subfolder)
        except ValueError as exc:
            return str(exc)
    return None


def _plastic(text: str | None, option: str) -> str | None:
    """The color ``#rrggbb`` of an option.  Raises ``ValueError`` when it is not a color."""
    if not text:
        return None
    color = f"#{text.lstrip('#')}"
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
        raise ValueError(f"{option} {text} is not a color. Example: c02020")
    return color


def _shared_options(args: argparse.Namespace) -> dict:
    """The ``RenderOptions`` that render and mix share."""
    return dict(
        blur_radius      = args.blur_radius,
        darken_alpha     = args.darken,
        template_opacity = args.template_opacity,
        cover_fit        = args.cover_fit,
        warp_kernel      = args.warp_kernel,
        art              = args.art,
        missing_logo     = args.missing_logo or (
            "title" if args.spine_title or args.title_font or args.title_names else None),
        title_font       = Path(args.title_font) if args.title_font else None,
        title_names      = Path(args.title_names) if args.title_names else None,
        output_format    = args.output_format,
        output_size      = args.size,
        skip_existing    = args.skip_existing,
        workers          = max(1, args.workers),
        dry_run          = args.dry_run,
    )


def _pipeline(
    args: argparse.Namespace, profile: Profile, covers_dir: Path, output_dir: Path,
    options: RenderOptions, logos: dict[str, str | None],
) -> RenderPipeline:
    """The work for one profile.  *logos*: files that replace the top and the bottom logo."""
    from core.pipeline import RenderPipeline

    own_art, folder = {"box":       (args.spines_dir, "spines"),
                       "cartridge": (args.labels_dir, "labels"),
                       "disc":      (args.discs_dir,  "discs")}[profile.kind]
    fixed = not (args.no_logos or args.no_fixed_logos)
    return RenderPipeline(
        profile        = profile,
        covers_dir     = covers_dir,
        output_dir     = output_dir,
        options        = options,
        logo_paths     = {slot: (Path(own) if own else _auto_logo(profile.root / "assets", f"logo_{slot}"))
                          if fixed else None for slot, own in logos.items()},
        marquees_dir   = _marquees_dir(args),
        art_dir        = Path(own_art) if own_art else _DATA / "inputs" / folder,
        no_logos       = args.no_logos,
        no_game_logo   = args.no_game_logo,
        no_fixed_logos = args.no_fixed_logos,
        subfolder      = args.subfolder,
    )


def _marquees_dir(args: argparse.Namespace) -> Path:
    return Path(args.marquees_dir) if args.marquees_dir else _DATA / "inputs" / "marquees"


def _input_folders(args: argparse.Namespace) -> dict[str, Path]:
    """All folders with files of the user, also those that the command does not read."""
    return {name: Path(getattr(args, f"{name}_dir", None) or _DATA / "inputs" / name)
            for name in ("marquees", "spines", "labels", "discs", "screenshots")}


def cmd_render(args: argparse.Namespace, registry: ProfileRegistry) -> int:
    try:
        profile = registry.get(args.profile)
    except KeyError as exc:
        log.error("%s", exc)
        return 1

    covers_dir = Path(args.input)  if args.input  else _DATA / "inputs"  / "covers"
    output_dir = Path(args.output) if args.output else (
        _DATA / "output" / _OUTPUT[profile.kind])

    for kind, options_of_kind in _ONLY_FOR.items():
        wrong = [option for name, option in options_of_kind.items() if getattr(args, name, None)]
        if wrong and kind != profile.kind:
            log.error("The profile %s is a %s. These options are only for a %s: %s",
                      profile.name, profile.kind, kind, ", ".join(wrong))
            return 1
    if args.art == "cover" and profile.kind == "box":
        log.error("--art cover is only for a cartridge or a disc. For a box without a picture on the spine, use --no-spine.")
        return 1

    if problem := _bad_option(args, covers_dir):
        log.error("%s", problem)
        return 1

    rgb_matrix = parse_rgb_str(args.rgb) if args.rgb else None
    try:
        plastic = _plastic(args.plastic_color, "--plastic-color")
    except ValueError as exc:
        log.error("%s", exc)
        return 1

    if args.rgb and not rgb_matrix:
        log.error("Invalid RGB matrix format: %s", args.rgb)
        return 1

    options = RenderOptions(
        **_shared_options(args),
        rgb_matrix    = rgb_matrix,
        plastic_color = plastic,
        spine_source  = args.spine_source,
        no_rotate     = args.no_rotate,
        no_spine      = args.no_spine,
        shadow        = args.shadow,
        reflection    = args.reflection,
    )
    return _run(args, _pipeline(args, profile, covers_dir, output_dir, options,
                                {"top": args.top_logo, "bottom": args.bottom_logo}))


def _pieces(args: argparse.Namespace, registry: ProfileRegistry, covers_dir: Path, output_dir: Path) -> list[RenderPipeline]:
    """The box, the cartridge and the disc of the options.  Raises ``KeyError`` or ``ValueError`` for a wrong option."""
    chosen = {kind: name for kind in ("box", "cartridge", "disc") if (name := getattr(args, kind))}
    pieces = []
    for kind in ("box", "cartridge", "disc"):
        if getattr(args, f"{kind}_color") and kind not in chosen:
            raise ValueError(f"--{kind}-color needs --{kind}")
    if args.box_rgb and not args.box:
        raise ValueError("--box-rgb needs --box")
    if args.box_rgb and not parse_rgb_str(args.box_rgb):
        raise ValueError(f"--box-rgb {args.box_rgb} is not a color. Example: 1.1,1.0,0.9")
    for kind, name in chosen.items():
        profile = registry.get(name)
        if profile.kind != kind:
            raise ValueError(f"--{kind} {name}: this profile is a {profile.kind}. Use --{profile.kind}.")
        color   = _plastic(getattr(args, f"{kind}_color"), f"--{kind}-color")
        if color and not profile.geometry.plastic_color:
            raise ValueError(f"--{kind}-color: the profile {name} has no plastic_color"
                             + (". Use --box-rgb." if kind == "box" else ""))
        rgb     = args.box_rgb if kind == "box" else None
        if rgb and profile.geometry.plastic_color:
            raise ValueError(f"--box-rgb: the profile {name} has a plastic_color. Use --box-color.")
        options = RenderOptions(**_shared_options(args), plastic_color=color,
                                rgb_matrix=parse_rgb_str(rgb) if rgb else None)
        pieces.append(_pipeline(args, profile, covers_dir, output_dir, options,
                                {"top": None, "bottom": None}))
    return pieces


def cmd_mix(args: argparse.Namespace, registry: ProfileRegistry) -> int:
    covers_dir = Path(args.input)  if args.input  else _DATA / "inputs" / "covers"
    output_dir = Path(args.output) if args.output else _DATA / "output" / "mixes"

    if not (args.box or args.cartridge or args.disc):
        log.error("Give the profile of the box, the cartridge or the disc: --box, --cartridge or --disc.")
        return 1
    if problem := _bad_option(args, covers_dir):
        log.error("%s", problem)
        return 1

    from core.pipeline import MixPipeline
    try:
        pieces = _pieces(args, registry, covers_dir, output_dir)
    except (KeyError, ValueError) as exc:
        log.error("%s", exc.args[0])
        return 1

    screenshots = Path(args.screenshots_dir) if args.screenshots_dir else _DATA / "inputs" / "screenshots"
    return _run(args, MixPipeline(
        pieces          = pieces,
        covers_dir      = covers_dir,
        output_dir      = output_dir,
        options         = MixOptions(
            shadow        = not args.no_shadow,
            frame         = not args.no_frame,
            output_format = args.output_format,
            output_size   = args.size,
            skip_existing = args.skip_existing,
            workers       = max(1, args.workers),
            dry_run       = args.dry_run,
        ),
        marquees_dir    = None if args.no_marquee else _marquees_dir(args),
        screenshots_dir = None if args.no_screenshot else screenshots,
        subfolder       = args.subfolder,
    ))


def cmd_gamepad(args: argparse.Namespace, registry: ProfileRegistry) -> int:
    covers_dir = Path(args.input)  if args.input  else _DATA / "inputs" / "covers"
    output_dir = Path(args.output) if args.output else _DATA / "output" / "gamepads"
    setups     = Path(args.setups) if args.setups else _DATA / "inputs" / "setups.csv"

    from core.pipeline import GamepadPipeline, read_hotkeys, read_setups
    try:
        if args.controller not in registry.gamepads:
            raise ValueError(f"Gamepad {args.controller!r} not found.  Available: {sorted(registry.gamepads)}")
        if problem := _bad_option(args, covers_dir):
            raise ValueError(problem)
        if not setups.is_file():
            raise ValueError(f"Setups file not found: {setups}\n"
                             "Write the setups in the Gamepad tab of box3d-gui, or in a CSV file. The guide shows the columns.")
        pieces = _pieces(args, registry, covers_dir, output_dir)
        if len(pieces) > 1:
            raise ValueError("The picture has space for one piece: --box, --cartridge or --disc.")
        found   = read_setups(setups)
        hotkeys = [] if args.no_hotkeys else read_hotkeys(setups)
    except (KeyError, OSError, ValueError) as exc:
        log.error("%s", exc.args[0] if isinstance(exc, KeyError) else exc)
        return 1

    return _run(args, GamepadPipeline(
        gamepad      = registry.gamepads[args.controller],
        setups       = found,
        covers_dir   = covers_dir,
        output_dir   = output_dir,
        options      = GamepadOptions(
            system        = args.system.strip(),
            title_names   = Path(args.title_names) if args.title_names else None,
            title_font    = Path(args.title_font) if args.title_font else None,
            output_format = args.output_format,
            output_size   = args.size,
            skip_existing = args.skip_existing,
            workers       = max(1, args.workers),
            dry_run       = args.dry_run,
        ),
        piece        = pieces[0] if pieces else None,
        marquees_dir = None if args.no_marquee else _marquees_dir(args),
        hotkeys      = hotkeys,
        setups_file  = setups,
        subfolder    = args.subfolder,
    ))


def _run(args: argparse.Namespace, pipeline: RenderPipeline | MixPipeline | GamepadPipeline) -> int:
    """Render one cover (--test) or all of them.  Returns the exit code."""
    from core.pipeline import write_atomic

    output_dir = pipeline.output_dir
    if names := pipeline.replaces(_input_folders(args)):
        log.error("The output directory is in the directory of the %s: the new pictures would replace these files. "
                  "Choose a different --output: %s", " and ".join(names), output_dir)
        return 1
    if args.test is not None:
        target = output_dir / f"box3d-test.{args.output_format}"
        try:
            cover, data = pipeline.render_test(args.test)
            output_dir.mkdir(parents=True, exist_ok=True)
            write_atomic(target, data, f"{target.name}.tmp")
        except Exception as exc:
            log.error("Test failed: %s", exc)
            return 1
        log.info("Test of %s: %s", cover, target)
        return 0

    _progress_shown = False

    def _on_progress(done: int, total: int, result: CoverResult) -> None:
        nonlocal _progress_shown
        _progress_shown = True
        pct = int(done / total * 100)
        # The cursor goes back, so the next message replaces this line.
        print(f"  Progress: {done}/{total}  [{pct:3d}%]\r", end="", flush=True)

    report = pipeline.run(on_progress=_on_progress)

    if _progress_shown:
        print()  # keep the last progress line

    print_summary(report, output_dir)
    for error in report.errors:
        if not report.failed:   # the batch never started
            log.error("%s", error)
    return 1 if report.errors or report.failed else 0


def cmd_check(args: argparse.Namespace, registry: ProfileRegistry) -> int:
    """Print the pre-batch report.  Exit code 1 when there is something to look at."""
    try:
        profile = registry.get(args.profile)
    except KeyError as exc:
        log.error("%s", exc)
        return 1

    covers_dir = Path(args.input) if args.input else _DATA / "inputs" / "covers"
    if not covers_dir.is_dir():
        log.error("Input directory not found: %s", covers_dir)
        return 1
    if problem := _bad_subfolder(args, covers_dir):
        log.error("%s", problem)
        return 1

    from core.pipeline import check_covers
    try:
        report = check_covers(
            covers_dir, profile, workers=max(1, args.workers), copy_small=args.copy_small,
            subfolder=args.subfolder,
            on_progress=lambda done, total: print(
                f"\r  Checking: {done}/{total}", end="" if done < total else "\n",
                file=sys.stderr, flush=True),
        )
    except (ValueError, OSError) as exc:
        log.error("%s", exc)
        return 1
    print("\n".join(report.lines()))
    return 0 if report.clean else 1


def cmd_prepare(args: argparse.Namespace) -> int:
    from core.pipeline import plan_prepare, prepare_images

    options = PrepareOptions(convert=not args.no_convert, crop=args.crop)
    if not options.convert and not options.crop:
        log.error("--no-convert needs --crop: there is nothing to do")
        return 1
    try:
        plan = plan_prepare(args.inputs / args.folder, args.subfolder)
    except (OSError, ValueError) as exc:
        log.error("%s", exc)
        return 1
    chosen = plan.chosen(options)
    print(f"  Images in {plan.folder / args.subfolder}: {len(plan.files)}, {plan.size / 1e6:.1f} MB\n"
          f"  To change: {len(chosen)}")
    if plan.linked:
        print(f"  Behind a link, not changed: {len(plan.linked)}")
    if plan.twins:
        print(f"  Two files with the same name, not changed: {', '.join(p.name for p in plan.twins)}")
    if not chosen:
        print("There is nothing to do.")
        return 0
    if not args.yes:
        print("Nothing changed. To replace these files, add --yes. You cannot undo it.")
        return 0
    report = prepare_images(plan, options, args.workers, on_progress=lambda done, total: print(
        f"\r  Prepare: {done}/{total}", end="" if done < total else "\n", file=sys.stderr, flush=True))
    print(f"Ready: {report.changed} file(s), {report.before / 1e6:.1f} MB before, {report.after / 1e6:.1f} MB now")
    if report.kept:
        print(f"Not changed, because WebP is not smaller: {report.kept}")
    for problem in report.problems:
        log.error("Not changed: %s", problem)
    return 1 if report.problems else 0


def cmd_archive(args: argparse.Namespace) -> int:
    from core.pipeline import make_archive, plan_archive

    try:
        plan = plan_archive(
            args.subfolder,
            {name: args.inputs / name for name in ("covers", "marquees", "spines", "labels", "discs", "screenshots")},
            {name: args.outputs / name for name in (*_OUTPUT.values(), "mixes", "gamepads")},
            args.outputs / "archives")
        for title, top in (("Your files", "inputs"), ("Finished pictures", "output")):
            names, number, size = plan.group(top)
            print(f"  {title:<18}: {number} file(s), {size / 1e6:.1f} MB  ({', '.join(names) or 'none'})")
        for folder in plan.outside(_DATA):
            print(f"  Outside the box3d folder, deleted too: {folder}")
        for folder in plan.kept:
            print(f"  Behind a link, copied but not deleted: {folder}")
        if not args.yes:
            print(f"Nothing changed. To put these files in {plan.folder} and delete them, add --yes.")
            return 0
        report = make_archive(plan, on_progress=lambda done, total: print(
            f"\r  Archive: {int(done / total * 100):3d}%", end="" if done < total else "\n", file=sys.stderr, flush=True))
    except (OSError, ValueError) as exc:
        log.error("%s", exc)
        return 1
    print(f"Archive: {report.path}  ({len(plan.files)} file(s), {report.size / 1e6:.1f} MB)\n"
          f"Deleted: {report.deleted} file(s)")
    for problem in report.problems:
        log.error("Not deleted: %s", problem)
    return 1 if report.problems else 0


def cmd_profiles_list(registry: ProfileRegistry) -> int:
    for kind, title in (("box", "3D boxes"), ("cartridge", "Cartridges"), ("disc", "Discs")):
        print(f"\n{title}:")
        for name in registry.names(kind):
            prof = registry.get(name)
            print(f"  - {name:<12} ({prof.geometry.template_w}x{prof.geometry.template_h})"
                  f"  template: {prof.template_path}")
    print("\nGamepads:")
    for name, gamepad in registry.gamepads.items():
        print(f"  - {name:<12} ({gamepad.title})  drawing: {gamepad.picture()}")
    print()
    return 0


def cmd_profiles_validate(registry: ProfileRegistry) -> int:
    """Report every profile that cannot be used or whose template does not fit."""
    from core.pipeline import template_problem
    problems = dict(registry.skipped)
    for prof in registry.all():
        if problem := template_problem(prof):
            problems[prof.name] = problem
        else:
            log.info("  [%s] OK", prof.name)

    for name, problem in problems.items():
        log.error("  [%s] %s", name, problem)
    if problems:
        log.error("Validation FAILED: %d profile(s) with problems.", len(problems))
        return 1
    log.info("All %d profile(s) passed validation.", len(registry))
    return 0


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def _check_imagemagick(*, required: bool) -> None:
    """Write the startup diagnostic; exit when rendering needs a missing ImageMagick."""
    if required:
        ensure_imagemagick()
    report = write_imagemagick_diagnostic(_DATA / "output" / "logs")
    if required and (problem := imagemagick_error()):
        log.error("%s\nDiagnostic report: %s", problem, report)
        sys.exit(1)


def main() -> None:
    # A redirected output on Windows may not have the symbols of the reports.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")

    _bootstrap_data_dir()
    _bootstrap_instructions()

    parser = build_parser()
    args   = parser.parse_args()

    if getattr(args, "command", None) is None:
        parser.print_help()
        sys.exit(0)

    _setup_logging(args.verbose, args.log_file)
    _check_imagemagick(required=args.command in ("render", "mix", "gamepad", "check", "prepare", "archive")
                       or getattr(args, "profiles_cmd", None) == "validate")

    registry = None
    if args.command in ("render", "mix", "gamepad", "check", "profiles"):
        try:
            registry = ProfileRegistry(args.profiles_dir).load()
        except ProfileError as exc:
            log.error("Cannot load profiles: %s", exc)
            sys.exit(1)

    if args.command == "render":
        sys.exit(cmd_render(args, registry))

    elif args.command == "mix":
        sys.exit(cmd_mix(args, registry))

    elif args.command == "gamepad":
        sys.exit(cmd_gamepad(args, registry))

    elif args.command == "check":
        sys.exit(cmd_check(args, registry))

    elif args.command == "prepare":
        sys.exit(cmd_prepare(args))

    elif args.command == "archive":
        sys.exit(cmd_archive(args))

    elif args.command == "profiles":
        if args.profiles_cmd == "list":
            sys.exit(cmd_profiles_list(registry))
        elif args.profiles_cmd == "validate":
            sys.exit(cmd_profiles_validate(registry))


if __name__ == "__main__":
    main()
