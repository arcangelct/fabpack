#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
#
# FABPACK
# Copyright 2026 Michael A. Solis. Written with Claude.
#
# This program is free software; you can redistribute it and/or modify it under
# the terms of the GNU General Public License as published by the Free Software
# Foundation; either version 2 of the License, or (at your option) any later
# version.
#
# This program is distributed in the hope that it will be useful, but WITHOUT
# ANY WARRANTY; without even the implied warranty of MERCHANTABILITY or FITNESS
# FOR A PARTICULAR PURPOSE. See the GNU General Public License for more
# details.
#
# You should have received a copy of the license with this program, in
# COPYING.TXT. If not, see <https://www.gnu.org/licenses/>.
"""FABPACK - DOS OrCAD PCB386+ board to JLCPCB package, in one step.

    python fabpack.py            opens a window to pick the project
    python fabpack.py SC01-INF   runs that project, no window

Your settings are in FABPACK.INI, which must be in the same folder as this
file: paths, Gerber names, rotations and footprint names. Nothing in here
needs to be changed.

OrCAD's Gerber and drill files are in a style that is out of date. They can be
fixed, which rewrites them to today's rules without moving or resizing
anything: the copies going into the zip, or the files in the project folder.

Needs Python 3.8 or later and nothing else, on Windows or Linux. The window
uses tkinter, which some Linux systems leave out (Debian and Ubuntu: sudo apt
install python3-tk). Without it, the project is picked in the command window.

Reads   <ORCAD>/<project>/     Gerbers, drill, <project>.BOM, <project>.LOC
        <MASTER>           value, footprint, JLCPCB part number
Writes  <OUTPUT>/<project>/    <project>.zip, <project>-bom.csv,
                               <project>-cpl.csv

Export the .LOC in mm with no offsets. OrCAD measures its Y down from the top,
and flips the Gerbers top to bottom. JLCPCB places parts in the Gerbers' own
coordinates, so each part goes to
    X,  bottom + top - Y
where bottom and top are the edges of everything on the board, on every layer,
plotted or not. Usually that is the board outline (GKO). If something sticks
out past it, draw a box around it all on ECO 2 and plot that as BLOCK.GBR: it
is used in place of the outline, and is not sent. Either way the result is
checked against the pads. If the pads clearly say otherwise, they are right.
The .LOC does not say which side a part is on, so every part is listed as Top.
"""
import csv
import math
import os
import re
import sys
import time
import traceback
import zipfile
from bisect import bisect_left, bisect_right
from collections import defaultdict
from pathlib import Path
from xml.etree import ElementTree

VERSION = "1.0.8"  # shown on every run
PROGRAM = Path(__file__).resolve().parent
SETTINGS = PROGRAM / "FABPACK.INI"


class Stop(Exception):
    """Something is wrong enough that no package should be written."""


# ----------------------------------------------------------------- settings
class Settings:
    """FABPACK.INI, checked. Read again for every run."""

    SECTIONS = ("PATHS", "OPTIONS", "GERBERS", "ROTATE TOP 100",
                "ROTATE PERSONAL", "RENAME")

    def __init__(self, path=SETTINGS):
        if not path.is_file():
            old = path.with_suffix(".TXT")
            if old.is_file():
                raise Stop(f"No {path.name} found in {path.parent}\nRename "
                           f"{old.name} to {path.name}, that is its new name.")
            try:
                path.write_bytes(NEW_INI.replace("\n", "\r\n").encode())
            except OSError as e:
                raise Stop(f"No {path.name} found in {path.parent}, and it "
                           f"cannot be created: {e.strerror}") from None
            raise Stop(f"No {path.name} found, created in {path.parent}\n\n"
                       + to_do(["ORCAD", "OUTPUT"]))
        self.gerbers = {}      # OrCAD file name -> extension in the zip
        self.optional = set()  # zipped if there, no complaint if not
        self.skip = set()      # known extras, not copied
        self.inner = None      # (file name, extension), ? is the number
        self.block = None      # box around everything, used but not sent
        self.rotate = {}       # OrCAD footprint name -> degrees to add
        self.rename = {}       # OrCAD footprint name -> name to use
        self.clean = True      # fix the files going into the zip
        paths = {}
        options = {}
        section = None
        raw = path.read_bytes()
        try:
            utf16 = raw[:2] in (b"\xff\xfe", b"\xfe\xff")
            text = raw.decode("utf-16" if utf16 else "utf-8-sig")
        except UnicodeDecodeError:  # saved as plain Windows text
            text = raw.decode("mbcs" if os.name == "nt" else "cp1252",
                              "replace")
        for number, line in enumerate(text.splitlines(), 1):
            self.where = f"{path.name} line {number}: {line.strip()}"
            quoted = re.match(r'[^#="]+=\s*"[^"]*"', line)
            line = (quoted[0] if quoted
                    else re.split(r"(?:^|\s)#", line)[0]).strip()
            if not line:
                continue
            if line.startswith("["):
                section = " ".join(line.strip("[] ").upper().split())
                if section not in self.SECTIONS:
                    self.bad("no such section")
                continue
            name, equals, value = (p.strip() for p in line.partition("="))
            if not section or not equals or not name or not value:
                self.bad("expected  name = value  under a [SECTION]")
            if section == "PATHS":
                self.add(paths, name, value)
            elif section == "OPTIONS":
                self.add(options, name, value)
                if name.upper() != "CLEAN" or value.lower() not in ("yes",
                                                                    "no"):
                    self.bad("expected  CLEAN = yes  or  CLEAN = no")
                self.clean = value.lower() == "yes"
            elif section == "GERBERS":
                self.add_gerber(name.upper(), value.upper())
            elif section == "RENAME":
                self.add(self.rename, name, value)
            elif re.fullmatch(r"\d+", value) and int(value) <= 360:
                self.add(self.rotate, name, int(value))
            else:
                self.bad("the rotation must be a number from 0 to 360")

        self.block = self.block or "BLOCK.GBR"

        # Paths: HERE is the base, and . is the folder this program is in
        def folder(value, base):
            return base / value.strip('"').replace("\\", "/")
        blank = [n for n, v in paths.items()
                 if "..." in re.split(r"[\\/]", v.strip('"'))]
        if blank:
            raise Stop(f"{path.name} needs to be initialized. It still has "
                       f"... on {' and '.join(blank)}.\n\n{to_do(blank)}")
        here = folder(paths.pop("HERE", "."), PROGRAM)
        for name in ("ORCAD", "OUTPUT", "MASTER"):
            if name not in paths:
                raise Stop(f"{path.name} has no {name} line under [PATHS]")
            value = re.sub(r"(?i)^\"?HERE(?:[\\/]+|$)", "", paths.pop(name))
            setattr(self, name.lower(), folder(value, here))
        if paths:
            raise Stop(f"{path.name}, [PATHS]: not known: {', '.join(paths)}")
        if "GKO" not in self.gerbers.values():
            raise Stop(f"{path.name}: no file under [GERBERS] is marked GKO, "
                       "the board outline")
        self.outline = next(n for n, e in self.gerbers.items() if e == "GKO")
        if self.outline in self.optional:
            raise Stop(f"{path.name}: the GKO file cannot be optional")

    def bad(self, why):
        raise Stop(f"{self.where}\n{why}")

    def add(self, table, name, value):
        if name.upper() in table:
            self.bad(f"{name} is already set further up")
        table[name.upper()] = value

    def add_gerber(self, name, value):
        ext, _, option = (p.strip() for p in value.partition(","))
        if option not in ("", "OPTIONAL"):
            self.bad("after the comma, only  optional  is allowed")
        if name in self.gerbers or name in self.skip:
            self.bad(f"{name} is already set further up")
        if ext == "BLOCK":
            if self.block:
                self.bad(f"{self.block} is already the block")
            self.block = name
        elif ext == "SKIP":
            self.skip.add(name)
        elif "?" in name or "?" in ext:
            if self.inner or name.count("?") != 1 or ext.count("?") != 1:
                self.bad("one line for the inner layers, with one ? on each "
                         "side")
            self.inner = (name, ext)
        elif ext in self.gerbers.values():
            self.bad(f"{ext} is already used further up")
        else:
            self.gerbers[name] = ext
            if option:
                self.optional.add(name)


