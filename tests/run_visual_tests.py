#!/usr/bin/env python3
"""
tests/run_visual_tests.py — Visual report
==========================================
Renders every profile found in ``profiles/`` and every render option, then
writes a self-contained HTML page: thumbnails with adjustable size, and a
full-screen view with zoom for each image.

Usage::

    python tests/run_visual_tests.py
    python tests/run_visual_tests.py --open
    python tests/run_visual_tests.py --workers 8
    python tests/run_visual_tests.py --groups 1_profiles 4_rgb
    python tests/run_visual_tests.py --covers ~/covers
    python tests/run_visual_tests.py --out /tmp/visual_out

``--covers`` holds one folder per profile with the cover to use in the profile
groups, e.g. ``covers/gba/F-Zero.png``; the file name becomes the spine title.
Profiles without a folder use the test cover, cropped to their proportions.
"""

from __future__ import annotations

import argparse
import base64
import sys
import time
import webbrowser
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from datetime import datetime
from html import escape
from pathlib import Path

ROOT   = Path(__file__).parent.parent
ASSETS = Path(__file__).parent / "assets"
sys.path.insert(0, str(ROOT))

from core.models       import WARP_KERNELS, Profile, RenderOptions
from core.pipeline     import _encode, _load_mask, load_template
from core.registry     import ProfileRegistry
from core.titles       import title_from_stem
from engine.compositor import compose_cover
from tests.helpers     import load


# ---------------------------------------------------------------------------
# Variants
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Variant:
    """One render.  *options* are the ``RenderOptions`` that differ from the defaults."""
    id:          str
    group:       str
    title:       str
    description: str
    profile:     str         = "mvs"
    options:     dict        = field(default_factory=dict)
    with_logos:  bool        = True
    spine_title: str | None  = None
    cover:       Path | None = None      # None = the test cover
    fmt:         str         = "webp"


GROUP_LABELS = {
    "1_profiles":      "Profiles with a title",
    "1_profiles_logo": "Profiles with logos",
    "2_blur":          "Spine blur",
    "3_darken":        "Spine darkness",
    "4_rgb":           "Color (RGB)",
    "5_rotate":        "Logo rotation",
    "6_spine_source":  "Spine source",
    "7_cover_fit":     "Cover fit",
    "8_logos":         "Logos",
    "9_format":        "Output format",
    "10_title":        "Spine title",
    "11_ground":       "Shadow and reflection",
    "12_light":        "Template light",
    "13_kernel":       "Perspective filter",
    "14_no_spine":     "No spine",
    "15_combos":       "Combinations",
}

_IMAGE_SUFFIXES = {".webp", ".png", ".jpg", ".jpeg"}
_SAMPLE_TITLE   = "Sample Title"


def _rgb(r: float, g: float, b: float) -> str:
    return f"{r} 0 0  0 {g} 0  0 0 {b}"


def profile_variants(registry: ProfileRegistry, covers_dir: Path | None = None) -> list[Variant]:
    """Two variants for each profile in *registry*: spine with a title and with logos."""
    out: list[Variant] = []
    for profile in sorted(registry.all(), key=lambda p: p.name):
        folder = covers_dir / profile.name if covers_dir else None
        cover  = next((f for f in sorted(folder.iterdir()) if f.suffix.lower() in _IMAGE_SUFFIXES),
                      None) if folder and folder.is_dir() else None
        options = {} if cover else {"cover_fit": "crop"}
        text    = title_from_stem(cover.stem) if cover else "Test cover, cut to the shape of the box"
        out.append(Variant(f"1_{profile.name}_title", "1_profiles", profile.name, text,
                           profile.name, options, with_logos=False, cover=cover,
                           spine_title=text if cover else _SAMPLE_TITLE))
        out.append(Variant(f"1_{profile.name}_logos", "1_profiles_logo", profile.name, text,
                           profile.name, options, cover=cover))
    return sorted(out, key=lambda v: v.group)


