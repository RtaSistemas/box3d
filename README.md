# box3d

[![CI](https://github.com/RtaSistemas/box3d/actions/workflows/ci.yml/badge.svg)](https://github.com/RtaSistemas/box3d/actions/workflows/ci.yml)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

**3D box art renderer for retro game collections — plugin profiles, CLI and desktop GUI.**

`box3d` takes flat front-cover images and renders them as photorealistic 3D boxes: warped spine, logo overlays, baked shading — ready for EmulationStation, Pegasus, or any launcher that supports boxart.

<img width="1914" height="961" alt="clip1" src="https://github.com/user-attachments/assets/19364670-138c-4d64-afe1-f70c5c0c50ac" />

---

```
covers/sf2.webp  +  profiles/mvs/  →  output/sf2.webp
```

---

## Table of Contents

- [Features](#features)
- [Requirements](#requirements)
- [Installation](#installation)
- [Quick Start](#quick-start)
- [CLI Reference](#cli-reference)
- [Desktop GUI](#desktop-gui-1)
- [Architecture](#architecture)
- [Compositing Pipeline](#compositing-pipeline)
- [Profiles](#profiles)
- [Box3D Designer Pro](#box3d-designer-pro)
- [Testing](#testing)
- [Contributing](#contributing)
- [Changelog](#changelog)
- [License](#license)

---

## Features

| Feature | Description |
|---|---|
| **Plugin profiles** | Add new box styles by dropping a directory into `profiles/` — zero code changes |
| **Parallel rendering** | `ThreadPoolExecutor` with configurable workers; `--workers auto` uses all CPU cores |
| **ImageMagick engine** | Every image operation runs in ImageMagick, in-process through Wand; the cover is resampled only once, straight from the original pixels |
| **Batch circuit breaker** | Aborts after 10 consecutive errors or when errors exceed 20 % of processed files |
| **OOM hardening** | Hard 8 192 px ceiling at two independent layers; immune to pixel-bomb inputs |
| **Zero-disk-churn** | All intermediate images live in RAM — no temp files |
| **Faithful colours** | The template is blended in sRGB, the space it was authored in, so the artwork is not washed out |
| **Selectable warp filter** | `--warp-kernel robidoux` (default, most faithful), `robidoux-sharp`, `mitchell` or `catrom` (sharpest) |
| **Shadow and reflection** | `--shadow` and `--reflection` stand the box on a transparent ground; they work with any profile |
| **Spine title** | `--spine-title` writes the game name on spines without a logo, as large as fits, on one or two lines |
| **Cover check** | `box3d check` reports small, wrong-shape, blurry, blank, unreadable and duplicate covers before a batch |
| **Visual profile editor** | Box3D Designer Pro, a tab of the desktop GUI |
| **Desktop GUI** | `box3d-gui`: every render option, cover check, test cover, live preview and cancel, with remembered settings |
| **Standalone executables** | PyInstaller `--onefile` builds for Linux x86-64 and Windows x86-64 |
| **Multiple output formats** | WebP (q 95, default) or lossless PNG |
| **Incremental batches** | `--skip-existing` skips already-rendered outputs |
| **Test cover** | `--test [GAME]` renders one cover with the chosen options, to approve the look before the batch |
| **Dry-run validation** | `--dry-run` validates inputs and reports without writing any files |
| **Cooperative cancellation** | `stop_event` parameter on `RenderPipeline.run()` — clean thread-safe cancellation without exception injection |

---

## Requirements

| Component | Version |
|---|---|
| Python | 3.11 or later |
| ImageMagick library | 6.9 or 7 (downloaded automatically on Linux x86-64) |
| Wand | ≥ 0.6.13 (installed by pip) |
| OS | Linux · macOS · Windows |

---

## Installation

### ImageMagick

**Linux x86-64:** nothing to install. If the library is missing, box3d downloads the official
AppImage (33 MB, SHA-256 checked) on the first render and extracts it to `data/tools/`; FUSE is
not needed. The system package is used when present and renders about twice as fast.

On other platforms, or to use the system package, install ImageMagick 6.9 or 7:

```bash
sudo apt install libmagickwand-dev           # Debian / Ubuntu
brew install imagemagick                    # macOS
choco install imagemagick                   # Windows (or the "dll" installer from imagemagick.org)
```

The standalone executables already include it.

### Development install

```bash
git clone https://github.com/RtaSistemas/box3d.git
cd box3d

python3.11 -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate

pip install -e .            # full CLI
```

### With desktop GUI

<img width="1920" height="1032" alt="Control" src="https://github.com/user-attachments/assets/a2c54c26-f69a-423e-8413-ca9cc4eca101" />

```bash
pip install -e ".[gui]"     # adds CustomTkinter
box3d-gui                   # opens two-tab window: Control + Designer
```

### With dev dependencies (tests)

```bash
pip install -e ".[dev]"
```

### Pre-built standalone executables

No Python required. Download from the [Releases page](https://github.com/RtaSistemas/box3d/releases):

| Platform | Asset |
|---|---|
| Linux x86-64 | `box3d-linux-x64` |
| Windows x86-64 | `box3d-windows-x64.exe` |

On first launch the executable automatically creates the directory structure it needs next to itself.

---

## Quick Start

### CLI

```bash
# Drop flat cover images into the default input directory
cp /path/to/covers/*.webp data/inputs/covers/

# Render with the MVS (Neo Geo) profile
box3d render --profile mvs

# Output appears in data/output/converted/
```

### Desktop GUI

```bash
pip install -e ".[gui]"
box3d-gui
```

The GUI has two tabs:
- **Control** — choose the profile, folders and options, see the finished box at once, render the batch
- **Designer** — visual profile editor beside the finished box (drag the pieces, undo, save, import/export `profile.json`)


### Dry-run (validate without rendering)

```bash
box3d render --profile mvs --dry-run --verbose
```

---

## CLI Reference

### Global options

These apply to **all commands** and must appear **before** the subcommand.

```
box3d [global options] <command> [command options]
```

| Option | Default | Description |
|---|---|---|
| `--profiles-dir` | `profiles/` next to the exe | Path to the profiles directory |
| `--verbose` / `-v` | — | Enable DEBUG-level logging |
| `--log-file` | — | Write log to a file (`""` uses `data/output/logs/box3d.log`) |

---

### `render`

Renders all cover images in the input directory using the specified profile.

<img width="1914" height="964" alt="clip3" src="https://github.com/user-attachments/assets/b9c7f211-365f-4e65-a81d-713164b451bc" />

```
box3d render --profile <name> [options]
```

| Option | Short | Default | Description |
|---|---|---|---|
| `--profile` | `-p` | *(required)* | Profile name (must exist in `profiles/`) |
| `--input` | `-i` | `data/inputs/covers/` | Source directory containing cover images |
| `--output` | `-o` | `data/output/converted/` | Output directory |
| `--workers` | `-w` | `4` | Parallel threads, or `auto` for `os.cpu_count()` |
| `--blur-radius` | `-b` | `20` | Gaussian blur on spine background (`≥ 0`) |
| `--darken` | `-d` | profile default | Spine dark overlay alpha (`0`–`255`); overrides the `spine_darken` of the profile |
| `--rgb` | `-R` | `1.0,1.0,1.0` | RGB channel multipliers, comma-separated (e.g. `0.9,0.9,1.1`) |
| `--cover-fit` | `-c` | *(profile default)* | `stretch` · `fit` · `crop` |
| `--spine-source` | | *(profile default)* | Edge sampled for spine: `left` · `right` · `center` |
| `--no-rotate` | `-r` | — | Disable logo rotation on the spine |
| `--shadow` | | — | Soft shadow where the box touches the ground (canvas grows on the sides and bottom) |
| `--reflection` | | — | Fading reflection below the box (canvas grows at the bottom) |
| `--no-logos` | `-l` | — | Skip all spine logo overlays |
| `--spine-title` | | — | Write the game title, taken from the file name, on spines without a game logo |
| `--title-names` | | — | `gamelist.xml` or MAME / FinalBurn Neo DAT (XML) with full game names, for files such as `kof98.png` (implies `--spine-title`) |
| `--title-font` | | Barlow Condensed Bold | TTF/OTF font for the title (implies `--spine-title`) |
| `--top-logo` | | — | Override path to top spine logo |
| `--bottom-logo` | | — | Override path to bottom spine logo |
| `--marquees-dir` | | `data/inputs/marquees/` | Per-game marquee directory |
| `--output-format` | `-f` | `webp` | `webp` or `png` |
| `--skip-existing` | `-s` | — | Skip covers that already have an output file |
| `--dry-run` | | — | Validate inputs without writing any files |
| `--test [GAME]` | | — | Render one cover to `box3d-test.*` in the output directory and stop: the first, or the one whose file name contains `GAME` |

**Examples:**

```bash
# Render all covers with 8 workers, PNG output
box3d render -p arcade -w 8 --output-format png

# Tinted spine (slight blue shift)
box3d render -p mvs --blur-radius 30 --darken 200 --rgb 0.85,0.85,1.0

# Incremental — only process new covers
box3d render -p dvd --skip-existing

# Full names on the spine for covers with MAME short names
box3d render -p mvs --title-names ~/roms/neogeo/gamelist.xml

# Use all available CPU cores
box3d render -p mvs --workers auto
```

---

### `check`

```bash
box3d check --profile mvs                 # check data/inputs/covers/
box3d check -p mvs -i ~/covers -w auto
box3d check -p dvd -i ~/covers --copy-small ~/small
```

Reads every cover before a long batch and reports the ones to look at. It never changes or skips
a file. Exit code `1` means that something was found.

| Finding | Meaning |
|---|---|
| `small` | The cover must be enlarged more than 1.25x to fill the box face of that profile |
| `wrong shape` | Proportions more than 15 % away from the box, for example a square cover with `dvd` (needs `cover_aspect` in the profile) |
| `blurry` | Visibly out of focus |
| `blank` | Practically a single colour |
| `unreadable` | Corrupt, truncated or not a supported image |
| `look alike` | Nearly the same picture as another cover (a hint: series covers can look alike) |
| `same output file` | For example `game.png` and `game.jpg`: only one render survives |

**Small covers.** `--copy-small DIR` copies them to `DIR` with their subfolders, so that you can enlarge them
with a program made for that. `DIR` must be outside the covers directory. A cover that is already in `DIR`,
with any extension, is kept: running the check again never replaces an enlarged one. Then render `DIR` first
and the rest after it, into the same output:

```bash
box3d render -p dvd -i ~/small  -o ~/boxes
box3d render -p dvd -i ~/covers -o ~/boxes --skip-existing
```

---

### `profiles`

```bash
box3d profiles list       # List all discovered profiles with dimensions
box3d profiles validate   # Report profiles that cannot be used and why
```

---

## Desktop GUI

`pip install -e ".[gui]"`, then `box3d-gui`; or download the `box3d-gui-*` executable.

| Control tab | What it does |
|---|---|
| **Profile** | "Change" shows a picture of every profile in `profiles/`; from there, reload them or open one in the Designer |
| **Paths** | Covers, output, marquees and names list, each with a file picker |
| **Covers** | The list of covers, with search and the filters *No marquee*, *Small* and *Failed*. "Check covers" runs `box3d check`; "Copy small to…" also copies the small covers to a folder |
| **Preview** | The finished box of the cover chosen in the list, drawn again whenever an option changes. Nothing is saved |
| **Spine, Effects, RGB tint, Output** | Every option of `box3d render`. *auto* uses the value of the profile |
| **Spine logos** | Choose or remove the top, bottom and fallback logos: they are saved in `profiles/<name>/assets/`. The switches only turn them off for the render |
| **Start render** | Progress, time left and log; the same button cancels. "Retry failed" renders only the covers that failed |

The settings are remembered. The **Designer** tab is described in [Box3D Designer Pro](#box3d-designer-pro).

---

## System Diagrams

### Three-tier architecture

```mermaid
graph TD
    subgraph CLI["cli/ — Thin wiring layer"]
        A[main.py\nargparse + command handlers]
        B[bootstrap.py\npath resolution · first-run setup]
        C[utils.py\nparse_rgb_str]
    end

    subgraph Core["core/ — Domain + orchestration"]
        D[models.py\nProfile · RenderOptions · Quad · …]
        E[registry.py\nprofile discovery · JSON validation\npath-traversal protection]
        F[pipeline.py\nThreadPoolExecutor · circuit breaker\n⚠ only module that reads/writes disk]
    end

    subgraph Engine["engine/ — Pure rendering primitives"]
        G[perspective.py\nImageMagick distort Perspective\nstretch · fit · crop]
        H[blending.py\nalpha-weighted sRGB Screen\ncolour matrix · opacity]
        I[spine_builder.py\nsample → blur → darken → logos]
        J[compositor.py\norchestrates G H I for one cover]
    end

    subgraph Optional["Optional components"]
        L[gui/app.py\nCustomTkinter · Control + Designer tabs]
    end

    A --> D & E & F
    F --> J
    J --> G & H & I
    L --> F

    style CLI fill:#1e3a5f,color:#cce
    style Core fill:#1a3a2a,color:#cec
    style Engine fill:#3a1a2a,color:#ecc
    style Optional fill:#2a2a1a,color:#eec
```

### Rendering pipeline — step by step

```mermaid
flowchart TD
    INPUT([Input: cover.webp])
    SAFE[_safe_open\ndownscale if > 8192 px\nconvert to RGBA]

    subgraph SPINE["Spine generation  (engine/spine_builder.py)"]
        S1[Sample edge strip\nleft · right · center]
        S2[GaussianBlur\nblur_radius]
        S3[Darken overlay\nRGBA multiply]
        S4[Composite logos\ngame · top · bottom]
    end

    subgraph WARP["Perspective warp  (engine/perspective.py)"]
        W1[Select source region\nstretch · fit · crop]
        W2[distort Perspective\nEWA filter, one pass\nanti-aliased edges]
    end

    subgraph COMPOSITE["Compositing  (engine/compositor.py)"]
        C1[Step 1 — Spine warp\nonto transparent canvas]
        C2[Step 2 — Cover warp\nPorter-Duff over]
        C3[Step 3 — Screen blend\ntemplate overlay  sRGB]
    end

    OUTPUT([Output: rendered_box.webp])

    INPUT --> SAFE
    SAFE --> S1
    S1 --> S2 --> S3 --> S4

    SAFE --> W1
    S4  --> W1
    W1  --> W2 --> C1
    C1 --> C2 --> C3 --> OUTPUT

    style SPINE   fill:#1e2a3a,color:#adf
    style WARP    fill:#2a1e3a,color:#daf
    style COMPOSITE fill:#1e3a1e,color:#afa
```

### Profile discovery flow

```mermaid
flowchart LR
    CLI([box3d render\n--profile mvs])
    REG[ProfileRegistry\nprofiles/]

    subgraph VALID["Validation chain"]
        V1[Name regex\n^a-zA-Z0-9_- only]
        V2[profile.json\ntype + range checks]
        V3[template.png\nexists · RGBA · ≤ 8192 px]
        V4[OOM ceiling\nall dims ≤ 8192 px]
    end

    P[(profiles/mvs/\nprofile.json\ntemplate.png\nassets/)]
    PIPE[RenderPipeline]

    CLI --> REG --> V1 --> V2 --> V3 --> V4
    P   --> REG
    V4  --> PIPE

    style VALID fill:#2a1a1a,color:#fcc
```

### Batch pipeline and circuit breaker

```mermaid
flowchart TD
    START([run batch])
    COVERS[scan covers_dir\n*.webp · *.png · *.jpg]
    POOL[ThreadPoolExecutor\nworkers = 1 … N]
    PROC[_process_one\ncompose_cover → save]
    CB{circuit breaker}
    OK[✓ succeeded]
    FAIL[✗ failed]
    SKIP[⏭ skip_existing]
    CB_TRIP([abort batch\nbreaker tripped])
    DONE([RenderSummary\ntotal · succeeded · failed · elapsed])

    START --> COVERS --> POOL
    POOL  --> PROC
    PROC  --> OK & FAIL & SKIP
    OK & FAIL & SKIP --> CB
    CB -- consecutive ≥ 10\nor errors > 20 % of ≥ 3 --> CB_TRIP
    CB -- ok --> POOL
    POOL -- all done --> DONE

    style CB_TRIP fill:#5a1a1a,color:#faa
    style DONE    fill:#1a3a1a,color:#afa
```

---

## Architecture

```
box3d/
├── cli/
│   ├── main.py          ← argparse wiring, command handlers, logging setup
│   ├── bootstrap.py     ← PyInstaller-aware path resolution (_BUNDLE, _DATA, _PROFILES)
│   │                       first-run folder creation and profile copying
│   └── utils.py         ← parse_rgb_str() helper
│
├── core/                ← Domain types and orchestration — no rendering logic
│   ├── models.py        ← Frozen dataclasses: Profile, RenderOptions, RenderSummary, …
│   ├── registry.py      ← Plugin discovery, JSON validation, path-traversal protection
│   ├── titles.py        ← Spine titles from file names, gamelist.xml or MAME DATs
│   ├── triage.py        ← Pre-batch cover check: turns measurements into findings
│   └── pipeline.py      ← Batch render orchestrator (ThreadPoolExecutor + circuit breaker)
│
├── engine/              ← Pure rendering primitives — no I/O, no profiles, no global state
│   ├── perspective.py   ← ImageMagick perspective distort (EWA) + stretch/fit/crop
│   ├── blending.py      ← screen_over, scale_alpha, apply_color_matrix, smooth_alpha
│   ├── spine_builder.py ← 2-D spine strip: sample → blur → darken → logo composite
│   ├── measure.py       ← Contrast, sharpness and fingerprint of a cover
│   ├── title.py         ← Game title for spines without a logo (bundled font in fonts/)
│   ├── ground.py        ← Shadow and reflection under the finished box
│   └── compositor.py    ← Per-cover entry point; coordinates all engine modules
│
├── gui/                 ← Optional desktop GUI (pip install .[gui], CustomTkinter)
│   ├── app.py           ← Thin entry point: window, header and tab navigation
│   ├── constants.py     ← Shared colour palette and font constants
│   ├── control_tab.py   ← Control Center tab (options, live preview, batch)
│   ├── jobs.py          ← Work in a thread, answer in the window
│   ├── profile_picker.py ← Pictures of all profiles, to choose one
│   ├── widgets.py       ← Widgets of the tabs (cover list, preview, sliders)
│   ├── designer_tab.py  ← Designer Pro tab (drawing, finished box, undo, save)
│   └── designer_engine.py ← Pure canvas engine (zoom/pan, quads, logo spaces, hit-testing)
│
├── profiles/            ← Plugin bundles (JSON + template + assets)
│   ├── mvs/             ← Neo Geo MVS cartridge  703 × 1 000 px
│   │   ├── profile.json
│   │   ├── template.png
│   │   └── assets/
│   │       ├── logo_top.png
│   │       ├── logo_bottom.png
│   │       └── logo_game.png
│   ├── arcade/          ← Arcade cabinet  665 × 907 px
│   ├── dvd/             ← DVD case  1109 × 2000 px
│   └── …                ← eleven more, see Built-in profiles
│
├── tools/
│   └── fix_template_alpha.py  ← smooths the edge of a template
│
└── tests/
    ├── test_v2.py       ← unit + integration tests
    ├── test_gui.py      ← the real window (skipped without a display)
    ├── visual/          ← snapshot tests against committed PNG baselines
    ├── run_visual_tests.py  ← visual report (page: visual_report.html)
    └── assets/          ← Fixtures: cover, marquee, logos, templates
```

### Design Principles

**1. Three-tier layered architecture.**  
`cli/` parses and validates, `core/` orchestrates, `engine/` renders. No cross-layer imports in the wrong direction.

**2. Profiles as zero-code plugins.**  
Drop a directory containing `profile.json` + `template.png` into `profiles/` and it is immediately discovered. The registry applies strict validation (`^[a-zA-Z0-9_-]+$` name regex, type checking on every field) before any profile reaches the engine.

**3. Pure-function rendering.**  
Every `engine/` function accepts and returns in-memory ImageMagick images and never modifies its arguments. No disk I/O, no global state, no side effects. Thread-safe by construction.

**4. Defense-in-depth memory safety.**  
OOM protection exists at two independent layers: profile load time (geometry validation, hard 8 192 px ceiling) and image open time (`_safe_open()` downscales to 8 192 px). A pathological input cannot exhaust RAM even if one layer is bypassed.

**5. Zero-disk-churn.**  
All intermediate images (spine strip, warped cover, blended result) stay in RAM. The only writes are the final output files. No temp directories.

**6. Observable pipeline.**  
`RenderPipeline.run()` accepts an `on_progress` callback invoked after each cover completes. The CLI prints it and the GUI shows it in the progress bar.

---

## Compositing Pipeline

Each cover goes through four steps inside `engine/compositor.py`:

```
transparent canvas  (template_size)
        │
        ├─ 1. Perspective warp — spine strip
        │       build_spine() → warp(spine_quad)
        │
        ├─ 2. Perspective warp — front cover
        │       fit_box(mode) → warp(cover_quad)   (straight from the original)
        │
        ├─ 3. Alpha-weighted Screen blend — template overlay
        │       screen_over(canvas, template)
        │
        └─ 4. Save  (WebP q 95  or  PNG lossless)
```

**Alpha-weighted Screen blend (step 3):** Standard Screen blend washes out dark covers because near-transparent template pixels still contribute luminance. Weighting by `template_alpha / 255` means zero contribution where the template is fully transparent — the correct physical model.

**Silhouette:** the output alpha is the union of the spine, cover and template layers. The Porter-Duff `over` operator produces it directly, so no separate clipping mask is needed.

<img width="1914" height="971" alt="clip4" src="https://github.com/user-attachments/assets/e70a2344-274c-4abb-bdad-47725e501e44" />

---

## Profiles

### Built-in profiles

| Name | Box style | Template size | Cover fit | Spine source |
|---|---|---|---|---|
| `mvs` | Neo Geo MVS cartridge | 703 × 1 000 px | stretch | left |
| `arcade` | Arcade cabinet | 665 × 907 px | stretch | left |
| `dvd` | DVD case | 1 109 × 2 000 px | stretch | left |
| `bluray` | Blue Blu-ray case, PS4-like proportions | 1 243 × 2 000 px | stretch | left |
| `switch` | Clear case, red spine, Switch-like | 1 048 × 2 000 px | stretch | left |
| `wii` | White DVD-size case, Wii-like | 1 206 × 2 000 px | stretch | left |
| `wii-red` | Red DVD-size case, Wii-like | 1 206 × 2 000 px | stretch | left |
| `superfamicom` | Upright cardboard box, Super Famicom-like | 1 086 × 2 000 px | stretch | left |
| `snes` | Landscape cardboard box, SNES-like, black spine | 1 945 × 1 600 px | stretch | left |
| `gba` | Square cardboard box, GBA-like | 2 038 × 2 000 px | stretch | right |
| `cd` | CD jewel case with a black tray strip, white spine | 1 631 × 1 600 px | stretch | left |
| `saturn` | Tall jewel case, Saturn-like | 1 281 × 2 000 px | stretch | left |
| `ds` | Black DS-size case | 1 562 × 1 600 px | stretch | right |
| `3ds` | White 3DS-size case | 1 577 × 1 600 px | stretch | left |

The last twelve are original drawings, without brands or third-party artwork.

### Folder structure

```
profiles/ps2/
├── profile.json          ← required
├── template.png          ← required (RGBA, max 8 192 × 8 192 px)
└── assets/               ← optional
    ├── logo_top.png      ← placed at top of spine
    ├── logo_bottom.png   ← placed at bottom of spine
    └── logo_game.png     ← fallback if no per-game marquee is found
```

Supported extensions for logo files: `.png`, `.webp`, `.jpg`, `.jpeg`, `.bmp`, `.tiff`.

### Game logo resolution order

For each cover, the game logo on the spine is resolved in this order:

1. `data/inputs/marquees/<cover-stem>.*` — per-game marquee matched by filename stem.
2. `profiles/<name>/assets/logo_game.*` — profile-level fallback.
3. `None` — spine rendered without a game logo.

### Creating a profile

#### Step 1 — Scaffold

```
profiles/ps2/
├── profile.json
└── template.png
```

#### Step 2 — Author `profile.json`

```json
{
  "name": "ps2",
  "description": "PlayStation 2 DVD case",
  "version": "1.0.0",
  "template_size": { "width": 550, "height": 770 },
  "spine": { "width": 55, "height": 690 },
  "cover": { "width": 430, "height": 690 },
  "spine_quad": {
    "tl": [4,  40], "tr": [59, 22],
    "br": [59, 748], "bl": [4, 730]
  },
  "cover_quad": {
    "tl": [59,  22], "tr": [490,  68],
    "br": [490, 702], "bl": [ 59, 748]
  },
  "spine_source_frac": 0.20,
  "spine_source": "left",
  "cover_aspect": 0.705,
  "cover_fit": "stretch",
  "spine_layout": {
    "game":   { "max_w": 45, "max_h": 240, "center_y": 350, "rotate": -90 },
    "top":    { "max_w": 45, "max_h":  90, "center_y": 110, "rotate": -90 },
    "bottom": { "max_w": 45, "max_h":  60, "center_y": 620, "rotate": -90 },
    "logo_alpha": 0.85
  }
}
```

#### Step 3 — Visual alignment with Designer Pro

```bash
box3d-gui        # Designer tab
```

Load your `template.png`, add the cover and the spine, put their corners on the template, move the logo
spaces on the spine, and click **Save**. The finished box is drawn beside it while you work.

#### Step 4 — Test

```bash
box3d render --profile ps2 --dry-run --verbose
box3d render --profile ps2 --input tests/assets/ --output /tmp/ps2-test/
```

### Profile JSON Schema

| Field | Type | Required | Description |
|---|---|---|---|
| `name` | string | yes | Identifier (must match directory name) |
| `description` | string | no | Human-readable description |
| `version` | string | no | Semver string |
| `template_size` | `{width, height}` | yes | Pixel dimensions of `template.png` (max 8 192 px) |
| `spine` | `{width, height}` | yes | Logical spine strip dimensions |
| `cover` | `{width, height}` | yes | On-screen size of the cover face |
| `cover_aspect` | float | no | Real width ÷ height of the printed cover (DVD: `0.705`). Used by `fit` and `crop`; the quad is no substitute, because perspective narrows it |
| `spine_color` | `#rrggbb` | no | Plain spine in this colour instead of the blurred cover; `--blur-radius` and `--darken` then have no effect. The title then has no outline: white on a dark colour, grey on a light one |
| `spine_darken` | int | no | Darkness of the blurred spine, `0` (as the cover) to `255` (black); default `180`. The light ones, such as `gba`, use `60`. `--darken` overrides it |
| `spine_quad` | `{tl, tr, br, bl}` | yes | Spine warp target quad in template space |
| `cover_quad` | `{tl, tr, br, bl}` | yes | Cover warp target quad in template space |
| `spine_source_frac` | float | no | Fraction of cover width to sample (default `0.20`) |
| `spine_source` | `left\|right\|center` | no | Cover edge sampled for spine background |
| `cover_fit` | `stretch\|fit\|crop` | no | How the cover fills the `cover` quad |
| `spine_layout.game` | `{max_w, max_h, center_y}` | yes | Game-logo slot |
| `spine_layout.top` | `{max_w, max_h, center_y}` | no | Top-logo slot |
| `spine_layout.bottom` | `{max_w, max_h, center_y}` | no | Bottom-logo slot |
| `spine_layout.logo_alpha` | float 0–1 | no | Logo opacity (default `0.85`) |
| `spine_layout.*.rotate` | int (degrees) | no | Rotation per slot (negative = CW) |

Each quad point is `[x, y]` in pixel coordinates within `template_size`.

### Custom profiles directory

```bash
# Load profiles from any path
box3d --profiles-dir ~/my-profiles render --profile ps2

# Windows executable
.\box3d-windows-x64.exe --profiles-dir C:\MyProfiles render --profile ps2
```

---

## Standalone executable — first run

On first launch, the executable creates the entire working tree next to itself:

```
<exe-directory>/
├── profiles/                ← editable copy of built-in profiles
│   ├── mvs/
│   │   ├── profile.json
│   │   ├── template.png
│   │   └── assets/
│   ├── arcade/
│   └── …
├── data/
│   ├── inputs/
│   │   ├── covers/          ← drop your flat cover images here
│   │   └── marquees/        ← per-game spine logos (matched by filename stem)
│   └── output/
│       ├── converted/       ← rendered 3-D box art written here
│       └── logs/            ← log files when --log-file is used
└── instructions.txt         ← generated quick-start guide
```

> Later versions add new built-in profiles to `profiles/` and update the ones you never edited. Edited profiles are never overwritten.

---

## Box3D Designer Pro

<img width="1914" height="965" alt="clip2" src="https://github.com/user-attachments/assets/202f73a0-95c5-4768-a949-bf1c921b171a" />

A visual editor for authoring and editing profiles: the **Designer** tab of `box3d-gui`.

| Part | What it does |
|---|---|
| **Profile** | "Open…" shows a picture of every profile; "New" starts an empty one. "Save" writes to `profiles/` and stays here; "Use in Control" also selects the profile for rendering. Import and export any `profile.json` |
| **Template** | Load the box image (PNG, JPEG, WebP, BMP or TIFF). "Fix alpha" softens its edges; nothing is written until you save |
| **Objects** | Cover, spine and, on the spine, the spaces for the top, game and bottom logos |
| **Drawing** | Drag a corner or a whole piece. A logo space moves along the spine, and a corner changes its size. Arrows move 1 px, with Shift 10 px |
| **Finished box** | Drawn again after every change, with the cover you choose. While the spine is selected, sample logos fill the empty spaces |
| **Numbers** | Position, flat size, corners, logo spaces, render settings and the JSON, always up to date |
| **Undo / Redo** | Ctrl+Z and Ctrl+Y, up to 100 steps |

Before changes are lost (closing the program, opening another profile, starting a new one), the Designer
asks whether to save them.

<img width="1920" height="1032" alt="Designer" src="https://github.com/user-attachments/assets/5915477c-8799-47eb-ae32-84875bd7961f" />

---

## Testing

### Unit and integration tests

```bash
pytest tests/test_v2.py -v
```


### GUI tests

```bash
xvfb-run -a pytest tests/test_gui.py -v    # skipped without the [gui] extra or a display
```

### Full suite

```bash
pytest tests/ -v               # adds the GUI and the visual snapshots
```

### Visual report

A page with every profile and every render option. Tap an image for the full-screen view: wheel,
pinch or buttons to zoom, drag to move, arrows for the next one. New profiles appear by themselves.

```bash
python tests/run_visual_tests.py
python tests/run_visual_tests.py --open    # open HTML report
python tests/run_visual_tests.py --workers 8
python tests/run_visual_tests.py --covers ~/capas    # your covers: ~/capas/<profile>/<game>.png
```

Output written to `tests/visual_output/` (gitignored); `report.html` is self-contained and can be shared.

---

## Contributing

1. Fork and create a feature branch.
2. `pip install -e ".[dev,gui]"` to install all dev dependencies.
3. Add tests for any new behaviour.
4. `pytest tests/ -v` — all tests must pass.
5. Open a pull request against `main`.

**Adding a new built-in profile:** follow [Creating a profile](#creating-a-profile). Include `template.png` and at least one end-to-end test in `TestPipeline`.

---

## Changelog

See [CHANGELOG.md](CHANGELOG.md) for the full history.

---

## License

MIT — see [LICENSE](LICENSE). The bundled spine title font, Barlow Condensed, is under the
[SIL Open Font License](engine/fonts/BarlowCondensed-OFL.txt).
