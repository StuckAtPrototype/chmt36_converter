"""Main application window.

Layout:
* Toolbar: Import KiCad, Open/Save project, Export CHM, Validate, Library.
* Center: editable components table.
* Right dock: feeder/reel manager.
* Bottom dock: validation results.
* A "Bulk edit" toolbar for setting a field across the current selection
  (rotation override, skip, speed, head, stack).
"""

from __future__ import annotations

import json
import os
from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QMainWindow, QFileDialog, QMessageBox, QDockWidget, QListWidget,
    QToolBar, QInputDialog, QLabel, QStatusBar, QWidget, QVBoxLayout,
    QComboBox, QCheckBox,
)

from .. import assigner, chm_export
from ..chm_import import CHMImportError, parse_chm
from ..kicad_import import KiCadImportError, parse_kicad_pos
from ..library import FeederEntry, Library
from ..models import FeederStack, Project
from ..validation import Severity, summarize, validate, has_errors
from .components_table import ComponentTableModel, ComponentTableView
from .feeder_panel import FeederPanel
from .library_dialog import LibraryDialog


BULK_FIELDS = [
    ("Rotation override", "angle_override", float),
    ("Skip (0/1)", "skip", int),
    ("Speed", "speed", int),
    ("Head", "head", int),
    ("Stack", "stack_id", int),
    ("Height", "height", float),
]