OPTION_VARIANTS: list[Variant] = [
    *(Variant(f"2_blur_{n}", "2_blur", f"Blur {n}", text, options={"blur_radius": n})
      for n, text in ((0, "No blur"), (8, "Light: you can see the artwork"), (20, "Default"),
                      (40, "Strong: almost a plain color"))),
    *(Variant(f"3_darken_{n}", "3_darken", f"Darken {n}", text, options={"darken_alpha": n})
      for n, text in ((0, "Initial color of the cover"), (60, "Light"),
                      (180, "Default"), (230, "Almost black"))),

    Variant("4_rgb_neutral",     "4_rgb", "Neutral",      "No change", "snes", options={"rgb_matrix": _rgb(1, 1, 1)}),
    Variant("4_rgb_warm_light",  "4_rgb", "Light warm",  "Good for old artwork", "snes", options={"rgb_matrix": _rgb(1.15, 1, .85)}),
    Variant("4_rgb_warm_strong", "4_rgb", "Strong warm", "Strong warm color", "snes", options={"rgb_matrix": _rgb(1.3, 1, .7)}),
    Variant("4_rgb_cool_light",  "4_rgb", "Light cool",    "Light blue color", "snes", options={"rgb_matrix": _rgb(.9, 1, 1.1)}),
    Variant("4_rgb_cool_strong", "4_rgb", "Strong cool",   "Strong blue color", "snes", options={"rgb_matrix": _rgb(.75, .9, 1.2)}),
    Variant("4_rgb_brighter",    "4_rgb", "Brighter",   "The three channels at 1.2", "snes", options={"rgb_matrix": _rgb(1.2, 1.2, 1.2)}),
    Variant("4_rgb_darker",      "4_rgb", "Darker",  "The three channels at 0.8", "snes", options={"rgb_matrix": _rgb(.8, .8, .8)}),

    Variant("5_rotate_on",  "5_rotate", "Rotated logos", "Default: angle from the profile", "arcade"),
    Variant("5_rotate_off", "5_rotate", "Upright logos", "All logos at 0°", "arcade", {"no_rotate": True}),

    *(Variant(f"6_source_{side}", "6_spine_source", text, "Part of the cover on the spine",
              options={"spine_source": side})
      for side, text in (("left", "Left side"), ("right", "Right side"), ("center", "Center"))),

    *(Variant(f"7_fit_{mode}", "7_cover_fit", f"{mode}", text, "wii", {"cover_fit": mode}, cover=ASSETS / "marquee.webp")
      for mode, text in (("stretch", "Stretched to fill the face"), ("fit", "Full cover, with empty areas"),
                         ("crop", "Fills the face, edges cut"))),

    Variant("8_logos_all",  "8_logos", "Logos", "Game, top and bottom logos"),
    Variant("8_logos_none", "8_logos", "No logos", "Only the spine background", with_logos=False),

    Variant("9_fmt_webp", "9_format", "WebP", "Quality 95"),
    Variant("9_fmt_png",  "9_format", "PNG",  "No quality loss", fmt="png"),

    Variant("10_title_short", "10_title", "Short title", "One line", with_logos=False, spine_title="Doom"),
    Variant("10_title_long",  "10_title", "Long title", "Two lines", with_logos=False,
            spine_title="The King of Fighters 98 - The Slugfest"),
    Variant("10_title_dark",  "10_title", "Dark plain spine", "White, no outline", "snes",
            {"cover_fit": "crop"}, with_logos=False, spine_title=_SAMPLE_TITLE),
    Variant("10_title_light", "10_title", "Light plain spine", "Gray, no outline", "wii",
            {"cover_fit": "crop"}, with_logos=False, spine_title=_SAMPLE_TITLE),

    Variant("11_shadow",     "11_ground", "Shadow",  "Soft shadow on the ground", options={"shadow": True}),
    Variant("11_reflection", "11_ground", "Reflection", "Reflection that fades", options={"reflection": True}),
    Variant("11_both",       "11_ground", "Shadow and reflection", "The two effects",
            options={"shadow": True, "reflection": True}),

    *(Variant(f"12_light_{n}", "12_light", f"Light {n}%", text, options={"template_opacity": n / 100})
      for n, text in ((0, "No template light"), (50, "Half"), (100, "Default"))),

    *(Variant(f"13_kernel_{k}", "13_kernel", k, "Default: the most accurate" if k == WARP_KERNELS[0] else
              "Zoom in to compare the sharpness", options={"warp_kernel": k}) for k in WARP_KERNELS),

    Variant("14_no_spine", "14_no_spine", "No spine", "Box without the spine artwork", options={"no_spine": True}),

    Variant("15_warm_snes", "15_combos", "Warm SNES", "Warm color, cut cover", "snes",
            {"cover_fit": "crop", "rgb_matrix": _rgb(1.1, 1, .9)}),
    Variant("15_blue_dvd", "15_combos", "Blue DVD", "Blue plastic, dark spine", "dvd",
            {"blur_radius": 40, "darken_alpha": 210, "plastic_color": "#3b5bb5"}),
    Variant("15_showcase", "15_combos", "Showcase", "Title, light spine, shadow and reflection",
            options={"darken_alpha": 60, "shadow": True, "reflection": True},
            with_logos=False, spine_title=_SAMPLE_TITLE),
]


# ---------------------------------------------------------------------------
# Rendering
# ---------------------------------------------------------------------------

@dataclass
class VariantResult:
    variant: Variant
    elapsed: float
    path:    Path | None = None      # None = failed
    size:    tuple[int, int] = (0, 0)
    error:   str = ""


def _render(v: Variant, output_dir: Path, registry: ProfileRegistry) -> VariantResult:
    t0 = time.perf_counter()
    try:
        profile = registry.get(v.profile)
        logo    = lambda name: load(ASSETS / name) if v.with_logos else None
        image   = compose_cover(
            cover_img    = load(v.cover or ASSETS / "cover.webp"),
            profile      = profile,
            options      = RenderOptions(**v.options),
            game_logo    = logo("marquee.webp"),
            top_logo     = logo("logo_top.png"),
            bottom_logo  = logo("logo_bottom.png"),
            template_img = load_template(profile, v.options.get("plastic_color")),
            title        = v.spine_title,
            mask_img     = _load_mask(profile),
        )
        path = output_dir / f"{v.id}.{v.fmt}"
        path.write_bytes(_encode(image, v.fmt))
        return VariantResult(v, time.perf_counter() - t0, path, image.size)
    except Exception as exc:
        return VariantResult(v, time.perf_counter() - t0, error=f"{type(exc).__name__}: {exc}")


