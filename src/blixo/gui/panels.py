"""Dock panels, import/convert dialogs and the report sheet."""
from __future__ import annotations

import io

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDialog, QDialogButtonBox,
                               QDoubleSpinBox, QFileDialog, QFormLayout, QGroupBox, QHBoxLayout,
                               QHeaderView, QLabel, QLineEdit, QListWidget, QListWidgetItem, QPushButton,
                               QRadioButton, QScrollArea, QTableWidget, QTableWidgetItem, QToolButton,
                               QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from ..dxf_import import UNIT_NAMES
from ..library import AIR_CAVITY, UNDEFINED
from ..templates import DEFAULT_TEMPLATE, list_templates
from .icons import icon, swatch


# --------------------------------------------------------------------- import
class ImportDxfDialog(QFileDialog):
    """File dialog for DXF import with template and unit choice."""

    def __init__(self, parent=None, directory="", template=DEFAULT_TEMPLATE):
        super().__init__(parent, "Import DXF drawing", directory, "DXF files (*.dxf);;All files (*)")
        self.setOption(QFileDialog.DontUseNativeDialog, True)
        self.setFileMode(QFileDialog.ExistingFile)
        self.setAcceptMode(QFileDialog.AcceptOpen)
        self.setLabelText(QFileDialog.Accept, "Import")
        self.template = QComboBox()
        self.template.addItems(list(list_templates()))
        if self.template.findText(template) >= 0:
            self.template.setCurrentText(template)
        self.units = QComboBox()
        self.units.addItem("From drawing", None)
        for k, v in UNIT_NAMES.items():
            self.units.addItem(k, v)
        lay = self.layout()
        row = lay.rowCount()
        lay.addWidget(QLabel("Template:"), row, 0)
        lay.addWidget(self.template, row, 1)
        lay.addWidget(QLabel("Units:"), row + 1, 0)
        lay.addWidget(self.units, row + 1, 1)
        self.resize(900, 560)

    def chosen(self):
        files = self.selectedFiles()
        return (files[0] if files else None, self.template.currentText(), self.units.currentData())


class ConvertDialog(QDialog):
    """Options for turning the imported drawing into model regions."""

    def __init__(self, project, layers, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Convert drawing to model")
        lay = QVBoxLayout(self)
        intro = QLabel("Areas you filled with a material on the Import sheet become the model. Closed areas "
                       "you did not fill can be converted too, as solid or cavity.")
        intro.setWordWrap(True)
        lay.addWidget(intro)
        g = QGroupBox("Layers to use")
        gl = QVBoxLayout(g)
        self.layer_list = QListWidget()
        for name in layers:
            it = QListWidgetItem(name)
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Checked)
            self.layer_list.addItem(it)
        gl.addWidget(self.layer_list)
        lay.addWidget(g)
        mats = sorted(project.materials)
        g2 = QGroupBox("Materials")
        f = QFormLayout(g2)
        self.solid = QComboBox()
        self.solid.addItems(mats)
        self.solid.setCurrentText(UNDEFINED if UNDEFINED in mats else mats[0])
        self.nesting = QRadioButton("Areas inside other areas alternate between solid and cavity "
                                    "(profiles with chambers)")
        self.all_solid = QRadioButton("Every area is solid")
        self.nesting.setChecked(True)
        self.cavity = QComboBox()
        self.cavity.addItems(mats)
        self.cavity.setCurrentText(AIR_CAVITY if AIR_CAVITY in mats else mats[0])
        self.use_layers = QCheckBox("Use the template's layer to material table first")
        self.use_layers.setChecked(bool(project.layer_materials))
        assigned = bool(project.regions)
        self.keep = QCheckBox(f"Keep the {len(project.regions)} areas you already assigned a material to")
        self.keep.setChecked(assigned)
        self.keep.setEnabled(assigned)
        self.add_rest = QCheckBox("Convert the other closed areas too")
        self.add_rest.setChecked(not assigned)
        f.addRow(self.keep)
        f.addRow(self.add_rest)
        f.addRow("Solid areas", self.solid)
        f.addRow(self.nesting)
        f.addRow(self.all_solid)
        f.addRow("Cavities", self.cavity)
        f.addRow(self.use_layers)
        self.nesting.toggled.connect(self.cavity.setEnabled)
        lay.addWidget(g2)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText("Convert")
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self.resize(520, 520)

    def layers(self):
        return {self.layer_list.item(i).text() for i in range(self.layer_list.count())
                if self.layer_list.item(i).checkState() == Qt.Checked}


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


