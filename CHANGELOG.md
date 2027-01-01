# Changelog

This file shows the changes in each version. The newest version is at the top.
The entries for version 3.0.7RC and older keep their initial text.

---

## [Unreleased]

---

## [3.4.0] — 2027-01

### Changed
- **New look of the window.** The top bar shows the icon and the name of the program. The open tab has a cyan line below it.
  All functions are in the same position.
- The outlines of fields, buttons and menus are easier to see. The texts are brighter.
- **Save** in the **Designer** tab is a filled button, because it is the main action there.
- The status has an icon and normal letters, for example **Ready** in place of **READY**.
- New picture at the top of the README.

### Fixed
- In the drawing of the **Designer** tab, names such as **Cover** were almost invisible on a light box. They now have a dark
  background.
- In a small window, a long text could push **Start render** out of the panel. The buttons now go below the text.

---

## [3.3.0] — 2026-12

### Added
- **Shape of the cover**, in the **Designer** tab: round corners, a disc with a hole, or a picture for all other shapes. Before,
  you had to paint a mask in a different program and copy it to the folder. A new disc is round from the start.
- **Cut out the cover**, in the **Designer** tab: makes holes in the template where the cover and the spine show. Thus you can
  use a photo of a box as a template.
- `cover_shape` in `profile.json`, for the round corners and the discs.
- **Exact corners**, in the **Designer** tab: click a corner, and the arrow keys move only this one. A magnifier shows the
  pixels around it.
- **Group the cover and the spine**, in the **Designer** tab: the two parts move together, and so do the corners where they
  touch. It does not change the profile. A new spine starts beside the cover.
- **Prepare images…**, in the **Control** tab: converts your covers, marquees or spines to WebP, which makes the files much
  smaller. It can also cut the same part off all images, with a frame that you drag. The new files replace the old
  ones. In the command line, it is `box3d prepare`.

### Changed
- A click on a corner in the **Designer** tab does not move it. Before, a small movement of the mouse was sufficient.
- Boxes are ready in less time: 15 % to 30 % less in our measurements. The pictures are the same.

### Fixed
- One wrong value in the `profile.json` of a profile stopped box3d. Now it skips only this profile and tells the reason.
- A damaged picture in a profile stopped the command line, or gave a message without the name of the file.
- A damaged logo in the **Control** tab gave no message.
- A damaged settings file, `gui_config.json`, could keep the window from opening.
- A spine or a cover with a strong perspective could have a gray area beside it.
- **Designer** tab: a template from a photo that the camera rotated had its two sides swapped in the drawing.
- **Designer** tab: with a new template of a different size, the old picture with the shape of the cover was saved, and
  the profile was then not good. Now the tab tells you to choose a different picture or shape.
- After a new template of a different size, the reflections of the old plastic were in the wrong place. Now box3d does
  not use them.

---

## [3.2.0] — 2026-12

### Added
- **Subfolder**, in the **Control**, the **Mix** and the **Gamepad** tab: makes the pictures of only one subfolder of the
  covers, for example `snes`. In the command line, it is `--subfolder`.
- **Archive…** puts all files of one subfolder in `data/output/archives/`, as a ZIP file, and then deletes them: your covers
  and other files, and the finished pictures. It asks first, and compares the ZIP file with the files before it deletes
  them. Files behind a link, for example in the folder of your frontend, stay. The question names
  the folders outside `data/` that lose files. In the command line, it is `box3d archive`.
- **Favorite colors** for the plastic, in the **Control** tab. The star adds the color to the list, or removes it. Click a
  small square to use that color. The box, the cartridge and the disc have the same list.
- **Open and save a setups file**, in the **Gamepad** tab: the folder and the diskette beside **Setups**. You can have more
  than one file, for example one for each system. After you save to a new file, box3d uses that one,
  and the old file stays as it was.
- **A new cartridge: `atomiswave-cart`**, for the Atomiswave arcade system. It is red, and you can change the color.
- **Finished setups for arcade games**, for the pictures of the controls: Neo Geo, CPS1, CPS2, CPS3, Atomiswave, Naomi and
  Naomi 2, for the cores FBNeo and Flycast of RetroArch. The two files are in `docs/setups/`.
- **A folder button** beside each path, in the **Control**, the **Mix** and the **Gamepad** tab. It opens the folder in the
  file manager.
- New pictures in the README, the manuals and the window, with new art: a new cover and new logos for box3d, and an
  invented series of three games, Iron Lion. The covers, logos, labels, discs and screenshots are in `docs/samples/`. The
  original art is in `docs/samples/original/`.

---

## [3.1.1] — 2026-12

### Added

- **Render this cover**, below the preview of the **Control**, the **Mix** and the **Gamepad** tab: makes only the picture
  of the selected cover again.
- **A new icon**: the box from the header of the pictures of the controls. The two Windows programs, the window and the
  taskbar have it.
- **box3d in the application menu of Linux.** On the first start, the window asks if you want this. The entry follows the
  program if you move it.
- **Four new videos**, 43 minutes in total, one for each tab: Control, Designer, Mix and Gamepad. They replace the two older ones.

### Changed

- **Skip existing** and `--skip-existing` make a picture again if its marquee, spine, label, disc art or screenshot is
  newer. Before, box3d looked only at the cover. A change in the setups or in the hotkeys makes the pictures of the
  controls again.
- **The folder for the boxes is now `data/output/3dboxes`**, the name that ES-DE uses. The first start gives your folder
  `converted` its new name, with the pictures in it. If you use the command line in a script, change the folder there.

### Corrected

- box3d did not find the covers, the marquees and the other files in a subfolder that is a link (symbolic link).
- **box3d could replace your own files.** If the output folder was also the folder of your marquees, spines, labels, discs
  or screenshots, the new pictures replaced these files without a message. Now the window asks first, and the command line
  refuses the folder.
- The Enter key and the Escape key did not operate in the questions of the window.
- After a successful **Retry failed**, the list stayed on the filter **Failed**, and showed no way back to all covers.
- The log of the **Gamepad** tab repeated its warning after each change of a text.
- A full disk while box3d saved its settings could delete all settings of the window.
- If Tk or CustomTkinter is not installed, the source version of the window now tells you what is missing.

