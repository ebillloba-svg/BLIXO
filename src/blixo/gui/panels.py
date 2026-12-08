"""Dock panels, import/convert dialogs and the report sheet."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDialog, QDialogButtonBox,
                               QDoubleSpinBox, QFileDialog, QFormLayout, QHBoxLayout,
                               QHeaderView, QLabel, QLineEdit, QListWidget, QListWidgetItem, QPushButton,
                               QTableWidget, QTableWidgetItem, QToolButton,
                               QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from ..dxf_import import UNIT_NAMES
from ..templates import DEFAULT_TEMPLATE, list_templates
from .icons import icon, swatch


# --------------------------------------------------------------------- import
class ImportDxfDialog(QFileDialog):
    """Open dialog for drawings (and, with projects=True, Blixo projects) with a
    template list, a Browse button for template files elsewhere, and units."""

    def __init__(self, parent=None, directory="", template=DEFAULT_TEMPLATE, projects=False):
        filt = ("Drawings and projects (*.dxf *.blx *.bsx *.flx *.bwr);;DXF drawings (*.dxf);;Blixo projects (*.blx *.bsx);;"
                "Flixo projects (*.flx);;Window reports (*.bwr);;All files (*)") if projects else "DXF drawings (*.dxf);;All files (*)"
        super().__init__(parent, "Open" if projects else "Import DXF drawing", directory, filt)
        self.setOption(QFileDialog.DontUseNativeDialog, True)
        self.setFileMode(QFileDialog.ExistingFile)
        self.setAcceptMode(QFileDialog.AcceptOpen)
        self.setLabelText(QFileDialog.Accept, "Open" if projects else "Import")
        self.template = QComboBox()
        self.template.setMinimumContentsLength(28)
        self._fill_templates(template)
        browse = QPushButton("Browse…")
        browse.setToolTip("Use a template file (.blx, or a Flixo .flt template) from another folder")
        browse.clicked.connect(self._browse)
        trow = QHBoxLayout()
        trow.setContentsMargins(0, 0, 0, 0)
        trow.addWidget(self.template, 1)
        trow.addWidget(browse)
        twrap = QWidget()
        twrap.setLayout(trow)
        self.units = QComboBox()
        self.units.addItem("From drawing", None)
        for k, v in UNIT_NAMES.items():
            self.units.addItem(k, v)
        lay = self.layout()
        row = lay.rowCount()
        self._tlabel = QLabel("Template:")
        lay.addWidget(self._tlabel, row, 0)
        lay.addWidget(twrap, row, 1)
        lay.addWidget(QLabel("Units:"), row + 1, 0)
        lay.addWidget(self.units, row + 1, 1)
        self.resize(940, 580)

    def _fill_templates(self, current):
        self.template.clear()
        for name, path in list_templates().items():
            self.template.addItem(name, str(path) if path else name)
            if path:
                self.template.setItemData(self.template.count() - 1, str(path), Qt.ToolTipRole)
        if isinstance(current, str) and current.lower().endswith((".blx", ".flt")):
            self._add_file(current)
        elif self.template.findText(str(current)) >= 0:
            self.template.setCurrentText(str(current))

    def _add_file(self, path):
        from pathlib import Path
        i = self.template.findData(str(path))
        if i < 0:
            self.template.addItem(f"{Path(path).stem}  (file)", str(path))
            i = self.template.count() - 1
            self.template.setItemData(i, str(path), Qt.ToolTipRole)
        self.template.setCurrentIndex(i)

    def _browse(self):
        path, _ = QFileDialog.getOpenFileName(self, "Choose template", "",
                                              "Templates (*.blx *.flt);;Blixo template (*.blx);;"
                                              "Flixo template (*.flt);;All files (*)")
        if path:
            self._add_file(path)

    def chosen(self):
        files = self.selectedFiles()
        data = self.template.currentData()
        name = self.template.currentText()
        template = data if data and str(data).lower().endswith((".blx", ".flt")) else name
        return (files[0] if files else None, template, self.units.currentData())


# ---------------------------------------------------------------- library dock
def _mini_button(name, tip, fn):
    b = QToolButton()
    b.setIcon(icon(name))
    b.setToolTip(tip)
    b.setAutoRaise(True)
    b.clicked.connect(fn)
    return b


class LayersTab(QWidget):
    visibilityChanged = Signal()
    mappingChanged = Signal()

    def __init__(self):
        super().__init__()
        self.project = None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(2, 2, 2, 2)
        hint = QLabel("Untick a layer to hide it. Double-click the material column to map a layer to a material.")
        hint.setWordWrap(True)
        lay.addWidget(hint)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Layer", "Material"])
        self.tree.header().setSectionResizeMode(0, QHeaderView.Stretch)
        self.tree.itemChanged.connect(self._changed)
        self.tree.itemDoubleClicked.connect(self._edit_material)
        lay.addWidget(self.tree, 1)

    def set_project(self, project, hidden):
        self.project = project
        self.tree.blockSignals(True)
        self.tree.clear()
        layers = sorted({ln["layer"] for ln in project.import_lines})
        from ..dxf_import import material_for_layer
        for name in layers:
            mat = material_for_layer(project, name) or ""
            it = QTreeWidgetItem([name, mat])
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(0, Qt.Unchecked if name in hidden else Qt.Checked)
            if mat:
                it.setIcon(1, swatch(project.materials[mat].color))
            self.tree.addTopLevelItem(it)
        self.tree.blockSignals(False)

    def hidden(self):
        return {self.tree.topLevelItem(i).text(0) for i in range(self.tree.topLevelItemCount())
                if self.tree.topLevelItem(i).checkState(0) != Qt.Checked}

    def _changed(self, *_):
        self.visibilityChanged.emit()

    def _edit_material(self, item, col):
        if col != 1 or self.project is None:
            return
        from PySide6.QtWidgets import QInputDialog
        mats = ["(none)"] + sorted(self.project.materials)
        cur = item.text(1) or "(none)"
        name, ok = QInputDialog.getItem(self, "Layer material", f"Material for layer '{item.text(0)}':",
                                        mats, mats.index(cur) if cur in mats else 0, False)
        if ok:
            if name == "(none)":
                self.project.layer_materials.pop(item.text(0), None)
            else:
                self.project.layer_materials[item.text(0)] = name
            self.mappingChanged.emit()


def _lambda_text(m):
    if m.kind == "cavity":
        return "cavity"
    return f"{m.kx:g}" if m.conductivity_y is None else f"{m.kx:g}/{m.ky:g}"


def _material_item(m, bold=False):
    it = QTreeWidgetItem([m.name, _lambda_text(m)])
    it.setIcon(0, swatch(m.color))
    it.setData(0, Qt.UserRole, m.name)
    it.setToolTip(0, m.source or m.name)
    if bold:
        f = it.font(0)
        f.setBold(True)
        it.setFont(0, f)
    return it


def _tree(headers):
    t = QTreeWidget()
    t.setHeaderLabels(headers)
    t.header().setStretchLastSection(False)
    t.header().setSectionResizeMode(0, QHeaderView.Stretch)
    t.header().setSectionResizeMode(1, QHeaderView.ResizeToContents)
    t.setIndentation(14)
    return t


def _view_state(tree):
    """Scroll position and the open groups of a tree, to put back after it is filled again."""
    opened = {tree.topLevelItem(i).text(0) for i in range(tree.topLevelItemCount())
              if tree.topLevelItem(i).isExpanded()}
    return tree.verticalScrollBar().value(), opened, tree.topLevelItemCount() > 0


def _restore_view(tree, state, default_open=lambda title: True):
    """Re-open the groups that were open and scroll back, so the rows stay where the user saw them
    (a list that jumps after every click makes the next click pick the wrong row)."""
    scroll, opened, had = state
    for i in range(tree.topLevelItemCount()):
        g = tree.topLevelItem(i)
        g.setExpanded(g.text(0) in opened if had else default_open(g.text(0)))
    tree.verticalScrollBar().setValue(scroll)


def _tree_signature(tree):
    out = []
    for i in range(tree.topLevelItemCount()):
        g = tree.topLevelItem(i)
        out.append((g.text(0), tuple((g.child(k).text(0), g.child(k).text(1), g.child(k).font(0).bold())
                                     for k in range(g.childCount()))))
    return out


def _select_quietly(tree, name):
    """Make the row of `name` current without scrolling the tree."""
    bar = tree.verticalScrollBar().value()
    tree.blockSignals(True)
    for i in range(tree.topLevelItemCount()):
        g = tree.topLevelItem(i)
        for k in range(g.childCount()):
            if g.child(k).data(0, Qt.UserRole) == name:
                tree.setCurrentItem(g.child(k))
    tree.blockSignals(False)
    tree.verticalScrollBar().setValue(bar)


class MaterialsTab(QWidget):
    """Project materials (Default and Additional) above the material database.

    Additional holds the materials this project uses, maps to drawing layers,
    brings from its template, or that the user took from the database. Double-click a database entry to add it.
    """
    picked = Signal(str)
    added = Signal(str)

    def __init__(self, on_new, on_edit, on_delete, on_apply, database=None):
        super().__init__()
        from PySide6.QtWidgets import QSplitter
        from ..library import default_materials
        self._database = database if database is not None else default_materials()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(2, 2, 2, 2)
        bar = QHBoxLayout()
        bar.addWidget(_mini_button("new", "New material", on_new))
        bar.addWidget(_mini_button("settings", "Edit material", on_edit))
        bar.addWidget(_mini_button("delete", "Delete material", on_delete))
        bar.addWidget(_mini_button("paint", "Apply to selection", on_apply))
        bar.addStretch(1)
        lay.addLayout(bar)

        split = QSplitter(Qt.Vertical)
        self.tree = _tree(["Project materials", "λ"])
        self.tree.currentItemChanged.connect(self._pick)
        self.tree.itemDoubleClicked.connect(lambda *_: on_edit())
        split.addWidget(self.tree)

        db = QWidget()
        dl = QVBoxLayout(db)
        dl.setContentsMargins(0, 4, 0, 0)
        head = QLabel("<b>Material database</b>")
        dl.addWidget(head)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search the database")
        self.search.setClearButtonEnabled(True)
        dl.addWidget(self.search)
        self.db_tree = _tree(["Material", "λ"])
        self.db_tree.setToolTip("Double-click a material to add it to the project materials")
        self.db_tree.currentItemChanged.connect(self._pick_db)
        self.db_tree.itemDoubleClicked.connect(self._add_from_db)
        dl.addWidget(self.db_tree, 1)
        split.addWidget(db)
        split.setSizes([260, 300])
        lay.addWidget(split, 1)
        self.search.textChanged.connect(lambda *_: self._fill_db())
        self._project = None
        self._current = None
        self._added = set()
        self._project_id = None

    # names in the "Additional" group
    def additional(self):
        p = self._project
        if p is None:
            return []
        # materials used, mapped to layers, added by the user, or brought in by the
        # template that are not part of the built-in database
        custom = [n for n, m in p.materials.items()
                  if n not in self._database or m.category != self._database[n].category]
        names = [r.material for r in p.regions] + list(p.layer_materials.values()) + custom + sorted(self._added)
        out = []
        for n in names:
            m = p.materials.get(n)
            if m is not None and m.category != "Default" and n not in out:
                out.append(n)
        # alphabetical, so the rows do not move when a material is assigned or used for the first time
        return sorted(out, key=str.lower)

    def fill(self, project, current):
        if project is not None and id(project) != self._project_id:
            self._project_id = id(project)
            self._added = set()
        self._project, self._current = project, current
        if project is None:
            return
        if current and current in project.materials and project.materials[current].category != "Default":
            self._added.add(current)
        used = {r.material for r in project.regions}
        groups = (("Default", [m for m in project.materials.values() if m.category == "Default"]),
                  ("Additional", [project.materials[n] for n in self.additional()]))
        sig = [(title, tuple((m.name, _lambda_text(m), m.name in used) for m in mats)) for title, mats in groups]
        if sig == getattr(self, "_sig", None):  # same rows: only move the selection, keep the view still
            _select_quietly(self.tree, current)
            return
        self._sig = sig
        state = _view_state(self.tree)
        self.tree.blockSignals(True)
        self.tree.clear()
        for title, mats in groups:
            g = QTreeWidgetItem([title])
            g.setIcon(0, icon("open"))
            self.tree.addTopLevelItem(g)
            for m in mats:
                g.addChild(_material_item(m, m.name in used))
        _restore_view(self.tree, state)
        self.tree.blockSignals(False)
        _select_quietly(self.tree, current)
        self._fill_db()

    def _fill_db(self):
        if self._project is None:
            return
        filt = self.search.text().lower()
        mats = dict(self._database)
        for k, m in self._project.materials.items():
            if m.category != "Default":
                mats.setdefault(k, m)
        state = _view_state(self.db_tree)
        refilter = filt != getattr(self, "_last_filter", None)
        self._last_filter = filt
        self.db_tree.blockSignals(True)
        self.db_tree.clear()
        cats = {}
        for m in sorted(mats.values(), key=lambda m: (m.category, m.name)):
            if m.category == "Default":
                continue
            if filt and filt not in m.name.lower() and filt not in m.category.lower():
                continue
            if m.category not in cats:
                cats[m.category] = QTreeWidgetItem([m.category])
                cats[m.category].setIcon(0, icon("open"))
                self.db_tree.addTopLevelItem(cats[m.category])
            cats[m.category].addChild(_material_item(m))
        if refilter or not state[2]:
            for c in cats.values():
                c.setExpanded(bool(filt))
        else:
            _restore_view(self.db_tree, state)
        self.db_tree.blockSignals(False)

    def _db_material(self, name):
        p = self._project
        return p.materials.get(name) or self._database.get(name)

    def _pick(self, item, _prev=None):
        if item is not None and item.data(0, Qt.UserRole):
            self._current = item.data(0, Qt.UserRole)
            self.picked.emit(self._current)

    def _pick_db(self, item, _prev=None):
        # selecting in the database only previews; double-click adds
        if item is not None and item.data(0, Qt.UserRole):
            m = self._db_material(item.data(0, Qt.UserRole))
            if m is not None:
                self.db_tree.setToolTip(f"{m.name}: λ = {_lambda_text(m)} W/(m·K). Double-click to add.")

    def _add_from_db(self, item, _col=0):
        name = item.data(0, Qt.UserRole) if item is not None else None
        if not name or self._project is None:
            return
        import copy
        if name not in self._project.materials:
            self._project.materials[name] = copy.deepcopy(self._database[name])
        self._added.add(name)
        self._current = name
        self.added.emit(name)
        self.picked.emit(name)
        self.fill(self._project, name)


class BoundariesTab(QWidget):
    """Project boundary conditions (Interior, Exterior, Special) above the BC database."""
    picked = Signal(str)
    tagChanged = Signal(str)
    added = Signal(str)

    def __init__(self, on_assign, on_new, on_edit, on_delete):
        super().__init__()
        from PySide6.QtWidgets import QSplitter
        from ..library import default_boundary_conditions
        self._database = default_boundary_conditions()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(2, 2, 2, 2)
        bar = QHBoxLayout()
        bar.addWidget(_mini_button("boundary", "Boundary condition tool", on_assign))
        bar.addWidget(_mini_button("new", "New boundary condition", on_new))
        bar.addWidget(_mini_button("settings", "Edit boundary condition", on_edit))
        bar.addWidget(_mini_button("delete", "Delete boundary condition", on_delete))
        bar.addStretch(1)
        lay.addLayout(bar)
        split = QSplitter(Qt.Vertical)
        self.tree = _tree(["Boundary conditions", "θ"])
        self.tree.currentItemChanged.connect(self._pick)
        self.tree.itemDoubleClicked.connect(lambda it, _c: on_edit() if it.data(0, Qt.UserRole) else None)
        split.addWidget(self.tree)
        db = QWidget()
        dl = QVBoxLayout(db)
        dl.setContentsMargins(0, 4, 0, 0)
        dl.addWidget(QLabel("<b>BC database</b>"))
        self.db_tree = _tree(["Boundary condition", "θ"])
        self.db_tree.setToolTip("Double-click to add it to the project")
        self.db_tree.itemDoubleClicked.connect(self._add_from_db)
        dl.addWidget(self.db_tree, 1)
        split.addWidget(db)
        split.setSizes([300, 200])
        lay.addWidget(split, 1)
        row = QHBoxLayout()
        row.addWidget(QLabel("U-value tag"))
        self.tag = QComboBox()
        self.tag.setEditable(True)
        self.tag.addItems(["", "Interior", "Exterior", "Frame", "Edge"])
        self.tag.currentTextChanged.connect(lambda t: self.tagChanged.emit(t.strip()))
        row.addWidget(self.tag, 1)
        lay.addLayout(row)
        self._project = None

    @staticmethod
    def group_of(bc):
        if getattr(bc, "group", "") in ("Interior", "Exterior", "Special", "Additional"):
            return bc.group
        if bc.kind == "robin":
            return "Interior" if bc.temperature >= 10 else "Exterior"
        return "Special"

    def _item(self, bc, bold=False):
        it = QTreeWidgetItem([bc.name, f"{bc.temperature:g} °C" if bc.kind in ("robin", "temperature") else ""])
        it.setIcon(0, swatch(bc.color))
        it.setData(0, Qt.UserRole, bc.name)
        it.setToolTip(0, bc.description or bc.name)
        if bold:
            f = it.font(0)
            f.setBold(True)
            it.setFont(0, f)
        return it

    def fill(self, project, current):
        self._project = project
        used = {a.bc for a in project.assignments} | {pt["bc"] for pt in getattr(project, "bc_points", [])}
        sig = sorted((n, self.group_of(b), n in used, b.temperature) for n, b in project.boundary_conditions.items())
        if sig == getattr(self, "_sig", None):  # same rows: keep the view still
            _select_quietly(self.tree, current)
            return
        self._sig = sig
        state = _view_state(self.tree)
        db_state = _view_state(self.db_tree)
        self.tree.blockSignals(True)
        self.tree.clear()
        groups = {}
        for title in ("Interior", "Exterior", "Special", "Additional"):
            g = QTreeWidgetItem([title])
            g.setIcon(0, icon("open"))
            self.tree.addTopLevelItem(g)
            groups[title] = g
        for bc in sorted(project.boundary_conditions.values(), key=lambda b: b.name.lower()):
            groups[self.group_of(bc)].addChild(self._item(bc, bc.name in used))
        cur_group = next((t for t, g in groups.items()
                          if any(g.child(k).data(0, Qt.UserRole) == current for k in range(g.childCount()))), None)
        _restore_view(self.tree, state, lambda t: t != "Additional" or t == cur_group)
        self.tree.blockSignals(False)
        _select_quietly(self.tree, current)
        self.db_tree.clear()
        cats = {}
        for bc in self._database.values():
            if bc.name in project.boundary_conditions:
                continue
            title = self.group_of(bc)
            if title not in cats:
                cats[title] = QTreeWidgetItem([title])
                cats[title].setIcon(0, icon("open"))
                self.db_tree.addTopLevelItem(cats[title])
            cats[title].addChild(self._item(bc))
        _restore_view(self.db_tree, db_state, lambda t: False)

    def select(self, name):
        _select_quietly(self.tree, name)

    def _pick(self, item, _prev=None):
        if item is not None and item.data(0, Qt.UserRole):
            self.picked.emit(item.data(0, Qt.UserRole))

    def _add_from_db(self, item, _col=0):
        import copy
        name = item.data(0, Qt.UserRole) if item is not None else None
        if not name or self._project is None:
            return
        self._project.boundary_conditions[name] = copy.deepcopy(self._database[name])
        self.added.emit(name)
        self.picked.emit(name)
        self.fill(self._project, name)


class ComponentsTab(QWidget):
    picked = Signal(object)

    def __init__(self):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(2, 2, 2, 2)
        self.list = QListWidget()
        self.list.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.list.itemSelectionChanged.connect(
            lambda: self.picked.emit(sorted(self.list.row(i) for i in self.list.selectedItems())))
        hint = QLabel("Regions in the model; later ones are drawn on top.")
        hint.setWordWrap(True)
        lay.addWidget(hint)
        lay.addWidget(self.list, 1)

    def fill(self, project, selected):
        self.list.blockSignals(True)
        self.list.clear()
        for i, r in enumerate(project.regions):
            m = project.materials.get(r.material)
            it = QListWidgetItem(swatch(m.color if m else "#ccc"), f"{i + 1}. {r.name or 'Region'} — {r.material}")
            self.list.addItem(it)
            it.setSelected(i in selected)
        self.list.blockSignals(False)


class StyleTab(QWidget):
    changed = Signal()

    def __init__(self):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 6, 6, 6)
        self.grid = QCheckBox("Show grid")
        self.outlines = QCheckBox("Outline regions")
        self.drawing = QCheckBox("Show imported drawing on the model sheet")
        self.snap_grid = QCheckBox("Snap to grid")
        self.snap_obj = QCheckBox("Snap to corners and edges")
        for w in (self.grid, self.outlines, self.drawing, self.snap_grid, self.snap_obj):
            w.setChecked(True)
            w.toggled.connect(lambda *_: self.changed.emit())
            lay.addWidget(w)
        lay.addStretch(1)


# ---------------------------------------------------------------- properties
class PropertiesPanel(QWidget):
    edited = Signal(str)

    def __init__(self):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(2, 2, 2, 2)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Property", "Value"])
        self.tree.setColumnWidth(0, 150)
        self.tree.setAlternatingRowColors(True)
        self.tree.itemChanged.connect(self._item_changed)
        lay.addWidget(self.tree, 1)
        self.project = None
        self.selected = []
        self._busy = False

    def show_for(self, project, selected, psi_button=None):
        self.project, self.selected = project, list(selected)
        self._busy = True
        self.tree.clear()
        head = QTreeWidgetItem(["Selected object", ""])
        f = head.font(0)
        f.setBold(True)
        head.setFont(0, f)
        self.tree.addTopLevelItem(head)
        QTreeWidgetItem(head, ["Number of entries", str(len(selected))])
        if len(selected) == 1 and selected[0] < len(project.regions):
            from shapely.geometry import Polygon
            r = project.regions[selected[0]]
            poly = Polygon(r.as_tuples(), r.holes_as_tuples())
            m = project.materials.get(r.material)
            self._editable(head, "Name", r.name, "name")
            mi = QTreeWidgetItem(head, ["Material", ""])
            combo = QComboBox()
            combo.addItems(sorted(project.materials))
            combo.setCurrentText(r.material)
            combo.activated.connect(lambda *_: self._set_material(combo.currentText()))
            self.tree.setItemWidget(mi, 1, combo)
            if m is not None:
                QTreeWidgetItem(head, ["Conductivity λ", "cavity (equivalent)" if m.kind == "cavity"
                                       else f"{m.kx:g} W/(m·K)"])
            QTreeWidgetItem(head, ["Area", f"{poly.area:.2f} mm²"])
            QTreeWidgetItem(head, ["Perimeter", f"{poly.length:.2f} mm"])
            x0, y0, x1, y1 = poly.bounds
            QTreeWidgetItem(head, ["Width × height", f"{x1 - x0:.2f} × {y1 - y0:.2f} mm"])
            QTreeWidgetItem(head, ["Holes", str(len(r.holes))])
            pts = QTreeWidgetItem(head, ["Corner points", str(len(r.points))])
            if len(r.points) <= 200:
                for k, (x, y) in enumerate(r.points):
                    self._editable(pts, f"Point {k + 1}", f"{x:g}, {y:g}", ("point", k))
            pts.setExpanded(len(r.points) <= 12)
        elif not selected:
            proj = QTreeWidgetItem(["Project", ""])
            proj.setFont(0, f)
            self.tree.addTopLevelItem(proj)
            self._editable(proj, "Name", project.name, "pname")
            self._editable(proj, "Author", project.author, "author")
            QTreeWidgetItem(proj, ["Regions", str(len(project.regions))])
            QTreeWidgetItem(proj, ["Imported lines", str(len(project.import_lines))])
            if project.import_source:
                QTreeWidgetItem(proj, ["Imported from", project.import_source])
            QTreeWidgetItem(proj, ["ψ references", str(len(project.psi_references))])
            proj.setExpanded(True)
        head.setExpanded(True)
        self._busy = False

    def _head(self, title):
        self._busy = True
        self.tree.clear()
        head = QTreeWidgetItem([title, ""])
        f = head.font(0)
        f.setBold(True)
        head.setFont(0, f)
        self.tree.addTopLevelItem(head)
        head.setExpanded(True)
        return head

    def show_material(self, project, name):
        """Properties of a material picked in the Materials list."""
        m = project.materials.get(name) if project else None
        if m is None:
            return
        self.project, self.selected = project, []
        head = self._head("Materials")
        rows = [("Name", m.name), ("Color", m.color.upper()),
                ("Type", "Air cavity" if m.kind == "cavity" else "Normal")]
        if m.kind == "cavity":
            rows += [("Ventilation", m.cavity_ventilation), ("Heat flow direction", m.cavity_direction),
                     ("Emissivity ε", f"{m.emissivity:g}")]
        else:
            rows += [("Lambda λ [W/(m·K)]", f"{m.kx:g}" + (f" / {m.ky:g}" if m.conductivity_y is not None else "")),
                     ("Emissivity ε [-]", f"{m.emissivity:g}"),
                     ("Density ρ [kg/m³]", "" if m.density is None else f"{m.density:g}"),
                     ("Specific heat c [J/(kg·K)]", "" if m.specific_heat is None else f"{m.specific_heat:g}")]
        rows.append(("Description", m.source or m.category))
        for k, v in rows:
            it = QTreeWidgetItem(head, [k, v])
            if k == "Color":
                it.setIcon(1, swatch(m.color))
        self._busy = False

    def show_bc(self, project, name):
        """Properties of a boundary condition picked in the Boundary list."""
        b = project.boundary_conditions.get(name) if project else None
        if b is None:
            return
        self.project, self.selected = project, []
        head = self._head("Boundary conditions")
        kinds = {"robin": "Climate (surface resistance)", "temperature": "Fixed temperature",
                 "flux": "Heat flux", "adiabatic": "Symmetry / model section (adiabatic)"}
        rows = [("Name", b.name), ("Color", b.color.upper()), ("Type", kinds.get(b.kind, b.kind))]
        if b.kind in ("robin", "temperature"):
            rows.append(("Temperature [°C]", f"{b.temperature:g}"))
        if b.kind == "robin" and b.convection == "natural":
            rows.append(("Convection", f"natural, vertical surface {b.height:g} m (ISO 15099)"))
        elif b.kind == "robin":
            rows.append(("R [m²·K/W]" + (" (convection)" if b.radiation else ""), f"{b.resistance:g}"))
        if b.kind == "robin" and b.radiation:
            rows.append(("Radiation", "to black surroundings at the air temperature"))
        if b.kind == "flux":
            rows.append(("Heat flux density [W/m²]", f"{b.heat_flux:g}"))
        rows.append(("Description", b.description))
        for k, v in rows:
            it = QTreeWidgetItem(head, [k, v])
            if k == "Color":
                it.setIcon(1, swatch(b.color))
        self._busy = False

    def show_report_item(self, d, on_change, on_image=None, on_uvalue=None):
        """Properties of a report object; edits call on_change(description)."""
        from ..reports import LAYER_LABELS, RESULT_LAYERS, VALUE_KINDS
        names = {"result": "Result object", "materials_table": "Materials table", "color_scale": "Temperature scale",
                 "results_table": "Results table", "frame_formula": "U-value", "value": "Value",
                 "text": "Text", "image": "Image", "line": "Line", "rect": "Rectangle", "ellipse": "Ellipse"}
        self.selected = []
        head = self._head("Selected object")
        self._report_item, self._report_change = d, on_change
        QTreeWidgetItem(head, ["Object", names.get(d.get("type"), d.get("type", ""))])
        if d.get("type") == "result":
            g = QTreeWidgetItem(head, ["Results and attributes", ""])
            g.setExpanded(True)
            for k in RESULT_LAYERS:
                it = QTreeWidgetItem(g, [LAYER_LABELS[k], ""])
                it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
                it.setCheckState(1, Qt.Checked if d.get("layers", {}).get(k) else Qt.Unchecked)
                it.setData(1, Qt.UserRole, ("layer", k))
        if d.get("type") == "text":
            self._editable(head, "Text", d.get("text", ""), ("rtext", "text"))
            self._editable(head, "Size [pt]", f"{d.get('size', 9):g}", ("rnum", "size"))
            it = QTreeWidgetItem(head, ["Bold", ""])
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(1, Qt.Checked if d.get("bold") else Qt.Unchecked)
            it.setData(1, Qt.UserRole, ("rbool", "bold"))
        if d.get("type") == "value":
            mi = QTreeWidgetItem(head, ["Value", ""])
            combo = QComboBox()
            for k, v in VALUE_KINDS.items():
                combo.addItem(v, k)
            combo.setCurrentIndex(max(0, combo.findData(d.get("kind"))))

            def set_kind(*_):
                d["kind"] = combo.currentData()
                on_change("Value")
            combo.activated.connect(set_kind)
            self.tree.setItemWidget(mi, 1, combo)
        is_u = d.get("type") == "frame_formula" or (d.get("type") == "value"
                                                    and d.get("kind") in ("u_frame", "u_panel"))
        if is_u and on_uvalue is not None:
            from ..frame import SUBKINDS, U_TYPES
            calc = d.get("calc") or {}
            g = QTreeWidgetItem(head, ["Calculation", ""])
            g.setExpanded(True)
            QTreeWidgetItem(g, ["Type", U_TYPES.get(calc.get("type", "uf"), U_TYPES["uf"])[1]])
            QTreeWidgetItem(g, ["Panel position", SUBKINDS.get(calc.get("subkind", "auto"), "")])
            QTreeWidgetItem(g, ["Frame width", f"{calc['bf']} mm (entered)" if calc.get("bf") else "Max. of projections"])
            QTreeWidgetItem(g, ["Panel", calc.get("panel") or "Automatic"])
            QTreeWidgetItem(g, ["Panel U-value", f"{calc['up']} (entered)" if calc.get("up") else "Calculated"])
            mi = QTreeWidgetItem(g, ["", ""])
            b = QPushButton("Edit U-value…")
            b.clicked.connect(lambda: on_uvalue(d))
            self.tree.setItemWidget(mi, 1, b)
        if d.get("type") in ("line", "rect", "ellipse"):
            self._editable(head, "Color", d.get("color", "#222222"), ("rtext", "color"))
            self._editable(head, "Line width [mm]", f"{d.get('width', 0.3):g}", ("rnum", "width"))
        if d.get("type") == "image" and on_image is not None:
            mi = QTreeWidgetItem(head, ["Picture", ""])
            b = QPushButton("Choose…")
            b.clicked.connect(on_image)
            self.tree.setItemWidget(mi, 1, b)
        dim = QTreeWidgetItem(head, ["Position and size [mm]", ""])
        for key, label in (("x", "x"), ("y", "y"), ("w", "Width"), ("h", "Height")):
            self._editable(dim, label, f"{float(d.get(key, 0)):.2f}", ("rnum", key))
        dim.setExpanded(True)
        self._busy = False

    def _editable(self, parent, label, value, key):
        it = QTreeWidgetItem(parent, [label, value])
        it.setFlags(it.flags() | Qt.ItemIsEditable)
        it.setData(1, Qt.UserRole, key)
        return it

    def _item_changed(self, item, col):
        if self._busy or col != 1:
            return
        key = item.data(1, Qt.UserRole)
        text = item.text(1)
        if isinstance(key, tuple) and key[0] in ("layer", "rtext", "rnum", "rbool"):
            d = getattr(self, "_report_item", None)
            if d is None:
                return
            if key[0] == "layer":
                d.setdefault("layers", {})[key[1]] = item.checkState(1) == Qt.Checked
            elif key[0] == "rbool":
                d[key[1]] = item.checkState(1) == Qt.Checked
            elif key[0] == "rnum":
                try:
                    d[key[1]] = float(text.replace(",", "."))
                except ValueError:
                    return
            else:
                d[key[1]] = text
            self._report_change("Report object")
            return
        p = self.project
        if key == "pname":
            p.name = text
        elif key == "author":
            p.author = text
        elif self.selected:
            r = p.regions[self.selected[0]]
            if key == "name":
                r.name = text
            elif isinstance(key, tuple) and key[0] == "point":
                try:
                    x, y = (float(v) for v in text.replace(";", ",").split(","))
                except ValueError:
                    return
                r.points[key[1]] = [x, y]
        self.edited.emit("Properties")

    def _set_material(self, name):
        for i in self.selected:
            self.project.regions[i].material = name
        self.edited.emit("Material")


# ------------------------------------------------------------------ dialogs
class PsiDialog(QDialog):
    def __init__(self, project, on_calculator, parent=None):
        super().__init__(parent)
        from ..model import PsiReference
        self._ref = PsiReference
        self.setWindowTitle("ψ-value references")
        self.project = project
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel("ψ = L2D − Σ U·l   Enter the flanking elements of the junction."))
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["Element", "U [W/(m²K)]", "Length [mm]"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        lay.addWidget(self.table)
        row = QHBoxLayout()
        for text, fn in (("Add", lambda: self._add("Element", 0.3, 1000)), ("U calculator…", on_calculator),
                         ("Remove", lambda: self.table.removeRow(self.table.currentRow()))):
            b = QPushButton(text)
            b.clicked.connect(fn)
            row.addWidget(b)
        lay.addLayout(row)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        for r in project.psi_references:
            self._add(r.name, r.u_value, r.length)
        self.resize(520, 360)

    def _add(self, name, u, length):
        r = self.table.rowCount()
        self.table.insertRow(r)
        for c, v in enumerate((name, f"{u:.4f}", f"{length:g}")):
            self.table.setItem(r, c, QTableWidgetItem(v))

    def references(self):
        out = []
        for r in range(self.table.rowCount()):
            try:
                out.append(self._ref(self.table.item(r, 0).text(), float(self.table.item(r, 1).text()),
                                     float(self.table.item(r, 2).text())))
            except (ValueError, AttributeError):
                continue
        return out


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
        rem.clicked.connect(lambda: (self.table.removeRow(self.table.currentRow()), self._calc()))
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
                R += float(self.table.item(r, 1).text()) / 1000 / m.conductivity
            self.u = 1 / R
            self.result.setText(f"R = {R:.4f} m²K/W     U = <b>{self.u:.4f}</b> W/(m²K)")
        except (ValueError, AttributeError, KeyError, ZeroDivisionError):
            self.u = None
            self.result.setText("Check the layer data.")

    def _ok(self):
        self._calc()
        if self.u is not None:
            self.accept()


# ---------------------------------------------------------------- toolbox
TOOLBOX = {
    "Import": (
        ("Tools", (("tool_select", "Select, move"), ("tool_erase", "Erase"), ("tool_measure", "Measure distance"),
                   ("zoomfit", "Zoom to fit"))),
        ("Objects", (("convert", "DXF Conversion"),)),
    ),
    "Model": (
        ("Tools", (("tool_select", "Select, move, edit points"), ("rotate", "Rotate 90°"),
                   ("tool_paint", "Assign Properties"), ("tool_erase", "Erase"), ("tool_measure", "Measure distance"),
                   ("tool_fill", "Fill closed area"), ("zoomfit", "Zoom to fit"))),
        ("Objects", (("tool_rect", "Rectangular domain"), ("tool_ellipse", "Elliptical domain"),
                     ("tool_polygon", "Polygon domain"), ("tool_cavity", "Air cavity (EN ISO 10077-2)"),
                     ("tool_boundary", "Boundary condition"))),
    ),
    "Report": (
        ("Tools", (("rtool_select", "Select, move, scale"), ("delete", "Erase"), ("zoomfit", "Zoom to page"))),
        ("Objects", (("rtool_result", "Result object"), ("rtool_uvalue", "U-value…"),
                     ("rtool_heatflow", "Heat flow Φ"), ("rtool_value", "Other value (ψ, L2D, fRsi…)"),
                     ("framemat", "Frame materials…"),
                     ("rtool_materials_table", "Materials table"), ("rtool_color_scale", "Temperature scale"),
                     ("rtool_results_table", "Results table"))),
        ("Drawing", (("rtool_line", "Line"), ("rtool_rect", "Rectangle"), ("rtool_ellipse", "Ellipse"),
                     ("rtool_text", "Text"), ("rtool_image", "Image (logo)…"))),
    ),
}


class ToolboxPanel(QWidget):
    """Right-hand toolbox. Its tools change with the sheet (Import, Model or a report),
    followed by the open documents and Open / Import / New."""

    def __init__(self, actions, open_path):
        super().__init__()
        self._actions = actions
        self._open_path = open_path
        lay = QVBoxLayout(self)
        lay.setContentsMargins(2, 2, 2, 2)
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setIndentation(10)
        self.tree.setRootIsDecorated(True)
        self.tree.itemClicked.connect(self._clicked)
        lay.addWidget(self.tree, 1)
        self.setMinimumWidth(200)
        self._tool_items = {}
        self._recent = []
        self.kind = None
        self.set_sheet("Model")

    def set_sheet(self, kind):
        kind = "Report" if kind not in TOOLBOX else kind
        if kind == self.kind:
            return
        self.kind = kind
        self.tree.clear()
        self._tool_items = {}
        for title, items in TOOLBOX[kind]:
            g = self._group(title)
            for key, text in items:
                a = self._actions.get(key)
                if a is None:
                    continue
                it = QTreeWidgetItem([text])
                it.setIcon(0, a.icon())
                it.setData(0, Qt.UserRole, ("action", key))
                tip = text
                if a.shortcut().toString():
                    tip = f"{text}  ({a.shortcut().toString()})"
                it.setToolTip(0, tip)
                g.addChild(it)
                self._tool_items[key] = it
            g.setExpanded(True)
        self.docs = self._group("Documents")
        self.docs.setExpanded(True)
        self._fill_recent()
        g = self._group("Open / Import / New")
        for key, text in (("open", "Open…"), ("import", "Import DXF…"), ("new", "New")):
            it = QTreeWidgetItem([text])
            it.setIcon(0, self._actions[key].icon())
            it.setData(0, Qt.UserRole, ("action", key))
            g.addChild(it)
        g.setExpanded(True)

    def _group(self, title):
        g = QTreeWidgetItem([title])
        f = g.font(0)
        f.setBold(True)
        g.setFont(0, f)
        g.setFlags(Qt.ItemIsEnabled)
        self.tree.addTopLevelItem(g)
        return g

    def set_recent(self, paths):
        self._recent = list(paths)
        self._fill_recent()

    def _fill_recent(self):
        from pathlib import Path
        paths = self._recent
        self.docs.takeChildren()
        names = [Path(p).name for p in paths[:8]]
        for p in paths[:8]:
            label = Path(p).name
            if names.count(label) > 1:
                label = f"{label} ({Path(p).parent.name})"
            it = QTreeWidgetItem([label])
            it.setIcon(0, icon("document"))
            it.setToolTip(0, p)
            it.setData(0, Qt.UserRole, ("open", p))
            self.docs.addChild(it)
        if not paths:
            it = QTreeWidgetItem(["(no recent documents)"])
            it.setFlags(Qt.NoItemFlags)
            self.docs.addChild(it)

    def set_current_tool(self, tool):
        key = tool if tool.startswith("rtool_") else f"tool_{tool}"
        it = self._tool_items.get(key)
        self.tree.blockSignals(True)
        self.tree.setCurrentItem(it) if it is not None else self.tree.clearSelection()
        self.tree.blockSignals(False)

    def _clicked(self, item, _col=0):
        data = item.data(0, Qt.UserRole)
        if not data:
            return
        kind, value = data
        if kind == "action":
            self._actions[value].trigger()
        else:
            self._open_path(value)


class DocumentsTab(QWidget):
    """Recently used projects and drawings."""

    def __init__(self, open_path, on_open):
        super().__init__()
        self._open_path = open_path
        lay = QVBoxLayout(self)
        lay.setContentsMargins(2, 2, 2, 2)
        bar = QHBoxLayout()
        bar.addWidget(_mini_button("open", "Open…", on_open))
        bar.addStretch(1)
        lay.addLayout(bar)
        self.list = QListWidget()
        self.list.itemDoubleClicked.connect(lambda it: self._open_path(it.data(Qt.UserRole)))
        lay.addWidget(self.list, 1)
        hint = QLabel("Double-click to open.")
        hint.setStyleSheet("color: gray")
        lay.addWidget(hint)

    def set_recent(self, paths):
        from pathlib import Path
        self.list.clear()
        for p in paths:
            it = QListWidgetItem(icon("document"), f"{Path(p).name}\n{Path(p).parent}")
            it.setData(Qt.UserRole, p)
            it.setToolTip(p)
            self.list.addItem(it)
