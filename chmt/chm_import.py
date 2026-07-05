"""Parse an existing CHM-T36 placement CSV back into structured data.

Used to "build out" feeders from a known-good machine file: the stack
definition section carries the *real* pick offsets, feed widths, reel numbers
and comments, and the placement section maps each reference designator to the
reel it was actually run on. Both are far more trustworthy than the
auto-generated guesses.

Returns an :class:`ImportedCHM` with the origin offset, the feeder stacks, and
the placements (ref -> stack id, plus the other per-placement values).
"""

from __future__ import annotations

import csv
from dataclasses import dataclass, field
from typing import List, Optional

from .models import FeederStack

ENCODING = "gbk"


@dataclass
class CHMPlacement:
    ref: str
    stack_id: Optional[int]
    val: str = ""
    head: int = 1
    x: float = 0.0
    y: float = 0.0
    angle: float = 0.0
    height: float = 0.5
    skip: int = 0
    speed: int = 70


@dataclass
class ImportedCHM:
    origin_x: float = 0.0
    origin_y: float = 0.0
    stacks: List[FeederStack] = field(default_factory=list)
    placements: List[CHMPlacement] = field(default_factory=list)


class CHMImportError(Exception):
    pass


def _to_float(s: str, default: float = 0.0) -> float:
    s = (s or "").strip()
    try:
        return float(s) if s else default
    except ValueError:
        return default


def _to_int(s: str, default: int = 0) -> int:
    s = (s or "").strip()
    try:
        return int(float(s)) if s else default
    except ValueError:
        return default


def _read_rows(path: str) -> List[List[str]]:
    last_err = None
    for enc in (ENCODING, "utf-8-sig", "utf-8"):
        try:
            with open(path, "r", encoding=enc, newline="") as f:
                return list(csv.reader(f))
        except UnicodeDecodeError as exc:
            last_err = exc
    raise CHMImportError(f"Could not decode file (tried gbk/utf-8): {last_err}")


def parse_chm(path: str) -> ImportedCHM:
    rows = _read_rows(path)
    result = ImportedCHM()
    section = None  # 'origin' | 'stacks' | 'panel' | 'placements'

    for row in rows:
        if not any(cell.strip() for cell in row):
            continue
        first = row[0].strip()

        if first == "%":
            joined = ",".join(row)
            if "原点偏移" in joined:
                section = "origin"
            elif "料栈偏移" in joined:
                section = "stacks"
            elif "拼板" in joined:
                section = "panel"
            elif "贴头号" in joined:
                section = "placements"
            else:
                section = None
            continue

        if section == "origin" and first == "65535":
            # 65535,0,ox,oy
            if len(row) >= 4:
                result.origin_x = _to_float(row[2])
                result.origin_y = _to_float(row[3])

        elif section == "stacks" and first == "65535":
            # 65535,1,id,px,py,feed,comment
            if len(row) >= 6:
                result.stacks.append(FeederStack(
                    stack_id=_to_int(row[2]),
                    pick_x=_to_float(row[3]),
                    pick_y=_to_float(row[4]),
                    feed_width=_to_int(row[5], 4),
                    comment=row[6].strip() if len(row) > 6 else "",
                ))

        elif section == "placements" and first != "65535" and first.lstrip("-").isdigit():
            # idx,head,stack,x,y,angle,height,skip,speed,ref,val
            if len(row) >= 11:
                result.placements.append(CHMPlacement(
                    head=_to_int(row[1], 1),
                    stack_id=_to_int(row[2]),
                    x=_to_float(row[3]),
                    y=_to_float(row[4]),
                    angle=_to_float(row[5]),
                    height=_to_float(row[6], 0.5),
                    skip=_to_int(row[7]),
                    speed=_to_int(row[8], 70),
                    ref=row[9].strip(),
                    val=row[10].strip() if len(row) > 10 else "",
                ))

    if not result.stacks and not result.placements:
        raise CHMImportError(
            "No feeder definitions or placements found. Is this a CHM file?")
    return result
