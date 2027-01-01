# CLAUDE.md — box3d AI Assistant Guide

## Project Overview

**box3d** (v3.4.0) is a Python CLI application that renders photorealistic 3D box art from flat game cover images. It warps front cover + spine images onto box templates using perspective transforms, composites them with RGBA templates, and outputs WebP/PNG files.

- **Language:** Python 3.11+
- **Runtime dependencies:** `Wand >= 0.6.13` + the ImageMagick library (6.9 or 7)
- **Optional extras:** `[dev]` pytest + NumPy (pixel checks in tests), `[gui]` CustomTkinter + Pillow (Tk can only display Pillow images)
- **Supported OS:** Linux, macOS, Windows (standalone .exe via PyInstaller)
- **License:** MIT

---

## Architecture

The codebase has a strict **3-tier layered architecture**. Never violate these boundaries:

```
cli/          ← Thin wiring layer: argparse → validation → core calls
  ↓
core/         ← Domain types + orchestration. No rendering logic. No I/O except pipeline.py
  ↓
engine/       ← Pure rendering primitives. No I/O. No profile knowledge. No state.
```

The desktop GUI (`gui/`) sits alongside this stack and calls into `core/` directly.

### Module Map

| Module | Responsibility |
|---|---|
| `core/models.py` | Domain dataclasses (`Profile`, `ProfileGeometry`, `SpineLayout` frozen; `RenderOptions` mutable with `__post_init__` validation) |
| `core/registry.py` | Profile discovery & lazy loading from filesystem |
| `core/titles.py` | `title_from_stem()` and `read_names()` (gamelist.xml / MAME DAT → full names); pure, `pipeline.py` opens the file |
| `core/setups.py` | `Setups` — actions of the buttons per system and game, as CSV text; pure, `read_setups()` and `save_setup()` in `pipeline.py` touch the file (ADR-020). Also `parse_hotkeys()` for `hotkeys.csv` beside it: maximum four, the same for all games |
| `core/triage.py` | Pre-batch check: `build_report()` turns measurements into findings (`TriageReport`); thresholds live here |
| `core/pipeline.py` | Batch render orchestration (ThreadPoolExecutor): `_Batch` (files, order, circuit breaker) with `RenderPipeline` (one type) and `MixPipeline` and `GamepadPipeline` (they use a `RenderPipeline` per piece). `plan_archive()` and `make_archive()` put a subfolder in a ZIP file and delete it (ADR-024). `plan_prepare()` and `prepare_images()` convert and crop the images of the user (ADR-026). **Only module that reads/writes disk.** |
| `engine/perspective.py` | Perspective warp with ImageMagick `-distort Perspective` (EWA); `fit_box()` for stretch/fit/crop; `get_backend_label(kernel)` for logging |
| `engine/blending.py` | `screen_over` (alpha-weighted sRGB Screen), `scale_alpha`, `apply_color_matrix`, `smooth_alpha`, `paint_plastic` (neutral template + color + `light.png`), `soft_blur` (blur at reduced size; use it for every large blur), `scaled` (size of the output), `alpha_bytes` |
| `engine/spine_builder.py` | 2D spine strip generation (sample → blur → darken → logos); `build_label()` and `build_cover_logos()` for cartridges and discs |
| `engine/measure.py` | `measure()` — contrast, relative sharpness and 64-bit fingerprint of a cover |
| `engine/shape.py` | `cover_shape` of a profile (ADR-025): `shape_mask()` for the render, `outlines()` for the Designer (same lines), `cut_faces()` makes holes in a template; `Plane` is the perspective of a quad. The result of `grey_to_alpha()` is only for `composite()`: ImageMagick 7 does not write its alpha to a blob |
| `engine/title.py` | `render_title()` — game title for spines without a logo; auto size, 1–2 lines, optional outline; returns `None` if the font lacks a glyph. Reads only the font file (ImageMagick loads fonts by path) |
| `engine/mix.py` | `compose_mix()` — finished pieces + marquee + screenshot on one 1440 × 1080 canvas; the layout numbers live here (ADR-017) |
| `engine/gamepad.py` | `compose_gamepad()` — drawing of a controller, lines, texts, marquee and one piece on a dark 1920 × 1080 picture |
| `engine/pieces.py` | `fitted()`, `cropped()`, `draw_shadow()` — finished pieces on a larger picture, for `mix.py` and `gamepad.py` |
| `engine/ground.py` | `add_ground()` — shadow and reflection under the finished box; finds the ground line in the alpha channel, so it works with any profile |
| `engine/compositor.py` | Entry point for single-cover composition (coordinates all engine modules) |
| `cli/main.py` | argparse setup, CLI command handlers (`render`, `mix`, `gamepad`, `check`, `prepare`, `archive`, `profiles`), logging config |
| `cli/bootstrap.py` | First-run path resolution (PyInstaller-aware), folder creation, move of old profiles into the type folders, copying of new profiles and update of the unedited ones |
| `cli/diagnostics.py` | `imagemagick_error()` usability check and startup diagnostic report (one file, replaced on each start) |
| `cli/imagemagick.py` | `ensure_imagemagick()` — downloads the pinned AppImage (SHA-256 checked) to `data/tools/` when the library is missing; must run before `core.pipeline` or `engine` is imported |
| `cli/utils.py` | `auto_logo()` finds a logo of a profile; `parse_rgb_str()` converts "R,G,B" to a color matrix |
| `gui/app.py` | Optional CustomTkinter desktop GUI — thin shell (header + inline tab nav + font scale). In the executable its `__file__` is not in `gui/`: read files from a different module |
| `gui/constants.py` | All colors of the window, one meaning each (ADR-027): `_ACCENT` only for the main button, what is chosen and the focus; `_OUTLINE` for fields, buttons and menus; `_BORDER` only for lines that separate. No color code in the other modules |
| `gui/fonts.py` | Font scale registry — `init_scale()`, `set_scale()`, `step_up/down()`, `F()` factory, `on_scale()` |
| `gui/config.py` | GUI config persistence (`data/gui_config.json`) — `load_config()`, `save_config()` |
| `gui/menu_entry.py` | Linux: `.desktop` file and icon in the application menu, only after `MenuQuestion` (ADR-023). `WM_CLASS` must stay the class of the window. The icon is `gui/icon.png`; `gui/icon.ico` for Windows |
| `gui/forms.py` | `Form` — profile, options and output folder of one type (box, cartridge, disc); the keys of the box in the config have no prefix |
| `gui/control_tab.py` | Control Center tab: one `Form` per type, options, live preview, batch. Work runs in threads through `gui/jobs.py`; one that uses ImageMagick must not be a daemon |
| `gui/batch_tab.py` | `BatchTab` — base of the Mix and the Gamepad tab: list, preview, batch, output options, config |
| `gui/gamepad_tab.py` | Gamepad tab: controller, piece, texts per system or game, saved in the CSV while typing |
| `gui/mix_tab.py` | Mix tab: pieces, screenshots. For both tabs, covers, marquees, profiles and the options of each type come from `ControlTab` (`folders`, `form()`, `pipeline()`); never repeat them here |
| `gui/batch_panel.py` | `BatchPanel` — progress, log, Start/Cancel, Save log and Open output of the Control, the Mix and the Gamepad tab |
| `gui/prepare_question.py` | `PrepareQuestion` — folder, WebP and the frame of the crop; `odd_ones_first()` sorts the images to look at |
| `gui/jobs.py` | `in_background()` — runs work in a thread and hands the answer back to the window |
| `gui/profile_picker.py` | `ProfilePicker` — pictures of the profiles of one type (Control) or of all types in groups (Designer) |
| `gui/widgets.py` | Widgets of the tabs: `CoverList`, `PreviewPane`, `ValueSlider`, `Segments`, `Choice`, `set_active()`, `SaveQuestion`, `TypeQuestion`, `ReplaceQuestion`, `ArchiveQuestion` and small helpers |
| `gui/designer_tab.py` | Designer Pro tab: profile editor beside the finished box. All that can be edited is one `_state()`; undo and "not saved" compare states |
| `gui/designer_engine.py` | Pure canvas interaction engine (zoom/pan, quad/handle drag, hit-testing, selected corner with magnifier, `grouped` (only in the window, never in the profile): `_follow()` moves cover and spine together; call it after each change of a quad; logo spaces in perspective: on the spine, or on the cover when there is no spine) |