# ---------------------------------------------------------------------------
# HTML report
# ---------------------------------------------------------------------------

def _badges(v: Variant, profile: Profile) -> list[str]:
    """Values in effect: the option when given, else the one from the profile."""
    geom, opt = profile.geometry, RenderOptions(**v.options)
    out = [v.profile, f"fit {opt.cover_fit or geom.cover_fit}"]
    if opt.no_spine:
        pass
    elif geom.spine_color:
        out.append(f"spine {geom.spine_color}")
    else:
        darken = geom.spine_darken if opt.darken_alpha is None else opt.darken_alpha
        out += [f"blur {opt.blur_radius}", f"darken {darken}", f"source {opt.spine_source or geom.spine_source}"]
    if opt.plastic_color:
        out.append(f"plastic {opt.plastic_color}")
    if opt.rgb_matrix:
        out.append("RGB " + " ".join(opt.rgb_matrix.split()[::4]))
    return out


def _card(r: VariantResult, profile: Profile) -> str:
    v = r.variant
    if r.path:
        data  = base64.b64encode(r.path.read_bytes()).decode()
        image = (f'<button class="card-img" aria-label="Enlarge {escape(v.title)}">'
                 f'<img src="data:image/{v.fmt};base64,{data}" alt="{escape(v.title)}" '
                 f'width="{r.size[0]}" height="{r.size[1]}"></button>')
        meta  = f"{r.size[0]} × {r.size[1]} px · {r.elapsed:.2f}s · {r.path.stat().st_size / 1024:.0f} KB"
    else:
        image = '<div class="card-img">⚠</div>'
        meta  = f'<span class="err">{escape(r.error)}</span>'
    badges = "".join(f'<span class="badge">{escape(b)}</span>' for b in _badges(v, profile))
    return (f'<div class="card{"" if r.path else " failed"}">{image}<div class="card-body">'
            f'<div class="card-title">{escape(v.title)}</div>'
            f'<div class="card-desc">{escape(v.description)}</div>'
            f'<div class="badges">{badges}</div><div class="meta">{meta}</div></div></div>')


_PAGE = Path(__file__).parent / "visual_report.html"


def build_report(results: list[VariantResult], registry: ProfileRegistry, output_dir: Path) -> Path:
    groups: dict[str, list[VariantResult]] = {}
    for r in results:
        groups.setdefault(r.variant.group, []).append(r)

    nav = "".join(f'<a href="#{g}">{GROUP_LABELS[g]}</a>' for g in groups)
    sections = "".join(
        f'<section id="{g}"><h2>{GROUP_LABELS[g]}</h2><div class="grid">'
        + "".join(_card(r, registry.get(r.variant.profile)) for r in rs) + "</div></section>"
        for g, rs in groups.items())
    failed = sum(r.path is None for r in results)

    html = _PAGE.read_text(encoding="utf-8")
    for key, value in {
        "TOTAL": str(len(results)), "OK": str(len(results) - failed), "FAILED": str(failed),
        "DATE": datetime.now().strftime("%Y-%m-%d %H:%M"), "NAV": nav, "SECTIONS": sections,
    }.items():
        html = html.replace("{{" + key + "}}", value)

    report = output_dir / "report.html"
    report.write_text(html, encoding="utf-8")
    return report


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="box3d visual report")
    parser.add_argument("--out",     type=Path, default=ROOT / "tests" / "visual_output")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--open",    action="store_true", help="Open the report in the browser")
    parser.add_argument("--groups",  nargs="+", choices=GROUP_LABELS, metavar="GROUP",
                        help="Render only these groups: " + ", ".join(GROUP_LABELS))
    parser.add_argument("--covers",  type=Path,
                        help="Folder with one sub-folder per profile holding the cover to use")
    args = parser.parse_args(argv)
    if args.covers and not args.covers.is_dir():
        parser.error(f"--covers: folder not found: {args.covers}")

    registry = ProfileRegistry(ROOT / "profiles").load()
    variants = [v for v in profile_variants(registry, args.covers) + OPTION_VARIANTS
                if not args.groups or v.group in args.groups]
    args.out.mkdir(parents=True, exist_ok=True)

    print(f"box3d — visual report: {len(variants)} images, {len(registry)} profiles")
    done: dict[str, VariantResult] = {}
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        for future in as_completed([pool.submit(_render, v, args.out, registry) for v in variants]):
            r = future.result()
            done[r.variant.id] = r
            print(f"  {'✔' if r.path else '✘'}  {r.variant.id:<28} {r.elapsed:.2f}s  {r.error}")

    failed = sum(r.path is None for r in done.values())
    report = build_report([done[v.id] for v in variants], registry, args.out)
    print(f"OK: {len(done) - failed}  Errors: {failed}\nReport: {report}")
    if args.open:
        webbrowser.open(report.resolve().as_uri())
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
