# CLAUDE.md — box3d AI Assistant Guide

## Project Overview

**box3d** (v3.0.8RC) is a Python CLI application that renders photorealistic 3D box art from flat game cover images. It warps front cover + spine images onto box templates using perspective transforms, composites them with RGBA templates, and outputs WebP/PNG files.

- **Language:** Python 3.11+
- **Runtime dependencies:** `Wand >= 0.6.13` + the ImageMagick library (6.9 or 7)
- **Optional extras:** `[dev]` pytest + NumPy (pixel checks in tests), `[web]` FastAPI + Uvicorn + httpx, `[gui]` CustomTkinter + Pillow (Tk can only display Pillow images)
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

Optional components (`web/`, `gui/`) sit alongside this stack and call into `core/` directly.

### Module Map

| Module | Responsibility |
|---|---|
| `core/models.py` | Domain dataclasses (`Profile`, `ProfileGeometry`, `SpineLayout` frozen; `RenderOptions` mutable with `__post_init__` validation) |
| `core/registry.py` | Profile discovery & lazy loading from filesystem |
| `core/titles.py` | `title_from_stem()` and `read_names()` (gamelist.xml / MAME DAT → full names); pure, `pipeline.py` opens the file |
| `core/triage.py` | Pre-batch check: `build_report()` turns measurements into findings (`TriageReport`); thresholds live here |
| `core/pipeline.py` | Batch render orchestration (ThreadPoolExecutor). **Only module that reads/writes disk.** |
| `engine/perspective.py` | Perspective warp with ImageMagick `-distort Perspective` (EWA); `fit_box()` for stretch/fit/crop; `get_backend_label(kernel)` for logging |
| `engine/blending.py` | `screen_over` (alpha-weighted sRGB Screen), `scale_alpha`, `apply_color_matrix`, `smooth_alpha` |
| `engine/spine_builder.py` | 2D spine strip generation (sample → blur → darken → logos) |
| `engine/measure.py` | `measure()` — contrast, relative sharpness and 64-bit fingerprint of a cover |
| `engine/title.py` | `render_title()` — game title for spines without a logo; auto size, 1–2 lines, optional outline; returns `None` if the font lacks a glyph. Reads only the font file (ImageMagick loads fonts by path) |
| `engine/ground.py` | `add_ground()` — shadow and reflection under the finished box; finds the ground line in the alpha channel, so it works with any profile |
| `engine/compositor.py` | Entry point for single-cover composition (coordinates all engine modules) |
| `cli/main.py` | argparse setup, CLI command handlers (`render`, `check`, `profiles`, `designer`, `serve`), logging config |
| `cli/bootstrap.py` | First-run path resolution (PyInstaller-aware), folder creation, profile copying |
| `cli/diagnostics.py` | `imagemagick_error()` usability check and startup diagnostic report |
| `cli/imagemagick.py` | `ensure_imagemagick()` — downloads the pinned AppImage (SHA-256 checked) to `data/tools/` when the library is missing; must run before `core.pipeline` or `engine` is imported |
| `cli/utils.py` | `parse_rgb_str()` for "R,G,B" → color matrix conversion |
| `web/server.py` | Optional FastAPI HTTP API + SSE progress stream + static SPA mount |
| `gui/app.py` | Optional CustomTkinter desktop GUI — thin shell (header + inline tab nav + font scale) |
| `gui/constants.py` | Shared colour palette used by all GUI modules |
| `gui/fonts.py` | Font scale registry — `init_scale()`, `set_scale()`, `step_up/down()`, `F()` factory |
| `gui/config.py` | GUI config persistence (`data/gui_config.json`) — `load_config()`, `save_config()` |
| `gui/control_tab.py` | Control Center tab: batch-render UI, profile selector, live preview |
| `gui/designer_tab.py` | Designer Pro tab: visual profile editor with canvas, quad editing, JSON export |
| `gui/designer_engine.py` | Pure canvas interaction engine (zoom/pan, quad/handle drag, hit-testing) |

### Profiles (Plugin System)

Profiles are self-contained directories in `profiles/<name>/`:
- `profile.json` — Geometry spec: template size, spine/cover quads, spine layout
- `template.png` — RGBA box template (user-editable copy is created on first run)
- `assets/` — Optional logo overlays (`logo_top.png`, `logo_bottom.png`, `logo_game.png`)