### Gamepads

`profiles/gamepads/<name>/` has a `gamepad.json`, `base.png` (all buttons off) and one lit layer for each button. They
are no profiles: `ProfileRegistry.gamepads` has them. Buttons are known by their position (`BUTTONS` in `core/models.py`).
A new controller needs no code; `docs/profiles.md` describes the files.

### Profiles (Plugin System)

Each profile has one type (ADR-013), set by its folder: `profiles/boxes/<name>/`, `profiles/cartridges/<name>/` or `profiles/discs/<name>/`
(`KIND_FOLDERS` in `core/models.py`, `Profile.kind`). Never mix the options of the types; a new type gets its own
folder and its own `Form`. Profiles are self-contained directories:
- `profile.json` — Geometry spec: template size, spine/cover quads, spine layout
- `template.png` — RGBA box template (user-editable copy is created on first run)
- `cover_mask.png` — Optional: white where the cover and the spine show (special shapes; ADR-012). Not used with `cover_shape`
- `light.png` — Optional: reflections on the plastic, added after `plastic_color` (ADR-014)
- `assets/` — Optional logo overlays (`logo_top.png`, `logo_bottom.png`, `logo_game.png`)

Built-in profiles, all original drawings: `mvs` (Neo Geo MVS), `neogeo` (home console, round spine), `megadrive` (also for Master System), `arcade`, `dvd`, `bluray`, `switch`, `wii`, `wii-red`, `superfamicom`, `snes`, `gba`, `cd`, `saturn`, `ds`, `3ds`, and cartridges without a spine: `nes-cart`, `snes-cart`, `sfc-cart`, `n64-cart`, `mega-cart`, `gb-cart`, `gba-cart`, `ds-cart`, `3ds-cart`, `switch-cart`, `neogeo-cart`, `tg16-cart`, `atomiswave-cart`, and discs (ADR-015): `cd-disc`, `dvd-disc`, `mini-disc`, `umd-disc`

