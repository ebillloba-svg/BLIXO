"""BSAXO main window."""
from __future__ import annotations

import copy
import json
import sys
import traceback
from pathlib import Path

import numpy as np
from PySide6.QtCore import QObject, QPointF, QSettings, Qt, QThread, Signal
from PySide6.QtGui import QAction, QColor, QIcon, QKeySequence, QPixmap
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QComboBox, QDialog, QDialogButtonBox,
                               QDockWidget, QDoubleSpinBox, QFileDialog, QFormLayout, QHBoxLayout,
                               QHeaderView, QInputDialog, QLabel, QLineEdit, QListWidget,
                               QListWidgetItem, QMainWindow, QMessageBox, QProgressBar, QPushButton,
                               QTableWidget, QTableWidgetItem, QTabWidget, QToolBar, QTreeWidget,
                               QTreeWidgetItem, QVBoxLayout, QWidget)

from .. import __version__
from ..library import default_boundary_conditions, default_materials
from ..model import Project, PsiReference
from .canvas import ModelCanvas
from .dialogs import BoundaryDialog, MaterialDialog, SettingsDialog
from .results import ResultsView

FILE_FILTER = "BSAXO project (*.bsx);;All files (*)"


def new_project() -> Project:
    p = Project()
    p.materials = default_materials()
    p.boundary_conditions = default_boundary_conditions()
    return p


def swatch(color, size=14):
    pm = QPixmap(size, size)
    pm.fill(QColor(color))
    return QIcon(pm)


