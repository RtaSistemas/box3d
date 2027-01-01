# Decisions

This log contains the architecture decisions of box3d (ADR = Architecture Decision Record).
Each record tells you the problem, the decision and the result.

| No. | Decision | Status |
|---|---|---|
| [001](#adr-001-examine-each-value-of-a-profile) | Examine each value of a profile | In use |
| [002](#adr-002-limit-of-8192-pixels) | Limit of 8192 pixels | In use |
| [003](#adr-003-no-temporary-images) | No temporary images | In use |
| [004](#adr-004-the-template-makes-the-box-visible) | The template makes the box visible | In use |
| [005](#adr-005-web-interface-in-a-thread) | Web interface in a thread | Replaced by ADR-011 |
| [006](#adr-006-the-pipeline-reports-its-progress) | The pipeline reports its progress | In use |
| [007](#adr-007-one-module-for-each-part-of-the-window) | One module for each part of the window | In use |
| [008](#adr-008-one-function-finds-the-logos) | One function finds the logos | In use |
| [009](#adr-009-blend-in-srgb) | Blend in sRGB | In use |
| [010](#adr-010-imagemagick-is-the-only-image-engine) | ImageMagick is the only image engine | In use |
| [011](#adr-011-one-graphical-interface) | One graphical interface | In use |
| [012](#adr-012-cartridges-are-profiles-without-a-spine) | Cartridges are profiles without a spine | In use |
| [013](#adr-013-each-profile-has-one-type) | Each profile has one type | In use |
| [014](#adr-014-the-color-of-the-plastic-is-in-the-profile) | The color of the plastic is in the profile | In use |
| [015](#adr-015-discs-are-the-third-type-of-profile) | Discs are the third type of profile | In use |
| [016](#adr-016-cartridges-and-discs-have-the-three-logos-of-a-spine) | Cartridges and discs have the three logos of a spine | In use |
| [017](#adr-017-a-mix-uses-the-finished-pieces) | A mix uses the finished pieces | In use |
| [018](#adr-018-a-box-can-have-a-real-spine) | A box can have a real spine | In use |
| [019](#adr-019-one-selection-for-each-part-of-the-picture) | One selection for each part of the picture | In use |
| [020](#adr-020-a-setup-belongs-to-the-position-of-a-button) | A setup belongs to the position of a button | In use |
| [021](#adr-021-the-engine-gives-colors-as-numbers) | The engine gives colors as numbers | In use |
| [022](#adr-022-ask-before-a-picture-replaces-a-file-of-the-user) | Ask before a picture replaces a file of the user | In use |
| [023](#adr-023-box3d-adds-itself-to-the-linux-menu-after-a-question) | box3d adds itself to the Linux menu, after a question | In use |
| [024](#adr-024-archive-a-subfolder-and-delete-only-what-is-safe) | Archive a subfolder, and delete only what is safe | In use |
| [025](#adr-025-the-usual-shapes-of-a-cover-are-numbers) | The usual shapes of a cover are numbers | In use |
| [026](#adr-026-box3d-can-replace-the-images-of-the-user) | box3d can replace the images of the user | In use |
| [027](#adr-027-one-look-for-box3d-emupipeline-and-esth) | One look for box3d, EmuPipeline and ESTh | In use |

---

## ADR-001: Examine each value of a profile

**Date:** 2026-01

**Problem.** Users write `profile.json` files. A wrong value caused an error later, during the render.
The message did not show the cause.

**Decision.** `core/registry.py` examines all values when it loads a profile. If a value is wrong, box3d does not
use the profile. It continues with the other profiles.

**Result.**

- The engine receives only correct profiles.
- `box3d profiles validate` and the window show the cause.

---

## ADR-002: Limit of 8192 pixels

**Date:** 2026-01

**Problem.** An image of 16 000 × 16 000 pixels uses approximately 1 GB of memory. Some images of this size can
stop a small computer.

**Decision.** No side of an image can be larger than 8192 pixels. There are two independent checks:

1. `ProfileGeometry` refuses a profile with a larger size.
2. `_safe_open()` makes a larger image smaller. It decodes a JPEG file at a smaller scale from the start.

**Result.**

- The memory for each worker has a limit.
- You cannot make boxes larger than 8192 pixels.

---

## ADR-003: No temporary images

**Date:** 2026-02

**Problem.** The first version wrote the spine to a temporary file for each cover. This was slow, and each worker
needed its own file names.

**Decision.** All images between the steps stay in memory. box3d writes only the finished box.

**Result.**

- The render is faster, and there are no files to remove.
- Each worker needs more memory. ADR-002 sets a limit to it.

---

## ADR-004: The template makes the box visible

**Date:** 2026-03

**Problem.** The template also shows parts that are outside the cover and the spine, for example the plastic
edges. In one version, the blend kept only the alpha of the cover and the spine. All edges of the box disappeared.

**Decision.** The output is visible where the spine, the cover or the template is visible.

**Result.** All parts of the template are in the output. `screen_over()` obeys this rule and has a test for it.

---

## ADR-005: Web interface in a thread

**Date:** 2026-03. **Status:** Replaced by [ADR-011](#adr-011-one-graphical-interface).

box3d had a web interface with FastAPI. A render blocked the server, so it ran in a different thread.
The web interface does not exist now.

---

## ADR-006: The pipeline reports its progress

**Date:** 2026-03

**Problem.** The command line and the window show the progress in different ways.

**Decision.** `RenderPipeline.run()` calls the function `on_progress(done, total, result)` after each cover.
It returns a `RenderSummary` at the end.

**Result.**

- The pipeline does not know how the progress is shown.
- The function runs in the thread of the pipeline. Thus it must be fast.

---

## ADR-007: One module for each part of the window

**Date:** 2026-04

**Problem.** All the code of the window was in one file with 909 lines. It was not possible to test the drawing
functions alone.

**Decision.** Each part has its own module: the window, the Control tab, the Designer tab and the canvas of the
Designer. `designer_engine.py` contains no CustomTkinter widgets.

**Result.** A change to one part does not change the other parts. Later versions added `widgets.py`,
`profile_picker.py` and `jobs.py` in the same way.

---

## ADR-008: One function finds the logos

**Date:** 2026-04

**Problem.** The command line used the logos in the `assets/` folder of a profile. The window did not use them,
because it had its own code.

**Decision.** `auto_logo()` in `cli/utils.py` finds the top and bottom logos. Each interface must use it.

**Result.** The command line and the window make the same box.

---

## ADR-009: Blend in sRGB

**Date:** 2026-12. This decision replaces the linear light blend of version 3.0.2.

**Problem.** The templates were made in a program that blends in sRGB. The arcade and dvd templates have a weak
light on all of the front. In linear light, this light was too strong: the value 30 became 67, not 40.
The covers did not have sufficient contrast. A sharpness filter and a blur of the edges also decreased the quality.

**Decision.**

- Blend in sRGB.
- Do not sharpen the cover after the perspective.
- Do not blur the edges of the box.

**Result.**

- The colors are the same as those of the cover.
- A template with rough edges stays rough. Use **Fix alpha** in the Designer to correct it.

---

## ADR-010: ImageMagick is the only image engine

**Date:** 2026-12

**Problem.** Three tools made the images: Pillow, NumPy and pyvips. If pyvips was missing, Pillow did the same
work with less quality. Thus the same command gave different results on different computers.

**Decision.**

- ImageMagick does all image work, through the Wand package.
- There is no second engine. If ImageMagick is missing, box3d stops with a message.
- box3d supports ImageMagick 6.9 and 7. It uses only functions that are equal in the two versions.
- Pillow stays in the window only, because Tk cannot show other images.

**Result.**

- There is one result on all computers, with better details and less code.
- ImageMagick is necessary. The executables include it, and 64-bit Linux downloads it.
- ImageMagick can run script formats. Thus `_safe_open()` permits only five image formats.

---

## ADR-011: One graphical interface

**Date:** 2026-12

**Problem.** There were two graphical interfaces and two profile editors. Each option was written two times.
The web interface had fewer functions, and the same error was in the two editors.

**Decision.** Keep the command line and the desktop window. Remove the web interface, `box3d serve`,
`box3d designer` and the editor for the browser.

**Result.**

- Each option has one place in the window.
- The executables are smaller.
- You cannot use box3d from a telephone or from a different computer.

---

## ADR-012: Cartridges are profiles without a spine

**Date:** 2026-12

**Problem.** A cartridge has a label with rounded corners and no spine. Each profile needed a spine, and the
cover was always a full quadrilateral.

**Decision.**

- `spine` and `spine_quad` are optional.
- An optional picture, `cover_mask.png`, gives the shape of the cover. There are no values for corners or curves.
- `cover_logo` puts the marquee on a blurred cover. box3d uses it only when the cover does not have the shape of the label.

**Result.**

- The profiles that users made do not change.
- A mask can have all shapes. Thus discs do not need a different function.
- The Designer cannot change the mask. [ADR-025](#adr-025-the-usual-shapes-of-a-cover-are-numbers) changes this.

---

## ADR-013: Each profile has one type

**Date:** 2026-12

**Problem.** Boxes and cartridges were in one list and used the same options. A cartridge showed the options of a spine
that it does not have. Discs and other types will come later, and one list would then become difficult to use.

**Decision.**

- A profile has one type: box or cartridge. Its folder sets the type: `profiles/boxes/` or `profiles/cartridges/`.
- Each type has its own options, output folder and place in the window.
- The command line refuses the options of the other type.
- A profile does not know the profile of the other type. The window only keeps the last selection of each type.

**Result.**

- A new type needs a new folder and a new `Form` in the window. The types that exist do not change.
- box3d moves the profiles of older versions to `profiles/boxes/`.
- On the command line, boxes and cartridges need two commands.

---

## ADR-014: The color of the plastic is in the profile

**Date:** 2026-12

**Problem.** `--rgb` multiplies the colors of the template. A black cartridge could not become a good white or red one:
the reflections became too strong, and the label changed color too.

**Decision.**

- The template of a cartridge or a plastic case is a neutral gray body. `light.png` contains only the reflections.
- `plastic_color` in the profile gives the body its color. box3d adds the reflections after the color.
- `--plastic-color` and the window change the color for one render. `--rgb` is only for
  profiles without `plastic_color`. Thus each profile has one color option.

**Result.**

- One drawing makes cases and cartridges in all colors. The cover and the label do not change.
- The included profiles look the same as before.
- Cardboard boxes, `cd` and `saturn` keep their own colors: these are a part of the drawing.

---

## ADR-015: Discs are the third type of profile

**Date:** 2026-12

**Problem.** A disc and a cartridge have no spine. But the center of a disc is a hole. A cover on a disc loses the part
in the center, and frequently the title is there.

**Decision.**

- A disc has its own type and its own folder, `profiles/discs/`. The files are the same as those of a cartridge.
- box3d uses the real art first, then the marquee on a blurred cover, then the cover.
- A cartridge uses the marquee only when the cover does not have the shape of the label. A disc always uses it.
- The title is off for a disc. `--spine-title` turns it on.
- `plastic_color` is the color of the clear ring.

**Result.**

- The engine has no new function: `cover_mask.png` makes the round shape and the hole.
- In `profile.json`, nothing shows the difference between a disc and a cartridge. Only the folder does.
  Thus the Designer asks for the type when you click **New**, and the type does not change.

---

## ADR-016: Cartridges and discs have the three logos of a spine

**Date:** 2026-12

**Problem.** A real label and a real disc show the logo of the game and the logo of the console. box3d had space only
for the logo of the game, and the Designer did not show this space.

**Decision.**

- `cover_top` and `cover_bottom` are new spaces beside `cover_logo`. The three can have `center_x`: a label is wide.
- The Designer uses the same tools for the spine and for the cover. The spaces are on the spine of a box, and on
  the cover of a cartridge or a disc.
- box3d does not draw logos on a real label or on real disc art: these have the logos.
- box3d does not include logos of companies. The user adds them to the profile.

**Result.**

- A profile without these values gets default spaces. The pictures change only when the profile has a top or bottom logo.
- `--top-logo`, `--bottom-logo` and `--no-fixed-logos` are for all types. `--no-rotate` stays for the spine only.

---

## ADR-017: A mix uses the finished pieces

**Date:** 2026-12

**Problem.** Users want one picture with the box, the cartridge or the disc, the marquee and a screenshot. The types
of profiles must stay separate (ADR-013), and two places with the same options cause errors.

**Decision.**

- `MixPipeline` gets the pieces from one `RenderPipeline` for each type. It does not draw boxes or cartridges.
- A profile does not contain data about a mix, and a box does not know its cartridge.
- The **Mix** tab has only the screenshots, the pieces and the output. The covers, the marquees and the options
  of each type stay in the **Control** tab.
- There is one layout, and its numbers are in `engine/mix.py`. There is no editor for the positions.
- The size is always 1440 × 1080 pixels. The ground shadow and the reflection of a piece are off.
- Since version 3.1.0, the box and the medium have their real proportion. Each profile has its `real_height` in mm, and
  the engine gets only the relation between the two heights. A very small card has a minimum size.

**Result.**

- A new profile operates in a mix without more work.
- `RenderPipeline` and `MixPipeline` have the same base class. Thus the circuit breaker, **Skip existing** and
  **Cancel** operate the same way.
- There will be no more layouts. ES-DE makes such a picture itself, from the 3D box, the disc or the cartridge, the
  marquee and the screenshot. The mix of box3d is for other programs, and for games without a screenshot.

---

## ADR-018: A box can have a real spine

**Date:** 2026-12

**Problem.** Some users have pictures of complete spines for many games. box3d could only build a spine from the cover
and the logos. A profile with a very large logo space gave the same result, but it used the folder of the marquees.

**Decision.**

- Each type has one folder for its real art: spines for boxes, labels for cartridges, and disc art for discs.
  In the code, this is one value, `art_dir`, because a profile has only one type (ADR-013).
- Real art has priority for each game. box3d does not draw logos or a title on it.
- The picture fills the spine without a cut. A picture that lies on its side is turned clockwise.

**Result.**

- The profiles do not change, and there is no option for the proportions or for the direction.
- A mix uses the real spines without more work, because it uses the finished pieces (ADR-017).

---

## ADR-019: One selection for each part of the picture

**Date:** 2026-12

**Problem.** Your picture, the blurred cover and the switch **Spine art** changed the same spine. The title and the
fallback logo used the same space. For a cartridge, box3d compared shapes and selected the cover or the blurred cover
itself. Users could not see which option had priority.

**Decision.**

- The user selects what a part shows. The selections exclude each other, and all of them are visible.
- The options that a selection does not use stay visible, but they are gray. The window tells why.
- box3d does not select for the user. The rule of the 23 % cut is gone.
- There is one exception: a game without a picture or without a logo must also get a good result. The window tells how
  many games this applies to.

**Result.**

- Cartridges with a high label, for example `switch-cart`, show the cover only after the selection of **Cover**.
- The old options of the command line continue to operate. `--art` and `--missing-logo` are the same selections.
- The window reads the switches of older configuration files and changes them to the new selections.

---

## ADR-020: A setup belongs to the position of a button

**Date:** 2026-12

**Problem.** The picture of the controls shows the action of each button. The same collection must work with different
controllers, and the name of a button changes: the bottom button is A, ✕ or B. Most games of a system have almost the
same controls, but some are different.

**Decision.**

- The texts use the position of a button (`button_bottom`), and not its name.
- There are two levels: one setup for the system, and a full setup for a game that needs it. box3d does not mix the two.
- All setups are in one CSV file, because a spreadsheet program is the fastest way to write many of them.
- A controller is a folder with a gray drawing, one lit layer for each button, and the lines. Thus a new controller needs
  no code. The gamepads are not profiles: they have no cover and no options.
- The piece at the bottom is a finished piece, as in a mix (ADR-017).
- The hotkeys belong to the emulator, and not to a game or a system. Thus they have their own small file, `hotkeys.csv`,
  beside the setups. They use the same names for the buttons. The picture has space for four of them.

**Result.**

- A change of the controller changes no texts.
- The window and a spreadsheet program can use the same file. box3d keeps the separator and the other columns.
- The drawings are fixed in size. A setup with buttons that the controller does not have loses nothing.

---

## ADR-021: The engine gives colors as numbers

**Date:** 2026-12

**Problem.** Some pictures of a batch failed with `Unrecognized color string "transparent"`. ImageMagick 6 keeps the
names of the colors in a list that it changes during a search. A search in another thread can then miss a name.

**Decision.** The engine never gives ImageMagick the name of a color, only values such as `#000000`. It also gives
`Image()` and `rotate()` a background, because Wand uses the name "transparent" without one.

**Result.** A test records all colors during the render of a box, a cartridge, a disc, a mix and a picture of the
controls. It fails if one is a name.

---

## ADR-022: Ask before a picture replaces a file of the user

**Date:** 2026-12

**Problem.** A finished picture has the name of its cover. A marquee, a label and a screenshot have it too. If the output
folder was one of their folders, the new pictures replaced these files without a message.

**Decision.**

- box3d always refuses an output folder in the covers folder. The next batch would use the new pictures as covers.
- For the other folders of the user, the window asks. The user can have a reason, for example a folder with old pictures.
- The command line cannot ask, because it can run without a person. Thus it refuses the folder.
- box3d compares the real folders, after each link. It does this for each subfolder of the covers, because one subfolder
  can be a link to a different place.

**Result.**

- `_Batch.replaces()` gives the names of the folders. The window and the command line decide what to do.
- box3d does not compare each file name. A different extension also gets the question.

---

## ADR-023: box3d adds itself to the Linux menu, after a question

**Date:** 2026-12

**Problem.** A Windows program contains its icon. A Linux program cannot. The menu, the taskbar and the file manager take
the icon from a `.desktop` file, which must be in a folder of the user, outside the folder of box3d.

**Decision.**

- The window asks on the first start. Without a "yes", box3d writes nothing outside its folder.
- Only the Linux program from the Releases page asks. The source version has no fixed program to start.
- If the user moves the program, the next start corrects the entry without a question.
- If the user deletes the entry, box3d does not make it again.

**Result.** `gui/menu_entry.py` writes two files: the entry and the icon. An installer or a package is not necessary.

---

## ADR-024: Archive a subfolder, and delete only what is safe

**Date:** 2026-12

**Problem.** A user makes one system after the other. When a system is complete, its files are in up to eleven folders. The
user wants them in one file and out of the way, also the covers and the other files in `inputs`. This is the first function
of box3d that deletes files of the user.

**Decision.**

- The user selects one subfolder. "All covers" cannot be archived. Files that are not in a subfolder stay.
- A ZIP file, because each system can open it. It has the folders of `data/`, so the user can extract it there.
- box3d first makes a plan: the list of the files. The question shows it, and only these files are deleted.
- box3d reads the finished ZIP file again and compares each file with the original. Only then does it delete. After an
  error or a cancel, nothing is deleted.
- **A file behind a link is copied, but never deleted.** The guide recommends links to the folders of a frontend, and those
  files belong to the frontend. A link above the folder of the user does not count: on some systems, `/home` is a link.
- The user can select a folder outside `data/` that a different program also uses. There is no link, so box3d deletes its
  files. The question names each such folder.
- box3d refuses when one of its other folders is inside the subfolder.
- The covers are deleted last. If the work stops in the middle, the user can still select the subfolder.
- The command line cannot ask. It shows the plan, and does the work only with `--yes`.

**Result.**

- `plan_archive()` and `make_archive()` are in `core/pipeline.py`. The window and the command line use the same functions.
- box3d finds a link when the real path of a folder is not the one that its name gives. This also finds the junctions of
  Windows, which Python 3.11 does not show as links.
- The ZIP file grows on the disk under a temporary name, because a collection does not fit in the memory.

---

## ADR-025: The usual shapes of a cover are numbers

**Date:** 2026-12

**Problem.** Round corners and discs needed `cover_mask.png`. The user had to paint it in a different program and copy it to
the folder. All included cartridges and discs have such a mask, but the Designer could not make one. A photo as a template
needed a different program too, because it hides the cover.

**Decision.**

- `profile.json` has an optional `cover_shape`: round corners with a radius, or a disc with a hole. `cover_mask.png` stays, for
  all other shapes.
- The engine draws the shape for each batch. box3d does not write a mask for it, because then two places could tell different
  things.
- The numbers are fractions of the cover. They stay correct when the user moves a corner.
- On a box, the corners beside the spine stay square.
- **Cut out the cover** makes holes in the template with the same shape. They are a little smaller than the parts, so the
  template hides the joint. It changes only the picture in the memory, and **Undo** brings it back.
- The Designer has no brush and no layers. A drawing program does this better.

**Result.**

- The included profiles do not change.
- `engine/shape.py` has the lines for the drawing in the Designer and for the finished box. They are always the same.
- An older version of box3d ignores `cover_shape`.

---

## ADR-026: box3d can replace the images of the user

**Date:** 2026-12

**Problem.** The covers and the logos of one system can use 1 GB or 2 GB as PNG files. The user converted them in a
different program, and sometimes cut the same border off all of them.

**Decision.**

- **Prepare images…** converts one folder to WebP, crops it, or both. The new files replace the old ones, because the
  function is there to free space on the disk.
- box3d writes the new file under a temporary name, reads it again and compares its size in pixels. Only then does it
  replace the old one. Each file is complete before the next one, so an error or a cancel leaves no broken file.
- **A file behind a link never changes**, as in [ADR-024](#adr-024-archive-a-subfolder-and-delete-only-what-is-safe).
- Two files with one name stay: box3d cannot know which one is correct.
- The crop is in percent, because the images of one folder can have different sizes. The window does not keep it for the
  next time, because a second crop would remove a part of the art.
- The window shows the images with unusual proportions first. A crop for all is probably wrong for these.
- The function does not enlarge, download or correct images. Other programs do this better.

**Result.**

- `plan_prepare()` and `prepare_images()` are in `core/pipeline.py`. The window and the command line use the same functions.
- A converted file keeps the date of the old one. Thus `--skip-existing` does not make the boxes again. After a crop, it does.

---

## ADR-027: One look for box3d, EmuPipeline and ESTh

**Date:** 2027-01

**Problem.** The same users have three programs: EmuPipeline prepares the library, box3d makes the art, and ESTh draws the
theme of ES-DE. Each one had its own colors. In box3d, the outline of a field had a contrast of 1.3:1 with the card below it.
WCAG asks for 3:1. Cyan was the color of titles, of the open tab and of buttons, thus it did not show what to do.

**Decision.**

- The three programs use the same colors, and each color has one meaning. Cyan is the main action, what is chosen and the
  focus. Red is an error, and what changes or deletes files. Amber shows that something is missing, and green a good end.
  Magenta is only in the name of the program.
- `_BORDER` is only for lines that separate. Fields, buttons and menus use `_OUTLINE`.
- All colors are in `gui/constants.py`. `tests/test_colors.py` measures their contrast and finds a color in a different module.
- A status always has an icon and a text, because some users cannot tell the colors apart.
- In the drawing of the Designer, each name has a dark plate, because the template below it can have any color.
- **The name in the top bar is a picture.** Tk can use a font file only when the font is installed. On Linux, CustomTkinter
  copies the file to `~/.fonts`, and box3d does not write there without a question
  ([ADR-023](#adr-023-box3d-adds-itself-to-the-linux-menu-after-a-question)). Pillow draws the name from the font in `engine/fonts/`.
- All other texts keep the font of the system, for the same reason.

**Result.**

- No function of the window changed its position or its name.
- The videos in `docs/videos/` still show the old look.