New profiles require **zero code changes** — drop a directory in the folder of its type and it's discovered automatically.

---

## Key Design Principles

1. **Engine modules are pure functions** — Accept and return `wand.image.Image` objects (sRGB + alpha) and never modify their arguments. No disk I/O (except the font file in `title.py`), no `os.environ`, no global state mutations. Thread-safe by construction.

2. **I/O boundary is `core/pipeline.py` only** — All intermediate images live in RAM. Output is written via atomic temp+rename (`Path.replace()`); no partial files survive a crash.

3. **OOM hardening at two independent layers:**
   - Profile load time: geometry validation (8192px hard ceiling)
   - Image load time: `_safe_open()` reads the dimensions from the header first, decodes oversized JPEGs at reduced scale and downscales every other format to 8192px right after decode.

4. **Circuit breaker in pipeline:** Aborts the batch if consecutive errors exceed `_CB_MAX_CONSECUTIVE = 10` OR total errors exceed `max(3, 20% of all covers)` (`_CB_PCT_THRESHOLD`). A small batch therefore stops at the 4th error; single bad files do not abort the run.

5. **Immutable domain models:** Profile geometry/layout dataclasses use `@dataclass(frozen=True)`. `RenderOptions` is mutable (not frozen) but validates `template_opacity ∈ [0.0, 1.0]` and `warp_kernel ∈ {robidoux, catrom}` in `__post_init__`. The `no_spine` flag skips the spine strip entirely; granular logo flags (`no_game_logo`, `no_fixed_logos`) live on `RenderPipeline`, not on `RenderOptions`.

