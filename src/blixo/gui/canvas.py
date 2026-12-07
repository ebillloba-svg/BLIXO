"""Drawing sheets: the model canvas, the import (CAD) canvas and rulers.

Coordinates are millimetres with y pointing up.
"""
from __future__ import annotations

import math

import numpy as np
from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import (QApplication, QComboBox, QFrame, QGraphicsScene, QGraphicsView, QGridLayout,
                               QHBoxLayout, QLabel, QWidget)

from ..geometry import boundary_segments
from .viewzoom import settle_scene_rect, wheel_factor, zoom_view

SNAP_PX = 9
HANDLE_PX = 6
LAYER_COLORS = ["#1d2b44", "#c0392b", "#1f6fd1", "#2e9b4f", "#8e44ad", "#d35400", "#16a085", "#7f8c8d",
                "#b7950b", "#c2185b"]


def region_path(r) -> QPainterPath:
    path = QPainterPath()
    path.setFillRule(Qt.OddEvenFill)
    for ring in [r.points, *r.holes]:
        if len(ring) >= 3:
            path.addPolygon(QPolygonF([QPointF(x, y) for x, y in ring]))
            path.closeSubpath()
    return path


class SheetCanvas(QGraphicsView):
    """Base canvas: zoom, pan, dotted grid, imported linework."""

    viewChanged = Signal()
    cursorMoved = Signal(float, float, str)
    message = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setScene(QGraphicsScene(self))
        self.setRenderHint(QPainter.Antialiasing)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.setViewportUpdateMode(QGraphicsView.FullViewportUpdate)
        self.setMouseTracking(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.setFrameShape(QGraphicsView.NoFrame)
        self.scale(4, -4)
        self.scene().setSceneRect(QRectF(-1e6, -1e6, 2e6, 2e6))
        self.project = None
        self.show_grid = True
        self.show_import = True
        self.import_alpha = 1.0
        self.hidden_layers = set()
        self._line_paths = {}
        self._pan = None
        self._cursor = None

    # --------------------------------------------------------------- setup
    def set_project(self, project):
        self.project = project
        self.rebuild_linework()
        self.refresh()

    def refresh(self):
        self.viewport().update()

    def rebuild_linework(self):
        self._line_paths = {}
        if not self.project:
            return
        for ln in self.project.import_lines:
            pts = ln["points"]
            path = self._line_paths.setdefault(ln["layer"], QPainterPath())
            path.moveTo(QPointF(*pts[0]))
            for q in pts[1:]:
                path.lineTo(QPointF(*q))

    def layer_color(self, layer):
        layers = sorted(self._line_paths)
        k = layers.index(layer) if layer in layers else 0
        return QColor(LAYER_COLORS[k % len(LAYER_COLORS)])

    # ----------------------------------------------------------- geometry
    def px(self):
        return 1.0 / max(abs(self.transform().m11()), 1e-12)

    def zoom_percent(self):
        # 100% = 1 mm drawn as about 3.78 screen pixels (96 dpi)
        return abs(self.transform().m11()) / 3.7795 * 100

    def set_zoom_percent(self, pct):
        s = max(pct, 1e-3) / 100 * 3.7795
        cur = abs(self.transform().m11())
        zoom_view(self, s / cur, None, self.base_rect())
        self.viewChanged.emit()

    def base_rect(self):
        """The drawing with a margin of three times its size; the view can always scroll there."""
        pts = self.content_points()
        if len(pts) == 0:
            return QRectF(-500, -500, 1000, 1000)
        x0, y0 = pts.min(0)
        x1, y1 = pts.max(0)
        s = max(x1 - x0, y1 - y0, 20.0)
        return QRectF(x0 - 3 * s, y0 - 3 * s, (x1 - x0) + 6 * s, (y1 - y0) + 6 * s)

    def grid_step(self):
        target = 14 * self.px()
        mag = 10 ** math.floor(math.log10(target))
        for m in (1, 2, 5, 10):
            if m * mag >= target:
                return m * mag
        return 10 * mag

    def content_points(self):
        pts = []
        if self.project:
            pts += [p for r in self.project.regions for p in r.points]
            if self.show_import or not pts:
                pts += [p for ln in self.project.import_lines for p in ln["points"][::max(1, len(ln["points"]) // 8)]]
        return np.array(pts, float) if pts else np.zeros((0, 2))

    def zoom_fit(self):
        pts = self.content_points()
        self.resetTransform()
        if len(pts) == 0:
            self.scale(4, -4)
            self.centerOn(0, 0)
        else:
            x0, y0 = pts.min(0)
            x1, y1 = pts.max(0)
            w, h = max(x1 - x0, 1e-3), max(y1 - y0, 1e-3)
            vw, vh = max(self.viewport().width(), 100), max(self.viewport().height(), 100)
            s = 0.88 * min(vw / w, vh / h)
            self.scale(s, -s)
            settle_scene_rect(self, self.base_rect())
            self.centerOn((x0 + x1) / 2, (y0 + y1) / 2)
        settle_scene_rect(self, self.base_rect())
        self.viewChanged.emit()

    def zoom_by(self, f, pos=None):
        zoom_view(self, f, pos, self.base_rect())
        self.viewChanged.emit()

    # -------------------------------------------------------------- events
    def scrollContentsBy(self, dx, dy):
        super().scrollContentsBy(dx, dy)
        self.viewChanged.emit()

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        self.viewChanged.emit()

    def wheelEvent(self, ev):
        f = wheel_factor(ev)
        if f != 1.0:
            self.zoom_by(f, ev.position())
        ev.accept()

    def _start_pan(self, ev):
        if ev.button() == Qt.MiddleButton or (ev.button() == Qt.LeftButton and ev.modifiers() & Qt.AltModifier):
            self._pan = ev.position()
            self.viewport().setCursor(Qt.ClosedHandCursor)
            return True
        return False

    def _do_pan(self, ev):
        if self._pan is None:
            return False
        d = ev.position() - self._pan
        self._pan = ev.position()
        settle_scene_rect(self, self.base_rect())
        self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() - int(d.x()))
        self.verticalScrollBar().setValue(self.verticalScrollBar().value() - int(d.y()))
        return True

    def _end_pan(self):
        if self._pan is None:
            return False
        self._pan = None
        self.viewport().unsetCursor()
        return True

    # ------------------------------------------------------------ painting
    def drawBackground(self, painter, rect):
        painter.fillRect(rect, QColor("white"))
        if not self.show_grid:
            return
        g = self.grid_step()
        if (rect.width() / g) * (rect.height() / g) > 40000:
            g *= 5
        pen = QPen(QColor("#d0453a"), 1.6)
        pen.setCosmetic(True)
        painter.setPen(pen)
        x0 = math.floor(rect.left() / (g * 5)) * g * 5
        y0 = math.floor(rect.top() / (g * 5)) * g * 5
        pts = []
        x = x0
        step = g * 5
        while x <= rect.right():
            y = y0
            while y <= rect.bottom():
                pts.append(QPointF(x, y))
                y += step
            x += step
        painter.drawPoints(pts)
        axis = QPen(QColor("#b8c2d6"), 0, Qt.DashLine)
        painter.setPen(axis)
        painter.drawLine(QPointF(rect.left(), 0), QPointF(rect.right(), 0))
        painter.drawLine(QPointF(0, rect.top()), QPointF(0, rect.bottom()))

    def draw_linework(self, painter, faint=False):
        if not self.show_import:
            return
        for layer, path in self._line_paths.items():
            if layer in self.hidden_layers:
                continue
            c = QColor("#8a93a6") if faint else self.layer_color(layer)
            if faint:
                c.setAlphaF(0.8)
            pen = QPen(c, 1.0)
            pen.setCosmetic(True)
            painter.setPen(pen)
            painter.setBrush(Qt.NoBrush)
            painter.drawPath(path)


class CursorBox(QFrame):
    """A small box next to the cursor: what the click does, and a list to change the current
    material or boundary condition without leaving the drawing."""

    chosen = Signal(str)

    def __init__(self, parent):
        super().__init__(parent)
        self.setFrameShape(QFrame.StyledPanel)
        self.setStyleSheet("CursorBox { background: #fdfdf6; border: 1px solid #9aa0aa; }")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(4, 2, 4, 2)
        lay.setSpacing(4)
        self.label = QLabel()
        self.combo = QComboBox()
        self.combo.setMinimumContentsLength(16)
        self.combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.combo.activated.connect(lambda *_: self.chosen.emit(self.combo.currentText()))
        lay.addWidget(self.label)
        lay.addWidget(self.combo)
        self.hide()

    def set_items(self, label, names, current):
        self.label.setText(label)
        self.combo.blockSignals(True)
        if [self.combo.itemText(i) for i in range(self.combo.count())] != list(names):
            self.combo.clear()
            self.combo.addItems(list(names))
        if current is not None:
            self.combo.setCurrentText(current)
        self.combo.blockSignals(False)
        self.adjustSize()

    def follow(self, pos):
        """Move next to the cursor, but stay put while the cursor is close so the list can be reached."""
        if self.isVisible() and self.geometry().adjusted(-60, -40, 40, 40).contains(pos.toPoint()):
            return
        x = min(int(pos.x()) + 18, max(0, self.parentWidget().width() - self.width() - 2))
        y = min(int(pos.y()) + 16, max(0, self.parentWidget().height() - self.height() - 2))
        self.move(x, y)
        self.show()
        self.raise_()


class ModelCanvas(SheetCanvas):
    changed = Signal(str)  # description of the edit, for undo
    selectionChanged = Signal(object)  # list of region indices
    materialChosen = Signal(str)  # picked in the box next to the cursor
    bcChosen = Signal(str)
    toolChosen = Signal(str)  # the canvas changed tool by itself (Esc)
    placeAt = Signal(float, float)  # the place tool (Insert → Glass unit) was clicked here

    TOOLS = ("select", "rect", "ellipse", "polygon", "fill", "paint", "cavity", "erase", "measure", "boundary")

    def __init__(self, parent=None):
        super().__init__(parent)
        self.tool = "select"
        self.selected = []
        self.snap_grid = True
        self.snap_objects = True
        self.current_material = None
        # boundary tool: the interior side first (start and end point), then the exterior side
        self.bc_side = "Interior"
        self.side_bc = {"Interior": None, "Exterior": None}
        self.current_tag = ""
        self.show_outlines = True
        self.import_mode = False  # the Import sheet: drawing on top, only select/fill/paint
        self._drag = None
        self._draft = []
        self._snap_kind = ""
        self._bsegs = []
        self._hover_seg = None
        self._faces = None
        self._measured = None
        self._loops = []  # outer boundary loops, lists of (x, y)
        self._bstart = None  # boundary tool: start point on the border
        self._bhover = None
        self._bflip = False
        self._bsnaps = None
        self._bsnap_kind = ""
        self._placing = None  # place tool: [(colour, [(x, y), …])] relative to the anchor
        self.box = CursorBox(self.viewport())
        self.box.chosen.connect(self._box_chosen)

    # ---------------------------------------------------------------- setup
    def set_project(self, project):
        self.selected = []
        self._draft = []
        self._faces = None
        self.bc_side = "Interior"
        super().set_project(project)
        self.default_side_bcs()

    # boundary conditions for the two sides
    @property
    def current_bc(self):
        return self.side_bc.get(self.bc_side)

    @current_bc.setter
    def current_bc(self, name):
        self.side_bc[self.bc_side] = name

    def default_side_bcs(self):
        """Keep valid interior and exterior conditions: by default the first of the Interior group
        (surface conditions at 10 °C or warmer) and the first of the Exterior group."""
        if not self.project:
            return
        bcs = self.project.boundary_conditions
        live = [b for b in bcs.values() if b.kind != "adiabatic"]
        warm = [b for b in live if b.kind == "robin" and b.temperature >= 10]
        cold = [b for b in live if b.kind == "robin" and b.temperature < 10]
        if getattr(self.project, "standard", "") == "nfrc100":
            # NFRC 100: the NFRC conditions first (the aluminium frame inside, the NFRC exterior)
            warm = [b for b in warm if b.name.startswith("NFRC")] or warm
            cold = [b for b in cold if b.name.startswith("NFRC")] or cold
        if self.side_bc.get("Interior") not in bcs:
            pick = (warm or sorted(live, key=lambda b: -b.temperature) or [None])[0]
            self.side_bc["Interior"] = pick.name if pick else None
        if self.side_bc.get("Exterior") not in bcs:
            pick = (cold or sorted(live, key=lambda b: b.temperature) or [None])[0]
            self.side_bc["Exterior"] = pick.name if pick else None

    def set_bc_side(self, side):
        self.bc_side = side
        self._bstart = None
        self._bflip = False
        self.message.emit(self._boundary_hint())
        if self.current_bc:
            self.bcChosen.emit(self.current_bc)
        self.refresh()

    def _boundary_hint(self):
        step = "end point" if self._bstart is not None else "start point"
        return (f"Boundary Condition – {self.bc_side.lower()} side ({self.current_bc}): click the {step} on the "
                f"border. Inner side first, then the outer side. Right-click takes the other way round, Tab "
                f"switches side, Esc cancels.")

    def invalidate_faces(self):
        self._faces = None

    def set_tool(self, tool):
        if self.import_mode and tool not in ("select", "fill", "paint", "cavity", "erase", "measure"):
            tool = "select"
        self.tool = tool
        self._draft = []
        self._hover_seg = None
        self._bstart = self._bhover = None
        self._bflip = False
        if tool == "boundary":
            self.bc_side = "Interior"
            self.default_side_bcs()
        self.box.hide()
        self.viewport().setCursor(Qt.ArrowCursor if tool == "select" else Qt.CrossCursor)
        hints = {
            "select": "Click to select, drag to move, drag a corner to reshape. Delete removes.",
            "rect": "Click two opposite corners, or type coordinates in the box below.",
            "ellipse": "Click two opposite corners of the box around the ellipse.",
            "cavity": "Click a region to make it an unventilated air cavity.",
            "erase": "Click a region to delete it.",
            "measure": "Click two points to measure the distance between them.",
            "polygon": "Click the corners; double-click or Enter closes the shape, Esc cancels.",
            "fill": "Click inside a closed area of the imported drawing to fill it with the current material.",
            "paint": "Assign Properties: click domains to give them the current material (choose it in the "
                     "Materials list or in the box next to the cursor).",
            "place": "Click the position: the corner of the exterior glass face at the edge with the spacer. "
                     "Corners and edges snap. Esc cancels.",
        }
        if tool != "place":
            self._placing = None
        self.message.emit(self._boundary_hint() if tool == "boundary" else hints.get(tool, ""))
        self.refresh()

    def refresh(self):
        self._bsegs = boundary_segments(self.project) if (self.project and self.project.regions) else []
        self._loops = _chain_loops(self._bsegs)
        self._bsnaps = None  # snap points of the boundary tool, found when first needed
        self.viewport().update()

    def region_at(self, p):
        if not self.project:
            return None
        for i in range(len(self.project.regions) - 1, -1, -1):
            if region_path(self.project.regions[i]).contains(p):
                return i
        return None

    def snap(self, p: QPointF):
        tol = SNAP_PX * self.px()
        if self.snap_objects and self.project:
            best, bd = None, tol
            rings = [ring for r in self.project.regions for ring in (r.points, *r.holes)]
            if self.show_import:
                rings += [ln["points"] for ln in self.project.import_lines if ln["layer"] not in self.hidden_layers]
            for ring in rings:
                for x, y in ring:
                    d = abs(x - p.x()) + abs(y - p.y())
                    if d < bd:
                        best, bd = QPointF(x, y), d
            if best is not None:
                return best, "vertex"
            for r in self.project.regions:
                pts = r.points
                for k in range(len(pts)):
                    q, d = _project(np.array([p.x(), p.y()]), np.array(pts[k], float),
                                    np.array(pts[(k + 1) % len(pts)], float))
                    if d < bd:
                        best, bd = QPointF(*q), d
            if best is not None:
                return best, "edge"
        if self.snap_grid:
            g = self.grid_step()
            return QPointF(round(p.x() / g) * g, round(p.y() / g) * g), "grid"
        return p, ""

    # --------------------------------------------------------------- events
    def mousePressEvent(self, ev):
        self.setFocus()  # so Esc and Tab reach the drawing
        if self._start_pan(ev):
            return
        sp = self.mapToScene(ev.position().toPoint())
        p, _ = self.snap(sp)
        if self.tool == "place" and ev.button() == Qt.LeftButton:
            self.placeAt.emit(p.x(), p.y())
            self.set_tool("select")
            self.toolChosen.emit("select")
            return
        if self.tool == "select" and ev.button() == Qt.LeftButton:
            self._press_select(sp, p, ev)
        elif self.tool in ("rect", "ellipse") and ev.button() == Qt.LeftButton:
            self.add_point(p)
        elif self.tool == "measure" and ev.button() == Qt.LeftButton:
            self._draft.append((p.x(), p.y()))
            if len(self._draft) == 2:
                (x0, y0), (x1, y1) = self._draft
                self._measured = self._draft
                self._draft = []
                self.message.emit(f"Distance {math.hypot(x1 - x0, y1 - y0):.3f} mm   "
                                  f"(dx {x1 - x0:.3f}, dy {y1 - y0:.3f})")
            else:
                self._measured = None
        elif self.tool == "erase" and ev.button() == Qt.LeftButton:
            hit = self.region_at(sp)
            if hit is not None:
                self.selected = [hit]
                self.delete_selected()
        elif self.tool == "cavity" and ev.button() == Qt.LeftButton:
            hit = self.region_at(sp)
            cav = next((n for n, m in self.project.materials.items() if m.kind == "cavity"
                        and n == "Unventilated air cavity"), None) or next(
                (n for n, m in self.project.materials.items() if m.kind == "cavity"), None)
            if hit is not None and cav:
                self.project.regions[hit].material = cav
                self.refresh()
                self.changed.emit("Air cavity")
        elif self.tool == "polygon":
            if ev.button() == Qt.LeftButton:
                self.add_point(p)
            elif ev.button() == Qt.RightButton:
                self.finish_polygon()
        elif self.tool == "fill" and ev.button() == Qt.LeftButton:
            self.fill_at(sp.x(), sp.y())
        elif self.tool == "paint" and ev.button() == Qt.LeftButton:
            hit = self.region_at(sp)
            if hit is not None and self.current_material:
                self.project.regions[hit].material = self.current_material
                self.selected = [hit]
                self.refresh()
                self.changed.emit("Material")
                self.selectionChanged.emit(self.selected)
        elif self.tool == "boundary":
            self._boundary_press(sp, ev.button())
        self.viewport().update()

    def mouseDoubleClickEvent(self, ev):
        if ev.button() == Qt.MiddleButton:
            self._end_pan()
            self.zoom_fit()  # double-click the wheel: zoom to the whole drawing, as in CAD
            return
        if self.tool == "polygon":
            self.finish_polygon()

    def mouseMoveEvent(self, ev):
        if self._do_pan(ev):
            return
        sp = self.mapToScene(ev.position().toPoint())
        p, kind = self.snap(sp) if self.tool in ("select", "rect", "ellipse", "polygon", "measure", "place") else (sp, "")
        self._cursor, self._snap_kind = p, kind
        if self.tool == "boundary":
            self._bhover = self._border_point(sp)
            if self._bhover is not None:
                p, kind = QPointF(*self._bhover[2]), SNAP_LABELS.get(self._bsnap_kind, "")
        self._update_box(ev.position())
        if self._drag:
            self._move_drag(p)
        self.cursorMoved.emit(p.x(), p.y(), kind)
        self.viewport().update()

    def mouseReleaseEvent(self, ev):
        if self._end_pan():
            return
        if self._drag:
            if self._drag.get("moved"):
                self.changed.emit("Move" if self._drag["kind"] == "move" else "Edit corner")
            self._drag = None

    def focusNextPrevChild(self, nxt):
        if self.tool == "boundary":
            return False  # Tab switches between the interior and exterior side
        return super().focusNextPrevChild(nxt)

    def keyPressEvent(self, ev):
        k = ev.key()
        if k == Qt.Key_Escape:
            if self.tool == "place":
                self.set_tool("select")
                self.toolChosen.emit("select")
                return
            busy = bool(self._draft or self._drag or self._bstart is not None)
            self._draft = []
            self._drag = None
            self._bstart = None
            if self.selected:
                # Esc clears the selection (Assign Properties, Select and the other tools)
                self.selected = []
                self.selectionChanged.emit(self.selected)
            elif not busy and self.tool in ("paint", "fill", "cavity", "erase"):
                # a second Esc leaves the tool, as in CAD
                self.set_tool("select")
                self.toolChosen.emit("select")
            self.box.hide()
            self.refresh()
        elif k == Qt.Key_Tab and self.tool == "boundary":
            self.set_bc_side("Exterior" if self.bc_side == "Interior" else "Interior")
        elif k in (Qt.Key_Return, Qt.Key_Enter) and self.tool == "polygon":
            self.finish_polygon()
        elif k in (Qt.Key_Delete, Qt.Key_Backspace) and self.tool == "select":
            self.delete_selected()
        else:
            super().keyPressEvent(ev)
        self.viewport().update()

    # -------------------------------------------------------------- editing
    def start_placing(self, shapes):
        """Place tool: shapes [(colour, points relative to the anchor)] follow the cursor until a click."""
        self.set_tool("place")
        self._placing = shapes
        self.viewport().update()

    def add_point(self, p: QPointF):
        if self.tool == "ellipse":
            self._draft.append((p.x(), p.y()))
            if len(self._draft) == 2:
                (x0, y0), (x1, y1) = self._draft
                self._draft = []
                cx, cy, rx, ry = (x0 + x1) / 2, (y0 + y1) / 2, abs(x1 - x0) / 2, abs(y1 - y0) / 2
                if rx > 1e-9 and ry > 1e-9:
                    n = 48
                    self._new_region([(cx + rx * math.cos(2 * math.pi * k / n), cy + ry * math.sin(2 * math.pi * k / n))
                                      for k in range(n)])
        elif self.tool == "rect":
            self._draft.append((p.x(), p.y()))
            if len(self._draft) == 2:
                (x0, y0), (x1, y1) = self._draft
                self._draft = []
                if abs(x1 - x0) > 1e-9 and abs(y1 - y0) > 1e-9:
                    self._new_region([(min(x0, x1), min(y0, y1)), (max(x0, x1), min(y0, y1)),
                                      (max(x0, x1), max(y0, y1)), (min(x0, x1), max(y0, y1))])
        elif self.tool == "polygon":
            pt = (p.x(), p.y())
            if len(self._draft) >= 3 and math.hypot(pt[0] - self._draft[0][0], pt[1] - self._draft[0][1]) < 1e-9:
                self.finish_polygon()
                return
            if not self._draft or pt != self._draft[-1]:
                self._draft.append(pt)
        self.viewport().update()

    def last_point(self):
        return self._draft[-1] if self._draft else None

    def finish_polygon(self):
        pts = list(dict.fromkeys(self._draft))
        self._draft = []
        if len(pts) >= 3:
            self._new_region(pts)

    def _new_region(self, pts, holes=(), name=""):
        if not self.current_material:
            self.message.emit("Choose a material first.")
            return
        self.project.add_region(self.current_material, pts, name=name, holes=holes)
        self.selected = [len(self.project.regions) - 1]
        self.refresh()
        self.changed.emit("Draw region")
        self.selectionChanged.emit(self.selected)

    def faces(self):
        if self._faces is None:
            from ..dxf_import import find_faces
            layers = {ln["layer"] for ln in self.project.import_lines} - self.hidden_layers
            QApplication.setOverrideCursor(Qt.WaitCursor)
            try:
                self._faces = find_faces(self.project.import_lines, layers=layers)
            finally:
                QApplication.restoreOverrideCursor()
        return self._faces

    def fill_at(self, x, y):
        if not self.project.import_lines:
            self.message.emit("There is no imported drawing to fill. Use File > Import DXF first.")
            return
        from ..dxf_import import face_at
        f = face_at(self.faces(), x, y)
        if f is None:
            self.message.emit("No closed area here. Check that the outline has no gaps.")
            return
        g = f.polygon
        self._new_region(list(g.exterior.coords)[:-1], [list(r.coords)[:-1] for r in g.interiors], f.layer)

    def delete_selected(self):
        if not self.selected:
            return
        for i in sorted(self.selected, reverse=True):
            del self.project.regions[i]
        self.selected = []
        self.refresh()
        self.changed.emit("Delete")
        self.selectionChanged.emit(self.selected)

    def transform_selected(self, kind):
        """Mirror or rotate the selection about the centre of its bounding box."""
        if not self.selected:
            return
        regs = [self.project.regions[i] for i in self.selected]
        pts = np.array([p for r in regs for p in r.points], float)
        cx, cy = (pts.min(0) + pts.max(0)) / 2

        def f(x, y):
            if kind == "mirrorh":
                return [2 * cx - x, y]
            if kind == "mirrorv":
                return [x, 2 * cy - y]
            return [cx - (y - cy), cy + (x - cx)]  # rotate 90 degrees anticlockwise

        for r in regs:
            r.points = [f(x, y) for x, y in r.points]
            r.holes = [[f(x, y) for x, y in h] for h in r.holes]
            if kind in ("mirrorh", "mirrorv"):
                r.points.reverse()
                for h in r.holes:
                    h.reverse()
        self.refresh()
        self.changed.emit("Transform")

    def _press_select(self, sp, p, ev):
        tol = HANDLE_PX * self.px()
        for i in self.selected:
            for k, (x, y) in enumerate(self.project.regions[i].points):
                if abs(x - sp.x()) < tol and abs(y - sp.y()) < tol:
                    self._drag = {"kind": "vertex", "region": i, "vertex": k}
                    return
        hit = self.region_at(sp)
        if hit is None:
            self.selected = []
        elif ev.modifiers() & (Qt.ShiftModifier | Qt.ControlModifier):
            if hit in self.selected:
                self.selected.remove(hit)
            else:
                self.selected.append(hit)
        elif hit not in self.selected:
            self.selected = [hit]
        if hit is not None:
            self._drag = {"kind": "move", "start": (p.x(), p.y()),
                          "orig": {i: ([list(q) for q in self.project.regions[i].points],
                                       [[list(q) for q in h] for h in self.project.regions[i].holes])
                                   for i in self.selected}}
        self.selectionChanged.emit(self.selected)

    def _move_drag(self, p):
        d = self._drag
        if d["kind"] == "vertex":
            self.project.regions[d["region"]].points[d["vertex"]] = [p.x(), p.y()]
        else:
            dx, dy = p.x() - d["start"][0], p.y() - d["start"][1]
            if dx == 0 and dy == 0:
                return
            for i, (pts, holes) in d["orig"].items():
                self.project.regions[i].points = [[x + dx, y + dy] for x, y in pts]
                self.project.regions[i].holes = [[[x + dx, y + dy] for x, y in h] for h in holes]
        d["moved"] = True
        self.refresh()

    # ------------------------------------------------------------- boundary
    def _segment_at(self, sp):
        tol = 6 * self.px()
        best, bd = None, tol
        for k, (a, b) in enumerate(self._bsegs):
            _, d = _project(np.array([sp.x(), sp.y()]), np.array(a), np.array(b))
            if d < bd:
                best, bd = k, d
        return best

    def segment_assignment(self, a, b):
        tol = 1e-6 * max(1.0, abs(a[0]) + abs(a[1]) + abs(b[0]) + abs(b[1]))
        found = None
        for k, asg in enumerate(self.project.assignments):
            p1, p2 = np.array(asg.p1), np.array(asg.p2)
            if _project(np.array(a), p1, p2)[1] <= tol and _project(np.array(b), p1, p2)[1] <= tol:
                found = k
        return found

    def assign_segment(self, k, bc_name):
        a, b = self._bsegs[k]
        self.assign_path([(a, b)], bc_name)

    def assign_path(self, pieces, bc_name):
        """Give the straight pieces [(p, q), ...] a boundary condition (None = adiabatic).
        Earlier assignments under the pieces are cut back so nothing overlaps."""
        if bc_name is None:
            bc_name = next((n for n, bc in self.project.boundary_conditions.items() if bc.kind == "adiabatic"), None)
        asg = list(self.project.assignments)
        for p, q in pieces:
            asg = _subtract_piece(asg, p, q)
        self.project.assignments = asg
        if bc_name is not None:
            for p, q in pieces:
                if math.hypot(q[0] - p[0], q[1] - p[1]) > 1e-9:
                    self.project.assign(p, q, bc_name, self.current_tag)
        self.refresh()
        self.changed.emit("Boundary condition")

    # start point to end point along the border
    def boundary_snaps(self):
        """CAD-style snap points on the outer border: [(loop, edge, (x, y), kind)].

        kind is "end" (a corner of the border), "cross" (where another line of the drawing, a material
        interface or an imported line, meets or crosses the border) or "mid" (the middle of a border edge)."""
        if self._bsnaps is not None:
            return self._bsnaps
        out = []
        others = []  # straight pieces of the drawing that are not the border itself
        if self.project:
            for r in self.project.regions:
                for ring in (r.points, *r.holes):
                    others += [(ring[k], ring[(k + 1) % len(ring)]) for k in range(len(ring))]
            if self.show_import:
                for ln in self.project.import_lines:
                    if ln["layer"] in self.hidden_layers:
                        continue
                    pts = ln["points"]
                    others += [(pts[k], pts[k + 1]) for k in range(len(pts) - 1)]
        O = np.array([(a[0], a[1], b[0], b[1]) for a, b in others], float).reshape(-1, 4)
        # border corners shared by two or more domains: a material interface meets the border there
        owners = {}
        if self.project:
            for ri, r in enumerate(self.project.regions):
                for ring in (r.points, *r.holes):
                    for x, y in ring:
                        owners.setdefault((round(x, 6), round(y, 6)), set()).add(ri)
        for li, loop in enumerate(self._loops):
            n = len(loop)
            span = max(1.0, float(np.ptp(np.array(loop, float), axis=0).max()))
            tol = 1e-6 * span
            for k in range(n):
                a, b = np.array(loop[k], float), np.array(loop[(k + 1) % n], float)
                shared = len(owners.get((round(float(a[0]), 6), round(float(a[1]), 6)), ())) > 1
                out.append((li, k, (float(a[0]), float(a[1])), "cross" if shared else "end"))
                d = b - a
                L = float(np.hypot(*d))
                if L <= tol:
                    continue
                out.append((li, k, (float(a[0] + d[0] / 2), float(a[1] + d[1] / 2)), "mid"))
                if not len(O):
                    continue
                # crossings of the other lines with this edge (and their end points lying on it)
                p, r = O[:, :2], O[:, 2:] - O[:, :2]
                den = d[0] * r[:, 1] - d[1] * r[:, 0]
                ap = p - a
                ok = np.abs(den) > 1e-12 * L * np.maximum(np.hypot(r[:, 0], r[:, 1]), 1e-12)
                t = np.where(ok, (ap[:, 0] * r[:, 1] - ap[:, 1] * r[:, 0]) / np.where(ok, den, 1), -1)
                u = np.where(ok, (ap[:, 0] * d[1] - ap[:, 1] * d[0]) / np.where(ok, den, 1), -1)
                e = tol / L
                hit = ok & (t > e) & (t < 1 - e) & (u >= -e) & (u <= 1 + e)
                ts = list(t[hit])
                # end points of collinear pieces lying on the edge (a material change along the border)
                for q in (O[:, :2], O[:, 2:]):
                    tq = ((q - a) @ d) / (L * L)
                    dist = np.abs((q[:, 0] - a[0]) * d[1] - (q[:, 1] - a[1]) * d[0]) / L
                    ts += list(tq[(dist <= tol * 10) & (tq > e) & (tq < 1 - e)])
                for tt in sorted(set(np.round(ts, 9))):
                    q = a + tt * d
                    out.append((li, k, (float(q[0]), float(q[1])), "cross"))
        self._bsnaps = out
        return out

    def _border_point(self, sp):
        """Nearest point on the outer border within reach: (loop, edge, point) or None.

        Corners, crossings and edge midpoints pull the cursor in, as object snaps do in CAD."""
        tol = 10 * self.px()
        p = np.array([sp.x(), sp.y()])
        self._bsnap_kind = ""
        if self.snap_objects:
            best, bd = None, SNAP_PX * 1.4 * self.px()
            rank = {"end": 0, "cross": 0, "mid": 1}
            for li, k, q, kind in self.boundary_snaps():
                d = float(np.hypot(q[0] - p[0], q[1] - p[1]))
                # corners and crossings win over midpoints at the same distance
                score = d + rank[kind] * 0.25 * bd
                if d < bd * 1.0 and (best is None or score < best[0]):
                    best = (score, (li, k, q), kind)
            if best is not None:
                self._bsnap_kind = best[2]
                return best[1]
        best, bd = None, tol
        for li, loop in enumerate(self._loops):
            n = len(loop)
            for k in range(n):
                a, b = np.array(loop[k], float), np.array(loop[(k + 1) % n], float)
                q, d = _project(p, a, b)
                if d < bd:
                    if self.snap_grid:
                        q = _grid_on_edge(q, a, b, self.grid_step() / 2)
                    best, bd = (li, k, (float(q[0]), float(q[1]))), d
        if best is not None:
            self._bsnap_kind = "edge"
        return best

    def border_path(self, start, end, flip=False):
        """Straight pieces along the border from start to end, the shorter way round (or the other with flip)."""
        if start is None or end is None or start[0] != end[0]:
            return []
        loop = self._loops[start[0]]
        n = len(loop)

        def walk(s, e, forward):
            pts = [s[2]]
            k = s[1]
            if forward:
                if e[1] == k and _param(loop, k, e[2]) >= _param(loop, k, s[2]) - 1e-12:
                    pts.append(e[2])
                else:
                    k2 = k
                    while True:
                        pts.append(tuple(loop[(k2 + 1) % n]))
                        k2 = (k2 + 1) % n
                        if k2 == e[1]:
                            break
                    pts.append(e[2])
            else:
                if e[1] == k and _param(loop, k, e[2]) <= _param(loop, k, s[2]) + 1e-12:
                    pts.append(e[2])
                else:
                    k2 = k
                    while True:
                        pts.append(tuple(loop[k2]))
                        k2 = (k2 - 1) % n
                        if k2 == e[1]:
                            break
                    pts.append(e[2])
            pieces = [(a, b) for a, b in zip(pts, pts[1:]) if math.hypot(b[0] - a[0], b[1] - a[1]) > 1e-9]
            return pieces

        fw, bw = walk(start, end, True), walk(start, end, False)
        length = lambda ps: sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in ps)  # noqa: E731
        short, long_ = (fw, bw) if length(fw) <= length(bw) else (bw, fw)
        return long_ if flip else short

    def _boundary_press(self, sp, button):
        hit = self._border_point(sp)
        if button == Qt.RightButton:
            if self._bstart is not None:
                self._bflip = not self._bflip
            elif hit is not None:
                # right-click on an edge without a start point: make that edge adiabatic
                k = self._segment_at(sp)
                if k is not None:
                    self.assign_segment(k, None)
            return
        if button != Qt.LeftButton or hit is None:
            return
        if self._bstart is None:
            self._bstart = hit
            self._bflip = False
            self.message.emit(self._boundary_hint())
            return
        if hit[0] != self._bstart[0]:
            self.message.emit("The end point must be on the same outline as the start point.")
            return
        pieces = self.border_path(self._bstart, hit, self._bflip)
        if not pieces and hit[1] == self._bstart[1]:
            pieces = []
        self._bstart = None
        if pieces:
            self.assign_path(pieces, self.current_bc)
            done = f"{self.current_bc} assigned to the {self.bc_side.lower()} side. "
            self.set_bc_side("Exterior" if self.bc_side == "Interior" else "Interior")
            self.message.emit(done + self._boundary_hint())

    # box next to the cursor
    def _update_box(self, pos):
        if self.tool == "paint" and self.project:
            mats = list(self.project.materials)
            self.box.set_items("Assign Properties", mats, self.current_material)
            self.box.follow(pos)
        elif self.tool == "boundary" and self.project:
            bcs = list(self.project.boundary_conditions)
            step = "end point" if self._bstart is not None else "start point"
            snap = SNAP_LABELS.get(self._bsnap_kind, "") if self._bhover is not None else ""
            self.box.set_items(f"{self.bc_side}: {step}" + (f"  ·  {snap}" if snap else ""), bcs, self.current_bc)
            self.box.follow(pos)
        else:
            self.box.hide()

    def _box_chosen(self, name):
        if self.tool == "paint":
            self.current_material = name
            self.materialChosen.emit(name)
        elif self.tool == "boundary":
            self.current_bc = name
            self.bcChosen.emit(name)
        self.setFocus()

    def leaveEvent(self, ev):
        super().leaveEvent(ev)
        self.viewport().update()

    # ------------------------------------------------------------- painting
    def drawForeground(self, painter, rect):
        if not self.project:
            return
        px = self.px()
        outline = QPen(QColor("#1d2b44"), 0.9)
        outline.setCosmetic(True)
        for r in self.project.regions:
            m = self.project.materials.get(r.material)
            path = region_path(r)
            color = QColor(m.color if m else "#cccccc")
            if self.import_mode:
                color.setAlphaF(0.75)
            painter.setBrush(QBrush(color))
            painter.setPen(outline if (self.show_outlines and not self.import_mode) else Qt.NoPen)
            painter.drawPath(path)
            if m is not None and m.kind == "cavity":
                painter.setBrush(QBrush(QColor("#7fb2e6"), Qt.Dense6Pattern))
                painter.setPen(Qt.NoPen)
                painter.drawPath(path)
        self.draw_linework(painter, faint=bool(self.project.regions) and not self.import_mode)
        if not self.import_mode:
            if self.tool == "boundary":
                pen = QPen(QColor("#9aa0aa"), 2, Qt.DashLine)
                pen.setCosmetic(True)
                painter.setPen(pen)
                for a, b in self._bsegs:
                    painter.drawLine(QPointF(*a), QPointF(*b))
            for asg in self.project.assignments:
                bc = self.project.boundary_conditions.get(asg.bc)
                if bc is None:
                    continue
                if bc.kind == "adiabatic":
                    if self.tool != "boundary":
                        continue
                    pen = QPen(QColor(bc.color), 3)
                else:
                    pen = QPen(QColor(bc.color), 4)
                pen.setCosmetic(True)
                painter.setPen(pen)
                painter.drawLine(QPointF(*asg.p1), QPointF(*asg.p2))
            if self.tool == "boundary":
                end = self._bhover
                if self._bstart is not None and end is not None:
                    side = self.project.boundary_conditions.get(self.current_bc)
                    pen = QPen(QColor(side.color if side else "#ff9d00"), 6)
                    pen.setCosmetic(True)
                    painter.setPen(pen)
                    for a, b in self.border_path(self._bstart, end, self._bflip):
                        painter.drawLine(QPointF(*a), QPointF(*b))
                if self._bstart is not None:
                    s_ = 4 * px
                    pen = QPen(QColor("#e0007a"), 2)
                    pen.setCosmetic(True)
                    painter.setPen(pen)
                    painter.setBrush(QBrush(QColor("white")))
                    painter.drawEllipse(QPointF(*self._bstart[2]), s_, s_)
                if end is not None:
                    _draw_snap_marker(painter, QPointF(*end[2]), self._bsnap_kind or "edge", px)
        sel_pen = QPen(QColor("#1769ff"), 2)
        sel_pen.setCosmetic(True)
        for i in self.selected:
            if i >= len(self.project.regions):
                continue
            r = self.project.regions[i]
            painter.setPen(sel_pen)
            painter.setBrush(QBrush(QColor(23, 105, 255, 40)))
            painter.drawPath(region_path(r))
            painter.setBrush(QBrush(QColor("white")))
            h = HANDLE_PX * px
            if len(r.points) <= 400:
                for x, y in r.points:
                    painter.drawRect(QRectF(x - h / 2, y - h / 2, h, h))
        if self._draft:
            pen = QPen(QColor("#e0007a"), 2, Qt.DashLine)
            pen.setCosmetic(True)
            painter.setPen(pen)
            painter.setBrush(Qt.NoBrush)
            pts = list(self._draft) + ([(self._cursor.x(), self._cursor.y())] if self._cursor else [])
            if self.tool in ("rect", "ellipse") and len(pts) == 2:
                (x0, y0), (x1, y1) = pts
                r = QRectF(QPointF(x0, y0), QPointF(x1, y1)).normalized()
                painter.drawEllipse(r) if self.tool == "ellipse" else painter.drawRect(r)
            else:
                path = QPainterPath(QPointF(*pts[0]))
                for q in pts[1:]:
                    path.lineTo(QPointF(*q))
                painter.drawPath(path)
        if self.tool == "place" and self._placing and self._cursor is not None:
            cx, cy = self._cursor.x(), self._cursor.y()
            pen = QPen(QColor("#e0007a"), 1)
            pen.setCosmetic(True)
            painter.setPen(pen)
            for colour, pts in self._placing:
                c = QColor(colour)
                c.setAlphaF(0.7)
                painter.setBrush(QBrush(c))
                path = QPainterPath(QPointF(cx + pts[0][0], cy + pts[0][1]))
                for x, y in pts[1:]:
                    path.lineTo(QPointF(cx + x, cy + y))
                path.closeSubpath()
                painter.drawPath(path)
            _draw_snap_marker(painter, self._cursor, self._snap_kind or "edge", px)
        if self._measured and self.tool == "measure":
            pen = QPen(QColor("#e0512f"), 1.5, Qt.DashLine)
            pen.setCosmetic(True)
            painter.setPen(pen)
            painter.drawLine(QPointF(*self._measured[0]), QPointF(*self._measured[1]))
        if self._cursor is not None and self._snap_kind and self.tool in ("rect", "ellipse", "polygon", "select",
                                                                            "measure"):
            s = 5 * px
            c = self._cursor
            pen = QPen(QColor({"vertex": "#00a050", "edge": "#ff7a00", "grid": "#8890a0"}[self._snap_kind]), 1.5)
            pen.setCosmetic(True)
            painter.setPen(pen)
            painter.setBrush(Qt.NoBrush)
            if self._snap_kind == "vertex":
                painter.drawRect(QRectF(c.x() - s, c.y() - s, 2 * s, 2 * s))
            elif self._snap_kind == "edge":
                painter.drawEllipse(c, s, s)
            elif self.tool != "select":
                painter.drawLine(QPointF(c.x() - s, c.y()), QPointF(c.x() + s, c.y()))
                painter.drawLine(QPointF(c.x(), c.y() - s), QPointF(c.x(), c.y() + s))


class Ruler(QWidget):
    THICK = 22

    def __init__(self, canvas: SheetCanvas, horizontal: bool):
        super().__init__()
        self.canvas = canvas
        self.horizontal = horizontal
        self.cursor_pos = None
        f = QFont()
        f.setPixelSize(10)
        self.setFont(f)
        if horizontal:
            self.setFixedHeight(self.THICK)
        else:
            self.setFixedWidth(self.THICK)
        canvas.viewChanged.connect(self.update)
        canvas.cursorMoved.connect(self._cursor)

    def _cursor(self, x, y, _k):
        self.cursor_pos = (x, y)
        self.update()

    def sizeHint(self):
        return QSize(self.THICK, self.THICK)

    def paintEvent(self, ev):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#f4f5f8"))
        p.setPen(QColor("#9aa3b5"))
        c = self.canvas
        vp = c.viewport()
        a = c.mapToScene(0, 0)
        b = c.mapToScene(vp.width(), vp.height())
        lo, hi = (a.x(), b.x()) if self.horizontal else (min(a.y(), b.y()), max(a.y(), b.y()))
        span = max(hi - lo, 1e-9)
        length = vp.width() if self.horizontal else vp.height()
        step = c.grid_step() * 5
        while span / step * 45 > length:
            step *= 2
        minor = step / 5
        start = math.floor(lo / minor) * minor
        v = start
        while v <= hi:
            if self.horizontal:
                pos = c.mapFromScene(QPointF(v, 0)).x()
            else:
                pos = c.mapFromScene(QPointF(0, v)).y()
            major = abs(v / step - round(v / step)) < 1e-6
            tick = 8 if major else 3
            if self.horizontal:
                p.drawLine(pos, self.THICK - tick, pos, self.THICK)
                if major:
                    p.setPen(QColor("#2b3a55"))
                    p.drawText(pos + 2, 11, _fmt(v))
                    p.setPen(QColor("#9aa3b5"))
            else:
                p.drawLine(self.THICK - tick, pos, self.THICK, pos)
                if major:
                    p.save()
                    p.setPen(QColor("#2b3a55"))
                    p.translate(11, pos - 2)
                    p.rotate(-90)
                    p.drawText(0, 0, _fmt(v))
                    p.restore()
            v += minor
        if self.cursor_pos is not None:
            p.setPen(QPen(QColor("#e0512f"), 1))
            if self.horizontal:
                x = c.mapFromScene(QPointF(self.cursor_pos[0], 0)).x()
                p.drawLine(x, 0, x, self.THICK)
            else:
                y = c.mapFromScene(QPointF(0, self.cursor_pos[1])).y()
                p.drawLine(0, y, self.THICK, y)
        p.setPen(QColor("#c9ced9"))
        if self.horizontal:
            p.drawLine(0, self.THICK - 1, self.width(), self.THICK - 1)
        else:
            p.drawLine(self.THICK - 1, 0, self.THICK - 1, self.height())
        p.end()


def with_rulers(canvas: SheetCanvas) -> QWidget:
    w = QWidget()
    g = QGridLayout(w)
    g.setContentsMargins(0, 0, 0, 0)
    g.setSpacing(0)
    corner = QWidget()
    corner.setFixedSize(Ruler.THICK, Ruler.THICK)
    corner.setStyleSheet("background:#f4f5f8;")
    g.addWidget(corner, 0, 0)
    g.addWidget(Ruler(canvas, True), 0, 1)
    g.addWidget(Ruler(canvas, False), 1, 0)
    g.addWidget(canvas, 1, 1)
    return w


SNAP_LABELS = {"end": "Endpoint", "cross": "Intersection", "mid": "Midpoint", "edge": "Nearest", "vertex": "Endpoint"}


def _draw_snap_marker(painter, c, kind, px):
    """CAD object-snap marker: square = endpoint, X = intersection, triangle = midpoint, circle = on the edge."""
    s = 6 * px
    pen = QPen(QColor({"end": "#00a050", "cross": "#d4007a", "mid": "#1769ff"}.get(kind, "#ff7a00")), 2)
    pen.setCosmetic(True)
    painter.setPen(pen)
    painter.setBrush(Qt.NoBrush)
    if kind == "end":
        painter.drawRect(QRectF(c.x() - s, c.y() - s, 2 * s, 2 * s))
    elif kind == "cross":
        painter.drawLine(QPointF(c.x() - s, c.y() - s), QPointF(c.x() + s, c.y() + s))
        painter.drawLine(QPointF(c.x() - s, c.y() + s), QPointF(c.x() + s, c.y() - s))
    elif kind == "mid":
        path = QPainterPath(QPointF(c.x(), c.y() + s * 1.15))
        path.lineTo(QPointF(c.x() - s, c.y() - s * 0.6))
        path.lineTo(QPointF(c.x() + s, c.y() - s * 0.6))
        path.closeSubpath()
        painter.drawPath(path)
    else:
        painter.drawEllipse(c, s * 0.8, s * 0.8)


def _fmt(v):
    return f"{v:.0f}" if abs(v - round(v)) < 1e-6 else f"{v:g}"


def _project(p, a, b):
    d = b - a
    L2 = float(d @ d)
    t = 0.0 if L2 == 0 else max(0.0, min(1.0, float((p - a) @ d) / L2))
    q = a + t * d
    return q, float(np.hypot(*(p - q)))


def _close(p, q, tol=1e-6):
    return abs(p[0] - q[0]) <= tol and abs(p[1] - q[1]) <= tol


def _chain_loops(segs, tol=1e-6):
    """Join boundary pieces into closed loops of points."""
    if not segs:
        return []
    from collections import defaultdict
    key = lambda p: (round(p[0] / max(tol, 1e-12)), round(p[1] / max(tol, 1e-12)))  # noqa: E731
    adj = defaultdict(list)
    for k, (a, b) in enumerate(segs):
        adj[key(a)].append(k)
        adj[key(b)].append(k)
    used = [False] * len(segs)
    loops = []
    for k0 in range(len(segs)):
        if used[k0]:
            continue
        used[k0] = True
        a, b = segs[k0]
        pts = [tuple(a), tuple(b)]
        cur = b
        while True:
            nxt = next((k for k in adj[key(cur)] if not used[k]), None)
            if nxt is None:
                break
            used[nxt] = True
            p, q = segs[nxt]
            cur = q if key(p) == key(cur) else p
            if key(cur) == key(pts[0]):
                break
            pts.append(tuple(cur))
        if len(pts) >= 3:
            loops.append(pts)
    return loops


def _param(loop, k, pt):
    a = np.array(loop[k], float)
    b = np.array(loop[(k + 1) % len(loop)], float)
    d = b - a
    L2 = float(d @ d)
    return 0.0 if L2 == 0 else float((np.array(pt) - a) @ d) / L2


def _subtract_piece(assignments, p, q, tol=None):
    """Cut the part lying on the straight piece p-q out of every assignment."""
    from ..model import BCAssignment
    p, q = np.array(p, float), np.array(q, float)
    d = q - p
    L = float(np.hypot(*d))
    if L == 0:
        return list(assignments)
    u = d / L
    nrm = np.array([-u[1], u[0]])
    tol = tol if tol is not None else 1e-6 * max(1.0, float(np.abs(np.r_[p, q]).max()))
    out = []
    for a in assignments:
        a1, a2 = np.array(a.p1, float), np.array(a.p2, float)
        if abs((a1 - p) @ nrm) > tol or abs((a2 - p) @ nrm) > tol:
            out.append(a)
            continue
        t1, t2 = sorted(((a1 - p) @ u, (a2 - p) @ u))
        if t2 <= tol or t1 >= L - tol:
            out.append(a)
            continue
        for lo, hi in ((t1, min(t2, 0.0)), (max(t1, L), t2)):
            if hi - lo > tol:
                out.append(BCAssignment(list(map(float, p + lo * u)), list(map(float, p + hi * u)), a.bc, a.tag))
    return out


def _grid_on_edge(q, a, b, g):
    """Round a point on a horizontal or vertical edge to the grid along the edge."""
    q = np.array(q, float)
    if abs(b[0] - a[0]) < 1e-9:
        lo, hi = sorted((a[1], b[1]))
        q[1] = min(max(round(q[1] / g) * g, lo), hi)
    elif abs(b[1] - a[1]) < 1e-9:
        lo, hi = sorted((a[0], b[0]))
        q[0] = min(max(round(q[0] / g) * g, lo), hi)
    return q
