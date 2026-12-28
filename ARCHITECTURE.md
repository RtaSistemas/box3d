# Architecture

This document shows how the code of box3d operates.

**Contents**

1. [Layers](#1-layers)
2. [Modules](#2-modules)
3. [From the cover to the box](#3-from-the-cover-to-the-box)
4. [A batch from the command line](#4-a-batch-from-the-command-line)
5. [Work on one cover](#5-work-on-one-cover)
6. [Errors and the circuit breaker](#6-errors-and-the-circuit-breaker)
7. [Threads](#7-threads)
8. [Security and memory](#8-security-and-memory)
9. [Profiles](#9-profiles)
10. [Cover check](#10-cover-check)
11. [Start of the program](#11-start-of-the-program)
12. [Window](#12-window)

---

## 1. Layers

```mermaid
flowchart TD
    U1([Command line]) --> CLI
    U2([Window]) --> GUI
    subgraph entry [Entry points]
        CLI["cli/<br/>options, messages, first start"]
        GUI["gui/<br/>Control, Designer, Mix and Gamepad tabs"]
    end
    CLI --> CORE
    GUI --> CORE
    CORE["core/<br/>data types, profiles, batch, files"] --> ENGINE
    ENGINE["engine/<br/>pure image functions"] --> IM[(ImageMagick)]
```

Each layer has one task:

- **`cli/` and `gui/`** read the options and show the results. They do not draw boxes.
- **`core/`** knows the profiles and controls the batch. Only `core/pipeline.py` reads and writes image files.
- **`engine/`** draws. Its functions receive images and return new images. They do not change their arguments,
  and they do not know files.

A layer does not import a layer above it. The GUI uses three small modules of `cli/`, because the first start
and the search for ImageMagick are the same for the two programs.

---

## 2. Modules

```mermaid
flowchart LR
    subgraph cli
        main[main.py]
        boot[bootstrap.py]
        im[imagemagick.py]
        diag[diagnostics.py]
    end
    subgraph gui
        app[app.py]
        control[control_tab.py]
        designer[designer_tab.py]
        mixtab[mix_tab.py]
        padtab[gamepad_tab.py]
        batchtab[batch_tab.py]
        canvas[designer_engine.py]
        forms[forms.py]
        picker[profile_picker.py]
        panel[batch_panel.py]
        widgets[widgets.py]
        jobs[jobs.py]
    end
    subgraph core
        pipeline[pipeline.py]
        registry[registry.py]
        triage[triage.py]
        titles[titles.py]
        setups[setups.py]
        models[models.py]
    end
    subgraph engine
        compositor[compositor.py]
        spine[spine_builder.py]
        persp[perspective.py]
        blend[blending.py]
        title[title.py]
        ground[ground.py]
        mix[mix.py]
        pad[gamepad.py]
        pieces[pieces.py]
        meas[measure.py]
    end
    main --> boot & im & diag
    main --> registry & pipeline
    app --> control & designer & mixtab & padtab
    mixtab & padtab --> batchtab
    control --> forms & picker & widgets & jobs & panel
    batchtab --> control & widgets & jobs & panel
    batchtab --> pipeline
    designer --> canvas & widgets & jobs
    control --> registry & pipeline
    designer --> registry & pipeline
    registry --> models
    pipeline --> models & triage & titles & setups
    pipeline --> compositor & meas & mix & pad
    mix & pad --> pieces
    pad --> title
    pieces --> blend & ground
    compositor --> spine & persp & blend & title & ground
    spine --> blend
    ground --> blend
```

| Module | Task |
|---|---|
| `core/models.py` | Data types: `Profile`, `RenderOptions`, `MixOptions`, `Gamepad`, `CoverResult`, `RenderSummary` |
| `core/registry.py` | Finds the profiles and the gamepads, and examines each `profile.json` and `gamepad.json` |
| `core/pipeline.py` | `RenderPipeline` makes one type. `MixPipeline` makes the mixes and `GamepadPipeline` the pictures of the controls. Batch, preview, cover check, and all reads and writes of images |
| `core/titles.py` | Makes titles from file names and from names lists |
| `core/setups.py` | The actions of the buttons: reads and writes the text of `setups.csv` and `hotkeys.csv` |
| `core/triage.py` | Contains the limits of the cover check |
| `engine/compositor.py` | `compose_cover()` puts the parts of one box together |
| `engine/spine_builder.py` | `build_spine()` draws the flat spine. `build_label()` draws the label of a cartridge or the face of a disc |
| `engine/perspective.py` | `warp()` puts a flat image on four points |
| `engine/blending.py` | `screen_over()` puts the template on the box. `paint_plastic()` gives a gray template its color. `soft_blur()` is the blur of the spine, the label and the shadows |
| `engine/title.py` | `render_title()` draws the game title |
| `engine/ground.py` | `add_ground()` draws the shadow and the reflection |
| `engine/mix.py` | `compose_mix()` puts the finished pieces of one game on one picture |
| `engine/gamepad.py` | `compose_gamepad()` draws the lines and the texts around a gamepad |
| `engine/pieces.py` | Size and shadow of a finished piece, for the mix and the gamepad |
| `engine/measure.py` | `measure()` gives the contrast and the sharpness of a cover |

---

## 3. From the cover to the box

![The layers of one box](docs/images/steps.webp)

```mermaid
flowchart TD
    COVER[/Cover/] --> STRIP["Cut a part of the cover<br/>resize, blur, darken"]
    COLOR[/spine_color/] -. in place of the cover .-> SPINE
    STRIP --> SPINE["Flat spine<br/>build_spine()"]
    LOGOS[/"Top, game and bottom logos"/] --> SPINE
    TITLE["Title, if there is no game logo<br/>render_title()"] --> SPINE
    SPINE --> W1["Perspective<br/>warp()"]
    COVER --> FIT["Stretch, fit or crop<br/>fit_box()"] --> W2["Perspective<br/>warp()"]
    W1 --> CANVAS[Transparent canvas]
    W2 --> CANVAS
    TEMPLATE[/template.png/] --> TINT["Color and opacity<br/>--plastic-color or --rgb, --template-opacity"] --> SCREEN
    CANVAS --> SCREEN["Screen blend<br/>screen_over()"]
    SCREEN --> GROUND["Shadow and reflection (optional)<br/>add_ground()"]
    GROUND --> BOX[/Finished box/]
```

A cartridge and a disc have no spine. `build_label()` puts the marquee or the title on a blurred cover, and
`cover_mask.png` cuts the result to its shape. A real label or real disc art replaces the cover.
The picture of a real spine replaces the background and the logos of the spine (`spine_art`).

**Perspective.** ImageMagick reads the pixels of the initial cover one time only. box3d does not resize the
cover first, because a second resize removes details.

**Screen blend.** The template makes the box lighter where it has light, and keeps the cover where it is
transparent. The formula for each channel is:

```
result = below × (1 − alpha) + screen(below, template) × alpha
screen(a, b) = 1 − (1 − a) × (1 − b)
```

The calculation uses sRGB values. Refer to [ADR-009](docs/adr_log.md).
The result is visible where the spine, the cover or the template is visible.

**Ground.** `add_ground()` finds the lowest visible pixel in each column. Thus the shadow follows the base of
any box, and a profile does not need more data.

**Mix.** `MixPipeline` has one `RenderPipeline` for the box and one for the cartridge or the disc. Thus a piece in a
mix is the same as the piece from `box3d render`, but without the shadow and the reflection on the ground:

```mermaid
flowchart LR
    COVER[/Cover/] --> B["RenderPipeline<br/>box"] --> MIX
    COVER --> M["RenderPipeline<br/>cartridge or disc"] --> MIX
    MARQUEE[/Marquee/] --> MIX
    SHOT[/Screenshot/] --> MIX["compose_mix()<br/>size, position, shadow, frame"]
    MIX --> OUT[/"Mix, 1440 × 1080"/]
```

**Gamepad.** The drawing of a controller has one layer for each button. `GamepadPipeline` puts the layers of the used
buttons on the gray drawing:

```mermaid
flowchart LR
    CSV[/setups.csv/] --> ACT["Setups.actions()<br/>of the game, or of the system"]
    BASE[/"base.png and one<br/>picture for each button"/] --> LIT["Used buttons on"]
    ACT --> LIT --> PAD["compose_gamepad()<br/>lines, texts, corners"]
    MARQUEE[/Marquee or title/] --> PAD
    HOT[/hotkeys.csv/] --> PAD
    COVER[/Cover/] --> P["RenderPipeline<br/>one piece (optional)"] --> PAD
    PAD --> OUT[/"Picture, 1920 × 1080"/]
```

---

## 4. A batch from the command line

```mermaid
sequenceDiagram
    actor User
    participant Main as cli/main.py
    participant Reg as core/registry.py
    participant Pipe as core/pipeline.py
    participant Eng as engine/
    participant Disk

    User->>Main: box3d render -p mvs
    Main->>Main: make data/ and profiles/, find ImageMagick
    Main->>Reg: ProfileRegistry.load()
    Reg->>Disk: read each profile.json
    Reg-->>Main: profiles
    Main->>Pipe: RenderPipeline(...).run()
    Pipe->>Pipe: _validate()
    Pipe->>Disk: read the template and the fixed logos
    par For each cover, in N threads
        Pipe->>Disk: read the cover and the game logo
        Pipe->>Eng: compose_cover()
        Eng-->>Pipe: finished box
        Pipe->>Disk: write name.tmp, then rename
        Pipe-->>Main: on_progress()
    end
    Pipe-->>Main: RenderSummary
    Main-->>User: summary and exit code
```

- `_validate()` stops the batch before the first cover if a file or a folder is not correct.
- All images between these steps stay in memory. There are no temporary images on the disk.
- box3d writes the result to a `.tmp` file and then renames it. Thus a crash cannot leave a damaged box.
- `RenderPipeline`, `MixPipeline` and `GamepadPipeline` have the same base, `_Batch`: the sequence, the files and the errors.
- The window uses the same classes. `render_preview()` returns the pixels of one box and writes nothing.

---

## 5. Work on one cover

```mermaid
flowchart TD
    A([Cover]) --> B{Stop<br/>requested?}
    B -- Yes --> SKIP([skip])
    B -- No --> C{--dry-run?}
    C -- Yes --> DRY([dry])
    C -- No --> D{"--skip-existing and the box<br/>is newer than its files?"}
    D -- Yes --> SKIP
    D -- No --> E["Open the cover<br/>_safe_open()"]
    E --> F["Find the game logo or the title"]
    F --> G["compose_cover()"]
    G --> H["Encode and write"]
    H --> OK([ok])
    E & F & G & H -. exception .-> ERR(["error, with the cause"])
```

An error in one cover does not stop the batch. The result contains the cause.

---

## 6. Errors and the circuit breaker

If many covers fail, the cause is usually the same for all of them. The circuit breaker stops such a batch.

```mermaid
flowchart TD
    A[Result of one cover] --> B["Tell the caller<br/>on_progress()"]
    B --> C{Error?}
    C -- No --> D[Set consecutive errors to 0] --> G
    C -- Yes --> E["Add 1 to consecutive errors<br/>and to total errors"] --> G
    G{"Consecutive errors > 10<br/>or total errors > limit?"}
    G -- No --> H([Next result])
    G -- Yes --> I(["Cancel the covers that did not start"])
```

- The limit is 20 % of all covers in the batch, but not less than 3. Thus a small batch stops at the 4th error.
- The caller always receives the result before the breaker stops the batch. Thus the user sees the last error.

---

## 7. Threads

```mermaid
flowchart LR
    subgraph shared [Shared: read only]
        T[Template]
        L[Top and bottom logos]
        M[Index of the marquees]
    end
    subgraph pool [ThreadPoolExecutor]
        W1[Worker 1]
        W2[Worker 2]
        WN[Worker N]
    end
    shared --> W1 & W2 & WN
    W1 & W2 & WN --> R[Results, one after the other]
```

- The workers share the template and the logos. They never change them.
- ImageMagick also has its own threads. `_share_cpu()` divides the CPU cores between the workers and ImageMagick.
- ImageMagick crashes if the number of its threads changes during an operation. Thus each job runs in
  `_share_cpu()`, and a second job keeps the number that is set.

---

## 8. Security and memory

```mermaid
flowchart TD
    F[/Image file/] --> S{"First bytes are PNG, JPEG,<br/>WebP, BMP or TIFF?"}
    S -- No --> X([Error])
    S -- Yes --> D["Read the size<br/>with the named decoder"]
    D --> B{"A side is larger<br/>than 8192 px?"}
    B -- No --> R[Decode]
    B -- Yes, JPEG --> J[Decode at a smaller scale] --> K
    B -- Yes, other --> R2[Decode] --> K[Resize to 8192 px]
    R --> I([RGBA image])
    K --> I
```

- **Formats.** ImageMagick can also read script formats, and these can run commands. Thus box3d finds the
  format from the contents and starts only one of five decoders.
- **Memory.** The limit of 8192 pixels applies to images and to profiles. These are two independent checks.
- **Names.** The name of a profile can contain only letters, numbers, `-` and `_`. Thus a name cannot point to
  a different folder.
- **Download.** On Linux, box3d can download ImageMagick. It compares the SHA-256 value before it uses the file.

---

## 9. Profiles

```mermaid
classDiagram
    class Profile {
        name
        root
        template_path
        kind
    }
    class ProfileGeometry {
        template_w, template_h
        spine_w, spine_h
        cover_w, cover_h
        cover_aspect
        real_height
        cover_fit
        spine_source, spine_source_frac
        spine_color, spine_darken
        plastic_color
    }
    class Quad {
        tl, tr, br, bl
    }
    class SpineLayout {
        logo_alpha
    }
    class LogoSlot {
        max_w, max_h
        center_x, center_y
        rotate
    }
    Profile *-- ProfileGeometry
    Profile *-- SpineLayout
    ProfileGeometry *-- "1..2" Quad : spine_quad, cover_quad
    ProfileGeometry *-- "0..3" LogoSlot : cover_top, cover_logo, cover_bottom
    SpineLayout *-- "3" LogoSlot : top, game, bottom
```

Each profile has one type. The folder sets it, and a wrong folder is an error ([ADR-013](docs/adr_log.md#adr-013-each-profile-has-one-type)):

```mermaid
flowchart LR
    P["profiles/"] --> B["boxes/"] --> KB["kind = box<br/>needs a spine"]
    P --> C["cartridges/"] --> KC["kind = cartridge<br/>has no spine"]
    P --> D["discs/"] --> KD["kind = disc<br/>has no spine"]
    KB --> OB["Options of the spine<br/>data/output/converted"]
    KC --> OC["Options of the label<br/>data/output/cartridges"]
    KD --> OD["Options of the disc art<br/>data/output/discs"]
```

`ProfileRegistry.load()` examines each profile in these folders. If a profile has an error, box3d continues with the
other profiles. `registry.skipped` contains the cause, and `box3d profiles validate` shows it.

The [profile guide](docs/profiles.md) describes each value.

---

## 10. Cover check

```mermaid
flowchart LR
    A[/Covers/] --> B["measure()<br/>contrast, sharpness, fingerprint"]
    B --> C["build_report()<br/>compares with the limits"]
    P[/Profile/] --> C
    C --> D["Problems: small, wrong shape,<br/>blurry, blank, unreadable"]
    C --> E["Groups: look alike,<br/>same output file"]
    D -- "--copy-small" --> F[/Folder with the small covers/]
```

`engine/measure.py` makes the measurements. `core/triage.py` contains the limits. Thus you can change a limit
without a change to the image code.

---

## 11. Start of the program

```mermaid
flowchart TD
    A([Start]) --> B["Make data/<br/>and instructions.txt"]
    B --> C{Executable?}
    C -- No --> D[Use profiles/ of the project]
    C -- Yes --> E["Move old profiles to profiles/boxes.<br/>Copy new profiles.<br/>Update the profiles that the user did not change"]
    D --> F{ImageMagick<br/>available?}
    E --> F
    F -- Yes --> OK([Continue])
    F -- No --> G{64-bit Linux,<br/>source code?}
    G -- Yes --> H["Download it to data/tools/<br/>Compare the SHA-256 value"] --> OK
    G -- No --> X([Error message and report])
```

The executables contain ImageMagick. `hooks/hook-wand.py` adds only the necessary parts to them.
box3d keeps the hash of each profile that it copies. Thus it knows if the user changed a profile.

---

## 12. Window

```mermaid
flowchart TD
    APP["app.py<br/>window, tabs, text size"] --> CT["control_tab.py"]
    APP --> DT["designer_tab.py"]
    CT --> FO["forms.py<br/>one Form for each type"]
    APP --> MT["mix_tab.py"] --> BT["batch_tab.py"]
    APP --> GT["gamepad_tab.py"] --> BT
    BT -- "folders, profiles, options" --> CT
    CT & BT --> CL["CoverList"]
    CT & BT --> BP["BatchPanel"]
    CT --> PP["PreviewPane"]
    CT --> PI["ProfilePicker"]
    DT & BT --> PP
    DT --> PI
    DT --> DE["designer_engine.py<br/>drag, zoom, hit test"]
    CT & DT & BT --> J["jobs.py<br/>in_background()"]
    J --> PL["core/pipeline.py"]
```

Work with images never runs in the thread of the window:

```mermaid
sequenceDiagram
    actor User
    participant Tab as control_tab.py
    participant Job as jobs.py (thread)
    participant Pipe as core/pipeline.py

    User->>Tab: moves a slider
    Tab->>Tab: waits 300 ms for more changes
    Tab->>Job: in_background(render_preview)
    Job->>Pipe: render_preview(cover)
    Pipe-->>Job: size and pixels
    Job-->>Tab: answer, in the thread of the window
    Tab->>User: shows the box
    Note over Tab: If an option changed during the work,<br/>the tab draws the box again.
```

- Each type of profile has one `Form` with its options. A batch makes the types one after the other.
- The batch runs in its own thread. It sends each result through a queue, and the window reads the queue every 100 ms.
- A thread that uses ImageMagick is not a daemon thread. Python would stop a daemon thread during an operation,
  and that crashed the program.
- The Mix and the Gamepad tab keep no profiles and no options of a type. They ask the Control tab for them, each time that
  they show a picture. `batch_tab.py` contains all that these two tabs have in common.
- The Gamepad tab writes a changed setup after 600 ms. Before each write it reads the file again, because a spreadsheet
  program can change it too. If the file is locked, the texts stay in memory for the next time.
- The Designer keeps all values that you can change in one state. Undo, redo and the "not saved" mark compare states.
- `designer_engine.py` contains no CustomTkinter widgets. Thus the tests can use it without the full window.
- Pillow only shows images in the window. Tk cannot show ImageMagick images directly.