---

## [3.1.0] — 2026-12

### Added

- **Pictures of the controls.** The new **Gamepad** tab and `box3d gamepad` make one picture for each game with the
  action of each button. You select the controller: Xbox 360, PS4, 8BitDo Pro 3, 8BitDo M30, or an arcade
  stick with a lever and direction buttons. The marquee is at the top, and the
  bottom can show the cartridge, the disc or the 3D box.
- The actions are in one file, `data/inputs/setups.csv`: a setup for the system, and own setups for the games that need
  one. You can write them in the window or in a spreadsheet program.
- **Hotkeys**: a panel in these pictures with a maximum of four hotkeys of your emulator, for example SELECT + R1 for
  "Save state". They are the same for all games. `--no-hotkeys` leaves them out.
- You can add the drawing of a different controller to `profiles/gamepads/`, without code.
- **A new cartridge: `sfc-cart`**, for the Super Famicom and the European SNES. It has round corners and a wide label.
- **A new disc: `umd-disc`**, for the PSP. The disc is in its plastic shell, with a cap in the center.
- `real_height` in `profile.json`, and **Real height (mm)** in the **Designer** tab: the height of the real box, cartridge
  or disc.

### Changed

- **Real proportions in a mix.** The box and its cartridge or disc have their real proportion. Only the very small cards
  are larger, because you must see the label. Your own profiles without `real_height` do not change.
- The guide shows the boxes, the cartridges and the discs at their real sizes.

### Corrected

- A picture of a large batch could fail with `Unrecognized color string`. This occurred only with ImageMagick 6 and more
  than one worker.

---

## [3.0.10] — 2026-12

This is the stable version of 3.0.10RC. It has no download of its own: version 3.1.0 contains it.
If you come from version 3.0.9RC, also read the entry of 3.0.10RC.

### Added

- **One selection for the spine, the label and the disc.** In the window, you select **My picture**, **Cover + logo**, and
  **Empty** or **Cover**. The options that your selection does not use are gray. On the command line, use `--art`.
- **One selection for games without a marquee:** **Title**, **Fallback logo** or **Nothing**. On the command line, use
  `--missing-logo`.
- **Two manuals with videos.** The [user manual](docs/user-guide.md) describes each button of the window. The new
  [Designer manual](docs/designer-guide.md) tells you how to make your own box, cartridge or disc.
- **Your own spines.** Put pictures of complete spines in the new folder `data/inputs/spines/`, with the file names of the
  covers. box3d uses them in place of the blurred cover and the logos. In the window, the folder is **Spines** below
  **Paths**. On the command line, it is `--spines-dir`. Games without a picture do not change.
- **Size** in the section **Output**, in the **Control** and the **Mix** tab: 100, 75, 50 or 25 % of the width and the
  height. It makes smaller files, mostly for PNG. On the command line, use `--size`.
- **A new box: `neogeo`**, for the games of the Neo Geo home console. It has a round spine.
- **A new box: `megadrive`**, a black case with a hang tab. The Mega Drive, the Genesis and the Master System have the
  same case.
- **A new cartridge: `tg16-cart`**, the game card of the TurboGrafx-16 and the PC Engine. Its contacts stay gold when
  you change the color of the plastic.
- `cover_mask.png` can also cut the spine of a box, not only the cover.

### Removed

- **The automatic selection of the cover** on cartridges. A cover with almost the shape of the label was visible, and all
  others were blurred. Now all games look the same: the marquee or the title on the blurred cover. For the cover, select
  **Cover**, or use `--art cover`.
- In the window: the switches **Spine art** and **Title if no logo** (now selections), **All on / off**, and the button
  **Folder…** of the game logo. The folder is below **Paths**.
- **The filters `robidoux-sharp` and `mitchell`** of `--warp-kernel`. Their pictures were almost the same as those of
  the default filter. If your script uses one of them, remove the option. The window changes to the default filter.

### Changed

- The title has priority over the fallback logo when you select it (`--spine-title`, `--title-names`, `--title-font`).
  Before, the fallback logo hid it.
- If you have labels or disc art, select **My picture** in the window one time.
- **Faster:** cartridges with a marquee (approximately 28 %), mixes (20 to 25 %) and boxes with shadow and reflection
  (15 %). The pictures look the same.
- **The box `ds`:** the edge between the cover and the spine is now at the corner of the plastic. The spine was too narrow
  and the cover went across the corner. If you changed this profile, box3d keeps your copy.

### Corrected

- **Logos in subfolders.** box3d now finds a marquee, a label, disc art or a screenshot in the same subfolder as the cover.
  ES-DE uses such folders. If there is no file in the subfolder, box3d uses the main folder, as before.
- **Skip existing** makes a box again when you replaced its cover. Before, the old box stayed.
- A title does not show the number that LaunchBox adds to its files: `Super Mario World-01` becomes "Super Mario World".
- The guides show `box3d mix` in the list of commands. The list of the decisions is complete.
- **Frame on screen** in the **Mix** tab is gray when the screenshot is off.
- All boxes: the background was visible as a very thin line between the cover and the spine.

---

## [3.0.10RC] — 2026-12

These are all the changes after version 3.0.9RC.

### Before you update

- **The boxes `mvs` and `arcade` are 2000 px high.** Before, they were 1000 and 907 px high. To make all your boxes
  the same size, render the old ones again. `box3d check` now finds more small covers for these two boxes.
- For `mvs` and `arcade`, use `--plastic-color` in place of `--rgb`.
- box3d does not replace a profile that you changed. To get the new drawing, delete the folder of that profile
  and start box3d again. First make a copy of the logos in `assets`.

### Added

- **Mixes.** The new **Mix** tab and `box3d mix` make one picture for each game: its box, its cartridge or disc,
  its marquee and a screenshot. The picture is 1440 × 1080 pixels, and its background is transparent.
- **Screenshots.** Put them in `data/inputs/screenshots`, with the file names of the covers. A game without a
  screenshot also gets a mix: its pieces go to the center and become larger.
- A mix uses the profiles and the options of the **Control** tab. In the command line, the color of each piece has its
  own option.
- **Discs.** The new profiles `cd-disc`, `dvd-disc` and `mini-disc` show a disc from the front.
  The disc shows the real art, the marquee on a blurred cover, or the cover.
