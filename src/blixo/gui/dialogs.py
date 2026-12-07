"""Editor dialogs for materials, boundary conditions and settings."""
from __future__ import annotations

from dataclasses import replace

from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QCheckBox, QColorDialog, QComboBox, QDialog, QDialogButtonBox,
                               QDoubleSpinBox, QFormLayout, QLineEdit, QPushButton, QSpinBox,
                               QVBoxLayout)

from ..model import BoundaryCondition, Material, MeshSettings


def _spin(value, lo, hi, decimals=4, step=0.01, suffix=""):
    s = QDoubleSpinBox()
    s.setRange(lo, hi)
    s.setDecimals(decimals)
    s.setSingleStep(step)
    s.setValue(value)
    if suffix:
        s.setSuffix(" " + suffix)
    return s


class ColorButton(QPushButton):
    def __init__(self, color):
        super().__init__()
        self.set_color(color)
        self.clicked.connect(self._pick)

    def set_color(self, color):
        self.color = color
        self.setStyleSheet(f"background:{color}; min-width:60px; border:1px solid #888;")

    def _pick(self):
        c = QColorDialog.getColor(QColor(self.color), self)
        if c.isValid():
            self.set_color(c.name())


class MaterialDialog(QDialog):
    def __init__(self, material: Material = None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Material")
        m = material or Material("New material", 1.0)
        self._orig = m
        f = QFormLayout()
        self.name = QLineEdit(m.name)
        self.category = QLineEdit(m.category)
        self.kind = QComboBox()
        self.kind.addItems(["solid", "cavity"])
        self.kind.setCurrentText(m.kind)
        self.lam = _spin(m.conductivity, 1e-4, 1e4, 4, 0.01, "W/(m·K)")
        self.aniso = QCheckBox("Anisotropic (different value in y)")
        self.aniso.setChecked(m.conductivity_y is not None)
        self.lam_y = _spin(m.ky, 1e-4, 1e4, 4, 0.01, "W/(m·K)")
        self.eps = _spin(m.emissivity, 0.01, 1.0, 2, 0.05)
        self.eps2 = _spin(m.cavity_emissivity_2, 0.01, 1.0, 2, 0.05)
        self.direction = QComboBox()
        self.direction.addItems(["horizontal", "up", "down"])
        self.direction.setCurrentText(m.cavity_direction)
        self.vent = QComboBox()
        self.vent.addItems(["unventilated", "slightly"])
        self.vent.setCurrentText(m.cavity_ventilation if m.cavity_ventilation in ("unventilated", "slightly")
                                 else "unventilated")
        self.color = ColorButton(m.color)
        self.density = _spin(m.density or 0, 0, 30000, 1, 10, "kg/m³")
        self.cp = _spin(m.specific_heat or 0, 0, 10000, 0, 10, "J/(kg·K)")
        f.addRow("Name", self.name)
        f.addRow("Category", self.category)
        f.addRow("Type", self.kind)
        f.addRow("Thermal conductivity λ", self.lam)
        f.addRow("", self.aniso)
        f.addRow("λ in y direction", self.lam_y)
        f.addRow("Emissivity (surface 1)", self.eps)
        f.addRow("Cavity: emissivity surface 2", self.eps2)
        f.addRow("Cavity: heat flow direction", self.direction)
        f.addRow("Cavity: ventilation", self.vent)
        f.addRow("Density", self.density)
        f.addRow("Specific heat", self.cp)
        f.addRow("Colour", self.color)
        self.kind.currentTextChanged.connect(self._update)
        self.aniso.toggled.connect(self._update)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay = QVBoxLayout(self)
        lay.addLayout(f)
        lay.addWidget(bb)
        self._update()

    def _update(self):
        cav = self.kind.currentText() == "cavity"
        self.lam.setEnabled(not cav)
        self.aniso.setEnabled(not cav)
        self.lam_y.setEnabled(not cav and self.aniso.isChecked())
        for w in (self.eps2, self.direction, self.vent):
            w.setEnabled(cav)

    def material(self) -> Material:
        return replace(self._orig, name=self.name.text().strip() or "Material",
                       category=self.category.text().strip() or "General",
                       kind=self.kind.currentText(), conductivity=self.lam.value(),
                       conductivity_y=self.lam_y.value() if self.aniso.isChecked() else None,
                       emissivity=self.eps.value(), cavity_emissivity_2=self.eps2.value(),
                       cavity_direction=self.direction.currentText(),
                       cavity_ventilation=self.vent.currentText(), color=self.color.color,
                       density=self.density.value() or None, specific_heat=self.cp.value() or None)


class BoundaryDialog(QDialog):
    def __init__(self, bc: BoundaryCondition = None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Boundary condition")
        b = bc or BoundaryCondition("New condition")
        self._orig = b
        f = QFormLayout()
        self.name = QLineEdit(b.name)
        self.kind = QComboBox()
        self.kind.addItem("Surface resistance (convective)", "robin")
        self.kind.addItem("Fixed temperature", "temperature")
        self.kind.addItem("Fixed heat flux", "flux")
        self.kind.addItem("Adiabatic", "adiabatic")
        self.kind.setCurrentIndex(max(0, self.kind.findData(b.kind)))
        self.temp = _spin(b.temperature, -273, 2000, 2, 1, "°C")
        self.res = _spin(b.resistance, 0, 100, 4, 0.01, "m²·K/W")
        self.flux = _spin(b.heat_flux, -1e6, 1e6, 2, 1, "W/m²")
        self.desc = QLineEdit(b.description)
        self.color = ColorButton(b.color)
        self.convection = QComboBox()
        self.convection.addItem("Fixed (from R)", "fixed")
        self.convection.addItem("Natural convection, vertical surface (ISO 15099)", "natural")
        self.convection.setCurrentIndex(max(0, self.convection.findData(b.convection)))
        self.height = _spin(b.height, 0.05, 20, 2, 0.1, "m")
        self.radiation = QCheckBox("Add radiation to the surroundings (NFRC 100 / ISO 15099; R is then "
                                   "convection only)")
        self.radiation.setChecked(b.radiation)
        self.bc_type = QComboBox()
        self.bc_type.addItem("Normal", "")
        self.bc_type.addItem("Window Frame (EN ISO 10077-2: reduced R near the frame)", "window_frame")
        self.bc_type.addItem("NFRC interior (frame convection + natural convection on glazing)", "nfrc_interior")
        self.bc_type.setCurrentIndex(max(0, self.bc_type.findData(b.bc_type)))
        self.res_red = _spin(b.resistance_reduced, 0, 100, 4, 0.01, "m²·K/W")
        self.red_dist = _spin(b.reduced_distance, 0, 1000, 1, 1, "mm")
        self.group = QComboBox()
        for g in ("Interior", "Exterior", "Special", "Additional"):
            self.group.addItem(g, g)
        self.group.insertItem(0, "Automatic", "")
        self.group.setCurrentIndex(max(0, self.group.findData(b.group)))
        f.addRow("Name", self.name)
        f.addRow("Type", self.kind)
        f.addRow("Temperature", self.temp)
        f.addRow("Surface resistance R", self.res)
        f.addRow("Convection", self.convection)
        f.addRow("Surface height", self.height)
        f.addRow("", self.radiation)
        f.addRow("Condition type", self.bc_type)
        f.addRow("Reduced resistance R (near the frame)", self.res_red)
        f.addRow("Reduced zone on the glazing", self.red_dist)
        f.addRow("Folder", self.group)
        f.addRow("Heat flux q (into section)", self.flux)
        f.addRow("Description", self.desc)
        f.addRow("Colour", self.color)
        self.kind.currentIndexChanged.connect(self._update)
        self.convection.currentIndexChanged.connect(self._update)
        self.bc_type.currentIndexChanged.connect(self._update)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay = QVBoxLayout(self)
        lay.addLayout(f)
        lay.addWidget(bb)
        self._update()

    def _update(self):
        k = self.kind.currentData()
        self.temp.setEnabled(k in ("robin", "temperature"))
        natural = self.convection.currentData() == "natural"
        self.res.setEnabled(k == "robin" and not natural)
        self.flux.setEnabled(k == "flux")
        self.convection.setEnabled(k == "robin")
        self.height.setEnabled(k == "robin" and natural)
        self.radiation.setEnabled(k == "robin")
        self.bc_type.setEnabled(k == "robin")
        wf = k == "robin" and self.bc_type.currentData() == "window_frame"
        self.res_red.setEnabled(wf)
        self.red_dist.setEnabled(wf)

    def boundary(self) -> BoundaryCondition:
        return replace(self._orig, name=self.name.text().strip() or "Condition", kind=self.kind.currentData(),
                       temperature=self.temp.value(), resistance=self.res.value(),
                       heat_flux=self.flux.value(), description=self.desc.text(), color=self.color.color,
                       radiation=self.radiation.isChecked(), convection=self.convection.currentData(),
                       height=self.height.value(),
                       bc_type=self.bc_type.currentData() if self.kind.currentData() == "robin" else "",
                       resistance_reduced=self.res_red.value(), reduced_distance=self.red_dist.value(),
                       group=self.group.currentData())


class SettingsDialog(QDialog):
    def __init__(self, project, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Calculation settings")
        s = project.mesh
        f = QFormLayout()
        self.name = QLineEdit(project.name)
        self.author = QLineEdit(project.author)
        self.desc = QLineEdit(project.description)
        self.max_size = _spin(s.max_size, 0, 1e5, 2, 1, "mm")
        self.max_size.setSpecialValueText("automatic")
        self.min_angle = _spin(s.min_angle, 10, 33, 1, 1, "°")
        self.adaptive = QCheckBox("Refine the mesh adaptively until the heat flow converges")
        self.adaptive.setChecked(s.adaptive)
        self.iters = QSpinBox()
        self.iters.setRange(1, 50)
        self.iters.setValue(s.max_iterations)
        self.tol = _spin(s.tolerance * 100, 0.001, 10, 3, 0.05, "%")
        self.max_nodes = QSpinBox()
        self.max_nodes.setRange(1000, 2_000_000)
        self.max_nodes.setSingleStep(10000)
        self.max_nodes.setValue(s.max_nodes)
        self.dt = _spin(project.delta_t or 0, 0, 1000, 2, 1, "K")
        self.dt.setSpecialValueText("from boundary conditions")
        from ..standards import STANDARDS
        self.standard = QComboBox()
        for k, v in STANDARDS.items():
            self.standard.addItem(v, k)
        self.standard.setCurrentIndex(max(0, self.standard.findData(project.standard)))
        f.addRow("Project name", self.name)
        f.addRow("Author", self.author)
        f.addRow("Description", self.desc)
        f.addRow("Calculation standard", self.standard)
        f.addRow("Maximum element size", self.max_size)
        f.addRow("Minimum angle", self.min_angle)
        f.addRow("", self.adaptive)
        f.addRow("Maximum refinement passes", self.iters)
        f.addRow("Heat flow convergence", self.tol)
        f.addRow("Maximum nodes", self.max_nodes)
        f.addRow("ΔT for U and ψ", self.dt)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay = QVBoxLayout(self)
        lay.addLayout(f)
        lay.addWidget(bb)

    def apply(self, project):
        project.name = self.name.text()
        project.author = self.author.text()
        project.description = self.desc.text()
        project.mesh = MeshSettings(max_size=self.max_size.value(), min_angle=self.min_angle.value(),
                                    adaptive=self.adaptive.isChecked(), max_iterations=self.iters.value(),
                                    tolerance=self.tol.value() / 100, max_nodes=self.max_nodes.value())
        project.delta_t = self.dt.value() or None
        from ..standards import apply_standard
        apply_standard(project, self.standard.currentData())