class Worker(QObject):
    progress = Signal(str, float)
    finished = Signal(object)
    failed = Signal(str)

    def __init__(self, project):
        super().__init__()
        self.project = project

    def run(self):
        from ..analysis import analyse
        try:
            res = analyse(self.project, progress=lambda m, f: self.progress.emit(m, f))
            self.finished.emit(res)
        except Exception as e:  # noqa: BLE001 - shown to the user
            self.failed.emit(f"{e}\n\n{traceback.format_exc(limit=3)}")


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.settings = QSettings("BSAXO", "BSAXO")
        self.path = None
        self.dirty = False
        self.undo_stack, self.redo_stack = [], []
        self.res = None
        self._thread = None

        self.canvas = ModelCanvas()
        self.results = ResultsView()
        self.tabs = QTabWidget()
        self.tabs.addTab(self._model_tab(), "Model")
        self.tabs.addTab(self.results, "Results")
        self.setCentralWidget(self.tabs)
        self._build_docks()
        self._build_actions()
        self.status_xy = QLabel()
        self.progress = QProgressBar()
        self.progress.setMaximumWidth(220)
        self.progress.hide()
        self.statusBar().addPermanentWidget(self.status_xy)
        self.statusBar().addPermanentWidget(self.progress)

        self.canvas.changed.connect(self._on_edit)
        self.canvas.selectionChanged.connect(self._on_selection)
        self.canvas.cursorMoved.connect(lambda x, y, k: self.status_xy.setText(
            f"x {x:.2f}  y {y:.2f} mm" + (f"  [{k}]" if k else "")))
        self.canvas.message.connect(lambda m: self.statusBar().showMessage(m, 10000))

        self.set_project(new_project())
        self.resize(1400, 860)
        self._set_title()

    # ---------------------------------------------------------------- layout
    def _model_tab(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.canvas, 1)
        row = QHBoxLayout()
        row.addWidget(QLabel("Point:"))
        self.coord = QLineEdit()
        self.coord.setPlaceholderText("x,y  or  @dx,dy (relative)  then Enter, while drawing")
        self.coord.returnPressed.connect(self._typed_point)
        row.addWidget(self.coord, 1)
        self.snap_info = QLabel()
        row.addWidget(self.snap_info)
        lay.addLayout(row)
        return w

    def _build_docks(self):
        # materials library
        mw = QWidget()
        ml = QVBoxLayout(mw)
        self.mat_filter = QLineEdit()
        self.mat_filter.setPlaceholderText("Search materials…")
        self.mat_filter.textChanged.connect(self._fill_materials)
        self.mat_tree = QTreeWidget()
        self.mat_tree.setHeaderLabels(["Material", "λ W/(m·K)"])
        self.mat_tree.header().setSectionResizeMode(0, QHeaderView.Stretch)
        self.mat_tree.currentItemChanged.connect(self._on_material_pick)
        self.mat_tree.itemDoubleClicked.connect(lambda *_: self._edit_material())
        btns = QHBoxLayout()
        for text, fn in (("Apply", self._apply_material), ("New", self._new_material),
                         ("Edit", self._edit_material), ("Delete", self._delete_material)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            btns.addWidget(b)
        ml.addWidget(self.mat_filter)
        ml.addWidget(self.mat_tree, 1)
        ml.addLayout(btns)
        d = QDockWidget("Materials", self)
        d.setObjectName("materials")
        d.setWidget(mw)
        self.addDockWidget(Qt.LeftDockWidgetArea, d)
        self.dock_mat = d

        # boundary conditions
        bw = QWidget()
        bl = QVBoxLayout(bw)
        self.bc_list = QListWidget()
        self.bc_list.currentItemChanged.connect(self._on_bc_pick)
        self.bc_list.itemDoubleClicked.connect(lambda *_: self._edit_bc())
        tag_row = QHBoxLayout()
        tag_row.addWidget(QLabel("U-value tag"))
        self.tag = QComboBox()
        self.tag.setEditable(True)
        self.tag.addItems(["", "Interior", "Exterior", "Frame", "Edge"])
        self.tag.currentTextChanged.connect(lambda t: setattr(self.canvas, "current_tag", t.strip()))
        tag_row.addWidget(self.tag, 1)
        bb = QHBoxLayout()
        for text, fn in (("Assign edges", lambda: self.set_tool("boundary")), ("New", self._new_bc),
                         ("Edit", self._edit_bc), ("Delete", self._delete_bc)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            bb.addWidget(b)
        bl.addWidget(self.bc_list, 1)
        bl.addLayout(tag_row)
        bl.addLayout(bb)
        d2 = QDockWidget("Boundary conditions", self)
        d2.setObjectName("bcs")
        d2.setWidget(bw)
        self.addDockWidget(Qt.RightDockWidgetArea, d2)

        # selection properties
        pw = QWidget()
        pl = QVBoxLayout(pw)
        f = QFormLayout()
        self.sel_name = QLineEdit()
        self.sel_name.editingFinished.connect(self._rename_region)
        self.sel_mat = QComboBox()
        self.sel_mat.activated.connect(lambda *_: self._set_region_material(self.sel_mat.currentText()))
        f.addRow("Name", self.sel_name)
        f.addRow("Material", self.sel_mat)
        pl.addLayout(f)
        self.vtable = QTableWidget(0, 2)
        self.vtable.setHorizontalHeaderLabels(["x [mm]", "y [mm]"])
        self.vtable.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.vtable.itemChanged.connect(self._vertex_edited)
        pl.addWidget(QLabel("Corner coordinates"))
        pl.addWidget(self.vtable, 1)
        order = QHBoxLayout()
        for text, fn in (("To front", lambda: self._reorder(True)), ("To back", lambda: self._reorder(False)),
                         ("Duplicate", self._duplicate)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            order.addWidget(b)
        pl.addLayout(order)
        d3 = QDockWidget("Selection", self)
        d3.setObjectName("selection")
        d3.setWidget(pw)
        self.addDockWidget(Qt.RightDockWidgetArea, d3)

        # psi references
        sw = QWidget()
        sl = QVBoxLayout(sw)
        self.psi_table = QTableWidget(0, 3)
        self.psi_table.setHorizontalHeaderLabels(["Element", "U W/(m²K)", "Length mm"])
        self.psi_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.psi_table.itemChanged.connect(self._psi_edited)
        pb = QHBoxLayout()
        for text, fn in (("Add", self._psi_add), ("U calculator…", self._u_calculator),
                         ("Remove", self._psi_remove)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            pb.addWidget(b)
        sl.addWidget(QLabel("ψ = L2D − Σ U·l   (flanking elements)"))
        sl.addWidget(self.psi_table, 1)
        sl.addLayout(pb)
        d4 = QDockWidget("ψ-value references", self)
        d4.setObjectName("psi")
        d4.setWidget(sw)
        self.addDockWidget(Qt.LeftDockWidgetArea, d4)

    def _build_actions(self):
        mb = self.menuBar()
        tb = QToolBar("Main")
        tb.setObjectName("main")
        self.addToolBar(tb)

        def act(menu, text, fn, key=None, tool=False):
            a = QAction(text, self)
            if key:
                a.setShortcut(QKeySequence(key))
            a.triggered.connect(fn)
            menu.addAction(a)
            if tool:
                tb.addAction(a)
            return a

        m = mb.addMenu("&File")
        act(m, "New", self.file_new, QKeySequence.New, True)
        act(m, "Open…", self.file_open, QKeySequence.Open, True)
        act(m, "Save", self.file_save, QKeySequence.Save, True)
        act(m, "Save as…", self.file_save_as, QKeySequence.SaveAs)
        m.addSeparator()
        act(m, "Import DXF…", self.import_dxf)
        act(m, "Export DXF…", self.export_dxf)
        act(m, "Export report (PDF)…", self.export_report, "Ctrl+P")
        act(m, "Export temperatures (CSV)…", self.export_csv)
        m.addSeparator()
        act(m, "Open ISO 10211 case 2", self.open_validation)
        act(m, "Open example: balcony slab", self.open_example)
        m.addSeparator()
        act(m, "Quit", self.close, QKeySequence.Quit)

        m = mb.addMenu("&Edit")
        act(m, "Undo", self.undo, QKeySequence.Undo)
        act(m, "Redo", self.redo, QKeySequence.Redo)
        m.addSeparator()
        act(m, "Delete", self.canvas.delete_selected, QKeySequence.Delete)
        act(m, "Duplicate", self._duplicate, "Ctrl+D")
        act(m, "Select all", self._select_all, QKeySequence.SelectAll)
        tb.addSeparator()

        m = mb.addMenu("&Draw")
        self.tool_actions = {}
        for tool, text, key in (("select", "Select / move", "S"), ("rect", "Rectangle", "R"),
                                ("polygon", "Polygon", "P"), ("boundary", "Boundary conditions", "B")):
            a = act(m, text, lambda _=False, t=tool: self.set_tool(t), key, True)
            a.setCheckable(True)
            self.tool_actions[tool] = a
        m.addSeparator()
        self.a_snap_grid = act(m, "Snap to grid", self._toggle_snap, "F9")
        self.a_snap_grid.setCheckable(True)
        self.a_snap_grid.setChecked(True)
        self.a_snap_obj = act(m, "Snap to corners and edges", self._toggle_snap, "F10")
        self.a_snap_obj.setCheckable(True)
        self.a_snap_obj.setChecked(True)
        tb.addSeparator()

        m = mb.addMenu("&View")
        act(m, "Zoom to fit", self.canvas.zoom_fit, "F", True)
        g = act(m, "Show grid", lambda c: (setattr(self.canvas, "show_grid", c), self.canvas.viewport().update()),
                "G")
        g.setCheckable(True)
        g.setChecked(True)
        m.addSeparator()
        m.addAction(self.dock_mat.toggleViewAction())
        tb.addSeparator()

        m = mb.addMenu("&Calculate")
        act(m, "Calculate", self.calculate, "F5", True)
        act(m, "Settings…", self.edit_settings, None, True)
        act(m, "Check model", self.check_model)

        m = mb.addMenu("&Help")
        act(m, "Run ISO 10211 validation", self.run_validation)
        act(m, "About BSAXO", self.about)

    # ----------------------------------------------------------- project
    def set_project(self, project, path=None):
        self.project = project
        self.path = path
        self.res = None
        self.undo_stack.clear()
        self.redo_stack.clear()
        self.dirty = False
        self.canvas.set_project(project)
        self.results.set_results(project, None)
        self._fill_materials()
        self._fill_bcs()
        self._fill_psi()
        self._on_selection([])
        self.set_tool("select")
        self.canvas.zoom_fit()
        self._state = self._snapshot()
        self._set_title()

    def _snapshot(self):
        return json.dumps(self.project.to_dict())

    def _on_edit(self, what):
        self.undo_stack.append(self._state)
        self.redo_stack.clear()
        self._state = self._snapshot()
        self.dirty = True
        self.res = None
        self._set_title()
        self._on_selection(self.canvas.selected)
        self._fill_bcs(keep=True)

    def _restore(self, state):
        sel = self.canvas.selected
        self.project = Project.from_dict(json.loads(state))
        self._state = state
        self.canvas.project = self.project
        self.canvas.selected = [i for i in sel if i < len(self.project.regions)]
        self.canvas.refresh()
        self._fill_materials()
        self._fill_bcs(keep=True)
        self._fill_psi()
        self._on_selection(self.canvas.selected)
        self.dirty = True
        self._set_title()

    def undo(self):
        if self.undo_stack:
            self.redo_stack.append(self._snapshot())
            self._restore(self.undo_stack.pop())

    def redo(self):
        if self.redo_stack:
            self.undo_stack.append(self._snapshot())
            self._restore(self.redo_stack.pop())

    def commit(self, what="Edit"):
        """Call after changing the project outside the canvas."""
        self.canvas.refresh()
        self._on_edit(what)

    def _set_title(self):
        name = Path(self.path).name if self.path else "Untitled"
        self.setWindowTitle(f"{name}{' *' if self.dirty else ''} — BSAXO {__version__}")

    def _confirm_discard(self):
        if not self.dirty:
            return True
        r = QMessageBox.question(self, "BSAXO", "Save changes to the current project?",
                                 QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel)
        if r == QMessageBox.Save:
            return self.file_save()
        return r == QMessageBox.Discard

    def file_new(self):
        if self._confirm_discard():
            self.set_project(new_project())

    def file_open(self, path=None):
        if not self._confirm_discard():
            return
        if not path:
            path, _ = QFileDialog.getOpenFileName(self, "Open project", self.settings.value("dir", ""), FILE_FILTER)
        if not path:
            return
        try:
            p = Project.load(path)
        except Exception as e:  # noqa: BLE001
            QMessageBox.critical(self, "BSAXO", f"Could not open the file:\n{e}")
            return
        # make the libraries available in every project
        for k, v in default_materials().items():
            p.materials.setdefault(k, v)
        for k, v in default_boundary_conditions().items():
            p.boundary_conditions.setdefault(k, v)
        self.settings.setValue("dir", str(Path(path).parent))
        self.set_project(p, path)

    def file_save(self):
        if not self.path:
            return self.file_save_as()
        self.project.save(self.path)
        self.dirty = False
        self._set_title()
        self.statusBar().showMessage(f"Saved {self.path}", 5000)
        return True

    def file_save_as(self):
        path, _ = QFileDialog.getSaveFileName(self, "Save project", self.settings.value("dir", ""), FILE_FILTER)
        if not path:
            return False
        if not path.lower().endswith(".bsx"):
            path += ".bsx"
        self.path = path
        self.settings.setValue("dir", str(Path(path).parent))
        return self.file_save()

    def closeEvent(self, ev):
        if self._confirm_discard():
            ev.accept()
        else:
            ev.ignore()

    def open_validation(self):
        from ..validation import iso10211_case2
        if self._confirm_discard():
            p = iso10211_case2()
            for k, v in default_materials().items():
                p.materials.setdefault(k, v)
            for k, v in default_boundary_conditions().items():
                p.boundary_conditions.setdefault(k, v)
            self.set_project(p)

    def open_example(self):
        from ..examples import balcony_slab
        if self._confirm_discard():
            self.set_project(balcony_slab())

    # ------------------------------------------------------------ tools
    def set_tool(self, tool):
        for t, a in self.tool_actions.items():
            a.setChecked(t == tool)
        self.canvas.set_tool(tool)
        self.tabs.setCurrentIndex(0)
        self.canvas.setFocus()

    def _toggle_snap(self):
        self.canvas.snap_grid = self.a_snap_grid.isChecked()
        self.canvas.snap_objects = self.a_snap_obj.isChecked()

    def _typed_point(self):
        text = self.coord.text().strip().replace(";", ",")
        if not text:
            return
        try:
            rel = text.startswith("@")
            x, y = (float(v) for v in text.lstrip("@").split(","))
        except ValueError:
            self.statusBar().showMessage("Type coordinates as x,y or @dx,dy", 5000)
            return
        if self.canvas.tool not in ("rect", "polygon"):
            self.set_tool("polygon")
        if rel:
            last = self.canvas.last_point() or (0.0, 0.0)
            x, y = last[0] + x, last[1] + y
        self.canvas.add_point(QPointF(x, y))
        self.coord.clear()

    def _select_all(self):
        self.canvas.selected = list(range(len(self.project.regions)))
        self.canvas.refresh()
        self._on_selection(self.canvas.selected)

    # --------------------------------------------------------- materials
    def _fill_materials(self):
        filt = self.mat_filter.text().lower()
        current = self.canvas.current_material
        self.mat_tree.blockSignals(True)
        self.mat_tree.clear()
        cats = {}
        used = {r.material for r in self.project.regions}
        for m in sorted(self.project.materials.values(), key=lambda m: (m.category, m.name)):
            if filt and filt not in m.name.lower() and filt not in m.category.lower():
                continue
            cat = m.category
            if cat not in cats:
                cats[cat] = QTreeWidgetItem([cat])
                self.mat_tree.addTopLevelItem(cats[cat])
            lam = "cavity" if m.kind == "cavity" else (f"{m.kx:g}" if m.conductivity_y is None
                                                        else f"{m.kx:g}/{m.ky:g}")
            it = QTreeWidgetItem([m.name, lam])
            it.setIcon(0, swatch(m.color))
            it.setData(0, Qt.UserRole, m.name)
            if m.name in used:
                f = it.font(0)
                f.setBold(True)
                it.setFont(0, f)
            cats[cat].addChild(it)
            if m.name == current:
                self.mat_tree.setCurrentItem(it)
        if filt:
            self.mat_tree.expandAll()
        else:
            for c in cats.values():
                c.setExpanded(any(c.child(i).font(0).bold() for i in range(c.childCount())))
        self.mat_tree.blockSignals(False)
        self.sel_mat.clear()
        self.sel_mat.addItems(sorted(self.project.materials))
        if self.canvas.current_material is None and self.project.materials:
            self.canvas.current_material = next(iter(sorted(self.project.materials)))

    def _on_material_pick(self, item, _prev=None):
        if item is not None and item.data(0, Qt.UserRole):
            self.canvas.current_material = item.data(0, Qt.UserRole)
            self.statusBar().showMessage(f"Drawing with: {self.canvas.current_material}", 4000)

    def _apply_material(self):
        if self.canvas.selected and self.canvas.current_material:
            self._set_region_material(self.canvas.current_material)

    def _set_region_material(self, name):
        if not self.canvas.selected or name not in self.project.materials:
            return
        for i in self.canvas.selected:
            self.project.regions[i].material = name
        self.commit("Material")
        self._fill_materials()

    def _new_material(self):
        dlg = MaterialDialog(parent=self)
        if dlg.exec() == QDialog.Accepted:
            m = dlg.material()
            self.project.add_material(m)
            self.canvas.current_material = m.name
            self.commit("New material")
            self._fill_materials()

    def _edit_material(self):
        name = self.canvas.current_material
        if name not in self.project.materials:
            return
        dlg = MaterialDialog(copy.deepcopy(self.project.materials[name]), self)
        if dlg.exec() == QDialog.Accepted:
            m = dlg.material()
            del self.project.materials[name]
            self.project.add_material(m)
            if m.name != name:
                for r in self.project.regions:
                    if r.material == name:
                        r.material = m.name
            self.canvas.current_material = m.name
            self.commit("Edit material")
            self._fill_materials()

    def _delete_material(self):
        name = self.canvas.current_material
        if name not in self.project.materials:
            return
        if any(r.material == name for r in self.project.regions):
            QMessageBox.information(self, "BSAXO", "This material is used in the section.")
            return
        del self.project.materials[name]
        self.canvas.current_material = None
        self.commit("Delete material")
        self._fill_materials()

    # ----------------------------------------------------- boundary conds
    def _fill_bcs(self, keep=False):
        cur = self.canvas.current_bc
        self.bc_list.blockSignals(True)
        self.bc_list.clear()
        used = {a.bc for a in self.project.assignments}
        for bc in self.project.boundary_conditions.values():
            label = bc.name
            if bc.kind == "robin":
                label += f"   [{bc.temperature:g} °C]"
            it = QListWidgetItem(swatch(bc.color), label)
            it.setData(Qt.UserRole, bc.name)
            if bc.name in used:
                f = it.font()
                f.setBold(True)
                it.setFont(f)
            if bc.description:
                it.setToolTip(bc.description)
            self.bc_list.addItem(it)
            if bc.name == cur:
                self.bc_list.setCurrentItem(it)
        self.bc_list.blockSignals(False)
        if cur is None and self.bc_list.count() > 1:
            self.bc_list.setCurrentRow(1)

    def _on_bc_pick(self, item, _prev=None):
        if item is not None:
            self.canvas.current_bc = item.data(Qt.UserRole)

    def _new_bc(self):
        dlg = BoundaryDialog(parent=self)
        if dlg.exec() == QDialog.Accepted:
            b = dlg.boundary()
            self.project.add_bc(b)
            self.canvas.current_bc = b.name
            self.commit("New boundary condition")

    def _edit_bc(self):
        name = self.canvas.current_bc
        if name not in self.project.boundary_conditions:
            return
        dlg = BoundaryDialog(copy.deepcopy(self.project.boundary_conditions[name]), self)
        if dlg.exec() == QDialog.Accepted:
            b = dlg.boundary()
            items = list(self.project.boundary_conditions.items())
            self.project.boundary_conditions = {(b.name if k == name else k): (b if k == name else v)
                                                for k, v in items}
            for a in self.project.assignments:
                if a.bc == name:
                    a.bc = b.name
            self.canvas.current_bc = b.name
            self.commit("Edit boundary condition")

    def _delete_bc(self):
        name = self.canvas.current_bc
        if name not in self.project.boundary_conditions:
            return
        if any(a.bc == name for a in self.project.assignments):
            QMessageBox.information(self, "BSAXO", "This boundary condition is assigned to edges.")
            return
        del self.project.boundary_conditions[name]
        self.canvas.current_bc = None
        self.commit("Delete boundary condition")

    # ---------------------------------------------------------- selection
    def _on_selection(self, sel):
        self.vtable.blockSignals(True)
        self.vtable.setRowCount(0)
        if len(sel) == 1 and sel[0] < len(self.project.regions):
            r = self.project.regions[sel[0]]
            self.sel_name.setText(r.name)
            self.sel_mat.setCurrentText(r.material)
            self.vtable.setRowCount(len(r.points))
            for k, (x, y) in enumerate(r.points):
                self.vtable.setItem(k, 0, QTableWidgetItem(f"{x:g}"))
                self.vtable.setItem(k, 1, QTableWidgetItem(f"{y:g}"))
        else:
            self.sel_name.setText("" if not sel else f"{len(sel)} regions")
        self.vtable.blockSignals(False)

    def _vertex_edited(self, item):
        sel = self.canvas.selected
        if len(sel) != 1:
            return
        try:
            v = float(item.text())
        except ValueError:
            self._on_selection(sel)
            return
        self.project.regions[sel[0]].points[item.row()][item.column()] = v
        self.commit("Edit corner")

    def _rename_region(self):
        sel = self.canvas.selected
        if len(sel) == 1 and self.project.regions[sel[0]].name != self.sel_name.text():
            self.project.regions[sel[0]].name = self.sel_name.text()
            self.commit("Rename")

    def _reorder(self, front):
        sel = sorted(self.canvas.selected)
        if not sel:
            return
        regs = self.project.regions
        moved = [regs[i] for i in sel]
        rest = [r for i, r in enumerate(regs) if i not in sel]
        self.project.regions = rest + moved if front else moved + rest
        n = len(moved)
        self.canvas.selected = list(range(len(rest), len(rest) + n)) if front else list(range(n))
        self.commit("Reorder")

    def _duplicate(self):
        sel = self.canvas.selected
        if not sel:
            return
        off = self.canvas.grid_step() * 5
        new = []
        for i in sel:
            r = copy.deepcopy(self.project.regions[i])
            r.points = [[x + off, y - off] for x, y in r.points]
            self.project.regions.append(r)
            new.append(len(self.project.regions) - 1)
        self.canvas.selected = new
        self.commit("Duplicate")

    # ---------------------------------------------------------------- psi
    def _fill_psi(self):
        self.psi_table.blockSignals(True)
        self.psi_table.setRowCount(len(self.project.psi_references))
        for k, r in enumerate(self.project.psi_references):
            self.psi_table.setItem(k, 0, QTableWidgetItem(r.name))
            self.psi_table.setItem(k, 1, QTableWidgetItem(f"{r.u_value:.4f}"))
            self.psi_table.setItem(k, 2, QTableWidgetItem(f"{r.length:g}"))
        self.psi_table.blockSignals(False)

    def _psi_edited(self, item):
        r = self.project.psi_references[item.row()]
        try:
            if item.column() == 0:
                r.name = item.text()
            elif item.column() == 1:
                r.u_value = float(item.text())
            else:
                r.length = float(item.text())
        except ValueError:
            pass
        self._fill_psi()
        self.commit("ψ reference")

    def _psi_add(self, name="Element", u=0.3, length=1000.0):
        self.project.psi_references.append(PsiReference(name or "Element", float(u), float(length)))
        self._fill_psi()
        self.commit("ψ reference")

    def _psi_remove(self):
        rows = sorted({i.row() for i in self.psi_table.selectedItems()}, reverse=True)
        for r in rows:
            del self.project.psi_references[r]
        self._fill_psi()
        self.commit("ψ reference")

    def _u_calculator(self):
        dlg = UCalculator(self.project, self)
        if dlg.exec() == QDialog.Accepted and dlg.u is not None:
            self._psi_add(dlg.label.text(), dlg.u, dlg.length.value())

    # ------------------------------------------------------- calculation
    def check_model(self):
        probs = self.project.validate()
        if probs:
            QMessageBox.warning(self, "Model check", "\n".join(probs))
        else:
            QMessageBox.information(self, "Model check", "The model is ready to calculate.")

    def edit_settings(self):
        dlg = SettingsDialog(self.project, self)
        if dlg.exec() == QDialog.Accepted:
            dlg.apply(self.project)
            self.commit("Settings")

    def calculate(self):
        if self._thread is not None:
            return
        probs = self.project.validate()
        if probs:
            QMessageBox.warning(self, "Cannot calculate", "\n".join(probs))
            return
        project = Project.from_dict(self.project.to_dict())
        self._calc_project = project
        self._thread = QThread(self)
        self._worker = Worker(project)
        self._worker.moveToThread(self._thread)
        self._thread.started.connect(self._worker.run)
        self._worker.progress.connect(self._on_progress)
        self._worker.finished.connect(self._on_done)
        self._worker.failed.connect(self._on_failed)
        self.progress.setValue(0)
        self.progress.show()
        self._thread.start()

    def _end_thread(self):
        self._thread.quit()
        self._thread.wait()
        self._thread = None
        self.progress.hide()

    def _on_progress(self, msg, frac):
        self.progress.setValue(int(frac * 100))
        self.statusBar().showMessage(msg)

    def _on_done(self, res):
        self._end_thread()
        self.res = res
        self.results.set_results(self._calc_project, res)
        self.tabs.setCurrentWidget(self.results)
        self.statusBar().showMessage(f"Calculated: heat flow {res.heat_in:.3f} W/m, "
                                     f"{res.mesh.n_nodes} nodes, {res.elapsed:.2f} s", 15000)

    def _on_failed(self, msg):
        self._end_thread()
        QMessageBox.critical(self, "Calculation failed", msg)

    # ------------------------------------------------------- import/export
    def import_dxf(self):
        path, _ = QFileDialog.getOpenFileName(self, "Import DXF", self.settings.value("dir", ""),
                                              "DXF drawing (*.dxf)")
        if not path:
            return
        units = {"mm": 1.0, "cm": 10.0, "m": 1000.0, "inch": 25.4}
        unit, ok = QInputDialog.getItem(self, "DXF units", "Drawing units:", list(units), 0, False)
        if not ok:
            return
        from ..dxf_import import import_into
        mat = self.canvas.current_material or next(iter(self.project.materials))
        try:
            n = import_into(self.project, path, mat, scale=units[unit],
                            layer_materials={m: m for m in self.project.materials})
        except Exception as e:  # noqa: BLE001
            QMessageBox.critical(self, "BSAXO", f"Could not import the DXF file:\n{e}")
            return
        self.commit("Import DXF")
        self.canvas.zoom_fit()
        self.statusBar().showMessage(f"Imported {n} closed outlines as '{mat}'. "
                                     "Layers named like a material get that material.", 10000)

    def export_dxf(self):
        path, _ = QFileDialog.getSaveFileName(self, "Export DXF", "", "DXF drawing (*.dxf)")
        if path:
            from ..dxf_import import export_dxf
            export_dxf(self.project, path)

    def _need_results(self):
        if self.res is None:
            QMessageBox.information(self, "BSAXO", "Calculate the model first (F5).")
            return False
        return True

    def export_report(self):
        if not self._need_results():
            return
        path, _ = QFileDialog.getSaveFileName(self, "Export report", "", "PDF (*.pdf)")
        if path:
            from ..report import write_report
            write_report(self._calc_project, self.res, path)
            self.statusBar().showMessage(f"Report written to {path}", 8000)

    def export_csv(self):
        if not self._need_results():
            return
        path, _ = QFileDialog.getSaveFileName(self, "Export temperatures", "", "CSV (*.csv)")
        if path:
            n = self.res.mesh.nodes
            np.savetxt(path, np.c_[n, self.res.temperatures], delimiter=",",
                       header="x_mm,y_mm,temperature_C", comments="", fmt="%.6g")

    # --------------------------------------------------------------- help
    def run_validation(self):
        from ..analysis import analyse
        from ..validation import ISO10211_CASE2_HEAT_FLOW, ISO10211_CASE2_POINTS, iso10211_case2
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            res = analyse(iso10211_case2())
        finally:
            QApplication.restoreOverrideCursor()
        lines, ok = [], True
        for k, (x, y, ref) in sorted(ISO10211_CASE2_POINTS.items()):
            t = res.temperature_at(x, y)
            good = abs(t - ref) <= 0.1
            ok &= good
            lines.append(f"{k}: {t:6.2f} °C (reference {ref:4.1f})  {'✓' if good else '✗'}")
        good = abs(res.heat_in - ISO10211_CASE2_HEAT_FLOW) <= 0.1
        ok &= good
        lines.append(f"Heat flow: {res.heat_in:.3f} W/m (reference 9.5)  {'✓' if good else '✗'}")
        QMessageBox.information(self, "ISO 10211 validation",
                                ("PASSED\n\n" if ok else "FAILED\n\n") + "\n".join(lines))

    def about(self):
        QMessageBox.about(self, "About BSAXO",
                          f"<h3>BSAXO {__version__}</h3><p>Open-source 2D thermal bridge and heat "
                          "transfer analysis.</p><p>Finite element solver with adaptive meshing, "
                          "U-values, ψ-values and fRsi, validated against EN ISO 10211.</p>"
                          "<p>Released under the MIT License.</p>")


class UCalculator(QDialog):
    """1D U-value of a layered element (EN ISO 6946), for ψ references."""

    def __init__(self, project, parent=None):
        super().__init__(parent)
        self.setWindowTitle("U-value calculator (layers)")
        self.project = project
        self.u = None
        lay = QVBoxLayout(self)
        f = QFormLayout()
        self.label = QLineEdit("Wall")
        self.rsi = QDoubleSpinBox()
        self.rsi.setDecimals(3)
        self.rsi.setValue(0.13)
        self.rse = QDoubleSpinBox()
        self.rse.setDecimals(3)
        self.rse.setValue(0.04)
        self.length = QDoubleSpinBox()
        self.length.setRange(0, 1e6)
        self.length.setValue(1000)
        self.length.setSuffix(" mm")
        f.addRow("Element", self.label)
        f.addRow("Rsi [m²K/W]", self.rsi)
        f.addRow("Rse [m²K/W]", self.rse)
        f.addRow("Length in the model", self.length)
        lay.addLayout(f)
        self.table = QTableWidget(0, 2)
        self.table.setHorizontalHeaderLabels(["Material", "Thickness mm"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        lay.addWidget(self.table)
        row = QHBoxLayout()
        add = QPushButton("Add layer")
        add.clicked.connect(self._add)
        rem = QPushButton("Remove layer")
        rem.clicked.connect(lambda: self.table.removeRow(self.table.currentRow()))
        row.addWidget(add)
        row.addWidget(rem)
        lay.addLayout(row)
        self.result = QLabel()
        lay.addWidget(self.result)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self._ok)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        for w in (self.rsi, self.rse):
            w.valueChanged.connect(self._calc)
        self.table.cellChanged.connect(self._calc)
        self._add()

    def _add(self):
        r = self.table.rowCount()
        self.table.insertRow(r)
        cb = QComboBox()
        cb.addItems(sorted(n for n, m in self.project.materials.items() if m.kind == "solid"))
        cb.currentIndexChanged.connect(self._calc)
        self.table.setCellWidget(r, 0, cb)
        self.table.setItem(r, 1, QTableWidgetItem("100"))
        self._calc()

    def _calc(self, *_):
        R = self.rsi.value() + self.rse.value()
        try:
            for r in range(self.table.rowCount()):
                m = self.project.materials[self.table.cellWidget(r, 0).currentText()]
                d = float(self.table.item(r, 1).text()) / 1000
                R += d / m.conductivity
            self.u = 1 / R
            self.result.setText(f"R = {R:.4f} m²K/W     U = <b>{self.u:.4f}</b> W/(m²K)")
        except (ValueError, AttributeError, KeyError, ZeroDivisionError):
            self.u = None
            self.result.setText("Check the layer data.")

    def _ok(self):
        self._calc()
        if self.u is not None:
            self.accept()


def run(argv=None) -> int:
    app = QApplication.instance() or QApplication(argv or sys.argv)
    app.setApplicationName("BSAXO")
    app.setOrganizationName("BSAXO")
    icon = Path(__file__).resolve().parent.parent / "data" / "bsaxo.png"
    if icon.exists():
        app.setWindowIcon(QIcon(str(icon)))
    w = MainWindow()
    w.show()
    args = [a for a in (argv or sys.argv)[1:] if a.lower().endswith(".bsx")]
    if args:
        w.file_open(args[0])
    return app.exec()