- **Disc** is the third type in the window. It has its own profile, options and output folder.
- **Real art of the discs.** Put it in `data/inputs/discs`, or use `--discs-dir` or **Disc art** in the window.
- `box3d render` puts the discs in `data/output/discs`. It refuses the options of the other types.
- `--plastic-color` changes the color of the clear ring of a disc.
- **Top and bottom logos on cartridges and discs.** Put them in the profile, or use `--top-logo` and `--bottom-logo`.
  box3d does not draw them on a real label or on real disc art.
- **The Designer shows the three logo spaces of a cartridge or a disc.** Drag them to any position on the label.
  A new cartridge gets the three spaces.
- **New** in the Designer asks for the type: 3D box, cartridge or disc. You can now make a disc without a copy.

### Corrected

- When two corners of a cover or a spine are in the wrong place, box3d says so. Before, the picture was twisted,
  and one box could take a minute.

### Changed

- **New drawings of `mvs` and `arcade`.** The shape and the angle are the same, but the edges are sharp.
  The plastic can have any color. The new `mvs` has no company name, and the cover does not go over the edge of `arcade`.
- **Small logos on a spine become larger until they fit in their space.** This applies to all boxes.
- **The type of a profile does not change in the Designer.** Before, a box without a spine became a cartridge,
  and its logos were on the cover. Now box3d asks you to add the spine before it saves the box.
- **Snap** in the Designer is off at the start. Thus the corners go to the exact position.

---

## [3.0.9RC] — 2026-12

These are all the changes after version 3.0.8RC.

### Before you update

- **Each profile has a type: box or cartridge.** The boxes are in `profiles/boxes/` and the cartridges are in
  `profiles/cartridges/`. On the first start, box3d moves your profiles to `profiles/boxes/`.
- For the cases `dvd`, `bluray`, `switch`, `wii`, `wii-red`, `ds` and `3ds`, use `--plastic-color` in place of `--rgb`.
- We published this version two times. If you downloaded it before the corrections below, download it again.

### Added

- **Cartridges.** The new profiles `nes-cart`, `snes-cart`, `n64-cart`, `mega-cart`, `gb-cart`, `gba-cart`, `ds-cart`, `3ds-cart`, `switch-cart` and `neogeo-cart` have a label and no spine.
  The label shows the cover, or the marquee on a blurred cover.
- **Boxes and cartridges are separate in the window.** Each type has its own profile, options and output folder.
  One render can make one type or both.
- `box3d render` puts the cartridges in `data/output/cartridges`. It refuses the options of the other type.
- `box3d profiles list` shows one group for each type.
- **Real labels.** Put them in `data/inputs/labels`, or use `--labels-dir` or **Labels** in the window.
- **Color of the plastic.** `--plastic-color`, or a click on the color in the window, gives a plastic case or a
  cartridge any color. `plastic_color` in `profile.json` keeps the color of each profile.
- A profile can have no spine. `cover_mask.png` gives the cover any shape. `cover_logo` puts the marquee on a label.
- **Save log…** in the Control tab writes the messages to a text file. Include this file when you report a problem.
- The help line of the Designer shows the Delete key.

### Fixed

- **Reflection** works in the executables. In the first files of this version it stopped with the error `UnableToOpenBlob`.
- Covers that you copy to the folder while the window is open now appear in the list.
- **Open output** starts the file manager from the Linux executable. If it cannot, a message shows the cause.
- On Linux, **Ctrl+A** selects all the text of a field, and a paste replaces the selected text.
- In the Designer, the arrow keys also move a piece that you select in the **Objects** list.
- The **Failed** filter goes away after **Retry failed** corrects all the covers.

---

## [3.0.8RC] — 2026-12

These are all the changes after version 3.0.7RC.

### Before you update

- **The web interface does not exist now.** `box3d serve`, `box3d designer`, the `[web]` extra and the Designer
  for the browser are gone. Use the desktop window, `box3d-gui`. It has more functions.
- **ImageMagick makes all images.** Pillow, NumPy and pyvips do not. The executables include ImageMagick.
  64-bit Linux downloads it. On other systems you must install it for the source code. The `[quality]` extra is gone.
- **`--warp-kernel` has new values:** `robidoux`, `robidoux-sharp`, `mitchell` and `catrom`.
- **The `dvd` profile has a new drawing.** Its size is 1109 × 2000 px. Before, it was 633 × 907 px.

### Added

- **Twelve box drawings:** `bluray`, `switch`, `wii`, `wii-red`, `superfamicom`, `snes`, `gba`, `cd`, `saturn`,
  `ds` and `3ds` are new. `dvd` has a new drawing.
- **New Control tab:**
  - A preview shows the finished box and changes with each option.
  - The list of covers has a search, notes and filters.
  - You select a profile from its picture.
  - You select and remove the top, bottom and fallback logos in the window. Each logo has its own switch.
  - **Retry failed** renders only the covers that failed.
  - The window shows the remaining time.
- **New Designer tab:**
  - The finished box is beside the drawing.
  - You can drag the three logo spaces on the spine.
  - There are undo, redo and zoom buttons.
  - The window asks a question before you lose changes.
- **Shadow and reflection:** `--shadow` and `--reflection`.
- **Game title on the spine:** `--spine-title`, `--title-font` and `--title-names`. The names list can be a
  `gamelist.xml` file or a MAME DAT file.
- **Cover check:** `box3d check` finds small, blurry, blank, unreadable and duplicate covers, and covers with a
  wrong shape. `--copy-small` copies the small covers to a folder.
- **Test of one cover:** `render --test [GAME]`.
- **More control of the spine:** `--no-spine`, `--no-game-logo` and `--no-fixed-logos`.
- **New values in `profile.json`:** `spine_color`, `spine_darken` and `cover_aspect`.
- **Documentation:** a user guide and a profile guide with pictures, and an architecture document with diagrams.
- **Visual report:** `tests/run_visual_tests.py` makes a page with all profiles and options.

### Changed