def save_clean(on, path=SETTINGS):
    """Put the checkbox into FABPACK.INI. Only that one line changes."""
    raw = path.read_bytes()
    code = ("utf-16" if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else "latin-1")
    text = raw.decode(code)
    word = "yes" if on else "no"
    line = r"(?im)^([ \t]*CLEAN[ \t]*=[ \t]*)\w+"
    text, done = re.subn(line, rf"\g<1>{word}", text, count=1)
    if not done:
        text = text.rstrip() + f"\r\n\r\n[OPTIONS]\r\nCLEAN = {word}\r\n"
    path.write_bytes(text.encode(code))


def read_text(path):
    return path.read_text(encoding="latin-1").replace("\x1a", "")


# ------------------------------------------------------------------ parsing
def read_bom(text):
    """[{refs, qty, value, fp, pn}] - wrapped designator lines are joined."""
    items = []
    for line in text.splitlines():
        m = re.match(r"\s([\s\d]{16})(\S+)(.*)$", line)
        if not m:
            continue  # title block, headings, rules
        numbers, refs, rest = m[1].split(), m[2], m[3].strip()
        if not numbers:  # continuation of the line above
            if not items or rest:
                raise Stop(f"Cannot read this BOM line:\n  {line}")
            items[-1]["refs"] += refs
            continue
        part = [p.strip() for p in re.split(r"(?:^|\s);(?:\s|$)", rest)]
        if len(part) < 2 or not part[1]:
            raise Stop("BOM line has no footprint. The BOM must be made with "
                       f"'value ; footprint':\n  {line}")
        items.append(dict(refs=refs, qty=int(numbers[-1]), value=part[0],
                          fp=part[1], pn=part[2] if len(part) > 2 else ""))
    for it in items:
        it["refs"] = [r for r in it["refs"].split(",") if r]
    if not items:
        raise Stop("No parts found in the BOM")
    return items


def read_loc(text):
    """{designator: (value, x, y, rotation)} exactly as in the file, in mm."""
    parts = {}
    for line in text.splitlines():
        m = re.match(r"(\S+)\s+(?:(\S.*?)\s+)?(-?\d+\.\d+)\s+(-?\d+\.\d+)"
                     r"\s+\(\s*(\d+)\)\s*$", line)
        if m:
            if m[1] in parts:
                raise Stop(f"{m[1]} is in the .LOC file twice")
            parts[m[1]] = (m[2] or "", float(m[3]), float(m[4]), int(m[5]))
    if not parts:
        raise Stop("No parts found in the .LOC file")
    return parts


def read_outline(text, name):
    """(min X, max X, min Y, max Y) of the drawn lines and arcs, in mm."""
    text = clean_gerber(text, name)  # one format, and arcs with a centre
    scale = (25.4 if text.startswith("%MOIN") else 1.0) / 10 ** 6
    x = y = 0
    drawn = []
    for m in re.finditer(r"G0([123])X(-?\d+)Y(-?\d+)"
                         r"(?:I(-?\d+)J(-?\d+))?D0([123])\*", text):
        to_x, to_y = int(m[2]), int(m[3])
        if m[6] == "1":
            drawn += [(x, y), (to_x, to_y)]
            if m[4]:
                drawn += arc_tops(x, y, to_x, to_y, int(m[4]), int(m[5]),
                                  m[1] == "3")
        x, y = to_x, to_y
    if not drawn:
        raise Stop(f"{name} has no lines in it")
    xs, ys = zip(*drawn)
    return (min(xs) * scale, max(xs) * scale,
            min(ys) * scale, max(ys) * scale)


