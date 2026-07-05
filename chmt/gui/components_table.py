"""Editable components table (model + view).

Presents every placement as a row. Most columns are directly editable; the
"Computed" angle column is read-only and always reflects the live rotation
rule so you can see what the auto-rotation produced versus any manual
override you typed. Rows with problems (no feeder, non-cardinal angle) are
tinted so they stand out.
"""

from __future__ import annotations

from typing import List, Optional

from PySide6.QtCore import (
    QAbstractTableModel, QByteArray, QMimeData, QModelIndex, Qt, Signal,
)
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QTableView, QAbstractItemView

from ..library import Library
from ..models import Component, Project
from ..rotation import computed_without_override, compute_angle


COLUMNS = [
    ("Ref", "ref"),
    ("Val", "val"),
    ("Package", "package"),
    ("X", "x"),
    ("Y", "y"),
    ("KiCad Rot", "kicad_rot"),
    ("Computed", "_computed"),
    ("Override", "angle_override"),
    ("Stack", "stack_id"),
    ("Head", "head"),
    ("Skip", "skip"),
    ("Speed", "speed"),
    ("Height", "height"),
]

READ_ONLY = {"_computed"}
FLOAT_FIELDS = {"x", "y", "kicad_rot", "angle_override", "height"}
INT_FIELDS = {"stack_id", "head", "skip", "speed"}

ROW_MIME = "application/x-chmt-rows"