- The covers have more details. ImageMagick applies the perspective to the initial cover in one step.
- The value of **Darken** comes from the profile (`auto`), until you set a different value.
- The executables update the included profiles that you did not change. They do not change your own work.
- The window shows the result of a batch in the window, not in a dialog. The text is easier to read.
- A box with a shadow renders approximately five times faster for the large profiles.
- **Fix alpha** does not write to the template. The change is in the file after you save the profile.
- All texts of the window, the command line, the scripts and the visual report are in simple English.
- Each start replaces `imagemagick_diagnostic.log`. Before, each start added a file.

### Fixed

**Pictures**

- The `arcade` and `dvd` covers had low contrast.
- Bright lines were visible at the edges of the artwork.
- `--cover-fit crop` and `fit` removed too much of the cover.
- On the `mvs` profile, the cover was visible outside the case at one corner.
- Photographs from a telephone were on their side.

**Files**

- The output folder could be the folder with the covers. A box could then replace a cover.
- After a crash, a damaged box could stay in the output folder.
- One incorrect `profile.json` stopped the program.
- Two profiles with the same name: the second one replaced the first one without a message.
- The window showed a JPG, BMP or TIFF logo in a profile, but the box did not have it.

**Command line**

- `--no-logos` did not remove the game logos.
- `box3d render` returned 0 when the batch could not start. Now it returns 1.
- `box3d check > report.txt` stopped on Windows.
- A bad cover showed program code in the terminal. Now the terminal shows only the cause. `--verbose` shows the code.

**Window**

- The program could crash when two operations used images at the same time, or when you closed the window.
- The batch continued after you closed the window.
- The window stopped for some time while it read a large folder.
- **Import** and **Export** in the Designer changed the size of the spine and of the cover.
- The window did not use the cover fit of the profile.

### Security

- box3d finds the format of an image from its contents. It reads only PNG, JPEG, WebP, BMP and TIFF.

### Removed

- The `Logo` and `Marquee` objects of the Designer. box3d never saved them. The logo spaces replace them.

---

## [3.0.7RC] — 2026-06

### Added

- **`--warp-kernel` CLI option** (`cli/main.py`) — Selects the pyvips interpolation kernel
  per-render: `lbb` (default) | `nohalo` (EWA, best quality, ~1.7× slower) | `bicubic` |
  `bilinear`. Propagated through `RenderOptions`, `compose_cover()`, and `warp()`.
- **`--template-opacity` CLI option** (`cli/main.py`, `web/server.py`, `gui/control_tab.py`)
  — Attenuates the template lighting/shadow contribution (0.0 = no template, 1.0 = full).
- **`get_backend_label(kernel)` function** (`engine/perspective.py`) — Returns a per-render
  backend label showing the actual kernel in use. Pipeline log now reads "kernel=nohalo"
  when the user selects nohalo instead of always showing the env-default.
- **`RenderOptions.__post_init__` validation** (`core/models.py`) — `template_opacity`
  outside `[0.0, 1.0]` and `warp_kernel` not in `{lbb, nohalo, bicubic, bilinear}` now
  raise `ValueError` immediately instead of silently producing corrupted output.
- **Warp kernel GUI dropdown** (`gui/control_tab.py`) — 4th selector column added to the
  Control Center render options row, alongside Cover fit / Spine source / Format.
- **Empty DLL guard** (`hooks/hook-pyvips.py`) — Emits a `warnings.warn` when `vips_bin`
  is found but contains no `*.dll` files, preventing a silent build that falls back to PIL.
- **12 new tests** (`tests/test_v2.py`) — `RenderOptions` validation (invalid opacity,
  invalid kernel, valid boundaries), `compose_cover` opacity effects (0.0, 0.5 vs 1.0),
  warp kernel propagation through options, `get_backend_label()` accuracy.

### Changed

- **WebP output quality** (`core/pipeline.py`) — Raised from `quality=92` to `quality=95`
  for higher fidelity output at modest file size increase.
- **Unsharp mask** (`engine/compositor.py`) — Strengthened from `radius=0.6, percent=25`
  to `radius=1.0, percent=80, threshold=3` for noticeably sharper cover faces.
- **Logo rotation resampler** (`engine/spine_builder.py`) — Changed from `Image.BICUBIC`
  to `Image.LANCZOS` for higher quality logo rotation.

### Fixed

- **`cli/diagnostics.py` write crash** — `out_path.write_text()` is now wrapped in
  `try/except OSError` so an I/O failure (permissions, disk full) does not crash the CLI
  before any render starts.
- **`gui/app.py` font scale config crash** — `fonts.init_scale()` is now called inside
  `try/except (ValueError, TypeError)` with a fallback to `1.0`, so a corrupted
  `font_scale` value in `gui_config.json` no longer crashes GUI startup.
- **`core/pipeline.py` warp_kernel propagation** — `compose_cover()` is now called with
  explicit `warp_kernel=self.options.warp_kernel` instead of relying on a silent fallback.
- **Version bump**: `3.0.0RC` → `3.0.7RC` (`core/version.py`, `gui/constants.py`).

---

## [3.0.0RC to 3.0.7RC] — changes between these versions

### Added

- **Expert audit report** (`EXPERT-REPORT.md`) — Full UX + implementation
  quality review covering 17 files / ~6,017 lines; 23 findings with
  file:line citations, evidence, and concrete recommendations. Includes
  Mermaid priority matrix and treatment-track flowchart.
- **`GET /api/version`** (`web/server.py`) — New endpoint returning
  `{"version": __version__}` sourced from `core/version.py`. Web UI
  version badge now fetches from this endpoint on boot instead of
  displaying a hardcoded string.
- **`core/version.py`** — Single canonical version string (`__version__
  = "3.0.0RC"`). `cli/main.py`, `cli/bootstrap.py`, and `web/server.py`
  all import from this module, eliminating the three divergent version
  strings (v2.0.0 / v2.1.0 / 3.0.0RC) that previously appeared across
  different surfaces.
- **`stop_event` parameter** on `RenderPipeline.run()` — Callers can
  pass a `threading.Event` for cooperative cancellation. `_process_one`
  checks the event before starting work and returns `status="skip"`;
  the `as_completed` loop cancels pending futures when the event is set.
  Replaces the previous pattern of raising `InterruptedError` inside the
  progress callback (which left pool threads running after the loop exited).