Built-in profiles: `mvs` (Neo Geo MVS), `arcade`, and twelve original drawings: `dvd`, `bluray`, `switch`, `wii`, `wii-red`, `superfamicom`, `snes`, `gba`, `cd`, `saturn`, `ds`, `3ds`

New profiles require **zero code changes** — drop a directory in `profiles/` and it's discovered automatically.

---

## Key Design Principles

1. **Engine modules are pure functions** — Accept and return `wand.image.Image` objects (sRGB + alpha) and never modify their arguments. No disk I/O (except the font file in `title.py`), no `os.environ`, no global state mutations. Thread-safe by construction.

2. **I/O boundary is `core/pipeline.py` only** — All intermediate images live in RAM. Output is written via atomic temp+rename (`Path.replace()`); no partial files survive a crash.

3. **OOM hardening at two independent layers:**
   - Profile load time: geometry validation (8192px hard ceiling)
   - Image load time: `_safe_open()` reads the dimensions from the header first, decodes oversized JPEGs at reduced scale and downscales every other format to 8192px right after decode.

4. **Circuit breaker in pipeline:** Aborts batch if consecutive errors exceed `_CB_MAX_CONSECUTIVE = 10` OR total errors exceed `_CB_PCT_THRESHOLD = 20%` of processed files. The percentage branch requires a minimum of 3 errors before it can activate (prevents single bad files in small batches from aborting the run).

5. **Immutable domain models:** Profile geometry/layout dataclasses use `@dataclass(frozen=True)`. `RenderOptions` is mutable (not frozen) but validates `template_opacity ∈ [0.0, 1.0]` and `warp_kernel ∈ {robidoux, robidoux-sharp, mitchell, catrom}` in `__post_init__`. The `no_spine` flag skips the spine strip entirely; granular logo flags (`no_game_logo`, `no_fixed_logos`) live on `RenderPipeline`, not on `RenderOptions`.

6. **Path-traversal protection in registry:** Profile names must match `^[a-zA-Z0-9_-]+$` before any filesystem access.

7. **One image engine: ImageMagick.** Every image operation goes through Wand. Do not add a second library, an optional backend or a fallback (ADR-010). ImageMagick 6 and 7 differ in places (`screen` over transparency, filter names in distort, `copy_opacity`), so use only operations that behave the same in both, and test on both.

8. **Contract assertions at engine boundaries:** `compose_cover()`, `build_spine()` and `screen_over()` validate RGBA mode, dimension bounds and parameter ranges at call sites; fail fast on invalid state.

9. **Logo auto-discovery:** `_auto_logo(assets_dir, stem)` in `cli/main.py`, `gui/control_tab.py`, and `web/server.py` resolves logo files by checking `.png` then `.webp` extensions. GUI and web server must use this — never hardcode `logo_paths = {"top": None, "bottom": None}`.

10. **Simplicity is the preferred path.** Before implementing a solution, ask: does the platform, framework, or language already provide a canonical mechanism for this problem? If yes, use it. Custom workarounds layered on top of other workarounds are a signal that the wrong direction was chosen — stop, step back, and find the direct route. Complexity is permitted when simplicity genuinely cannot meet the requirement, not as a default.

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

# With web server support
pip install -e ".[dev,web]"

# With desktop GUI support
pip install -e ".[dev,gui]"

# Full stack (all extras)
pip install -e ".[dev,web,gui]"
```

### Running the CLI

```bash
# Via script (sets PYTHONPATH automatically)
./run.sh render --profile mvs

# Via installed entrypoint
box3d render --profile mvs

# Desktop GUI (two tabs: Control + Designer)
box3d-gui

# Direct module
python -m cli.main render --profile mvs
```

### Running Tests

```bash
# Unit + integration tests — always run this
pytest tests/test_v2.py -v

# Web API tests (requires [web] extra)
pytest tests/test_web.py -v

# Full suite (adds web API and visual snapshots)
pytest tests/ -v

# Visual report: every profile and option, page template in tests/visual_report.html
python tests/run_visual_tests.py
python tests/run_visual_tests.py --open     # Open HTML report
python tests/run_visual_tests.py --workers 8
python tests/run_visual_tests.py --covers <dir>   # own covers: <dir>/<profile>/<game>.png

