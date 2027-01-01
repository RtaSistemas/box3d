# User manual

This manual tells you how to make 3D boxes, cartridges, discs, mixes and pictures of the controls with the window and with the command line.
It describes each button and each option.

There are four videos, one for each tab of the window. They show version 3.1.1, with voice and subtitles.

| | |
|---|---|
| [![Video 1: the Control tab](images/video-control.webp)](videos/box3d-1-control.mp4) | [![Video 2: the Designer tab](images/video-designer.webp)](videos/box3d-2-designer.mp4) |
| **1. [Control](videos/box3d-1-control.mp4)**: from the first start to the finished boxes, cartridges and discs ([subtitles](videos/box3d-1-control.srt)) | **2. [Designer](videos/box3d-2-designer.mp4)**: make your own box, cartridge or disc ([subtitles](videos/box3d-2-designer.srt)) |
| [![Video 3: the Mix tab](images/video-mix.webp)](videos/box3d-3-mix.mp4) | [![Video 4: the Gamepad tab](images/video-gamepad.webp)](videos/box3d-4-gamepad.mp4) |
| **3. [Mix](videos/box3d-3-mix.mp4)**: all the pieces of a game in one picture ([subtitles](videos/box3d-3-mix.srt)) | **4. [Gamepad](videos/box3d-4-gamepad.mp4)**: what each button does, in one picture ([subtitles](videos/box3d-4-gamepad.srt)) |

The first, the third and the fourth video also show the commands. To make your own box, refer to the
[Designer manual](designer-guide.md).

**Contents**