- **`asyncio.Lock` render mutex** (`web/server.py`) — `_render_lock`
  prevents concurrent render sessions. A second POST `/api/render` while
  one is in progress receives HTTP 409 `{"status":"busy"}` immediately,
  preventing the progress queue and `_last_output_dir` from being shared
  across sessions.
- **Dedicated render executor** (`web/server.py`) — `_render_executor`
  (single-thread `ThreadPoolExecutor`) reserved for the pipeline so that
  long renders do not hold a slot in asyncio's shared default pool.
- **`_VALID_VIPS_KERNELS` validation** (`engine/perspective.py`) —
  `BOX3D_WARP_BACKEND` is validated at module import time. Invalid values
  raise `ValueError` with the list of valid kernels immediately instead of
  crashing inside `pyvips.Interpolate.new()` during the first batch render.
- **LRU coordinate cache** (`engine/perspective.py`) — `_COORD_CACHE`
  is now an `OrderedDict` capped at `_COORD_CACHE_MAX=16` entries with
  LRU eviction, bounding memory growth in long-lived server processes.
- **Registry mtime cache** (`web/server.py`) — `_get_registry()` caches
  the `ProfileRegistry` and invalidates it only when `profiles/` directory
  mtime changes, avoiding a full disk scan on every API call.
- **Modal keyboard focus trap** (`web/ui/app.js`) — Summary modal receives
  focus on open; `Tab`/`Shift+Tab` is confined to modal buttons (WCAG 2.2
  §2.1.2 No Keyboard Trap).
- **`TestInputValidation`** (`tests/test_v2.py`) — 6 new tests covering
  `parse_rgb_str` edge cases (negative, above 5.0, wrong count, boundary
  values) and the version consistency invariant.
- **`test_stop_event_cancels_pipeline_cooperatively`** (`tests/test_v2.py`)
  — Verifies that a pre-set `stop_event` produces zero errors and zero
  successes for a two-cover batch (all covers skipped cooperatively).
- **`test_coord_cache_evicts_oldest_entry`** (`tests/test_v2.py`) —
  Verifies that `_COORD_CACHE` never exceeds `_COORD_CACHE_MAX` entries.

### Fixed

- **`Image.open` file handle leak** (`core/pipeline.py`) — `_safe_open`
  now uses `with Image.open(path) as raw:` to guarantee the file descriptor
  is released immediately after decode. Previously an implicit reference
  kept the handle open until GC, which could exhaust OS limits on Windows
  during large batches and prevent source file rename/delete operations.
- **Lock-safe circuit-breaker stats read** (`core/pipeline.py`) — The
  `total_errors` snapshot for the circuit-breaker percentage check is now
  read inside `self._lock`, consistent with all stat writes.
- **Marquees-directory warning spam** (`core/pipeline.py`) — The
  "Marquees directory not found" warning now fires only when the caller
  explicitly provided a `marquees_dir` path. For profiles that don't
  populate `assets/`, the default fallback path is silently skipped.
- **GUI cancellation via `InterruptedError`** (`gui/control_tab.py`) —
  Replaced exception injection into the progress callback with
  `stop_event`-based cooperative cancellation. Pool threads no longer
  continue after the loop exits.
- **`--blur-radius` upper bound** (`cli/main.py`) — CLI now validates
  `0 <= n <= 100` (was only `>= 0`), consistent with web and GUI bounds.
- **RGB matrix upper bound** (`cli/utils.py`, `web/server.py`) —
  `parse_rgb_str` rejects channel values outside `[0.0, 5.0]`. Web API
  Pydantic model uses `Annotated[float, Field(ge=0, le=5.0)]` per element.
- **`cover_fit` and `output_format` enum validation** (`web/server.py`) —
  Changed from `str | None` with description strings to
  `Literal["stretch","fit","crop"] | None` and `Literal["webp","png"]`.
  Invalid values now return HTTP 422 instead of silently defaulting.
- **CORS wildcard** (`web/server.py`) — Restricted to localhost/127.0.0.1
  origins only. `allow_origins=["*"]` on a server with filesystem endpoints
  allowed any web page to trigger renders or probe local paths.
- **`SpineLayout` and `Profile` are now frozen** (`core/models.py`) —
  Consistent with the `frozen=True` invariant already applied to all other
  domain dataclasses. All call sites already use `dataclasses.replace()`.
- **Designer spine layout rotation defaults** (`gui/designer_tab.py`) —
  Default rotation changed from `-90` to `0` (matching `LogoSlot.rotate`
  default). Import fallback also corrected. Previously an import+re-export
  round-trip silently changed `rotate=0` profiles to `-90`.
- **No-command startup notice** (`cli/main.py`) — Now prints an explicit
  `stdout` notice before starting uvicorn so users know a server launched
  on port 8000, independent of logging configuration.
- **SSE `onerror` false disconnects** (`web/ui/app.js`) — Handler now
  checks `readyState === EventSource.CLOSED` before reporting "connection
  lost". Transient `CONNECTING` states (browser auto-retrying) no longer
  close the stream prematurely or show false error messages.
- **Web UI version badge** (`web/ui/index.html`, `web/ui/app.js`) — Static
  `v2.1.0` replaced with dynamic fetch from `/api/version` on boot.
- **`parse_rgb_str` double-log** (`cli/utils.py`) — Removed internal
  `log.warning` from `parse_rgb_str`; error reporting consolidated at the
  call site in `cli/main.py`, eliminating duplicate log entries for a
  single user error.
- **Per-field GUI validation** (`gui/control_tab.py`) — Workers, Blur, and
  Darken are now parsed independently with field-specific error messages
  and range checks. Previously a single `except ValueError` showed the
  Workers error message for any of the three fields.
- **Output directory empty-string check** (`gui/control_tab.py`) — The
  check now runs before `Path(output_str)` construction and before the
  `mkdir` call, so it can actually trigger.

- **pyvips warp backend** (`engine/perspective.py`) — When `pyvips` is
  installed (`pip install -e ".[quality]"`), the perspective warp uses
  `pyvips.Image.mapim` with the `lbb` (locally bounded bicubic) interpolator
  instead of `PIL.Image.transform(BICUBIC)`.  `lbb` produces a smooth
  anti-aliased alpha gradient at quad boundaries (≥ 200 unique alpha values)
  versus PIL's binary 0/255 edge — eliminating stair-step aliasing at box
  outlines without post-warp blur.  Falls back to PIL automatically when
  `pyvips` is absent; no code changes required.