6. **Path-traversal protection in registry:** Profile names must match `^[a-zA-Z0-9_-]+$` before any filesystem access.

7. **One image engine: ImageMagick.** Every image operation goes through Wand. Do not add a second library, an optional backend or a fallback (ADR-010). ImageMagick 6 and 7 differ in places (`screen` over transparency, filter names in distort, `copy_opacity`), so use only operations that behave the same in both, and test on both.

   Give colors only as numbers (`#000000`), never as names, and give `Image()` and `rotate()` a background: the search for a name is not thread-safe in ImageMagick 6 (ADR-021).

8. **One choice, and what it does not use is off (ADR-019):** in the window, two options never compete for the same part of the picture. `Choice` (`gui/widgets.py`) shows the alternatives, `set_active()` fades what the chosen one does not use, and the card tells why.

9. **Contract assertions at engine boundaries:** `compose_cover()`, `build_spine()` and `screen_over()` validate RGBA mode, dimension bounds and parameter ranges at call sites; fail fast on invalid state.

10. **Logo auto-discovery:** `_auto_logo(assets_dir, stem)` in `cli/main.py` and `gui/control_tab.py` (`auto_logo` in `cli/utils.py`) resolves logo files by checking every input format, `.png` and `.webp` first. The GUI must use this — never hardcode `logo_paths = {"top": None, "bottom": None}`.

11. **Simplicity is the preferred path.** Before implementing a solution, ask: does the platform, framework, or language already provide a canonical mechanism for this problem? If yes, use it. Custom workarounds layered on top of other workarounds are a signal that the wrong direction was chosen — stop, step back, and find the direct route. Complexity is permitted when simplicity genuinely cannot meet the requirement, not as a default.

---

## Development Workflow

### Setup

On Linux x86-64 `cli/imagemagick.py` downloads ImageMagick when it is missing. Elsewhere, or for the faster system package, install version 6.9 or 7:

```bash
sudo apt install libmagickwand-dev           # Debian / Ubuntu
brew install imagemagick                    # macOS
choco install imagemagick                   # Windows (or the "dll" installer from imagemagick.org)
```

```bash
# Core + tests only
pip install -e ".[dev]"

# With desktop GUI support
pip install -e ".[dev,gui]"
```

### Running the CLI

```bash
# Via script (sets PYTHONPATH automatically)
./run.sh render --profile mvs

# Via installed entrypoint
box3d render --profile mvs

# Desktop GUI (four tabs: Control + Designer + Mix + Gamepad)
box3d-gui

# Direct module
python -m cli.main render --profile mvs
```

### Running Tests

```bash
# Unit + integration tests — always run this
pytest tests/test_v2.py -v

# Mixes: engine, pipeline, command line
pytest tests/test_mix.py -v

# Pictures of the controls: drawings, setups file, engine, pipeline, command line
pytest tests/test_gamepad.py -v

# One subfolder: pictures of it only, and its archive
pytest tests/test_subfolder.py -v

# Images of the user: WebP and crop
pytest tests/test_prepare.py -v

# Documents: every option is described, links and pictures exist
pytest tests/test_docs.py -v

# Colors of the window: contrast, and no color outside gui/constants.py
pytest tests/test_colors.py -v

# GUI tests: need the [gui] extra and a display (skipped without them)
xvfb-run -a pytest tests/test_gui.py -v

# Full suite (adds the GUI and the visual snapshots)
pytest tests/ -v

# Visual report: every profile and option, page template in tests/visual_report.html
python tests/run_visual_tests.py
python tests/run_visual_tests.py --open     # Open HTML report
python tests/run_visual_tests.py --workers 8
python tests/run_visual_tests.py --covers <dir>   # own covers: <dir>/<profile>/<game>.png

# CLI structural validation
./test_cli_variations.sh
```

