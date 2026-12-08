"""Report sheets: editable A4 pages with result objects, tables, labels and drawings.

The master page is drawn under every report page. Objects can be moved,
resized and deleted; the same painting code draws the screen and the printout.
"""
from __future__ import annotations

import base64
import datetime as _dt
import io
import json

import numpy as np
from PySide6.QtCore import QByteArray, QPointF, QRectF, QSizeF, Qt, Signal
from PySide6.QtGui import (QBrush, QColor, QFont, QFontMetricsF, QImage, QLinearGradient, QPainter, QPen,
                           QTransform)
from PySide6.QtWidgets import QGraphicsItem, QGraphicsObject, QGraphicsScene, QGraphicsView

from .. import __version__
from .viewzoom import wheel_factor, zoom_view
from ..reports import PAGE_H, PAGE_W, VALUE_KINDS, item as new_item, result_item

PT = 0.3528  # mm per typographic point
HANDLE = 2.5  # mm


class ReportContext:
    """What the report objects need to paint themselves."""

    def __init__(self, project=None, res=None, calc_project=None, page=1, pages=1):
        self.project = project
        self.res = res
        self.calc_project = calc_project if res is not None else project
        self.page = page
        self.pages = pages
        self._frame = None
        self._frame_done = False
        self._uvalues = {}

    @property
    def frame(self):
        if not self._frame_done:
            self._frame_done = True
            if self.res is not None:
                from ..frame import frame_u_value
                p = self.calc_project
                p.frame = self.project.frame  # the Frame Materials choice may change after calculating
                try:
                    self._frame = frame_u_value(p, self.res)
                except Exception:  # noqa: BLE001
                    self._frame = None
        return self._frame

    def u_value(self, spec=None):
        """The U-value of a report object's own calculation settings (None: the project's)."""
        if spec is None:
            return self.frame
        if self.res is None:
            return None
        key = json.dumps(spec, sort_keys=True, default=str)
        if key not in self._uvalues:
            from ..frame import frame_u_value
            try:
                self._uvalues[key] = frame_u_value(self.calc_project, self.res, spec)
            except Exception:  # noqa: BLE001
                self._uvalues[key] = None
        return self._uvalues[key]


# ------------------------------------------------------------------ painting helpers
def _font(size_pt=9, bold=False):
    f = QFont("DejaVu Sans")
    f.setStyleHint(QFont.SansSerif)
    f.setPixelSize(max(1, int(round(size_pt * PT * 10))))
    f.setBold(bold)
    return f


class _Tenth:
    """Paint in 0.1 mm units so pixel-size fonts work at any scale."""

    def __init__(self, painter):
        self.p = painter

    def __enter__(self):
        self.p.save()
        self.p.scale(0.1, 0.1)
        return self.p

    def __exit__(self, *a):
        self.p.restore()


def _r10(rect):
    return QRectF(rect.x() * 10, rect.y() * 10, rect.width() * 10, rect.height() * 10)


def _text(painter, rect, text, size=9, bold=False, align=Qt.AlignLeft | Qt.AlignVCenter, color="#111"):
    with _Tenth(painter) as p:
        p.setFont(_font(size, bold))
        p.setPen(QColor(color))
        p.drawText(_r10(rect), int(align) | Qt.TextWordWrap, text)


def _fill_placeholders(text, ctx):
    p = ctx.project
    vals = {"project": (p.name if p else "") or "Untitled", "date": f"{_dt.date.today():%d.%m.%Y}",
            "page": str(ctx.page), "pages": str(ctx.pages), "author": (p.author if p else "") or "",
            "version": __version__}
    out = str(text)
    for k, v in vals.items():
        out = out.replace("{" + k + "}", v)
    return out


# result pictures are rendered with matplotlib and cached
_CACHE = {}


def _result_image(ctx, layers, w_mm, h_mm, dpi):
    key = (id(ctx.res), id(ctx.calc_project), json.dumps(layers, sort_keys=True), round(w_mm, 1),
           round(h_mm, 1), dpi, _project_key(ctx.calc_project), json.dumps(ctx.project.frame, sort_keys=True))
    img = _CACHE.get(key)
    if img is None:
        img = render_result(ctx, layers, w_mm, h_mm, dpi)
        if len(_CACHE) > 40:
            _CACHE.clear()
        _CACHE[key] = img
    return img


def _project_key(project):
    if project is None:
        return ""
    return hash((tuple((r.material, len(r.points), tuple(r.points[0]) if r.points else ()) for r in project.regions),
                 tuple((a.bc, tuple(a.p1), tuple(a.p2)) for a in project.assignments),
                 tuple((n, m.color) for n, m in project.materials.items())))


