"""Interactive drawing canvas for cross-sections (coordinates in mm, y up)."""
from __future__ import annotations

import math

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import QGraphicsScene, QGraphicsView

from ..geometry import boundary_segments

SNAP_PX = 9
HANDLE_PX = 6


class ModelCanvas(QGraphicsView):
    changed = Signal(str)  # description of the edit, for undo
    selectionChanged = Signal(object)  # list of region indices
    cursorMoved = Signal(float, float, str)
    message = Signal(str)

    TOOLS = ("select", "rect", "polygon", "boundary")

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setScene(QGraphicsScene(self))
        self.setRenderHint(QPainter.Antialiasing)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.setViewportUpdateMode(QGraphicsView.FullViewportUpdate)
        self.setMouseTracking(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scale(4, -4)
        self.project = None
        self.tool = "select"
        self.selected = []
        self.snap_grid = True
        self.snap_objects = True
        self.show_grid = True
        self.current_material = None
        self.current_bc = None
        self.current_tag = ""
        self._drag = None
        self._draft = []  # points of polygon/rect in progress
        self._cursor = None
        self._snap_kind = ""
        self._pan = None
        self._bsegs = []
        self._hover_seg = None
        self.scene().setSceneRect(QRectF(-1e6, -1e6, 2e6, 2e6))

    # ------------------------------------------------------------------ setup
    def set_project(self, project):
        self.project = project
        self.selected = []
        self._draft = []
        self.refresh()

    def set_tool(self, tool):
        self.tool = tool
        self._draft = []
        self._hover_seg = None
        self.setCursor(Qt.CrossCursor if tool != "select" else Qt.ArrowCursor)
        hints = {
            "select": "Click to select, drag to move, drag a corner to reshape. Delete removes.",
            "rect": "Click two opposite corners. Type exact coordinates in the box below.",
            "polygon": "Click the corners; double-click or Enter closes the shape, Esc cancels.",
            "boundary": "Click boundary edges to apply the selected boundary condition. "
                        "Right-click sets an edge back to adiabatic.",
        }
        self.message.emit(hints.get(tool, ""))
        self.refresh()

    def refresh(self):
        self._bsegs = boundary_segments(self.project) if (self.project and self.project.regions) else []
        self.viewport().update()

    # ------------------------------------------------------------ geometry
    def px(self):
        """Size of one screen pixel in mm."""
        return 1.0 / max(abs(self.transform().m11()), 1e-12)

    def grid_step(self):
        target = 14 * self.px()
        mag = 10 ** math.floor(math.log10(target))
        for m in (1, 2, 5, 10):
            if m * mag >= target:
                return m * mag
        return 10 * mag

    def zoom_fit(self):
        if not self.project or not self.project.regions:
            self.resetTransform()
            self.scale(4, -4)
            self.centerOn(0, 0)
            return
        pts = np.array([p for r in self.project.regions for p in r.points], float)
        x0, y0 = pts.min(0)
        x1, y1 = pts.max(0)
        w, h = max(x1 - x0, 1e-3), max(y1 - y0, 1e-3)
        vw, vh = self.viewport().width(), self.viewport().height()
        s = 0.85 * min(vw / w, vh / h)
        self.resetTransform()
        self.scale(s, -s)
        self.centerOn((x0 + x1) / 2, (y0 + y1) / 2)

    def region_at(self, p):
        if not self.project:
            return None
        for i in range(len(self.project.regions) - 1, -1, -1):
            poly = QPolygonF([QPointF(x, y) for x, y in self.project.regions[i].points])
            if poly.containsPoint(p, Qt.OddEvenFill):
                return i
        return None

    def snap(self, p: QPointF):
        tol = SNAP_PX * self.px()
        if self.snap_objects and self.project:
            best, bd = None, tol
            for r in self.project.regions:
                for x, y in r.points:
                    d = math.hypot(x - p.x(), y - p.y())
                    if d < bd:
                        best, bd = QPointF(x, y), d
            if best is not None:
                return best, "vertex"
            for r in self.project.regions:
                pts = r.points
                for k in range(len(pts)):
                    a = np.array(pts[k], float)
                    b = np.array(pts[(k + 1) % len(pts)], float)
                    q, d = _project(np.array([p.x(), p.y()]), a, b)
                    if d < bd:
                        best, bd = QPointF(*q), d
            if best is not None:
                return best, "edge"
        if self.snap_grid:
            g = self.grid_step()
            return QPointF(round(p.x() / g) * g, round(p.y() / g) * g), "grid"
        return p, ""

    # --------------------------------------------------------------- events
    def wheelEvent(self, ev):
        f = 1.2 if ev.angleDelta().y() > 0 else 1 / 1.2
        self.scale(f, f)
        self.viewport().update()

    def mousePressEvent(self, ev):
        sp = self.mapToScene(ev.position().toPoint())
        if ev.button() == Qt.MiddleButton or (ev.button() == Qt.LeftButton and ev.modifiers() & Qt.AltModifier):
            self._pan = ev.position()
            self.setCursor(Qt.ClosedHandCursor)
            return
        p, _ = self.snap(sp)
        if self.tool == "select" and ev.button() == Qt.LeftButton:
            self._press_select(sp, p, ev)
        elif self.tool == "rect" and ev.button() == Qt.LeftButton:
            self.add_point(p)
        elif self.tool == "polygon":
            if ev.button() == Qt.LeftButton:
                self.add_point(p)
            elif ev.button() == Qt.RightButton:
                self.finish_polygon()
        elif self.tool == "boundary":
            k = self._segment_at(sp)
            if k is not None:
                self.assign_segment(k, None if ev.button() == Qt.RightButton else self.current_bc)
        self.viewport().update()

    def mouseDoubleClickEvent(self, ev):
        if self.tool == "polygon":
            self.finish_polygon()
        elif self.tool == "select":
            super().mouseDoubleClickEvent(ev)

    def mouseMoveEvent(self, ev):
        if self._pan is not None:
            d = ev.position() - self._pan
            self._pan = ev.position()
            self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() - int(d.x()))
            self.verticalScrollBar().setValue(self.verticalScrollBar().value() - int(d.y()))
            self.viewport().update()
            return
        sp = self.mapToScene(ev.position().toPoint())
        p, kind = self.snap(sp)
        self._cursor, self._snap_kind = p, kind
        if self.tool == "boundary":
            self._hover_seg = self._segment_at(sp)
        if self._drag:
            self._move_drag(p)
        self.cursorMoved.emit(p.x(), p.y(), kind)
        self.viewport().update()

    def mouseReleaseEvent(self, ev):
        if self._pan is not None:
            self._pan = None
            self.set_tool(self.tool)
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

    # ------------------------------------------------------------- editing
    def add_point(self, p: QPointF):
        """Add a point to the shape being drawn (also used by typed input)."""
        if self.tool == "rect":
            self._draft.append((p.x(), p.y()))
            if len(self._draft) == 2:
                (x0, y0), (x1, y1) = self._draft
                self._draft = []
                if abs(x1 - x0) > 1e-9 and abs(y1 - y0) > 1e-9:
                    self._new_region([(min(x0, x1), min(y0, y1)), (max(x0, x1), min(y0, y1)),
                                      (max(x0, x1), max(y0, y1)), (min(x0, x1), max(y0, y1))])
        elif self.tool == "polygon":
            pt = (p.x(), p.y())
            if self._draft and len(self._draft) >= 3 and math.hypot(pt[0] - self._draft[0][0],
                                                                      pt[1] - self._draft[0][1]) < 1e-9:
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

    def _new_region(self, pts):
        if not self.current_material:
            self.message.emit("Choose a material in the library first.")
            return
        self.project.add_region(self.current_material, pts)
        self.selected = [len(self.project.regions) - 1]
        self.refresh()
        self.changed.emit("Draw region")
        self.selectionChanged.emit(self.selected)

    def delete_selected(self):
        if not self.selected:
            return
        for i in sorted(self.selected, reverse=True):
            del self.project.regions[i]
        self.selected = []
        self.refresh()
        self.changed.emit("Delete")
        self.selectionChanged.emit(self.selected)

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
                          "orig": {i: [list(q) for q in self.project.regions[i].points] for i in self.selected}}
        self.selectionChanged.emit(self.selected)

    def _move_drag(self, p):
        d = self._drag
        if d["kind"] == "vertex":
            self.project.regions[d["region"]].points[d["vertex"]] = [p.x(), p.y()]
        else:
            dx, dy = p.x() - d["start"][0], p.y() - d["start"][1]
            for i, pts in d["orig"].items():
                self.project.regions[i].points = [[x + dx, y + dy] for x, y in pts]
        d["moved"] = True
        self.refresh()

    # ------------------------------------------------------------ boundary
    def _segment_at(self, sp):
        tol = 6 * self.px()
        best, bd = None, tol
        for k, (a, b) in enumerate(self._bsegs):
            _, d = _project(np.array([sp.x(), sp.y()]), np.array(a), np.array(b))
            if d < bd:
                best, bd = k, d
        return best

    def segment_assignment(self, a, b):
        """Assignment index covering segment ab (last one wins), or None."""
        tol = 1e-6 * max(1.0, abs(a[0]) + abs(a[1]) + abs(b[0]) + abs(b[1]))
        found = None
        for k, asg in enumerate(self.project.assignments):
            p1, p2 = np.array(asg.p1), np.array(asg.p2)
            if _project(np.array(a), p1, p2)[1] <= tol and _project(np.array(b), p1, p2)[1] <= tol:
                found = k
        return found

    def assign_segment(self, k, bc_name):
        a, b = self._bsegs[k]
        # remove assignments that exactly cover this piece, then add the new one
        keep = []
        for asg in self.project.assignments:
            same = (_close(asg.p1, a) and _close(asg.p2, b)) or (_close(asg.p1, b) and _close(asg.p2, a))
            if not same:
                keep.append(asg)
        self.project.assignments = keep
        if bc_name is None:
            bc_name = next((n for n, bc in self.project.boundary_conditions.items() if bc.kind == "adiabatic"), None)
            if bc_name is None:
                self.refresh()
                self.changed.emit("Boundary condition")
                return
        self.project.assign(a, b, bc_name, self.current_tag)
        self.refresh()
        self.changed.emit("Boundary condition")

    # ------------------------------------------------------------- painting
    def drawBackground(self, painter, rect):
        painter.fillRect(rect, QColor("#fbfbfd"))
        if not self.show_grid:
            return
        g = self.grid_step()
        major = g * 5
        pen_minor = QPen(QColor("#eceef3"), 0)
        pen_major = QPen(QColor("#d9dce5"), 0)
        pen_axis = QPen(QColor("#b7bccb"), 0)
        x0 = math.floor(rect.left() / g) * g
        y0 = math.floor(rect.top() / g) * g
        lines_minor, lines_major = [], []
        x = x0
        while x <= rect.right():
            (lines_major if abs(x / major - round(x / major)) < 1e-6 else lines_minor).append(
                ((x, rect.top()), (x, rect.bottom())))
            x += g
        y = y0
        while y <= rect.bottom():
            (lines_major if abs(y / major - round(y / major)) < 1e-6 else lines_minor).append(
                ((rect.left(), y), (rect.right(), y)))
            y += g
        for pen, lines in ((pen_minor, lines_minor), (pen_major, lines_major)):
            painter.setPen(pen)
            for (ax, ay), (bx, by) in lines:
                painter.drawLine(QPointF(ax, ay), QPointF(bx, by))
        painter.setPen(pen_axis)
        painter.drawLine(QPointF(rect.left(), 0), QPointF(rect.right(), 0))
        painter.drawLine(QPointF(0, rect.top()), QPointF(0, rect.bottom()))

    def drawForeground(self, painter, rect):
        if not self.project:
            return
        px = self.px()
        # regions
        for i, r in enumerate(self.project.regions):
            m = self.project.materials.get(r.material)
            color = QColor(m.color if m else "#cccccc")
            poly = QPolygonF([QPointF(x, y) for x, y in r.points])
            painter.setBrush(QBrush(color))
            painter.setPen(QPen(QColor("#30343c"), 0))
            painter.drawPolygon(poly)
            if m is not None and m.kind == "cavity":
                painter.setBrush(QBrush(QColor("#7fb2e6"), Qt.BDiagPattern))
                painter.drawPolygon(poly)
        # boundary conditions
        for k, (a, b) in enumerate(self._bsegs):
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
        # selection
        sel_pen = QPen(QColor("#1769ff"), 2)
        sel_pen.setCosmetic(True)
        for i in self.selected:
            if i >= len(self.project.regions):
                continue
            r = self.project.regions[i]
            painter.setPen(sel_pen)
            painter.setBrush(Qt.NoBrush)
            painter.drawPolygon(QPolygonF([QPointF(x, y) for x, y in r.points]))
            painter.setBrush(QBrush(QColor("white")))
            h = HANDLE_PX * px
            for x, y in r.points:
                painter.drawRect(QRectF(x - h / 2, y - h / 2, h, h))
        # draft shape
        if self._draft:
            pen = QPen(QColor("#e0007a"), 2, Qt.DashLine)
            pen.setCosmetic(True)
            painter.setPen(pen)
            painter.setBrush(Qt.NoBrush)
            pts = list(self._draft) + ([(self._cursor.x(), self._cursor.y())] if self._cursor else [])
            if self.tool == "rect" and len(pts) == 2:
                (x0, y0), (x1, y1) = pts
                painter.drawRect(QRectF(QPointF(x0, y0), QPointF(x1, y1)).normalized())
            else:
                path = QPainterPath(QPointF(*pts[0]))
                for q in pts[1:]:
                    path.lineTo(QPointF(*q))
                painter.drawPath(path)
        # snap marker
        if self._cursor is not None and self.tool in ("rect", "polygon", "select") and self._snap_kind:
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


def _project(p, a, b):
    d = b - a
    L2 = float(d @ d)
    t = 0.0 if L2 == 0 else max(0.0, min(1.0, float((p - a) @ d) / L2))
    q = a + t * d
    return q, float(np.hypot(*(p - q)))


def _close(p, q, tol=1e-6):
    return abs(p[0] - q[0]) <= tol and abs(p[1] - q[1]) <= tol
