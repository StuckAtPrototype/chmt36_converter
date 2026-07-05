"""Write a CHM-T36 placement CSV.

The CharmHigh CHM-T36 is extremely picky about this file. The reference
known-good file is GBK-encoded with CRLF line endings and four sections, each
introduced by a ``%`` header row using Chinese column labels and ``65535``
section markers:

    %,原点偏移,X,Y,...                origin offset        (marker 0)
    65535,0,<ox>,<oy>
    %,料栈偏移,料栈号,X,Y,进给量,注释    feeder/stack defs    (marker 1)
    65535,1,<id>,<px>,<py>,<feed>,<comment>
    %,拼板1,X,Y,...                   panel array          (marker 3)
    65535,3,0,0
    %,贴头号,料栈号,X,Y,角度,高度,跳过,速度,说明,注释   placements
    <idx>,<head>,<stack>,<x>,<y>,<angle>,<height>,<skip>,<speed>,<ref>,<val>

This module is the single source of truth for that layout so formatting can
never drift between callers.
"""

from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP
from typing import List, Optional

from .library import Library
from .models import Component, Project
from .rotation import compute_angle

ENCODING = "gbk"
NEWLINE = "\r\n"

# Section header rows, byte-for-byte as the machine expects (padded to width).
H_ORIGIN = "%,原点偏移,X,Y,,,,,,,"
H_STACK = "%,料栈偏移,料栈号,X,Y,进给量,注释,,,,"
H_PANEL = "%,拼板1,X,Y,,,,,,,"
H_PLACE = "%,贴头号,料栈号,X,Y,角度,高度,跳过,速度,说明,注释"
SEP = ",,,,,,,,,,"


def fmt_num(value: float) -> str:
    """Format a number the CHM way: up to 2 decimals, no trailing zeros.

    e.g. 8.0 -> '8', 40.025 -> '40.03', 18.04 -> '18.04', 1.5 -> '1.5'.
    """
    if value is None:
        return ""
    # Round half-up to 2 decimals to match the machine's output (e.g. the
    # reference file rounds 40.025 -> 40.03, which plain float rounding misses).
    rounded = Decimal(str(float(value))).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    if rounded == rounded.to_integral_value():
        return str(int(rounded))
    text = format(rounded, "f").rstrip("0").rstrip(".")
    return text


def _pad(fields: List[str], width: int = 11) -> str:
    fields = list(fields)
    if len(fields) < width:
        fields = fields + [""] * (width - len(fields))
    return ",".join(fields)


def build_lines(project: Project, library: Optional[Library] = None,
                include_skipped: bool = True) -> List[str]:
    """Build the full list of output lines (no trailing newline handling)."""
    base_rot = library.base_rotation if library else 90.0
    lines: List[str] = []

    # --- Section: origin offset -------------------------------------------
    lines.append(H_ORIGIN)
    lines.append(",".join(["65535", "0", fmt_num(project.origin_x), fmt_num(project.origin_y)]))
    lines.append(SEP)

    # --- Section: feeder/stack definitions --------------------------------
    lines.append(H_STACK)
    for stack in sorted(project.stacks, key=lambda s: s.stack_id):
        lines.append(_pad([
            "65535", "1", str(stack.stack_id),
            fmt_num(stack.pick_x), fmt_num(stack.pick_y),
            fmt_num(stack.feed_width), stack.comment or "",
        ]))
    lines.append(SEP)

    # --- Section: panel array (single board) ------------------------------
    lines.append(H_PANEL)
    lines.append(_pad(["65535", "3", "0", "0"]))
    lines.append(SEP)

    # --- Section: placements ----------------------------------------------
    lines.append(H_PLACE)
    idx = 0
    for comp in project.components:
        if not include_skipped and comp.skip:
            continue
        offset = library.rotation_offset_for(comp.package) if library else 0.0
        angle = compute_angle(comp, base_rotation=base_rot, footprint_offset=offset)
        x = comp.x + project.offset_x
        y = comp.y + project.offset_y
        lines.append(",".join([
            str(idx),
            str(comp.head),
            str(comp.stack_id if comp.stack_id is not None else 0),
            fmt_num(x), fmt_num(y),
            fmt_num(angle), fmt_num(comp.height),
            str(comp.skip), str(comp.speed),
            comp.ref, comp.val,
        ]))
        idx += 1

    return lines


def export_chm(project: Project, path: str, library: Optional[Library] = None,
               include_skipped: bool = True) -> None:
    """Write the CHM CSV to ``path`` using the exact required encoding."""
    text = NEWLINE.join(build_lines(project, library, include_skipped)) + NEWLINE
    with open(path, "w", encoding=ENCODING, newline="") as f:
        f.write(text)


def export_chm_string(project: Project, library: Optional[Library] = None,
                      include_skipped: bool = True) -> str:
    """Return the CHM CSV as a string (used for tests/preview)."""
    return NEWLINE.join(build_lines(project, library, include_skipped)) + NEWLINE
