"""Dialog to view and edit the persistent library.

Two tabs: per-footprint rotation offsets, and global defaults (base rotation,
height, speed, machine origin). Changes are written back to ``library.json``
when the user clicks Save.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QTabWidget, QWidget, QTableWidget,
    QTableWidgetItem, QPushButton, QFormLayout, QDoubleSpinBox, QSpinBox,
    QHeaderView, QLabel, QMessageBox,
)

from ..library import Library


class LibraryDialog(QDialog):
    def __init__(self, library: Library, parent=None):
        super().__init__(parent)
        self.library = library
        self.setWindowTitle("Library - feeder map, rotation offsets & defaults")
        self.resize(560, 480)

        layout = QVBoxLayout(self)
        tabs = QTabWidget()
        layout.addWidget(tabs)

        tabs.addTab(self._build_rotation_tab(), "Rotation offsets")
        tabs.addTab(self._build_feeder_tab(), "Feeder map")
        tabs.addTab(self._build_defaults_tab(), "Defaults")

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        self.btn_save = QPushButton("Save")
        self.btn_close = QPushButton("Close")
        btn_row.addWidget(self.btn_save)
        btn_row.addWidget(self.btn_close)
        layout.addLayout(btn_row)
        self.btn_save.clicked.connect(self._save)
        self.btn_close.clicked.connect(self.reject)

    # ---- rotation offsets -------------------------------------------------
    def _build_rotation_tab(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.addWidget(QLabel("Extra degrees added (on top of base rotation) per footprint:"))
        self.rot_table = QTableWidget(0, 2)
        self.rot_table.setHorizontalHeaderLabels(["Footprint", "Offset (deg)"])
        self.rot_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        v.addWidget(self.rot_table)
        for fp, off in sorted(self.library.rotation_offsets.items()):
            self._append_rot_row(fp, off)
        row = QHBoxLayout()
        add = QPushButton("Add")
        rem = QPushButton("Remove")
        add.clicked.connect(lambda: self._append_rot_row("", 0.0))
        rem.clicked.connect(lambda: self.rot_table.removeRow(self.rot_table.currentRow()))
        row.addWidget(add)
        row.addWidget(rem)
        row.addStretch(1)
        v.addLayout(row)
        return w

    def _append_rot_row(self, footprint: str, offset: float) -> None:
        r = self.rot_table.rowCount()
        self.rot_table.insertRow(r)
        self.rot_table.setItem(r, 0, QTableWidgetItem(footprint))
        item = QTableWidgetItem(str(offset))
        item.setTextAlignment(Qt.AlignCenter)
        self.rot_table.setItem(r, 1, item)

    # ---- feeder map (read-only view) -------------------------------------
    def _build_feeder_tab(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.addWidget(QLabel("Remembered feeder assignments (package | value -> stack):"))
        table = QTableWidget(0, 5)
        table.setHorizontalHeaderLabels(["Part key", "Stack", "Feed", "Pick X", "Pick Y"])
        table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        for key, entry in sorted(self.library.feeders.items()):
            r = table.rowCount()
            table.insertRow(r)
            table.setItem(r, 0, QTableWidgetItem(key))
            table.setItem(r, 1, QTableWidgetItem(str(entry.stack_id)))
            table.setItem(r, 2, QTableWidgetItem(str(entry.feed_width)))
            table.setItem(r, 3, QTableWidgetItem(str(entry.pick_x)))
            table.setItem(r, 4, QTableWidgetItem(str(entry.pick_y)))
        self.feeder_table = table
        v.addWidget(table)
        clear = QPushButton("Clear all remembered feeders")
        clear.clicked.connect(self._clear_feeders)
        v.addWidget(clear)
        return w

    def _clear_feeders(self) -> None:
        if QMessageBox.question(self, "Clear feeders",
                                "Remove all remembered feeder assignments?") == QMessageBox.Yes:
            self.library.feeders.clear()
            self.feeder_table.setRowCount(0)

    # ---- defaults ---------------------------------------------------------
    def _build_defaults_tab(self) -> QWidget:
        w = QWidget()
        form = QFormLayout(w)
        self.base_rot = QDoubleSpinBox()
        self.base_rot.setRange(-360, 360)
        self.base_rot.setValue(self.library.base_rotation)
        self.height = QDoubleSpinBox()
        self.height.setRange(0, 50)
        self.height.setSingleStep(0.1)
        self.height.setValue(self.library.default_height)
        self.speed = QSpinBox()
        self.speed.setRange(1, 100)
        self.speed.setValue(self.library.default_speed)
        ox, oy = self.library.origin
        self.origin_x = QDoubleSpinBox()
        self.origin_x.setRange(-1000, 1000)
        self.origin_x.setValue(ox)
        self.origin_y = QDoubleSpinBox()
        self.origin_y.setRange(-1000, 1000)
        self.origin_y.setValue(oy)

        form.addRow("Base rotation (deg)", self.base_rot)
        form.addRow("Default height", self.height)
        form.addRow("Default speed", self.speed)
        form.addRow("Origin X", self.origin_x)
        form.addRow("Origin Y", self.origin_y)
        return w

    # ---- save -------------------------------------------------------------
    def _save(self) -> None:
        offsets = {}
        for r in range(self.rot_table.rowCount()):
            fp_item = self.rot_table.item(r, 0)
            off_item = self.rot_table.item(r, 1)
            if not fp_item or not fp_item.text().strip():
                continue
            try:
                offsets[fp_item.text().strip()] = float(off_item.text()) if off_item else 0.0
            except ValueError:
                continue
        self.library.rotation_offsets = offsets
        self.library.defaults["base_rotation"] = self.base_rot.value()
        self.library.defaults["height"] = self.height.value()
        self.library.defaults["speed"] = self.speed.value()
        self.library.defaults["origin_x"] = self.origin_x.value()
        self.library.defaults["origin_y"] = self.origin_y.value()
        try:
            self.library.save()
        except OSError as exc:
            QMessageBox.critical(self, "Save failed", str(exc))
            return
        self.accept()
