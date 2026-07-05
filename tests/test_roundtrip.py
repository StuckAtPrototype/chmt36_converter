"""End-to-end: import a KiCad-style CSV, assign, export, and check the CHM
format constraints (sections, GBK-encodability, rotation, number format)."""

import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from chmt import assigner, chm_export
from chmt.chm_export import fmt_num
from chmt.kicad_import import parse_kicad_pos
from chmt.library import Library
from chmt.models import Project


SAMPLE = (
    "Ref,Val,Package,PosX,PosY,Rot,Side\r\n"
    '"C9","47uF","C_0603_1608Metric",7.700000,10.100000,180.000000,top\r\n'
    '"C10","1uF","C_0603_1608Metric",7.700000,5.600000,-90.000000,top\r\n'
    '"LED1","RGB","IN-PI15_INL",21.000000,23.474980,0.000000,top\r\n'
    '"R1","10K","R_0603_1608Metric",12.337500,27.900000,90.000000,top\r\n'
    '"REF**","Fid","Fiducial_0.5mm_Mask1.5mm",8.000000,1.500000,0.000000,top\r\n'
    '"B1","x","C_0603_1608Metric",1.0,1.0,0.0,bottom\r\n'
)


def _fresh_lib():
    """A deterministic, empty library (independent of the saved library.json)."""
    return Library(skip_keywords=["Fiducial", "REF**"])


def _load_sample(sides=("top",)):
    with tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False,
                                     encoding="utf-8", newline="") as f:
        f.write(SAMPLE)
        path = f.name
    try:
        return parse_kicad_pos(path, sides=sides)
    finally:
        os.unlink(path)


def test_fmt_num():
    assert fmt_num(8.0) == "8"
    assert fmt_num(40.025) == "40.03"
    assert fmt_num(18.04) == "18.04"
    assert fmt_num(1.5) == "1.5"
    assert fmt_num(0) == "0"


def test_import_side_filter():
    top = _load_sample(("top",))
    assert len(top) == 5
    both = _load_sample(("top", "bottom"))
    assert len(both) == 6


def test_export_structure_and_rotation():
    lib = _fresh_lib()
    project = Project(components=_load_sample(("top",)))
    assigner.auto_assign(project, lib)

    text = chm_export.export_chm_string(project, lib)

    # Sections present.
    assert "原点偏移" in text
    assert "料栈偏移" in text
    assert "拼板1" in text
    assert "贴头号" in text
    assert "65535,3,0,0" in text

    # GBK-encodable (the machine requirement).
    text.encode("gbk")

    # CRLF line endings.
    assert "\r\n" in text

    # Rotation rule: C9 180 -> 270, C10 -90 -> 0, LED1 0 -> 90, R1 90 -> 180.
    lines = text.splitlines()
    place = [l for l in lines if l and l[0].isdigit() and l.split(",")[0].isdigit()
             and len(l.split(",")) >= 11]
    by_ref = {l.split(",")[9]: l.split(",") for l in place}
    assert by_ref["C9"][5] == "270"
    assert by_ref["C10"][5] == "0"
    assert by_ref["LED1"][5] == "90"
    assert by_ref["R1"][5] == "180"


def test_auto_assign_is_idempotent():
    """Re-running auto-assign must NOT create duplicate stacks (the bug that
    produced 92 feeders for a 23-part board)."""
    lib = _fresh_lib()
    project = Project(components=_load_sample(("top",)))
    assigner.auto_assign(project, lib)
    first_count = len(project.stacks)
    first_ids = sorted(s.stack_id for s in project.stacks)
    for _ in range(5):
        assigner.auto_assign(project, lib)
    assert len(project.stacks) == first_count, \
        f"stack count grew: {first_count} -> {len(project.stacks)}"
    assert sorted(s.stack_id for s in project.stacks) == first_ids
    # Stacks are numbered compactly from 1.
    assert first_ids == list(range(1, first_count + 1))


def test_auto_assign_preserves_existing_reels():
    """Imported reels (numbers, offsets) must survive a later auto-assign."""
    from chmt.models import FeederStack
    lib = _fresh_lib()
    project = Project(components=_load_sample(("top",)))
    # Simulate a CHM import: real reel for 47uF on stack 9 with real offsets.
    fid_key = "c_0603_1608metric|47uf"
    project.stacks = [FeederStack(stack_id=9, pick_x=-0.09, pick_y=0.11,
                                  feed_width=4, comment="0603 47uF")]
    for c in project.components:
        if c.key == fid_key:
            c.stack_id = 9
    assigner.auto_assign(project, lib)
    s9 = [s for s in project.stacks if s.stack_id == 9]
    assert len(s9) == 1, "reel 9 was duplicated/dropped"
    assert s9[0].pick_x == -0.09 and s9[0].pick_y == 0.11, "offsets were zeroed"
    # 47uF parts still on reel 9.
    for c in project.components:
        if c.key == fid_key:
            assert c.stack_id == 9


def test_case_insensitive_value_merge():
    """'10K' and '10k' on the same footprint share one reel."""
    import tempfile, os as _os
    data = (
        "Ref,Val,Package,PosX,PosY,Rot,Side\r\n"
        '"R1","10K","R_0603_1608Metric",1,1,0,top\r\n'
        '"R2","10k","R_0603_1608Metric",2,2,0,top\r\n'
    )
    with tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False,
                                     encoding="utf-8", newline="") as f:
        f.write(data)
        path = f.name
    try:
        project = Project(components=parse_kicad_pos(path))
    finally:
        _os.unlink(path)
    assigner.auto_assign(project, _fresh_lib())
    assert len(project.stacks) == 1
    assert project.components[0].stack_id == project.components[1].stack_id


def test_fiducial_skipped_by_default():
    lib = _fresh_lib()
    project = Project(components=_load_sample(("top",)))
    assigner.auto_assign(project, lib)
    fid = [c for c in project.components if c.ref == "REF**"][0]
    assert fid.skip == 1


def test_export_file_is_gbk():
    lib = _fresh_lib()
    project = Project(components=_load_sample(("top",)))
    assigner.auto_assign(project, lib)
    with tempfile.NamedTemporaryFile(suffix=".csv", delete=False) as f:
        path = f.name
    try:
        chm_export.export_chm(project, path, lib)
        raw = open(path, "rb").read()
        raw.decode("gbk")  # must decode cleanly as GBK
        assert b"\r\n" in raw
    finally:
        os.unlink(path)


if __name__ == "__main__":
    test_fmt_num()
    test_import_side_filter()
    test_export_structure_and_rotation()
    test_auto_assign_is_idempotent()
    test_auto_assign_preserves_existing_reels()
    test_case_insensitive_value_merge()
    test_fiducial_skipped_by_default()
    test_export_file_is_gbk()
    print("roundtrip tests OK")
