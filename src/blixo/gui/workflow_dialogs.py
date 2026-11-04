"""Calculation window, Frame Materials dialog and Print dialog."""
from __future__ import annotations

import time

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QGroupBox,
                               QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QProgressBar, QPushButton,
                               QRadioButton, QVBoxLayout)


class CalculationDialog(QDialog):
    """Status, elapsed time, progress and a protocol of the calculation steps."""

    stopRequested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Calculation")
        self.setModal(False)
        lay = QVBoxLayout(self)
        top = QHBoxLayout()
        form = QFormLayout()
        self.status = QLabel("Starting")
        self.elapsed = QLabel("00:00:00")
        form.addRow("Status:", self.status)
        form.addRow("Total time:", self.elapsed)
        top.addLayout(form, 1)
        self.stop = QPushButton("Stop")
        self.stop.clicked.connect(self._stop)
        top.addWidget(self.stop, 0, Qt.AlignTop)
        lay.addLayout(top)
        lay.addWidget(QLabel("Progress:"))
        self.bar = QProgressBar()
        self.bar.setRange(0, 100)
        lay.addWidget(self.bar)
        self.protocol_box = QGroupBox("Protocol")
        pl = QVBoxLayout(self.protocol_box)
        self.protocol = QListWidget()
        self.protocol.setMinimumHeight(140)
        pl.addWidget(self.protocol)
        lay.addWidget(self.protocol_box, 1)
        row = QHBoxLayout()
        row.addStretch(1)
        self.details = QPushButton("Details <<")
        self.details.setCheckable(True)
        self.details.setChecked(True)
        self.details.toggled.connect(self._toggle_details)
        row.addWidget(self.details)
        self.close_btn = QPushButton("Close")
        self.close_btn.clicked.connect(self.close)
        row.addWidget(self.close_btn)
        lay.addLayout(row)
        self._t0 = time.time()
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self.stopped = False
        self.resize(380, 380)

    def start(self):
        self._t0 = time.time()
        self.stopped = False
        self.protocol.clear()
        self.bar.setValue(0)
        self.stop.setEnabled(True)
        self.status.setText("Starting")
        self._timer.start(250)
        self.log("Calculation started")

    def _tick(self):
        s = int(time.time() - self._t0)
        self.elapsed.setText(f"{s // 3600:02d}:{s // 60 % 60:02d}:{s % 60:02d}")

    def _stamp(self):
        s = int(time.time() - self._t0)
        return f"{s // 60:02d}:{s % 60:02d}"

    def log(self, msg):
        self.protocol.addItem(QListWidgetItem(f"{self._stamp()}   {msg}"))
        self.protocol.scrollToBottom()

    def progress(self, msg, frac):
        if msg != self.status.text():
            self.log(msg)
        self.status.setText(msg)
        self.bar.setValue(int(frac * 100))

    def finish(self, msg="Successfully terminated", ok=True):
        self._timer.stop()
        self._tick()
        self.status.setText(msg)
        self.log(msg)
        self.stop.setEnabled(False)
        if ok:
            self.bar.setValue(100)

    def _stop(self):
        self.stopped = True
        self.stop.setEnabled(False)
        self.status.setText("Stopping")
        self.log("Stop requested")
        self.stopRequested.emit()

    def _toggle_details(self, on):
        self.protocol_box.setVisible(on)
        self.details.setText("Details <<" if on else "Details >>")
        self.adjustSize()