1. [Words in this guide](#1-words-in-this-guide)
2. [Prepare your files](#2-prepare-your-files)
3. [Use the window](#3-use-the-window)
4. [Use the command line](#4-use-the-command-line)
5. [Options with pictures](#5-options-with-pictures)
6. [Examine the covers](#6-examine-the-covers)
7. [Table of all options](#7-table-of-all-options)
8. [Find the cause of a problem](#8-find-the-cause-of-a-problem)

---

## 1. Words in this guide

| Word | Meaning |
|---|---|
| Cover | The flat picture of the front of the game box |
| Spine | The narrow side of the box |
| Marquee | The logo of one game. box3d puts it on the spine, the label or the disc |
| Cartridge | The part with the game. It has a label, but no spine |
| Label | The picture on a cartridge |
| Disc art | The real picture that is printed on a disc |
| Screenshot | A picture of the game while it runs |
| Mix | One picture with the box, the cartridge or the disc, the marquee and a screenshot of a game |
| Gamepad | The drawing of a controller, for example `xbox360` |
| Setup | The action of each button in one game, or in all games of a system |
| Hotkey | One button or two buttons that do the same in all games, for example "Save state" |
| Profile | A drawing of a box, a cartridge or a disc, for example `dvd`, `snes-cart` or `cd-disc` |
| Template | The picture of the empty box, cartridge or disc in a profile |
| Render | To make the pictures |

---

## 2. Prepare your files

On the first start, box3d makes these folders next to the program:

```
data/
├── inputs/
│   ├── covers/       your covers
│   ├── marquees/     your game logos (optional)
│   ├── spines/       your pictures of complete spines (optional)
│   ├── labels/       your cartridge labels (optional)
│   ├── discs/        your disc art (optional)
│   ├── screenshots/  your screenshots, for mixes (optional)
│   ├── setups.csv    the actions of the buttons, for the pictures of the controls (optional)
│   └── hotkeys.csv   the buttons that do the same in all games (optional)
└── output/
    ├── 3dboxes/      the finished boxes
    ├── cartridges/   the finished cartridges
    ├── discs/        the finished discs
    ├── mixes/        the finished mixes
    ├── gamepads/     the finished pictures of the controls
    ├── archives/     the ZIP files of the systems that are complete
    └── logs/         reports
```

1. Put the covers in `data/inputs/covers/`. The folder can contain other folders. The output has the same folders.
2. If you have game logos, put them in `data/inputs/marquees/`.
3. Give each logo the file name of its cover. The extension can be different.
   For example, the logo of `iron-lion.webp` can be `iron-lion.png`.
4. Do the same with your spines, your labels, your disc art and your screenshots. Each one has its own folder.

If your covers are in subfolders, use the same subfolders for the logos and the other files.
For example, the logo of `covers/USA/iron-lion.webp` is `marquees/USA/iron-lion.png`.
If box3d does not find it there, it uses `marquees/iron-lion.png`.

You can use one subfolder for each system, for example `covers/snes` and `marquees/snes`. The subfolder can also be a
link (symbolic link) to a folder of your frontend. All covers in one render get the same profile. Thus make one system at a
time: refer to [Use one subfolder](#use-one-subfolder).

![The cover, the marquee and the box have the same name](images/files.webp)

If you used version 3.1.0 or older, your boxes were in `data/output/converted/`. On the first start, box3d gives this
folder the name `3dboxes`. The boxes do not change.

box3d reads WebP, PNG, JPG, BMP and TIFF files. It examines the contents of a file, not only its name.

You can also use different folders. Select them in the window, or use `--input`, `--marquees-dir` and `--output`.
The output folder must be outside the folder with the covers. Thus box3d cannot replace a cover.

Do not use the folder of your marquees, spines, labels, discs or screenshots, or a folder in it, as the output folder.
The new pictures have the same names as your files, and replace them. The window asks before it does this:
**Replace the files** continues, and **Cancel** goes back. The command line refuses the folder.

![The window asks before it replaces your marquees](images/gui-replace.webp)

---

## 3. Use the window

Start `box3d-gui`. The window has four tabs:

- **Control** makes the boxes, the cartridges and the discs.
- **Designer** changes and makes profiles. Refer to the [Designer manual](designer-guide.md).
- **Mix** makes one picture with all the pieces of a game. Refer to [Make a mix](#make-a-mix).
- **Gamepad** makes one picture with the controls of a game. Refer to
  [Make a picture of the controls](#make-a-picture-of-the-controls).

![The Control tab with six numbered areas](images/gui-control.webp)

| Area | Function |
|---|---|
| 1. Make | The profile of the box, of the cartridge and of the disc. The switches select what to make |
| 2. Paths | The folders for covers, output, marquees, spines, labels and disc art, and the optional names list |
| 3. Covers | **Subfolder**, to use only one system, and the list of covers, with search and filters |
| 4. Preview | The finished box, cartridge or disc of the selected cover, and **Render this cover** |
| 5. Progress | **Start render**, the progress, the messages, **Save log…** and **Open output** |
| 6. Options | All options of the box, of the cartridge or of the disc |

At the top of the window, **A-** and **A+** change the size of the text, from 80 % to 150 %. The text beside them
shows the status, for example **Ready** or **Done, with errors**.
box3d keeps your folders and your options for the next start.

### The application menu on Linux

A Linux program is one file, and it cannot contain an icon. Thus the file manager shows a general icon for it.
On the first start, the window asks if you want box3d in the application menu:

- **Add** writes the file `~/.local/share/applications/box3d.desktop` and its icon. The menu and the taskbar then show
  the icon of box3d.
- **No** writes nothing. box3d does not ask again.

If you move the program, start it one time from its new folder. box3d then corrects the menu.
To remove box3d from the menu, delete the file `box3d.desktop`. box3d does not make it again.
To get the question again, close box3d and change `"menu_entry": false` to `"menu_entry": null` in
`data/gui_config.json`.

### Boxes, cartridges and discs

Boxes, cartridges and discs are separate. Each type has its own profile, options and output folder.

- To make a type, turn on its switch. You can turn on one, two or three types.
- To see a type, click its line. The preview, the options and the output folder change to this type.

![The Control tab with the options of the cartridge](images/gui-cartridge.webp)

A cartridge has no spine. Thus its options show the label, and not the spine.

![The Control tab with the options of the disc](images/gui-disc.webp)

A disc has the options of its art and the color of its clear ring.

### Make the pictures

1. In **Make**, turn on **3D box**, **Cartridge** or **Disc**. You can turn on more than one. Click **Change** to select a different profile.
2. In **Paths**, make sure that the folders are correct. To select a folder, click **…**.
   When you copy covers to the folder, go back to the window. The list then shows them.
3. Click a cover in the list. The preview shows the finished picture.
4. Change the options. The preview changes immediately.
5. Click **Start render**. box3d makes the boxes first, then the cartridges, then the discs.
6. When the render is complete, click **Open output**.

To make only one picture again, click its cover and then **Render this cover**, below the preview. box3d makes it for each
type that is on in **Make**, also when **Skip existing** is on.

If a cover has a problem, box3d continues with the other covers. The log shows the cause.
Correct the file, then click **Retry failed**. box3d then renders only these covers.

![One cover failed: the log shows the cause and the button Retry failed](images/gui-done.webp)

To stop a render, click **Cancel**. The pictures that are complete stay in the output folder.

### Paths

Type a path, or click **…** to select it. The button with the folder opens it in the file manager. For a file, it opens the
folder that contains the file.

| Path | Contents |
|---|---|
| **Covers** | Your flat covers |
| **Output** | The finished pictures. Each type has its own folder. It must be outside the covers folder |
| **Marquees** | The logos of the games |
| **Spines**, **Labels** or **Disc art** | Your real pictures for this type. It is active only with **My picture** |
| **Names list** | A `gamelist.xml` or MAME DAT file with the full names of the games, for the titles |

### Make your images smaller

![The question before box3d changes the images, with the frame of the crop](images/gui-prepare.webp)

Covers, logos and spines from the internet are often PNG files, which are large. **Prepare images…**, in **Paths**, converts
them to WebP. In our measurements, the files were 85 % smaller or more. It can also cut the same part off all images, for
example the border of a scan.

1. If you have subfolders, select one in **Subfolder**. box3d then changes only the images in it.
2. Click **Prepare images…** and select **Covers**, **Marquees** or **Spines**.
3. To cut off a border, turn on **Crop all the images**. Drag the sides or the corners of the frame on the image. The
   dark part goes away.
4. Click **‹** and **›** to see the same frame on the other images. Those with an unusual shape are first, because the
   crop is probably wrong for them. If it is, cancel and move these images to a different subfolder.
5. Click **Prepare**.

**You cannot undo it.** The new files replace the old ones. If you want to keep the initial files, copy them first.

- WebP removes a little detail. The difference in a finished box is approximately 1 %. With ImageMagick 7, the quality of
  the files is 95. ImageMagick 6 makes smaller files, with a quality of 75. The log shows which version you have.
- The crop is in percent, so it removes the same part from small and large images.
- If you do not crop, a file that is smaller than its WebP stays as it is.
- box3d writes the new file and reads it again before it deletes the old one. If there is a problem, the old file stays,
  and the log shows the cause.
- Two files with the same name, for example `Contra.png` and `Contra.webp`, stay as they are.
- Files behind a link, for example in the folder of your frontend, stay as they are.
- If you click **Cancel** during the work, the images that are ready stay ready. The others do not change.

### Use one subfolder

If the covers folder has subfolders, for example one for each system, **Subfolder** selects one of them.

1. Select the subfolder, for example **snes**. The list, the preview, **Check covers** and **Start render** then use only
   the covers in it. The **Mix** and the **Gamepad** tab have the same selection.
2. Select the profile of this system. box3d does not change the profile when you select a different subfolder.
3. Click **Start render**. The pictures go to the subfolder with the same name, for example `data/output/3dboxes/snes/`.

**All covers** uses all subfolders, and also the covers that are not in a subfolder. The list shows only the first level: a
subfolder also includes the folders in it.

#### Archive a system that is complete

![The question before an archive, with the number of files](images/gui-archive.webp)

**Archive…** puts all files of the selected subfolder in one ZIP file. Then it deletes these files.

1. Select the subfolder and click **Archive…**. The window shows the number of files and their size.
2. Read the question. Your covers, marquees and other files in `inputs` are deleted too. Only the ZIP file has them then.
3. Click **Archive and delete**.

The ZIP file is `data/output/archives/snes.zip`. If this file exists, the new one has the date in its name.

- box3d compares the ZIP file with your files before it deletes them. If there is a problem, or if you click **Cancel**, it
  deletes nothing.
- It uses the folders in **Paths**, and the ones of the **Mix** and the **Gamepad** tab.
- The files that are not in the subfolder stay. If a game uses a logo from the main folder `marquees/`, this logo is not in
  the ZIP file.
- `setups.csv` and `hotkeys.csv` stay. They are for all systems.
- A subfolder can be a link to a folder of your frontend. box3d copies these files to the ZIP file, but does not delete them.
  The question shows these folders.
- If you selected a folder outside `data/` in **Paths**, box3d deletes the files of the subfolder there too, also when a
  different program uses them. The question shows these folders.

To get the files back, extract the ZIP file in the folder `data/`. It has the same folders: `inputs/covers/snes/`,
`output/3dboxes/snes/` and the others.

### Covers

The list shows all covers of the folder and its subfolders, or only those of the selected subfolder. A new cover appears when you go back to the window.

| Item | Function |
|---|---|
| **Search…** | Shows only the covers with this text in the name |
| **All** | Shows all covers |
| **No marquee** | Shows the games without a logo |
| **Small** | Shows the small covers, after a check |
| **Failed** | Shows the covers that failed in the last render |
| **Check covers** | Examines all covers. Refer to [Examine the covers](#6-examine-the-covers) |
| **Copy small to…** | Examines the covers, and copies the small ones to a folder |

A filter shows only when the list has such covers.
The text on the right of each cover shows if it has a **marquee**, its problem, or its result.

### Profiles

Click **Change** to see the pictures of the profiles. The size below each picture is the size of the output.

![The pictures of the boxes](images/gui-profiles.webp)

| Button | Function |
|---|---|
| A picture | Selects this profile |
| **↻ Reload** | Reads the profiles folder again, after you copied a profile to it |
| **Edit in Designer** | Opens the current profile in the **Designer** tab |
| **Close** | Goes back. The Escape key does the same |

### Preview

The preview is the real result for the selected cover. It changes immediately when you change an option.

- **Background** has three colors: gray, white and black. It is only for the preview. The background of the output is
  always transparent.
- **Render this cover** makes only the picture of the selected cover. The **Mix** and the **Gamepad** tab have it too.
- **Enlarge** shows the picture in a large window. A click on the preview does the same. To close it, click the picture
  or press the Escape key.

### Select what the spine, the label or the disc shows

At the top of the options is one selection. It tells you exactly what the picture shows:

| Selection | Spine of a box | Label or disc |
|---|---|---|
| **My picture** | Your picture from the folder **Spines** | Your picture from the folder **Labels** or **Disc art** |
| **Cover + logo** | The blurred cover, with the logos or the title | The same |
| **Empty** or **Cover** | Nothing: only the empty box | The cover, cut to the shape of the label or disc |

![The options of a box: My picture, Cover + logo, and a profile with a plain spine. Then the options of a cartridge with Cover](images/gui-choices.webp)

![A box with My picture: the spine is your picture, and the options below are gray](images/gui-spine-picture.webp)

- Options that your selection does not use are gray, and the text beside the title tells you why.
- With **My picture**, the window shows how many games have a picture. The other games get **Cover + logo**, with the
  values that you set there.
- Some profiles have a plain spine, for example `snes`. Such a spine does not use the options of the background.

A cartridge with **Cover**, and a disc with **My picture**:

![A Switch cartridge that shows the cover](images/gui-cartridge-cover.webp)

![A disc with its real art](images/gui-disc-art.webp)

### Set the background

**Background** changes the blurred cover behind the logo.

| Option | Function | Values |
|---|---|---|
| **Blur** | How much the cover is blurred | 0 (sharp) to 100. The initial value is 20 |
| **Darken** | Dark layer on the cover, so that the logo is easy to see | 0 (none) to 255 (black). **auto**: the value of the profile |
| **Source** | The part of the cover. Only for boxes | **left**, **right** or **center**. **auto**: the value of the profile |

Drag a slider, or type a number in its field.
The [pictures in section 5](#spine-background) show the effect of each value.

### Set the logos

A spine, a label and a disc have space for three logos. The **Logos** section has one line for each logo:

| Line | Logo | Where box3d keeps it |
|---|---|---|
| Top | The same logo for all games | In the profile |
| Game | The marquee of each game | In the marquees folder |
| Bottom | The same logo for all games | In the profile |

Click **Choose…** to put a logo in the profile. Click **Remove** to delete it. Use the switch to hide a logo
without a deletion.

**Games without a marquee show** has three selections: **Title**, **Fallback logo** and **Nothing**. The fallback logo
is one logo for all these games, for example the logo of the console. box3d keeps it in the profile.

![A game without a marquee: the spine shows its title](images/gui-title.webp)

### Set the effects and the color

| Option | Function |
|---|---|
| **Shadow** | A soft shadow under the box. The picture becomes larger |
| **Reflection** | A reflection below the box. The picture becomes larger |
| **Opacity %** | Strength of the template: its light, edges and shadows. 100 is usually the best |
| **Color of the plastic** | Color of a plastic case or a cartridge. Click the color to select one, or type its number |
| **Color of the ring** | Color of the clear ring of a disc |
| **RGB tint** | For cardboard boxes. It makes the red, the green and the blue of the box stronger or weaker |

- **auto** beside the color goes back to the color of the profile. **Reset** sets the RGB tint to 1.
- The star beside the color adds it to your favorites, which show below as small squares. Click a square to use its color.
  Click the star again to remove the color. The box, the cartridge and the disc have the same favorites.
- A profile has the color of the plastic or the RGB tint, but not the two.
- No color option changes the cover.

![A DVD case with blue plastic](images/gui-plastic.webp)

### Set the output

| Option | Function |
|---|---|
| **Format** | **webp** makes small files. **png** makes large files, for programs that cannot read WebP |
| **Size** | Width and height of the pictures: 100, 75, 50 or 25 %. Refer to [Make smaller files](#make-smaller-files) |
| **Workers** | Covers that box3d renders at the same time. **auto** uses all cores of the processor |
| **Fit** | For covers with a different shape. **stretch** fills the front, **fit** shows the full cover with bars, **crop** cuts the edges. **auto**: the value of the profile |
| **Filter** | Method for the perspective. **robidoux** is the most faithful, and **catrom** is the sharpest |
| **Skip existing** | Keeps the finished pictures. If a cover, a marquee, a spine, a label, a disc or a screenshot is newer than the picture, box3d makes this picture again |
| **Dry run** | Shows the list of covers, but makes no pictures |

After you change the size, an option or a profile, turn off **Skip existing**. If not, the old pictures stay.
box3d looks at the date of each file. Some programs keep an old date when they copy or extract a file: then box3d does not
see that the file is new. If you remove a file, box3d also keeps the old picture.

**Format**, **Size**, **Workers**, **Filter**, **Skip existing** and **Dry run** are the same for the three types.

#### Make smaller files

A PNG file keeps each pixel, so it is much larger than a WebP file. If your program can read WebP, use **webp**.
If not, use a smaller **Size**. These are the files of one DVD case:

| Size | Pixels | PNG | Part of the full file |
|---|---|---|---|
| 100 % | 1109 × 2000 | 2.4 MB | 100 % |
| 75 % | 832 × 1500 | 1.6 MB | approximately 70 % |
| 50 % | 554 × 1000 | 0.8 MB | approximately 35 % |
| 25 % | 277 × 500 | 0.25 MB | approximately 10 % |

- For most screens, 50 % is sufficient.
- box3d draws the box in its full size and then makes it smaller. Thus the picture stays sharp.
- The preview shows the picture in the selected size. A 25 % picture can be smaller than the preview area.

### Progress and messages

| Item | Function |
|---|---|
| Text | Before a render: what box3d will make. During it: the progress and the time that is left |
| **Start render** | Starts the render. The button then changes to **Cancel** |
| **Retry failed** | Renders only the covers that failed. It shows only after an error |
| **Save log…** | Writes the messages to a text file. The next render removes them from the window |
| **Open output** | Opens the folder with the finished pictures |

### Make a mix

The **Mix** tab makes one picture for each game: its box, its cartridge or disc, its marquee and a screenshot.

![The Mix tab with a box, a cartridge, a marquee and a screenshot](images/gui-mix.webp)

1. In the **Control** tab, select the folders for the covers and the marquees. The Mix tab uses the same folders.
2. In the **Mix** tab, select the folder with the screenshots. Give each screenshot the file name of its cover.
3. In **Pieces**, turn on the pieces that you want. Select **Cartridge** or **Disc**.
   To select a different profile, click **Change**. The Control tab then uses the same profile.
4. Click a cover in the list to see its mix. The list shows the covers without a screenshot.
5. Click **Start render**. The mixes go to `data/output/mixes/`.

The box, the cartridge and the disc use their options of the Control tab, for example the color of the plastic
and the logos. **Shadow** and **Reflection** of the Control tab do not apply: a mix has its own shadow.

If a game has no screenshot, its pieces go to the center and become larger.

| Item | Function |
|---|---|
| **Screenshots** | The folder with the screenshots |
| **Output** | The folder for the mixes |
| **All**, **No screenshot**, **No marquee**, **Failed** | Filters of the list |
| **3D box** | The box of the mix |
| **Cartridge** / **Disc** | The second piece. You can select one of the two |
| **Marquee**, **Screenshot** | The logo of the game, and the picture behind the pieces |
| **Change** | Selects a different profile |
| **Shadow** | A soft shadow behind the pieces |
| **Frame on screen** | A light frame around the screenshot. It is gray without a screenshot |
| **Format**, **Size**, **Workers**, **Skip existing**, **Dry run** | The same as in the **Control** tab, but only for the mixes |

![A mix without a screenshot](images/gui-mix-pieces.webp)

### Make a picture of the controls

The **Gamepad** tab makes one picture for each game. It shows a controller and the action of each button.

![The Gamepad tab with the setup of one game](images/gui-gamepad.webp)

1. In the **Control** tab, select the folders for the covers and the marquees. The Gamepad tab uses the same folders.
2. In the **Gamepad** tab, select a controller.
3. In **Pieces**, select what the bottom of the picture shows: **Nothing**, **Cartridge**, **Disc** or **3D box**.
4. In **Setup**, write the name of the system, for example `Super Nintendo`.
5. Select **All games**. Write the action of each button. This setup is for all games of the system.
6. If a game is different, click its cover and select **This game**. The fields show the setup of the system.
   Change them. The game now has its own setup, and the setup of the system does not change.
7. If your emulator has hotkeys, write them in **Hotkeys**. An example is **SELECT** + **R1**, `Save state`.
8. Click **Start render**. The pictures go to `data/output/gamepads/`.

box3d saves the texts in the file while you write. To keep more than one file, for example one for each system,
use the two buttons beside **Setups**:

- The folder opens a different file.
- The diskette writes all setups and the hotkeys to a new file. box3d then uses the new file. The old file does not
  change. If the new folder has a different `hotkeys.csv`, that file stays, and box3d uses it.

A button without a text is not used: it stays gray in the picture.
To remove the setup of a game, make all its fields empty. The game then uses the setup of the system.

You can change the controller at any time. The texts belong to the position of a button and not to its name. Thus the
action of the bottom button is **A** on the Xbox 360, **✕** on the PS4 and **B** on the 8BitDo.

| Item | Function |
|---|---|
| **Setups** | The file with the texts. To start an empty file, type a new name. You can also open it in a spreadsheet program. Refer to [The setups file](#the-setups-file) |
| The folder / the diskette beside **Setups** | Opens a different file / saves all setups in a new one |
| **Output** | The folder for the pictures |
| **All**, **Own setup**, **System setup**, **Failed** | Filters of the list. **own setup** beside a cover shows that the game has its own texts |
| **Controller** | The drawing |
| **Marquee** | The logo of the game at the top. A game without a marquee shows its title |
| **Nothing** / **Cartridge** / **Disc** / **3D box** | The piece at the bottom. It uses its options of the **Control** tab |
| **Change** | Selects a different profile |
| **System** | The name of the system. The list shows the systems in the file. The picture shows the name in its corner |
| **All games** / **This game** | The setup that you see and change |
| **Hotkeys** | A maximum of four. Select one button or two buttons, and write what they do. They are the same for all games and all systems |
| **Show in the picture** | Shows the hotkeys at the lower right |
| **Format**, **Size**, **Workers**, **Skip existing**, **Dry run** | The same as in the **Control** tab, but only for these pictures |

All texts are in one file. After a change in a setup or in a hotkey, **Skip existing** makes all pictures again.
If you changed only one game, click its cover and then **Render this cover**.

---

## 4. Use the command line

```bash
box3d render --profile <name>      # make the boxes, the cartridges or the discs
box3d mix --box <name>             # make one picture with all the pieces of a game
box3d gamepad --controller <name>  # make one picture with the controls of a game
box3d check --profile <name>       # examine the covers
box3d profiles list                # show the profiles
box3d profiles validate            # find the profiles that have a problem
```

`--help` shows the options of a command. For example: `box3d render --help`.

Recommended procedure for a new collection:

```mermaid
flowchart TD
    A["box3d check -p dvd"] --> B{Problems?}
    B -- Yes --> C["Replace or enlarge the covers"] --> A
    B -- No --> D["box3d render -p dvd --test"]
    D --> E{Good result?}
    E -- No --> F["Change the options"] --> D
    E -- Yes --> G["box3d render -p dvd"]
    G --> H["Later: add --skip-existing<br/>to make only the new boxes"]
```

- `--test` renders one cover to `box3d-test.webp` in the output folder, then stops.
  `--test zelda` uses the cover with "zelda" in its name.
- `--dry-run` shows the list of covers, but makes no boxes.
- `--skip-existing` keeps each picture that is in the output folder. If a file in the picture is newer, box3d makes the
  picture again. For example: the cover, the marquee, the spine or the screenshot. If you change an option or a profile, do not use it.
- `--workers 8` renders 8 covers at the same time. `--workers auto` uses one worker for each CPU core.
- The exit code is 0 if all operations were successful. It is 1 if there was a problem.

box3d stops the batch when there are too many errors. This occurs after more than 10 consecutive errors.
It also occurs when more than 20 % of the covers have an error. The second limit is never less than 3 errors.

---

## 5. Options with pictures

The names in the pictures are command line options. The window has the same options in area 6.

### Spine background

By default, the spine shows a part of the cover. box3d applies a blur and a dark layer to it.

**`--blur-radius`** (0 to 100) sets the blur.

![Blur 0, 8, 20 and 60](images/blur.webp)

**`--darken`** (0 to 255) sets the dark layer. Each profile has its own default value.

![Darken 0, 60, 180 and 230](images/darken.webp)

**`--spine-source`** selects the part of the cover.

![The left, center and right parts of the cover](images/source.webp)

Some profiles have a spine with a plain color, for example `snes`, `switch` and `wii`.
These three options do not change such a spine.

### Cover fit

**`--cover-fit`** is important when the cover does not have the shape of the box.

![A wide cover with stretch, fit and crop](images/fit.webp)

### Logos on the spine

![The effect of the six logo options](images/logos.webp)

- `--top-logo` and `--bottom-logo` use a different file for this render. The profile does not change.
- `--no-rotate` keeps the logos upright.
- `--missing-logo` selects what a game without a marquee shows: `title`, `fallback` or `nothing`.
  Without this option, box3d uses the fallback logo of the profile. A cartridge without a fallback logo gets the title.
- `--no-spine` shows the box without the spine artwork. The template keeps its own edges and colors.

### Your own spines

If you have pictures of complete spines, put them in `data/inputs/spines/`, with the file names of the covers.
box3d then uses your picture in place of the blurred cover, the logos and the title.
In the window, select **My picture**.

![A picture of a spine, and the box without it and with it](images/spines.webp)

- A game without a picture gets the usual spine, with its marquee or its title.
- The picture fills the full spine. A small difference in the proportions is not visible.
- The picture can be upright or on its side. box3d turns a picture on its side: the left end goes to the top.
- `--art logo` does not use your pictures. `--no-spine` shows no artwork. `--blur-radius` and `--darken` do not change it.
- `--spines-dir` uses a different folder for the spines.
- If you add spines to finished boxes, `--skip-existing` makes only these boxes again.

### Game title

**`--spine-title`** writes the title for each game that has no marquee. It is the same as `--missing-logo title`.

![A short title, a long title, a dark spine and a light spine](images/title.webp)

The text comes from the file name. box3d removes the parts in brackets:
`Iron Lion, The (USA) [!].webp` becomes "The Iron Lion".
It also removes the number that LaunchBox adds: `Iron Lion-01.png` becomes "Iron Lion".

If your files have short names, for example `ironlion.webp`, use a names list:

```bash
box3d render -p mvs --title-names gamelist.xml
```

The list can be an EmulationStation `gamelist.xml` file. It can also be a MAME or FinalBurn Neo DAT file in XML format.

The default font does not have all characters, for example Japanese characters.
To use a different font, add `--title-font my-font.ttf`.

### Cartridges

A cartridge has a label, but no spine. `box3d profiles list` shows the profiles of the cartridges.
To make the boxes and the cartridges, enter two commands:

```bash
box3d render -p snes         # boxes, in data/output/3dboxes
box3d render -p snes-cart    # cartridges, in data/output/cartridges
```

The two pictures of a game have the same file name. Thus, if you use `--output`, select two different folders.

![Cartridges with different labels](images/cartridges.webp)

**`--art`** selects what the label shows:

| Value | Label |
|---|---|
| `picture` (default) | Your label from `data/inputs/labels/`, with the file name of the cover. A game without a label gets `logo` |
| `logo` | The marquee on the blurred cover. A game without a marquee gets its title |
| `cover` | The cover, cut to the shape of the label. This is good for `switch-cart`, `n64-cart` and `gb-cart` |

- `--blur-radius` and `--darken` change the blurred cover.
- `--plastic-color c02020` changes the color of the plastic. Refer to [Color of the plastic](#color-of-the-plastic).
- `--labels-dir` uses a different folder for the labels.
- `--top-logo` and `--bottom-logo` put a logo on the label, for example the logo of the console.
  To keep it for all renders, put it in the profile. box3d does not draw it on your label.
- box3d refuses the options of the spine: `--spine-source`, `--no-spine` and `--no-rotate`.

### Discs

A disc is a round picture with a hole. `box3d profiles list` shows the profiles of the discs:

```bash
box3d render -p cd-disc      # discs, in data/output/discs
```

![Discs with different art](images/discs.webp)

**`--art`** selects what the disc shows:

| Value | Disc |
|---|---|
| `picture` (default) | The real art from `data/inputs/discs/`, with the file name of the cover. A game without art gets `logo` |
| `logo` | The marquee on the blurred cover. A game without a marquee shows the cover |
| `cover` | The cover. Its center is not visible, because the hole is there |

A square picture is the best for the real art. box3d cuts the hole.

- To write the title when there is no marquee, add `--spine-title`.
- `--blur-radius` and `--darken` change the blurred cover.
- `--plastic-color 2a2f8f` changes the color of the clear ring.
- `--discs-dir` uses a different folder for the art.
- `--top-logo` and `--bottom-logo` put a logo on the disc. box3d does not draw it on the real art.
- box3d refuses the options of the spine, and `--labels-dir`.

### Mix

A mix is one picture for each game. The screenshot is behind. The box, the cartridge or the disc, and the marquee
are in front of it:

```bash
box3d mix --box snes --cartridge snes-cart     # mixes, in data/output/mixes
box3d mix --box cd --disc cd-disc
```

![Four mixes: with a cartridge, with a disc, without a screenshot and without a marquee](images/mix.webp)

- Each mix is 1440 × 1080 pixels with a **Size** of 100 %, and its background is transparent.
- The box and its cartridge or disc have their real proportion. Only the very small cards, for example of the Switch and
  the DS, are larger than that, because you must see the label.
- Your own profiles need `real_height` for this. Without it, each piece fills its area.
- Put the screenshots in `data/inputs/screenshots/`. Give each one the file name of its cover.
- Only the cover is necessary. If a game has no screenshot, its pieces become larger and go to the center.
  If a game has no marquee, its place stays empty.
- Give the profile of the box, of the cartridge or of the disc. You can also give a box with one of the other two.
- `--box-color`, `--cartridge-color` and `--disc-color` change the color of the plastic.
  `--box-rgb` changes the color of a box without plastic.
- `--no-marquee` and `--no-screenshot` leave a piece out. `--no-shadow` and `--no-frame` remove the effects.
- The shadow and the frame are parts of the mix. Thus `--shadow` and `--reflection` are only for `box3d render`.

### Gamepad

This command makes one picture for each game, with the action of each button:

```bash
box3d gamepad --controller xbox360 --system "Super Nintendo" --cartridge snes-cart
box3d gamepad --controller ps4 --system "Super Nintendo" --box snes
box3d gamepad --controller 8bitdo-pro3 --system "Super Nintendo"
box3d gamepad --controller arcade-stick --system "Neo Geo" --box mvs
```

![Six pictures: Xbox 360, PS4, 8BitDo Pro 3, 8BitDo M30, an arcade stick, and a game that uses only some buttons](images/gamepad.webp)

- Each picture is 1920 × 1080 pixels with a **Size** of 100 %, and its background is dark.
- `--cartridge`, `--disc` and `--box` put one piece at the bottom. You can use only one of the three.
- Without a marquee, the picture shows the title of the game. `--no-marquee` leaves the two out.
- A long text becomes smaller. Short texts are easier to read.
- The font has the letters of the European languages. For other letters, use `--title-font`.
- The hotkeys are in all pictures. `--no-hotkeys` leaves them out.
- The 8BitDo M30 has six buttons at the front. Z uses the text of `l1`, C the text of `r1`, L the text of `l2` and R the text of `r2`.
- The arcade stick has a lever and four direction buttons. Write a text only for the one that you use. The other stays gray.
- To add a different controller, refer to the [profile guide](profiles.md#7-add-a-gamepad).

### The setups file

The actions of the buttons are in `data/inputs/setups.csv`. The window writes this file, but you can also use a
spreadsheet program, for example LibreOffice Calc or Excel. The file has one line for each setup:

| system | game | dpad | button_bottom | button_right | start |
|---|---|---|---|---|---|
| Super Nintendo | | Move | Jump | Run | Pause |
| Super Nintendo | Iron Lion (World) | Move | Jump | Special power | Pause |

- `game` is the file name of the cover, without the extension. A line with an empty `game` is for all other games
  of the system.
- box3d uses the full line of a game. It does not fill the empty cells with the texts of the system.
- An empty cell shows that the game does not use the button.
- One file can contain many systems. `--system`, or the field **System**, selects the lines.
- The separator can be a comma, a semicolon or a tab. box3d keeps it, and it keeps your own columns.
- Save the file as CSV, and close it in the other program before you change texts in the window.

These are the names of the columns:

| Column | Button |
|---|---|
| `dpad` | D-pad. On the arcade stick: the four direction buttons |
| `left_stick`, `right_stick` | Movement of the sticks. On the arcade stick, `left_stick` is the lever |
| `l3`, `r3` | Press on the sticks |
| `button_bottom`, `button_right`, `button_left`, `button_top` | The four round buttons, by their position |
| `l1`, `r1`, `l2`, `r2` | Upper buttons: LB, RB, LT and RT on the Xbox 360 |
| `l4`, `r4` | Two more upper buttons, only on the 8BitDo |
| `select`, `start` | The small buttons in the center: BACK and START, or SHARE and OPTIONS |

#### Setups for arcade games

You do not have to write the setups of these systems. Two finished files are in the folder `docs/setups/`:

| File | Use it if |
|---|---|
| [`setups-arcade.csv`](setups/setups-arcade.csv) | The type of the controller in FBNeo is **Classic**, the initial value |
| [`setups-arcade-modern.csv`](setups/setups-arcade-modern.csv) | The type of the controller in FBNeo is **Modern** |

- The systems are `Neo Geo`, `CPS1`, `CPS2`, `CPS3`, `Atomiswave`, `Naomi` and `Naomi 2`. Use these names in the field **System**.
- The buttons are for RetroArch, with its initial settings: the core FBNeo for Neo Geo and CPS, and the core Flycast for the others.
- The names of the games are the short names of these cores, for example `mslug`. Your covers must have the same names.
- If the action of a button is not known, the text is only a number or a letter, for example "Button 1".
- The texts come from the source code of the cores and from lists of games. They were not tested in each game. If a text is
  not correct, change it in the window.

To use a file, download it and open it with the folder beside **Setups**, or give it to `--setups`. If you already have your own
setups, copy the lines that you need to your file.

### The hotkeys file

The hotkeys are in `hotkeys.csv`, in the same folder as the setups file. The window writes this file. It has no system
and no game, because the hotkeys of an emulator are the same in all games:

| buttons | action |
|---|---|
| select+r1 | Save state |
| select+l1 | Load state |
| select+start | Exit game |

- `buttons` has one button, or two buttons with `+` between them. Use the names of the columns of the setups file, but
  not `dpad`, `left_stick` and `right_stick`.
- The picture has space for four hotkeys. Without the file, or with an empty one, there is no panel.
- The picture shows the names of the buttons on the selected controller. It does not show a hotkey with a button that
  the controller does not have.

### Shadow and reflection

**`--shadow`** and **`--reflection`** make the picture larger. All boxes of one profile keep the same size.

![No effect, shadow, reflection and the two effects](images/ground.webp)

### Color of the plastic

**`--plastic-color`** gives a plastic case or a cartridge a different color. The cover and the reflections do not change.

![Cases and cartridges in different colors](images/plastic.webp)

- It is for the cases `mvs`, `neogeo`, `megadrive`, `arcade`, `dvd`, `bluray`, `switch`, `wii`, `wii-red`, `ds` and `3ds`, for all cartridges, and for the clear ring of a disc.
- In the window, click the color below **Color of the plastic**. To go back to the color of the profile, click **auto**.
  The star saves the color as a favorite.
- The color of a plain spine does not change. It is the color of the paper.

### Color and light of the other boxes

**`--rgb`** multiplies the red, green and blue values of the template. It does not change the cover.
It is for the profiles without plastic: `snes`, `superfamicom`, `gba`, `cd` and `saturn`.
**`--template-opacity`** decreases the light and the edges of the template.

![Three RGB values and a weak template](images/rgb.webp)

### Sharpness

**`--warp-kernel`** selects the filter for the perspective. The default filter is the nearest to the initial artwork.

![The two filters, enlarged](images/kernel.webp)

---

## 6. Examine the covers

`box3d check` finds covers that can give a bad result. It changes nothing.

![Examples of the problems](images/check.webp)

| Message | Meaning | Solution |
|---|---|---|
| small | The cover has too few pixels for this box | Get a larger picture, or enlarge it |
| wrong shape | The proportions are not those of the box | Use `--cover-fit crop`, or a different profile |
| blurry | The picture has no sharp edges | Get a better picture |
| blank | The picture has only one color | Replace the file |
| unreadable | The file is damaged, or it is not a picture | Replace the file |
| look alike | Two or more covers are almost the same | Make sure that the names are correct |
| same output file | Two covers differ only in the extension | Remove one of them |

In the window, click **Check covers**. The list then shows the problem of each cover.
The label of a cartridge usually shows the cover only as a blurred background. Thus the messages *small*, *wrong shape*
and *blurry* are not for a cartridge. If you select **Cover** in the window, *small* and *blurry* are important again.

<img src="images/gui-check.webp" alt="The list of covers after a check" width="316">

To enlarge small covers, use a different program:

1. Enter `box3d check -p dvd --copy-small small-covers`, or click **Copy small to…** in the window.
2. Enlarge the files in the folder `small-covers` with your program.
3. Copy the files back to the covers folder.
4. Do the check again.

---

## 7. Table of all options

Put these options **before** the command:

| Option | Function | Default |
|---|---|---|
| `--profiles-dir <dir>` | Folder with the profiles | `profiles/` next to the program |
| `-v`, `--verbose` | Show more messages | Off |
| `--log-file <file>` | Also write the messages to a file. `""` = `data/output/logs/box3d.log` | Off |

Example: `box3d --verbose render -p mvs`.

### `box3d render`

| Option | Function | Default |
|---|---|---|
| `-p`, `--profile <name>` | Box, cartridge or disc (necessary) | |
| `-i`, `--input <dir>` | Folder with the covers | `data/inputs/covers` |
| `--subfolder <name>` | Use only the covers in this subfolder of the covers folder, for example `snes` | All covers |
| `-o`, `--output <dir>` | Folder for the pictures | `data/output/3dboxes`, or `data/output/cartridges` for a cartridge, or `data/output/discs` for a disc |
| `--marquees-dir <dir>` | Folder with the game logos | `data/inputs/marquees` |
| `--spines-dir <dir>` | Folder with pictures of complete spines, for boxes only | `data/inputs/spines` |
| `--labels-dir <dir>` | Folder with real labels, for cartridges only | `data/inputs/labels` |
| `--discs-dir <dir>` | Folder with the real art, for discs only | `data/inputs/discs` |
| `-f`, `--output-format <fmt>` | `webp` or `png` | `webp` |
| `--size <percent>` | Width and height of the pictures: `100`, `75`, `50` or `25` percent | 100 |
| `-c`, `--cover-fit <mode>` | `stretch`, `fit` or `crop` | Set by the profile |
| `-b`, `--blur-radius <n>` | Blur of the spine background, 0 to 100 | 20 |
| `-d`, `--darken <n>` | Dark layer on the spine background, 0 to 255 | Set by the profile, usually 180 |
| `--spine-source <side>` | `left`, `center` or `right` part of the cover | Set by the profile |
| `--no-spine` | No spine artwork | Off |
| `--top-logo <file>` | Different top logo | Logo of the profile |
| `--bottom-logo <file>` | Different bottom logo | Logo of the profile |
| `-r`, `--no-rotate` | Do not rotate the logos | Off |
| `-l`, `--no-logos` | No logos | Off |
| `--no-game-logo` | No game logo and no title | Off |
| `--no-fixed-logos` | No top and bottom logos | Off |
| `--art <mode>` | `picture`: your picture, or `logo` for a game without one. `logo`: the blurred cover with the logo. `cover`: the cover, for cartridges and discs only | `picture` |
| `--missing-logo <mode>` | What a game without a marquee shows: `title`, `fallback` or `nothing` | The fallback logo of the profile. The title on a cartridge without one |
| `--spine-title` | The same as `--missing-logo title` | Off |
| `--title-names <file>` | `gamelist.xml` or MAME DAT file. Also sets `--missing-logo title` | File names |
| `--title-font <file>` | TTF or OTF font. Also sets `--missing-logo title` | Barlow Condensed Bold |
| `--shadow` | Soft shadow on the ground | Off |
| `--reflection` | Reflection below the box | Off |
| `-R`, `--rgb <R,G,B>` | Color of a template without plastic. 0 to 5 for each value | `1,1,1` |
| `--plastic-color <RRGGBB>` | Color of the plastic, for cases, cartridges and the ring of a disc | Set by the profile |
| `--template-opacity <n>` | Strength of the template, 0.0 to 1.0 | 1.0 |
| `--warp-kernel <name>` | `robidoux` or `catrom` | `robidoux` |
| `-s`, `--skip-existing` | Skip the covers that have a box, if no file in it is newer | Off |
| `-w`, `--workers <n>` | Covers at the same time, or `auto` | 4 |
| `--dry-run` | Show the list, make no boxes | Off |
| `--test [GAME]` | Render one cover, then stop | Off |

### `box3d mix`

Give one or more of the first three options. You cannot use `--cartridge` and `--disc` together.

| Option | Function | Default |
|---|---|---|
| `--box <profile>` | Box | |
| `--cartridge <profile>` | Cartridge | |
| `--disc <profile>` | Disc | |
| `-i`, `--input <dir>` | Folder with the covers | `data/inputs/covers` |
| `--subfolder <name>` | Use only the covers in this subfolder of the covers folder, for example `snes` | All covers |
| `-o`, `--output <dir>` | Folder for the mixes | `data/output/mixes` |
| `--screenshots-dir <dir>` | Folder with the screenshots | `data/inputs/screenshots` |
| `--marquees-dir <dir>` | Folder with the game logos | `data/inputs/marquees` |
| `--spines-dir <dir>` | Folder with pictures of complete spines, for the box | `data/inputs/spines` |
| `--labels-dir <dir>` | Folder with real labels, for the cartridge | `data/inputs/labels` |
| `--discs-dir <dir>` | Folder with the real art, for the disc | `data/inputs/discs` |
| `--box-color <RRGGBB>` | Color of the plastic of the box | Set by the profile |
| `--box-rgb <R,G,B>` | Color of a box without plastic. 0 to 5 for each value | `1,1,1` |
| `--cartridge-color <RRGGBB>` | Color of the plastic of the cartridge | Set by the profile |
| `--disc-color <RRGGBB>` | Color of the ring of the disc | Set by the profile |
| `--no-marquee` | No marquee in the mix. The pieces keep their logos | Off |
| `--no-screenshot` | No screenshot. The pieces go to the center | Off |
| `--no-shadow` | No shadow behind the pieces | Off |
| `--no-frame` | No frame around the screenshot | Off |

These options are the same as for `box3d render`. They apply to the box, the cartridge and the disc:

| Option | Function | Default |
|---|---|---|
| `-c`, `--cover-fit <mode>` | `stretch`, `fit` or `crop` | Set by the profile |
| `-b`, `--blur-radius <n>` | Blur of the background of the spine or label, 0 to 100 | 20 |
| `-d`, `--darken <n>` | Dark layer on this background, 0 to 255 | Set by the profile, usually 180 |
| `-l`, `--no-logos` | No logos on the pieces | Off |
| `--no-game-logo` | No game logo and no title on the pieces | Off |
| `--no-fixed-logos` | No top and bottom logos on the pieces | Off |
| `--art <mode>` | `picture`: your picture, or `logo` for a game without one. `logo`: the blurred cover with the logo. `cover`: the cover, for cartridges and discs only | `picture` |
| `--missing-logo <mode>` | What a game without a marquee shows: `title`, `fallback` or `nothing` | The fallback logo of the profile. The title on a cartridge without one |
| `--spine-title` | The same as `--missing-logo title` | Off |
| `--title-names <file>` | `gamelist.xml` or MAME DAT file. Also sets `--missing-logo title` | File names |
| `--title-font <file>` | TTF or OTF font. Also sets `--missing-logo title` | Barlow Condensed Bold |
| `--template-opacity <n>` | Strength of the template, 0.0 to 1.0 | 1.0 |
| `--warp-kernel <name>` | `robidoux` or `catrom` | `robidoux` |
| `-f`, `--output-format <fmt>` | `webp` or `png` | `webp` |
| `--size <percent>` | Width and height of the pictures: `100`, `75`, `50` or `25` percent | 100 |
| `-s`, `--skip-existing` | Skip the covers that have a mix, if no file in it is newer | Off |
| `-w`, `--workers <n>` | Covers at the same time, or `auto` | 4 |
| `--dry-run` | Show the list, make no mixes | Off |
| `--test [GAME]` | Render one cover, then stop | Off |

### `box3d gamepad`

Give a maximum of one of `--box`, `--cartridge` and `--disc`.

| Option | Function | Default |
|---|---|---|
| `-p`, `--controller <name>` | Drawing of the gamepad: `xbox360`, `ps4`, `8bitdo-pro3`, `8bitdo-m30` or `arcade-stick` (necessary) | |
| `--system <name>` | System of the games. It selects the lines of the setups file, and the picture shows it | |
| `--setups <file>` | CSV file with the action of each button | `data/inputs/setups.csv` |
| `-o`, `--output <dir>` | Folder for the pictures | `data/output/gamepads` |
| `--no-marquee` | No marquee and no title | Off |
| `--no-hotkeys` | No [hotkeys](#the-hotkeys-file) | Off |
| `-i`, `--input <dir>` | Folder with the covers | `data/inputs/covers` |
| `--subfolder <name>` | Use only the covers in this subfolder of the covers folder, for example `snes` | All covers |
| `--marquees-dir <dir>` | Folder with the game logos | `data/inputs/marquees` |
| `--spines-dir <dir>` | Folder with pictures of complete spines, for the box | `data/inputs/spines` |
| `--labels-dir <dir>` | Folder with real labels, for the cartridge | `data/inputs/labels` |
| `--discs-dir <dir>` | Folder with the real art, for the disc | `data/inputs/discs` |
| `--box <profile>` | Box | |
| `--cartridge <profile>` | Cartridge | |
| `--disc <profile>` | Disc | |
| `--box-color <RRGGBB>` | Color of the plastic of the box | Set by the profile |
| `--box-rgb <R,G,B>` | Color of a box without plastic. 0 to 5 for each value | `1,1,1` |
| `--cartridge-color <RRGGBB>` | Color of the plastic of the cartridge | Set by the profile |
| `--disc-color <RRGGBB>` | Color of the ring of the disc | Set by the profile |

These options are the same as for `box3d render`. Most of them apply to the piece at the bottom.
`--title-names`, `--title-font` and `--size` also apply to the picture of the controls:

| Option | Function | Default |
|---|---|---|
| `-c`, `--cover-fit <mode>` | `stretch`, `fit` or `crop` | Set by the profile |
| `-b`, `--blur-radius <n>` | Blur of the background of the spine or label, 0 to 100 | 20 |
| `-d`, `--darken <n>` | Dark layer on this background, 0 to 255 | Set by the profile, usually 180 |
| `-l`, `--no-logos` | No logos on the pieces | Off |
| `--no-game-logo` | No game logo and no title on the pieces | Off |
| `--no-fixed-logos` | No top and bottom logos on the pieces | Off |
| `--art <mode>` | `picture`: your picture, or `logo` for a game without one. `logo`: the blurred cover with the logo. `cover`: the cover, for cartridges and discs only | `picture` |
| `--missing-logo <mode>` | What a game without a marquee shows: `title`, `fallback` or `nothing` | The fallback logo of the profile. The title on a cartridge without one |
| `--spine-title` | The same as `--missing-logo title` | Off |
| `--title-names <file>` | `gamelist.xml` or MAME DAT file. Also sets `--missing-logo title` | File names |
| `--title-font <file>` | TTF or OTF font. Also sets `--missing-logo title` | Barlow Condensed Bold |
| `--template-opacity <n>` | Strength of the template, 0.0 to 1.0 | 1.0 |
| `--warp-kernel <name>` | `robidoux` or `catrom` | `robidoux` |
| `-f`, `--output-format <fmt>` | `webp` or `png` | `webp` |
| `--size <percent>` | Width and height of the pictures: `100`, `75`, `50` or `25` percent | 100 |
| `-s`, `--skip-existing` | Skip the covers that have a picture, if no file in it is newer. A change in the setups file makes all pictures again | Off |
| `-w`, `--workers <n>` | Covers at the same time, or `auto` | 4 |
| `--dry-run` | Show the list, make no pictures | Off |
| `--test [GAME]` | Render one cover, then stop | Off |

### `box3d check`

| Option | Function | Default |
|---|---|---|
| `-p`, `--profile <name>` | Box, cartridge or disc (necessary) | |
| `-i`, `--input <dir>` | Folder with the covers | `data/inputs/covers` |
| `--subfolder <name>` | Use only the covers in this subfolder of the covers folder, for example `snes` | All covers |
| `-w`, `--workers <n>` | Covers at the same time, or `auto` | 4 |
| `--copy-small <dir>` | Copy the small covers to this folder | Off |

### `box3d prepare`

Converts your images to WebP, and can cut the same part off all of them. Refer to
[Make your images smaller](#make-your-images-smaller). Without `--yes`, it only shows what it finds.

| Option | Function | Default |
|---|---|---|
| `--folder <name>` | `covers`, `marquees` or `spines` | Necessary |
| `--subfolder <name>` | Change only the images in this subfolder | All |
| `--inputs <dir>` | Folder with `covers`, `marquees` and `spines` | `data/inputs` |
| `--crop <L,T,R,B>` | Percent to cut off the left, the top, the right and the bottom | No crop |
| `--no-convert` | Only crop. Each file keeps its format | Off |
| `--workers <n\|auto>`, `-w` | Number of images at the same time | 4 |
| `--yes` | Replace the files. You cannot undo it | Off |

Example: `box3d prepare --folder covers --subfolder snes --crop 3.3,3.5,3.3,3.5 --yes`.

### `box3d archive`

This command puts all files of one subfolder in a ZIP file and then deletes them. Refer to
[Archive a system that is complete](#archive-a-system-that-is-complete). Without `--yes`, it only shows what it finds.

| Option | Function | Default |
|---|---|---|
| `--subfolder <name>` | Subfolder of the covers folder, for example `snes` (necessary) | |
| `--inputs <dir>` | Folder with `covers`, `marquees`, `spines`, `labels`, `discs` and `screenshots` | `data/inputs` |
| `--outputs <dir>` | Folder with `3dboxes`, `cartridges`, `discs`, `mixes` and `gamepads`. The ZIP file goes to `archives` in it | `data/output` |
| `--yes` | Make the ZIP file and delete the files | Off |

Example: `box3d archive --subfolder snes`, and then `box3d archive --subfolder snes --yes`.

---

## 8. Find the cause of a problem

| Problem | Cause and solution |
|---|---|
| "ImageMagick is not available" | You use the source code and ImageMagick is missing. [Install it](../README.md#installation-from-the-source-code) |
| "Profile … not found" | Enter `box3d profiles list`. Use a name from this list |
| A profile is not in the list | Enter `box3d profiles validate`. The message shows the cause |
| "The output directory must be outside the covers directory" | Select a different output folder |
| "The output directory is in the directory of the marquees" | The new pictures would replace your files. Use a different `--output` |
| The boxes are not in `data/output/converted/` | The folder now has the name `3dboxes`. If you use `converted` in a script, change it there |
| The game logo is not on the spine | The file names are different. The logo and the cover must have the same name |
| The title is not on the spine | The game has a logo, or the font does not have the characters. Use `--title-font` |
| The cover looks too wide or too narrow | Use `--cover-fit crop` |
| The screenshot is not in the mix | The file names are different. The screenshot and the cover must have the same name |
| The buttons are gray in the picture of the controls | The file has no line for the system. The name in **System** or `--system` and in the file must be the same |
| "The setups are not saved" | The file is open in a different program. Close it there, and change a text again |
| The boxes did not change after a new option | Remove `--skip-existing`, or set **Skip existing** to off |
| "Too many errors: the batch was stopped" | Many covers have an error. Read the log and correct the first one |

Each start writes `data/output/logs/imagemagick_diagnostic.log`. It contains the versions of the program parts.
If you [report a problem](https://github.com/RtaSistemas/box3d/issues), include this file.
If you use the window, click **Save log…** and also include that file.
The files contain names of folders on your computer. Read them before you send them.