def render_result(ctx, layers, w_mm, h_mm, dpi=150) -> QImage:
    import matplotlib
    matplotlib.use("Agg", force=False)
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure

    from ..plotting import _triangulation, draw_boundaries, draw_geometry, _nice_step

    project, res = ctx.calc_project, ctx.res
    fig = Figure(figsize=(max(w_mm, 5) / 25.4, max(h_mm, 5) / 25.4), dpi=dpi)
    FigureCanvasAgg(fig)
    fig.patch.set_alpha(0)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_axis_off()
    ax.patch.set_alpha(0)
    if project is None or not project.regions:
        ax.text(0.5, 0.5, "No model yet", ha="center", va="center", color="#888", transform=ax.transAxes)
    else:
        have_t = res is not None
        tri = _triangulation(res) if have_t else None
        T = res.temperatures if have_t else None
        temp = layers.get("temperature") and have_t
        iso = layers.get("isotherms") and have_t
        if layers.get("materials") and not temp:
            draw_geometry(ax, project, lw=0.35, edge_color="#222")
        if temp:
            levels = np.linspace(res.t_exterior, res.t_interior, 41) if res.t_interior > res.t_exterior else 41
            ax.tricontourf(tri, T, levels=levels, cmap=SCALE_CMAP, extend="both")
        if iso:
            step = _nice_step(T.max() - T.min())
            lv = np.arange(np.ceil(T.min() / step) * step, T.max(), step)
            if len(lv):
                cs = ax.tricontour(tri, T, levels=lv, colors="k" if temp else None,
                                   cmap=None if temp else SCALE_CMAP, linewidths=0.45)
                ax.clabel(cs, fmt="%g", fontsize=5)
        if temp or iso or not layers.get("materials"):
            draw_geometry(ax, project, fill=False, lw=0.35, edge_color="#222")
        if layers.get("boundaries"):
            draw_boundaries(ax, project, lw=1.6)
        if layers.get("mesh") and have_t:
            ax.triplot(tri, color="#203040", lw=0.15)
        if layers.get("frame"):
            _frame_dimensions(ax, ctx)
        if layers.get("legend"):
            from matplotlib.patches import Patch
            used = list(dict.fromkeys(r.material for r in project.regions))
            ax.legend(handles=[Patch(fc=project.materials[n].color, ec="#333", lw=0.4, label=n) for n in used],
                      loc="upper right", fontsize=5, frameon=True)
        ax.set_aspect("equal")
        pts = np.array([p for r in project.regions for p in r.points], float)
        x0, y0 = pts.min(0)
        x1, y1 = pts.max(0)
        pad = 0.06 * max(x1 - x0, y1 - y0)
        if layers.get("frame"):
            pad *= 2.2
        ax.set_xlim(x0 - pad, x1 + pad)
        ax.set_ylim(y0 - pad, y1 + pad)
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=dpi, transparent=True)
    return QImage.fromData(buf.getvalue())


SCALE_CMAP = "jet"


def _frame_dimensions(ax, ctx):
    fr = ctx.frame
    if fr is None or fr.error or fr.kind in ("u1", "up", "nfrc_frame", "nfrc_edge", "nfrc_cog"):
        return
    px0, py0, px1, py1 = fr.panel_box
    fx0, fy0, fx1, fy1 = fr.frame_box
    span = max(px1 - px0, py1 - py0, fx1 - fx0, fy1 - fy0)
    off = 0.06 * span
    kw = dict(color="#111", lw=0.5)

    def dim(a, b, text, vertical):
        (xa, ya), (xb, yb) = a, b
        ax.annotate("", xy=(xb, yb), xytext=(xa, ya), arrowprops=dict(arrowstyle="<->", lw=0.5, color="#111",
                                                                          shrinkA=0, shrinkB=0))
        mx, my = (xa + xb) / 2, (ya + yb) / 2
        ax.text(mx, my, text, fontsize=7, ha="center", va="center", rotation=90 if vertical else 0,
                bbox=dict(fc="white", ec="none", pad=0.6))

    if fr.axis == "y":
        # panel thickness above the panel, bp and bf to the right
        top = max(py1, fy1) + off
        ax.plot([px0, px0], [py1, top + off * 0.3], **kw)
        ax.plot([px1, px1], [py1, top + off * 0.3], **kw)
        dim((px0, top), (px1, top), f"{fr.d_panel:.2f}", False)
        right = max(px1, fx1) + off
        if py1 > fy1:
            dim((right, fy1), (right, py1), f"{py1 - fy1:.2f}", True)
        if py0 < fy0:
            dim((right, py0), (right, fy0), f"{fy0 - py0:.2f}", True)
        dim((right, fy0), (right, fy1), f"{fr.b_frame:.2f}", True)
        ax.plot([fx1, right + off * 0.3], [fy0, fy0], **kw)
        ax.plot([fx1, right + off * 0.3], [fy1, fy1], **kw)
        for yy in ([py1] if py1 > fy1 else []) + ([py0] if py0 < fy0 else []):
            ax.plot([px1, right + off * 0.3], [yy, yy], **kw)
    else:
        right = max(px1, fx1) + off
        ax.plot([px1, right + off * 0.3], [py0, py0], **kw)
        ax.plot([px1, right + off * 0.3], [py1, py1], **kw)
        dim((right, py0), (right, py1), f"{fr.d_panel:.2f}", True)
        top = max(py1, fy1) + off
        if px1 > fx1:
            dim((fx1, top), (px1, top), f"{px1 - fx1:.2f}", False)
        if px0 < fx0:
            dim((px0, top), (fx0, top), f"{fx0 - px0:.2f}", False)
        dim((fx0, top), (fx1, top), f"{fr.b_frame:.2f}", False)
        ax.plot([fx0, fx0], [fy1, top + off * 0.3], **kw)
        ax.plot([fx1, fx1], [fy1, top + off * 0.3], **kw)


