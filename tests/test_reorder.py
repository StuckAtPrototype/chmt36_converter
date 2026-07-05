"""Drag/move reordering of placements must change the export record order."""

import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtWidgets import QApplication

from chmt.gui.components_table import ComponentTableModel
from chmt.library import Library
from chmt.models import Component, Project

_app = QApplication.instance() or QApplication([])


def _project():
    comps = [
        Component(ref=f"C{i}", val="1uF", package="C_0603_1608Metric",
                  x=i, y=i, kicad_rot=0, stack_id=1)
        for i in range(1, 6)
    ]
    return Project(components=comps)


def _refs(project):
    return [c.ref for c in project.components]


def test_move_rows_to_top():
    p = _project()
    m = ComponentTableModel(p, Library.load())
    m.move_rows([3], 0)  # move C4 to the front
    assert _refs(p) == ["C4", "C1", "C2", "C3", "C5"]


def test_move_rows_to_end():
    p = _project()
    m = ComponentTableModel(p, Library.load())
    m.move_rows([0], 5)  # move C1 to the end
    assert _refs(p) == ["C2", "C3", "C4", "C5", "C1"]


def test_move_block():
    p = _project()
    m = ComponentTableModel(p, Library.load())
    m.move_rows([0, 1], 5)  # move C1,C2 to the end keeping their order
    assert _refs(p) == ["C3", "C4", "C5", "C1", "C2"]


def test_move_up_down():
    p = _project()
    m = ComponentTableModel(p, Library.load())
    assert m.move_down([0]) == [1]
    assert _refs(p) == ["C2", "C1", "C3", "C4", "C5"]
    assert m.move_up([1]) == [0]
    assert _refs(p) == ["C1", "C2", "C3", "C4", "C5"]


def test_group_by_value():
    comps = [
        Component(ref="C1", val="0.1uF", package="C_0603", x=0, y=0, kicad_rot=0),
        Component(ref="C2", val="10uF", package="C_0603", x=0, y=0, kicad_rot=0),
        Component(ref="C3", val="0.1uF", package="C_0603", x=0, y=0, kicad_rot=0),
        Component(ref="C4", val="1uF", package="C_0603", x=0, y=0, kicad_rot=0),
        Component(ref="C5", val="10uF", package="C_0603", x=0, y=0, kicad_rot=0),
    ]
    p = Project(components=comps)
    m = ComponentTableModel(p, Library.load())
    m.group_by("val")
    vals = [c.val for c in p.components]
    # Like values are contiguous, and natural order: 0.1uF < 1uF < 10uF.
    assert vals == ["0.1uF", "0.1uF", "1uF", "10uF", "10uF"]
    # Stable within a group (C1 before C3).
    assert [c.ref for c in p.components if c.val == "0.1uF"] == ["C1", "C3"]


def test_group_by_value_serpentine():
    # Two rows (y~0 and y~10) of one value; snake should sweep
    # left->right on the low band then right->left on the high band.
    comps = [
        Component(ref="A", val="0.1uF", package="C", x=0, y=0, kicad_rot=0),
        Component(ref="B", val="0.1uF", package="C", x=10, y=0, kicad_rot=0),
        Component(ref="C", val="0.1uF", package="C", x=0, y=10, kicad_rot=0),
        Component(ref="D", val="0.1uF", package="C", x=10, y=10, kicad_rot=0),
    ]
    p = Project(components=comps)
    m = ComponentTableModel(p, Library.load())
    m.group_by("val", serpentine=True, band=5.0)
    # band 0: x ascending (A,B); band 1: x descending (D,C)
    assert [c.ref for c in p.components] == ["A", "B", "D", "C"]


def test_pin_fiducials_top():
    comps = [
        Component(ref="C1", val="1uF", package="C_0603", x=0, y=0, kicad_rot=0),
        Component(ref="REF**", val="Fid", package="Fiducial_0.5mm", x=1, y=1, kicad_rot=0),
        Component(ref="C2", val="1uF", package="C_0603", x=0, y=0, kicad_rot=0),
        Component(ref="REF**", val="Fid", package="Fiducial_0.5mm", x=2, y=2, kicad_rot=0),
    ]
    p = Project(components=comps)
    m = ComponentTableModel(p, Library.load())
    assert m.pin_fiducials_top() is True
    refs = [c.ref for c in p.components]
    assert refs[:2] == ["REF**", "REF**"]
    assert refs[2:] == ["C1", "C2"]
    # idempotent
    assert m.pin_fiducials_top() is False


def test_group_keeps_fiducials_first():
    comps = [
        Component(ref="C1", val="1uF", package="C_0603", x=0, y=0, kicad_rot=0),
        Component(ref="FID1", val="Fid", package="Fiducial", x=1, y=1, kicad_rot=0),
        Component(ref="C2", val="0.1uF", package="C_0603", x=0, y=0, kicad_rot=0),
    ]
    p = Project(components=comps)
    m = ComponentTableModel(p, Library.load())
    m.group_by("val", fiducials_first=True)
    assert p.components[0].ref == "FID1"


if __name__ == "__main__":
    test_move_rows_to_top()
    test_move_rows_to_end()
    test_move_block()
    test_move_up_down()
    test_group_by_value()
    test_group_by_value_serpentine()
    test_pin_fiducials_top()
    test_group_keeps_fiducials_first()
    print("reorder tests OK")
