# Designer manual

This manual tells you how to make your own box, cartridge or disc with the **Designer** tab.
It describes each button and each field.

[![Video: make your own profile with the Designer](images/video-designer.webp)](videos/box3d-2-designer.mp4)

**[Watch the video](videos/box3d-2-designer.mp4)** — it shows the steps of this manual, with voice and [subtitles](videos/box3d-2-designer.srt).

**Contents**

1. [What a profile is](#1-what-a-profile-is)
2. [Prepare the picture](#2-prepare-the-picture)
3. [The Designer tab](#3-the-designer-tab)
4. [Make a box, step by step](#4-make-a-box-step-by-step)
5. [Make a cartridge or a disc](#5-make-a-cartridge-or-a-disc)
6. [Change a copy of a profile](#6-change-a-copy-of-a-profile)
7. [All buttons and fields](#7-all-buttons-and-fields)
8. [Keyboard and mouse](#8-keyboard-and-mouse)
9. [Questions that box3d asks](#9-questions-that-box3d-asks)
10. [Color of the plastic](#10-color-of-the-plastic)
11. [Share a profile](#11-share-a-profile)
12. [Find the cause of a problem](#12-find-the-cause-of-a-problem)

---

## 1. What a profile is

A profile is a picture of an empty box, and the position of its parts:

| Part | Color in the drawing | Function |
|---|---|---|
| Cover | Green | The front of the box, the label of a cartridge, or the picture on a disc |
| Spine | Yellow | The narrow side of a box. A cartridge and a disc have no spine |
| Top logo | Blue | Space for a logo that is the same on all boxes |
| Game logo | Blue | Space for the logo or the title of each game |
| Bottom logo | Blue | Space for a second logo that is the same on all boxes |

The Designer sets the position and the shape of these parts. It does not draw the box: you make the picture in a
different program, or you use a photo.
The logo files are not a part of the Designer. You add them in the **Control** tab.

A profile is a folder. The [profile guide](profiles.md) describes its files, for persons who want to change them with a
text editor.

---

## 2. Prepare the picture

You need a picture of the empty box, the empty cartridge or the empty disc:

- Use a PNG file. The background must be transparent.
- The largest size is 8192 × 8192 pixels. The included profiles are approximately 2000 pixels high.
  The finished pictures have the size of this picture.
- For a box, use a view that shows the front and the left side.
- The template is on top of the cover. Thus the front must be transparent or black:

| Front of the picture | Result |
|---|---|
| Transparent | Good. The cover is visible |
| Black | Good. The light of the template stays on the cover |
| Partly transparent | Good for light and reflections |
| White, or a photo with a cover on it | The area hides the cover. Click **Cut out the cover**: refer to [Use a photo](#use-a-photo) |

---

## 3. The Designer tab

Start `box3d-gui` and select the **Designer** tab.

![The Designer tab with eight numbered areas](images/gui-designer.webp)

| Area | Function |
|---|---|
| 1. Profile | Open, make, name, save, import and export |
| 2. Template | The picture of the empty box |
| 3. Objects | The list of the parts |
| 4. Grid and background | Help lines, equal steps, and the color behind the drawing |
| 5. Bar | Undo and redo, the three views, the zoom |
| 6. Drawing | You move the parts here |
| 7. Finished box | The result, always up to date |
| 8. Numbers and settings | Exact values of the selected part, and the settings of the profile |

The text in the top right corner shows the status: **New profile**, **Not saved** or **Saved**.

---

## 4. Make a box, step by step

### Step 1: Start a new profile

1. Click **New**.
2. Select **3D box**. You cannot change the type later. To stop, click **Cancel**.

   ![The question: What do you want to make?](images/gui-new.webp)

3. In **Name**, enter a name. Use only letters, numbers, `-` and `_`. Do not use spaces.
4. In **Description**, you can enter a short text. It is only for information.

### Step 2: Load the picture

1. Click **Load image…** and select the picture of the empty box.
2. Look at the size below **Template**. The finished pictures have the same size.
3. If the picture has rough edges, click **Fix alpha**. It makes the transparent edges smooth.
   To go back, click **Undo**.

### Step 3: Put the cover in position

1. Click **+ Cover**. A green shape appears. Each corner has a small square.
2. Drag each square to the same corner of the front: top left to top left, top right to top right, and so on.
3. Look at the finished box on the right side.

![The cover is in position, but one corner is not exact](images/gui-designer-cover.webp)

To move the full shape, drag it in the middle.

### Step 4: Make the corners exact

1. Click a corner. Its square becomes white, and a magnifier shows the pixels around it. The circle is the corner.
2. Press the arrow keys to move only this corner, 1 pixel each time. With Shift, it moves 10 pixels.
3. Put the corner a little below the frame of the box. Then there is no gap.
4. Click the middle of the part to close the magnifier. The arrow keys then move the full part.

![The magnifier beside the selected corner](images/gui-designer-lens.webp)

You can also make the drawing larger: turn the mouse wheel, and hold the space bar and drag to move the view.
At 200 % and more, there is no magnifier, because the drawing is large enough.

![The drawing is larger, and the corner is exactly on the frame](images/gui-designer-zoom.webp)

You can also type the position in **Corners**.

If the finished box shows the message **two corners of the cover are in the wrong place**, two corners changed places.
Click **Undo** and try again.

![Two corners changed places, and the message about it](images/gui-designer-mistake.webp)

### Step 5: Put the spine in position

Click **+ Spine**. The spine appears beside the cover and touches it. Drag its two corners on the left side to the box.

The two parts are a group. If you move a corner between them, the corner of the other part moves too.
Refer to [Corners](#corners).

![The cover and the spine are in position](images/gui-designer-spine.webp)

### Use a photo

A photo of a box is not transparent. Thus it hides the cover and the spine, or the two pictures mix. Do this after step 5,
when the two parts are in position:

1. If the real cover has round corners, select its [shape](#shape-of-the-cover) first.
2. Click **Cut out the cover and the spine**. box3d makes holes in the template with the shape of these parts.
3. Look at the finished box. If a part is not in the correct position, click **Undo**, move it, and click the button again.

![A photo of a box before and after the button](images/gui-designer-cut.webp)

- The holes are a little smaller than the parts, so a thin edge of the photo stays and there is no gap.
- The light on the front of the photo goes away with the hole.
- The background around the box must be transparent before you load the photo. The Designer cannot remove it.

### Step 6: Put the logos in position

The spine has three blue spaces for logos.

1. Drag a space up or down.
2. Drag a corner of a space to make it larger or smaller.
3. In **Rotate**, enter the direction of the logo.

![The three logo spaces, and their numbers on the right side](images/gui-designer-logos.webp)

A logo keeps its proportions. It becomes as large as its space permits.
The logos in the finished box are samples. They only show the position.

| Rotate | Direction of the logo |
|---|---|
| `-90` | From top to bottom |
| `90` | From bottom to top |
| `0` | Horizontal |

### Step 7: Select the settings

In **Render settings**, select the default values of the profile. Refer to [Render settings](#render-settings).
The most important ones are **Cover aspect**, the width of the real cover divided by its height, and **Real height**,
the height of the real box in millimeters. A [mix](user-guide.md#mix) uses the height to keep the proportions.

### Step 8: Save the profile

1. Click **Save**. box3d writes the profile to `profiles/boxes/<name>/`.
2. Click **Use in Control**. box3d selects the profile in the **Control** tab.

### Step 9: Add the logo files

In the **Control** tab, find **Logos**. Click **Choose…** for the top logo and for the bottom logo.
box3d copies the files to the profile. The game logo comes from the folder with the marquees.

![The new box in the Control tab, with its logos](images/gui-designer-use.webp)

---

## 5. Make a cartridge or a disc

### Cartridge

1. Click **New** and select **Cartridge**.
2. Enter a name and load the picture of the empty cartridge.
3. Click **+ Cover** and drag the corners to the label. A cartridge has no spine.
4. Put the three logo spaces in position. On a label, you can also move them to the left and to the right.
   The table of the logos has one more column for this, **X**.
5. Click **Save**. box3d writes the profile to `profiles/cartridges/<name>/`.

![A cartridge: the three logo spaces are on the label](images/gui-designer-cartridge.webp)

### Disc

A disc works in the same way. The cover is a square around the disc, and **Shape of the cover** is on **Disc**: box3d cuts
the cover to a circle with a hole. Enter the size of the hole in **Hole**.

![A disc: the game logo is above the hole](images/gui-designer-disc.webp)

In the picture of the disc, the hole is transparent.

### Shape of the cover

The four corners make a shape with straight sides. Select the cover, then a different shape in **Shape of the cover**:

| Shape | Use it for | Number |
|---|---|---|
| **Straight** | Most boxes | |
| **Rounded** | Labels, and boxes with round corners | **Radius** of the corners, in % of the width of the cover |
| **Disc** | Discs. Not for a box | **Hole**, in % of the diameter of the disc. 0 is no hole. The hole of a CD is 12.5 % |
| **Image** | All other shapes | A picture, refer to the steps below |

On a box, only the two corners on the right side become round. The other two touch the spine.

For a special shape, for example the label of a Super Nintendo cartridge:

1. In a drawing program, make a picture with the size of the template.
2. Paint the area where the cover shows white. Paint all other areas black. On a box, the area of the spine is also white.
3. Click **Image** and select the picture. To use a different one, click **Choose…**.

box3d saves this picture as `cover_mask.png` in the folder of the profile. If you select a different shape and save, box3d
removes it. The other shapes need no picture: they are numbers in `profile.json`.

---

## 6. Change a copy of a profile

This is the fastest method. You start with a profile that is almost correct.

1. Click **Open…** and select a profile. The boxes, the cartridges and the discs are in three groups.
2. Enter a new name in **Name**. Thus the initial profile does not change.
3. Change what you want, for example the color in **Plastic**.
4. Click **Save**. box3d also copies the logos and `light.png` to the new profile.

![A copy of the DVD case with green plastic](images/gui-designer-copy.webp)

---

## 7. All buttons and fields

### Profile

| Item | Function |
|---|---|
| **Open…** | Shows the pictures of all profiles. Click one to open it |
| **New** | Starts a new profile: 3D box, cartridge or disc |
| **Type** | The type of the profile. You cannot change it |
| **Name** | The name of the profile and of its folder. Letters, numbers, `-` and `_` |
| **Description** | A text for information. It has no effect on the pictures |
| **Save** | Writes the profile to `profiles/` |
| **Use in Control** | Saves the profile if necessary, and selects it in the **Control** tab |
| **Import JSON…** | Reads a `profile.json` file. If `template.png` is in the same folder, box3d loads it too |
| **Export JSON…** | Writes the numbers of the profile to a file, without the pictures |

On the page of **Open…**, **↻ Reload** reads the profiles folder again. **Close** and the Escape key go back.

### Template

| Item | Function |
|---|---|
| Text | The size of the picture in pixels |
| **Load image…** | Loads the picture of the empty box. PNG is the best format |
| **Fix alpha** | Makes the edges of the transparent parts smooth |
| **Cut out the cover**, **Cut out the cover and the spine** | Makes holes in the picture where these parts show. Refer to [Use a photo](#use-a-photo) |

### Objects

| Item | Function |
|---|---|
| Names | Click a name to select the part. A gray name is not in the profile yet |
| **+ Cover** | Adds the cover. A profile has only one |
| **+ Spine** | Adds the spine. Only a box has one |
| **Remove selected** | Removes the cover or the spine. You cannot remove a logo space |

### Grid and background

| Item | Function |
|---|---|
| **Show grid** | Shows lines on the drawing |
| **Snap** | Moves the parts in steps of the grid size. Turn it off for a box in perspective |
| **Grid size** | Distance between the lines, and size of a step, in pixels |
| **Pick…** | Selects the color behind the drawing. It has no effect on the pictures |

![The drawing with a grid of 50 pixels](images/gui-designer-grid.webp)

### Bar

| Item | Function |
|---|---|
| **Undo**, **Redo** | Go back or forward one step. box3d also remembers the numbers and the settings |
| **Drawing** | Shows only the drawing |
| **Side by side** | Shows the drawing and the finished box |
| **Finished box** | Shows only the finished box |
| **Fit** | Shows the full picture |
| **50%**, **100%**, **200%** | Fixed sizes of the drawing |

### Finished box

| Item | Function |
|---|---|
| **Background** | Three colors behind the box: gray, white and black |
| **Cover** | Selects the cover for this test: the sample, the cover of the **Control** tab, or another file |
| **Enlarge** | Shows the box in a large window. Click it to close it |

### Selected

This section shows the name and the values of the selected part.

| Field | Meaning |
|---|---|
| **X**, **Y** | Position of the top left side of the part in the template |
| **W**, **H** | Width and height of the flat cover or spine, before the perspective |

If you select a logo space, these fields show the values of its spine or cover.

### Corners

Two numbers for each corner: the distance from the left side and from the top of the template, in pixels.
The numbers of the selected corner have a blue frame.

![The numbers of the selected corner, and the switch for the group](images/gui-designer-numbers.webp)

**Group the cover and the spine** shows when the box has the two parts. It is only for your work in the drawing: they stay
two parts, and the profile does not change.

- **On**: if you move one part, the other part moves with it. If you move a corner that touches the other part, the two
  corners move together. This is true for the mouse, the arrow keys and the numbers.
- **Off**: each part moves alone.

### Shape

**Shape of the cover** shows when you select the cover: **Straight**, **Rounded**, **Disc** or **Image**.
Refer to [Shape of the cover](#shape-of-the-cover).

### Logos on the spine, on the label or on the disc

This table shows when you select the spine, or the cover of a cartridge or a disc.

| Field | Meaning |
|---|---|
| **Max W**, **Max H** | Largest width and height of the logo |
| **X** | Distance from the left side to the center of the logo. Only on a label or a disc |
| **Y** | Distance from the top to the center of the logo |
| **Rotate** | Angle in degrees |
| **Logo opacity (0–1)** | Strength of the three logos on a spine. 0 is not visible, and 1 is fully visible |

These values are for the flat spine or the flat label, before the perspective.

### Render settings

These are the default values of the profile. The **Control** tab uses them when an option is on **auto**.

| Field | Meaning | Default |
|---|---|---|
| **Spine source** | The part of the cover that the spine shows: `left`, `right` or `center` | `left` |
| **Cover fit** | For covers with a different shape. `stretch` fills the front, `fit` shows the full cover with bars, `crop` cuts the edges | `stretch` |
| **Spine fraction (0–1)** | Width of the part of the cover for the spine. 0.2 is 20 % | 0.2 |
| **Cover aspect (W ÷ H)** | Width of the real cover divided by its height. **Check covers** uses it to find covers with a wrong shape | The shape of the cover part |
| **Real height (mm)** | Height of the real box, cartridge or disc. A mix uses it to keep the proportions of the pieces | Empty: the piece fills its area |
| **Spine color (#rrggbb)** | One plain color for the spine. Empty: the blurred cover | Empty |
| **Plastic (#rrggbb)** | Color of the plastic, for a gray template. Refer to [Color of the plastic](#10-color-of-the-plastic). Empty: the colors of the picture | Empty |
| **Spine darken (0–255)** | Dark layer on the blurred cover. 0 is no layer, and 255 is black | 180 |

### JSON preview

The contents of `profile.json`, exactly as box3d writes it. You cannot change the text here.

---

## 8. Keyboard and mouse

| Action | Control |
|---|---|
| Select a part | Click it |
| Move a part or a corner | Drag it |
| Select a corner | Click its square. To select the full part again, click its middle |
| Move the selected part or corner 1 pixel | Arrow keys |
| Move the selected part or corner 10 pixels | Shift + arrow keys |
| Zoom | Mouse wheel |
| Move the view | Space + drag, or drag with the middle button |
| Remove the selected cover or spine | Delete or Backspace |
| Undo | Ctrl+Z |
| Redo | Ctrl+Y or Ctrl+Shift+Z |

For the arrow keys and Delete, first click the part or its name in the list.

---

## 9. Questions that box3d asks

**Save the changes?** You open or start a different profile, or you close the window, and the changes are not saved.

![The question: Save the changes?](images/gui-question.webp)

| Button | Function |
|---|---|
| **Save** | Saves the profile, then continues |
| **Don't save** | Continues without the changes |
| **Cancel** | Goes back to the profile |

**Replace?** You save a new profile, and a profile with this name exists. If you click **Yes**, the old one is lost.

If you change an included profile, a new version of box3d does not replace it. For a new design, use a new name.

---

## 10. Color of the plastic

For a plastic case, make a gray template. box3d then paints it with the color in **Plastic**. Thus one picture is
sufficient for all colors.

- Draw the plain plastic in the gray `#a0a0a0`. Draw the shadows darker, and the lit edges lighter.
- Put the reflections in a second picture, `light.png`: white on black, with the size of the template. If the size is
  different, box3d does not use it.
  They stay white on all colors. This picture is optional.
- Copy `light.png` to the folder of the profile. The Designer keeps it.

If your picture has its own colors, leave **Plastic** empty.
In the **Control** tab, the user can then change the colors with **RGB tint**.

---

## 11. Share a profile

A profile is one folder with all its files. To share it, send the folder.

1. Copy the folder to `profiles/boxes/`, `profiles/cartridges/` or `profiles/discs/`.
2. In the **Control** tab, click **Change**, then **↻ Reload**.

**Export JSON…** writes only the numbers. It is useful when the other person has the same picture.

Before you share a profile, make sure that you can share its picture and its logos.

---

## 12. Find the cause of a problem

| Problem | Cause and solution |
|---|---|
| The cover is not visible | The front of the picture is white or opaque. Make it transparent or black |
| "two corners of the cover are in the wrong place" | Two corners changed places. Click **Undo**, or put each corner in its place |
| There is a thin gap at the edge | Click the corner and use the arrow keys. Put it a little below the frame |
| "A 3D box needs a spine" | Click **+ Spine**. For a design without a spine, start a new **Cartridge** or **Disc** |
| "Load the template image first" | Click **Load image…** |
| "already has this name" | A profile of a different type has the name. Use a different name |
| "is not a number" | A field contains text. Enter a number |
| The game logo is not on the finished pictures | The marquee and the cover must have the same file name |
| The color in **Plastic** looks wrong | The template is not neutral gray. Refer to [Color of the plastic](#10-color-of-the-plastic) |
| The profile is not in the list | Enter `box3d profiles validate`. The message shows the cause |
