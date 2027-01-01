# box3d

**box3d makes 3D box pictures from flat game covers.**

[![CI](https://github.com/RtaSistemas/box3d/actions/workflows/ci.yml/badge.svg)](https://github.com/RtaSistemas/box3d/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/RtaSistemas/box3d?include_prereleases)](https://github.com/RtaSistemas/box3d/releases)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue.svg)

![box3d: flat cover in, 3D box out. A flat cover of the game Iron Lion is beside its finished box](docs/images/cover.webp)

Put your covers in a folder and select a box type. box3d makes one box for each cover.
You can use a desktop window or the command line.

- **16 box types, 13 cartridges and 4 discs.** Each one is a profile. You can make your own profiles.
- **Mixes.** One picture can show the box, the cartridge or the disc, the marquee and a screenshot of a game.
- **Pictures of the controls.** A drawing of your controller shows the action of each button in a game.
- **Many covers in one operation.** box3d can render thousands of covers and can skip the finished ones.
- **Your files are safe.** box3d does not write in the folder of your covers. It asks before it writes in a folder of
  your other pictures.
- **Live preview.** The window shows the finished box while you change the options.
- **Spine with a logo or a title.** box3d reads game logos, `gamelist.xml` and MAME DAT files.
- **Shadow and reflection.** The background of each picture is transparent.
- **One system at a time.** Select a subfolder, for example `snes`. When it is complete, box3d can put all its files in a
  ZIP file and clean the folders.
- **Cover check.** box3d finds small, blurry, blank and duplicate covers before the render.

| | |
|---|---|
| ![The 16 included boxes](docs/images/showcase-boxes.webp) | ![The 13 cartridges and the 4 discs](docs/images/showcase-cartridges.webp) |
| ![A mix with a box, a cartridge, a logo and a screenshot](docs/images/showcase-mix.webp) | ![A picture of the controls](docs/images/showcase-gamepad.webp) |

![The Control tab of the desktop window](docs/images/showcase-window.webp)

The games in these pictures are not real. Their covers, logos, labels and discs are in
[docs/samples](docs/samples/README.md), and you can use them to try box3d.

**Videos**, one for each tab of the window, with voice and subtitles in English:
[Control](docs/videos/box3d-1-control.mp4), [Designer](docs/videos/box3d-2-designer.mp4),
[Mix](docs/videos/box3d-3-mix.mp4) and [Gamepad](docs/videos/box3d-4-gamepad.mp4).

---

## Download

Get the newest version from the [Releases page](https://github.com/RtaSistemas/box3d/releases).
These files include all that the program needs. You do not install Python or ImageMagick.

| System | Desktop window | Command line |
|---|---|---|
| Windows (64-bit) | `box3d-gui-windows-x64.zip` | `box3d-windows-x64.exe` |
| Linux (64-bit) | `box3d-gui-linux-x64` | `box3d-linux-x64` |
| macOS | Use the [source code](#installation-from-the-source-code) | Use the [source code](#installation-from-the-source-code) |

**Windows:** Extract the ZIP file. Open the folder and start `box3d-gui-windows-x64.exe`.
Windows can show a message about an unknown publisher, because the file has no signature.
To continue, select **More info**, then **Run anyway**.

**Linux:** Make the file executable, then start it:

```bash
chmod +x box3d-gui-linux-x64
./box3d-gui-linux-x64
```

The window asks if you want box3d in the application menu. Click **Add** to start it from there, with its icon.

On the first start, box3d makes the folders `data/` and `profiles/` next to the program.

---

## Quick start

![The cover and the game logo have the same file name as the box](docs/images/files.webp)

1. Put your covers in `data/inputs/covers/`.
2. If you have game logos, put them in `data/inputs/marquees/`. Give each logo the file name of its cover.
3. Make the boxes with one of these two methods:
   - **Window:** Start `box3d-gui`. Turn on **3D box**, **Cartridge** or **Disc**. Then click **Start render**.
   - **Command line:** Enter `box3d render --profile mvs`.
4. Find the boxes in `data/output/3dboxes/`, the cartridges in `data/output/cartridges/` and the discs in
   `data/output/discs/`.

The mixes and the pictures of the controls use the same covers and the same game logos:

```mermaid
flowchart LR
    A["Covers<br/>data/inputs/covers"] --> D{{box3d}}
    B["Game logos (optional)<br/>data/inputs/marquees"] --> D
    S["Screenshots (optional)<br/>data/inputs/screenshots"] --> D
    T["Actions of the buttons (optional)<br/>data/inputs/setups.csv"] --> D
    C["Profile<br/>mvs, dvd, snes…"] --> D
    D --> E["3D boxes<br/>data/output/3dboxes"]
    D --> F["Cartridges<br/>data/output/cartridges"]
    D --> G["Discs<br/>data/output/discs"]
    D --> M["Mixes<br/>data/output/mixes"]
    D --> P["Pictures of the controls<br/>data/output/gamepads"]
```

Useful commands:

```bash
box3d check  -p dvd                                        # find covers that give a bad result
box3d render -p dvd --test                                 # make one box and look at it
box3d render -p dvd --shadow --reflection --spine-title    # effects and game title
box3d render -p dvd --skip-existing                        # make only the new boxes
box3d mix --box snes --cartridge snes-cart                 # one picture with all the pieces of a game
box3d gamepad --controller ps4 --system "Super Nintendo"   # one picture with the action of each button
```

The [user manual](docs/user-guide.md) describes each option, and shows the most important ones with pictures.

---

## Mixes

A mix shows a game in one picture. The background is transparent, and each picture is 1440 × 1080 pixels.
Make it in the **Mix** tab, or with `box3d mix`. The [user guide](docs/user-guide.md#mix) tells you how.

![Mixes with a box, a cartridge or a disc, a marquee and a screenshot](docs/images/mix.webp)

---

## Controls

A picture of the controls shows what each button does in a game. Select your controller and write the actions in the
**Gamepad** tab, or in a spreadsheet program. Each picture is 1920 × 1080 pixels. The [user guide](docs/user-guide.md#make-a-picture-of-the-controls) tells you how.
The picture can also show the hotkeys of your emulator, for example SELECT + R1 for "Save state".

![Pictures of the controls with an Xbox 360, a PS4 and two 8BitDo controllers, and an arcade stick](docs/images/gamepad.webp)

---

## Profiles

There are three types of profiles: boxes, cartridges and discs. Each type has its own folder and its own options.
These 16 boxes are included:

![The 16 boxes](docs/images/profiles.webp)

These 13 cartridges are also included. The label shows your picture, the game logo or the cover:

![Cartridges for SNES, Super Famicom, Nintendo 64, NES, Mega Drive, Game Boy, Game Boy Advance, DS, 3DS, Switch, Neo Geo, TurboGrafx-16 and Atomiswave](docs/images/cartridges.webp)

These 4 discs are also included: CD, DVD or Blu-ray, the disc of 80 mm and the UMD. The disc shows your picture, the
game logo or the cover:

![A CD, a DVD, a small disc and a UMD](docs/images/discs.webp)

You can make a profile in the **Designer** tab. No code is necessary.
Refer to the [Designer manual](docs/designer-guide.md).

![The Designer tab, with the drawing and the finished box](docs/images/gui-designer.webp)

---

## Installation from the source code

You need Python 3.11 or newer, and ImageMagick 6.9 or 7.

1. Install ImageMagick:

   | System | Command |
   |---|---|
   | Debian, Ubuntu | `sudo apt install libmagickwand-dev` |
   | macOS | `brew install imagemagick` |
   | Windows | `choco install imagemagick`, or the "dll" installer from [imagemagick.org](https://imagemagick.org/script/download.php) |

   On 64-bit Linux, this step is optional. If ImageMagick is missing, box3d downloads it on the first render.

2. Get the code and install it:

   ```bash
   git clone https://github.com/RtaSistemas/box3d.git
   cd box3d
   pip install -e ".[gui]"
   ```

   The window needs Tk, which is not a pip package. On Linux, install `python3-tk` (Debian, Ubuntu) or
   `python3-tkinter` (Fedora). On Fedora Atomic systems such as Bazzite, use the program from the
   [Releases page](https://github.com/RtaSistemas/box3d/releases): it includes everything.

3. Start the program:

   ```bash
   box3d-gui                      # desktop window
   box3d render --profile mvs     # command line
   ```

If you need only the command line, use `pip install -e .`. The script `./run.sh` starts box3d without `pip install -e`.
But it also needs the Wand package: `pip install Wand`.

---

## Documentation

| Document | Contents |
|---|---|
| [User manual](docs/user-guide.md) | The window, the commands, all options, solutions to problems. With three videos |
| [Designer manual](docs/designer-guide.md) | How to make your own box, cartridge or disc. With a [video](docs/videos/box3d-2-designer.mp4) |
| [Profile guide](docs/profiles.md) | Included profiles, files of a profile, `profile.json` reference |
| [Architecture](ARCHITECTURE.md) | How the code operates, with diagrams |
| [Contributing](CONTRIBUTING.md) | Tests, rules for the code, how to make a release |
| [Decisions](docs/adr_log.md) | Why the program is as it is |
| [Changelog](CHANGELOG.md) | What changed in each version |
| [Engineering notes](docs/dev_diary.md) | Lessons from the development |
| [History](docs/sprint_log.md) | The main steps of the project |
| [Ideas](docs/ideas.md) | Possible functions that do not exist |

---

## Programs that work with box3d

- [EmuPipeline](https://github.com/RtaSistemas/EVS) prepares the library of games.
- [ESTh](https://github.com/RtaSistemas/ESTh) draws the theme for ES-DE.

---

## License

The code has the [MIT license](LICENSE). The Barlow Condensed font has the
[SIL Open Font License](engine/fonts/BarlowCondensed-OFL.txt).

The box drawings show usual box shapes. box3d has no relation to the companies that made the initial boxes.
The covers and logos that you use belong to their owners.
