"""Blixo main window."""
from __future__ import annotations

import copy
import json
import sys
import traceback
from pathlib import Path

import numpy as np
from PySide6.QtCore import QObject, QPointF, QSettings, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QAction, QIcon, QKeySequence
from PySide6.QtWidgets import (QApplication, QDialog, QDockWidget, QFileDialog, QHBoxLayout, QInputDialog,
                               QLabel, QLineEdit, QMainWindow, QMessageBox, QProgressBar, QSlider,
                               QStackedWidget, QTabBar, QTabWidget, QToolBar, QToolButton, QVBoxLayout,
                               QWidget)

from .. import __version__
from ..library import UNDEFINED, default_boundary_conditions, default_materials
from ..model import Project
from ..templates import (DEFAULT_TEMPLATE, list_templates, load_template, save_template, set_template_dirs,
                         user_template_dir)
from .canvas import ModelCanvas, with_rulers
from .dialogs import BoundaryDialog, MaterialDialog, SettingsDialog
from .icons import icon
from .panels import (BoundariesTab, ComponentsTab, ConvertDialog, DocumentsTab, ImportDxfDialog, LayersTab,
                     MaterialsTab, ToolboxPanel,
                     PropertiesPanel, PsiDialog, ReportView, StyleTab, UCalculator)
from .results import ResultsView

FILE_FILTER = "Blixo project (*.blx *.bsx);;All files (*)"
SHEETS = ("Import", "Model", "Results", "Report")


