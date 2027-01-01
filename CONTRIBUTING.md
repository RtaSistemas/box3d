# Contributing

Thank you for your help. This document tells you how to change box3d and how to do the tests.

---

## Prepare your computer

1. Install Python 3.11 or newer, and ImageMagick 6.9 or 7. Refer to the [README](README.md#installation-from-the-source-code).
2. Install box3d with the tools for the tests:

   ```bash
   pip install -e ".[dev,gui]"
   ```

---

## Do the tests

| Command | Function |
|---|---|
| `pytest tests/test_v2.py` | Engine, pipeline, command line. Always do these tests |
| `pytest tests/visual` | Compares eight boxes with their reference pictures |
| `pytest tests/test_mix.py` | The mixes: engine, pipeline and command line |
| `pytest tests/test_subfolder.py` | One subfolder: pictures of it only, and its archive |
| `pytest tests/test_prepare.py` | The images of the user: WebP, crop, and what must not change |
| `pytest tests/test_gamepad.py` | The pictures of the controls: drawings, setups file, engine, pipeline and command line |
| `pytest tests/test_docs.py` | The documents: options, links and pictures |
| `pytest tests/test_colors.py` | The colors of the window: their contrast, and that all of them are in `gui/constants.py` |
| `xvfb-run -a pytest tests/test_gui.py` | The window. On a computer with a display, `xvfb-run` is not necessary |
| `./test_cli_variations.sh` | Starts the command line as a user does |
| `python tests/run_visual_tests.py --open` | Makes a page with all profiles and options. Examine the pictures yourself |

GitHub does the pytest tests with Python 3.11, 3.12 and 3.13 for each pull request.

If you change the output on purpose:

1. Do the visual tests before the change. They must pass.
2. Make the change.
3. Make the new reference pictures: `python tests/visual/generate_baselines.py --force`.
4. Examine the new pictures.
5. Make the documentation pictures again: `python tools/make_doc_images.py`.

This tool does not make the pictures of the window (`docs/images/gui-*.webp`). If you change the window, make these
pictures again by hand, with the pictures of the project (`docs/samples/`).

---

## Rules for the code

[ARCHITECTURE.md](ARCHITECTURE.md) shows how the code operates. These rules are the most important:

- `engine/` only draws. It does not read or write files. The one exception is the font file.
- `core/pipeline.py` is the only module that reads and writes image files.
- ImageMagick does all image work. Do not add a second library. Refer to [ADR-010](docs/adr_log.md).
- Use only functions that give the same result in ImageMagick 6 and 7.
- Do not increase the limit of 8192 pixels.
- Do not let ImageMagick select the file format. Refer to `_safe_open()`.
- Use type hints. Use the style of the code near your change.
- Write a test for each correction.

A new profile does not need code. Put it in `profiles/boxes/`, `profiles/cartridges/` or `profiles/discs/`. Refer to the [profile guide](docs/profiles.md).
Do not send company logos or pictures that you do not own.

---

## Rules for the documents

The documents use Simplified Technical English (ASD-STE100) as their guide. Try to obey these rules:

- Write one instruction in each sentence.
- Use a maximum of 20 words in an instruction and 25 words in other sentences.
- Use the active voice and the simple present tense.
- Use one word for one thing. The [user guide](docs/user-guide.md#1-words-in-this-guide) has the list.
- Do not use idioms or long groups of nouns.

`tests/test_docs.py` makes sure that the documents contain all options. It also examines the links and the pictures.

---

## Make a release

1. Change the version in `core/version.py`, `pyproject.toml` and `CLAUDE.md`.
2. In `CHANGELOG.md`, change `[Unreleased]` to the new version and add the date.
3. Merge the change into `main`. Make sure that all tests pass.
4. Make a release on GitHub with a tag that starts with `v`, for example `v3.2.0_box3d`.

```mermaid
flowchart LR
    A["Tag v*"] --> B["All tests"]
    B --> C[Windows executables]
    B --> D[Linux executables]
    C --> E["Render one cover.<br/>Open the window (Windows)"]
    D --> E
    E --> F["Add the four files to the release"]
```

If one step fails, GitHub adds no files to the release.

---

## More information

- [Decisions](docs/adr_log.md): why the program is as it is
- [Engineering notes](docs/dev_diary.md): lessons from the development
- [History](docs/sprint_log.md): the main steps of the project