class MainWindow(QMainWindow):
    def __init__(self, library: Optional[Library] = None):
        super().__init__()
        self.setWindowTitle("CHM-T36 Converter")
        self.resize(1180, 720)

        self.library = library or Library.load()
        self.project = Project(origin_x=self.library.origin[0],
                               origin_y=self.library.origin[1])
        self.project_path: Optional[str] = None
        self._dirty = False

        # Central table.
        self.model = ComponentTableModel(self.project, self.library)
        self.table = ComponentTableView()
        self.table.setModel(self.model)
        self.model.dataChangedExternally.connect(self._on_model_changed)
        self.setCentralWidget(self.table)

        self._build_toolbars()
        self._build_docks()

        self.setStatusBar(QStatusBar())
        self._update_status()

    # ---- UI construction --------------------------------------------------
    def _build_toolbars(self) -> None:
        tb = QToolBar("Main")
        tb.setMovable(False)
        self.addToolBar(tb)

        def act(name, slot):
            a = QAction(name, self)
            a.triggered.connect(slot)
            tb.addAction(a)
            return a

        act("Import KiCad", self.import_kicad)
        act("Import CHM feeders", self.import_chm_feeders)
        tb.addSeparator()
        act("Open Project", self.open_project)
        act("Save Project", self.save_project)
        tb.addSeparator()
        act("Auto-assign", self.auto_assign)
        act("Validate", self.run_validation)
        act("Export CHM", self.export_chm)
        tb.addSeparator()
        act("Library", self.edit_library)

        bulk = QToolBar("Bulk edit")
        bulk.setMovable(False)
        self.addToolBar(Qt.BottomToolBarArea, bulk)
        bulk.addWidget(QLabel(" Order: "))
        up = QAction("Move Up", self)
        up.triggered.connect(self.move_rows_up)
        bulk.addAction(up)
        down = QAction("Move Down", self)
        down.triggered.connect(self.move_rows_down)
        bulk.addAction(down)
        bulk.addSeparator()
        bulk.addWidget(QLabel(" Group by: "))
        self.group_combo = QComboBox()
        self.group_combo.addItems(["Value", "Package", "Reel/Stack"])
        bulk.addWidget(self.group_combo)
        self.snake_check = QCheckBox("snake within group")
        self.snake_check.setToolTip(
            "Order parts inside each group along a snake path by board position "
            "to minimise pick-and-place head travel.")
        bulk.addWidget(self.snake_check)
        self.fiducials_first_check = QCheckBox("fiducials first")
        self.fiducials_first_check.setChecked(True)
        self.fiducials_first_check.setToolTip(
            "Always keep fiducial/alignment marks at the top of the placement "
            "order (they're still editable). Applied on import and when grouping.")
        self.fiducials_first_check.toggled.connect(self._on_fiducials_first_toggled)
        bulk.addWidget(self.fiducials_first_check)
        grp = QAction("Group", self)
        grp.triggered.connect(self.group_components)
        bulk.addAction(grp)
        bulk.addSeparator()
        bulk.addWidget(QLabel(" Bulk edit selection: "))
        for label, field, caster in BULK_FIELDS:
            a = QAction(label, self)
            a.triggered.connect(lambda _=False, f=field, c=caster, l=label: self._bulk_edit(f, c, l))
            bulk.addAction(a)

    def _build_docks(self) -> None:
        self.feeder_panel = FeederPanel(self.project)
        self.feeder_panel.autoAssignRequested.connect(self.auto_assign)
        self.feeder_panel.learnRequested.connect(self.learn_library)
        self.feeder_panel.changed.connect(self._on_model_changed)
        self.feeder_panel.stacksSelected.connect(self._on_feeder_selected)
        dock = QDockWidget("Feeders", self)
        dock.setWidget(self.feeder_panel)
        self.addDockWidget(Qt.RightDockWidgetArea, dock)

        # Two-way highlight between parts and the feeder they sit on.
        self._sync_guard = False
        self.table.selectionModel().selectionChanged.connect(self._on_parts_selected)

        self.issues_list = QListWidget()
        vdock = QDockWidget("Validation", self)
        container = QWidget()
        lay = QVBoxLayout(container)
        lay.setContentsMargins(2, 2, 2, 2)
        lay.addWidget(self.issues_list)
        vdock.setWidget(container)
        self.addDockWidget(Qt.BottomDockWidgetArea, vdock)

    # ---- actions ----------------------------------------------------------
    def import_kicad(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Import KiCad position CSV", "", "CSV files (*.csv);;All files (*)")
        if not path:
            return
        sides_choice, ok = QInputDialog.getItem(
            self, "Side", "Import which side(s)?",
            ["top only", "bottom only", "both"], 0, False)
        if not ok:
            return
        sides = {"top only": ("top",), "bottom only": ("bottom",),
                 "both": ("top", "bottom")}[sides_choice]
        try:
            components = parse_kicad_pos(path, sides=sides)
        except KiCadImportError as exc:
            QMessageBox.critical(self, "Import failed", str(exc))
            return

        self.project.components = components
        self.project.stacks = []
        self.project.source_file = path
        new_keys = assigner.auto_assign(self.project, self.library)
        self._pin_fiducials_if_enabled()
        self.model.refresh()
        self.feeder_panel.refresh()
        self._dirty = True
        self._update_status()
        msg = f"Imported {len(components)} components from {os.path.basename(path)}."
        if new_keys:
            msg += f" {len(new_keys)} new footprint(s) not in library."
        self.statusBar().showMessage(msg, 8000)

    def import_chm_feeders(self) -> None:
        """Build the feeder list from a known-good CHM file.

        Loads the real origin offset, the real reel/stack definitions (pick
        offsets, feed widths, comments) and - when KiCad parts are loaded -
        matches them to the CHM placements by reference designator so each
        part gets its proven reel. Learned mappings are saved to the library.
        """
        path, _ = QFileDialog.getOpenFileName(
            self, "Import CHM file (build feeders)", "",
            "CSV files (*.csv);;All files (*)")
        if not path:
            return
        try:
            data = parse_chm(path)
        except CHMImportError as exc:
            QMessageBox.critical(self, "CHM import failed", str(exc))
            return

        self.project.origin_x = data.origin_x
        self.project.origin_y = data.origin_y
        self.project.stacks = [
            FeederStack(stack_id=s.stack_id, pick_x=s.pick_x, pick_y=s.pick_y,
                        feed_width=s.feed_width, comment=s.comment)
            for s in data.stacks
        ]
        self.library.defaults["origin_x"] = data.origin_x
        self.library.defaults["origin_y"] = data.origin_y

        ref_to_stack = {}
        for p in data.placements:
            if p.ref and p.stack_id is not None and p.ref not in ref_to_stack:
                ref_to_stack[p.ref] = p.stack_id
        stack_by_id = {s.stack_id: s for s in self.project.stacks}

        matched = 0
        for comp in self.project.components:
            sid = ref_to_stack.get(comp.ref)
            if sid is None:
                continue
            comp.stack_id = sid
            matched += 1
            st = stack_by_id.get(sid)
            if st is not None:
                self.library.remember_feeder(comp.key, FeederEntry(
                    stack_id=sid, feed_width=st.feed_width,
                    pick_x=st.pick_x, pick_y=st.pick_y, comment=st.comment))

        # Fill any parts not matched by reference using their part type
        # (non-destructive: the imported reels above are left untouched).
        filled = 0
        if self.project.components:
            assigner.auto_assign(self.project, self.library)
            filled = sum(1 for c in self.project.components if c.stack_id is not None) - matched
            self._pin_fiducials_if_enabled()

        try:
            self.library.save()
        except OSError as exc:
            QMessageBox.warning(self, "Library not saved", str(exc))

        self.model.refresh()
        self.feeder_panel.refresh()
        self._on_model_changed()

        msg = (f"Imported {len(data.stacks)} feeders; "
               f"origin set to {data.origin_x}, {data.origin_y}.")
        if self.project.components:
            still_unassigned = [c.ref for c in self.project.components if c.stack_id is None]
            msg += (f"\nMatched {matched}/{len(self.project.components)} parts to their "
                    f"proven reel by reference; the rest were auto-assigned by part type.")
            if still_unassigned:
                preview = ", ".join(still_unassigned[:10])
                msg += f"\nStill unassigned: {preview}"
        else:
            msg += "\nLoad a KiCad file, then Auto-assign to map parts to these reels."
        QMessageBox.information(self, "CHM feeders imported", msg)

    def group_components(self) -> None:
        choice = self.group_combo.currentText()
        field = {"Value": "val", "Package": "package", "Reel/Stack": "stack"}[choice]
        snake = self.snake_check.isChecked()
        self.model.group_by(field, serpentine=snake,
                            fiducials_first=self.fiducials_first_check.isChecked())
        self.feeder_panel.refresh()
        self._dirty = True
        extra = " (snake order)" if snake else ""
        self.statusBar().showMessage(f"Grouped placements by {choice}{extra}.", 4000)

    def _pin_fiducials_if_enabled(self) -> None:
        if self.fiducials_first_check.isChecked():
            self.model.pin_fiducials_top()

    def _on_fiducials_first_toggled(self, checked: bool) -> None:
        if checked and self.project.components:
            self.model.pin_fiducials_top()
            self.feeder_panel.refresh()
            self._dirty = True

    def move_rows_up(self) -> None:
        rows = self.table.selected_rows()
        if not rows:
            return
        new_rows = self.model.move_up(rows)
        self.table.select_rows(new_rows)
        self._dirty = True

    def move_rows_down(self) -> None:
        rows = self.table.selected_rows()
        if not rows:
            return
        new_rows = self.model.move_down(rows)
        self.table.select_rows(new_rows)
        self._dirty = True

    def auto_assign(self) -> None:
        if not self.project.components:
            return
        new_keys = assigner.auto_assign(self.project, self.library)
        self.model.refresh()
        self.feeder_panel.refresh()
        self._dirty = True
        if new_keys:
            self.statusBar().showMessage(
                f"Auto-assigned. {len(new_keys)} new footprint(s) flagged.", 6000)
        else:
            self.statusBar().showMessage("Auto-assigned all components.", 4000)

    def learn_library(self) -> None:
        assigner.learn_into_library(self.project, self.library)
        try:
            self.library.save()
        except OSError as exc:
            QMessageBox.critical(self, "Save failed", str(exc))
            return
        self.statusBar().showMessage("Feeder assignments saved to library.", 4000)

    def run_validation(self) -> bool:
        issues = validate(self.project, self.library)
        self.issues_list.clear()
        for issue in issues:
            self.issues_list.addItem(str(issue))
        if not issues:
            self.issues_list.addItem("OK - no issues.")
        self.statusBar().showMessage(summarize(issues), 6000)
        return not has_errors(issues)

    def export_chm(self) -> None:
        if not self.project.components:
            QMessageBox.information(self, "Nothing to export", "Import a KiCad file first.")
            return
        ok = self.run_validation()
        if not ok:
            if QMessageBox.warning(
                self, "Validation errors",
                "There are validation ERRORS. Export anyway?",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
                return
        path, _ = QFileDialog.getSaveFileName(
            self, "Export CHM CSV", "", "CSV files (*.csv);;All files (*)")
        if not path:
            return
        try:
            chm_export.export_chm(self.project, path, self.library)
        except OSError as exc:
            QMessageBox.critical(self, "Export failed", str(exc))
            return
        self.statusBar().showMessage(f"Exported CHM file: {os.path.basename(path)}", 6000)

    def edit_library(self) -> None:
        dlg = LibraryDialog(self.library, self)
        if dlg.exec():
            self.model.refresh()
            self.statusBar().showMessage("Library updated.", 4000)

    def open_project(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Open project", "", "Project JSON (*.json);;All files (*)")
        if not path:
            return
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            loaded = Project.from_dict(data)
        except (OSError, ValueError) as exc:
            QMessageBox.critical(self, "Open failed", str(exc))
            return
        self.project.components = loaded.components
        self.project.stacks = loaded.stacks
        self.project.origin_x = loaded.origin_x
        self.project.origin_y = loaded.origin_y
        self.project.offset_x = loaded.offset_x
        self.project.offset_y = loaded.offset_y
        self.project.source_file = loaded.source_file
        self.project_path = path
        self.model.refresh()
        self.feeder_panel.refresh()
        self._dirty = False
        self._update_status()

    def save_project(self) -> None:
        path = self.project_path
        if not path:
            path, _ = QFileDialog.getSaveFileName(
                self, "Save project", "", "Project JSON (*.json);;All files (*)")
            if not path:
                return
        try:
            with open(path, "w", encoding="utf-8") as f:
                json.dump(self.project.to_dict(), f, indent=2, ensure_ascii=False)
        except OSError as exc:
            QMessageBox.critical(self, "Save failed", str(exc))
            return
        self.project_path = path
        self._dirty = False
        self._update_status()
        self.statusBar().showMessage(f"Saved project: {os.path.basename(path)}", 4000)

    # ---- bulk edit --------------------------------------------------------
    def _bulk_edit(self, field: str, caster, label: str) -> None:
        rows = self.table.selected_rows()
        if not rows:
            QMessageBox.information(self, "Bulk edit", "Select one or more rows first.")
            return
        text, ok = QInputDialog.getText(self, "Bulk edit", f"Set '{label}' for {len(rows)} row(s):")
        if not ok:
            return
        text = text.strip()
        try:
            if field == "angle_override" and text == "":
                value = None
            elif field == "stack_id" and text == "":
                value = None
            else:
                value = caster(float(text)) if caster is int else caster(text)
        except ValueError:
            QMessageBox.warning(self, "Bulk edit", f"'{text}' is not a valid value.")
            return
        self.model.set_field_for_rows(rows, field, value)
        self.feeder_panel.refresh()
        self._dirty = True

    # ---- helpers ----------------------------------------------------------
    def _on_parts_selected(self, *args) -> None:
        """Selecting parts highlights the feeder(s) they belong to."""
        if self._sync_guard:
            return
        ids, seen = [], set()
        for r in self.table.selected_rows():
            if 0 <= r < len(self.project.components):
                sid = self.project.components[r].stack_id
                if sid is not None and sid not in seen:
                    seen.add(sid)
                    ids.append(sid)
        self._sync_guard = True
        self.feeder_panel.highlight_stacks(ids)
        self._sync_guard = False

    def _on_feeder_selected(self, stack_ids) -> None:
        """Selecting a feeder highlights the parts placed from it."""
        if self._sync_guard:
            return
        wanted = set(stack_ids)
        rows = [i for i, c in enumerate(self.project.components)
                if c.stack_id in wanted]
        self._sync_guard = True
        self.table.select_rows(rows)
        self._sync_guard = False
        if rows:
            self.statusBar().showMessage(
                f"Reel {', '.join(map(str, sorted(wanted)))}: {len(rows)} part(s)", 4000)

    def _on_model_changed(self) -> None:
        self._dirty = True
        self.feeder_panel.refresh()
        self._update_status()

    def _update_status(self) -> None:
        name = os.path.basename(self.project_path) if self.project_path else "(unsaved)"
        dirty = "*" if self._dirty else ""
        n = len(self.project.components)
        s = len(self.project.stacks)
        self.setWindowTitle(f"CHM-T36 Converter - {name}{dirty}  [{n} parts, {s} feeders]")
