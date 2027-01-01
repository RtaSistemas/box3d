# History

This document shows the main steps of the project. The [changelog](../CHANGELOG.md) contains the details.

```mermaid
timeline
    title box3d
    2026-01 to 02 : Plugin profiles
                  : 8192 px limit
                  : No temporary files
    2026-03 : Version 2.0
            : Standalone executables
            : Progress reports
            : Web interface
    2026-04 : Version 2.1 and 3.0
            : Desktop window
            : Designer
    2026-06 : Version 3.0.7
            : Options for spine and logos
    2026-12 : ImageMagick only
            : 14 profiles
            : New window
            : Web interface removed
            : Cartridges
            : Color of the plastic
            : Discs
            : New drawings of mvs and arcade
            : Mixes
            : Real spines
            : Version 3.0.10 and 3.1.0
            : Pictures of the controls
            : Version 3.1.1
            : Archive of a subfolder
            : Setups for arcade games
            : Version 3.2.0
            : Shapes and exact corners in the Designer
            : Smaller images of the user
            : Version 3.3.0
    2027-01 : One look for box3d, EmuPipeline and ESTh
            : Version 3.4.0
```

| Step | Result |
|---|---|
| Sprint 1 to 3 | New structure with three layers, profiles as folders, all images in memory |
| Sprint 4 | Size limit for logos |
| Sprint 5 | Standalone executables, first start, circuit breaker, `profiles validate` |
| Sprint 5.1 | Fallback logo, profiles next to the executable, `instructions.txt` |
| Batch performance | `--workers auto` |
| API foundation | `on_progress` and `RenderSummary` |
| Web interface | Server, page and tests. Removed in 2026-12 ([ADR-011](adr_log.md#adr-011-one-graphical-interface)) |
| Desktop window | Control and Designer tabs, settings that stay, text size |
| Audit | Atomic writes, stop during a render, stronger tests |
| ImageMagick | One image engine, better quality ([ADR-010](adr_log.md#adr-010-imagemagick-is-the-only-image-engine)) |
| Profiles | Twelve new drawings, plain spines, cover proportions |
| New functions | Shadow, reflection, spine title, names lists, cover check, test of one cover |
| New window | Preview of the finished box, list of covers, logos in the profile, new Designer |
| Public release | Review of the code, new documents with pictures and diagrams |
| Cartridges | Ten drawings, real labels, one type for each profile ([ADR-013](adr_log.md#adr-013-each-profile-has-one-type)) |
| Color of the plastic | One neutral drawing for all colors ([ADR-014](adr_log.md#adr-014-the-color-of-the-plastic-is-in-the-profile)) |
| Discs | Three drawings and the real art of a disc ([ADR-015](adr_log.md#adr-015-discs-are-the-third-type-of-profile)) |
| `mvs` and `arcade` | New drawings with the size and the plastic of the other cases |
| Mixes | One picture with all the pieces of a game ([ADR-017](adr_log.md#adr-017-a-mix-uses-the-finished-pieces)) |
| Real spines | A box can show the picture of its real spine ([ADR-018](adr_log.md#adr-018-a-box-can-have-a-real-spine)) |
| Real proportions | A mix and the documents show the pieces at their real sizes |
| Gamepad | One picture with the action of each button ([ADR-020](adr_log.md#adr-020-a-setup-belongs-to-the-position-of-a-button)) |
| Safe files | A question before new pictures replace files of the user ([ADR-022](adr_log.md#adr-022-ask-before-a-picture-replaces-a-file-of-the-user)). `--skip-existing` looks at all files in a picture |
| One cover | The button **Render this cover** |
| Subfolders | Pictures of one subfolder only, and its archive ([ADR-024](adr_log.md#adr-024-archive-a-subfolder-and-delete-only-what-is-safe)) |
| Setups for arcade games | Finished files for seven systems |
| Images of the user | Conversion to WebP and one crop for a folder ([ADR-026](adr_log.md#adr-026-box3d-can-replace-the-images-of-the-user)) |
