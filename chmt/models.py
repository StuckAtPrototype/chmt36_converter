"""Core data structures for the CHM-T36 converter.

These dataclasses are the single in-memory representation that the importer,
assigner, rotation engine, validator and exporter all operate on. They also
know how to (de)serialize themselves to plain dicts so a whole design can be
saved as a project ``.json`` file and reopened later.
"""

from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import List, Optional


def is_fiducial(ref: str, package: str) -> bool:
    """True for fiducial / alignment marks (vision targets, not placed parts)."""
    pkg = (package or "").lower()
    r = (ref or "").upper()
    return ("fiducial" in pkg or r.startswith("FID") or r.startswith("REF**"))


def feeder_key(package: str, val: str) -> str:
    """Stable key used to group identical parts onto the same reel/feeder.

    A component is considered "the same part" when both its footprint
    (package) and value match. Matching is case-insensitive and ignores
    extra whitespace so e.g. "10K" and "10k" land on a single reel (which is
    how the known-good reference file does it). This key is reused across
    designs by the persistent library so a given part always lands on the
    same stack.
    """
    p = " ".join((package or "").split()).casefold()
    v = " ".join((val or "").split()).casefold()
    return f"{p}|{v}"


@dataclass
class Component:
    """A single placement (one part on the board)."""

    ref: str
    val: str
    package: str
    x: float
    y: float
    kicad_rot: float
    side: str = "top"

    # Manual angle override. When set it wins over the computed rotation.
    angle_override: Optional[float] = None

    # CHM machine placement parameters.
    head: int = 1
    stack_id: Optional[int] = None
    skip: int = 0
    speed: int = 70
    height: float = 0.5

    @property
    def key(self) -> str:
        return feeder_key(self.package, self.val)

    @property
    def is_fiducial(self) -> bool:
        return is_fiducial(self.ref, self.package)

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "Component":
        allowed = {f for f in cls.__dataclass_fields__}  # type: ignore[attr-defined]
        return cls(**{k: v for k, v in d.items() if k in allowed})


@dataclass
class FeederStack:
    """A reel/feeder definition (the CHM "stack")."""

    stack_id: int
    pick_x: float = 0.0
    pick_y: float = 0.0
    feed_width: int = 4
    comment: str = ""

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "FeederStack":
        allowed = {f for f in cls.__dataclass_fields__}  # type: ignore[attr-defined]
        return cls(**{k: v for k, v in d.items() if k in allowed})


@dataclass
class Project:
    """A full design ready to be exported to the CHM-T36."""

    components: List[Component] = field(default_factory=list)
    stacks: List[FeederStack] = field(default_factory=list)

    # Machine origin offset (section 0 in the CHM file).
    origin_x: float = 0.0
    origin_y: float = 0.0

    # Global by-hand nudge applied to every X/Y on export.
    offset_x: float = 0.0
    offset_y: float = 0.0

    source_file: str = ""

    def stack_by_id(self, stack_id: Optional[int]) -> Optional[FeederStack]:
        if stack_id is None:
            return None
        for s in self.stacks:
            if s.stack_id == stack_id:
                return s
        return None

    def next_stack_id(self) -> int:
        return (max((s.stack_id for s in self.stacks), default=0)) + 1

    def to_dict(self) -> dict:
        return {
            "components": [c.to_dict() for c in self.components],
            "stacks": [s.to_dict() for s in self.stacks],
            "origin_x": self.origin_x,
            "origin_y": self.origin_y,
            "offset_x": self.offset_x,
            "offset_y": self.offset_y,
            "source_file": self.source_file,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "Project":
        return cls(
            components=[Component.from_dict(c) for c in d.get("components", [])],
            stacks=[FeederStack.from_dict(s) for s in d.get("stacks", [])],
            origin_x=float(d.get("origin_x", 0.0)),
            origin_y=float(d.get("origin_y", 0.0)),
            offset_x=float(d.get("offset_x", 0.0)),
            offset_y=float(d.get("offset_y", 0.0)),
            source_file=d.get("source_file", ""),
        )
