# Profile guide

A profile is the drawing of a box, a cartridge or a disc. This guide tells you how a profile operates and how to make one.

**Contents**

1. [Parts of a profile](#1-parts-of-a-profile)
2. [Included profiles](#2-included-profiles)
3. [Make a profile with the Designer](#3-make-a-profile-with-the-designer)
4. [Position of the logos](#4-position-of-the-logos)
5. [Reference for profile.json](#5-reference-for-profilejson)
6. [Find the cause of a problem](#6-find-the-cause-of-a-problem)
7. [Add a gamepad](#7-add-a-gamepad)

---

## 1. Parts of a profile

Each profile has a type. The folder sets the type:

| Folder | Type | Contents |
|---|---|---|
| `profiles/boxes/` | Box | A cover and a spine |
| `profiles/cartridges/` | Cartridge | A label, but no spine |
| `profiles/discs/` | Disc | A round picture with a hole |

Each folder in these three folders is one profile:

```
profiles/
├── boxes/
│   └── my-box/
│       ├── profile.json      position of the cover, the spine and the logos
│       ├── template.png      picture of the empty box, with a transparent background
│       ├── light.png         reflections on the plastic (optional)
│       └── assets/           logos (optional)
│           ├── logo_top.png
│           ├── logo_bottom.png
│           └── logo_game.png
├── cartridges/
│   └── my-cart/
│       ├── profile.json      position of the label
│       ├── template.png      picture of the empty cartridge
│       ├── cover_mask.png    special shape of the art (optional)
│       └── light.png         reflections on the plastic (optional)
└── discs/
    └── my-disc/              the same files as a cartridge
```

Two profiles cannot have the same name, also when they have different types.

Version 3.0.8RC and older versions kept all profiles directly in `profiles/`. On the first start, box3d moves these
profiles to `profiles/boxes/`. It does not change their contents.

box3d puts the spine and the cover in position. Then it puts the template on them.
The template adds the edges, the light and the shadows of the box.

![The five steps from the flat spine to the finished box](images/steps.webp)

box3d finds a new folder on the next start. In the window, click **Change**, then **Reload**.

---

## 2. Included profiles

![The 16 boxes with their names and sizes](images/profiles.webp)

The picture shows the boxes on one scale. Some of the real sizes are approximate. The numbers are the sizes of the
finished pictures.

### Boxes

| Profile | Box | Spine |
|---|---|---|
| `mvs` | Neo Geo MVS cartridge box | Blurred cover |
| `neogeo` | Neo Geo box with a round spine (home console) | Blurred cover |
| `megadrive` | Black case with a hang tab, for Mega Drive, Genesis and Master System | Blurred cover |
| `arcade` | Box for arcade games | Blurred cover |
| `snes` | Wide cardboard box | Plain black |
| `superfamicom` | High cardboard box | Blurred cover, light |
| `gba` | Square cardboard box | Blurred cover, light |
| `dvd` | DVD case | Blurred cover |
| `bluray` | Blue case | Blurred cover |
| `switch` | Clear case | Plain red |
| `wii` | White case | Plain white |
| `wii-red` | Red case | Plain red |
| `cd` | CD case | Plain white |
| `saturn` | High CD case | Plain white |
| `ds` | Black DS case | Blurred cover, light |
| `3ds` | White 3DS case | Plain white |

### Cartridges

| Profile | Cartridge |
|---|---|
| `snes-cart` | SNES cartridge |
| `sfc-cart` | Super Famicom cartridge, also for the European SNES |
| `n64-cart` | Nintendo 64 cartridge |
| `nes-cart` | NES cartridge |
| `mega-cart` | Mega Drive cartridge |
| `gb-cart` | Game Boy cartridge |
| `gba-cart` | Game Boy Advance cartridge |
| `ds-cart` | DS game card |
| `3ds-cart` | 3DS game card |
| `switch-cart` | Switch game card |
| `neogeo-cart` | Neo Geo cartridge (home console) |
| `tg16-cart` | TurboGrafx-16 and PC Engine game card. For the games on CD, use `cd` and `cd-disc` |
| `atomiswave-cart` | Atomiswave arcade cartridge. Its real height, 103 mm, is an estimate |

The pictures of the cartridges and of the discs also have one scale each.

### Discs

| Profile | Disc |
|---|---|
| `cd-disc` | CD of 120 mm, with a wide clear ring. For example: PlayStation, Saturn, Dreamcast |
| `dvd-disc` | DVD or Blu-ray of 120 mm, with a small clear ring. For example: PlayStation 2, Wii, Xbox |
| `mini-disc` | Disc of 80 mm. For example: GameCube |
| `umd-disc` | UMD in its plastic shell of 64 mm, for the PSP. The cap hides the center of the picture |

![The four discs at their real sizes](images/discs.webp)

If you change an included profile, box3d does not replace it. A new version of box3d updates only the profiles
that you did not change.

---

## 3. Make a profile with the Designer

The [Designer manual](designer-guide.md) tells you how to make a profile in the window, with a video.
It describes each step, each button and each field. The rest of this guide is about the files.

---

## 4. Position of the logos

The spine has three spaces for logos: **top**, **game** and **bottom**.

![The three spaces on the flat spine and on the finished box](images/spine-parts.webp)

box3d keeps the proportions of a logo. The logo becomes smaller or larger until it fits in its space.

The **game** space shows the marquee. For a game without a marquee, the user selects what it shows:

```mermaid
flowchart LR
    A{"Marquee with the<br/>name of the cover?"} -- Yes --> B[Use the marquee]
    A -- No --> C{"--missing-logo"}
    C -- fallback --> D[Use logo_game<br/>of the profile]
    C -- title --> F[Write the title]
    C -- nothing --> G[Empty space]
```

Without a spine, the three spaces are on the label or on the disc:

- **game** is for the marquee. box3d uses it with **Cover + logo** (`--art logo`), and not with **Cover**.
- **top** and **bottom** are for logos that are the same for all games, for example the logo of the console.
  box3d draws them on the blurred cover and on the cover itself.
- box3d draws no logos on a real label or on real disc art.

The included profiles have no top or bottom logo. Add your logos in the **Control** tab.

---

## 5. Reference for profile.json

The Designer writes this file for you. You can also change it with a text editor.

![The corners of the spine and of the cover in the template](images/profile-points.webp)

```json
{
  "name": "my-box",
  "description": "My first box",
  "template_size": { "width": 1109, "height": 2000 },
  "spine": { "width": 136, "height": 1836 },
  "cover": { "width": 986, "height": 1836 },
  "spine_quad": { "tl": [8, 118],  "tr": [95, 128],  "br": [109, 1966],  "bl": [24, 1939] },
  "cover_quad": { "tl": [95, 128], "tr": [1082, 44], "br": [1069, 1757], "bl": [109, 1966] },
  "cover_aspect": 0.717,
  "real_height": 190,
  "spine_layout": {
    "top":    { "max_w": 98,  "max_h": 184,  "center_y": 138,  "rotate": 0 },
    "game":   { "max_w": 101, "max_h": 1212, "center_y": 1010, "rotate": -90 },
    "bottom": { "max_w": 82,  "max_h": 129,  "center_y": 1744, "rotate": 0 },
    "logo_alpha": 1.0
  }
}
```

### Necessary values

| Key | Meaning |
|---|---|
| `template_size` | Width and height of `template.png` in pixels |
| `spine` | Size of the flat spine, before the perspective. Not for a cartridge |
| `cover` | Size of the flat cover, before the perspective |
| `spine_quad` | Four corners of the spine in the template. Not for a cartridge |
| `cover_quad` | Four corners of the cover in the template |

The corners are `tl` (top left), `tr` (top right), `br` (bottom right) and `bl` (bottom left).
Each corner is `[x, y]`. The point `[0, 0]` is the top left corner of the template.

### Optional values

| Key | Meaning | Default |
|---|---|---|
| `name` | Name of the profile. Each profile must have a different name | Name of the folder |
| `description`, `version`, `author` | Information for persons | |
| `cover_aspect` | Width of the real cover divided by its height | `cover` width ÷ height |
| `real_height` | Height in mm of the real box, cartridge or disc. A [mix](user-guide.md#mix) uses it to keep the proportions | The piece fills its area |
| `cover_fit` | `stretch`, `fit` or `crop` | `stretch` |
| `spine_source` | `left`, `center` or `right` part of the cover | `left` |
| `spine_source_frac` | Width of this part: 0.2 is 20 % of the cover | 0.2 |
| `spine_darken` | Dark layer on the spine, 0 to 255 | 180 |
| `spine_color` | Plain color for the spine, for example `"#ee2016"` | Blurred cover |
| `plastic_color` | Color of the plastic of a case or a cartridge, for example `"#c02020"` | Colors of `template.png` |
| `cover_shape` | Round corners or a disc. Refer to [Shape of the cover](#shape-of-the-cover) | Straight, or `cover_mask.png` |
| `spine_layout` | The three logo spaces | Default spaces |
| `cover_logo` | Space for the game logo on a label or a disc | Always the cover |
| `cover_top`, `cover_bottom` | Spaces for the top and bottom logos on a label or a disc | Default spaces |

Values in each logo space:

| Key | Meaning |
|---|---|
| `max_w`, `max_h` | Largest width and height of the logo on the flat spine or cover |
| `center_y` | Distance from the top of the spine or the cover to the center of the logo |
| `center_x` | Distance from the left side of the cover to the center of the logo. Only on a cover. The default is the middle |
| `rotate` | Angle in degrees. `-90` turns the logo clockwise, and `90` turns it counterclockwise |

`logo_alpha` is one value for the three logos of a spine, from 0.0 (not visible) to 1.0. The default is 0.85.

### Shape of the cover

The Designer writes the shape in one of two ways:

- **`cover_shape`**, for the two usual shapes. The numbers are fractions: 0.05 is 5 %.

  | Shape | Value |
  |---|---|
  | Round corners | `{ "kind": "rounded", "radius": 0.05 }`. The radius is a part of the width of the cover, 0.5 maximum |
  | Disc | `{ "kind": "disc", "hole": 0.125 }`. The hole is a part of the diameter of the disc. Not for a box |

- **`cover_mask.png`**, for all other shapes. It has the size of the template. The cover and the spine are visible only where
  the mask is white. The profile `neogeo` uses it for the curved ends of its round spine.

If a profile has the two, box3d uses `cover_shape`. Versions 3.2.0 and older do not know `cover_shape`: they show the cover
with straight sides.

### Cartridges

A cartridge has no `spine` and no `spine_quad`. In the Designer, do not add a spine.

- `cover_shape` or `cover_mask.png` gives the label its shape. The included cartridges have a mask.
- In `template.png`, make the area of the label black and opaque.
- **`cover_logo`** is the space for the marquee or the title on the blurred cover.

### Discs

A disc has the same files as a cartridge, but its folder is in `profiles/discs/`.

- `cover_shape` or `cover_mask.png` tells where the picture is printed. The ring in the center and the edge have no picture.
- In `template.png`, the hole is transparent. The clear ring is partly transparent.
- **`cover_logo`** is the space for the marquee, above the ring.
- `spine_darken` is the dark layer on the blurred cover. `plastic_color` is the color of the ring.

### Color of the plastic

**`plastic_color`** gives the plastic its color. It is for cases, for cartridges and for the ring of a disc. The template must then be gray:

- Draw the plain plastic in the gray `#a0a0a0`. box3d changes this gray to `plastic_color`.
- Draw the shadows darker, and the lit edges lighter.
- Put the reflections in `light.png`, white on black, with the size of the template. They stay white on all colors.
  Parts with their own color, such as gold contacts, are black in the template and have their color in `light.png`.
- Where the cover shows, make the template black. Put the reflections on the cover in `light.png`.

To make a case or a cartridge in a different color, copy its folder. Then change `name` and `plastic_color`.

Without `plastic_color`, the template keeps its own colors. Use `--rgb` to change them.

---

## 6. Find the cause of a problem

Enter `box3d profiles validate`. This command shows each profile that box3d cannot use, and the cause.

| Message | Solution |
|---|---|
| `cover_mask.png` or `light.png` is not the correct size | Make the picture the same size as the template |
| move it to `profiles/boxes`, `profiles/cartridges` or `profiles/discs` | Move the folder of the profile to the folder of its type |
| no template.png | Put the picture of the box in the folder of the profile |
| already has the name | You made a copy of a profile. Change `name` in `profile.json` |
| Invalid profile name | Use only letters, numbers, `-` and `_` |
| exceeds hard limit of 8192px | Make the template smaller |
| two corners of the cover are in the wrong place | Put each corner of the cover or the spine in its own place: top left, top right, bottom right, bottom left |
| `center_y` is outside the spine | Use a value from 0 to the height of the spine |

If `template_size` is not the size of `template.png`, box3d also shows a message.

To make a rough template smooth without the window, use `python tools/fix_template_alpha.py <template.png>`.

---

## 7. Add a gamepad

The drawings of the controllers are not profiles, but box3d finds them in the same way. `xbox360`, `ps4`,
`8bitdo-pro3`, `8bitdo-m30` and `arcade-stick` are included. To add one, make a folder in `profiles/gamepads/`. No code is necessary:

```
profiles/gamepads/my-gamepad/
├── gamepad.json        position, labels and lines of the buttons
├── base.png            the controller with all buttons gray, with a transparent background
├── dpad.png            the lit D-pad
├── button_bottom.png   the lit bottom button
└── …                   one picture for each button in gamepad.json
```

All pictures of a folder have the same size. The picture of a button is transparent, but not where the lit button is.
box3d puts it on `base.png` when a setup uses the button.

```
{
  "name": "my-gamepad",
  "title": "My Gamepad",
  "position": [480, 240],
  "buttons": {
    "dpad": { "line": [[653, 556], [643, 556]] },
    "button_bottom": { "label": "B", "color": "#e8b93a", "line": [[1228, 613], [1244, 618]] },
    "l1": { "label": "L1", "line": [[604, 458], [545, 399]] }
  }
}
```

| Field | Function |
|---|---|
| `name` | Name on the command line: letters, digits, `-` and `_` |
| `title` | Name in the window and in the corner of the picture |
| `position` | Upper left corner of the drawing in the picture of 1920 × 1080 pixels |
| `buttons` | The buttons of this controller. Use the names from [the setups file](user-guide.md#the-setups-file) |
| `label` | The text on the button. `triangle`, `circle`, `cross` and `square` are symbols. The D-pad and the sticks need no label |
| `color` | Color of a round button and of its line |
| `line` | Points from the button to its text, in pixels of the finished picture |

The last point of `line` sets the height of the text and its side. Left of the center, the text is on the left side.
From there, box3d draws a horizontal line to the text. Each text needs a height of 50 pixels.
On the right side, keep the texts above 780 pixels: the panel with the hotkeys is below them.

`box3d profiles list` shows the gamepads. `box3d profiles validate` shows the cause of a problem in a folder.
