"""Blixo main window."""
from __future__ import annotations

import copy
import json
import sys
import traceback
from pathlib import Path

import numpy as np
from PySide6.QtCore import QObject, QPointF, QSettings, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QAction, QActionGroup, QIcon, QKeySequence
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
from .panels import (BoundariesTab, ComponentsTab, DocumentsTab, ImportDxfDialog, LayersTab, MaterialsTab,
                     PropertiesPanel, PsiDialog, StyleTab, ToolboxPanel, UCalculator)
from .report_sheet import ReportCanvas, default_object, encode_image_file
from .results import ResultsView
from .workflow_dialogs import CalculationDialog, InsertValueDialog, PrintDialog, UValueDialog

FILE_FILTER = "Blixo project (*.blx *.bsx);;All files (*)"
FIXED_SHEETS = ("Import", "Model", "Master-Report")
SHEETS = FIXED_SHEETS  # report pages follow, then "+"
ADD_TAB = "+"


class Stopped(Exception):
    pass


def new_project() -> Project:
    from ..reports import ensure_pages
    p = Project()
    p.materials = default_materials()
    p.boundary_conditions = default_boundary_conditions()
    ensure_pages(p)
    return p


class Worker(QObject):
    progress = Signal(str, float)
    finished = Signal(object)
    failed = Signal(str)

    def __init__(self, project):
        super().__init__()
        self.project = project
        self.stop = False

    def _progress(self, m, f):
        if self.stop:
            raise Stopped()
        self.progress.emit(m, f)

    def run(self):
        from ..analysis import analyse
        try:
            self.finished.emit(analyse(self.project, progress=self._progress))
        except Stopped:
            self.failed.emit("")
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
        self.report_canvas = ReportCanvas()
        self.calc_dialog = None
        self._results_window = None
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
            c.toolChosen.connect(self._on_canvas_tool)
        self.canvas.placeAt.connect(self._place_glass)
        self._pending_glass = None
        self.canvas.materialChosen.connect(self._on_material_pick)
        self.canvas.bcChosen.connect(self._on_bc_pick)
        rc = self.report_canvas
        rc.changed.connect(self._on_report_edit)
        rc.selectionChanged.connect(self._on_report_selection)
        rc.message.connect(lambda m: self.statusBar().showMessage(m, 10000))
        rc.insertRequested.connect(self._insert_report_object)

        self.set_project(new_project())
        # fill most of the screen whatever the interface size
        scr = QApplication.primaryScreen()
        if scr is not None:
            g = scr.availableGeometry()
            self.resize(int(g.width() * 0.9), int(g.height() * 0.9))
        else:
            self.resize(1440, 900)
        self.set_sheet("Model")
        QTimer.singleShot(0, self._initial_layout)

    def _initial_layout(self):
        self.resizeDocks([self.lib_dock, self.toolbox_dock], [390, 240], Qt.Horizontal)
        self.canvas.zoom_fit()
        self.import_canvas.zoom_fit()

    # ----------------------------------------------------------- layout
    def _build_central(self):
        central = QWidget()
        v = QVBoxLayout(central)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        # DXF import bar, as long as the drawing has not been converted
        self.import_bar = QWidget()
        self.import_bar.setObjectName("importbar")
        self.import_bar.setStyleSheet("#importbar { background: #fff8d6; border-bottom: 1px solid #d9cf9c; }")
        bar = QHBoxLayout(self.import_bar)
        bar.setContentsMargins(8, 3, 4, 3)
        self.import_info = QLabel()
        bar.addWidget(self.import_info, 1)
        for text, tip, fn in (("Materials", "Layer to material table (Layers tab)", self._show_layer_table),
                              ("Model", "Go to the Model sheet", lambda: self.set_sheet("Model")),
                              ("DXF Conversion", "Convert the drawing into domains", self.convert_to_model)):
            b = QToolButton()
            b.setText(text)
            b.setToolTip(tip)
            b.clicked.connect(fn)
            if text == "DXF Conversion":
                b.setIcon(icon("convert"))
                b.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
                self.convert_button = b
            bar.addWidget(b)
        close = QToolButton()
        close.setText("×")
        close.setAutoRaise(True)
        close.setToolTip("Hide this bar")
        close.clicked.connect(lambda: (setattr(self, "_import_bar_closed", True), self.import_bar.hide()))
        bar.addWidget(close)
        self._import_bar_closed = False
        v.addWidget(self.import_bar)

        self.doc_tabs = QTabBar()
        self.doc_tabs.addTab("Untitled")
        self.doc_tabs.setDocumentMode(True)
        self.doc_tabs.setTabsClosable(True)
        self.doc_tabs.tabCloseRequested.connect(lambda _i: self.close_document())
        v.addWidget(self.doc_tabs)

        self.stack = QStackedWidget()
        self.stack.addWidget(with_rulers(self.import_canvas))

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
        self.stack.addWidget(model)
        self.stack.addWidget(self.report_canvas)
        v.addWidget(self.stack, 1)

        self.sheet_tabs = QTabBar()
        self.sheet_tabs.setProperty("sheetTabs", True)
        self.sheet_tabs.setShape(QTabBar.RoundedSouth)
        self.sheet_tabs.setExpanding(False)
        self.sheet_tabs.currentChanged.connect(self._on_sheet_changed)
        self.sheet_tabs.tabBarDoubleClicked.connect(self._rename_report)
        sb = QHBoxLayout()
        sb.setContentsMargins(4, 0, 4, 0)
        sb.addWidget(self.sheet_tabs)
        sb.addStretch(1)
        v.addLayout(sb)
        self.setCentralWidget(central)
        self._last_sheet = "Model"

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
        self.bc_tab_left.picked.connect(self._on_bc_pick)
        self.bc_tab_left.tagChanged.connect(lambda t: setattr(self.canvas, "current_tag", t))
        self.bc_tab_left.added.connect(lambda n: self.commit(f"Add boundary condition {n}"))
        self.bc_tab.added.connect(lambda n: self.commit(f"Add boundary condition {n}"))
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
        for w, name in ((self.layers_tab, "Layers"), (self.materials_tab, "Materials"),
                        (self.bc_tab_left, "Boundary"), (self.components_tab, "Components"),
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
        self.bc_dock.hide()  # boundary conditions live in the left dock; this one is optional (Window menu)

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
        act(m, "windowreport", "Window thermal report (Uw / NFRC Ut)…", self.window_report, "Ctrl+W", "report")
        m.addSeparator()
        act(m, "report", "Print…", self.print_document, "Ctrl+P", "report")
        act(m, "protocol", "Export calculation protocol (PDF)…", self.export_report)
        act(m, "exportdxf", "Export DXF for Flixo or CAD…", self.export_dxf)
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
        for s_ in ("Import", "Model", "Master-Report", "Report 1"):
            act(m, f"sheet_{s_}", f"{s_} sheet", lambda _=False, s_=s_: self.set_sheet(s_))
        m.addSeparator()
        act(m, "zoomfit", "Zoom to fit", self.zoom_fit, "F", "zoomfit")
        act(m, "zoomin", "Zoom in", lambda: self._active_canvas().zoom_by(1.25), QKeySequence.ZoomIn, "zoomin")
        act(m, "zoomout", "Zoom out", lambda: self._active_canvas().zoom_by(0.8), QKeySequence.ZoomOut, "zoomout")
        m.addSeparator()
        m.addAction(self.lib_dock.toggleViewAction())
        m.addAction(self.props_dock.toggleViewAction())
        m.addAction(self.bc_dock.toggleViewAction())
        m.addSeparator()
        from .help import interface_size_menu
        interface_size_menu(m.addMenu("Interface size"), self)

        m = mb.addMenu("&Insert")
        tools = (("select", "Select", "S", "select"), ("polygon", "Polygon domain", "P", "polygon"),
                 ("rect", "Rectangular domain", "R", "rect"), ("ellipse", "Elliptical domain", "E", "ellipse"),
                 ("fill", "Fill closed area", "A", "fill"), ("paint", "Assign Properties", "M", "paint"),
                 ("cavity", "Air cavity", "C", "cavity"), ("erase", "Erase", "X", "erase"),
                 ("measure", "Measure distance", "D", "measure"),
                 ("boundary", "Boundary condition", "B", "boundary"))
        for tool, text, key, ic in tools:
            act(m, f"tool_{tool}", text, lambda _=False, t=tool: self.set_tool(t), key, ic, True)
        act(m, "insertglass", "Glass unit…", self.insert_glass_unit, "Ctrl+Shift+G", "rect")
        m.addSeparator()
        act(m, "insertdxf", "DXF drawing into this project…", self.insert_dxf, None, "import")
        rm = m.addMenu("Report object")
        rtools = (("select", "Select, move, scale", "select"), ("result", "Result object", "report"),
                  ("uvalue", "U-value…", "calculate"), ("heatflow", "Heat flow Φ", "check"),
                  ("value", "Other value (ψ, L2D, fRsi…)", "check"), ("frame_formula", "Frame U-value Uf formula", "calculate"),
                  ("materials_table", "Materials table", "paint"), ("color_scale", "Temperature scale", "settings"),
                  ("results_table", "Results table", "document"), ("line", "Line", "measure"),
                  ("rect", "Rectangle", "rect"), ("ellipse", "Ellipse", "ellipse"), ("text", "Text", "new"),
                  ("image", "Image (logo)…", "open"))
        for key, text, ic in rtools:
            act(rm, f"rtool_{key}", text, lambda _=False, k=key: self.set_report_tool(k), None, ic)
        rm.addSeparator()
        act(rm, "addreport", "New report page", self.add_report)
        act(rm, "delreport", "Delete this report page", self.delete_report)

        m = mb.addMenu("&Arrange")
        act(m, "front", "Bring to front", lambda: self._reorder(True), "Ctrl+]", "front")
        act(m, "back", "Send to back", lambda: self._reorder(False), "Ctrl+[", "back")
        m.addSeparator()
        act(m, "mirrorh", "Mirror horizontally", lambda: self.canvas.transform_selected("mirrorh"), None, "mirrorh")
        act(m, "mirrorv", "Mirror vertically", lambda: self.canvas.transform_selected("mirrorv"), None, "mirrorv")
        act(m, "rotate", "Rotate 90°", lambda: self.canvas.transform_selected("rotate"), "Ctrl+R", "rotate")
        act(m, "duplicate", "Duplicate", self._duplicate, "Ctrl+D", "copy")

        m = mb.addMenu("&Tools")
        act(m, "convert", "DXF Conversion", self.convert_to_model, None, "convert")
        act(m, "psi", "ψ-value references…", self.edit_psi)
        act(m, "ucalc", "U-value calculator…", self._u_calculator)
        act(m, "glasslib", "Glass library…", self.glass_library)
        act(m, "windowreport2", "Window thermal report (Uw / NFRC Ut)…", self.window_report)
        m.addSeparator()
        act(m, "check", "Check model", self.check_model, None, "check")
        act(m, "settings", "Calculation settings…", self.edit_settings, None, "settings")
        from ..standards import STANDARDS
        sm = m.addMenu("Calculation standard")
        self.standard_group = QActionGroup(self)
        self.standard_group.setExclusive(True)
        for key, text in STANDARDS.items():
            a = act(sm, f"standard_{key}", text, lambda k=key: self.set_standard(k), checkable=True)
            self.standard_group.addAction(a)

        m = mb.addMenu("&Results")
        act(m, "calculate", "Calculate", self.calculate, "F5", "calculate")
        act(m, "prepare", "Go to the report", self.prepare_report, "F6", "report")
        act(m, "framemat", "Frame materials (Uf)…", self.frame_materials, None, "settings")
        act(m, "viewer", "Result viewer…", self.show_result_viewer, None, "zoomfit")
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
        act(m, "guide", "Getting started guide", self.show_guide, "F1", "document")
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
        self.bc_dock.hide()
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
        self.standard_label = QLabel()
        self.standard_label.setToolTip("Calculation standard (Tools > Calculation standard)")
        for w in (self.standard_label, self.status_xy, self.progress, self.zoom_label, self.zoom_slider):
            self.statusBar().addPermanentWidget(w)

    def _reset_layout(self):
        for d, area in ((self.lib_dock, Qt.LeftDockWidgetArea), (self.props_dock, Qt.LeftDockWidgetArea),
                        (self.toolbox_dock, Qt.RightDockWidgetArea)):
            d.setFloating(False)
            d.show()
            self.addDockWidget(area, d)
        self.bc_dock.hide()

    # ------------------------------------------------------------ sheets
    def _fill_sheet_tabs(self, current=None):
        current = current or self.sheet()
        tb = self.sheet_tabs
        tb.blockSignals(True)
        while tb.count():
            tb.removeTab(0)
        for name in [*FIXED_SHEETS, *(p.get("name", "") for p in self.project.reports), ADD_TAB]:
            tb.addTab(name)
        tb.setTabToolTip(tb.count() - 1, "Add a report page")
        tb.blockSignals(False)
        names = [tb.tabText(i) for i in range(tb.count())]
        tb.setCurrentIndex(-1)
        tb.blockSignals(True)
        tb.setCurrentIndex(names.index(current) if current in names[:-1] else 1)
        tb.blockSignals(False)
        self._on_sheet_changed(tb.currentIndex())

    def set_sheet(self, name):
        names = [self.sheet_tabs.tabText(i) for i in range(self.sheet_tabs.count())]
        if name == "Report":
            name = names[3] if len(names) > 4 else "Master-Report"
        if name in names:
            self.sheet_tabs.setCurrentIndex(names.index(name))

    def sheet(self):
        i = self.sheet_tabs.currentIndex() if hasattr(self, "sheet_tabs") else -1
        return self.sheet_tabs.tabText(i) if i >= 0 else "Model"

    def is_report_sheet(self, name=None):
        name = name or self.sheet()
        return name not in ("Import", "Model", ADD_TAB)

    def _on_sheet_changed(self, i):
        if i < 0 or not hasattr(self, "project"):
            return
        name = self.sheet_tabs.tabText(i)
        if name == ADD_TAB:
            self.add_report()
            return
        self._last_sheet = name
        if name == "Import":
            self.stack.setCurrentIndex(0)
        elif name == "Model":
            self.stack.setCurrentIndex(1)
        else:
            self.stack.setCurrentIndex(2)
            self.report_canvas.show_page(None if name == "Master-Report" else i - len(FIXED_SHEETS))
        kind = "Report" if self.is_report_sheet(name) else name
        if hasattr(self, "toolbox"):
            self.toolbox.set_sheet(kind)
        self._update_import_bar()
        if self.is_report_sheet(name):
            self.props.show_for(self.project, [])
        self._update_zoom_label()

    def _update_import_bar(self):
        show = (bool(self.project.import_lines) and not self.project.regions and not self._import_bar_closed
                and self.sheet() in ("Import", "Model"))
        self.import_bar.setVisible(show)

    def _active_canvas(self):
        name = self.sheet()
        if name == "Import":
            return self.import_canvas
        if name == "Model":
            return self.canvas
        return self.report_canvas

    def zoom_fit(self):
        c = self._active_canvas()
        c.fit_page() if c is self.report_canvas else c.zoom_fit()

    def _update_zoom_label(self):
        if not hasattr(self, "zoom_label"):
            return
        pct = self._active_canvas().zoom_percent()
        self.zoom_label.setText(f"{pct:.0f}%")
        self.zoom_slider.blockSignals(True)
        self.zoom_slider.setValue(int(np.clip((np.log10(max(pct, 1e-3)) + 1) / 5 * 1000, 0, 1000)))
        self.zoom_slider.blockSignals(False)

    def _zoom_slider_moved(self, v):
        c = self._active_canvas()
        if c is self.report_canvas:
            cur = max(c.zoom_percent(), 1e-6)
            c.zoom_by(10 ** (v / 1000 * 5 - 1) / cur)
        else:
            c.set_zoom_percent(10 ** (v / 1000 * 5 - 1))

    # ------------------------------------------------------------ reports
    def _report_context(self):
        self.report_canvas.set_context(self.project, self.res, self._calc_project)

    def add_report(self):
        from ..reports import new_report_name
        name = new_report_name(self.project)
        self.project.reports.append({"name": name, "items": []})
        self._on_report_edit("Report page")
        self._fill_sheet_tabs(name)

    def delete_report(self):
        name = self.sheet()
        if not self.is_report_sheet(name) or name == "Master-Report":
            return
        if QMessageBox.question(self, "Blixo", f"Delete the page '{name}'?") != QMessageBox.Yes:
            return
        self.project.reports = [p for p in self.project.reports if p.get("name") != name]
        self._on_report_edit("Report page")
        self._fill_sheet_tabs("Master-Report")

    def _rename_report(self, i):
        name = self.sheet_tabs.tabText(i)
        if not self.is_report_sheet(name) or name == "Master-Report":
            return
        new, ok = QInputDialog.getText(self, "Rename page", "Page name:", text=name)
        new = new.strip()
        if ok and new and new not in [p.get("name") for p in self.project.reports] and new not in FIXED_SHEETS \
                and new != ADD_TAB:
            for p in self.project.reports:
                if p.get("name") == name:
                    p["name"] = new
            self._on_report_edit("Report page")
            self._fill_sheet_tabs(new)

    def set_report_tool(self, tool):
        if not self.is_report_sheet():
            self.set_sheet("Report")
        if tool == "select":
            self.report_canvas.set_tool("select")
        else:
            self.report_canvas.set_tool(tool)
        self.toolbox.set_current_tool(f"rtool_{tool}")

    def _insert_report_object(self, tool, x, y):
        d = default_object(tool, x, y)
        if tool == "uvalue":
            if not self.project.regions:
                QMessageBox.information(self, "Blixo", "Build the model first.")
                return
            dlg = UValueDialog(self.project, self._uvalue_preview(), parent=self)
            if dlg.exec() != QDialog.Accepted:
                return
            spec = dlg.spec()
            # the latest U-value also drives the frame dimensions and the results table; the U-value
            # objects already on the pages keep their own settings
            from ..reportpages import freeze_uvalue_items
            freeze_uvalue_items(self.project)
            self.project.frame = dict(spec)
            self._report_context()
            choice = dlg.choice()
            d = default_object("frame_formula" if choice == "formula" else "value", x, y)
            d["calc"] = spec
            if choice != "formula":
                d["kind"] = "u_panel" if spec.get("type") == "up" else "u_frame"
                d["bold"] = dlg.bold.isChecked()
        elif tool == "value":
            dlg = InsertValueDialog(self)
            if dlg.exec() != QDialog.Accepted:
                return
            d["kind"] = dlg.kind.currentData()
            d["bold"] = dlg.bold.isChecked()
        elif tool == "text":
            text, ok = QInputDialog.getText(self, "Text", "Text ({project}, {date}, {page}, {pages} are filled in):")
            if not ok or not text:
                return
            d["text"] = text
        elif tool == "image":
            path, _ = QFileDialog.getOpenFileName(self, "Image", self.settings.value("imgdir", ""),
                                                  "Images (*.png *.jpg *.jpeg *.bmp)")
            if not path:
                return
            self.settings.setValue("imgdir", str(Path(path).parent))
            d["data"] = encode_image_file(path)
            from PySide6.QtGui import QImage
            img = QImage(path)
            if not img.isNull() and img.width():
                d["h"] = round(d["w"] * img.height() / img.width(), 2)
        self.report_canvas.add_item(d)

    def _choose_report_image(self):
        sel = self.report_canvas.selected_items()
        if len(sel) != 1:
            return
        path, _ = QFileDialog.getOpenFileName(self, "Image", self.settings.value("imgdir", ""),
                                              "Images (*.png *.jpg *.jpeg *.bmp)")
        if path:
            self.settings.setValue("imgdir", str(Path(path).parent))
            sel[0]["data"] = encode_image_file(path)
            self._on_report_edit("Image")

    def _on_report_edit(self, what):
        # report layout edits do not invalidate the results
        res, calc = self.res, self._calc_project
        self.undo_stack.append(self._state)
        self.redo_stack.clear()
        self._state = self._snapshot()
        self.dirty = True
        self._set_title()
        self.res, self._calc_project = res, calc
        if what == "Report page":
            return
        # update in place: rebuilding would delete the object that is sending this edit
        QTimer.singleShot(0, self.report_canvas.refresh_items)

    def _on_report_selection(self, d):
        if d is None:
            self.props.show_for(self.project, [])
        else:
            self.props.show_report_item(d, self._on_report_edit, self._choose_report_image,
                                        on_uvalue=self.edit_uvalue_object)

    def _uvalue_preview(self):
        """A function giving the U-value for dialog settings, or None before the model is calculated."""
        if self.res is None or self._calc_project is None:
            return None
        from ..frame import frame_u_value
        res, calc = self.res, self._calc_project

        def preview(spec):
            try:
                return frame_u_value(calc, res, spec)
            except Exception:  # noqa: BLE001
                return None
        return preview

    def edit_uvalue_object(self, d):
        """Change the calculation of a U-value object on a report (Properties > Edit U-value…)."""
        dlg = UValueDialog(self.project, self._uvalue_preview(), spec=d.get("calc"), parent=self)
        dlg.display.setCurrentIndex(0 if d.get("type") == "frame_formula" else 1)
        dlg.display.setEnabled(False)
        dlg.bold.setChecked(bool(d.get("bold")))
        if dlg.exec() != QDialog.Accepted:
            return
        from ..reportpages import freeze_uvalue_items
        freeze_uvalue_items(self.project)
        d["calc"] = dlg.spec()
        if d.get("type") == "value":
            d["kind"] = "u_panel" if d["calc"].get("type") == "up" else "u_frame"
            d["bold"] = dlg.bold.isChecked()
        self.project.frame = dict(d["calc"])
        self._report_context()
        self._on_report_edit("U-value")
        self._on_report_selection(d)  # the Properties show the new type

    def frame_materials(self):
        if not self.project.regions:
            QMessageBox.information(self, "Blixo", "Build the model first.")
            return
        dlg = UValueDialog(self.project, self._uvalue_preview(), parent=self, show_display=False)
        if dlg.exec() == QDialog.Accepted:
            self.project.frame = dlg.spec()
            self._on_report_edit("Report object")
            self._report_context()

    def show_result_viewer(self):
        if not self._need_results():
            return
        if self._results_window is None:
            self._results_window = QDialog(self)
            self._results_window.setWindowTitle("Result viewer")
            lay = QVBoxLayout(self._results_window)
            lay.setContentsMargins(0, 0, 0, 0)
            lay.addWidget(self.results)
            self._results_window.resize(1100, 720)
        self._results_window.show()
        self._results_window.raise_()

    def print_document(self):
        if not self.project.reports and not self.project.master:
            return
        on_report = self.is_report_sheet() and self.sheet() != "Master-Report"
        dlg = PrintDialog(self, has_report=on_report)
        if dlg.exec() != QDialog.Accepted:
            return
        what = dlg.what()
        if what == "master":
            pages = [(None, 1)]
        elif what == "active":
            k = self.sheet_tabs.currentIndex() - len(FIXED_SHEETS)
            pages = [(self.project.reports[k], k + 1)]
        else:
            pages = [(p, k + 1) for k, p in enumerate(self.project.reports)]
        if dlg.to_pdf():
            name = (Path(self.path).stem if self.path else self.project.name) or "report"
            path, _ = QFileDialog.getSaveFileName(self, "Save print output as",
                                                  str(Path(self.settings.value("pdfdir", "")) / f"{name}.pdf"),
                                                  "PDF document (*.pdf)")
            if not path:
                return
            if not path.lower().endswith(".pdf"):
                path += ".pdf"
            self.settings.setValue("pdfdir", str(Path(path).parent))
            self.write_pdf(path, pages)
            self.statusBar().showMessage(f"Saved {path}", 8000)
        else:
            from PySide6.QtPrintSupport import QPrintDialog, QPrinter
            printer = QPrinter(QPrinter.HighResolution)
            self._a4(printer)
            if QPrintDialog(printer, self).exec() == QDialog.Accepted:
                from .report_sheet import print_pages
                print_pages(printer, pages, self.project, self.project.master, self.res, self._calc_project)

    @staticmethod
    def _a4(device):
        from PySide6.QtCore import QMarginsF
        from PySide6.QtGui import QPageLayout, QPageSize
        device.setPageLayout(QPageLayout(QPageSize(QPageSize.A4), QPageLayout.Portrait, QMarginsF(0, 0, 0, 0)))

    def write_pdf(self, path, pages=None):
        from PySide6.QtGui import QPdfWriter

        from .report_sheet import print_pages
        if pages is None:
            pages = [(p, k + 1) for k, p in enumerate(self.project.reports)]
        w = QPdfWriter(str(path))
        w.setResolution(300)
        w.setTitle(self.project.name or "Blixo report")
        w.setCreator(f"Blixo {__version__}")
        self._a4(w)
        print_pages(w, pages, self.project, self.project.master, self.res, self._calc_project)

    def close_document(self):
        if not self._confirm_discard():
            return
        self.set_project(new_project())
        self.set_sheet("Model")

    # ----------------------------------------------------------- project
    def set_project(self, project, path=None):
        from ..reports import ensure_pages
        ensure_pages(project)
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
        self._calc_project = None
        self._import_bar_closed = False
        if self.canvas.current_material not in project.materials:
            self.canvas.current_material = UNDEFINED if UNDEFINED in project.materials else next(iter(project.materials), None)
        self.canvas.default_bc()
        self._refresh_panels()
        self.set_tool("select")
        self.canvas.zoom_fit()
        self.import_canvas.zoom_fit()
        self._state = self._snapshot()
        self._set_title()
        self._fill_sheet_tabs(self.sheet() if self.sheet() in FIXED_SHEETS else "Model")
        self._report_context()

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
            f"<b>DXF Import</b>  Press <b>DXF Conversion</b> to turn the lines into domains "
            f"({n} lines on {layers} layers from {self.project.import_source or 'the drawing'})."
            if n else "No drawing imported. Use File > Import DXF.")
        if hasattr(self, "sheet_tabs"):
            self._update_import_bar()

    def _snapshot(self):
        return json.dumps(self.project.to_dict())

    def _on_edit(self, what):
        if self.project.bc_points:
            # Flixo: the conditions follow the points when the geometry changes
            from ..bcpoints import apply_points
            apply_points(self.project)
        state = self._snapshot()
        if state == self._state:  # nothing changed: no empty undo step (Undo would seem to do nothing)
            self._refresh_panels()
            return
        self.undo_stack.append(self._state)
        self.redo_stack.clear()
        self._state = state
        self.dirty = True
        self.res = None
        self._set_title()
        self._refresh_panels()
        self._report_context()

    @staticmethod
    def _model_part(d):
        return {k: d.get(k) for k in ("regions", "assignments", "materials", "boundary_conditions", "mesh",
                                      "delta_t", "psi_references", "standard", "bc_points")}

    def _restore(self, state):
        sel = self.canvas.selected
        same_model = self._model_part(self.project.to_dict()) == self._model_part(json.loads(state))
        res, calc = self.res, self._calc_project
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
        names = [p.get("name") for p in self.project.reports]
        cur = self.sheet()
        self.res, self._calc_project = (res, calc) if same_model else (None, None)
        self._fill_sheet_tabs(cur if cur in FIXED_SHEETS or cur in names else "Master-Report")
        self._report_context()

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

    def set_standard(self, key):
        """Calculate according to DIN EN ISO 10077-2 or NFRC 100. NFRC adds its boundary conditions."""
        from ..standards import NFRC100, apply_standard, label
        if self.project.standard == key:
            self._set_title()
            return
        apply_standard(self.project, key)
        from ..reportpages import adapt_reports
        adapt_reports(self.project, key)  # the U-value page becomes the page of the new standard
        for c in (self.canvas, self.import_canvas):
            c.default_bc(force=True)
        self.commit("Calculation standard")
        self._report_context()
        if self.sheet() not in FIXED_SHEETS:
            QTimer.singleShot(0, self.report_canvas.refresh_items)
        msg = f"Calculation standard: {label(key)}."
        if key == NFRC100:
            msg += (" The NFRC 100 boundary conditions are in the Boundary tab (21 °C inside, −18 °C outside); the "
                    "interior frame condition sets natural convection on the glazing by itself.")
        self.statusBar().showMessage(msg, 10000)

    def _set_title(self):
        std = getattr(self, "actions", {}).get(f"standard_{self.project.standard}")
        if std is not None and not std.isChecked():
            std.setChecked(True)
        if hasattr(self, "standard_label"):
            from ..standards import label
            self.standard_label.setText(label(self.project.standard))
        name = Path(self.path).stem if self.path else (self.project.name or "Untitled")
        self.doc_tabs.setTabText(0, name + (" *" if self.dirty else ""))
        self.setWindowTitle(f"Blixo {__version__} — {name}{' *' if self.dirty else ''}")

    def _is_blank(self):
        """A new project with nothing drawn or imported: settings alone (such as the standard) are not work."""
        p = self.project
        return self.path is None and not p.regions and not p.import_lines and not p.assignments

    def _confirm_discard(self):
        if not self.dirty or self._is_blank():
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

    def window_report(self, path=None):
        """Open the whole-window report editor (EN ISO 10077-1 Uw or NFRC 100 Ut)."""
        from .window_report import WindowReportWindow
        std = "nfrc100" if self.project.standard == "nfrc100" else "iso10077"
        w = WindowReportWindow(None, path=path, standard=std)
        w.openInBlixo.connect(lambda f: (self.raise_(), self.activateWindow(), self.file_open(f)))
        self._report_windows = [x for x in getattr(self, "_report_windows", []) if x.isVisible()] + [w]
        w.show()
        return w

    def file_open(self, path=None):
        if path and str(path).lower().endswith(".bwr"):
            return self.window_report(path)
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
        flixo = str(path).lower().endswith(".flx")
        try:
            if flixo:
                from ..flx_import import read_flx
                from ..reports import copy_layout, ensure_pages
                from ..templates import load_template
                p = read_flx(path)
                try:  # report pages and letterhead from the chosen template
                    copy_layout(load_template(template or self.settings.value("template", DEFAULT_TEMPLATE)), p)
                except Exception:  # noqa: BLE001
                    pass
                ensure_pages(p)
            else:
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
        # a Flixo file is saved as a new Blixo project, never over the .flx
        self.set_project(p, None if flixo else path)
        if flixo:
            self.dirty = True
            self.statusBar().showMessage(f"Opened the Flixo model {Path(path).name}: {len(p.regions)} domains, "
                                         f"{len(p.assignments)} boundary pieces. Results are calculated again "
                                         f"in Blixo.", 10000)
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
        self.set_tool("select")
        self.import_canvas.zoom_fit()
        self.canvas.zoom_fit()
        self.statusBar().showMessage("Press DXF Conversion to turn the drawing into domains.", 15000)

    # ---------------------------------------------------------------- glass
    def glass_library(self):
        from .glass_library import GlassLibraryDialog
        GlassLibraryDialog(self, standard=self.project.standard).exec()

    def insert_glass_unit(self):
        from ..glazing import UnitError
        from .glass_library import InsertGlassDialog, glass_unit_regions
        dlg = InsertGlassDialog(self, self.project.standard, len(self.canvas.selected))
        if dlg.exec() != QDialog.Accepted:
            return
        prm = dlg.params()
        if prm["unit"] is None:
            return
        if prm.get("replace"):
            self._replace_with_glass(prm)
            return
        try:
            mats, regions = glass_unit_regions(prm, self.project.standard)
        except UnitError as e:
            QMessageBox.warning(self, "Insert glass unit", str(e))
            return
        self._pending_glass = (mats, regions, prm["unit"]["name"])
        if prm["click"]:
            self.set_sheet("Model")
            self.canvas.start_placing([(mats[m]["color"], pts) for m, pts in regions])
        else:
            self._place_glass(prm["x"], prm["y"])

    def _replace_with_glass(self, prm):
        """Replace each selected domain (a panel standing for the glazing) by the glass unit."""
        from ..glassplace import covered_by, plan_replacement
        from ..glazing import UnitError, performance
        from ..model import Material
        from .glass_library import glass_unit_regions
        sel = sorted(set(self.canvas.selected))
        try:
            plans = [plan_replacement(self.project, i, prm["exterior"]) for i in sel]
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, "Insert glass unit", f"Could not read the selected domains:\n{e}")
            return
        thick = performance(prm["unit"], prm["lib"]).get("thickness") or 0
        off = [f"{p.thickness:.2f} mm" for p in plans if abs(p.thickness - thick) > 0.05]
        if off and QMessageBox.question(
                self, "Insert glass unit",
                f"The glass unit is {thick:g} mm thick, but the selected domain(s) are {', '.join(off)} thick. "
                "The unit is placed on the exterior face, so it will not fill the panel exactly.\n\n"
                "Replace anyway?") != QMessageBox.Yes:
            return
        shapes = []
        try:
            for p in plans:
                q = dict(prm, length=p.length, orientation=p.orientation, exterior=p.exterior, edge=p.edge)
                mats, regions = glass_unit_regions(q, self.project.standard)
                shapes.append((p, mats, regions))
        except UnitError as e:
            QMessageBox.warning(self, "Insert glass unit", str(e))
            return
        gone = set(sel)
        for i in sel:
            gone.update(covered_by(self.project, i, self.project.regions[i].material))
        for i in sorted(gone, reverse=True):
            del self.project.regions[i]
        name = prm["unit"]["name"]
        first = len(self.project.regions)
        for p, mats, regions in shapes:
            for mname, d in mats.items():
                if mname not in self.project.materials:
                    self.project.add_material(Material(mname, d["conductivity"], category=d["category"],
                                                       color=d["color"], emissivity=d["emissivity"],
                                                       source="Glass library"))
            for mname, pts in regions:
                self.project.add_region(mname, [(p.x + px, p.y + py) for px, py in pts], name=name)
        self.canvas.selected = list(range(first, len(self.project.regions)))
        self.canvas.invalidate_faces()
        self.commit("Replace with glass unit")
        guessed = sorted({g for p in plans for g in p.guessed})
        note = f" Taken from the dialog: {', '.join(guessed)}." if guessed else ""
        self.statusBar().showMessage(
            f"Replaced {len(gone)} domain(s) with the glass unit {name} "
            f"({', '.join(f'{p.length:.1f} mm' for p in plans)}).{note}", 12000)

    def _place_glass(self, x, y):
        if not self._pending_glass:
            return
        from ..model import Material
        mats, regions, name = self._pending_glass
        self._pending_glass = None
        from ..glazing import snap_anchor
        x, y = snap_anchor((p for r in self.project.regions for p in r.points), x, y)
        for mname, d in mats.items():
            if mname not in self.project.materials:
                self.project.add_material(Material(mname, d["conductivity"], category=d["category"],
                                                   color=d["color"], emissivity=d["emissivity"],
                                                   source="Glass library"))
        first = len(self.project.regions)
        for mname, pts in regions:
            self.project.add_region(mname, [(x + px, y + py) for px, py in pts], name=name)
        self.canvas.selected = list(range(first, len(self.project.regions)))
        self.canvas.invalidate_faces()
        self.commit("Insert glass unit")
        self.statusBar().showMessage(f"Inserted the glass unit {name} ({len(regions)} domains) at "
                                     f"x {x:.3f}, y {y:.3f} (snapped to the drawing). Assign the "
                                     "boundary conditions to its exposed faces.", 10000)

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
        """DXF Conversion: every closed area of the visible layers becomes a domain.

        Areas take the material of their layer from the template's layer table (chambers
        inside a profile excepted), else the default material (Unventilated air cavity). Areas already filled on the
        Import sheet are kept. Then the Model sheet opens with Assign Properties."""
        if not self.project.import_lines:
            QMessageBox.information(self, "Blixo", "Import a DXF drawing first (File > Import DXF).")
            return
        from ..dxf_import import faces_to_regions, find_faces, unassigned_faces
        from ..library import AIR_CAVITY
        visible = {ln["layer"] for ln in self.project.import_lines} - self.canvas.hidden_layers
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            faces = find_faces(self.project.import_lines, layers=visible)
            if self.project.regions:
                faces = unassigned_faces(self.project, faces)
            default = AIR_CAVITY if AIR_CAVITY in self.project.materials else self.canvas.current_material
            if default not in self.project.materials:
                self.project.materials[AIR_CAVITY] = default_materials()[AIR_CAVITY]
                default = AIR_CAVITY
            # mapped layers take their material; chambers inside a profile stay air cavities
            faces_to_regions(self.project, faces, default, default, use_layers=True)
            n = len(self.project.regions)
        finally:
            QApplication.restoreOverrideCursor()
        if n == 0:
            QMessageBox.warning(self, "Blixo", "No closed areas were found. Outlines with gaps cannot be "
                                "converted; close them or draw the domains with the polygon tool.")
            return
        self.canvas.selected = []
        self.canvas.show_import = False
        self.style_tab.drawing.blockSignals(True)
        self.style_tab.drawing.setChecked(False)
        self.style_tab.drawing.blockSignals(False)
        self.commit("DXF Conversion")
        self.set_sheet("Model")
        self.canvas.zoom_fit()
        if self.canvas.current_material in (None, UNDEFINED, AIR_CAVITY):
            nxt = next((n_ for n_, m in self.project.materials.items() if m.category != "Default"), None)
            if nxt:
                self._on_material_pick(nxt)
        self.set_tool("paint")
        self.statusBar().showMessage(
            f"{n} domains. Assign Properties: pick a material in the Materials list and click the domains. "
            "Then set the boundary conditions and calculate (F5).", 20000)

    def _show_layer_table(self):
        self.lib_dock.show()
        self.lib_tabs.setCurrentWidget(self.layers_tab)

    def _layers_visibility(self):
        hidden = self.layers_tab.hidden()
        for c in (self.canvas, self.import_canvas):
            c.hidden_layers = hidden
            c.refresh()
        self.canvas.invalidate_faces()

    # ------------------------------------------------------------- tools
    def _on_canvas_tool(self, tool):
        for k, a in self.actions.items():
            if k.startswith("tool_"):
                a.setChecked(k == f"tool_{tool}")
        if hasattr(self, "toolbox"):
            self.toolbox.set_current_tool(tool)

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
            self.lib_dock.show()
            self.lib_tabs.setCurrentWidget(self.bc_tab_left)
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
        if self.sender() is self.canvas:
            self.materials_tab.fill(self.project, name)
        if not self.canvas.selected:
            self.props.show_material(self.project, name)
        self.statusBar().showMessage(f"Current material: {name}", 4000)

    def _on_bc_pick(self, name):
        self.canvas.current_bc = name
        self.bc_tab_left.select(name)
        self.props.show_bc(self.project, name)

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
            for pt in self.project.bc_points:
                if pt["bc"] == name:
                    pt["bc"] = b.name
            self.canvas.current_bc = b.name
            self.commit("Edit boundary condition")

    def _delete_bc(self):
        name = self.canvas.current_bc
        if name not in self.project.boundary_conditions:
            return
        if any(a.bc == name for a in self.project.assignments) or any(pt["bc"] == name for pt in self.project.bc_points):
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
        if self.calc_dialog is None:
            self.calc_dialog = CalculationDialog(self)
            self.calc_dialog.stopRequested.connect(self._stop_calculation)
        self.calc_dialog.start()
        self.calc_dialog.show()
        self.calc_dialog.raise_()
        self.progress.setValue(0)
        self.progress.show()
        self._thread.start()

    def _stop_calculation(self):
        if self._thread is not None:
            self._worker.stop = True

    def _end_thread(self):
        self._thread.quit()
        self._thread.wait()
        self._thread = None
        self.progress.hide()

    def _on_progress(self, msg, frac):
        self.progress.setValue(int(frac * 100))
        self.statusBar().showMessage(msg)
        if self.calc_dialog is not None:
            self.calc_dialog.progress(msg, frac)

    def _on_done(self, res):
        self._end_thread()
        if self.calc_dialog is not None:
            self.calc_dialog.finish("Successfully terminated")
            QTimer.singleShot(900, self.calc_dialog.close)
        self.set_results(self._calc_project, res)
        if self._goto_report:
            self._goto_report = False
            self.set_sheet("Report")

    def prepare_report(self):
        """Show the first report page, calculating first if needed."""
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
        self._report_context()
        self.statusBar().showMessage(f"Calculated: heat flow {res.heat_in:.3f} W/m, {res.mesh.n_nodes} nodes, "
                                     f"{res.elapsed:.2f} s. The report sheets are up to date.", 15000)

    def _on_failed(self, msg):
        self._end_thread()
        if self.calc_dialog is not None:
            self.calc_dialog.finish("Stopped" if not msg else "Failed", ok=False)
        if msg:
            QMessageBox.critical(self, "Calculation failed", msg)

    def _show_view(self, key):
        if not self._need_results():
            return
        self.results.view.setCurrentIndex(self.results.view.findData(key))
        self.show_result_viewer()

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
        path, _ = QFileDialog.getSaveFileName(self, "Export calculation protocol", "", "PDF (*.pdf)")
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

    def show_guide(self):
        from .help import HelpDialog
        HelpDialog(self).exec()

    def about(self):
        QMessageBox.about(self, "About Blixo",
                          f"<h3>Blixo {__version__}</h3><p>Open-source 2D thermal bridge and heat "
                          "transfer analysis.</p><p>Finite element solver with adaptive meshing, "
                          "U-values, ψ-values and fRsi, validated against EN ISO 10211.</p>"
                          "<p>Released under the MIT License.</p>")


def run(argv=None) -> int:
    from .help import apply_ui_scale, show_at_startup
    if QApplication.instance() is None:
        apply_ui_scale()
    app = QApplication.instance() or QApplication(argv or sys.argv)
    app.setApplicationName("Blixo")
    app.setOrganizationName("Blixo")
    from .theme import apply_theme
    apply_theme(app)
    icon_path = Path(__file__).resolve().parent.parent / "data" / "blixo.png"
    if icon_path.exists():
        app.setWindowIcon(QIcon(str(icon_path)))
    w = MainWindow()
    w.show()
    args = [a for a in (argv or sys.argv)[1:] if a.lower().endswith((".blx", ".bsx", ".dxf", ".flx", ".bwr"))]
    if args:
        if args[0].lower().endswith(".dxf"):
            w.import_dxf(args[0])
        else:
            w.file_open(args[0])
    if show_at_startup():
        QTimer.singleShot(300, w.show_guide)
    return app.exec()


if __name__ == "__main__":
    sys.exit(run())
