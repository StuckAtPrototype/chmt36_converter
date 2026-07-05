"""Verify the rotation rule against the known AirCube example pairs.

These (kicad_rot -> chm_angle) pairs were read directly from the first board
of the known-good panel file vs. the KiCad position file, for parts that were
NOT hand-tweaked.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from chmt.models import Component
from chmt.rotation import base_angle, compute_angle, normalize_angle


# (kicad_rot, expected_chm_angle) for un-tweaked parts in the reference file.
KNOWN_PAIRS = [
    (180, 270),   # C9, C11, C14, C15, D5
    (-90, 0),     # C10, C12, C13, R4, R5, R11, R19, R20
    (0, 90),      # LED1/2/3, P1, fiducials
    (90, 180),    # R1, R9, R17, R18, U7
    (270, 0),     # equivalent to -90
    (360, 90),    # wrap
]


def test_base_angle_rule():
    for kicad_rot, expected in KNOWN_PAIRS:
        got = base_angle(kicad_rot, base_rotation=90.0)
        assert got == expected, f"kicad {kicad_rot} -> {got}, expected {expected}"


def test_normalize():
    assert normalize_angle(-90) == 270
    assert normalize_angle(450) == 90
    assert normalize_angle(0) == 0
    assert normalize_angle(360) == 0


def test_manual_override_wins():
    c = Component(ref="C1", val="1uF", package="C_0603_1608Metric",
                  x=0, y=0, kicad_rot=0, angle_override=45)
    assert compute_angle(c, base_rotation=90.0) == 45


def test_footprint_offset_applied():
    c = Component(ref="Q1", val="BSS138", package="SOT-23",
                  x=0, y=0, kicad_rot=0)
    # base would be 90; with +180 offset -> 270.
    assert compute_angle(c, base_rotation=90.0, footprint_offset=180) == 270


if __name__ == "__main__":
    test_base_angle_rule()
    test_normalize()
    test_manual_override_wins()
    test_footprint_offset_applied()
    print("rotation tests OK")
