# Release notes

Every change gets a new version, even if the program itself is not touched.

## 1.0.8 - December 29, 2026

- If `FABPACK.INI` is missing, fabpack now makes one and tells you what to edit. Until the two
  paths are set, it says so in a pop-up each time it starts. Before, pressing Run hid the reason.
- A wrong or empty `ORCAD` folder is now named in the message, instead of showing a blank list.
- The window and messages now say **Project** instead of Job, the same as OrCAD.
- Every capacitor in `JCL-Master.xlsx` can now be written two ways, such as `0.1` or `100n`. The
  parts are the same, and each one has two rows.
- Six footprints in `JCL-Master.xlsx` have new, shorter names. **If your board uses an old name,
  add a line for it under `[RENAME]` in `FABPACK.INI`,** such as `SMD-4P = SMDIP4`:

  | Part | Old name | New name |
  |---|---|---|
  | TPS5430DDAR | `SOIC-8-EP` | `SOIC8EP` |
  | LTV-217-B-G | `SOP-4-175mil` | `SOP4P127` |
  | LTV-817S-TA1-C | `SMD-4P` | `SMDIP4` |
  | X49SM8MSD2SC | `HC-49S-SMD` | `HC49SMD` |
  | TS-1088-AR02016 | `SMD 4x3mm` | `SW4X3` |
  | TS-1187A-B-A-B | `SMD-4P 5.1x5.1mm` | `SW5X5` |

- Added this file.

## 1.0.7 - December 27, 2026

- First public release.