class FrameMaterialsDialog(QDialog):
    """Choose the materials that make up the frame, and the panel, for Uf (EN ISO 10077-2)."""

    def __init__(self, project, parent=None):
        super().__init__(parent)
        from ..frame import frame_materials, panel_material
        self.setWindowTitle("Frame materials")
        lay = QVBoxLayout(self)
        form = QFormLayout()
        self.type = QComboBox()
        self.type.addItems(["Automatic"])
        form.addRow("Type:", self.type)
        self.panel = QComboBox()
        used = list(dict.fromkeys(r.material for r in project.regions))
        solids = [n for n in used if project.materials[n].kind == "solid"]
        self.panel.addItems(solids)
        current_frame = frame_materials(project)
        p = panel_material(project, current_frame)
        if p in solids:
            self.panel.setCurrentText(p)
        form.addRow("Panel:", self.panel)
        fr = project.frame or {}
        self.bf = QLineEdit(f"{float(fr['bf']):g}" if fr.get("bf") else "")
        self.bf.setPlaceholderText("measured from the frame materials")
        self.bp = QLineEdit("; ".join(f"{float(b):g}" for b in fr.get("bp", [])) if fr.get("bp") else "")
        self.bp.setPlaceholderText("measured; two panels: 195; 195")
        form.addRow("Frame width bf (mm):", self.bf)
        form.addRow("Panel width bp (mm):", self.bp)
        lay.addLayout(form)
        g = QGroupBox("Frame materials")
        gl = QVBoxLayout(g)
        hint = QLabel("Tick the true frame materials (aluminium, steel, wood, thermal break and similar) that set "
                      "the frame width bf. Leave out glazing gaskets, sealants and the panel.")
        hint.setWordWrap(True)
        gl.addWidget(hint)
        self.list = QListWidget()
        for n in used:
            if project.materials[n].kind != "solid":
                continue
            it = QListWidgetItem(n)
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Checked if n in current_frame else Qt.Unchecked)
            self.list.addItem(it)
        gl.addWidget(self.list)
        lay.addWidget(g, 1)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self.resize(380, 420)

    def frame(self):
        mats = [self.list.item(i).text() for i in range(self.list.count())
                if self.list.item(i).checkState() == Qt.Checked]
        out = {"materials": mats, "panel": self.panel.currentText()}
        try:
            bf = float(self.bf.text().replace(",", ".")) if self.bf.text().strip() else 0.0
        except ValueError:
            bf = 0.0
        bp = []
        for part in self.bp.text().replace(",", ".").split(";"):
            try:
                if part.strip():
                    bp.append(float(part))
            except ValueError:
                pass
        if bf > 0:
            out["bf"] = bf
        if bp:
            out["bp"] = bp
        return out


class PrintDialog(QDialog):
    """What to print (active report, every report or the master page) and where."""

    def __init__(self, parent=None, has_report=True):
        super().__init__(parent)
        self.setWindowTitle("Print")
        lay = QVBoxLayout(self)
        g = QGroupBox("What to print")
        gl = QVBoxLayout(g)
        self.active = QRadioButton("Active report")
        self.entire = QRadioButton("Entire document (all reports)")
        self.master = QRadioButton("Master report")
        (self.active if has_report else self.entire).setChecked(True)
        self.active.setEnabled(has_report)
        for w in (self.active, self.entire, self.master):
            gl.addWidget(w)
        lay.addWidget(g)
        g2 = QGroupBox("Output")
        g2l = QVBoxLayout(g2)
        self.pdf = QRadioButton("Save as PDF file")
        self.printer = QRadioButton("Printer")
        self.pdf.setChecked(True)
        g2l.addWidget(self.pdf)
        g2l.addWidget(self.printer)
        lay.addWidget(g2)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def what(self):
        return "active" if self.active.isChecked() else ("master" if self.master.isChecked() else "all")

    def to_pdf(self):
        return self.pdf.isChecked()


class InsertValueDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        from ..reports import VALUE_KINDS
        self.setWindowTitle("Insert value")
        lay = QFormLayout(self)
        self.kind = QComboBox()
        for k, v in VALUE_KINDS.items():
            self.kind.addItem(v, k)
        lay.addRow("Value:", self.kind)
        self.bold = QCheckBox("Bold")
        lay.addRow(self.bold)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addRow(bb)


class UValueDialog(QDialog):
    """U-value tool: choose the value to calculate, then the frame materials."""

    CHOICES = (("formula", "Frame U-value Uf with the formula (EN ISO 10077-2)"),
               ("u_frame", "Frame U-value Uf, value only"),
               ("u_panel", "Panel U-value Up, value only"))

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("U-value")
        lay = QVBoxLayout(self)
        g = QGroupBox("Value to calculate")
        gl = QVBoxLayout(g)
        self._buttons = {}
        for key, text in self.CHOICES:
            b = QRadioButton(text)
            gl.addWidget(b)
            self._buttons[key] = b
        self._buttons["formula"].setChecked(True)
        lay.addWidget(g)
        hint = QLabel("Next you choose the frame materials and the panel. Uf = (Φ/ΔT − Up·bp)/bf.")
        hint.setWordWrap(True)
        lay.addWidget(hint)
        self.bold = QCheckBox("Bold")
        lay.addWidget(self.bold)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText("Next…")
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def choice(self):
        return next(k for k, b in self._buttons.items() if b.isChecked())
