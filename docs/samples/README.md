# Samples

These files are for tests of box3d and for the pictures in the documents. The games are not real.

- **Box3D** is the original art of the project, enlarged and cleaned with Real-ESRGAN.
- **Iron Lion**, **Iron Lion II** and **Iron Lion III** are an invented series. The pictures are made with an AI image
  model (DreamShaper XL), then enlarged with Real-ESRGAN. The titles are drawn in SVG with the font Russo One.

| Folder | Contents |
|---|---|
| `covers/` | Covers for most of the boxes |
| `covers-wide/` | Covers for the wide boxes, for example `snes` |
| `labels/` | Labels for the wide cartridges |
| `discs/` | Art for the discs |
| `marquees/` | Logos of the games |
| `screenshots/` | A screenshot for a mix |

To try them, start this command in the folder of the project:

```bash
box3d render --profile megadrive --input docs/samples/covers --marquees-dir docs/samples/marquees
```
