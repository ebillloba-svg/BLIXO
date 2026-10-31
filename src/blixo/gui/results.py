"""Results tab: plots, key figures and point probing."""
from __future__ import annotations

import html

import matplotlib.tri as mtri
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg, NavigationToolbar2QT
from matplotlib.figure import Figure
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDoubleSpinBox, QHBoxLayout, QLabel, QSplitter,
                               QTextBrowser, QVBoxLayout, QWidget)

from ..plotting import VIEWS, plot
from ..report import key_figures


class ResultsView(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.project = None
        self.res = None
        self._interp = None
        self.fig = Figure(figsize=(6, 4), dpi=100, layout="constrained")
        self.canvas = FigureCanvasQTAgg(self.fig)
        self.ax = self.fig.add_subplot(111)
        self.cbar = None
        self.view = QComboBox()
        for k, v in VIEWS.items():
            self.view.addItem(v, k)
        self.view.setCurrentIndex(self.view.findData("temperature"))
        self.step = QDoubleSpinBox()
        self.step.setRange(0, 100)
        self.step.setDecimals(2)
        self.step.setSingleStep(0.5)
        self.step.setSpecialValueText("auto")
        self.step.setSuffix(" K")
        self.arrows = QCheckBox("Flux arrows")
        self.arrows.setChecked(True)
        self.probe = QLabel("Move the mouse over the section to read temperatures.")
        self.summary = QTextBrowser()
        self.summary.setMinimumWidth(300)

        bar = QHBoxLayout()
        bar.addWidget(QLabel("View"))
        bar.addWidget(self.view)
        bar.addWidget(QLabel("Isotherm step"))
        bar.addWidget(self.step)
        bar.addWidget(self.arrows)
        bar.addStretch(1)
        bar.addWidget(self.probe)
        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(0, 0, 0, 0)
        lv.addLayout(bar)
        lv.addWidget(NavigationToolbar2QT(self.canvas, self))
        lv.addWidget(self.canvas, 1)
        split = QSplitter(Qt.Horizontal)
        split.addWidget(left)
        split.addWidget(self.summary)
        split.setStretchFactor(0, 3)
        split.setStretchFactor(1, 1)
        lay = QVBoxLayout(self)
        lay.addWidget(split)
        self.view.currentIndexChanged.connect(self.redraw)
        self.step.valueChanged.connect(self.redraw)
        self.arrows.toggled.connect(self.redraw)
        self.canvas.mpl_connect("motion_notify_event", self._hover)

    def set_results(self, project, res):
        self.project, self.res = project, res
        self._interp = None
        if res is not None:
            m = res.mesh
            tri = mtri.Triangulation(m.nodes[:, 0], m.nodes[:, 1], m.triangles)
            self._interp = mtri.LinearTriInterpolator(tri, res.temperatures)
        self.redraw()
        self.summary.setHtml(self._summary_html())

    def redraw(self):
        if self.cbar is not None:
            try:
                self.cbar.remove()
            except (KeyError, AttributeError, ValueError):
                pass
            self.cbar = None
        if self.project is None:
            self.ax.clear()
            self.canvas.draw_idle()
            return
        mappable = plot(self.ax, self.project, self.res, self.view.currentData(),
                        isotherm_step=self.step.value() or None, arrows=self.arrows.isChecked())
        if mappable is not None:
            self.cbar = self.fig.colorbar(mappable, ax=self.ax, shrink=0.85)
        self.canvas.draw_idle()

    def _hover(self, ev):
        if self._interp is None or ev.inaxes is not self.ax or ev.xdata is None:
            return
        t = self._interp(ev.xdata, ev.ydata)
        if hasattr(t, "mask") and t.mask:
            self.probe.setText(f"x {ev.xdata:.1f}  y {ev.ydata:.1f} mm")
            return
        f = ""
        if self.res.delta_t:
            f = f"   f = {(float(t) - self.res.t_exterior) / (self.res.t_interior - self.res.t_exterior):.3f}"
        self.probe.setText(f"x {ev.xdata:.1f}  y {ev.ydata:.1f} mm   θ = {float(t):.2f} °C{f}")

    def _summary_html(self):
        if self.res is None:
            return "<p>No results yet. Press <b>Calculate</b> (F5).</p>"
        res = self.res
        rows = "".join(f"<tr><td>{html.escape(a)}</td><td align='right'><b>{html.escape(b)}</b></td></tr>"
                       for a, b in key_figures(self.project, res))
        bnd = "".join(
            f"<tr><td>{html.escape(n)}</td><td align='right'>{b.heat_flow:.3f}</td>"
            f"<td align='right'>{b.t_min:.2f}</td><td align='right'>{b.t_max:.2f}</td></tr>"
            for n, b in res.boundaries.items())
        warn = "".join(f"<li>{html.escape(w)}</li>" for w in res.warnings)
        out = (f"<h3>Results</h3><table width='100%' cellspacing='0' cellpadding='3'>{rows}</table>"
               f"<h4>Boundaries</h4><table width='100%' cellpadding='3'>"
               f"<tr><th align='left'>Condition</th><th>Q [W/m]</th><th>θmin</th><th>θmax</th></tr>{bnd}</table>")
        if warn:
            out += f"<h4>Warnings</h4><ul>{warn}</ul>"
        out += f"<p style='color:#777'>Solved in {res.elapsed:.2f} s, {len(res.history)} mesh passes.</p>"
        return out