def _cmap_color(t):
    import matplotlib
    r, g, b, _ = matplotlib.colormaps[SCALE_CMAP](float(np.clip(t, 0, 1)))
    return QColor.fromRgbF(r, g, b)


def _material_rows(ctx):
    from ..geometry import region_polygons, visible_regions
    p = ctx.calc_project
    if p is None:
        return []
    rows = {}
    vis = visible_regions(region_polygons(p))  # what the mesh sees: pieces under later domains don't count
    for i, r in enumerate(p.regions):
        m = p.materials.get(r.material)
        if m is None:
            continue
        a = vis[i].area
        if a < 1e-6:
            continue
        row = rows.setdefault(r.material, {"m": m, "area": 0.0, "eq": []})
        row["area"] += a
        if ctx.res is not None and i in ctx.res.equivalent_conductivity:
            row["eq"].append(ctx.res.equivalent_conductivity[i])
    order = sorted(rows.values(), key=lambda row: (row["m"].kind == "cavity", row["m"].name.lower()))
    return order


def _paint_materials_table(painter, rect, ctx):
    rows = _material_rows(ctx)
    cols = (0.06, 0.58, 0.14, 0.1, 0.12)
    x = [rect.x()]
    for c in cols:
        x.append(x[-1] + c * rect.width())
    rh = 5.0
    y = rect.y()
    head = ("", "Material", "λ [W/(mK)]", "ε", "A [mm²]")
    for k, t in enumerate(head):
        _text(painter, QRectF(x[k], y, x[k + 1] - x[k], rh), t, 7.5, True,
              Qt.AlignLeft | Qt.AlignVCenter if k < 2 else Qt.AlignRight | Qt.AlignVCenter)
    y += rh + 0.6
    note = False
    for row in rows:
        if y + rh > rect.bottom() + 0.01:
            break
        m = row["m"]
        painter.setPen(QPen(QColor("#555"), 0.15))
        painter.setBrush(QBrush(QColor(m.color)))
        painter.drawRect(QRectF(x[0] + 1, y + 1.2, 2.6, 2.6))
        if m.kind == "cavity":
            lam = (f"{np.mean(row['eq']):.3f}" if row["eq"] else "–")
            name = m.name + " *"
            note = True
        else:
            lam = f"{m.kx:.3f}" if m.conductivity_y is None else f"{m.kx:.3f}/{m.ky:.3f}"
            name = m.name
        vals = (name, lam, f"{m.emissivity:.3f}", f"{row['area']:.3f}")
        for k, t in enumerate(vals, start=1):
            _text(painter, QRectF(x[k], y, x[k + 1] - x[k], rh), t, 7,
                  align=Qt.AlignLeft | Qt.AlignVCenter if k < 2 else Qt.AlignRight | Qt.AlignVCenter)
        y += rh
    if note and y + rh <= rect.bottom() + 0.01:
        _text(painter, QRectF(x[1], y, rect.width(), rh),
              "* equivalent conductivity of the air cavity, EN ISO 10077-2", 6.5, color="#444")