### Documents

| File | Contents |
|---|---|
| `README.md` | Public front page: download, quick start, profiles |
| `docs/user-guide.md` | The window, all commands and options, with pictures |
| `docs/designer-guide.md` | Manual of the Designer tab: steps, all buttons and fields |
| `docs/profiles.md` | Included profiles, files of a profile, `profile.json` reference |
| `docs/samples/` | Covers, wide covers, labels, marquees, discs and screenshots of Box3D and Iron Lion I to III (invented games), for pictures and to try box3d. `logos/` has the cube for the spine, `original/` the first art. `docs/images/showcase-*.webp` use them |
| `docs/setups/` | Setups of the arcade systems for the users: `setups-arcade.csv` (FBNeo Classic) and `setups-arcade-modern.csv` (FBNeo Modern) |
| `docs/videos/` | Four videos, one for each tab, with their subtitles. Each new version of a video adds its full size to the repository |
| `ARCHITECTURE.md` | Layers, flows and mermaid diagrams |
| `CONTRIBUTING.md` | Tests, rules, how to make a release |
| `docs/adr_log.md`, `docs/dev_diary.md`, `docs/sprint_log.md`, `docs/ideas.md` | Decisions, lessons, history, ideas |
| `cli/instructions_template.txt` | `instructions.txt` for the users of the executables |

A new option must be in the user guide, in the instructions template and in the CLI help.
`python tools/make_doc_images.py` renders the example pictures in `docs/images/`; the `gui-*.webp`
screenshots are taken by hand. Use only the project's own artwork in pictures and tests.

### Data Directory Structure

On first run, the following structure is created (at project root in dev mode, next to executable in frozen mode):

```
data/
├── inputs/
│   ├── covers/     ← Input .webp/.png/.jpg cover images
│   ├── marquees/   ← Optional per-game spine logos
│   ├── spines/     ← Optional pictures of complete spines, for boxes
│   ├── labels/     ← Optional real labels, for cartridges
│   ├── discs/      ← Optional real art, for discs
│   ├── screenshots/ ← Optional screenshots, for mixes
│   ├── setups.csv  ← Actions of the buttons, written by the Gamepad tab
│   └── hotkeys.csv ← Hotkeys of the emulator, the same for all games
└── output/
    ├── 3dboxes/    ← Rendered 3D box output
    ├── cartridges/ ← Rendered cartridge output
    ├── discs/      ← Rendered disc output
    ├── mixes/      ← Rendered mixes
    ├── gamepads/   ← Rendered pictures of the controls
    ├── archives/   ← ZIP files of the subfolders that are complete
    └── logs/       ← Log files (if --log-file used)
```

---

## Desktop Interface

### Desktop GUI (`gui/`)

Requires `pip install -e ".[gui]"` (CustomTkinter).

```bash
box3d-gui
```

Four-tab interface. Entry point: `gui/app.py:main`.

| Tab | Module | Description |
|---|---|---|
| **Control** | `gui/control_tab.py` | Make: 3D box, cartridge and disc, each with its own profile, options and output; paths, cover list with filters, render options, spine logos, RGB tint, live preview, retry of the failed |
| **Designer** | `gui/designer_tab.py` | Profile editor: open with pictures, drag spine, cover and the three logo spaces, live finished box, undo/redo, save to `profiles/` with a question before changes are lost, import/export and live view of `profile.json` |
| **Mix** | `gui/mix_tab.py` | One picture per game: box, cartridge or disc, marquee and screenshot; the pieces use the profiles and the options of the Control tab |
| **Gamepad** | `gui/gamepad_tab.py` | One picture per game with the action of each button of a controller |

The `gui/designer_engine.py` module handles all canvas interaction (zoom, pan, drag, resize, hit-testing) and is kept free of any UI framework widgets. `gui/constants.py` holds the shared colour palette used by all GUI modules.

