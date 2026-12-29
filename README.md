# fabpack

Turns a finished board from **DOS OrCAD PCB386+** into everything JLCPCB needs
to make and assemble it, in one step:

- `<project>.zip`: the Gerbers and drill file, renamed and fixed
- `<project>-bom.csv`: the parts list, with JLCPCB part numbers
- `<project>-cpl.csv`: where each part goes and which way it faces

It is one Python file and needs nothing else installed. It works on Windows and
Linux.

<img src="images/window.png" width="700" alt="The fabpack window">

## What is in the package

| File | What it is |
|---|---|
| `fabpack.py` | The program |
| `FABPACK.INI` | Your settings: folders, Gerber names, rotations, footprint names |
| `JCL-Master.xlsx` | The parts list: every JLCPCB Basic part, with its number |
| `FABPACK.PFG` | Plot setup for PCB386+. Makes all the Gerbers at once |
| `RELEASE-NOTES.md` | What changed in each version |
| `COPYING.TXT` | The license |

## Quick start

You do this once.

1. Install Python 3.8 or later from [python.org](https://www.python.org/downloads/). On
   Linux you may also need tkinter for the window (`sudo apt install python3-tk`).
2. Make a folder for fabpack. Put `fabpack.py`, `FABPACK.INI` and `JCL-Master.xlsx` in it.
3. Make a fabrication folder, where the finished packages will go. Each project gets its own
   folder in it.
4. Open `FABPACK.INI` in Notepad. Under `[PATHS]`, replace the `...` on two lines with your
   own paths:

   ```
   ORCAD  = ...\ORCAD
   OUTPUT = ...
   ```

   - `ORCAD` is the folder that holds your OrCAD projects.
   - `OUTPUT` is your fabrication folder.

   Until both are set, fabpack tells you so each time it starts. If `FABPACK.INI` is missing, it
   makes a new one for you to edit.

5. **JLCPCB requires an outline layer on every board.** Anything on any layer that falls outside
   the outline will make the fabrication incorrect. See
   [BLOCK: when parts are off their pads](#block-when-parts-are-off-their-pads).

**Leave everything else in `FABPACK.INI` alone until you need it.**

**Finding your ORCAD path.** Look for `SET ORCADPROJ=` in `AUTOEXEC.BAT`, or in the
`[autoexec]` section of your DOSBox-X configuration. That is a DOS path, and fabpack needs
the Windows one. In DOSBox-X, `C:` is really a Windows folder, and the `MOUNT C` line says
which one. Put that folder in place of `C:`. For example:

| | |
|---|---|
| DOSBox-X has | `MOUNT C C:\VCAD` |
| OrCAD has | `SET ORCADPROJ=c:\cad\drived\ORCAD\` |
| `FABPACK.INI` gets | `ORCAD  = C:\VCAD\cad\drived\ORCAD` |

## Making the files in OrCAD

fabpack needs four things from OrCAD: the Gerbers, the drill file, the `.LOC` and
the `.BOM`. OrCAD puts them all in the project folder, which is where fabpack looks.

**`SC01-INF` in the pictures is just an example project name.** Yours will show there instead.
OrCAD ESP maintains the project name and fills in the file names, so leave those as they are.

For the last three:

- **To set it up:** click the button once, scroll to **Local Configuration**, and click twice.
- **To run it:** click the button twice. **Execute** is at the top of the menu, so there is
  nothing to scroll to.

<img src="images/module-menu.png" width="360" alt="The menu on each button">

### Gerbers

`FABPACK.PFG` is a plot setup with a page for every Gerber fabpack uses, already named the
way fabpack expects.

**The first time**

1. Copy `FABPACK.PFG` to the root of your DOSBox-X drive.
2. In the layout editor, press **g** then **t** (Prin**t**ing and Plo**tt**ing).

   <img src="images/plot-menu.png" width="300" alt="The menu">

3. Click **Load**, then **Browse**.

   <img src="images/plot-load.png" width="600" alt="Load Setup from File">

4. Under **Directory**, click `..` until you are at the root, and select `fabpack.pfg`.

   <img src="images/plot-browse.png" width="600" alt="Browsing for the file">

5. Click **OK** until the Printing and Plotting page is back.

   <img src="images/plot-page.png" width="600" alt="Printing and Plotting">

6. Click **Save**, turn on **Write File as a Template to the Template Directory**, and
   click **OK**. Now you can load it for any board without going back to the root.

   <img src="images/plot-save.png" width="600" alt="Save Setup to File">

7. Click **Save** again. The template box is already off. Change the name to
   `<project>.pfg` and click **OK**.
8. Click **Begin All**. All 15 Gerbers are made at once.

**After that**

- **Same board:** press **g** then **t** and click **Load**. OrCAD has already filled in
  the name, so click **OK**, then **Begin All**.
- **New board:** click **Load**, turn on **Load File From The Template Directory**, and
  pick `fabpack.pfg`. Then do steps 7 and 8.
- **Copied project:** nothing to set up. When you copy `PROJ1` to `PROJ2`, OrCAD makes
  `PROJ2.PFG` for you.

Leave **Load Only Those Copper Layers Which Are Enabled** off. Blank inner layers do no
harm, because fabpack leaves them out.

### Drill file

In **PC Board Layout Tools**, use **Create NC Drill File**.

<img src="images/pcb-tools.png" width="700" alt="PC Board Layout Tools">

<img src="images/drill-settings.png" width="600" alt="Drill settings">

| Setting | |
|---|---|
| Create drill files for the entire design | On |
| Excellon decimal | On |
| **Mirror about the X axis** | **On. Without it the holes are upside down against the Gerbers** |
| Mirror about the Y axis | Off |
| Add offsets | Off |
| Report all dimensions and positions in millimeters | Off |

The Destination box says `<project>.NCD`, but with that first box turned on, OrCAD
ignores that and writes **`0_15.NCD`**. That is the file fabpack looks for. Don't
rename it.

### .LOC, the part positions

In **PC Board Layout Tools**, use **Module Report**.

<img src="images/loc-settings.png" width="600" alt=".LOC settings">

| Setting | |
|---|---|
| Report all modules in source file | On |
| Report anchor point coordinates | On |
| **Report all dimensions and positions in millimeters** | **On** (the opposite of the drill file) |
| **Add offsets** | **Off.** fabpack does the math |
| Add the RotationAngleDelta | Off |

### .BOM, the parts list

In **Schematic Design Tools**, click any button once, scroll to **Configure Schematic
Tools**, and click twice.

<img src="images/bom-tools.png" width="700" alt="Schematic Design Tools">

**This assumes your footprint names are in field 1 of each part.** If you keep them in
another field, use that number in place of the `1`. Not sure which field? It is the same one
as **Module Value Combine** under **Create Netlist**, on the same screen.

Under **Create Bill of Materials**, set **Part Value Combine** to `V ; 1`:

<img src="images/bom-combine.png" width="600" alt="Part Value Combine">

| | |
|---|---|
| `V` | The part's value |
| `;` | The separator, with a space on each side. **Required** |
| `1` | Field 1, which holds the footprint name |

Then use **Create Bill of Materials**, with these settings:

<img src="images/bom-settings.png" width="600" alt=".BOM settings">

## Running fabpack

Double-click `fabpack.py`, or type `python fabpack.py`. **Double-click a project to run it,** or
pick it and click **Run**.

The list starts sorted by folder date, newest first, so the board you're working on is usually
at the top. Click a heading to sort by it, or type in the Project box to shorten the list.

To run one project with no window: `python fabpack.py MYBOARD`

**Fix copies when zipping** rewrites OrCAD's old-style Gerbers to today's rules as they
go into the zip, without moving or resizing anything. Leave it on. **Fix files in
project folder** does the same to the files in the project folder itself, and overwrites them.

### Reading the report

Black is information. **Red needs a look.**

| Message | What it means |
|---|---|
| no C number | Not in the parts list. Fine for parts you solder yourself |
| files not copied | Gerbers in the folder that fabpack doesn't use |
| unused inner layers, not sent | They have only pads and vias |
| in BOM, no location (red) | On the schematic but not on the board. It won't be placed |
| in .LOC, not in BOM (red) | On the board but not in the parts list |
| outside the outline (red) | The part is off the board |
| ODD NUMBER OF LAYERS DEFINED (red) | See below |
| CHECK (red) | Something doesn't agree. The rest of the line says what |

If something is badly wrong, fabpack stops, says why, and writes nothing.

### Then, at JLCPCB

Upload the zip, turn on PCB assembly, and give it the BOM and CPL files. **Always look
at the placement preview before you order.** Check that every part is on its pads and
that pin 1 is where it belongs.

## BLOCK: when parts are off their pads

**Why.** OrCAD positions the Gerbers by the full extent of *everything* on the board, on
every layer, even layers you don't plot. fabpack can only see what is plotted. If
something sticks out past the outline and isn't plotted, such as a note on ECO 2, the
Gerbers shift and fabpack has no way to know.

**Symptoms.** The board looks fine, but in the JLCPCB preview the parts are all off
their pads by the same amount, up or down. Their angles, and their positions left to
right, are still correct. On one of our boards a single line of ECO 2 text moved every
part 6.71 mm.

**Fix.** On ECO 2, draw a box around everything on the board, notes included.
`FABPACK.PFG` already plots it as `BLOCK.GBR`. fabpack uses it to line things up, and
never sends it to JLCPCB.

**When you don't need it.** If nothing sticks out past the outline.

fabpack also checks the parts against their pads. If the pads clearly disagree, it goes by
the pads and adds a red CHECK. With only a few parts it may not be able to tell, so the box
is the sure way.

## Inner layers

`FABPACK.PFG` plots four inner layers, `1-INNER.GBR` to `4-INNER.GBR`, which is enough for a
6-layer board. A layer counts as used if it has tracks or copper fill. Unused ones are left
out, so the same setup works for 2, 4 and 6 layers.

- Use them in order, starting with 1.
- Boards are made with an even number of layers. If yours is odd, fabpack adds a blank one and
  tells you in red. **Check that it isn't a plane that was plotted without its copper pour.**

## The parts list: JCL-Master.xlsx

This is where fabpack gets the JLCPCB part numbers. **It has every JLCPCB Basic part as of
December 25, 2026**, and one Preferred part. JLCPCB changes its list from time to time, so check
your parts when you order.

**How it matches.** fabpack looks for a row with the same **value** and the same **footprint** as
your part. **Both must match exactly**, or the part shows up as "no C number":

| Your part | In the list | |
|---|---|---|
| `0.1` / `C0805` | `0.1` / `C0805` | Match |
| `0.1uF` / `C0805` | `0.1` / `C0805` | No match: different value |
| `0.1` / `C1210` | `0.1` / `C0805` | No match: different footprint |

Only capital letters and spaces are ignored, except that `10m` and `10M` are different. The
footprint is compared after any rename.

**How the values are written.** Resistors are like `4.7k`. Every capacitor is in the list twice,
so you can write it either way:

| In µF | With p, n or u |
|---|---|
| `10 pF` | `10p` |
| `0.1` | `100n` |
| `4.7` | `4.7u` |
| `0.1 50V` | `100n 50V` |

**Adding your own parts.** Add a row with the value, the footprint and the JLCPCB part number.
Write the value exactly as it is in your schematic. The other columns are only for you.

**One part, more than one way to write it.** If you write a value some other way, give it its own
row with the same part number. Then either one matches:

| Value | Footprint | PN |
|---|---|---|
| `0.1` | `C0805` | C49678 |
| `0.1uF` | `C0805` | C49678 |

**Two different parts with the same value** need different values, such as `10` and `10 50V`.

## Rotations and renames

fabpack can do two things to a part, always in this order:

1. **Rotate** it, going by the OrCAD footprint name
2. **Rename** the footprint

For example, `SO-8` first gets 270 degrees added, and then becomes `SOIC8`. Both use the OrCAD
name, so in both lists it goes on the left. A rotation listed under `SOIC8` would do nothing to
an `SO-8`.

### Rotations

JLCPCB has its own idea of which way each part faces. If a part is turned the wrong way in the
preview, add its footprint under `[ROTATE PERSONAL]` in `FABPACK.INI`, with the degrees to add,
counterclockwise:

```
SO-8 = 270
```

You only do this once for each footprint.

### Renames

A non-standard footprint name makes it difficult for the JLCPCB parts selector to find the correct
part. Rename can be used to map your footprint names to standard ones. **Note: rotate is done
before rename.**

The footprint itself is fine, only the name is different, and changing it in OrCAD means changing
the library and every board that uses it.

Fix it here instead. Under `[RENAME]` in `FABPACK.INI`, put the non-standard name on the left and
the standard one on the right:

```
DO-214AC = SMA
MLC1206  = C1206
```

fabpack puts the standard name in the BOM and uses it to find the part number. Nothing changes in
OrCAD.

**Don't rename footprints in the schematic of a board that is already laid out.** fabpack gets the
footprint name from the BOM, so it would use the new name's rotation on the old footprint, and
the part would go out turned wrong with no warning.

## When something goes wrong

| What you see | Usual cause |
|---|---|
| Every part is off by the same amount, up or down | Something sticks out past the outline. See BLOCK |
| Holes are upside down against the pads | Mirror about the X axis was off |
| Part positions stop the run | The `.LOC` has offsets, or is from another board |
| The `.LOC` looks like it is in inches | Turn on millimeters in Module Report |
| BOM line has no footprint | Part Value Combine isn't `V ; 1` |
| Every part has no C number | `JCL-Master.xlsx` isn't in the same folder as `fabpack.py` |
| A file is empty or cut off | Make it again in OrCAD |
| Cannot replace a file | It is open in Excel. Close it and run again |

## Limits

- Every part is listed as being on the top. The `.LOC` doesn't say which side it is on.
- Drilled slots haven't been tested.
- 4-layer boards have passed JLCPCB's design check, but none has been built yet.

## License

Copyright 2026 Michael A. Solis. Written with Claude, by Anthropic.

fabpack is free software under the GNU General Public License, version 2 or later. See
`COPYING.TXT`. It comes with **no warranty**. Check your files before you order.

fabpack is not connected with or endorsed by OrCAD or JLCPCB. Their names belong to their
owners.
