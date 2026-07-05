"""Tests for CHM import (feeder build-out) and a round-trip of fmt back."""

import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from chmt.chm_export import export_chm
from chmt.chm_import import CHMImportError, parse_chm
from chmt.library import Library
from chmt.models import Component, FeederStack, Project


def _write_chm(text: str) -> str:
    with tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False,
                                     encoding="gbk", newline="") as f:
        f.write(text)
        return f.name


SAMPLE_CHM = (
    "%,\u539f\u70b9\u504f\u79fb,X,Y,,,,,,,\r\n"
    "65535,0,32.09,5.14\r\n"
    ",,,,,,,,,,\r\n"
    "%,\u6599\u6808\u504f\u79fb,\u6599\u6808\u53f7,X,Y,\u8fdb\u7ed9\u91cf,\u6ce8\u91ca,,,,\r\n"
    "65535,1,1,-0.22,-0.1,4,0603 10uF,,,,\r\n"
    "65535,1,2,-0.06,-0.07,4,0603 1uF,,,,\r\n"
    ",,,,,,,,,,\r\n"
    "%,\u62fc\u677f1,X,Y,,,,,,,\r\n"
    "65535,3,0,0,,,,,,,\r\n"
    ",,,,,,,,,,\r\n"
    "%,\u8d34\u5934\u53f7,\u6599\u6808\u53f7,X,Y,\u89d2\u5ea6,\u9ad8\u5ea6,\u8df3\u8fc7,\u901f\u5ea6,\u8bf4\u660e,\u6ce8\u91ca\r\n"
    "0,1,2,35.2,18.04,90,0.5,0,70,C5,1uF\r\n"
    "1,1,1,31,10.9,0,0.5,0,70,C21,10uF\r\n"
)


def test_parse_chm_basic():
    path = _write_chm(SAMPLE_CHM)
    try:
        data = parse_chm(path)
    finally:
        os.unlink(path)
    assert data.origin_x == 32.09 and data.origin_y == 5.14
    assert len(data.stacks) == 2
    s1 = {s.stack_id: s for s in data.stacks}
    assert s1[1].pick_x == -0.22 and s1[1].comment == "0603 10uF"
    assert len(data.placements) == 2
    refs = {p.ref: p.stack_id for p in data.placements}
    assert refs["C5"] == 2 and refs["C21"] == 1


def test_parse_chm_rejects_garbage():
    path = _write_chm("hello,world\r\nfoo,bar\r\n")
    try:
        ok = False
        try:
            parse_chm(path)
        except CHMImportError:
            ok = True
        assert ok
    finally:
        os.unlink(path)


def test_chm_export_reads_back_with_parser():
    """A file we export should be parseable by our own importer."""
    project = Project(
        components=[
            Component(ref="C1", val="1uF", package="C_0603_1608Metric",
                      x=1.0, y=2.0, kicad_rot=0, stack_id=1),
        ],
        stacks=[FeederStack(stack_id=1, pick_x=-0.1, pick_y=0.2,
                            feed_width=4, comment="0603 1uF")],
        origin_x=32.09, origin_y=5.14,
    )
    with tempfile.NamedTemporaryFile(suffix=".csv", delete=False) as f:
        path = f.name
    try:
        export_chm(project, path, Library.load())
        data = parse_chm(path)
    finally:
        os.unlink(path)
    assert data.origin_x == 32.09
    assert len(data.stacks) == 1 and data.stacks[0].pick_x == -0.1
    assert data.placements[0].ref == "C1" and data.placements[0].stack_id == 1


if __name__ == "__main__":
    test_parse_chm_basic()
    test_parse_chm_rejects_garbage()
    test_chm_export_reads_back_with_parser()
    print("chm_import tests OK")