---

## CI/CD

### GitHub Actions

- **`ci.yml`** — Runs on push to `main` and all PRs. Tests Python 3.11, 3.12, 3.13 in matrix. Cancels in-flight runs on new commits.
- **`release.yml`** — Triggered by `v*` tags. Runs the full test suite first, then builds standalone executables for Windows x64 and Linux x64 via PyInstaller (`hooks/hook-wand.py` bundles ImageMagick; the built CLI must render a cover) and publishes only when both builds pass. Bundles: CLI + GUI executables, `profiles/`.

### Install command used in CI

```bash
sudo apt-get install -y libmagickwand-6.q16-dev xvfb libtk8.6
pip install -e ".[dev,gui]"
xvfb-run -a pytest tests/ -v --tb=short
```

---

## Code Conventions

- **Python 3.11+** features allowed (`from __future__ import annotations` is used)
- **Type hints** throughout — maintain this on all new code
- **4-space indentation**, PEP 8 naming (`snake_case` functions, `CamelCase` classes)
- **Private helpers** prefixed with `_` (e.g., `_safe_open`, `_load_profile`)
- **Logging:** `log = logging.getLogger(__name__)` per module; use appropriate levels
- **No linter config files** in repo — follow existing style conventions
- **Test classes:** `Test*`; test methods: `test_*`; fixtures live in `tests/assets/`
- **Language:** English everywhere: comments, messages, scripts and documents. American spelling in the texts that users see
- **Documents:** Simplified Technical English (ASD-STE100) as the guide, about 80 % compliance. See "Rules for the documents" in `CONTRIBUTING.md`

---

## Adding a New Profile

1. Create the directory `profiles/boxes/<name>/`, `profiles/cartridges/<name>/` or `profiles/discs/<name>/`
2. Add `profile.json` with geometry spec (see existing profiles for schema)
3. Add `template.png` — RGBA box template image
4. Optionally add `assets/logo_top.png`, `assets/logo_bottom.png`, `assets/logo_game.png`
5. Run `pytest tests/test_v2.py -v` — the registry tests will detect it automatically

No code changes required.

### Profile JSON Schema

```json
{
  "name": "<profile-name>",
  "template_size": { "width": <int>, "height": <int> },
  "spine": { "width": <int>, "height": <int> },
  "cover": { "width": <int>, "height": <int> },
  "spine_quad": { "tl": [x,y], "tr": [x,y], "br": [x,y], "bl": [x,y] },
  "cover_quad": { "tl": [x,y], "tr": [x,y], "br": [x,y], "bl": [x,y] },
  "spine_source": "left",
  "cover_aspect": <float: real width / height of the printed cover, optional>,
  "real_height": <mm: height of the real piece, for the proportions in a mix, optional>,
  "spine_color": <"#rrggbb": plain spine instead of the blurred cover, optional>,
  "spine_darken": <0–255: dark layer over the blurred spine, optional, default 180>,
  "plastic_color": <"#rrggbb": color of the plastic; the template is then neutral gray (160), optional>,
  "cover_fit": "stretch",
  "spine_source_frac": 0.20,
  "cover_shape": <{"kind": "rounded", "radius": 0.05} or {"kind": "disc", "hole": 0.125}, optional>,
  "cover_logo": <slot of the marquee or the title on the blurred cover; without it the label always shows the cover, optional>,
  "cover_top", "cover_bottom": <logo slots on a label or a disc, optional; these three can have "center_x">,
  "spine_layout": {
    "game":   { "max_w": <int>, "max_h": <int>, "center_y": <int>, "rotate": <deg> },
    "top":    { "max_w": <int>, "max_h": <int>, "center_y": <int>, "rotate": <deg> },
    "bottom": { "max_w": <int>, "max_h": <int>, "center_y": <int>, "rotate": <deg> },
    "logo_alpha": <0.0–1.0>
  }
}
```