- **`BOX3D_WARP_BACKEND` env var** — Selects the pyvips interpolation kernel
  at process start: `lbb` (default) | `nohalo` (EWA, best quality for extreme
  distortions, ~1.7× slower) | `bicubic` | `bilinear`.
- **`quality = ["pyvips>=2.2"]`** optional dependency group in `pyproject.toml`.
- **`--collect-all pyvips --hidden-import pyvips`** added to the PyInstaller
  CLI build steps (Linux + Windows) in `release.yml` so the Python bindings
  are bundled; falls back to PIL automatically when `libvips` is absent.
- **Linear-light blending** (`engine/blending.py`) — All RGB blend operations
  now operate in linear light (IEC 61966-2-1 sRGB transfer function) rather
  than in gamma-encoded sRGB values.  Operating in sRGB causes Screen blend to
  over-brighten highlights and alpha compositing to darken mid-tones at
  partial-alpha boundaries.  A 256-entry float32 LUT (`_SRGB_TO_LINEAR`) makes
  the sRGB→linear conversion O(1) per pixel; the linear→sRGB inverse uses a
  vectorised `np.power` call, adding ≈ 3–5 ms per image.
- **`linear_alpha_composite()`** (`engine/blending.py`) — Public Porter-Duff
  'over' compositing function in linear light.  Used by the compositor's
  cover-over-spine step (step 2) where the lbb-feathered alpha boundary causes
  real partial-alpha blending.
- **`TestWarpBackend`** (`tests/test_v2.py`) — 18 regression tests for the
  pyvips/PIL warp backend: output contract, alpha smoothness (lbb ≥ 200 unique
  values vs PIL ≤ 3), PIL fallback mocking, coordinate-cache correctness,
  8-thread concurrency, edge cases.
- **`TestLinearAlphaComposite`** (`tests/test_v2.py`) — 6 tests for
  `linear_alpha_composite`: transparent dst, opaque src, transparent src,
  output mode/size, and the canonical linear-vs-sRGB brightness test.
- **`test_alpha_weighted_screen_uses_linear_space`** (`tests/test_v2.py`) —
  Verifies that Screen blend of two gray-128 inputs produces a result in the
  linear range (≈ 169) rather than the sRGB range (≈ 192), proving the blend
  is computed in linear light.

### Fixed

- **Silhouette edge aliasing** (`engine/compositor.py`) — `GaussianBlur
  (radius=1.0)` applied to the union silhouette mask before `dst_in` so the
  hard binary alpha of template PNGs is anti-aliased; eliminates the stair-step
  outline visible in previous releases.
- **Unsharp mask tuned** (`engine/compositor.py`) — Reduced from
  `UnsharpMask(r=0.8, 40%, threshold=2)` to `r=0.6, 25%, threshold=3` to avoid
  amplifying RGB contrast at the feathered warp boundary (later raised to
  `r=1.0, 80%` in v3.0.7RC after the lbb alpha gradient eliminated the aliasing concern).
- **`.gitignore` malformed entries** — `.coverage` and `coverage.json` were
  stored as a single line with a literal `\n` (written by `echo`); now two
  separate lines under a `# Test coverage artefacts` header.

---

## [3.0.0RC] — 2026-04

### Added

- **`gui/config.py`** — Shared config persistence layer (`data/gui_config.json`).
  Both Control and Designer tabs load/save to the same flat JSON using merge-based
  writes so neither tab overwrites the other's keys.
- **Cancel render button** — `⏹ CANCEL` replaces the render button while a batch is
  running; uses `threading.Event` + `InterruptedError` raised inside `on_progress` so
  the pipeline exits cleanly without modifying `core/pipeline.py`.
- **Profile reload button (↻)** — Reloads the profile list from disk without
  restarting the application. Public `ControlTab.reload_profiles(select=)` method used
  by the install-profile cross-tab flow.
- **Designer canvas background picker** — `◉ Pick` button opens the OS native colour
  chooser; canvas background changes in real time. Colour is persisted under
  `dsn_canvas_bg` in the config file.
- **"Usar no Control" (install profile) flow** — Designer installs a profile to
  `profiles/<name>/`, then calls `App.reload_and_select_profile(name)` which reloads
  the registry and switches to the Control tab automatically.
- **`assets/box3d.ico`** — Multi-size (16–256 px) isometric cube icon for the Windows
  GUI executable. Embedded via `--icon assets/box3d.ico` in `release.yml`.
- **`tools/fix_template_alpha.py`** — Standalone PIL script that anti-aliases the alpha
  channel of a template PNG (threshold → GaussianBlur). Supports glob for all profiles.
- **"✦ Fix Template Alpha" button** in the Designer left panel; applies the same
  algorithm in-place and reloads the result into the canvas.

### Fixed

- **PyInstaller relative-import crash** (`gui/app.py`) — Changed all three `from .x`
  imports to absolute `from gui.x` imports so the frozen executable (where the module
  has no parent package) loads correctly.
- **GUI executable opens terminal/CMD** — Added `--noconsole` to both Linux and Windows
  GUI PyInstaller build steps in `release.yml`.
- **Live preview never showed images** — Two root causes fixed:
  1. `core/pipeline.py`: `stem` was `cover_path.stem` (filename only), so covers inside
     subdirectories produced output at `output/sub/game.webp` but the preview searched
     for `output/game.webp`. Now `stem` is the full relative path from `covers_dir`.
  2. `gui/control_tab.py`: `except Exception: pass` silently swallowed all failures;
     errors now appear in the progress log.
- **Designer config not persisted** — `DesignerTab.save_config()` and `_restore_config()`
  added with `dsn_`-prefixed keys; `_restore_config` deferred via `after(200, ...)` to
  ensure canvas is initialised before state is applied.
- **`save_config()` overwrote the other tab's settings** — Both tabs now use load →
  update → write (merge-based) to preserve keys belonging to the other tab.