class ComponentTableModel(QAbstractTableModel):
    dataChangedExternally = Signal()

    def __init__(self, project: Project, library: Library, parent=None):
        super().__init__(parent)
        self.project = project
        self.library = library

    # ---- Qt model plumbing ------------------------------------------------
    def rowCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self.project.components)

    def columnCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(COLUMNS)

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if role != Qt.DisplayRole:
            return None
        if orientation == Qt.Horizontal:
            return COLUMNS[section][0]
        return section + 1

    def _computed_angle(self, comp: Component) -> float:
        offset = self.library.rotation_offset_for(comp.package)
        return computed_without_override(comp, self.library.base_rotation, offset)

    def _final_angle(self, comp: Component) -> float:
        offset = self.library.rotation_offset_for(comp.package)
        return compute_angle(comp, self.library.base_rotation, offset)

    def _row_tint(self, comp: Component):
        """Light status tint for a row, or None for a normal row."""
        if comp.stack_id is None:
            return QColor(245, 200, 200)   # light red: no feeder
        if comp.skip:
            return QColor(225, 225, 225)   # light grey: skipped
        if self._final_angle(comp) not in (0.0, 90.0, 180.0, 270.0):
            return QColor(255, 247, 214)   # pale yellow: odd angle
        return None

    def data(self, index: QModelIndex, role=Qt.DisplayRole):
        if not index.isValid():
            return None
        comp = self.project.components[index.row()]
        field = COLUMNS[index.column()][1]

        if role in (Qt.DisplayRole, Qt.EditRole):
            if field == "_computed":
                return _fmt(self._computed_angle(comp))
            value = getattr(comp, field)
            if field == "angle_override" and value is None:
                return "" if role == Qt.EditRole else "-"
            if field == "stack_id" and value is None:
                return "" if role == Qt.EditRole else "-"
            if isinstance(value, float):
                return _fmt(value)
            return str(value)

        if role == Qt.BackgroundRole:
            tint = self._row_tint(comp)
            if tint is not None:
                return tint

        if role == Qt.TextAlignmentRole:
            if field not in ("ref", "val", "package"):
                return int(Qt.AlignCenter)

        return None

    def setData(self, index: QModelIndex, value, role=Qt.EditRole) -> bool:
        if role != Qt.EditRole or not index.isValid():
            return False
        comp = self.project.components[index.row()]
        field = COLUMNS[index.column()][1]
        if field in READ_ONLY:
            return False

        text = str(value).strip()
        try:
            if field in FLOAT_FIELDS:
                if field == "angle_override" and text == "":
                    setattr(comp, field, None)
                else:
                    setattr(comp, field, float(text))
            elif field in INT_FIELDS:
                if field == "stack_id" and text == "":
                    comp.stack_id = None
                else:
                    setattr(comp, field, int(float(text)))
            else:
                setattr(comp, field, text)
        except ValueError:
            return False

        self.dataChanged.emit(index, index)
        # The computed angle may depend on the edited field.
        comp_col = self._column_for("_computed")
        comp_idx = self.index(index.row(), comp_col)
        self.dataChanged.emit(comp_idx, comp_idx)
        self.dataChangedExternally.emit()
        return True

    def flags(self, index: QModelIndex):
        if not index.isValid():
            # Allow dropping onto empty space (drop at end).
            return Qt.ItemIsDropEnabled
        field = COLUMNS[index.column()][1]
        base = Qt.ItemIsEnabled | Qt.ItemIsSelectable
        base |= Qt.ItemIsDragEnabled | Qt.ItemIsDropEnabled
        if field not in READ_ONLY:
            base |= Qt.ItemIsEditable
        return base

    # ---- drag & drop reordering ------------------------------------------
    def supportedDropActions(self):
        return Qt.MoveAction

    def mimeTypes(self):
        return [ROW_MIME]

    def mimeData(self, indexes):
        rows = sorted({i.row() for i in indexes if i.isValid()})
        data = QMimeData()
        data.setData(ROW_MIME, QByteArray(",".join(str(r) for r in rows).encode()))
        return data

    def dropMimeData(self, data, action, row, column, parent):
        if action != Qt.MoveAction or not data.hasFormat(ROW_MIME):
            return False
        payload = bytes(data.data(ROW_MIME)).decode()
        src_rows = [int(x) for x in payload.split(",") if x != ""]
        if not src_rows:
            return False
        if row != -1:
            dest = row
        elif parent.isValid():
            dest = parent.row()
        else:
            dest = self.rowCount()
        self.move_rows(src_rows, dest)
        # Return False so the view does not also remove the source rows; we
        # already performed the move in-place.
        return False

    def move_rows(self, src_rows, dest: int):
        comps = self.project.components
        src = sorted(set(r for r in src_rows if 0 <= r < len(comps)))
        if not src:
            return
        moving = [comps[r] for r in src]
        remaining = [c for i, c in enumerate(comps) if i not in set(src)]
        removed_before = sum(1 for r in src if r < dest)
        insert_at = max(0, min(dest - removed_before, len(remaining)))
        self.beginResetModel()
        self.project.components = remaining[:insert_at] + moving + remaining[insert_at:]
        self.endResetModel()
        self.dataChangedExternally.emit()

    def pin_fiducials_top(self) -> bool:
        """Move all fiducials to the top (stable). Returns True if anything moved."""
        comps = self.project.components
        fids = [c for c in comps if c.is_fiducial]
        if not fids:
            return False
        rest = [c for c in comps if not c.is_fiducial]
        new_order = fids + rest
        if new_order == comps:
            return False
        self.beginResetModel()
        self.project.components = new_order
        self.endResetModel()
        self.dataChangedExternally.emit()
        return True

    def group_by(self, field: str, serpentine: bool = False, band: float = 5.0,
                 fiducials_first: bool = True):
        """Reorder placements so like parts are contiguous (stable sort).

        ``field`` is one of 'val', 'package', or 'stack'. Groups are ordered
        naturally (0.1uF < 1uF < 10uF). Within a group the existing relative
        order is preserved (stable) unless ``serpentine`` is set, in which case
        parts are ordered in a snake/boustrophedon path by board position to
        minimise head travel. ``band`` is the row-band height in mm used to
        decide what counts as "the same row" for the snake.

        The export record order follows this order.
        """
        if field == "val":
            gid = lambda c: _natkey(c.val)
            sec = lambda c: _natkey(c.package)
        elif field == "package":
            gid = lambda c: _natkey(c.package)
            sec = lambda c: _natkey(c.val)
        elif field == "stack":
            gid = lambda c: [c.stack_id if c.stack_id is not None else 1 << 30]
            sec = lambda c: []
        else:
            return

        comps = self.project.components
        self.beginResetModel()
        comps.sort(key=lambda c: (gid(c), sec(c)))
        if serpentine:
            from itertools import groupby
            ordered = []
            for _, items in groupby(comps, key=gid):
                ordered.extend(_serpentine(list(items), band))
            comps[:] = ordered
        if fiducials_first:
            comps[:] = [c for c in comps if c.is_fiducial] + \
                       [c for c in comps if not c.is_fiducial]
        self.endResetModel()
        self.dataChangedExternally.emit()

    def move_up(self, rows):
        rows = sorted(set(rows))
        if not rows or rows[0] <= 0:
            return rows
        comps = self.project.components
        for r in rows:
            comps[r - 1], comps[r] = comps[r], comps[r - 1]
        self.refresh()
        return [r - 1 for r in rows]

    def move_down(self, rows):
        rows = sorted(set(rows), reverse=True)
        if not rows or rows[0] >= len(self.project.components) - 1:
            return rows
        comps = self.project.components
        for r in rows:
            comps[r + 1], comps[r] = comps[r], comps[r + 1]
        self.refresh()
        return [r + 1 for r in rows]

    # ---- helpers ----------------------------------------------------------
    def _column_for(self, field: str) -> int:
        for i, (_, f) in enumerate(COLUMNS):
            if f == field:
                return i
        return 0

    def set_field_for_rows(self, rows: List[int], field: str, value) -> None:
        """Bulk-set one field across a set of rows."""
        for r in rows:
            if 0 <= r < len(self.project.components):
                setattr(self.project.components[r], field, value)
        self.refresh()

    def refresh(self) -> None:
        self.beginResetModel()
        self.endResetModel()
        self.dataChangedExternally.emit()