def _paint_color_scale(painter, rect, ctx):
    res = ctx.res
    t_hi = res.t_interior if res is not None else 20.0
    t_lo = res.t_exterior if res is not None else 0.0
    bar = QRectF(rect.x(), rect.y() + 2, min(7.0, rect.width() * 0.35), rect.height() - 4)
    g = QLinearGradient(bar.topLeft(), bar.bottomLeft())
    for k in range(11):
        g.setColorAt(k / 10, _cmap_color(1 - k / 10))
    painter.setPen(QPen(QColor("#333"), 0.15))
    painter.setBrush(QBrush(g))
    painter.drawRect(bar)
    lx = bar.right() + 1.2
    painter.drawLine(QPointF(bar.right(), bar.top()), QPointF(lx, bar.top()))
    painter.drawLine(QPointF(bar.right(), bar.bottom()), QPointF(lx, bar.bottom()))
    _text(painter, QRectF(lx + 0.5, bar.top() - 3, rect.right() - lx, 6), f"{t_hi:.1f} °C", 7.5)
    _text(painter, QRectF(lx + 0.5, bar.bottom() - 3, rect.right() - lx, 6), f"{t_lo:.1f} °C", 7.5)


def _results_rows(ctx):
    from ..report import key_figures
    if ctx.res is None:
        return [("Results", "calculate the model (F5)")]
    rows = key_figures(ctx.calc_project, ctx.res)
    fr = ctx.frame
    if fr is not None and not fr.error:
        from ..frame import U_TYPES
        rows.insert(4, (U_TYPES[fr.kind][1], f"{fr.value:.3f} W/(m²·K)"))
    return rows


def _paint_results_table(painter, rect, ctx):
    rh = 4.6
    y = rect.y()
    for k, (a, b) in enumerate(_results_rows(ctx)):
        if y + rh > rect.bottom() + 0.01:
            break
        if k % 2 == 0:
            painter.setPen(Qt.NoPen)
            painter.setBrush(QBrush(QColor("#eef2f8")))
            painter.drawRect(QRectF(rect.x(), y, rect.width(), rh))
        _text(painter, QRectF(rect.x() + 1, y, rect.width() * 0.66, rh), a, 6.8)
        _text(painter, QRectF(rect.x() + rect.width() * 0.66, y, rect.width() * 0.34 - 1, rh), b, 6.8,
              align=Qt.AlignRight | Qt.AlignVCenter)
        y += rh


def value_text(kind, ctx, spec=None):
    res, fr = ctx.res, ctx.u_value(spec)
    if res is None:
        return f"{VALUE_KINDS.get(kind, kind)}: –"
    if kind == "phi":
        return f"Φ = {res.heat_in:.3f} W/m"
    if kind == "u_panel":
        if fr is None or fr.u_panel != fr.u_panel:
            return "Up: set the frame materials"
        return f"Up = {fr.u_panel:.3f} W/(m²·K)"
    if kind == "u_frame":
        if fr is None:
            return "Uf: set the frame materials"
        if fr.error:
            return f"{fr.symbol}: not possible to calculate – {fr.error}"
        return f"{fr.symbol} = {fr.value:.3f} W/(m²·K)"
    if kind == "l2d":
        return f"L2D = {res.l2d:.4f} W/(m·K)"
    if kind == "psi":
        return f"ψ = {res.psi:.4f} W/(m·K)" if res.psi is not None else "ψ: add ψ references"
    if kind == "frsi":
        return f"fRsi = {res.f_rsi:.3f}" if res.f_rsi is not None else "fRsi: –"
    if kind == "t_si_min":
        return f"θsi,min = {res.t_si_min:.2f} °C" if res.t_si_min is not None else "θsi,min: –"
    return kind


def _fraction(painter, x, cy, num, den, size):
    with _Tenth(painter) as p:
        f = _font(size)
        p.setFont(f)
        fm = QFontMetricsF(f)
        w = max(fm.horizontalAdvance(num), fm.horizontalAdvance(den)) / 10 + 1.0
        h = fm.height() / 10
    x += 1.0
    _text(painter, QRectF(x, cy - h - 0.3, w, h), num, size, align=Qt.AlignHCenter | Qt.AlignVCenter)
    _text(painter, QRectF(x, cy + 0.3, w, h), den, size, align=Qt.AlignHCenter | Qt.AlignVCenter)
    painter.setPen(QPen(QColor("#111"), 0.2))
    painter.drawLine(QPointF(x, cy), QPointF(x + w, cy))
    return x + w + 1.0


