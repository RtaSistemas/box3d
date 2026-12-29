# Samples

These files are for tests of box3d and for the pictures in the documents. The games are not real.

- **Box3D** is the art of the project. The lion and the background are made with an AI image model from the original
  art, then enlarged with Real-ESRGAN. The cube, the moon and the logos are vector drawings.
- **Iron Lion**, **Iron Lion II** and **Iron Lion III** are an invented series. The pictures are made with an AI image
  model (DreamShaper XL), then enlarged with Real-ESRGAN. The titles are drawn in SVG with the font Russo One.

| Folder | Contents |
|---|---|
| `covers/` | Covers for most of the boxes |
| `covers-wide/` | Covers for the wide boxes, for example `snes` |
| `labels/` | Labels for the wide cartridges |
| `discs/` | Art for the discs |
| `marquees/` | Logos of the games |
| `screenshots/` | Screenshots for the mixes, made from the earlier covers |
| `logos/` | `cube`: the icon of box3d, for the top and the bottom of a spine. `emblem`: the large logo |
| `original/` | The first cover, marquee and emblem of box3d. The tests use the same files |

To try them, start this command in the folder of the project:

```bash
box3d render --profile megadrive --input docs/samples/covers --marquees-dir docs/samples/marquees
```
