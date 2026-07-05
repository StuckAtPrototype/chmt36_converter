"""Parse KiCad position (``*-pos.csv``) files into ``Component`` objects.

KiCad's "Footprint Position File" (CSV flavour) looks like::

    Ref,Val,Package,PosX,PosY,Rot,Side
    "C1","1uF","C_0603_1608Metric",33.300000,41.800000,90.000000,top

This parser is intentionally tolerant: it locates columns by their header
names (case-insensitive, with a few aliases) so minor KiCad version
differences still import cleanly.
"""

from __future__ import annotations

import csv
from typing import List

from .models import Component


# Header aliases -> canonical field.
_ALIASES = {
    "ref": "ref",
    "reference": "ref",
    "designator": "ref",
    "val": "val",
    "value": "val",
    "comment": "val",
    "package": "package",
    "footprint": "package",
    "posx": "x",
    "x": "x",
    "mid x": "x",
    "posy": "y",
    "y": "y",
    "mid y": "y",
    "rot": "rot",
    "rotation": "rot",
    "side": "side",
    "layer": "side",
}


class KiCadImportError(Exception):
    pass


def _build_index(header: List[str]) -> dict:
    index = {}
    for i, raw in enumerate(header):
        key = _ALIASES.get(raw.strip().lower())
        if key and key not in index:
            index[key] = i
    return index


def parse_kicad_pos(path: str, sides: tuple = ("top",)) -> List[Component]:
    """Read ``path`` and return components.

    ``sides`` filters by the Side/Layer column (default top only). Pass
    ``("top", "bottom")`` to import everything.
    """
    with open(path, "r", encoding="utf-8-sig", newline="") as f:
        rows = list(csv.reader(f))

    rows = [r for r in rows if any(cell.strip() for cell in r)]
    if not rows:
        raise KiCadImportError("File is empty.")

    index = _build_index(rows[0])
    required = ("ref", "x", "y", "rot")
    missing = [r for r in required if r not in index]
    if missing:
        raise KiCadImportError(
            "Missing required column(s): "
            + ", ".join(missing)
            + f". Found header: {rows[0]}"
        )

    sides_lower = {s.lower() for s in sides}
    components: List[Component] = []
    for row in rows[1:]:
        if len(row) <= max(index.values()):
            continue

        def get(field: str, default: str = "") -> str:
            i = index.get(field)
            return row[i].strip() if i is not None and i < len(row) else default

        side = (get("side") or "top").lower()
        if sides_lower and side not in sides_lower:
            continue

        try:
            comp = Component(
                ref=get("ref"),
                val=get("val"),
                package=get("package"),
                x=float(get("x", "0") or 0),
                y=float(get("y", "0") or 0),
                kicad_rot=float(get("rot", "0") or 0),
                side=side,
            )
        except ValueError as exc:
            raise KiCadImportError(
                f"Could not parse numeric value in row: {row} ({exc})"
            ) from exc
        components.append(comp)

    if not components:
        raise KiCadImportError(
            "No components matched the requested side(s): " + ", ".join(sides)
        )
    return components