# CLI structural validation
./test_cli_variations.sh
```

### Data Directory Structure

On first run, the following structure is created (at project root in dev mode, next to executable in frozen mode):

```
data/
├── inputs/
│   ├── covers/     ← Input .webp/.png/.jpg cover images
│   └── marquees/   ← Optional per-game spine logos
└── output/
    ├── converted/  ← Rendered 3D box output
    ├── temp/       ← Pipeline scratch (currently unused)
    └── logs/       ← Log files (if --log-file used)
```

---

## Optional Components

### Web Control Center (`web/`)

Requires `pip install -e ".[web]"` (FastAPI, Uvicorn, httpx).

```bash
box3d serve                  # Default: http://127.0.0.1:8000
box3d serve --host 0.0.0.0 --port 9000
```

**API endpoints in `web/server.py`:**

| Method | Path | Description |
|---|---|---|
| GET | `/api/profiles` | List discovered profiles with dimensions |
| POST | `/api/validate-path` | Check directory existence |
| POST | `/api/render` | Start async batch render |
| POST | `/api/check` | Pre-batch cover check |
| POST | `/api/test-cover` | One cover with the given options; returns the image, saves nothing |
| GET | `/api/progress` | Server-Sent Events stream (real-time progress) |
| POST | `/api/open-folder` | Open native file manager |
| GET | `/api/preview/{filename}` | Serve rendered images |

Static mounts: `/designer/` → Designer Pro, `/` → Control Center SPA (`web/ui/`).

### Desktop GUI (`gui/`)

Requires `pip install -e ".[gui]"` (CustomTkinter).

```bash
box3d-gui
```

Two-tab interface. Entry point: `gui/app.py:main`.

| Tab | Module | Description |
|---|---|---|
| **Control** | `gui/control_tab.py` | Full feature parity with the web Control Center: profile selector, paths, render options, RGB tint, live preview, summary dialog |
| **Designer** | `gui/designer_tab.py` | Visual profile geometry editor: load template, drag spine/cover/logo/marquee objects, edit quad corners, configure spine layout slots, import/export `profile.json`, live JSON preview |

The `gui/designer_engine.py` module handles all canvas interaction (zoom, pan, drag, resize, hit-testing) and is kept free of any UI framework widgets. `gui/constants.py` holds the shared colour palette used by all GUI modules.

---

## CI/CD

### GitHub Actions

- **`ci.yml`** — Runs on push to `main` and all PRs. Tests Python 3.11, 3.12, 3.13 in matrix. Cancels in-flight runs on new commits.
- **`release.yml`** — Triggered by `v*` tags. Runs the full test suite first, then builds standalone executables for Windows x64 and Linux x64 via PyInstaller (`hooks/hook-wand.py` bundles ImageMagick; the built CLI must render a cover) and publishes only when both builds pass. Bundles: CLI + GUI executables, `profiles/`, `web/ui/`, `tools/`.

### Install command used in CI

```bash
sudo apt-get install -y libmagickwand-6.q16-dev
pip install -e ".[dev,web]"
pytest tests/ -v --tb=short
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
- **Comments:** Mix of English and Portuguese found in existing code — either is acceptable

---

## Adding a New Profile

