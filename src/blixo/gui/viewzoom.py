"""Mouse-wheel zoom that keeps the point under the cursor in place.

QGraphicsView's own AnchorUnderMouse only works while the scroll bars have room
to move. With a huge scene rectangle the scroll range overflows at high zoom,
and with a tight one the view snaps to the centre when zooming out, so the
drawing seems to run away from the cursor. Here the view's scene rectangle is
fitted around the drawing and the area the zoom will show, and the anchor is
put back under the cursor by moving the scroll bars.
"""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF
from PySide6.QtWidgets import QGraphicsView

ZOOM_MIN, ZOOM_MAX = 0.5, 500000.0  # percent; 100 % = 1 mm as 3.78 px
PX_PER_MM = 3.7795


def wheel_factor(ev, step=1.2):
    """Zoom factor for a wheel event; follows the size of touchpad and smooth-wheel steps."""
    d = ev.angleDelta().y()
    if not d:
        d = ev.pixelDelta().y()
    if not d:
        return 1.0
    f = step ** (d / 120.0)
    return min(max(f, 0.5), 2.0)


def zoom_view(view: QGraphicsView, f: float, pos=None, base: QRectF | None = None) -> float:
    """Scale the view by f around the viewport point pos (default: the centre).

    base is the area that must stay reachable by scrolling (the drawing or the
    page). Returns the factor actually used.
    """
    cur = abs(view.transform().m11()) / PX_PER_MM * 100
    f = min(max(f, ZOOM_MIN / max(cur, 1e-9)), ZOOM_MAX / max(cur, 1e-9))
    if abs(f - 1.0) < 1e-9:
        return 1.0
    vr = view.viewport().rect()
    vp = QPointF(pos) if pos is not None else QPointF(vr.center())
    anchor = view.mapToScene(vp.toPoint())
    vis = view.mapToScene(vr).boundingRect()
    # what will be visible after the zoom, kept around the anchor
    nv = QRectF(anchor.x() + (vis.left() - anchor.x()) / f, anchor.y() + (vis.top() - anchor.y()) / f,
                vis.width() / f, vis.height() / f)
    rect = _around(vis).united(_around(nv))
    if base is not None and base.isValid():
        rect = rect.united(base)
    view.setSceneRect(rect)
    old = view.transformationAnchor()
    view.setTransformationAnchor(QGraphicsView.NoAnchor)
    view.scale(f, f)
    view.setTransformationAnchor(old)
    # move the anchor back under the cursor
    off = view.mapFromScene(anchor) - vp.toPoint()
    h, v = view.horizontalScrollBar(), view.verticalScrollBar()
    h.setValue(h.value() + off.x())
    v.setValue(v.value() + off.y())
    return f


def _around(r: QRectF) -> QRectF:
    """r with one screen of room on every side, so the view can be panned."""
    return r.adjusted(-r.width(), -r.height(), r.width(), r.height())


def settle_scene_rect(view: QGraphicsView, base: QRectF | None = None):
    """Scene rectangle for scrolling: the drawing with a margin, plus room around what is on screen now."""
    vis = view.mapToScene(view.viewport().rect()).boundingRect()
    rect = _around(vis)
    if base is not None and base.isValid():
        rect = rect.united(base)
    view.setSceneRect(rect)