class MaterialsTab(QWidget):
    picked = Signal(str)

    def __init__(self, on_new, on_edit, on_delete, on_apply):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(2, 2, 2, 2)
        bar = QHBoxLayout()
        bar.addWidget(_mini_button("new", "New material", on_new))
        bar.addWidget(_mini_button("settings", "Edit material", on_edit))
        bar.addWidget(_mini_button("delete", "Delete material", on_delete))
        bar.addWidget(_mini_button("paint", "Apply to selection", on_apply))
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search")
        self.search.setClearButtonEnabled(True)
        bar.addWidget(self.search, 1)
        lay.addLayout(bar)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Material", "λ"])
        self.tree.header().setStretchLastSection(False)
        self.tree.header().setSectionResizeMode(0, QHeaderView.Stretch)
        self.tree.header().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.tree.currentItemChanged.connect(self._pick)
        self.tree.itemDoubleClicked.connect(lambda *_: on_edit())
        lay.addWidget(self.tree, 1)
        self.search.textChanged.connect(lambda *_: self.fill(self._project, self._current))
        self._project = None
        self._current = None

    def fill(self, project, current):
        self._project, self._current = project, current
        if project is None:
            return
        filt = self.search.text().lower()
        self.tree.blockSignals(True)
        self.tree.clear()
        used = {r.material for r in project.regions}
        cats = {}
        order = lambda m: (m.category != "Default", m.category, m.name)  # noqa: E731
        for m in sorted(project.materials.values(), key=order):
            if filt and filt not in m.name.lower() and filt not in m.category.lower():
                continue
            if m.category not in cats:
                cats[m.category] = QTreeWidgetItem([m.category])
                cats[m.category].setIcon(0, icon("open"))
                self.tree.addTopLevelItem(cats[m.category])
            lam = "cavity" if m.kind == "cavity" else (f"{m.kx:g}" if m.conductivity_y is None else f"{m.kx:g}/{m.ky:g}")
            it = QTreeWidgetItem([m.name, lam])
            it.setIcon(0, swatch(m.color))
            it.setData(0, Qt.UserRole, m.name)
            it.setToolTip(0, m.source or m.name)
            if m.name in used:
                f = it.font(0)
                f.setBold(True)
                it.setFont(0, f)
            cats[m.category].addChild(it)
            if m.name == current:
                self.tree.setCurrentItem(it)
        for name, c in cats.items():
            c.setExpanded(bool(filt) or name == "Default" or
                          any(c.child(i).font(0).bold() for i in range(c.childCount())))
        self.tree.blockSignals(False)

    def _pick(self, item, _prev=None):
        if item is not None and item.data(0, Qt.UserRole):
            self._current = item.data(0, Qt.UserRole)
            self.picked.emit(self._current)


class BoundariesTab(QWidget):
    picked = Signal(str)
    tagChanged = Signal(str)

    def __init__(self, on_assign, on_new, on_edit, on_delete):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(2, 2, 2, 2)
        bar = QHBoxLayout()
        bar.addWidget(_mini_button("boundary", "Assign to edges (boundary tool)", on_assign))
        bar.addWidget(_mini_button("new", "New boundary condition", on_new))
        bar.addWidget(_mini_button("settings", "Edit boundary condition", on_edit))
        bar.addWidget(_mini_button("delete", "Delete boundary condition", on_delete))
        bar.addStretch(1)
        lay.addLayout(bar)
        self.list = QListWidget()
        self.list.currentItemChanged.connect(self._pick)
        self.list.itemDoubleClicked.connect(lambda *_: on_edit())
        lay.addWidget(self.list, 1)
        row = QHBoxLayout()
        row.addWidget(QLabel("U-value tag"))
        self.tag = QComboBox()
        self.tag.setEditable(True)
        self.tag.addItems(["", "Interior", "Exterior", "Frame", "Edge"])
        self.tag.currentTextChanged.connect(lambda t: self.tagChanged.emit(t.strip()))
        row.addWidget(self.tag, 1)
        lay.addLayout(row)

    def fill(self, project, current):
        self.list.blockSignals(True)
        self.list.clear()
        used = {a.bc for a in project.assignments}
        for bc in project.boundary_conditions.values():
            label = bc.name + (f"   [{bc.temperature:g} °C]" if bc.kind in ("robin", "temperature") else "")
            it = QListWidgetItem(swatch(bc.color), label)
            it.setData(Qt.UserRole, bc.name)
            it.setToolTip(bc.description or bc.name)
            if bc.name in used:
                f = it.font()
                f.setBold(True)
                it.setFont(f)
            self.list.addItem(it)
            if bc.name == current:
                self.list.setCurrentItem(it)
        self.list.blockSignals(False)

    def _pick(self, item, _prev=None):
        if item is not None:
            self.picked.emit(item.data(Qt.UserRole))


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


# ------------------------------------------------------------------ report
class ReportView(QWidget):
    def __init__(self, on_export):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        bar = QHBoxLayout()
        bar.setContentsMargins(6, 4, 6, 4)
        self.info = QLabel("Calculate the model (F5) to create the report.")
        export = QPushButton(icon("report"), "Export PDF…")
        export.clicked.connect(on_export)
        bar.addWidget(self.info, 1)
        bar.addWidget(export)
        lay.addLayout(bar)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setStyleSheet("QScrollArea { background: #8a8f99; }")
        self.pages = QWidget()
        self.pages.setStyleSheet("background: #8a8f99;")
        self.pages_lay = QVBoxLayout(self.pages)
        self.pages_lay.setAlignment(Qt.AlignHCenter | Qt.AlignTop)
        self.pages_lay.setSpacing(16)
        self.scroll.setWidget(self.pages)
        lay.addWidget(self.scroll, 1)

    def clear(self, text="Calculate the model (F5) to create the report."):
        while self.pages_lay.count():
            w = self.pages_lay.takeAt(0).widget()
            if w:
                w.deleteLater()
        self.info.setText(text)

    def show_report(self, project, res):
        import matplotlib.pyplot as plt

        from ..report import report_figures
        self.clear()
        n = 0
        for fig in report_figures(project, res):
            buf = io.BytesIO()
            fig.savefig(buf, format="png", dpi=80)
            plt.close(fig)
            img = QImage.fromData(buf.getvalue())
            lbl = QLabel()
            lbl.setPixmap(QPixmap.fromImage(img))
            lbl.setStyleSheet("background: white; border: 1px solid #555;")
            self.pages_lay.addWidget(lbl)
            n += 1
        self.info.setText(f"Report preview: {n} pages")