1. Create `profiles/<name>/` directory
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
  "spine_color": <"#rrggbb": plain spine instead of the blurred cover, optional>,
  "spine_darken": <0–255: dark layer over the blurred spine, optional, default 180>,
  "cover_fit": "stretch",
  "spine_source_frac": 0.20,
  "spine_layout": {
    "game":   { "max_w": <int>, "max_h": <int>, "center_y": <int>, "rotate": <deg> },
    "top":    { "max_w": <int>, "max_h": <int>, "center_y": <int>, "rotate": <deg> },
    "bottom": { "max_w": <int>, "max_h": <int>, "center_y": <int>, "rotate": <deg> },
    "logo_alpha": <0.0–1.0>
  }
}
```

All pixel coordinates are within the `template_size` canvas. No dimension may exceed 8192px.

---

## Common CLI Options Reference

```bash
box3d render --profile <name>
  --input <dir>           Source directory (default: data/inputs/covers)
  --output <dir>          Output directory (default: data/output/converted)
  --workers <n|auto>      Parallel workers (default: 4; "auto" = os.cpu_count())
  --blur-radius <n>       Spine background blur 0–100 (default: 20)
  --darken <n>            Spine dark overlay alpha 0–255 (profile default: spine_darken, or 180)
  --rgb <R,G,B>           RGB channel scaling (default: 1.0,1.0,1.0)
  --cover-fit <mode>      stretch | fit | crop (profile default)
  --spine-source <mode>   left | right | center (profile default)
  --warp-kernel <kernel>  robidoux | robidoux-sharp | mitchell | catrom (default: robidoux = most faithful; catrom = sharpest)
  --template-opacity <f>  Template lighting opacity 0.0–1.0 (default: 1.0; lower = attenuated)
  --top-logo <path>       Override path to top spine logo
  --bottom-logo <path>    Override path to bottom spine logo
  --marquees-dir <dir>    Per-game marquee directory (default: data/inputs/marquees)
  --output-format <fmt>   webp | png (default: webp)
  --skip-existing         Skip already-rendered files
  --dry-run               Validate inputs without rendering
  --test [GAME]           Render one cover to box3d-test.* in the output directory and stop
  --no-rotate             Disable logo rotation on spine
  --no-spine              Skip spine strip entirely — render cover face only
  --shadow                Soft shadow under the box (enlarges the canvas)
  --reflection            Fading reflection below the box (enlarges the canvas)
  --spine-title           Write the title (from the file name) on spines without a game logo
  --title-names <file>    gamelist.xml or MAME DAT (XML) with full names (implies --spine-title)
  --title-font <file>     TTF/OTF font for the title (implies --spine-title; default: Barlow Condensed Bold)
  --no-logos              Skip all spine logo overlays (game marquee + fixed top/bottom)
  --no-game-logo          Skip per-game marquee logo only (fixed top/bottom logos kept)
  --no-fixed-logos        Skip fixed top/bottom system logos only (game marquee kept)
  --verbose               DEBUG-level logging
  --log-file <path>       Write log to file

box3d check --profile <name>  Report small, wrong-shape, blurry, blank, unreadable or duplicate covers
                              (--input, --workers; exit code 1 when something is found)
  --copy-small <dir>      Copy the small covers there, to enlarge them with another program
box3d profiles list       List all discovered profiles
box3d profiles validate   Check template.png exists for each profile
box3d designer            Open Box3D Designer Pro in browser
box3d serve               Start web Control Center (requires [web] extra)
  --host <ip>             Bind address (default: 127.0.0.1)
  --port <n>              Port (default: 8000)
```

---

## Visual Editor

`tools/box3d_designer_pro/index.html` is a self-contained browser UI for visually designing profile geometry (quad placement, spine layout). Open it directly in a browser — no server needed. Also served at `/designer/` when the web server is running.

The same Designer capability is available natively in the desktop GUI (`box3d-gui`) as the **Designer** tab, built on `gui/designer_tab.py` + `gui/designer_engine.py`.

---

## Important Constraints

- **Do not add I/O to engine modules** — they must remain pure rendering functions
- **Do not add rendering logic to core modules** — keep the layer separation
- **Do not add temp file writes** — all intermediate images stay in RAM
- **OOM ceiling is 8192px** — do not raise or remove this limit without a security review
- **Input formats are an allowlist** — `_safe_open()` detects the format from content and names the decoder explicitly; never let ImageMagick guess the format or open a path itself (its MVG/MSL/PS readers can read files and run commands)
- **Circuit breaker thresholds** (`_CB_MAX_CONSECUTIVE = 10`, `_CB_PCT_THRESHOLD = 0.20`, min 3 errors) are regression-tested — change only with justification
- **Profile path traversal checks in `registry.py`** — do not weaken the `^[a-zA-Z0-9_-]+$` validation
- **BUG-04 ordering:** `on_progress` is called *before* circuit breaker evaluation so the triggering item is always reported to the UI — preserve this ordering
- **Logo paths in GUI and web server** — always call `_auto_logo(profile.root / "assets", stem)` when building `logo_paths` for `RenderPipeline`; never hardcode `None`
