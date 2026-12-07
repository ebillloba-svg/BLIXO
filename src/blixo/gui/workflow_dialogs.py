"""Calculation window, U-value dialog and Print dialog."""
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
    """U-value tool, as in Flixo: choose the value from a drop-down and the inputs it uses.

    Type (Uf, Um, Ut, Utj, U, Up), on which side of the frame the panel is, how the frame width
    is found, the frame materials, the panel and its U-value. The result, or the reason it cannot
    be calculated, is shown live so wrong inputs are seen before the object is placed."""

    def __init__(self, project, preview=None, spec=None, parent=None, show_display=True):
        super().__init__(parent)
        from ..frame import SUBKINDS, U_TYPES, frame_materials, panel_material
        self.setWindowTitle("U-value")
        self._preview = preview
        spec = dict(spec if spec is not None else (project.frame or {}))
        lay = QVBoxLayout(self)
        form = QFormLayout()
        self.type = QComboBox()
        for k, (_sym, text) in U_TYPES.items():
            self.type.addItem(text, k)
        from ..standards import is_nfrc
        default_type = "nfrc_frame" if is_nfrc(project) else "uf"
        self.type.setCurrentIndex(max(0, self.type.findData(spec.get("type") or default_type)))
        form.addRow("Type:", self.type)
        self.subkind = QComboBox()
        for k, text in SUBKINDS.items():
            self.subkind.addItem(text, k)
        self.subkind.setCurrentIndex(max(0, self.subkind.findData(spec.get("subkind", "auto"))))
        form.addRow("Panel position:", self.subkind)
        # frame width
        self.bf_mode = QComboBox()
        self.bf_mode.addItem("Max. of projections (measured)", "auto")
        self.bf_mode.addItem("Entered value", "entered")
        self.bf = QLineEdit(f"{float(spec['bf']):g}" if _is_num(spec.get("bf")) else str(spec.get("bf") or ""))
        self.bf.setPlaceholderText("mm")
        self.bf_mode.setCurrentIndex(1 if spec.get("bf") else 0)
        row = QHBoxLayout()
        row.addWidget(self.bf_mode, 1)
        row.addWidget(self.bf)
        self._bf_label = QLabel("Frame width bf:")
        form.addRow(self._bf_label, row)
        # panel
        used = list(dict.fromkeys(r.material for r in project.regions))
        solids = [n for n in used if project.materials[n].kind == "solid"]
        current_frame = frame_materials(project) if not spec.get("materials") else \
            [m for m in spec["materials"] if m in project.materials]
        self.panel = QComboBox()
        self.panel.addItems(solids)
        saved = project.frame
        project.frame = spec
        try:
            pm = panel_material(project, current_frame)
        finally:
            project.frame = saved
        if pm in solids:
            self.panel.setCurrentText(pm)
        form.addRow("Panel:", self.panel)
        self.bp_mode = QComboBox()
        self.bp_mode.addItem("Measured beside the frame", "auto")
        self.bp_mode.addItem("Entered value", "entered")
        self.bp = QLineEdit("; ".join(f"{float(b):g}" if _is_num(b) else str(b) for b in spec.get("bp", []) or []))
        self.bp.setPlaceholderText("mm; two panels: 195; 195")
        self.bp_mode.setCurrentIndex(1 if spec.get("bp") else 0)
        row = QHBoxLayout()
        row.addWidget(self.bp_mode, 1)
        row.addWidget(self.bp)
        form.addRow("Panel width bp:", row)
        self.up_mode = QComboBox()
        self.up_mode.addItem("Calculated: 1 / (Rsi + d/λ + Rse)", "auto")
        self.up_mode.addItem("Entered value", "entered")
        self.up = QLineEdit(f"{float(spec['up']):g}" if _is_num(spec.get("up")) else str(spec.get("up") or ""))
        self.up.setPlaceholderText("W/(m²·K)")
        self.up_mode.setCurrentIndex(1 if spec.get("up") not in (None, "") else 0)
        row = QHBoxLayout()
        row.addWidget(self.up_mode, 1)
        row.addWidget(self.up)
        form.addRow("Panel U-value Up:", row)
        lay.addLayout(form)
        g = QGroupBox("Frame materials")
        gl = QVBoxLayout(g)
        hint = QLabel("Tick the true frame materials (aluminium, steel, wood, thermal break and similar) that set "
                      "the frame width bf. Leave out glazing gaskets, sealants and the panel.")
        hint.setWordWrap(True)
        gl.addWidget(hint)
        self.list = QListWidget()
        for n in solids:
            it = QListWidgetItem(n)
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Checked if n in current_frame else Qt.Unchecked)
            self.list.addItem(it)
        gl.addWidget(self.list)
        lay.addWidget(g, 1)
        self.display = QComboBox()
        self.display.addItem("Formula with the numbers", "formula")
        self.display.addItem("Value only", "value")
        self.bold = QCheckBox("Bold")
        if show_display:
            row = QHBoxLayout()
            row.addWidget(QLabel("Show as:"))
            row.addWidget(self.display, 1)
            row.addWidget(self.bold)
            lay.addLayout(row)
        self.result = QLabel()
        self.result.setWordWrap(True)
        self.result.setMinimumHeight(40)
        self._style = ("QLabel {{ background: white; border: 1px solid #d5dae2; border-radius: 4px; padding: 6px; "
                       "color: {}; }}")
        self.result.setStyleSheet(self._style.format("#1f2937"))
        lay.addWidget(self.result)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        for w in (self.type, self.subkind, self.bf_mode, self.bp_mode, self.up_mode, self.panel):
            w.currentIndexChanged.connect(self._update)
        for w in (self.bf, self.bp, self.up):
            w.textChanged.connect(self._update)
        self.list.itemChanged.connect(self._update)
        self.resize(480, 640)
        self._update()

    def choice(self):
        return self.display.currentData()

    def spec(self) -> dict:
        out = {"type": self.type.currentData(), "subkind": self.subkind.currentData(),
               "materials": [self.list.item(i).text() for i in range(self.list.count())
                             if self.list.item(i).checkState() == Qt.Checked],
               "panel": self.panel.currentText()}
        if self.bf_mode.currentData() == "entered" and self.bf.text().strip():
            out["bf"] = _parse(self.bf.text())
        if self.bp_mode.currentData() == "entered" and self.bp.text().strip():
            out["bp"] = [_parse(t) for t in self.bp.text().split(";") if t.strip()]
        if self.up_mode.currentData() == "entered" and self.up.text().strip():
            out["up"] = _parse(self.up.text())
        return out

    frame = spec  # the Frame materials command uses the same dialog

    def _update(self, *_):
        kind = self.type.currentData()
        nfrc = kind in ("nfrc_frame", "nfrc_edge", "nfrc_cog")
        one = kind == "u1" or nfrc
        self._bf_label.setText("Width b:" if kind == "u1" else "Frame width bf:")
        for w in (self.subkind, self.panel, self.bp_mode, self.bp, self.up_mode, self.up, self.list):
            w.setEnabled(not one)
        self.bf_mode.setEnabled(not nfrc)
        self.bf.setEnabled(not nfrc and self.bf_mode.currentData() == "entered")
        self.bp.setEnabled(not one and self.bp_mode.currentData() == "entered")
        self.up.setEnabled(not one and self.up_mode.currentData() == "entered")
        if self._preview is None:
            self.result.setText("Calculate the model (F5) to see the result here.")
            return
        fr = self._preview(self.spec())
        if fr is None:
            self.result.setText("Calculate the model (F5) to see the result here.")
            self.result.setStyleSheet(self._style.format("#1f2937"))
        elif fr.error:
            self.result.setText(f"It is not possible to calculate {fr.symbol}: {fr.error}")
            self.result.setStyleSheet(self._style.format("#b00020"))
        else:
            self.result.setStyleSheet(self._style.format("#1f2937"))
            if kind == "up":
                txt = f"Up = {fr.u_panel:.3f} W/(m²·K)  (d = {fr.d_panel:.2f} mm, λ = {fr.lambda_panel:g})"
            elif nfrc:
                part = {"nfrc_frame": "frame surface up to the sight line", "nfrc_edge": "edge-of-glass band(s)",
                        "nfrc_cog": "glazing beyond the edge-of-glass band(s) (centre of glass)"}[kind]
                txt = (f"{fr.symbol} = {fr.phi:.3f} / ({fr.delta_t:.1f} · {fr.b_frame / 1000:.4f}) = "
                       f"{fr.u_frame:.3f} W/(m²·K)\nHeat flow through the interior {part}, glazing: "
                       f"{fr.panel_material} (NFRC 100)")
            elif kind == "u1":
                txt = f"U = {fr.phi:.3f} / ({fr.delta_t:.1f} · {fr.b_frame / 1000:.4f}) = {fr.u_frame:.3f} W/(m²·K)"
            else:
                txt = (f"{fr.symbol} = ({fr.phi:.3f}/{fr.delta_t:.1f} − {fr.u_panel:.3f}·{fr.b_panel / 1000:.3f}) / "
                       f"{fr.b_frame / 1000:.4f} = {fr.u_frame:.3f} W/(m²·K)\n"
                       f"bf = {fr.b_frame:.2f} mm, bp = {fr.b_panel:.2f} mm, Up = {fr.u_panel:.3f}"
                       f"{' (entered)' if fr.u_panel_entered else ''}")
            self.result.setText(txt)


def _is_num(v):
    try:
        float(v)
        return True
    except (TypeError, ValueError):
        return False


def _parse(text):
    """A number from what was typed (comma or point); the text itself when it is not a number."""
    t = text.strip().replace(",", ".")
    try:
        return float(t)
    except ValueError:
        return t