def _plain(painter, x, cy, text, size, bold=False):
    with _Tenth(painter):
        f = _font(size, bold)
        w = QFontMetricsF(f).horizontalAdvance(text) / 10 + 0.6
        h = QFontMetricsF(f).height() / 10
    _text(painter, QRectF(x, cy - h / 2, w, h), text, size, bold)
    return x + w


def _paint_frame_formula(painter, rect, ctx, spec=None):
    fr = ctx.u_value(spec)
    size = 8.5
    cy = rect.y() + rect.height() / 2
    if fr is None:
        msg = ("Uf = (Φ/ΔT − Up·bp) / bf    Calculate the model (F5) and set the frame materials "
               "(Results > Frame materials).")
        _text(painter, rect, msg, 7.5, color="#444")
        return
    sym = fr.symbol
    if fr.error:
        _text(painter, rect, f"{sym}: it is not possible to calculate this value. {fr.error}", 7.5, color="#b00020")
        return
    x = rect.x()
    x = _plain(painter, x, cy, f"{sym} =", size, True)
    if fr.kind == "up":
        x = _fraction(painter, x, cy, "1", "Rsi + d/λ + Rse", size)
        x = _plain(painter, x, cy, "=", size)
        x = _fraction(painter, x, cy, "1", f"{fr.rsi:.2f} + {fr.d_panel / 1000:.4f}/{fr.lambda_panel:.3f} + "
                                         f"{fr.rse:.2f}", size)
        _plain(painter, x, cy, f"= {fr.u_panel:.3f} W/(m²·K)", size, True)
        return
    if fr.kind in ("nfrc_frame", "nfrc_edge", "nfrc_cog"):
        part, width = {"nfrc_frame": ("Φframe", "bframe"), "nfrc_edge": ("Φedge", "bedge"),
                       "nfrc_cog": ("Φcog", "bcog")}[fr.kind]
        x = _fraction(painter, x, cy, part, f"ΔT · {width}", size)
        x = _plain(painter, x, cy, "=", size)
        x = _fraction(painter, x, cy, f"{fr.phi:.3f}", f"{fr.delta_t:.1f} · {fr.b_frame / 1000:.4f}", size)
        _plain(painter, x, cy, f"= {fr.u_frame:.3f} W/(m²·K)  (NFRC 100)", size, True)
        return
    if fr.kind == "u1":
        x = _fraction(painter, x, cy, "Φ", "ΔT · b", size)
        x = _plain(painter, x, cy, "=", size)
        x = _fraction(painter, x, cy, f"{fr.phi:.3f}", f"{fr.delta_t:.1f} · {fr.b_frame / 1000:.4f}", size)
        _plain(painter, x, cy, f"= {fr.u_frame:.3f} W/(m²·K)", size, True)
        return
    x = _fraction(painter, x, cy, "Φ/ΔT − Up·bp", "bf", size)
    x = _plain(painter, x, cy, "=", size)
    panels = " − ".join(f"{fr.u_panel:.3f}·{b / 1000:.3f}" for b in (fr.panel_sides or (fr.b_panel,)))
    x = _fraction(painter, x, cy, f"{fr.phi:.3f}/{fr.delta_t:.1f} − {panels}",
                  f"{fr.b_frame / 1000:.4f}", size)
    _plain(painter, x, cy, f"= {fr.u_frame:.3f} W/(m²·K)", size, True)


def paint_item(painter, d, ctx, dpi=150):
    """Paint one report object into its box (0, 0, w, h) in millimetres."""
    t = d.get("type")
    w, h = float(d.get("w", 0)), float(d.get("h", 0))
    rect = QRectF(0, 0, w, h).normalized()
    if t == "text":
        al = {"left": Qt.AlignLeft, "right": Qt.AlignRight, "center": Qt.AlignHCenter}.get(d.get("align", "left"))
        _text(painter, rect, _fill_placeholders(d.get("text", ""), ctx), d.get("size", 9), d.get("bold", False),
              al | Qt.AlignVCenter, d.get("color", "#111"))
    elif t == "value":
        _text(painter, rect, value_text(d.get("kind", "phi"), ctx, d.get("calc")), d.get("size", 8.5),
              d.get("bold", False))
    elif t in ("line", "dimension"):
        pen = QPen(QColor(d.get("color", "#222")), float(d.get("width", 0.3)))
        painter.setPen(pen)
        painter.drawLine(QPointF(0, 0), QPointF(w, h))
    elif t in ("rect", "ellipse"):
        painter.setPen(QPen(QColor(d.get("color", "#222")), float(d.get("width", 0.3))))
        fill = d.get("fill")
        painter.setBrush(QBrush(QColor(fill)) if fill else Qt.NoBrush)
        painter.drawRect(rect) if t == "rect" else painter.drawEllipse(rect)
    elif t == "image":
        img = _decode_image(d.get("data", ""))
        if img is None or img.isNull():
            painter.setPen(QPen(QColor("#999"), 0.2, Qt.DashLine))
            painter.drawRect(rect)
            _text(painter, rect, "Image", 8, align=Qt.AlignCenter, color="#999")
        else:
            s = QSizeF(img.width(), img.height()).scaled(rect.size(), Qt.KeepAspectRatio)
            painter.drawImage(QRectF(rect.x(), rect.y(), s.width(), s.height()), img)
    elif t == "result":
        img = _result_image(ctx, d.get("layers", {}), w, h, dpi)
        painter.drawImage(rect, img)
    elif t == "materials_table":
        _paint_materials_table(painter, rect, ctx)
    elif t == "color_scale":
        _paint_color_scale(painter, rect, ctx)
    elif t == "results_table":
        _paint_results_table(painter, rect, ctx)
    elif t == "frame_formula":
        _paint_frame_formula(painter, rect, ctx, d.get("calc"))