- **Logo rotation aliasing** — `spine_builder.py`: `Image.rotate()` now uses
  `resample=Image.BICUBIC` (was defaulting to `NEAREST`, causing stair-step edges on
  non-90° rotated logos).

### Improved

- **Warp alpha feathering** (`engine/perspective.py`) — `GaussianBlur(radius=1.2)` on
  the alpha channel only after `Image.transform`; smooths the hard binary edge at quad
  boundaries without touching RGB content.
- **Cover resize LANCZOS** (`engine/perspective.py`) — `resize_for_fit` stretch mode
  changed from `BICUBIC` to `LANCZOS` for better high-frequency detail preservation.
- **Post-warp unsharp mask** (`engine/compositor.py`) — Mild `UnsharpMask(r=0.8, 40%,
  threshold=2)` applied to RGB only after cover warp, recovering softness introduced by
  perspective resampling; alpha is unchanged.

---

## [2.1.0] — 2026-04

### Added

- **Desktop GUI — Designer Pro tab** (`gui/designer_tab.py`) — Visual profile geometry editor
  built natively into the `box3d-gui` desktop application. Full feature parity with the
  browser-based Designer Pro: template loading, spine/cover/logo/marquee object placement,
  quad-corner drag editing, spine-slot configuration, profile import/export, live JSON preview.
- **`gui/designer_engine.py`** — Pure canvas interaction engine (zero CustomTkinter widgets).
  Handles zoom-to-cursor (scroll wheel), pan (middle button, Space+drag), drag/resize with
  corner handles, snap-to-grid, arrow-key nudge (1 px / 10 px with Shift), hit-testing
  (ray-casting polygon containment), and profile import/export via `build_profile()` /
  `import_profile()`.
- **`gui/constants.py`** — Shared colour palette, font constants, and designer object colours
  extracted from `app.py` for reuse across all GUI modules.
- **`gui/control_tab.py`** — Control Center UI extracted from the monolithic `app.py` into a
  self-contained class (`ControlTab`), accepting an `on_status_change` callback.
- **Two-tab layout** in `gui/app.py` — `CTkTabview` with **Control** and **Designer** tabs;
  `app.py` reduced from 909 lines to ~130 lines.

### Fixed

