"""Feeder / reel ("stack") manager panel.

Lists all defined stacks with their pick offsets, feed width and comment, and
shows how many components use each one. Stacks can be added, edited inline and
removed. Auto-assign and "learn into library" actions live here too.
"""

from __future__ import annotations

from collections import Counter
from typing import List

from PySide6.QtCore import QItemSelection, QItemSelectionModel, Qt, Signal
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QTableWidget,
    QTableWidgetItem, QLabel, QHeaderView, QAbstractItemView,
)

from ..models import FeederStack, Project

STACK_COLS = ["Stack", "Pick X", "Pick Y", "Feed", "Comment", "Used"]


class FeederPanel(QWidget):
    autoAssignRequested = Signal()
    learnRequested = Signal()
    changed = Signal()
    stacksSelected = Signal(list)  # emits the selected stack ids

    def __init__(self, project: Project, parent=None):
        super().__init__(parent)
        self.project = project
        self._building = False
        self._suppress_selection = False
        self._row_stacks: List[int] = []  # row index -> stack id

        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)

        title = QLabel("Feeders / Reels (Stacks)")
        title.setStyleSheet("font-weight: bold;")
        layout.addWidget(title)

        self.table = QTableWidget(0, len(STACK_COLS))
        self.table.setHorizontalHeaderLabels(STACK_COLS)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.table.setStyleSheet(
            "QTableWidget::item:hover { background: #eaf3fb; }"
            "QTableWidget::item:selected { background: #4a90d9; color: white; }")
        self.table.itemChanged.connect(self._on_item_changed)
        self.table.itemSelectionChanged.connect(self._on_selection_changed)
        layout.addWidget(self.table)

        btn_row = QHBoxLayout()
        self.btn_add = QPushButton("Add")
        self.btn_remove = QPushButton("Remove")
        self.btn_auto = QPushButton("Auto-assign")
        self.btn_learn = QPushButton("Save to Library")
        btn_row.addWidget(self.btn_add)
        btn_row.addWidget(self.btn_remove)
        btn_row.addWidget(self.btn_auto)
        btn_row.addWidget(self.btn_learn)
        layout.addLayout(btn_row)

        self.btn_add.clicked.connect(self._add_stack)
        self.btn_remove.clicked.connect(self._remove_stack)
        self.btn_auto.clicked.connect(self.autoAssignRequested.emit)
        self.btn_learn.clicked.connect(self.learnRequested.emit)

        self.refresh()

    def refresh(self) -> None:
        self._building = True
        usage = Counter(c.stack_id for c in self.project.components if c.stack_id is not None)
        stacks = sorted(self.project.stacks, key=lambda s: s.stack_id)
        self._row_stacks = [st.stack_id for st in stacks]
        self.table.setRowCount(len(stacks))
        for row, st in enumerate(stacks):
            values = [
                str(st.stack_id), _g(st.pick_x), _g(st.pick_y),
                _g(st.feed_width), st.comment or "", str(usage.get(st.stack_id, 0)),
            ]
            for col, val in enumerate(values):
                item = QTableWidgetItem(val)
                if col == 5:  # usage column is read-only
                    item.setFlags(item.flags() & ~Qt.ItemIsEditable)
                    item.setTextAlignment(Qt.AlignCenter)
                self.table.setItem(row, col, item)
        self._building = False

    # ---- selection sync ---------------------------------------------------
    def _on_selection_changed(self) -> None:
        if self._suppress_selection or self._building:
            return
        self.stacksSelected.emit(self.selected_stack_ids())

    def selected_stack_ids(self) -> List[int]:
        rows = sorted({i.row() for i in self.table.selectedIndexes()})
        return [self._row_stacks[r] for r in rows if 0 <= r < len(self._row_stacks)]

    def highlight_stacks(self, stack_ids) -> None:
        """Select the rows for the given stack ids without re-emitting."""
        wanted = set(stack_ids)
        self._suppress_selection = True
        sel = self.table.selectionModel()
        sel.clearSelection()
        model = self.table.model()
        last_col = self.table.columnCount() - 1
        selection = QItemSelection()
        first_row = None
        for row, sid in enumerate(self._row_stacks):
            if sid in wanted:
                selection.select(model.index(row, 0), model.index(row, last_col))
                if first_row is None:
                    first_row = row
        if not selection.isEmpty():
            sel.select(selection, QItemSelectionModel.Select)
            item = self.table.item(first_row, 0)
            if item is not None:
                self.table.scrollToItem(item)
        self._suppress_selection = False

    def _on_item_changed(self, item: QTableWidgetItem) -> None:
        if self._building:
            return
        row = item.row()
        stacks = sorted(self.project.stacks, key=lambda s: s.stack_id)
        if row >= len(stacks):
            return
        st = stacks[row]
        col = item.column()
        text = item.text().strip()
        try:
            if col == 0:
                st.stack_id = int(float(text))
            elif col == 1:
                st.pick_x = float(text or 0)
            elif col == 2:
                st.pick_y = float(text or 0)
            elif col == 3:
                st.feed_width = int(float(text or 0))
            elif col == 4:
                st.comment = text
        except ValueError:
            pass
        self.changed.emit()
        self.refresh()

    def _add_stack(self) -> None:
        new_id = self.project.next_stack_id()
        self.project.stacks.append(FeederStack(stack_id=new_id))
        self.refresh()
        self.changed.emit()

    def _remove_stack(self) -> None:
        row = self.table.currentRow()
        stacks = sorted(self.project.stacks, key=lambda s: s.stack_id)
        if 0 <= row < len(stacks):
            target = stacks[row]
            self.project.stacks = [s for s in self.project.stacks if s is not target]
            self.refresh()
            self.changed.emit()


def _g(value: float) -> str:
    if isinstance(value, float) and value == int(value):
        return str(int(value))
    return f"{value:g}"