A cartridge or a disc has no `spine` and no `spine_quad`; only the folder tells one from the other. All pixel coordinates are within the `template_size` canvas. No dimension may exceed 8192px.

---

## Common CLI Options Reference

```bash
box3d [--profiles-dir <dir>] [--verbose] [--log-file <path>] <command>   # these three go before the command

box3d render --profile <name>
  --input <dir>           Source directory (default: data/inputs/covers)
  --subfolder <name>      Only the covers in this first-level subfolder; mix, gamepad and check have it too
  --output <dir>          Output directory (default: data/output/3dboxes; cartridges: data/output/cartridges; discs: data/output/discs)
  --workers <n|auto>      Parallel workers (default: 4; "auto" = os.cpu_count())
  --blur-radius <n>       Spine background blur 0–100 (default: 20)
  --darken <n>            Spine dark overlay alpha 0–255 (profile default: spine_darken, or 180)
  --rgb <R,G,B>           RGB channel scaling (default: 1.0,1.0,1.0)
  --plastic-color <RRGGBB> Color of the plastic (profile default: plastic_color)
  --cover-fit <mode>      stretch | fit | crop (profile default)
  --spine-source <mode>   left | right | center (profile default)
  --warp-kernel <kernel>  robidoux | catrom (default: robidoux = most faithful; catrom = sharpest)
  --template-opacity <f>  Template lighting opacity 0.0–1.0 (default: 1.0; lower = attenuated)
  --top-logo <path>       Override path to top spine logo
  --bottom-logo <path>    Override path to bottom spine logo
  --marquees-dir <dir>    Per-game marquee directory (default: data/inputs/marquees)
  --spines-dir <dir>      Real spines that replace the blurred cover and the logos on boxes (default: data/inputs/spines)
  --labels-dir <dir>      Real labels that replace the cover on cartridges (default: data/inputs/labels)
  --discs-dir <dir>       Real art that replaces the cover on discs (default: data/inputs/discs)
  --output-format <fmt>   webp | png (default: webp)
  --size <percent>        100 | 75 | 50 | 25: width and height of the finished picture (default: 100)
  --skip-existing         Skip already-rendered files, except when a file of the user in the picture (`_sources()`) is newer
  --dry-run               Validate inputs without rendering
  --test [GAME]           Render one cover to box3d-test.* in the output directory and stop
  --no-rotate             Disable logo rotation on spine
  --no-spine              Skip spine strip entirely — render cover face only
  --shadow                Soft shadow under the box (enlarges the canvas)
  --reflection            Fading reflection below the box (enlarges the canvas)
  --art <mode>            picture | logo | cover (default: picture = real art, else logo; cover = the cover itself, not for boxes)
  --missing-logo <mode>   title | fallback | nothing: for a game without a marquee (default: fallback logo, else title on cartridges)
  --spine-title           Same as --missing-logo title
  --title-names <file>    gamelist.xml or MAME DAT (XML) with full names (implies --missing-logo title)
  --title-font <file>     TTF/OTF font for the title (implies --missing-logo title; default: Barlow Condensed Bold)
  --no-logos              Skip all spine logo overlays (game marquee + fixed top/bottom)
  --no-game-logo          Skip per-game marquee logo only (fixed top/bottom logos kept)
  --no-fixed-logos        Skip fixed top/bottom system logos only (game marquee kept)

The options of the spine are refused for cartridges and discs. --spines-dir is only for boxes, --labels-dir only for
cartridges, --discs-dir only for discs: the three are `art_dir` of `RenderPipeline` (ADR-018).
A profile has one color option: --plastic-color when it has a plastic_color, --rgb when it does not (ADR-014).
Load templates with `load_template()` (`core/pipeline.py`): it paints the plastic.

box3d mix --box <name> [--cartridge <name> | --disc <name>]   One picture per game, 1440 × 1080
  --screenshots-dir <dir> Screenshots, same file name as the cover (default: data/inputs/screenshots)
  --output <dir>          Output directory (default: data/output/mixes)
  --box-color, --box-rgb, --cartridge-color, --disc-color   Color of each piece
  --no-marquee, --no-screenshot, --no-shadow, --no-frame
  Also the options of render that are not in _ONLY_FOR, --shadow, --reflection, --rgb, --plastic-color,
  --top-logo or --bottom-logo: `shared` in `build_parser()` holds the ones for both commands.

box3d gamepad --controller <name>   One picture per game with the action of each button, 1920 × 1080
  --system <name>         Lines of the setups file to use, and text in the corner
  --setups <file>         CSV file (default: data/inputs/setups.csv)
  --output <dir>          Output directory (default: data/output/gamepads)
  --no-marquee            No marquee and no title
  --no-hotkeys            No hotkeys (hotkeys.csv, beside the setups file)
  Also one of --box, --cartridge, --disc with the color options of mix, and the `shared` options.

box3d check --profile <name>  Report small, wrong-shape, blurry, blank, unreadable or duplicate covers
                              (--input, --workers; exit code 1 when something is found)
  --copy-small <dir>      Copy the small covers there, to enlarge them with another program
                              (--subfolder too)
box3d prepare --folder <covers|marquees|spines>   Convert the images of the user to WebP and crop them (ADR-026)
  --subfolder <name>, --inputs <dir>, --workers <n|auto>
  --crop <L,T,R,B>        Percent to cut off each side; --no-convert: only crop
  --yes                   Without it, the command only shows what it finds
box3d archive --subfolder <name>   All files of a subfolder to a ZIP file, then delete them (ADR-024)
  --inputs <dir>, --outputs <dir>   Parent folders (default: data/inputs, data/output)
  --yes                   Without it, the command only shows what it finds
box3d profiles list       List all discovered profiles
box3d profiles validate   Report the profiles that cannot be used and why
```