def arc_tops(x, y, to_x, to_y, i, j, left_turn):
    """The points of an arc that are furthest left, right, up and down."""
    cx, cy, radius = x + i, y + j, math.hypot(i, j)
    start = math.atan2(-j, -i)
    end = math.atan2(to_y - cy, to_x - cx)
    if not left_turn:
        start, end = end, start
    whole = 2 * math.pi
    turn = (end - start) % whole or whole
    if (x, y) == (to_x, to_y):
        turn = whole
    tops = []
    for quarter in range(4):
        at = quarter * math.pi / 2
        if (at - start) % whole <= turn:
            tops.append((cx + radius * math.cos(at),
                         cy + radius * math.sin(at)))
    return tops


class Pads:
    """Finds the flip from the pads. A part's X is right as it stands, so the
    pairs of like pads with that X midway between them are the ones that could
    be its own. Each gives a flip (Gerber Y + .LOC Y) that would put the part
    there. Only the true one suits most of the parts."""
    REACH = 12.0  # mm, furthest apart that two pads of a pair can be
    NEAR = 0.03   # mm, the .LOC is rounded to 0.01

    def __init__(self, loc, text, name):
        text = clean_gerber(text, name)
        scale = (25.4 if text.startswith("%MOIN") else 1.0) / 10 ** 6
        like = defaultdict(set)
        shape = None
        for m in re.finditer(r"^D(\d+)\*|X(-?\d+)Y(-?\d+)D03\*", text,
                             flags=re.M):
            if m[1]:
                shape = m[1]
            else:
                like[shape].add((int(m[2]) * scale, int(m[3]) * scale))
        middles = []
        for pads in map(sorted, like.values()):
            for i, (x, y) in enumerate(pads):
                for x2, y2 in pads[i:]:
                    if x2 - x > self.REACH:
                        break
                    if abs(y2 - y) <= self.REACH:
                        middles.append(((x + x2) / 2, (y + y2) / 2))
        middles.sort()
        column = [x for x, _ in middles]
        votes = defaultdict(set)  # flip in 0.01 mm: the parts it suits
        for part, (_, x, y, _) in loc.items():
            for i in range(bisect_left(column, x - self.NEAR),
                           bisect_right(column, x + self.NEAR)):
                votes[round((middles[i][1] + y) * 100)].add(part)
        self.votes = votes
        self.best, self.count, self.clear = None, 0, False
        if votes:
            counts = {at: self.suits(at / 100) for at in votes}
            top = max(counts.values())
            # Several neighbours can have the most votes: take the middle one
            tied = sorted(at for at in counts if counts[at] == top)
            near = [at for at in tied if at - tied[0] <= 6]
            at = near[len(near) // 2]
            other = max((n for a, n in counts.items() if abs(a - at) > 9),
                        default=0)
            self.best, self.count = at / 100, top
            # On its own board nearly every part agrees, on another board or
            # with X shifted never a third of them
            self.clear = (top >= 3 and top >= 1.5 * other
                          and top >= len(loc) / 2)

    def suits(self, flip):
        """How many parts sit on their pads with this flip."""
        at, near = round(flip * 100), round(self.NEAR * 100)
        parts = set()
        for a in range(at - near, at + near + 1):
            parts |= self.votes.get(a, set())
        return len(parts)


def read_whole(path):
    """(kind, text) of a file for the zip: "gerber", "drill" or "other". A file
    that is empty or was cut off is never passed on."""
    text = path.read_bytes().decode("latin-1")
    end = text.rstrip("\x00\x1a \t\r\n")
    if not end:
        raise Stop(f"{path.name} is empty. Make it again in OrCAD.")
    if text.lstrip().startswith("M48"):
        kind, whole = "drill", re.search(r"M(30|0?0)$", end)
    elif "%FS" in text or "%AD" in text or re.search(r"D0?[123]\*", text):
        kind, whole = "gerber", re.search(r"M0?[02]\*$", end)
    else:
        return "other", text
    if not whole:
        raise Stop(f"{path.name} is cut off, its end is missing. Make it "
                   "again in OrCAD.")
    return kind, text


def fix_file(path):
    """The fixed contents of a Gerber or drill file, None for anything else."""
    kind, text = read_whole(path)
    if kind == "gerber":
        text = clean_gerber(text, path.name)
    elif kind == "drill" and "%" in text:
        # Only drop the drilling machine's own commands from the header
        head, rest = text.split("%", 1)
        head = re.sub(r"(?m)^(R,T|VER,|TCST,|ICI,|ATC,).*\n", "", head)
        text = head + "%" + rest
    else:
        return None
    return text.encode("latin-1")


def clean_gerber(text, name):
    """The same drawing, written to today's Gerber rules: format and units as
    separate commands, 6 decimals, no zero-size holes in the apertures, the
    arcs with a signed centre (G75), and M02 at the end. OrCAD's aperture
    numbers are kept. Cleaning a clean file gives the same file back."""
    fmt = re.search(r"%FS([LTD]?)([AI])X\d(\d)Y\d(\d)\*", text)
    unit = re.search(r"%(?:[^%]*\*)?\s*MO(IN|MM)\*", text)
    if (not fmt or not unit or fmt[1] == "T" or fmt[2] == "I"
            or fmt[3] != fmt[4] or int(fmt[3]) > 6 or "G91*" in text):
        raise Stop(f"{name} is not in a Gerber format this program can clean")
    scale = 10 ** (6 - int(fmt[3]))
    out = [f"%MO{unit[1]}*%", "%FSLAX36Y36*%"]
    signed = False  # G75, else G74: up to a quarter turn, centre has no sign
    x = y = 0
    draw = 1        # 1 line, 2 clockwise arc, 3 counterclockwise arc
    pen = 2         # 1 draw, 2 move, 3 flash
    for m in re.finditer(r"%([^%]*)%|([^*%]*)\*", text):
        if m[1] is not None:
            parts = [re.sub(r"\s+", "", p) for p in m[1].split("*")]
            parts = [p for p in parts if p]
            if parts and parts[0].startswith("AM"):
                out.append("%" + "*\n".join(parts) + "*%")
                continue
            for p in parts:
                if not re.match(r"FS|MO|IPPOS$", p):
                    p = re.sub(r"^(ADD\d+[CRO],.+)X0*\.?0*$", r"\1", p)
                    out.append(f"%{p}*%")
            continue
        if re.match(r"\s*G0?4(?!\d)", m[2]):
            out.append(m[2].strip() + "*")
            continue
        word = re.sub(r"\s+", "", m[2])
        if re.search(r"M0?[02]$", word):
            break
        for g in re.findall(r"G(\d+)", word):
            g = int(g)
            if g in (1, 2, 3):
                draw = g
            elif g in (74, 75):
                signed = g == 75
            elif g in (36, 37):
                out.append(f"G{g}*")
            elif g not in (54, 55, 90):
                raise Stop(f"{name}: G{g} is not a command this program can "
                           "clean")
        d = re.search(r"D(\d+)$", word)
        if d and int(d[1]) >= 10:
            out.append(f"D{int(d[1])}*")
            continue
        at = {k: int(v) * scale
              for k, v in re.findall(r"([XYIJ])([+-]?\d+)", word)}
        if d:
            pen = int(d[1])
        if not at and not d:
            continue
        to_x, to_y = at.get("X", x), at.get("Y", y)
        i, j = at.get("I", 0), at.get("J", 0)
        if pen == 1 and draw > 1 and not signed:
            i, j = arc_centre(x, y, to_x, to_y, i, j, draw, name)
        if pen == 1 and draw > 1 and (i or j):
            out.append(f"G75*\nG0{draw}X{to_x}Y{to_y}I{i}J{j}D01*")
        else:
            out.append(f"G01X{to_x}Y{to_y}D0{pen}*")
        x, y = to_x, to_y
    if not any(line.startswith("%ADD") for line in out):
        out.insert(2, "%ADD10C,0.0100*%")  # empty layer: still needs one
    return "\r\n".join("\n".join(out + ["M02*", ""]).split("\n"))


def arc_centre(x, y, to_x, to_y, i, j, draw, name):
    """The signs that G74 leaves out. Of the four possible centres, the right
    one gives a quarter turn or less with both ends at the same radius. No
    length, no arc: 0, 0."""
    if (x, y) == (to_x, to_y):
        return 0, 0
    fits = []
    for cx in {abs(i), -abs(i)}:
        for cy in {abs(j), -abs(j)}:
            ax, ay = -cx, -cy
            bx, by = to_x - x - cx, to_y - y - cy
            turn = math.atan2(by, bx) - math.atan2(ay, ax)
            turn = (turn if draw == 3 else -turn) % (2 * math.pi)
            if turn <= math.pi / 2 + 0.02:
                miss = abs(math.hypot(ax, ay) - math.hypot(bx, by))
                fits.append((miss, cx, cy))
    if not fits:
        raise Stop(f"{name}: cannot find the centre of the arc to "
                   f"X{to_x} Y{to_y}")
    return min(fits)[1:]


def read_sheets(path):
    """Yield each sheet of an .xlsx in order, as rows of {column: text} with
    the columns counted from 1."""
    main = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    link = ("{http://schemas.openxmlformats.org/officeDocument/2006/"
            "relationships}id")
    with zipfile.ZipFile(path) as z:
        shared = []
        if "xl/sharedStrings.xml" in z.namelist():
            root = ElementTree.fromstring(z.read("xl/sharedStrings.xml"))
            shared = ["".join(t.text or "" for t in si.iter(main + "t"))
                      for si in root.iter(main + "si")]
        links = ElementTree.fromstring(z.read("xl/_rels/workbook.xml.rels"))
        files = {e.get("Id"): e.get("Target") for e in links}
        book = ElementTree.fromstring(z.read("xl/workbook.xml"))
        for entry in book.iter(main + "sheet"):
            name = files[entry.get(link)]
            name = name.lstrip("/") if name.startswith("/") else "xl/" + name
            if "worksheets/" not in name:
                continue  # a chart
            rows = []
            for row in ElementTree.fromstring(z.read(name)).iter(main + "row"):
                cells = {}
                for c in row.iter(main + "c"):
                    v = c.find(main + "v")
                    text = v.text if v is not None else "".join(
                        t.text or "" for t in c.iter(main + "t"))
                    if c.get("t") == "s" and text:
                        text = shared[int(text)]
                    elif c.get("t") in (None, "n") and text:
                        text = f"{float(text):.10g}"
                    column = 0
                    for letter in re.match(r"[A-Z]+", c.get("r"))[0]:
                        column = column * 26 + ord(letter) - 64
                    cells[column] = (text or "").strip()
                rows.append(cells)
            yield rows


def read_master(path):
    """{(value, footprint): part number}, plus a list of complaints. The part
    numbers are the column with the most of them, on the first sheet that has
    any, and value and footprint are the two columns before it."""
    table, problems = {}, []
    try:
        for rows in read_sheets(path):
            count = {}
            for cells in rows:
                for column, text in cells.items():
                    if column > 2 and re.fullmatch(r"C\d+", text):
                        count[column] = count.get(column, 0) + 1
            if not count:
                continue
            at = max(count, key=lambda column: (count[column], column))
            for cells in rows:
                value, fp, pn = (cells.get(c, "") for c in (at - 2, at - 1,
                                                            at))
                if not re.fullmatch(r"C\d+", pn):
                    continue
                k = key(value, fp)
                if table.get(k, pn) != pn:
                    problems.append(f"master lists {value} / {fp} twice: "
                                    f"{table[k]} and {pn}")
                table.setdefault(k, pn)
            break
    except (zipfile.BadZipFile, KeyError, IndexError, TypeError, ValueError,
            ElementTree.ParseError):
        raise Stop(f"Cannot read {path}\nIt must be an .xlsx workbook. Open "
                   "it in Excel and save it again.") from None
    if not table:
        problems.append(f"no parts found in {path}. It needs value, "
                        "footprint and C number in three columns side by side")
    return table, problems


def key(value, fp):
    """Exact match, but spaces and upper/lower case do not count. The one
    exception is 10m and 10M: milli is not mega."""
    value, fp = ("".join(s.split()) for s in (value, fp))
    milli = re.sub(r"(?<=\d)m(?![A-Za-z])", "\0", value)
    return milli.upper().replace("\0", "m"), fp.upper()


# ------------------------------------------------------------------- project
def list_projects(cfg):
    """Project folders, newest first."""
    if not cfg.orcad.is_dir():
        raise Stop(f"Folder not found: {cfg.orcad}\n"
                   f"It is the ORCAD line in {SETTINGS.name}.")
    found = sorted((d for d in cfg.orcad.iterdir() if d.is_dir()),
                   key=lambda d: d.stat().st_mtime, reverse=True)
    if not found:
        raise Stop(f"No project folders in {cfg.orcad}\n"
                   f"It is the ORCAD line in {SETTINGS.name}.")
    return found


def find_project(cfg, name):
    for d in list_projects(cfg):
        if name and d.name.upper() == name.upper():
            return d
    raise Stop(f"Directory {cfg.orcad / name} does not exist")


def list_gerbers(cfg, folder):
    """({file name: path}, {file name: extension in the zip}, {number: file
    name} of the inner layers). Internal 1 is the second copper layer down, so
    the number in its extension is one higher."""
    if not folder.is_dir():
        raise Stop(f"The folder is gone: {folder}\nPress Refresh list.")
    files = {f.name.upper(): f for f in folder.iterdir() if f.is_file()}
    names = dict(cfg.gerbers)
    inner = {}
    if cfg.inner:
        name, ext = cfg.inner
        pattern = r"([1-9]\d*)".join(re.escape(p) for p in name.split("?"))
        for n in files:
            m = re.fullmatch(pattern, n)
            if m:
                inner[int(m[1])] = n
                names[n] = ext.replace("?", str(int(m[1]) + 1))
    return files, names, inner


def is_drawn(path):
    """Does the layer have tracks or a copper fill? OrCAD plots an inner layer
    that is not in use with all the vias and through-hole pads on it."""
    kind, text = read_whole(path)
    return kind != "gerber" or "D01*" in clean_gerber(text, path.name)


def run(cfg, folder):
    """Make the package for one project folder and return the summary."""
    project = folder.name.upper()
    files, names, inner = list_gerbers(cfg, folder)
    missing = [n for n in [*names, f"{project}.BOM", f"{project}.LOC"]
               if n not in files and n not in cfg.optional]
    if missing:
        raise Stop("Missing from the project folder: " + ", ".join(missing))
    names = {n: ext for n, ext in names.items() if n in files}

    # Inner layers that are not in use are left out, except that boards are
    # made with an even number of copper layers
    used = [n for n in sorted(inner) if is_drawn(files[inner[n]])]
    added = None
    if len(used) % 2:
        added = next((n for n in sorted(inner) if n not in used), None)
        if added:
            used = sorted([*used, added])
    unused = [inner[n] for n in sorted(inner) if n not in used]
    if used != list(range(1, 1 + len(used))):
        gap = min(set(range(1, used[-1])) - set(used))
        raise Stop(f"Inner layer {used[-1]} is in use, but inner layer {gap} "
                   "is missing or has nothing but pads on it.")
    for n in unused:
        del names[n]
    kinds = {Path(n).suffix for n in cfg.gerbers}
    extra = sorted(n for n in files if Path(n).suffix in kinds
                   and n not in names and n not in cfg.skip
                   and n != cfg.block and n not in unused)

    bom = read_bom(read_text(files[f"{project}.BOM"]))
    loc = read_loc(read_text(files[f"{project}.LOC"]))
    master, notes = read_master(cfg.master) if cfg.master.exists() else (
        {}, [f"no master list at {cfg.master}, C numbers left blank"])

    left, right, y_min, y_max = read_outline(
        read_text(files[cfg.outline]), cfg.outline)
    wide, high = right - left, y_max - y_min
    source, flip = cfg.outline, y_min + y_max
    if cfg.block in files:
        _, _, low, top = read_outline(read_whole(files[cfg.block])[1],
                                      cfg.block)
        source, flip = cfg.block, low + top

    # Checks between the files
    in_bom = {}
    for it in bom:
        if len(it["refs"]) != it["qty"]:
            notes.append(f"BOM says {it['qty']} of {it['value']} / {it['fp']} "
                         f"but lists {len(it['refs'])}")
        for r in it["refs"]:
            if r in in_bom:
                raise Stop(f"{r} is in the BOM twice")
            in_bom[r] = it
        if not it["value"]:
            notes.append(f"no value: {','.join(it['refs'])}")
        if it["pn"] and not re.fullmatch(r"C\d+", it["pn"]):
            notes.append(f"{it['refs'][0]}: '{it['pn']}' in the BOM is not a "
                         "C number, used the master instead")
            it["pn"] = ""
    for r, it in in_bom.items():
        if r in loc and key(it["value"], "") != key(loc[r][0], ""):
            notes.append(f"{r}: BOM says '{it['value']}', "
                         f".LOC says '{loc[r][0]}'")
    only_bom = [r for r in in_bom if r not in loc]
    only_loc = [r for r in loc if r not in in_bom]

    # The .LOC must be in mm
    if len(loc) > 2 and all(
            left <= x * 25.4 <= right
            and y_min - high / 4 <= y * 25.4 <= y_max + high / 4
            for _, x, y, _ in loc.values()):
        raise Stop("The .LOC looks like it is in inches. Export it in mm.")

    # Are the parts on their pads? The mask has them all, the copper will do
    pads = None
    for ext in ("GTS", "GTL"):
        name = next((n for n in names if names[n] == ext), None)
        if name and (pads is None or not pads.clear):
            kind, text = read_whole(files[name])
            if kind == "gerber":
                trial = Pads(loc, text, name)
                if pads is None or trial.clear:
                    pads = trial
    if pads and pads.clear and abs(pads.best - flip) > 0.1:
        off = pads.best - flip
        notes.append(f"something is {abs(off):.2f} mm past the "
                     f"{'top' if off > 0 else 'bottom'} edge that is not in "
                     f"{source}, or the .LOC has an offset. The parts were "
                     "placed by their pads instead.")
        source, flip = "the pads", pads.best
    on_pads = pads.suits(flip) if pads else 0
    if pads and len(loc) >= 8 and pads.count < len(loc) / 3:
        raise Stop(f"Only {pads.count} of {len(loc)} parts line up with the "
                   "pads.\nWas the .LOC exported with no offsets, and is it "
                   "from this board?")
    if on_pads < max(1, len(loc) / 2) or on_pads < 0.9 * pads.count:
        notes.append("the pads cannot confirm the Y positions, look at them "
                     "in the JLCPCB preview")

    # Placement rows
    cpl, outside = [], []
    for r, (_, x, y, angle) in loc.items():
        px, py = x, flip - y
        if not (left <= px <= right and y_min <= py <= y_max):
            outside.append(r)
        turn = (cfg.rotate.get(in_bom[r]["fp"].upper(), 0)
                if r in in_bom else 0)
        cpl.append([r, f"{px:.2f} mm", f"{py:.2f} mm", "Top",
                    (angle + turn) % 360])
    if len(outside) > len(loc) / 4:
        raise Stop(f"{len(outside)} of {len(loc)} parts fall outside the "
                   "board outline.\nWas the .LOC exported with no offsets, "
                   "and is it from this board?")

    # Parts rows
    rows, blank = [], []
    for it in bom:
        fp = cfg.rename.get(it["fp"].upper(), it["fp"])
        pn = it["pn"] or master.get(key(it["value"], fp), "")
        if not pn:
            blank.append((it["value"], fp, it["refs"]))
        rows.append([",".join(it["refs"]), it["value"], fp, pn])

    # Files for the zip
    fixed = {}
    for n in names:
        if read_whole(files[n])[0] == "other":
            notes.append(f"{n} does not look like a Gerber or drill file")
        elif cfg.clean:
            fixed[n] = fix_file(files[n])
    fixed = {n: data for n, data in fixed.items() if data is not None}

    # Write everything only now that it has all worked
    out = cfg.output / project
    out.mkdir(parents=True, exist_ok=True)
    for name in (f"{project}.zip", f"{project}-bom.csv", f"{project}-cpl.csv"):
        try:  # all three or none
            if (out / name).exists():
                open(out / name, "r+b").close()
        except OSError:
            raise Stop(f"Cannot replace {out / name}\nIf it is open in Excel, "
                       "close it and run again.") from None
    with zipfile.ZipFile(out / f"{project}.zip", "w",
                         zipfile.ZIP_DEFLATED) as z:
        for name, ext in names.items():
            if name in fixed:
                z.writestr(f"{project}.{ext}", fixed[name],
                           zipfile.ZIP_DEFLATED)
            else:
                z.write(files[name], f"{project}.{ext}")
    for name, head, body in (
            (f"{project}-bom.csv",
             ["Designators", "Value", "Package", "JLCPCB Part #"],
             rows),
            (f"{project}-cpl.csv",
             ["Designator", "Mid X", "Mid Y", "Layer", "Rotation"],
             cpl)):
        with open(out / name, "w", newline="", encoding="utf-8") as f:
            csv.writer(f).writerows([head, *body])

    # Summary
    say = [f"{project}   (fabpack version {VERSION})"]
    say.append(f"  Copper layers:  {2 + len(used)}")
    say.append(f"  Files zipped:   {len(names)}"
               + (f"  ({len(fixed)} fixed)" if fixed else ""))
    say.append(f"  Board:          {wide:.2f} x {high:.2f} mm")
    say.append(f"  BOM lines:      {len(rows)}  "
               f"({len(blank)} with no C number)")
    say.append(f"  Locations:      {len(cpl)}")
    say.append(f"  Placed by:      {source}, {on_pads} of {len(loc)} "
               "parts on their pads")
    for value, fp, refs in blank:
        say.append(f"    no C number:  {value} / {fp}   {','.join(refs)}")
    for title, refs in (("files not copied", extra),
                        ("unused inner layers, not sent", unused)):
        if refs:
            say.append(f"  {title}: {', '.join(refs)}")
    # What needs a look goes last, by itself. The window shows it in red
    look = [f"  {title}: {', '.join(refs)}" for title, refs in (
        ("in BOM, no location", only_bom),
        ("in .LOC, not in BOM", only_loc),
        ("outside the outline", outside)) if refs]
    look += [f"  CHECK: {n}" for n in notes]
    if look:
        say += ["", *look]
    if added or len(used) % 2:
        say += ["", "  ODD NUMBER OF LAYERS DEFINED",
                f"  Layers found:  {2 + len(used) - bool(added)}",
                f"  Layers sent:   {2 + len(used)}   "
                + (f"({inner[added]} added)" if added
                   else "(no blank inner layer to add)")]
    say.append(f"\n  Written to {out}")
    return "\n".join(say)


def fix_folder(cfg, folder):
    """Fix the files in the project folder itself, and say what was done. All
    are worked out before the first one is written."""
    files, names, _ = list_gerbers(cfg, folder)
    fixed = {n: fix_file(files[n]) for n in names if n in files}
    fixed = {n: data for n, data in fixed.items() if data is not None}
    if not fixed:
        raise Stop(f"No Gerber or drill files in {folder}")
    say = [f"{folder.name.upper()}   Files in the project folder"]
    changed = 0
    for name, data in fixed.items():
        same = files[name].read_bytes() == data
        if not same:
            files[name].write_bytes(data)
            changed += 1
        say.append(f"  {name:<14}" + ("already right" if same else "fixed"))
    say.append(f"\n  {changed} changed in {folder}")
    return "\n".join(say)


def attempt(name=None, folder=None, work=run):
    """(worked, text to show). Nothing gets past this, so both the window and
    the command line can show what went wrong."""
    cfg = None
    try:
        cfg = Settings()
        folder = folder or find_project(cfg, name)
        return True, work(cfg, folder)
    except Stop as e:
        text = f"STOPPED, nothing written.\n\n{e}"
        old = cfg and folder and cfg.output / folder.name.upper()
        if work is run and old and old.is_dir() and any(old.iterdir()):
            text += f"\n\nThe files in {old} are from an earlier run."
        return False, text
    except OSError as e:
        text = f"STOPPED before it was finished.\n\n{e.strerror}: {e.filename}"
        if isinstance(e, PermissionError):
            text += ("\nIf it is open in another program, close it and run "
                     "again.")
        return False, text
    except Exception:
        return False, ("STOPPED before it was finished. This is a fault "
                       "in the program:\n\n" + traceback.format_exc())


# ------------------------------------------------------------------- window
def window():
    """The project picker. False if this computer cannot show one."""
    try:
        import tkinter as tk
        from tkinter import font, messagebox, ttk
        try:  # sharp text on a scaled Windows screen
            from ctypes import windll
            windll.shcore.SetProcessDpiAwareness(1)
        except (ImportError, AttributeError, OSError):
            pass
        root = tk.Tk()
    except Exception:  # no tkinter, or no screen
        return False
    root.title(f"fabpack version {VERSION}")
    dots = max(1.0, root.winfo_fpixels("1i") / 96)  # screen scaling
    root.geometry(f"{int(1040 * dots)}x{int(640 * dots)}")
    projects = []
    order = {"by": "date", "down": True}  # newest first

    # The first of these that this computer has
    have = set(font.families())
    for names, wanted in (
            (("TkDefaultFont", "TkTextFont", "TkHeadingFont"),
             ("Segoe UI", "Noto Sans", "Ubuntu", "DejaVu Sans")),
            (("TkFixedFont",),
             ("Consolas", "Cascadia Mono", "DejaVu Sans Mono",
              "Liberation Mono"))):
        family = next((f for f in wanted if f in have), None)
        for name in names:
            font.nametofont(name).configure(size=11)
            if family:
                font.nametofont(name).configure(family=family)
    height = font.nametofont("TkDefaultFont").metrics("linespace")
    ttk.Style().configure("Treeview", rowheight=height + int(6 * dots))

    top = ttk.Frame(root, padding=8)
    top.pack(fill="x")
    ttk.Label(top, text="Project:").pack(side="left")
    typed = tk.StringVar()
    entry = ttk.Entry(top, textvariable=typed, width=28)
    entry.pack(side="left", padx=6)
    run_button = ttk.Button(top, text="Run")
    run_button.pack(side="left")
    fix_zip = tk.BooleanVar(value=True)
    fix_box = ttk.Checkbutton(top, text="Fix copies when zipping",
                              variable=fix_zip)
    fix_box.pack(side="left", padx=(12, 40))
    fix_button = ttk.Button(top, text="Fix files in project folder")
    fix_button.pack(side="right")
    again_button = ttk.Button(top, text="Refresh list")
    again_button.pack(side="right", padx=6)

    body = ttk.PanedWindow(root, orient="horizontal")
    body.pack(fill="both", expand=True, padx=8, pady=(0, 8))
    left, right = ttk.Frame(body), ttk.Frame(body)
    body.add(left, weight=0)
    body.add(right, weight=1)

    table = ttk.Treeview(left, columns=("project", "date"), show="headings",
                         selectmode="browse")
    wide = font.nametofont("TkDefaultFont").measure("2026-12-26 00:00  ")
    table.column("project", width=wide)
    table.column("date", width=wide + int(16 * dots), stretch=False)
    bar = ttk.Scrollbar(left, command=table.yview)
    table.configure(yscrollcommand=bar.set)
    bar.pack(side="right", fill="y")
    table.pack(side="left", fill="both", expand=True)

    out = tk.Text(right, wrap="word", font="TkFixedFont", padx=8, pady=6,
                  state="disabled")
    bar = ttk.Scrollbar(right, command=out.yview)
    out.configure(yscrollcommand=bar.set)
    out.tag_configure("bad", foreground="#b00000")
    bar.pack(side="right", fill="y")
    out.pack(side="left", fill="both", expand=True)
    # The last button ends where the text box does, not at its scroll bar
    fix_button.pack_configure(padx=(0, bar.winfo_reqwidth()))
    root.update_idletasks()
    root.minsize(top.winfo_reqwidth() + int(20 * dots), int(400 * dots))

    def show(text, bad=False):
        out.configure(state="normal")
        out.delete("1.0", "end")
        for line in text.splitlines():
            red = bad or re.match(r"\s*(CHECK|in BOM, no|in \.LOC, not|"
                                  r"outside the|ODD NUMBER|Layers )",
                                  line)
            out.insert("end", line + "\n", "bad" if red else "")
        out.configure(state="disabled")

    def fill(*_):
        """List the projects whose name contains what was typed."""
        table.delete(*table.get_children())
        for name, text in (("project", "Project"), ("date", "Folder date")):
            if name == order["by"]:
                text += "  \u25bc" if order["down"] else "  \u25b2"
            table.heading(name, text=text, anchor="w",
                          command=lambda name=name: sort(name))
        want = typed.get().strip().upper()
        names = [d.name.upper() for d, _ in projects]
        dates = [date for _, date in projects]
        column = names if order["by"] == "project" else dates
        for i in sorted(range(len(projects)), key=lambda i: column[i],
                        reverse=order["down"]):
            if want in names[i]:
                date = time.strftime("%Y-%m-%d %H:%M",
                                     time.localtime(dates[i]))
                table.insert("", "end", iid=str(i),
                             values=(projects[i][0].name, date))
        shown = table.get_children()
        if shown:
            pick = str(names.index(want)) if want in names else shown[0]
            table.selection_set(pick)
            table.focus(pick)
            table.see(pick)

    def sort(name):
        """A click on a heading: sort by it, a second click reverses it."""
        again = order["by"] == name
        order["down"] = not order["down"] if again else name == "date"
        order["by"] = name
        fill()

    def refresh():
        """Read the list again. What is in the way, if it cannot."""
        projects.clear()
        wrong = ""
        try:
            cfg = Settings()
            fix_zip.set(cfg.clean)
            projects.extend((d, d.stat().st_mtime) for d in list_projects(cfg))
            show("Pick a project, then press Enter or double-click it.\n"
                 "Typing in the Project box shortens the list.")
        except (Stop, OSError) as e:
            wrong = str(e)
            show(wrong, bad=True)
        fill()
        return wrong

    def go(_=None, work=run, doing="Running"):
        if not projects:  # say why, or list them if it is right by now
            refresh()
            return
        picked = table.selection()
        if not picked:
            show(f"No project has {typed.get().strip()} in its name.",
                 bad=True)
            return
        folder = projects[int(picked[0])][0]
        show(f"{doing} {folder.name} ...")
        root.update_idletasks()
        worked, text = attempt(folder=folder, work=work)
        show(text, bad=not worked)

    def tick():
        """The checkbox is kept in FABPACK.INI, where run() reads it."""
        try:
            save_clean(fix_zip.get())
        except OSError as e:
            fix_zip.set(not fix_zip.get())
            show(f"Cannot save that in {SETTINGS.name}: {e.strerror}",
                 bad=True)

    def double(event):
        if table.identify_row(event.y):
            go()

    def move(step):
        shown = table.get_children()
        if shown:
            picked = table.selection()
            at = shown.index(picked[0]) + step if picked else 0
            pick = shown[max(0, min(at, len(shown) - 1))]
            table.selection_set(pick)
            table.focus(pick)
            table.see(pick)
        return "break"

    typed.trace_add("write", fill)
    run_button.configure(command=go)
    again_button.configure(command=refresh)
    fix_button.configure(
        command=lambda: go(work=fix_folder, doing="Fixing"))
    fix_box.configure(command=tick)
    entry.bind("<Return>", go)
    entry.bind("<Down>", lambda _: move(1))
    entry.bind("<Up>", lambda _: move(-1))
    table.bind("<Return>", go)
    table.bind("<Double-1>", double)
    wrong = refresh()
    entry.focus_set()
    if wrong:
        root.after(200, lambda: messagebox.showwarning(
            root.title(), wrong, parent=root))
    root.mainloop()
    return True


def ask():
    """Pick the project in the command window. Its name, or a Stop."""
    projects = list_projects(Settings())
    width = max([len(d.name) for d in projects] + [1]) + 3
    across = max(1, 78 // width)
    for i in range(0, len(projects), across):
        print("".join(d.name.ljust(width) for d in projects[i:i + across]))
    return input("\nFile Name: ").strip()


# --------------------------------------------------------------- new settings
def to_do(names):
    """What is left to fill in under [PATHS]."""
    hints = {"ORCAD": "point it to the folder that holds your OrCAD projects",
             "OUTPUT": "point it to your fabrication folder"}
    count = "1 line" if len(names) == 1 else f"{len(names)} lines"
    return (f"Please edit {SETTINGS.name}. Under [PATHS], replace the ... on "
            f"{count}:\n\n"
            + "\n".join(f"  {n:<8} {hints.get(n.upper(), 'put in your path')}"
                        for n in names)
            + "\n\nSee Quick start in the README.")


# Written if there is no FABPACK.INI. The same as the one in the package.
NEW_INI = r"""# SETTINGS FOR FABPACK
#
# Keep this file in the same folder as fabpack.py. Anything after # is ignored.

[PATHS]
# Set the two lines with ... in them, once. See "Quick start" in the README.
#   HERE    the folder fabpack.py is in, shown as a dot. Leave it
#   ORCAD   the folder that holds your OrCAD project folders
#   OUTPUT  your fabrication folder, where the finished packages go
#   MASTER  the parts list, in the same folder as fabpack.py
# These are Windows or Linux paths, not DOS paths. Put quotes around a path
# that has a # in it.
HERE   = .
ORCAD  = ...\ORCAD
OUTPUT = ...
MASTER = HERE\JCL-Master.xlsx

[OPTIONS]
# Fix the old-style files going into the zip: yes or no. The checkbox in the
# window changes this line.
CLEAN = yes

[GERBERS]
# OrCAD file name = extension in the zip
#   optional  not every board has it
#   skip      known, but not sent
#   block     a box drawn around everything on the board, on ECO 2. Needed only
#             if something sticks out past the outline. Used, but not sent
#   ?         inner layers. On the left, the number of the internal layer: 1, 2,
#             3 ... On the right it is one higher, because the top is copper
#             layer 1. Those with no tracks or copper fill are left out
# The GKO file is the board outline. Part positions are worked out from it.
0_15.NCD     = XLN
C-COOPER.GBR = GTL
C-MASK.GBR   = GTS
C-PASTE.GBR  = GTP, optional
C-SILK.GBR   = GTO
S-COOPER.GBR = GBL
S-MASK.GBR   = GBS
S-PASTE.GBR  = GBP, optional
S-SILK.GBR   = GBO
OUTLINE.GBR  = GKO
?-INNER.GBR  = G?L
DRILL.GBR    = skip
BLOCK.GBR    = block

# ROTATIONS: OrCAD footprint name = degrees to add, counterclockwise.
# Upper or lower case does not matter, everything else must match exactly.

[ROTATE TOP 100]
# For footprints made by kic2orc from its Top 100 list. They are already turned
# the way JLCPCB wants them, so this starts out empty. Add one only if JLCPCB
# shows it sideways.

[ROTATE PERSONAL]
# Your own footprints go here, for example
#   MY-SO8 = 270

[RENAME]
# OrCAD footprint name = name to use in the BOM and to look up in the master.
# The rotation goes by the OrCAD name, on the left.
# For example
#   MY-SO8 = SOIC8
"""


def main():
    if len(sys.argv) > 1:
        worked, text = attempt(sys.argv[1])
        print(f"\n{text}")
    elif window():
        return 0
    else:
        try:
            worked, text = attempt(ask())
        except Stop as e:
            worked, text = False, str(e)
        print(f"\n{text}")
        input("\nPress Enter to close")
    return 0 if worked else 1


if __name__ == "__main__":
    sys.exit(main())