def new_project() -> Project:
    p = Project()
    p.materials = default_materials()
    p.boundary_conditions = default_boundary_conditions()
    return p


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
            self.finished.emit(analyse(self.project, progress=lambda m, f: self.progress.emit(m, f)))
        except Exception as e:  # noqa: BLE001 - shown to the user
            self.failed.emit(f"{e}\n\n{traceback.format_exc(limit=3)}")


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.settings = QSettings("Blixo", "Blixo")
        set_template_dirs(self._template_dirs())
        self.path = None
        self.dirty = False
        self.undo_stack, self.redo_stack = [], []
        self.res = None
        self._calc_project = None
        self._thread = None
        self._clipboard = []
        self._state = None

        self.canvas = ModelCanvas()
        self.import_canvas = ModelCanvas()
        self.import_canvas.import_mode = True
        self.results = ResultsView()
        self.report = ReportView(self.export_report)
        self._build_central()
        self._build_docks()
        self._build_actions()
        self._build_toolbox()
        self._build_statusbar()
        self._update_recent()

        self._goto_report = False
        for c in (self.canvas, self.import_canvas):
            c.changed.connect(self._on_edit)
            c.selectionChanged.connect(self._on_selection)
            c.cursorMoved.connect(lambda x, y, k: self.status_xy.setText(
                f"x {x:.2f}  y {y:.2f} mm" + (f"  [{k}]" if k else "")))
            c.message.connect(lambda m: self.statusBar().showMessage(m, 10000))
            c.viewChanged.connect(self._update_zoom_label)

        self.set_project(new_project())
        self.resize(1440, 900)
        self.set_sheet("Model")
        QTimer.singleShot(0, self._initial_layout)

    def _initial_layout(self):
        self.resizeDocks([self.lib_dock, self.toolbox_dock], [390, 240], Qt.Horizontal)
        self.resizeDocks([self.toolbox_dock, self.bc_dock], [430, 330], Qt.Vertical)
        self.canvas.zoom_fit()
        self.import_canvas.zoom_fit()

    # ----------------------------------------------------------- layout
    def _build_central(self):
        central = QWidget()
        v = QVBoxLayout(central)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        self.doc_tabs = QTabBar()
        self.doc_tabs.addTab("Untitled")
        self.doc_tabs.setDocumentMode(True)
        v.addWidget(self.doc_tabs)

        self.stack = QStackedWidget()
        imp = QWidget()
        iv = QVBoxLayout(imp)
        iv.setContentsMargins(0, 0, 0, 0)
        iv.setSpacing(0)
        bar = QHBoxLayout()
        bar.setContentsMargins(8, 4, 8, 4)
        self.import_info = QLabel("No drawing imported. Use File > Import DXF.")
        bar.addWidget(self.import_info, 1)
        convert = QToolButton()
        convert.setText("Convert to model…")
        convert.setIcon(icon("convert"))
        convert.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        convert.clicked.connect(self.convert_to_model)
        bar.addWidget(convert)
        iv.addLayout(bar)
        iv.addWidget(with_rulers(self.import_canvas), 1)

        model = QWidget()
        mv = QVBoxLayout(model)
        mv.setContentsMargins(0, 0, 0, 0)
        mv.setSpacing(0)
        mv.addWidget(with_rulers(self.canvas), 1)
        row = QHBoxLayout()
        row.setContentsMargins(6, 2, 6, 2)
        row.addWidget(QLabel("Point:"))
        self.coord = QLineEdit()
        self.coord.setPlaceholderText("x,y  or  @dx,dy (relative), then Enter, while drawing a rectangle or polygon")
        self.coord.returnPressed.connect(self._typed_point)
        row.addWidget(self.coord, 1)
        mv.addLayout(row)

        for w in (imp, model, self.results, self.report):
            self.stack.addWidget(w)
        v.addWidget(self.stack, 1)

        self.sheet_tabs = QTabBar()
        self.sheet_tabs.setShape(QTabBar.RoundedSouth)
        for s in SHEETS:
            self.sheet_tabs.addTab(s)
        self.sheet_tabs.currentChanged.connect(lambda i: self.stack.setCurrentIndex(i))
        sb = QHBoxLayout()
        sb.setContentsMargins(4, 0, 4, 0)
        sb.addWidget(self.sheet_tabs)
        sb.addStretch(1)
        v.addLayout(sb)
        self.setCentralWidget(central)

    def _build_docks(self):
        self.layers_tab = LayersTab()
        self.layers_tab.visibilityChanged.connect(self._layers_visibility)
        self.layers_tab.mappingChanged.connect(lambda: self.commit("Layer material"))
        self.materials_tab = MaterialsTab(self._new_material, self._edit_material, self._delete_material,
                                          self._apply_material)
        self.materials_tab.picked.connect(self._on_material_pick)
        self.bc_tab = BoundariesTab(lambda: self.set_tool("boundary"), self._new_bc, self._edit_bc, self._delete_bc)
        self.bc_tab.picked.connect(lambda n: setattr(self.canvas, "current_bc", n))
        self.bc_tab.tagChanged.connect(lambda t: setattr(self.canvas, "current_tag", t))
        self.bc_tab_left = BoundariesTab(lambda: self.set_tool("boundary"), self._new_bc, self._edit_bc,
                                         self._delete_bc)
        self.bc_tab_left.picked.connect(lambda n: setattr(self.canvas, "current_bc", n))
        self.bc_tab_left.tagChanged.connect(lambda t: setattr(self.canvas, "current_tag", t))
        self.documents_tab = DocumentsTab(lambda p: self.open_path(p), lambda: self.file_open())
        self.materials_tab.added.connect(lambda n: self.commit(f"Add material {n}"))
        self.components_tab = ComponentsTab()
        self.components_tab.picked.connect(self._select_regions)
        self.style_tab = StyleTab()
        self.style_tab.changed.connect(self._apply_style)

        self.lib_tabs = QTabWidget()
        self.lib_tabs.setTabPosition(QTabWidget.South)
        self.lib_tabs.setDocumentMode(True)
        self.lib_tabs.tabBar().setExpanding(False)
        self.lib_tabs.setStyleSheet("QTabBar::tab { padding: 3px 6px; }")
        for w, name in ((self.layers_tab, "Layers"), (self.materials_tab, "Materials"),
                        (self.bc_tab_left, "Boundaries"), (self.components_tab, "Components"),
                        (self.style_tab, "Style"), (self.documents_tab, "Documents")):
            self.lib_tabs.addTab(w, name)
        self.lib_dock = QDockWidget("Materials", self)
        self.lib_dock.setObjectName("library")
        self.lib_dock.setWidget(self.lib_tabs)
        self.lib_tabs.currentChanged.connect(lambda i: self.lib_dock.setWindowTitle(self.lib_tabs.tabText(i)))
        self.lib_tabs.setCurrentWidget(self.materials_tab)
        self.addDockWidget(Qt.LeftDockWidgetArea, self.lib_dock)

        self.bc_dock = QDockWidget("Boundary conditions", self)
        self.bc_dock.setObjectName("boundaries")
        self.bc_dock.setWidget(self.bc_tab)
        self.addDockWidget(Qt.RightDockWidgetArea, self.bc_dock)

        self.props = PropertiesPanel()
        self.props.edited.connect(self._props_edited)
        self.props_dock = QDockWidget("Properties", self)
        self.props_dock.setObjectName("properties")
        self.props_dock.setWidget(self.props)
        self.addDockWidget(Qt.LeftDockWidgetArea, self.props_dock)
        self.resizeDocks([self.lib_dock, self.props_dock], [480, 320], Qt.Vertical)
        self.resizeDocks([self.lib_dock], [360], Qt.Horizontal)

    def _build_actions(self):
        mb = self.menuBar()
        self.actions = {}

        def act(menu, key, text, fn, shortcut=None, ic=None, checkable=False):
            a = QAction(text, self)
            if ic:
                a.setIcon(icon(ic))
            if shortcut:
                a.setShortcut(QKeySequence(shortcut))
            a.setCheckable(checkable)
            # call without Qt's 'checked' argument, which would land in optional parameters
            a.triggered.connect(lambda *_, f=fn: f())
            if menu is not None:
                menu.addAction(a)
            self.actions[key] = a
            return a

        m = mb.addMenu("&File")
        act(m, "new", "New", self.file_new, QKeySequence.New, "new")
        self.new_menu = m.addMenu(icon("template"), "New from template")
        self.new_menu.aboutToShow.connect(self._fill_template_menu)
        act(m, "open", "Open…", self.file_open, QKeySequence.Open, "open")
        act(m, "import", "Import DXF…", self.import_dxf, "Ctrl+I", "import")
        m.addSeparator()
        act(m, "save", "Save", self.file_save, QKeySequence.Save, "save")
        act(m, "saveas", "Save as…", self.file_save_as, QKeySequence.SaveAs, "saveas")
        act(m, "savetemplate", "Save as template…", self.save_as_template, None, "template")
        act(m, "templatedir", "Template folders…", self.choose_template_folder)
        act(m, "importflt", "Import Flixo templates (.flt)…", self.import_flt, None, "template")
        m.addSeparator()
        act(m, "report", "Export report (PDF)…", self.export_report, "Ctrl+P", "report")
        act(m, "exportdxf", "Export DXF…", self.export_dxf)
        act(m, "csv", "Export temperatures (CSV)…", self.export_csv)
        m.addSeparator()
        ex = m.addMenu("Examples")
        act(ex, "ex1", "Balcony slab", lambda: self.open_example(False))
        act(ex, "ex2", "Balcony slab with thermal break", lambda: self.open_example(True))
        act(ex, "ex3", "ISO 10211 validation case 2", self.open_validation)
        m.addSeparator()
        act(m, "quit", "Exit", self.close, QKeySequence.Quit)

        m = mb.addMenu("&Edit")
        act(m, "undo", "Undo", self.undo, QKeySequence.Undo, "undo")
        act(m, "redo", "Redo", self.redo, QKeySequence.Redo, "redo")
        m.addSeparator()
        act(m, "cut", "Cut", self.cut, QKeySequence.Cut, "cut")
        act(m, "copy", "Copy", self.copy, QKeySequence.Copy, "copy")
        act(m, "paste", "Paste", self.paste, QKeySequence.Paste, "paste")
        act(m, "delete", "Delete", lambda: self._active_canvas().delete_selected(), QKeySequence.Delete, "delete")
        act(m, "selectall", "Select all", self._select_all, QKeySequence.SelectAll)

        m = mb.addMenu("&View")
        for s in SHEETS:
            act(m, f"sheet_{s}", f"{s} sheet", lambda _=False, s=s: self.set_sheet(s))
        m.addSeparator()
        act(m, "zoomfit", "Zoom to fit", self.zoom_fit, "F", "zoomfit")
        act(m, "zoomin", "Zoom in", lambda: self._active_canvas().zoom_by(1.25), QKeySequence.ZoomIn, "zoomin")
        act(m, "zoomout", "Zoom out", lambda: self._active_canvas().zoom_by(0.8), QKeySequence.ZoomOut, "zoomout")
        m.addSeparator()
        m.addAction(self.lib_dock.toggleViewAction())
        m.addAction(self.props_dock.toggleViewAction())
        m.addAction(self.bc_dock.toggleViewAction())

        m = mb.addMenu("&Insert")
        tools = (("select", "Select", "S", "select"), ("polygon", "Polygon", "P", "polygon"),
                 ("rect", "Rectangle", "R", "rect"), ("ellipse", "Ellipse", "E", "ellipse"),
                 ("fill", "Fill closed area", "A", "fill"), ("paint", "Assign material", "M", "paint"),
                 ("cavity", "Air cavity", "C", "cavity"), ("erase", "Erase", "X", "erase"),
                 ("measure", "Measure distance", "D", "measure"),
                 ("boundary", "Boundary conditions", "B", "boundary"))
        for tool, text, key, ic in tools:
            act(m, f"tool_{tool}", text, lambda _=False, t=tool: self.set_tool(t), key, ic, True)
        m.addSeparator()
        act(m, "insertdxf", "DXF drawing into this project…", self.insert_dxf, None, "import")

        m = mb.addMenu("&Arrange")
        act(m, "front", "Bring to front", lambda: self._reorder(True), "Ctrl+]", "front")
        act(m, "back", "Send to back", lambda: self._reorder(False), "Ctrl+[", "back")
        m.addSeparator()
        act(m, "mirrorh", "Mirror horizontally", lambda: self.canvas.transform_selected("mirrorh"), None, "mirrorh")
        act(m, "mirrorv", "Mirror vertically", lambda: self.canvas.transform_selected("mirrorv"), None, "mirrorv")
        act(m, "rotate", "Rotate 90°", lambda: self.canvas.transform_selected("rotate"), "Ctrl+R", "rotate")
        act(m, "duplicate", "Duplicate", self._duplicate, "Ctrl+D", "copy")

        m = mb.addMenu("&Tools")
        act(m, "convert", "Convert drawing to model…", self.convert_to_model, None, "convert")
        act(m, "psi", "ψ-value references…", self.edit_psi)
        act(m, "ucalc", "U-value calculator…", self._u_calculator)
        m.addSeparator()
        act(m, "check", "Check model", self.check_model, None, "check")
        act(m, "settings", "Calculation settings…", self.edit_settings, None, "settings")

        m = mb.addMenu("&Results")
        act(m, "calculate", "Calculate", self.calculate, "F5", "calculate")
        act(m, "prepare", "Prepare report", self.prepare_report, "F6", "report")
        m.addSeparator()
        from ..plotting import VIEWS
        for k, v in VIEWS.items():
            act(m, f"view_{k}", v, lambda _=False, k=k: self._show_view(k))
        m.addSeparator()
        act(m, "validate", "Run ISO 10211 validation", self.run_validation)

        m = mb.addMenu("&Window")
        m.addAction(self.lib_dock.toggleViewAction())
        m.addAction(self.props_dock.toggleViewAction())
        m.addAction(self.bc_dock.toggleViewAction())
        act(m, "resetlayout", "Reset layout", self._reset_layout)

        m = mb.addMenu("&Help")
        act(m, "about", "About Blixo", self.about)

        tb1 = QToolBar("Standard")
        tb1.setObjectName("standard")
        new_btn = QToolButton()
        new_btn.setDefaultAction(self.actions["new"])
        new_btn.setMenu(self.new_menu)
        new_btn.setPopupMode(QToolButton.MenuButtonPopup)
        tb1.addWidget(new_btn)
        for k in ("open", "import", "save", "saveas", "report", None, "cut", "copy", "paste", None,
                  "undo", "redo", None, "calculate", None, "settings", "check", None, "zoomfit", "zoomin", "zoomout"):
            tb1.addSeparator() if k is None else tb1.addAction(self.actions[k])
        self.addToolBar(tb1)
        self.addToolBarBreak()
        tb2 = QToolBar("Drawing")
        tb2.setObjectName("drawing")
        for k in ("tool_select", "tool_rect", "tool_ellipse", "tool_polygon", "tool_fill", "tool_paint",
                  "tool_cavity", "tool_erase", "tool_measure", None,
                  "delete", "front", "back", "mirrorh", "mirrorv", "rotate", None,
                  "import", "convert", "tool_boundary", "calculate", "prepare"):
            tb2.addSeparator() if k is None else tb2.addAction(self.actions[k])
        self.addToolBar(tb2)
        for tb in (tb1, tb2):
            tb.setIconSize(tb.iconSize().boundedTo(tb.iconSize()))

    def _build_toolbox(self):
        self.toolbox = ToolboxPanel(self.actions, self.open_path)
        self.toolbox_dock = QDockWidget("Toolbox", self)
        self.toolbox_dock.setObjectName("toolbox")
        self.toolbox_dock.setWidget(self.toolbox)
        self.addDockWidget(Qt.RightDockWidgetArea, self.toolbox_dock)
        self.splitDockWidget(self.toolbox_dock, self.bc_dock, Qt.Vertical)
        for name in ("&View", "&Window"):
            m = next(a.menu() for a in self.menuBar().actions() if a.text() == name)
            first = m.actions()[-1] if name == "&View" else m.actions()[0]
            m.insertAction(first, self.toolbox_dock.toggleViewAction()) if name == "&Window" else \
                m.addAction(self.toolbox_dock.toggleViewAction())

    def _build_statusbar(self):
        self.status_xy = QLabel()
        self.progress = QProgressBar()
        self.progress.setMaximumWidth(200)
        self.progress.hide()
        self.zoom_label = QLabel("100%")
        self.zoom_slider = QSlider(Qt.Horizontal)
        self.zoom_slider.setRange(0, 1000)
        self.zoom_slider.setFixedWidth(140)
        self.zoom_slider.valueChanged.connect(self._zoom_slider_moved)
        for w in (self.status_xy, self.progress, self.zoom_label, self.zoom_slider):
            self.statusBar().addPermanentWidget(w)

    def _reset_layout(self):
        for d, area in ((self.lib_dock, Qt.LeftDockWidgetArea), (self.props_dock, Qt.LeftDockWidgetArea),
                        (self.toolbox_dock, Qt.RightDockWidgetArea), (self.bc_dock, Qt.RightDockWidgetArea)):
            d.setFloating(False)
            d.show()
            self.addDockWidget(area, d)

    # ------------------------------------------------------------ sheets
    def set_sheet(self, name):
        self.sheet_tabs.setCurrentIndex(SHEETS.index(name))

    def sheet(self):
        return SHEETS[self.sheet_tabs.currentIndex()]

    def _active_canvas(self):
        return self.import_canvas if self.sheet() == "Import" else self.canvas

    def zoom_fit(self):
        self._active_canvas().zoom_fit()

    def _update_zoom_label(self):
        pct = self._active_canvas().zoom_percent()
        self.zoom_label.setText(f"{pct:.0f}%")
        self.zoom_slider.blockSignals(True)
        self.zoom_slider.setValue(int(np.clip((np.log10(max(pct, 1e-3)) + 1) / 5 * 1000, 0, 1000)))
        self.zoom_slider.blockSignals(False)

    def _zoom_slider_moved(self, v):
        self._active_canvas().set_zoom_percent(10 ** (v / 1000 * 5 - 1))

    # ----------------------------------------------------------- project
    def set_project(self, project, path=None):
        self.project = project
        self.path = path
        self.res = None
        self.undo_stack.clear()
        self.redo_stack.clear()
        self.dirty = False
        self.canvas.hidden_layers = set()
        self.import_canvas.hidden_layers = set()
        self.canvas.set_project(project)
        self.import_canvas.set_project(project)
        self.results.set_results(project, None)
        self.report.clear()
        if self.canvas.current_material not in project.materials:
            self.canvas.current_material = UNDEFINED if UNDEFINED in project.materials else next(iter(project.materials), None)
        if self.canvas.current_bc not in project.boundary_conditions:
            self.canvas.current_bc = next((n for n, b in project.boundary_conditions.items()
                                           if b.kind != "adiabatic"), None)
        self._refresh_panels()
        self.set_tool("select")
        self.canvas.zoom_fit()
        self.import_canvas.zoom_fit()
        self._state = self._snapshot()
        self._set_title()

    def _refresh_panels(self):
        self.import_canvas.current_material = self.canvas.current_material
        self.import_canvas.current_bc = self.canvas.current_bc
        self.import_canvas.refresh()
        self.canvas.refresh()
        self.materials_tab.fill(self.project, self.canvas.current_material)
        self.bc_tab.fill(self.project, self.canvas.current_bc)
        self.bc_tab_left.fill(self.project, self.canvas.current_bc)
        self.layers_tab.set_project(self.project, self.canvas.hidden_layers)
        self.components_tab.fill(self.project, self.canvas.selected)
        self.props.show_for(self.project, self.canvas.selected)
        n = len(self.project.import_lines)
        layers = len({ln["layer"] for ln in self.project.import_lines})
        self.import_info.setText(
            f"{n} lines on {layers} layers from {self.project.import_source or 'the drawing'}.  "
            "1) Pick a material and click areas with the fill tool (A).  2) Convert to model.  "
            "3) Boundary conditions.  4) Calculate.  5) Report."
            if n else "No drawing imported. Use File > Import DXF.")

    def _snapshot(self):
        return json.dumps(self.project.to_dict())

    def _on_edit(self, what):
        self.undo_stack.append(self._state)
        self.redo_stack.clear()
        self._state = self._snapshot()
        self.dirty = True
        self.res = None
        self._set_title()
        self._refresh_panels()

    def _restore(self, state):
        sel = self.canvas.selected
        self.project = Project.from_dict(json.loads(state))
        self._state = state
        for c in (self.canvas, self.import_canvas):
            c.project = self.project
            c.rebuild_linework()
        self.canvas.invalidate_faces()
        self.canvas.selected = [i for i in sel if i < len(self.project.regions)]
        self.canvas.refresh()
        self.import_canvas.refresh()
        self._refresh_panels()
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
        self.canvas.refresh()
        self._on_edit(what)

    def _set_title(self):
        name = Path(self.path).stem if self.path else (self.project.name or "Untitled")
        self.doc_tabs.setTabText(0, name + (" *" if self.dirty else ""))
        self.setWindowTitle(f"Blixo {__version__} — {name}{' *' if self.dirty else ''}")

    def _confirm_discard(self):
        if not self.dirty:
            return True
        r = QMessageBox.question(self, "Blixo", "Save changes to the current project?",
                                 QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel)
        if r == QMessageBox.Save:
            return self.file_save()
        return r == QMessageBox.Discard

    def _fill_template_menu(self):
        self.new_menu.clear()
        for name in list_templates():
            a = self.new_menu.addAction(name)
            a.triggered.connect(lambda _=False, n=name: self.file_new(n))

    def file_new(self, template=None):
        if not self._confirm_discard():
            return
        name = template if isinstance(template, str) else self.settings.value("template", DEFAULT_TEMPLATE)
        ok = name in list_templates() or (str(name).lower().endswith((".blx", ".flt")) and Path(name).is_file())
        self.set_project(load_template(name if ok else DEFAULT_TEMPLATE))
        self.set_sheet("Model")

    def file_open(self, path=None):
        if not self._confirm_discard():
            return
        template, units = None, "auto"
        if not path:
            dlg = ImportDxfDialog(self, self.settings.value("dir", ""),
                                  self.settings.value("template", DEFAULT_TEMPLATE), projects=True)
            if dlg.exec() != QDialog.Accepted:
                return
            path, template, units = dlg.chosen()
        if not path:
            return
        if str(path).lower().endswith(".dxf"):
            self.dirty = False  # already confirmed above
            return self.import_dxf(path, template, units if units else "auto")
        try:
            p = Project.load(path)
        except Exception as e:  # noqa: BLE001
            QMessageBox.critical(self, "Blixo", f"Could not open the file:\n{e}")
            return
        for k, v in default_materials().items():
            p.materials.setdefault(k, v)
        for k, v in default_boundary_conditions().items():
            p.boundary_conditions.setdefault(k, v)
        self.settings.setValue("dir", str(Path(path).parent))
        self._add_recent(path)
        self.set_project(p, path)
        self.set_sheet("Model" if p.regions or not p.import_lines else "Import")

    def file_save(self):
        if not self.path:
            return self.file_save_as()
        self.project.save(self.path)
        self._add_recent(self.path)
        self.dirty = False
        self._set_title()
        self.statusBar().showMessage(f"Saved {self.path}", 5000)
        return True

    def file_save_as(self):
        path, _ = QFileDialog.getSaveFileName(self, "Save project", self.settings.value("dir", ""), FILE_FILTER)
        if not path:
            return False
        if not path.lower().endswith(".blx"):
            path += ".blx"
        self.path = path
        self.settings.setValue("dir", str(Path(path).parent))
        return self.file_save()

    def save_as_template(self):
        name, ok = QInputDialog.getText(self, "Save as template",
                                        "Template name (materials, boundary conditions, layer table and settings "
                                        "are saved, not the drawing):")
        if ok and name.strip():
            path = save_template(self.project, name.strip())
            self.statusBar().showMessage(f"Template saved: {path}", 8000)

    # ------------------------------------------------- templates and recent
    def _template_dirs(self):
        v = self.settings.value("template_dirs", [])
        if isinstance(v, str):
            v = [v] if v else []
        return [d for d in (v or []) if d]

    def choose_template_folder(self):
        dirs = self._template_dirs()
        msg = ("Blixo lists templates from its own folder, your saved templates in\n"
               f"{user_template_dir()}\nand these extra folders:\n\n" + ("\n".join(dirs) or "(none)") +
               "\n\nAdd a folder with templates (.blx or Flixo .flt)?")
        box = QMessageBox(QMessageBox.Question, "Template folders", msg, parent=self)
        add = box.addButton("Add folder…", QMessageBox.AcceptRole)
        clear = box.addButton("Clear extra folders", QMessageBox.DestructiveRole) if dirs else None
        box.addButton(QMessageBox.Close)
        box.exec()
        if box.clickedButton() is add:
            d = QFileDialog.getExistingDirectory(self, "Template folder", dirs[-1] if dirs else "")
            if d and d not in dirs:
                dirs.append(d)
        elif clear is not None and box.clickedButton() is clear:
            dirs = []
        else:
            return
        self.settings.setValue("template_dirs", dirs)
        set_template_dirs(dirs)
        self.statusBar().showMessage(f"{len(list_templates())} templates available", 6000)

    def import_flt(self, paths=None):
        from ..templates import import_flt_templates
        if not paths:
            paths, _ = QFileDialog.getOpenFileNames(self, "Import Flixo templates", self.settings.value("fltdir", ""),
                                                    "Flixo templates (*.flt);;All files (*)")
        if not paths:
            return
        self.settings.setValue("fltdir", str(Path(paths[0]).parent))
        done, failed = [], []
        for f in paths:
            try:
                done += import_flt_templates([f])
            except Exception as e:  # noqa: BLE001
                failed.append(f"{Path(f).name}: {e}")
        msg = (f"{len(done)} template(s) imported. They are now in the Template list of the Import and Open "
               "dialogs and under File > New from template:\n\n" + "\n".join(p.stem for p in done))
        if failed:
            msg += "\n\nCould not read:\n" + "\n".join(failed)
        QMessageBox.information(self, "Import Flixo templates", msg)

    def _recent(self):
        v = self.settings.value("recent", [])
        if isinstance(v, str):
            v = [v] if v else []
        return [p for p in (v or []) if p and Path(p).exists()]

    def _add_recent(self, path):
        path = str(Path(path).resolve())
        r = [p for p in self._recent() if p != path]
        self.settings.setValue("recent", [path] + r[:11])
        self._update_recent()

    def _update_recent(self):
        r = self._recent()
        if hasattr(self, "toolbox"):
            self.toolbox.set_recent(r)
        self.documents_tab.set_recent(r)

    def open_path(self, path):
        if str(path).lower().endswith(".dxf"):
            self.import_dxf(path, self.settings.value("template", DEFAULT_TEMPLATE))
        else:
            self.file_open(path)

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
            self.set_sheet("Model")

    def open_example(self, thermal_break=False):
        from ..examples import balcony_slab
        if self._confirm_discard():
            self.set_project(balcony_slab(thermal_break))
            self.set_sheet("Model")

    # ------------------------------------------------------------ import
    def import_dxf(self, path=None, template=None, units="auto"):
        """Import a DXF into a new project created from a template."""
        if not self._confirm_discard():
            return
        if path is None:
            dlg = ImportDxfDialog(self, self.settings.value("dxfdir", ""),
                                  self.settings.value("template", DEFAULT_TEMPLATE))
            if dlg.exec() != QDialog.Accepted:
                return
            path, template, units = dlg.chosen()
            if not path:
                return
        template = template or DEFAULT_TEMPLATE
        project = load_template(template)
        if not self._read_dxf_into(project, path, None if units == "auto" else units):
            return
        project.name = Path(path).stem
        self.settings.setValue("dxfdir", str(Path(path).parent))
        self.settings.setValue("template", template)
        self._add_recent(path)
        self.set_project(project)
        self.dirty = True
        self._set_title()
        self.set_sheet("Import")
        self.set_tool("fill")
        self.import_canvas.zoom_fit()
        self.canvas.zoom_fit()

    def insert_dxf(self):
        path, _ = QFileDialog.getOpenFileName(self, "Insert DXF drawing", self.settings.value("dxfdir", ""),
                                              "DXF files (*.dxf)")
        if path and self._read_dxf_into(self.project, path, None):
            self.canvas.rebuild_linework()
            self.import_canvas.rebuild_linework()
            self.canvas.invalidate_faces()
            self.commit("Insert DXF")
            self.set_sheet("Import")
            self.import_canvas.zoom_fit()

    def _read_dxf_into(self, project, path, units):
        from ..dxf_import import read_dxf_linework
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            lines, scale = read_dxf_linework(path, scale=units)
        except Exception as e:  # noqa: BLE001
            QApplication.restoreOverrideCursor()
            QMessageBox.critical(self, "Blixo", f"Could not read the DXF file:\n{e}")
            return False
        QApplication.restoreOverrideCursor()
        if not lines:
            QMessageBox.warning(self, "Blixo", "The drawing contains no lines, arcs or polylines.")
            return False
        project.import_lines += lines
        project.import_source = Path(path).name
        self.statusBar().showMessage(f"Imported {len(lines)} lines (1 drawing unit = {scale:g} mm).", 10000)
        return True

    def convert_to_model(self):
        if not self.project.import_lines:
            QMessageBox.information(self, "Blixo", "Import a DXF drawing first (File > Import DXF).")
            return
        from ..dxf_import import faces_to_regions, find_faces, unassigned_faces
        visible = sorted({ln["layer"] for ln in self.project.import_lines} - self.canvas.hidden_layers)
        dlg = ConvertDialog(self.project, visible, self)
        if dlg.exec() != QDialog.Accepted:
            return
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            faces = find_faces(self.project.import_lines, layers=dlg.layers())
            if not dlg.keep.isChecked():
                self.project.regions = []
            elif self.project.regions:
                faces = unassigned_faces(self.project, faces)
            n = len(self.project.regions)
            if dlg.add_rest.isChecked():
                faces_to_regions(self.project, faces, dlg.solid.currentText(),
                                 dlg.cavity.currentText() if dlg.nesting.isChecked() else None,
                                 use_layers=dlg.use_layers.isChecked())
            n = len(self.project.regions)
        finally:
            QApplication.restoreOverrideCursor()
        if n == 0:
            QMessageBox.warning(self, "Blixo", "No closed areas were found. Outlines with gaps cannot be "
                                "converted; close them or draw the regions with the polygon tool.")
            return
        self.canvas.selected = []
        self.canvas.show_import = False
        self.style_tab.drawing.blockSignals(True)
        self.style_tab.drawing.setChecked(False)
        self.style_tab.drawing.blockSignals(False)
        self.commit("Convert to model")
        self.set_sheet("Model")
        self.canvas.zoom_fit()
        undefined = sum(1 for r in self.project.regions if r.material == UNDEFINED)
        msg = f"The model has {n} regions. Next: pick boundary conditions on the right and click the outer edges."
        if undefined:
            msg += (f" {undefined} still have 'Undefined material' (red): pick a material and click them "
                    "with the paint tool (M).")
        self.statusBar().showMessage(msg, 20000)
        self.set_tool("paint" if undefined else "boundary")

    def _layers_visibility(self):
        hidden = self.layers_tab.hidden()
        for c in (self.canvas, self.import_canvas):
            c.hidden_layers = hidden
            c.refresh()
        self.canvas.invalidate_faces()

    # ------------------------------------------------------------- tools
    def set_tool(self, tool):
        for k, a in self.actions.items():
            if k.startswith("tool_"):
                a.setChecked(k == f"tool_{tool}")
        if hasattr(self, "toolbox"):
            self.toolbox.set_current_tool(tool)
        if self.sheet() == "Import" and tool in ("select", "fill", "paint", "cavity", "erase", "measure"):
            target = self.import_canvas
        else:
            target = self.canvas
            if self.sheet() != "Model":
                self.set_sheet("Model")
        target.set_tool(tool)
        if tool == "boundary":
            self.bc_dock.show()
            self.bc_dock.raise_()
        elif tool in ("fill", "paint", "rect", "ellipse", "polygon"):
            self.lib_tabs.setCurrentWidget(self.materials_tab)
        target.setFocus()

    def _apply_style(self):
        s = self.style_tab
        for c in (self.canvas, self.import_canvas):
            c.show_grid = s.grid.isChecked()
        self.canvas.show_outlines = s.outlines.isChecked()
        self.canvas.show_import = s.drawing.isChecked()
        self.canvas.snap_grid = s.snap_grid.isChecked()
        self.canvas.snap_objects = s.snap_obj.isChecked()
        self.canvas.refresh()
        self.import_canvas.refresh()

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

    def _select_regions(self, sel):
        self.canvas.selected = list(sel)
        self.canvas.refresh()
        self.props.show_for(self.project, self.canvas.selected)

    def _select_all(self):
        self._select_regions(range(len(self.project.regions)))
        self.components_tab.fill(self.project, self.canvas.selected)

    def _on_selection(self, sel):
        src = self.sender()
        if isinstance(src, ModelCanvas):
            other = self.import_canvas if src is self.canvas else self.canvas
            other.selected = list(sel)
            other.refresh()
        self.props.show_for(self.project, sel)
        self.components_tab.fill(self.project, sel)

    def _props_edited(self, what):
        self.commit(what)

    # --------------------------------------------------------- clipboard
    def copy(self):
        self._clipboard = [copy.deepcopy(self.project.regions[i]) for i in self.canvas.selected]

    def cut(self):
        self.copy()
        self.canvas.delete_selected()

    def paste(self):
        if not self._clipboard:
            return
        off = self.canvas.grid_step() * 5
        new = []
        for r in self._clipboard:
            r = copy.deepcopy(r)
            r.points = [[x + off, y - off] for x, y in r.points]
            r.holes = [[[x + off, y - off] for x, y in h] for h in r.holes]
            self.project.regions.append(r)
            new.append(len(self.project.regions) - 1)
        self._clipboard = [copy.deepcopy(self.project.regions[i]) for i in new]
        self.canvas.selected = new
        self.commit("Paste")

    def _duplicate(self):
        self.copy()
        self.paste()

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

    # --------------------------------------------------------- materials
    def _on_material_pick(self, name):
        self.canvas.current_material = name
        self.import_canvas.current_material = name
        self.statusBar().showMessage(f"Current material: {name}", 4000)

    def _apply_material(self):
        if self.canvas.selected and self.canvas.current_material:
            for i in self.canvas.selected:
                self.project.regions[i].material = self.canvas.current_material
            self.commit("Material")

    def _new_material(self):
        dlg = MaterialDialog(parent=self)
        if dlg.exec() == QDialog.Accepted:
            m = dlg.material()
            self.project.add_material(m)
            self.canvas.current_material = m.name
            self.commit("New material")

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
                for k, v in list(self.project.layer_materials.items()):
                    if v == name:
                        self.project.layer_materials[k] = m.name
            self.canvas.current_material = m.name
            self.commit("Edit material")

    def _delete_material(self):
        name = self.canvas.current_material
        if name not in self.project.materials:
            return
        if any(r.material == name for r in self.project.regions):
            QMessageBox.information(self, "Blixo", "This material is used in the model.")
            return
        del self.project.materials[name]
        self.canvas.current_material = None
        self.commit("Delete material")

    # ----------------------------------------------------- boundary conds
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
            self.project.boundary_conditions = {(b.name if k == name else k): (b if k == name else v)
                                                for k, v in self.project.boundary_conditions.items()}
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
            QMessageBox.information(self, "Blixo", "This boundary condition is assigned to edges.")
            return
        del self.project.boundary_conditions[name]
        self.canvas.current_bc = None
        self.commit("Delete boundary condition")

    # --------------------------------------------------------------- psi
    def edit_psi(self):
        dlg = PsiDialog(self.project, lambda: self._u_calculator(dlg), self)
        if dlg.exec() == QDialog.Accepted:
            self.project.psi_references = dlg.references()
            self.commit("ψ references")

    def _u_calculator(self, psi_dialog=None):
        dlg = UCalculator(self.project, self)
        if dlg.exec() == QDialog.Accepted and dlg.u is not None:
            if isinstance(psi_dialog, PsiDialog):
                psi_dialog._add(dlg.label.text(), dlg.u, dlg.length.value())
            else:
                from ..model import PsiReference
                self.project.psi_references.append(PsiReference(dlg.label.text(), dlg.u, dlg.length.value()))
                self.commit("ψ references")

    # ------------------------------------------------------- calculation
    def check_model(self):
        probs = self.project.validate()
        if probs:
            QMessageBox.warning(self, "Model check", "\n".join(probs[:30]))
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
            QMessageBox.warning(self, "Cannot calculate", "\n".join(probs[:30]))
            return
        self._calc_project = Project.from_dict(self.project.to_dict())
        self._calc_project.import_lines = []
        self._thread = QThread(self)
        self._worker = Worker(self._calc_project)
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
        self.set_results(self._calc_project, res)
        if self._goto_report:
            self._goto_report = False
            self.set_sheet("Report")

    def prepare_report(self):
        """Show the report sheet, calculating first if needed."""
        if self.res is None:
            self._goto_report = True
            self.calculate()
            if self._thread is None:  # calculation could not start
                self._goto_report = False
            return
        self.set_sheet("Report")

    def set_results(self, project, res):
        self._calc_project = project
        self.res = res
        self.results.set_results(project, res)
        self.report.show_report(project, res)
        self.set_sheet("Results")
        self.statusBar().showMessage(f"Calculated: heat flow {res.heat_in:.3f} W/m, {res.mesh.n_nodes} nodes, "
                                     f"{res.elapsed:.2f} s", 15000)

    def _on_failed(self, msg):
        self._end_thread()
        QMessageBox.critical(self, "Calculation failed", msg)

    def _show_view(self, key):
        if not self._need_results():
            return
        self.results.view.setCurrentIndex(self.results.view.findData(key))
        self.set_sheet("Results")

    # ------------------------------------------------------- export
    def _need_results(self):
        if self.res is None:
            QMessageBox.information(self, "Blixo", "Calculate the model first (F5).")
            return False
        return True

    def export_dxf(self):
        path, _ = QFileDialog.getSaveFileName(self, "Export DXF", "", "DXF drawing (*.dxf)")
        if path:
            from ..dxf_import import export_dxf
            export_dxf(self.project, path)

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
        QMessageBox.information(self, "ISO 10211 validation", ("PASSED\n\n" if ok else "FAILED\n\n") + "\n".join(lines))

    def about(self):
        QMessageBox.about(self, "About Blixo",
                          f"<h3>Blixo {__version__}</h3><p>Open-source 2D thermal bridge and heat "
                          "transfer analysis.</p><p>Finite element solver with adaptive meshing, "
                          "U-values, ψ-values and fRsi, validated against EN ISO 10211.</p>"
                          "<p>Released under the MIT License.</p>")


def run(argv=None) -> int:
    app = QApplication.instance() or QApplication(argv or sys.argv)
    app.setApplicationName("Blixo")
    app.setOrganizationName("Blixo")
    app.setStyle("Fusion")
    icon_path = Path(__file__).resolve().parent.parent / "data" / "blixo.png"
    if icon_path.exists():
        app.setWindowIcon(QIcon(str(icon_path)))
    w = MainWindow()
    w.show()
    args = [a for a in (argv or sys.argv)[1:] if a.lower().endswith((".blx", ".bsx", ".dxf"))]
    if args:
        if args[0].lower().endswith(".dxf"):
            w.import_dxf(args[0])
        else:
            w.file_open(args[0])
    return app.exec()