_IMAGES = {}


def _decode_image(data):
    if not data:
        return None
    key = hash(data)
    if key not in _IMAGES:
        _IMAGES[key] = QImage.fromData(QByteArray(base64.b64decode(data)))
    return _IMAGES[key]


def encode_image_file(path) -> str:
    with open(path, "rb") as f:
        return base64.b64encode(f.read()).decode("ascii")


def paint_page(painter, page, ctx, master=None, dpi=150):
    """Paint a whole page (master first) in millimetre coordinates."""
    for d in (master or {}).get("items", []) + page.get("items", []):
        painter.save()
        painter.translate(float(d.get("x", 0)), float(d.get("y", 0)))
        paint_item(painter, d, ctx, dpi)
        painter.restore()


# ------------------------------------------------------------------ scene items
class PageObject(QGraphicsObject):
    def __init__(self, d, canvas, editable=True):
        super().__init__()
        self.d = d
        self.canvas = canvas
        self.setPos(float(d.get("x", 0)), float(d.get("y", 0)))
        if editable:
            self.setFlags(QGraphicsItem.ItemIsSelectable | QGraphicsItem.ItemIsMovable |
                          QGraphicsItem.ItemSendsGeometryChanges)
        self.setZValue(1 if editable else 0)
        self._resize = None
        self.setAcceptHoverEvents(editable)

    def _box(self):
        return QRectF(0, 0, float(self.d.get("w", 0)), float(self.d.get("h", 0))).normalized()

    def boundingRect(self):
        return self._box().adjusted(-HANDLE, -HANDLE, HANDLE, HANDLE)

    def paint(self, painter, option, widget=None):
        paint_item(painter, self.d, self.canvas.context(), dpi=self.canvas.screen_dpi())
        if self.isSelected():
            pen = QPen(QColor("#1769ff"), 0)
            pen.setStyle(Qt.DashLine)
            painter.setPen(pen)
            painter.setBrush(Qt.NoBrush)
            painter.drawRect(self._box())
            painter.setBrush(QBrush(QColor("white")))
            painter.setPen(QPen(QColor("#1769ff"), 0))
            end = QPointF(float(self.d.get("w", 0)), float(self.d.get("h", 0)))
            painter.drawRect(QRectF(end.x() - 1, end.y() - 1, 2, 2))

    def _at_handle(self, pos):
        end = QPointF(float(self.d.get("w", 0)), float(self.d.get("h", 0)))
        return abs(pos.x() - end.x()) <= HANDLE and abs(pos.y() - end.y()) <= HANDLE

    def hoverMoveEvent(self, ev):
        self.setCursor(Qt.SizeFDiagCursor if self.isSelected() and self._at_handle(ev.pos()) else Qt.SizeAllCursor)

    def mousePressEvent(self, ev):
        if ev.button() == Qt.LeftButton and self.isSelected() and self._at_handle(ev.pos()):
            self._resize = True
            ev.accept()
            return
        super().mousePressEvent(ev)

    def mouseMoveEvent(self, ev):
        if self._resize:
            self.prepareGeometryChange()
            w, h = ev.pos().x(), ev.pos().y()
            if self.d.get("type") not in ("line", "dimension"):
                w, h = max(w, 2.0), max(h, 2.0)
            self.d["w"], self.d["h"] = round(w, 2), round(h, 2)
            self.update()
            return
        super().mouseMoveEvent(ev)

    def mouseReleaseEvent(self, ev):
        if self._resize:
            self._resize = None
            self.canvas.item_changed("Resize")
            return
        super().mouseReleaseEvent(ev)
        p = self.pos()
        if abs(p.x() - float(self.d.get("x", 0))) > 1e-6 or abs(p.y() - float(self.d.get("y", 0))) > 1e-6:
            self.d["x"], self.d["y"] = round(p.x(), 2), round(p.y(), 2)
            self.canvas.item_changed("Move")


