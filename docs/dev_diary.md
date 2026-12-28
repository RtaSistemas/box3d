# Engineering notes

These are the lessons from the development of box3d. They help you to prevent the same errors.
[ADR](adr_log.md) records contain the decisions.

---

## Measure before you make code faster

The first idea was that the perspective was slow. The measurements showed different causes: copies of images in
memory, and a temporary file for each spine. Later, the shadow was slow because the blur used the full image.
Now the blur uses only the part near the ground, at a smaller size.

The same method made the labels of cartridges and discs faster: `soft_blur()` blurs a small copy, and the difference is not visible.
The reflection moves only the rows near the ground. To read the alpha channel, use `alpha_bytes()`: `export_pixels()`
of Wand makes a Python list with millions of numbers, and the other threads wait for it.

---

## Resize an image one time only

The first versions resized the cover to the size of the front. Then they applied the perspective.
Each step removed details, and a sharpness filter tried to correct this. The filter made bright lines on the edges.
Now ImageMagick applies the perspective to the initial cover, and no filter is necessary.

---

## Compare with a good reference

A result can look good and be wrong. A box at four times the size, made smaller, is a good reference.
With this method, the project found that the linear light blend and the sharpness filter decreased the quality.

---

## ImageMagick 6 and 7 are different

- `screen` gives different results on transparent pixels. Thus `screen_over()` sets the alpha itself.
- ImageMagick 7 ignores the name of a filter in a perspective. Thus `perspective.py` gives the values of the filter.
- `copy_opacity` has different names.

Do the full tests on the two versions after a change in `engine/`.

---

## ImageMagick and threads

ImageMagick crashes if the number of its threads changes during an operation. The batch, the preview and the
pictures of the profiles can run at the same time in the window. `_share_cpu()` in `core/pipeline.py` prevents
this crash.

Python stops daemon threads at the end of the program. If such a thread is in ImageMagick, the program crashes.
Thus these threads are not daemon threads.

---

## Do not let ImageMagick find the format

A file with the name `cover.png` can contain a script. ImageMagick examines the contents and can run it.
box3d reads the first bytes and names the decoder. The tests contain such files.

---

## The perspective hides the real proportions

The front of a box in perspective is narrower than the real cover. The first `crop` function used the size on the
screen, and it removed 21 % of a correct DVD cover. Thus a profile has `cover_aspect`, the real proportion.

---

## Do not replace the work of the user

- box3d writes a `.tmp` file and renames it. A crash cannot leave a damaged box.
- The output folder cannot be in the folder with the covers. A box replaced a cover before this rule.
- The same is true for the marquees, the labels and the screenshots. The first correction compared only the names of the
  folders, and a subfolder or a link was sufficient to go around it. Compare the real folders.
- An update replaces only the profiles that the user did not change. box3d compares their hashes.

---

## A finished picture has more than one source

`--skip-existing` compared only the date of the cover. A new marquee thus had no effect, and the user had to make
all pictures again. Each class now gives the full list of its files in `_sources()`.

---

## A key goes to the widget with the focus

The questions of the window did not receive Enter and Escape. `CTkFrame.bind()` binds the keys to an inner part that never
has the focus. `Question` uses the function of Tk. The tests press the real keys, and thus found the cause.

---

## Two tools for one task become different

This occurred two times. With two image engines, the result was different on each computer
([ADR-010](adr_log.md#adr-010-imagemagick-is-the-only-image-engine)). With two graphical interfaces, one always had
fewer functions ([ADR-011](adr_log.md#adr-011-one-graphical-interface)).

---

## Remove what you do not use

The parameter `temp_dir` stayed in the code after the last temporary file. New readers thought that it had a
function. The last mention is gone now.
