"""Toolbar icons drawn with QPainter, so Blixo ships no image assets."""
from __future__ import annotations

from functools import lru_cache

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap, QPolygonF

INK = QColor("#2b3a55")
ACCENT = QColor("#1f6fd1")
WARM = QColor("#e0512f")
GREEN = QColor("#2e9b4f")


def _pen(color=INK, w=1.6):
    p = QPen(color, w)
    p.setCapStyle(Qt.RoundCap)
    p.setJoinStyle(Qt.RoundJoin)
    return p


def _poly(*pts):
    return QPolygonF([QPointF(x, y) for x, y in pts])


def _draw(name, p: QPainter):  # noqa: C901 - one branch per icon
    if name == "new":
        p.setPen(_pen())
        p.setBrush(QColor("white"))
        p.drawPolygon(_poly((5, 2), (15, 2), (19, 6), (19, 22), (5, 22)))
        p.drawPolyline(_poly((15, 2), (15, 6), (19, 6)))
        p.setPen(_pen(GREEN, 2))
        p.drawLine(QPointF(9, 14), QPointF(15, 14))
        p.drawLine(QPointF(12, 11), QPointF(12, 17))
    elif name == "open":
        p.setPen(_pen())
        p.setBrush(QColor("#f5c862"))
        p.drawPolygon(_poly((2, 6), (9, 6), (11, 8), (21, 8), (21, 20), (2, 20)))
        p.setBrush(QColor("#f9dc8f"))
        p.drawPolygon(_poly((4, 11), (23, 11), (21, 20), (2, 20)))
    elif name == "save":
        p.setPen(_pen())
        p.setBrush(ACCENT)
        p.drawRoundedRect(QRectF(3, 3, 18, 18), 2, 2)
        p.setBrush(QColor("white"))
        p.drawRect(QRectF(7, 3, 10, 6))
        p.drawRect(QRectF(6, 13, 12, 8))
    elif name == "saveas":
        _draw("save", p)
        p.setPen(_pen(WARM, 2))
        p.drawLine(QPointF(14, 22), QPointF(22, 14))
    elif name == "import":
        p.setPen(_pen())
        p.setBrush(QColor("white"))
        p.drawPolygon(_poly((9, 2), (19, 2), (22, 5), (22, 22), (9, 22)))
        p.setPen(_pen(ACCENT, 2))
        p.drawLine(QPointF(2, 12), QPointF(14, 12))
        p.drawPolyline(_poly((10, 8), (14, 12), (10, 16)))
        f = p.font()
        f.setPixelSize(6)
        f.setBold(True)
        p.setFont(f)
        p.setPen(INK)
        p.drawText(QRectF(10, 15, 12, 7), Qt.AlignCenter, "DXF")
    elif name == "report":
        p.setPen(_pen())
        p.setBrush(QColor("white"))
        p.drawRect(QRectF(5, 2, 14, 20))
        p.setBrush(WARM)
        p.drawRect(QRectF(8, 13, 3, 6))
        p.setBrush(ACCENT)
        p.drawRect(QRectF(12, 9, 3, 10))
        p.drawLine(QPointF(8, 6), QPointF(16, 6))
    elif name == "cut":
        p.setPen(_pen())
        p.drawEllipse(QPointF(7, 18), 3, 3)
        p.drawEllipse(QPointF(17, 18), 3, 3)
        p.drawLine(QPointF(9, 16), QPointF(17, 3))
        p.drawLine(QPointF(15, 16), QPointF(7, 3))
    elif name == "copy":
        p.setPen(_pen())
        p.setBrush(QColor("white"))
        p.drawRect(QRectF(3, 3, 12, 14))
        p.drawRect(QRectF(9, 7, 12, 14))
    elif name == "paste":
        p.setPen(_pen())
        p.setBrush(QColor("#d9b98a"))
        p.drawRoundedRect(QRectF(4, 4, 14, 18), 2, 2)
        p.setBrush(QColor("white"))
        p.drawRect(QRectF(10, 9, 11, 13))
        p.setBrush(INK)
        p.drawRect(QRectF(8, 2, 6, 4))
    elif name in ("undo", "redo"):
        p.setPen(_pen(INK, 2))
        path = QPainterPath(QPointF(6, 10))
        path.cubicTo(QPointF(10, 4), QPointF(20, 6), QPointF(19, 15))
        if name == "redo":
            p.translate(24, 0)
            p.scale(-1, 1)
        p.drawPath(path)
        p.drawPolyline(_poly((5, 4), (6, 10), (12, 11)))
    elif name == "calculate":
        p.setPen(Qt.NoPen)
        p.setBrush(GREEN)
        p.drawPolygon(_poly((6, 3), (21, 12), (6, 21)))
    elif name == "settings":
        p.setPen(_pen(INK, 2.2))
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(QPointF(12, 12), 5.5, 5.5)
        for k in range(8):
            p.save()
            p.translate(12, 12)
            p.rotate(k * 45)
            p.drawLine(QPointF(0, 6.5), QPointF(0, 9.5))
            p.restore()
        p.drawEllipse(QPointF(12, 12), 1.5, 1.5)
    elif name == "check":
        p.setPen(_pen(GREEN, 2.6))
        p.drawPolyline(_poly((4, 13), (10, 19), (20, 5)))
    elif name == "zoomfit":
        p.setPen(_pen())
        for (x, y, dx, dy) in ((3, 3, 1, 1), (21, 3, -1, 1), (3, 21, 1, -1), (21, 21, -1, -1)):
            p.drawLine(QPointF(x, y), QPointF(x + 5 * dx, y))
            p.drawLine(QPointF(x, y), QPointF(x, y + 5 * dy))
        p.setBrush(QColor("#cfe0f7"))
        p.drawRect(QRectF(8, 8, 8, 8))
    elif name in ("zoomin", "zoomout"):
        p.setPen(_pen(INK, 2))
        p.drawEllipse(QPointF(10, 10), 6, 6)
        p.drawLine(QPointF(14.5, 14.5), QPointF(21, 21))
        p.drawLine(QPointF(7, 10), QPointF(13, 10))
        if name == "zoomin":
            p.drawLine(QPointF(10, 7), QPointF(10, 13))
    elif name == "select":
        p.setPen(_pen(INK, 1.2))
        p.setBrush(INK)
        p.drawPolygon(_poly((6, 3), (6, 19), (10, 15), (13, 21), (15.5, 20), (12.5, 14), (18, 14)))
    elif name == "polygon":
        p.setPen(_pen(INK, 1.6))
        p.setBrush(QColor("#cfe0f7"))
        poly = _poly((4, 18), (7, 5), (16, 3), (21, 12), (14, 21))
        p.drawPolygon(poly)
        p.setBrush(QColor("white"))
        for q in poly:
            p.drawRect(QRectF(q.x() - 1.6, q.y() - 1.6, 3.2, 3.2))
    elif name == "rect":
        p.setPen(_pen(INK, 1.6))
        p.setBrush(QColor("#cfe0f7"))
        p.drawRect(QRectF(3, 6, 18, 12))
    elif name == "fill":
        p.setPen(_pen(INK, 1.4))
        p.setBrush(QColor("white"))
        p.save()
        p.translate(10, 13)
        p.rotate(-35)
        p.drawRect(QRectF(-5, -6, 10, 11))
        p.restore()
        p.setPen(Qt.NoPen)
        p.setBrush(ACCENT)
        path = QPainterPath(QPointF(19, 12))
        path.cubicTo(QPointF(22, 17), QPointF(22, 20), QPointF(19, 20))
        path.cubicTo(QPointF(16, 20), QPointF(16, 17), QPointF(19, 12))
        p.drawPath(path)
    elif name == "paint":
        p.setPen(_pen(INK, 1.4))
        p.setBrush(QColor("#b07b40"))
        p.drawPolygon(_poly((14, 2), (20, 8), (12, 15), (8, 11)))
        p.setBrush(WARM)
        p.drawPolygon(_poly((8, 11), (12, 15), (8, 21), (2, 22), (4, 15)))
    elif name == "boundary":
        p.setPen(_pen(INK, 1))
        p.setBrush(QColor("#e6e6e6"))
        p.drawRect(QRectF(5, 5, 14, 14))
        p.setPen(_pen(WARM, 3))
        p.drawLine(QPointF(5, 5), QPointF(5, 19))
        p.setPen(_pen(ACCENT, 3))
        p.drawLine(QPointF(19, 5), QPointF(19, 19))
    elif name == "delete":
        p.setPen(_pen(WARM, 2.4))
        p.drawLine(QPointF(6, 6), QPointF(18, 18))
        p.drawLine(QPointF(18, 6), QPointF(6, 18))
    elif name in ("mirrorh", "mirrorv"):
        if name == "mirrorv":
            p.translate(12, 12)
            p.rotate(90)
            p.translate(-12, -12)
        p.setPen(_pen(INK, 1.2))
        p.setBrush(INK)
        p.drawPolygon(_poly((10, 5), (10, 19), (3, 19)))
        p.setBrush(QColor("white"))
        p.drawPolygon(_poly((14, 5), (14, 19), (21, 19)))
        p.setPen(QPen(ACCENT, 1.2, Qt.DashLine))
        p.drawLine(QPointF(12, 2), QPointF(12, 22))
    elif name == "rotate":
        p.setPen(_pen(INK, 2))
        p.drawArc(QRectF(4, 4, 16, 16), 30 * 16, 280 * 16)
        p.setBrush(INK)
        p.drawPolygon(_poly((17, 2), (21, 8), (14, 8)))
    elif name in ("front", "back"):
        p.setPen(_pen(INK, 1.2))
        a, b = (QColor("white"), ACCENT) if name == "front" else (ACCENT, QColor("white"))
        p.setBrush(a)
        p.drawRect(QRectF(3, 3, 12, 12))
        p.setBrush(b)
        p.drawRect(QRectF(9, 9, 12, 12))
    elif name == "convert":
        p.setPen(_pen(INK, 1.2))
        p.setBrush(Qt.NoBrush)
        p.drawRect(QRectF(2, 4, 9, 9))
        p.setBrush(QColor("#9fc3ef"))
        p.drawRect(QRectF(13, 11, 9, 9))
        p.setPen(_pen(GREEN, 2))
        p.drawLine(QPointF(8, 17), QPointF(12, 17))
        p.drawPolyline(_poly((10, 15), (12, 17), (10, 19)))
    elif name == "template":
        p.setPen(_pen())
        p.setBrush(QColor("white"))
        p.drawRect(QRectF(4, 2, 16, 20))
        p.setBrush(QColor("#cfe0f7"))
        p.drawRect(QRectF(7, 5, 10, 4))
        p.drawLine(QPointF(7, 13), QPointF(17, 13))
        p.drawLine(QPointF(7, 17), QPointF(14, 17))
    elif name == "layers":
        p.setPen(_pen(INK, 1.2))
        for k, c in enumerate(("#9fc3ef", "#f5c862", "#e88c6f")):
            p.setBrush(QColor(c))
            y = 14 - k * 4
            p.drawPolygon(_poly((12, y - 4), (21, y), (12, y + 4), (3, y)))
    elif name == "ellipse":
        p.setPen(_pen(INK, 1.6))
        p.setBrush(QColor("#cfe0f7"))
        p.drawEllipse(QRectF(3, 6, 18, 12))
    elif name == "erase":
        p.setPen(_pen(INK, 1.3))
        p.setBrush(QColor("#f3a5b5"))
        p.drawPolygon(_poly((9, 19), (3, 13), (12, 4), (20, 12), (13, 19)))
        p.setBrush(QColor("white"))
        p.drawPolygon(_poly((9, 19), (3, 13), (7, 9), (14, 16), (11, 19)))
        p.drawLine(QPointF(9, 20), QPointF(21, 20))
    elif name == "measure":
        p.setPen(_pen(INK, 1.6))
        p.drawLine(QPointF(3, 12), QPointF(21, 12))
        p.drawLine(QPointF(3, 7), QPointF(3, 17))
        p.drawLine(QPointF(21, 7), QPointF(21, 17))
        p.drawPolyline(_poly((7, 9), (4, 12), (7, 15)))
        p.drawPolyline(_poly((17, 9), (20, 12), (17, 15)))
    elif name == "cavity":
        p.setPen(_pen(INK, 1.3))
        p.setBrush(QColor("white"))
        p.drawRect(QRectF(3, 5, 18, 14))
        p.setPen(_pen(ACCENT, 1.4))
        for y in (9, 12, 15):
            path = QPainterPath(QPointF(6, y))
            path.cubicTo(QPointF(9, y - 2), QPointF(12, y + 2), QPointF(18, y))
            p.drawPath(path)
    elif name == "edit":
        p.setPen(_pen(INK, 1.3))
        p.setBrush(QColor("#f5c862"))
        p.drawPolygon(_poly((4, 20), (5, 15), (16, 4), (20, 8), (9, 19)))
        p.drawLine(QPointF(14, 6), QPointF(18, 10))
    elif name == "document":
        p.setPen(_pen(INK, 1.2))
        p.setBrush(QColor("white"))
        p.drawPolygon(_poly((6, 3), (15, 3), (19, 7), (19, 21), (6, 21)))
        p.drawLine(QPointF(9, 11), QPointF(16, 11))
        p.drawLine(QPointF(9, 15), QPointF(16, 15))
    else:
        p.setPen(_pen())
        p.drawRect(QRectF(4, 4, 16, 16))


@lru_cache(maxsize=None)
def icon(name: str) -> QIcon:
    ic = QIcon()
    for size in (24, 48):
        pm = QPixmap(size, size)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        p.scale(size / 24, size / 24)
        _draw(name, p)
        p.end()
        ic.addPixmap(pm)
    return ic


def swatch(color, size=14, outline="#555"):
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setPen(QPen(QColor(outline)))
    p.setBrush(QBrush(QColor(color)))
    p.drawRect(0, 0, size - 1, size - 1)
    p.end()
    return QIcon(pm)