class PageBackground(QGraphicsItem):
    def boundingRect(self):
        return QRectF(-2, -2, PAGE_W + 6, PAGE_H + 6)

    def paint(self, painter, option, widget=None):
        painter.setPen(Qt.NoPen)
        painter.setBrush(QBrush(QColor(0, 0, 0, 60)))
        painter.drawRect(QRectF(1.5, 1.5, PAGE_W, PAGE_H))
        painter.setBrush(QBrush(QColor("white")))
        painter.setPen(QPen(QColor("#777"), 0))
        painter.drawRect(QRectF(0, 0, PAGE_W, PAGE_H))


INSERT_TOOLS = ("text", "result", "value", "image", "line", "rect", "ellipse", "materials_table",
                "color_scale", "results_table", "frame_formula")


class ReportCanvas(QGraphicsView):
    """Shows one report page (or the master page) and lets the user arrange it."""

    changed = Signal(str)
    selectionChanged = Signal(object)  # item dict or None
    message = Signal(str)
    insertRequested = Signal(str, float, float)  # tool, x, y (mm)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setScene(QGraphicsScene(self))
        self.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform | QPainter.TextAntialiasing)
        self.setBackgroundBrush(QBrush(QColor("#9aa0aa")))
        self.setDragMode(QGraphicsView.RubberBandDrag)
        self.setViewportUpdateMode(QGraphicsView.FullViewportUpdate)
        self.project = None
        self.page_index = None  # None = master
        self._ctx = ReportContext()
        self.tool = "select"
        self.scene().selectionChanged.connect(self._selection)
        self.scene().setSceneRect(QRectF(-20, -20, PAGE_W + 40, PAGE_H + 40))
        self._fitted = False

    # -------------------------------------------------------------- data
    def set_context(self, project, res, calc_project):
        self.project = project
        self._res, self._calc = res, calc_project
        self.rebuild()

    def screen_dpi(self):
        return int(min(220, max(90, abs(self.transform().m11()) * 25.4)))

    def page(self):
        if self.project is None:
            return None
        if self.page_index is None:
            return self.project.master
        if 0 <= self.page_index < len(self.project.reports):
            return self.project.reports[self.page_index]
        return None

    def context(self):
        return self._ctx

    def show_page(self, index):
        self.page_index = index
        self.rebuild()

    def rebuild(self):
        sc = self.scene()
        sc.blockSignals(True)
        sc.clear()
        sc.blockSignals(False)
        if self.project is None:
            return
        pages = len(self.project.reports)
        self._ctx = ReportContext(self.project, getattr(self, "_res", None), getattr(self, "_calc", None),
                                  page=(self.page_index or 0) + 1, pages=max(pages, 1))
        sc.addItem(PageBackground())
        page = self.page()
        if page is None:
            return
        if self.page_index is not None:
            for d in self.project.master.get("items", []):
                sc.addItem(PageObject(d, self, editable=False))
        for d in page.get("items", []):
            sc.addItem(PageObject(d, self))
        if not self._fitted:
            self._fitted = True
            self.fit_page()

    def refresh_items(self):
        """Redraw the objects after their data changed (position, size, switches)."""
        for it in self.scene().items():
            if isinstance(it, PageObject):
                it.prepareGeometryChange()
                it.setPos(float(it.d.get("x", 0)), float(it.d.get("y", 0)))
                it.update()
        self.viewport().update()

    def fit_page(self):
        self.setSceneRect(QRectF(-20, -20, PAGE_W + 40, PAGE_H + 40))
        self.fitInView(QRectF(-6, -6, PAGE_W + 12, PAGE_H + 12), Qt.KeepAspectRatio)

    def zoom_by(self, f, pos=None):
        zoom_view(self, f, pos, QRectF(-20, -20, PAGE_W + 40, PAGE_H + 40))

    def zoom_percent(self):
        return abs(self.transform().m11()) / 3.7795 * 100

    def wheelEvent(self, ev):
        f = wheel_factor(ev)
        if f != 1.0:
            self.zoom_by(f, ev.position())
        ev.accept()

    def showEvent(self, ev):
        super().showEvent(ev)
        self.fit_page()

    # -------------------------------------------------------------- editing
    def selected_items(self):
        return [it.d for it in self.scene().selectedItems() if isinstance(it, PageObject)]

    def _selection(self):
        sel = self.selected_items()
        self.selectionChanged.emit(sel[0] if len(sel) == 1 else None)

    def item_changed(self, what):
        self.changed.emit(what)

    def delete_selected(self):
        page = self.page()
        sel = self.selected_items()
        if not page or not sel:
            return
        page["items"] = [d for d in page["items"] if not any(d is s for s in sel)]
        self.rebuild()
        self.changed.emit("Delete report object")

    def add_item(self, d):
        page = self.page()
        if page is None:
            return
        page.setdefault("items", []).append(d)
        self.rebuild()
        for it in self.scene().items():
            if isinstance(it, PageObject) and it.d is d:
                it.setSelected(True)
        self.changed.emit("Insert report object")

    def set_tool(self, tool):
        self.tool = tool
        self.viewport().setCursor(Qt.ArrowCursor if tool == "select" else Qt.CrossCursor)
        if tool != "select":
            self.message.emit("Click on the page where the object should go.")

    def mousePressEvent(self, ev):
        if self.tool != "select" and ev.button() == Qt.LeftButton:
            p = self.mapToScene(ev.position().toPoint())
            tool = self.tool
            self.set_tool("select")
            self.insertRequested.emit(tool, p.x(), p.y())
            return
        super().mousePressEvent(ev)

    def mouseDoubleClickEvent(self, ev):
        if ev.button() == Qt.MiddleButton:
            self.fit_page()  # double-click the wheel: the whole page
            return
        super().mouseDoubleClickEvent(ev)

    def keyPressEvent(self, ev):
        if ev.key() in (Qt.Key_Delete, Qt.Key_Backspace):
            self.delete_selected()
            return
        if ev.key() == Qt.Key_Escape:
            self.scene().clearSelection()
            if self.tool != "select":
                self.set_tool("select")
            return
        super().keyPressEvent(ev)


