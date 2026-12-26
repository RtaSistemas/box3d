"""
cli/main.py — Command-line interface
======================================
Entry point for all box3d CLI commands (render, check, profiles).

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

from cli.bootstrap import (
    _DATA, _PROFILES,
    _bootstrap_data_dir, _bootstrap_instructions,
)
from cli.diagnostics import imagemagick_error, write_imagemagick_diagnostic
from cli.imagemagick import ensure_imagemagick
from cli.utils import auto_logo as _auto_logo, parse_rgb_str
from core.models   import CoverResult, RenderOptions, RenderSummary, WARP_KERNELS
from core.registry import ProfileRegistry, ProfileError
from core.version  import __version__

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


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="box3d",
        description=f"box3d v{__version__} — makes 3D box pictures from flat game covers",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  box3d render -p mvs
  box3d render -p arcade -w 8 --rgb 1.1,1.0,0.9
  box3d --profiles-dir ~/my-profiles render -p ps2
  box3d check -p mvs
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

    # --- Render ---
    render_p = subparsers.add_parser("render", help="Make a 3D box, a cartridge or a disc from each cover")
    render_p.add_argument("--profile", "-p", required=True,
                          help="Profile name. The profile sets the type: for example, snes makes boxes, "
                               "snes-cart makes cartridges and cd-disc makes discs (see: box3d profiles list)")
    render_p.add_argument("--input", "-i", type=str,
                          help="Folder with the covers (default: data/inputs/covers)")
    render_p.add_argument("--output", "-o", type=str,
                          help="Output folder (default: data/output/converted for boxes, "
                               "data/output/cartridges for cartridges, data/output/discs for discs)")
    render_p.add_argument("--blur-radius", "-b", type=int, default=20,
                          help="Blur of the spine background, 0-100 (default: 20)")
    render_p.add_argument("--darken", "-d", type=int,
                          help="Dark layer on the spine background, 0-255 (default: set by the profile, usually 180)")
    render_p.add_argument("--rgb", "-R", type=str,
                          help="Color of a template without plastic, R,G,B from 0 to 5, for example 1.1,1.0,0.9 "
                               "(default: 1,1,1)")
    render_p.add_argument("--plastic-color", type=str, metavar="RRGGBB",
                          help="Color of the plastic of a case or a cartridge, or of the ring of a disc, for example c02020 "
                               "(default: set by the profile)")
    render_p.add_argument("--spine-source", choices=["left", "right", "center"],
                          help="Part of the cover that makes the spine background (default: set by the profile)")
    render_p.add_argument("--cover-fit", "-c", choices=["stretch", "fit", "crop"],
                          help="How the cover fills the front face (default: set by the profile)")
    render_p.add_argument("--warp-kernel", choices=WARP_KERNELS,
                          default=WARP_KERNELS[0],
                          help="Filter for the perspective (default: robidoux, the most accurate; "
                               "catrom is the sharpest)")
    render_p.add_argument("--template-opacity", type=float, default=1.0,
                          help="Strength of the box template, 0.0-1.0 (default: 1.0)")
    render_p.add_argument("--no-rotate", "-r", action="store_true",
                          help="Do not rotate the logos on the spine")
    render_p.add_argument("--no-spine", action="store_true",
                          help="Draw the box without the spine artwork")
    render_p.add_argument("--shadow", action="store_true",
                          help="Add a soft shadow on the ground (the picture becomes larger)")
    render_p.add_argument("--reflection", action="store_true",
                          help="Add a reflection below the box (the picture becomes larger)")
    render_p.add_argument("--no-logos", "-l", action="store_true",
                          help="Do not draw logos on the spine, the label or the disc")
    render_p.add_argument("--no-game-logo", action="store_true",
                          help="Do not draw the game logo; keep the top and bottom logos")
    render_p.add_argument("--no-fixed-logos", action="store_true",
                          help="Do not draw the top and bottom logos; keep the game logo")
    render_p.add_argument("--spine-title", action="store_true",
                          help="Write the game title on a spine or a disc that has no game logo (cartridges always do)")
    render_p.add_argument("--title-names", type=str,
                          help="gamelist.xml or MAME DAT (XML) file with the full game names "
                               "(also sets --spine-title)")
    render_p.add_argument("--title-font", type=str,
                          help="TTF or OTF font file for the title (also sets --spine-title)")
    render_p.add_argument("--top-logo",    type=str,
                          help="Picture for the top logo, in place of the logo from the profile")
    render_p.add_argument("--bottom-logo", type=str,
                          help="Picture for the bottom logo, in place of the logo from the profile")
    render_p.add_argument("--marquees-dir", type=str,
                          help="Folder with the game logos (default: data/inputs/marquees)")
    render_p.add_argument("--labels-dir", type=str,
                          help="Folder with real labels for cartridges. A label replaces the cover with the "
                               "same file name (default: data/inputs/labels)")
    render_p.add_argument("--discs-dir", type=str,
                          help="Folder with the real art of discs. It replaces the cover with the "
                               "same file name (default: data/inputs/discs)")
    render_p.add_argument("--output-format", "-f", choices=["webp", "png"],
                          default="webp", help="File format of the boxes (default: webp)")
    render_p.add_argument("--skip-existing", "-s", action="store_true",
                          help="Skip each cover that already has a box in the output folder")
    render_p.add_argument("--workers", "-w", type=_workers_type, default=4,
                          help="Number of covers to render at the same time, or 'auto' for one per CPU core (default: 4)")
    render_p.add_argument("--dry-run", action="store_true",
                          help="List the covers, but do not make boxes")
    render_p.add_argument("--test", nargs="?", const="", metavar="GAME",
                          help="Render one cover to box3d-test.* in the output folder, then stop. Without GAME: "
                               "the first cover. With GAME: the cover with GAME in its file name")

    # --- Check ---
    check_p = subparsers.add_parser(
        "check", help="Find covers that give a bad result: small, wrong shape, blurry, blank, "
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
                  "no_fixed_logos": "--no-fixed-logos", "top_logo": "--top-logo", "bottom_logo": "--bottom-logo"},
    "cartridge": {"labels_dir": "--labels-dir"},
    "disc":      {"discs_dir": "--discs-dir"},
}

# Default folder of each type in data/output
_OUTPUT = {"box": "converted", "cartridge": "cartridges", "disc": "discs"}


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

    if not covers_dir.exists():
        log.error("Input directory not found: %s", covers_dir)
        log.error("Put your covers in this folder, or set a different folder with --input.")
        return 1

    if args.darken is not None and not (0 <= args.darken <= 255):
        log.error("--darken %d is out of bounds (0-255).", args.darken)
        return 1

    if not (0 <= args.blur_radius <= 100):
        log.error("--blur-radius %d is out of bounds (0-100).", args.blur_radius)
        return 1

    if not (0.0 <= args.template_opacity <= 1.0):
        log.error("--template-opacity %.2f is out of bounds (0.0-1.0).", args.template_opacity)
        return 1

    rgb_matrix = parse_rgb_str(args.rgb) if args.rgb else None
    plastic = f"#{args.plastic_color.lstrip('#')}" if args.plastic_color else None
    if plastic and not re.fullmatch(r"#[0-9a-fA-F]{6}", plastic):
        log.error("--plastic-color %s is not a color. Example: c02020", args.plastic_color)
        return 1

    if args.rgb and not rgb_matrix:
        log.error("Invalid RGB matrix format: %s", args.rgb)
        return 1

    logo_paths: dict[str, Path | None] = {"top": None, "bottom": None}
    if not (args.no_logos or args.no_fixed_logos):
        logo_paths["top"] = (
            Path(args.top_logo)    if args.top_logo
            else _auto_logo(profile.root / "assets", "logo_top")
        )
        logo_paths["bottom"] = (
            Path(args.bottom_logo) if args.bottom_logo
            else _auto_logo(profile.root / "assets", "logo_bottom")
        )

    marquees_dir = (
        Path(args.marquees_dir) if args.marquees_dir
        else _DATA / "inputs" / "marquees"
    )

    options = RenderOptions(
        blur_radius      = args.blur_radius,
        darken_alpha     = args.darken,
        rgb_matrix       = rgb_matrix,
        plastic_color    = plastic,
        template_opacity = args.template_opacity,
        cover_fit        = args.cover_fit,
        spine_source     = args.spine_source,
        warp_kernel      = args.warp_kernel,
        no_rotate        = args.no_rotate,
        no_spine         = args.no_spine,
        shadow           = args.shadow,
        reflection       = args.reflection,
        spine_title      = args.spine_title or bool(args.title_font or args.title_names) or None,
        title_font       = Path(args.title_font) if args.title_font else None,
        title_names      = Path(args.title_names) if args.title_names else None,
        output_format    = args.output_format,
        skip_existing    = args.skip_existing,
        workers          = max(1, args.workers),
        dry_run          = args.dry_run,
    )

    # Real art of a disc or real labels; a box uses neither.
    art = (args.discs_dir, "discs") if profile.kind == "disc" else (args.labels_dir, "labels")

    from core.pipeline import RenderPipeline, write_atomic
    pipeline = RenderPipeline(
        profile        = profile,
        covers_dir     = covers_dir,
        output_dir     = output_dir,
        options        = options,
        logo_paths     = logo_paths,
        marquees_dir   = marquees_dir,
        labels_dir     = Path(art[0]) if art[0] else _DATA / "inputs" / art[1],
        no_logos       = args.no_logos,
        no_game_logo   = args.no_game_logo,
        no_fixed_logos = args.no_fixed_logos,
    )

    if args.test is not None:
        target = output_dir / f"box3d-test.{options.output_format}"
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

    from core.pipeline import check_covers
    try:
        report = check_covers(
            covers_dir, profile, workers=max(1, args.workers), copy_small=args.copy_small,
            on_progress=lambda done, total: print(
                f"\r  Checking: {done}/{total}", end="" if done < total else "\n",
                file=sys.stderr, flush=True),
        )
    except (ValueError, OSError) as exc:
        log.error("%s", exc)
        return 1
    print("\n".join(report.lines()))
    return 0 if report.clean else 1


def cmd_profiles_list(registry: ProfileRegistry) -> int:
    for kind, title in (("box", "3D boxes"), ("cartridge", "Cartridges"), ("disc", "Discs")):
        print(f"\n{title}:")
        for name in registry.names(kind):
            prof = registry.get(name)
            print(f"  - {name:<12} ({prof.geometry.template_w}x{prof.geometry.template_h})"
                  f"  template: {prof.template_path}")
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
    _check_imagemagick(required=args.command in ("render", "check")
                       or getattr(args, "profiles_cmd", None) == "validate")

    registry = None
    if args.command in ("render", "check", "profiles"):
        try:
            registry = ProfileRegistry(args.profiles_dir).load()
        except ProfileError as exc:
            log.error("Cannot load profiles: %s", exc)
            sys.exit(1)

    if args.command == "render":
        sys.exit(cmd_render(args, registry))

    elif args.command == "check":
        sys.exit(cmd_check(args, registry))

    elif args.command == "profiles":
        if args.profiles_cmd == "list":
            sys.exit(cmd_profiles_list(registry))
        elif args.profiles_cmd == "validate":
            sys.exit(cmd_profiles_validate(registry))


if __name__ == "__main__":
    main()
