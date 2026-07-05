"""Rotation transform from KiCad orientation to CHM-T36 placement angle.

Derived empirically by comparing a known-good CHM panel file against the
KiCad position file it came from (AirCube). For the overwhelming majority of
parts::

    chm_angle = (kicad_rot + 90) mod 360

normalized into ``{0, 90, 180, 270}``. A handful of parts in the reference
file deviate from this; those are exactly the ones that were hand-tweaked or
whose pick orientation differs from KiCad's footprint origin. That class of
exception is handled two ways:

* a per-footprint offset stored in the library (``rotation_offset_for``), and
* a per-part manual override on the component itself (highest priority).
"""

from __future__ import annotations

from typing import Optional

from .models import Component


def normalize_angle(angle: float) -> float:
    """Wrap into [0, 360) and clean up floating point noise.

    Values within a small tolerance of a multiple of 90 are snapped, so the
    common case yields exactly 0/90/180/270 (what the machine expects).
    """
    a = angle % 360.0
    if a < 0:
        a += 360.0
    for cardinal in (0.0, 90.0, 180.0, 270.0, 360.0):
        if abs(a - cardinal) < 1e-6:
            return cardinal % 360.0
    return round(a, 3)


def base_angle(kicad_rot: float, base_rotation: float = 90.0,
               footprint_offset: float = 0.0) -> float:
    """The computed angle ignoring any manual override."""
    return normalize_angle(kicad_rot + base_rotation + footprint_offset)


def compute_angle(component: Component, base_rotation: float = 90.0,
                  footprint_offset: float = 0.0) -> float:
    """Final angle for a component, honoring a manual override if present."""
    if component.angle_override is not None:
        return normalize_angle(component.angle_override)
    return base_angle(component.kicad_rot, base_rotation, footprint_offset)


def computed_without_override(component: Component, base_rotation: float = 90.0,
                              footprint_offset: float = 0.0) -> float:
    """The auto angle, shown alongside the override so the user sees both."""
    return base_angle(component.kicad_rot, base_rotation, footprint_offset)
