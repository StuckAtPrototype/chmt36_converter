"""Persistent, cross-design library.

Stores knowledge that should be reused on every board:

* ``feeders``         - maps ``package|val`` -> preferred stack id, feed width,
                        pick offset and a human comment.
* ``rotation_offsets``- maps a footprint name -> extra degrees to add on top of
                        the base +90 rotation rule (for parts whose pick
                        orientation differs from KiCad's).
* ``defaults``        - base rotation, default height/speed, machine origin.
* ``skip_keywords``   - substrings (matched against ref/package) that should be
                        marked "skip" by default (fiducials, connectors...).

The file lives next to the package in ``data/library.json`` by default.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from typing import Dict, Optional


def default_library_path() -> str:
    here = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(os.path.dirname(here), "data", "library.json")


@dataclass
class FeederEntry:
    stack_id: int
    feed_width: int = 4
    pick_x: float = 0.0
    pick_y: float = 0.0
    comment: str = ""


@dataclass
class Library:
    feeders: Dict[str, FeederEntry] = field(default_factory=dict)
    rotation_offsets: Dict[str, float] = field(default_factory=dict)
    defaults: Dict[str, float] = field(default_factory=dict)
    skip_keywords: list = field(default_factory=list)
    path: str = ""

    # ---- defaults helpers -------------------------------------------------
    @property
    def base_rotation(self) -> float:
        return float(self.defaults.get("base_rotation", 90.0))

    @property
    def default_height(self) -> float:
        return float(self.defaults.get("height", 0.5))

    @property
    def default_speed(self) -> int:
        return int(self.defaults.get("speed", 70))

    @property
    def origin(self) -> tuple:
        return (
            float(self.defaults.get("origin_x", 0.0)),
            float(self.defaults.get("origin_y", 0.0)),
        )

    def rotation_offset_for(self, package: str) -> float:
        return float(self.rotation_offsets.get(package or "", 0.0))

    def should_skip(self, ref: str, package: str) -> bool:
        hay = f"{ref} {package}".lower()
        return any(kw.lower() in hay for kw in self.skip_keywords)

    # ---- persistence ------------------------------------------------------
    @classmethod
    def load(cls, path: Optional[str] = None) -> "Library":
        path = path or default_library_path()
        if not os.path.exists(path):
            lib = cls(path=path)
            lib._apply_builtin_defaults()
            return lib
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        feeders = {
            k: FeederEntry(**v) for k, v in data.get("feeders", {}).items()
        }
        lib = cls(
            feeders=feeders,
            rotation_offsets={k: float(v) for k, v in data.get("rotation_offsets", {}).items()},
            defaults=data.get("defaults", {}),
            skip_keywords=list(data.get("skip_keywords", [])),
            path=path,
        )
        lib._apply_builtin_defaults()
        return lib

    def save(self, path: Optional[str] = None) -> None:
        path = path or self.path or default_library_path()
        os.makedirs(os.path.dirname(path), exist_ok=True)
        data = {
            "feeders": {
                k: {
                    "stack_id": v.stack_id,
                    "feed_width": v.feed_width,
                    "pick_x": v.pick_x,
                    "pick_y": v.pick_y,
                    "comment": v.comment,
                }
                for k, v in self.feeders.items()
            },
            "rotation_offsets": self.rotation_offsets,
            "defaults": self.defaults,
            "skip_keywords": self.skip_keywords,
        }
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
        self.path = path

    def remember_feeder(self, key: str, entry: FeederEntry) -> None:
        self.feeders[key] = entry

    def _apply_builtin_defaults(self) -> None:
        self.defaults.setdefault("base_rotation", 90.0)
        self.defaults.setdefault("height", 0.5)
        self.defaults.setdefault("speed", 70)
        self.defaults.setdefault("origin_x", 0.0)
        self.defaults.setdefault("origin_y", 0.0)
        if not self.skip_keywords:
            self.skip_keywords = ["Fiducial", "REF**"]