def _fmt(value: float) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value == int(value):
        return str(int(value))
    return f"{value:g}"


def _natkey(text: str):
    """Case-insensitive natural sort key so 0.1uF < 1uF < 10uF."""
    import re
    t = (text or "").casefold()
    return [int(p) if p.isdigit() else p for p in re.split(r"(\d+)", t)]


def _serpentine(items, band: float):
    """Snake path through ``items`` by board position to cut travel.

    Parts are bucketed into horizontal row-bands (``band`` mm tall); bands run
    bottom-to-top, and the X direction alternates each band so the head sweeps
    left, right, left, ... instead of jumping back across the board.
    """
    from itertools import groupby
    if band <= 0:
        band = 1.0
    items = sorted(items, key=lambda c: (round(c.y / band), c.x))
    out = []
    for i, (_, row) in enumerate(groupby(items, key=lambda c: round(c.y / band))):
        row = list(row)
        if i % 2:
            row.reverse()
        out.extend(row)
    return out


class ComponentTableView(QTableView):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.setAlternatingRowColors(True)
        self.setSortingEnabled(False)
        self.horizontalHeader().setStretchLastSection(True)

        # Drag-to-reorder placements (the export order follows the row order,
        # not the C1/C2/... designators).
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setDropIndicatorShown(True)
        self.setDragDropMode(QAbstractItemView.InternalMove)
        self.setDragDropOverwriteMode(False)
        self.verticalHeader().setVisible(True)

        # Use a consistent, clearly-visible selection color (independent of the
        # OS accent colour, and visible even when the table isn't focused).
        self.setStyleSheet(
            "QTableView::item:hover { background: #eaf3fb; }"
            "QTableView::item:selected { background: #4a90d9; color: white; }")

    def selected_rows(self) -> List[int]:
        return sorted({i.row() for i in self.selectionModel().selectedIndexes()})

    def select_rows(self, rows: List[int]) -> None:
        model = self.model()
        if model is None or not rows:
            return
        sel = self.selectionModel()
        sel.clearSelection()
        from PySide6.QtCore import QItemSelection, QItemSelectionModel
        selection = QItemSelection()
        last_col = model.columnCount() - 1
        for r in rows:
            selection.select(model.index(r, 0), model.index(r, last_col))
        sel.select(selection, QItemSelectionModel.Select)
        if rows:
            self.scrollTo(model.index(rows[0], 0))
