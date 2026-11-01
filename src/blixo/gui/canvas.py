"""Drawing sheets: the model canvas, the import (CAD) canvas and rulers.

Coordinates are millimetres with y pointing up.
"""
from __future__ import annotations

import math

import numpy as np
from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import QApplication, QGraphicsScene, QGraphicsView, QGridLayout, QWidget

from ..geometry import boundary_segments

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
        self.scale(s / cur, s / cur)
        self.viewChanged.emit()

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
            self.centerOn((x0 + x1) / 2, (y0 + y1) / 2)
        self.viewChanged.emit()

    def zoom_by(self, f):
        self.scale(f, f)
        self.viewChanged.emit()

    # -------------------------------------------------------------- events
    def scrollContentsBy(self, dx, dy):
        super().scrollContentsBy(dx, dy)
        self.viewChanged.emit()

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        self.viewChanged.emit()

    def wheelEvent(self, ev):
        self.zoom_by(1.2 if ev.angleDelta().y() > 0 else 1 / 1.2)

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


class ModelCanvas(SheetCanvas):
    changed = Signal(str)  # description of the edit, for undo
    selectionChanged = Signal(object)  # list of region indices

    TOOLS = ("select", "rect", "ellipse", "polygon", "fill", "paint", "cavity", "erase", "measure", "boundary")

    def __init__(self, parent=None):
        super().__init__(parent)
        self.tool = "select"
        self.selected = []
        self.snap_grid = True
        self.snap_objects = True
        self.current_material = None
        self.current_bc = None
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

    # ---------------------------------------------------------------- setup
    def set_project(self, project):
        self.selected = []
        self._draft = []
        self._faces = None
        super().set_project(project)

    def invalidate_faces(self):
        self._faces = None

    def set_tool(self, tool):
        if self.import_mode and tool not in ("select", "fill", "paint", "cavity", "erase", "measure"):
            tool = "select"
        self.tool = tool
        self._draft = []
        self._hover_seg = None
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
            "paint": "Click a region to give it the current material.",
            "boundary": "Click outer edges to apply the selected boundary condition; right-click makes an "
                        "edge adiabatic.",
        }
        self.message.emit(hints.get(tool, ""))
        self.refresh()

    def refresh(self):
        self._bsegs = boundary_segments(self.project) if (self.project and self.project.regions) else []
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
        if self._start_pan(ev):
            return
        sp = self.mapToScene(ev.position().toPoint())
        p, _ = self.snap(sp)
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
            k = self._segment_at(sp)
            if k is not None:
                self.assign_segment(k, None if ev.button() == Qt.RightButton else self.current_bc)
        self.viewport().update()

    def mouseDoubleClickEvent(self, ev):
        if self.tool == "polygon":
            self.finish_polygon()

    def mouseMoveEvent(self, ev):
        if self._do_pan(ev):
            return
        sp = self.mapToScene(ev.position().toPoint())
        p, kind = self.snap(sp) if self.tool in ("select", "rect", "ellipse", "polygon", "measure") else (sp, "")
        self._cursor, self._snap_kind = p, kind
        if self.tool == "boundary":
            self._hover_seg = self._segment_at(sp)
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

    def keyPressEvent(self, ev):
        k = ev.key()
        if k == Qt.Key_Escape:
            self._draft = []
            self._drag = None
        elif k in (Qt.Key_Return, Qt.Key_Enter) and self.tool == "polygon":
            self.finish_polygon()
        elif k in (Qt.Key_Delete, Qt.Key_Backspace) and self.tool == "select":
            self.delete_selected()
        else:
            super().keyPressEvent(ev)
        self.viewport().update()

    # -------------------------------------------------------------- editing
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
        self.project.assignments = [
            asg for asg in self.project.assignments
            if not ((_close(asg.p1, a) and _close(asg.p2, b)) or (_close(asg.p1, b) and _close(asg.p2, a)))]
        if bc_name is None:
            bc_name = next((n for n, bc in self.project.boundary_conditions.items() if bc.kind == "adiabatic"), None)
        if bc_name is not None:
            self.project.assign(a, b, bc_name, self.current_tag)
        self.refresh()
        self.changed.emit("Boundary condition")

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
        for k, (a, b) in enumerate([] if self.import_mode else self._bsegs):
            idx = self.segment_assignment(a, b)
            bc = self.project.boundary_conditions.get(self.project.assignments[idx].bc) if idx is not None else None
            if bc is None or bc.kind == "adiabatic":
                if self.tool != "boundary":
                    continue
                pen = QPen(QColor("#9aa0aa"), 2, Qt.DashLine)
            else:
                pen = QPen(QColor(bc.color), 4)
            if k == self._hover_seg:
                pen = QPen(QColor("#ff9d00"), 6)
            pen.setCosmetic(True)
            painter.setPen(pen)
            painter.drawLine(QPointF(*a), QPointF(*b))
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