- **Logo paths always `None` in GUI and web server** (issue #24) — `gui/control_tab.py` and
  `web/server.py` were hardcoding `logo_paths = {"top": None, "bottom": None}`, so
  `logo_top.png` / `logo_bottom.png` in a profile's `assets/` directory were silently ignored.
  Both modules now call `_auto_logo(profile.root / "assets", stem)` — matching the CLI
  behaviour that was already correct.

### Changed

- **`gui/app.py`** refactored from a 909-line monolith to a ~130-line thin shell. All
  application logic now lives in the focused module that owns it.
- **`pyproject.toml`** version bumped `2.0.0` → `2.1.0`.
- **`CLAUDE.md`** updated: version, test counts, module map, CLI defaults, new constraints.
- **`README.md`** updated: test counts, circuit breaker description, GUI section, Designer Pro
  section, architecture tree.

---

## [2.0.0] — 2026-03

### Added (SPRINT-UX-FINAL)

- **Default-serve behaviour** — running `box3d` with no subcommand now launches
  the web server on `127.0.0.1:8000` when the `[web]` extra is installed.
  Falls back to the help text otherwise.
- **`POST /api/open-folder`** — opens a directory in the OS native file manager
  (Finder on macOS, Explorer on Windows, xdg-open on Linux). Used by the
  `📂` buttons and the "Open Output Folder" button in the summary modal.
- **`GET /api/preview/{filename}`** — serves a rendered output image from
  `_last_output_dir` for in-browser preview. Path-sanitised (bare filename only).
- **`/designer/` static mount** — Box3D Designer Pro is now accessible at
  `http://127.0.0.1:8000/designer/` alongside the Control Center.
- **`rgb_matrix` on `RenderRequest`** — Control Center can now send RGB channel
  multipliers to the pipeline; the colour picker converts hex → `[r, g, b]` floats.
- **`first_stem` + `output_format` in SSE sentinel** — allows the UI to construct
  the preview URL after a successful render.
- **Spine-source `<select>`** in the Control Center — exposes `left / right / center`
  without requiring the CLI.
- **RGB colour picker** — `<input type="color">` with a normalised float readout
  and a ↺ reset button that returns to neutral (`1.0, 1.0, 1.0`).
- **`📂` folder buttons** next to each path input — click to open the typed path
  in the OS file manager via `POST /api/open-folder`.
- **Output preview image** in the summary modal — displays the first successfully
  rendered cover via `GET /api/preview/{stem}.{format}`.
- **"Open Output Folder" button** in the summary modal.
- **Header nav** in the Control Center — links to Control Center (active state)
  and to Designer Pro in a new tab.

### Removed (SPRINT-UX-FINAL)

- **`temp_dir` parameter** — `RenderPipeline.__init__` keeps `temp_dir` as a
  silent legacy keyword for API compatibility but no longer stores or uses it.
  `run()` no longer calls `self.temp_dir.mkdir()`.
- **`data/output/temp` bootstrap folder** — removed from `_bootstrap_data_dir()`.
  Box3D has used zero temp files since Sprint 3 (ADR-003); the directory was
  scaffolded but never written to.
- **`--temp` CLI flag** — removed from the `render` subparser.

---

### Added (SPRINT-PERF-BATCH-01)

- **Vectorised homography matrix** — `engine/perspective.py:build_matrix` now
  constructs the 8×8 system with NumPy array indexing instead of a Python loop.
- **`lru_cache` for perspective coefficients** — `solve_coefficients()` delegates
  to a cached inner function `_solve_cached(src_pts: tuple, dst_pts: tuple)`.
  Identical quad pairs (same-profile batch) are solved once.
- **`--workers auto`** — CLI accepts `"auto"` as a workers value (resolved via
  `os.cpu_count()`). `_workers_type()` argparse type handles the conversion.

---

### Added (SPRINT-API-FOUNDATION-01)

- **`RenderSummary` dataclass** in `core/models.py` — structured result object
  replacing the plain `dict[str, int]`. Fields: `total`, `succeeded`, `skipped`,
  `failed`, `dry`, `elapsed_time`, `errors`, `breaker_tripped`. `.to_dict()`
  returns a JSON-serialisable dict.
- **`on_progress` callback** on `RenderPipeline.run()` — fired after each cover
  completes; signature `(done: int, total: int, result: CoverResult) -> None`.
- **`print_summary()`** in `cli/main.py` — formats the `RenderSummary` for
  terminal display; decoupled from the pipeline.

---

### Added (SPRINT-WEB-BACKEND-01 / SPRINT-WEB-FRONTEND-01 / SPRINT-WEB-DOCS-QA-01 / SPRINT-DISTRIBUTION-FINAL)

- **`web/server.py`** — FastAPI server with CORS, SSE progress streaming, and
  a static mount for the Control Center UI.
- **`web/ui/`** — Control Center: vanilla JS SPA (`index.html`, `app.js`,
  `style.css`). No framework, no build step.
- **`box3d serve`** CLI command — starts Uvicorn; `--host` and `--port` flags.
- **`tests/test_web.py`** — `TestClient` tests for the API; uses
  `pytest.importorskip("fastapi")` so the suite is skipped when `[web]` is absent.
- **`httpx`** added to the `[web]` optional dependency group (required by
  Starlette `TestClient`).
- **PyInstaller packaging** — `release.yml` updated with `--add-data "web/ui:web/ui"`,
  `--add-data "tools:tools"`, and 10 `--hidden-import` flags for uvicorn/fastapi.

---

### Added (Designer Pro theme system)

- **Dark / Light / Retro themes** in `tools/box3d_designer_pro/index.html` — toggle
  from the toolbar; preference persisted in `localStorage`. Retro theme adds a CRT
  flicker animation on the logo. Version bumped to v1.3.0.

---

## [2.0.0-rc1] — 2026-03

### Added

- Plugin profile system (`profiles/` directory; zero code changes for new styles)
- Three built-in profiles: `mvs` (703×1000), `arcade` (665×907), `dvd` (633×907)
- Per-slot logo rotation (`LogoSlot.rotate` int degrees)
- Circuit breaker: aborts after 10 consecutive errors or > 20 % error rate
- `_safe_open()` — centralised OOM-hardened image loader (thumbnail ≤ 8 192 px)
- PyInstaller standalone executables (`_bundle_dir()` / `_data_dir()` split)
- `_bootstrap_data_dir()` — idempotent first-run folder creation
- `_bootstrap_profiles()` — copies built-in profiles to `<exe-dir>/profiles/` on first run
- `_bootstrap_instructions()` — generates `instructions.txt` on first run
- `profiles validate` command
- `designer` command (opens Designer Pro via `webbrowser.open()`)
- `--log-file ""` shorthand for the default log path
- Four ADRs in MADR format (boundary enforcement, OOM hardening, zero-disk-churn, alpha semantics)
- 49-test suite across 6 classes
- 35-variant visual regression runner
- CI matrix: Python 3.11 / 3.12 / 3.13 with `cancel-in-progress`
- Box3D Designer Pro self-contained visual editor

### Changed

- Architecture: monolithic script → strict `cli/` → `core/` → `engine/` tiers
- `build_spine()` accepts pre-loaded `PIL.Image` objects (no disk I/O in engine)
- OOM hardening extended to two independent layers (profile load + `_safe_open()`)
- `alpha_weighted_screen` output alpha corrected to `np.maximum(dst, src)` (union)
- `run.sh` / `test.sh`: `PYTHONPATH` corrected from non-existent `src/`

### Removed

- Intermediate spine temp files (replaced by in-memory `PIL.Image` transfer, ADR-003)
- `RenderOptions.with_logos` (logo control via `logo_paths={}`)
- `sys.path.insert` from `cli/main.py`

### Fixed

- PyInstaller output breakage (default paths now resolve to `<exe-dir>/data/`)
- `profiles validate` was a no-op
- `designer` command crashed (`subprocess.call` on non-existent file)
- `PYTHONPATH` in shell scripts pointed to non-existent `src/`
- `alpha_weighted_screen` docstring mismatch

---

## [1.x]

Version 1.x was a single-file script without plugin profiles, parallel rendering, or formal tests. No changelog was maintained for that series.

---

[Unreleased]: https://github.com/RtaSistemas/box3d/compare/v3.4.0_box3d...HEAD
[3.4.0]:      https://github.com/RtaSistemas/box3d/compare/v3.3.0_box3d...v3.4.0_box3d
[3.3.0]:      https://github.com/RtaSistemas/box3d/compare/v3.2.0_box3d...v3.3.0_box3d
[3.2.0]:      https://github.com/RtaSistemas/box3d/compare/v3.1.1_box3d...v3.2.0_box3d
[3.1.1]:      https://github.com/RtaSistemas/box3d/compare/v3.1.0_box3d...v3.1.1_box3d
[3.1.0]:      https://github.com/RtaSistemas/box3d/compare/v3.0.10RC_box3d...v3.1.0_box3d
[3.0.10]:     https://github.com/RtaSistemas/box3d/compare/v3.0.10RC_box3d...v3.1.0_box3d
[3.0.10RC]:   https://github.com/RtaSistemas/box3d/compare/v3.0.9RC_box3d...v3.0.10RC_box3d
[3.0.9RC]:    https://github.com/RtaSistemas/box3d/compare/v3.0.8RC_box3d...v3.0.9RC_box3d
[3.0.8RC]:    https://github.com/RtaSistemas/box3d/compare/v3.0.7RC_box3d...v3.0.8RC_box3d
[3.0.7RC]:    https://github.com/RtaSistemas/box3d/compare/v3.0.0RC_box3d...v3.0.7RC_box3d
[3.0.0RC]:    https://github.com/RtaSistemas/box3d/compare/v2.1.0RC_box3d...v3.0.0RC_box3d
[2.1.0]:      https://github.com/RtaSistemas/box3d/compare/v2.0.0RC_box3d...v2.1.0RC_box3d
[2.0.0]:      https://github.com/RtaSistemas/box3d/releases/tag/v2.0.0RC_box3d
[2.0.0-rc1]:  https://github.com/RtaSistemas/box3d/releases/tag/box3d_RC2.0.0