def default_object(tool, x, y):
    """A new report object of the given kind at (x, y) mm."""
    if tool == "result":
        return result_item(x, y, 120, 100, materials=True)
    if tool == "text":
        return new_item("text", x, y, 80, 8, text="Text", size=9)
    if tool in ("value", "uvalue"):
        return new_item("value", x, y, 70, 7, kind="u_frame")
    if tool == "heatflow":
        return new_item("value", x, y, 70, 7, kind="phi")
    if tool == "line":
        return new_item("line", x, y, 40, 0, color="#222", width=0.3)
    if tool in ("rect", "ellipse"):
        return new_item(tool, x, y, 40, 25, color="#222", width=0.3)
    if tool == "image":
        return new_item("image", x, y, 50, 25, data="")
    if tool == "materials_table":
        return new_item("materials_table", x, y, 170, 60)
    if tool == "color_scale":
        return new_item("color_scale", x, y, 22, 70)
    if tool == "results_table":
        return new_item("results_table", x, y, 130, 70)
    if tool == "frame_formula":
        return new_item("frame_formula", x, y, 170, 26)
    return new_item("text", x, y, 60, 8, text=tool)


def print_pages(painter_device, pages, project, master, res, calc_project, dpi=200):
    """Paint report pages onto a QPdfWriter or QPrinter, one page per entry.

    `pages` is a list of (page dict, page number); with page None the master
    page is printed on its own.
    """
    from PySide6.QtGui import QPageLayout
    painter = QPainter(painter_device)
    try:
        rect = painter_device.pageLayout().paintRectPixels(painter_device.resolution()) \
            if hasattr(painter_device, "pageLayout") else painter.viewport()
        full = painter_device.pageLayout().fullRectPixels(painter_device.resolution()) \
            if hasattr(painter_device, "pageLayout") else rect
        sx = full.width() / PAGE_W
        sy = full.height() / PAGE_H
        s = min(sx, sy)
        for k, (page, number) in enumerate(pages):
            if k:
                painter_device.newPage()
            painter.save()
            painter.translate(-rect.x(), -rect.y())
            painter.setTransform(QTransform().translate(-rect.x(), -rect.y()).scale(s, s))
            painter.setRenderHint(QPainter.Antialiasing)
            ctx = ReportContext(project, res, calc_project, page=number, pages=len(project.reports))
            if page is None:
                paint_page(painter, master, ctx, None, dpi)
            else:
                paint_page(painter, page, ctx, master, dpi)
            painter.restore()
        _ = QPageLayout
    finally:
        painter.end()