---

## Important Constraints

- **Do not add I/O to engine modules** — they must remain pure rendering functions
- **Do not add rendering logic to core modules** — keep the layer separation
- **Do not add temp file writes** — all intermediate images stay in RAM (the ZIP file of an archive grows on the disk)
- **`make_archive()` deletes files of the user** — only after the ZIP file was compared with them, only the files of the plan,
  and never one behind a link (ADR-024). Do not weaken this
- **`prepare_images()` replaces files of the user** — only after the new file was read again, and never one behind a link or
  one of two with the same name (ADR-026). Do not weaken this
- **OOM ceiling is 8192px** — do not raise or remove this limit without a security review
- **Output directory** — `_validate()` refuses one inside the covers directory: the boxes would replace the covers. For the other folders of the user (`_Batch.replaces()`, which follows links), the window asks (`ReplaceQuestion`) and the command line refuses (ADR-022)
- **One graphical interface** — the desktop GUI (ADR-011); do not add another
- **Input formats are an allowlist** — `_safe_open()` detects the format from content and names the decoder explicitly; never let ImageMagick guess the format or open a path itself (its MVG/MSL/PS readers can read files and run commands)
- **Circuit breaker thresholds** (`_CB_MAX_CONSECUTIVE = 10`, `_CB_PCT_THRESHOLD = 0.20`, never below 3 errors) are regression-tested — change only with justification
- **Profile path traversal checks in `registry.py`** — do not weaken the `^[a-zA-Z0-9_-]+$` validation
- **BUG-04 ordering:** `on_progress` is called *before* circuit breaker evaluation so the triggering item is always reported to the UI — preserve this ordering
- **ImageMagick work runs inside `_share_cpu()`** (`core/pipeline.py`) — changing the number of ImageMagick threads beside another job crashes the program
- **Logo paths in the GUI** — always call `_auto_logo(profile.root / "assets", stem)` when building `logo_paths` for `RenderPipeline`; never hardcode `None`
