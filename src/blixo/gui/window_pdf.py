"""PDF of a window report (see ``blixo.window``), painted with Qt like the report sheets.

Pages, in order: cover; "Glass specs" with the supplier data sheets; for each window type a title
page, the calculation sheet (elevation, frame sections, glass, spacer, overall U-value) and the
Blixo report pages of each frame section (materials, isotherms, Uf); and at the end the
improvement recommendations. The letterhead image of the report is drawn under every page.
"""
from __future__ import annotations

import base64
import math
import os
import tempfile
from pathlib import Path

from PySide6.QtCore import QByteArray, QPointF, QRectF, QSize, QSizeF, Qt
from PySide6.QtGui import QBrush, QColor, QFontMetricsF, QImage, QPainter, QPen, QPolygonF, QTransform

from .. import __version__
from .. import window as wr
from ..reports import PAGE_H, PAGE_W
from .report_sheet import ReportContext, _font, _r10, _text, _Tenth, paint_page

TEAL = "#1cc3b2"
GREY = "#c9ced6"
BLUE = "#a8c4e6"
DARK = "#2c4a8a"
RED = "#e01b1b"
INK = "#111111"

# solved sections, shared with the editor: key -> (project, calc project, results)
SECTION_CACHE: dict = {}


def section_key(path, standard):
    p = Path(path)
    try:
        m = p.stat().st_mtime
    except OSError:
        m = 0
    return (str(p.resolve()), m, standard)


def solved_section(rep, section, progress=None):
    """(project, calc project, results, values) of a section file, solved once per file version."""
    path = wr.resolve_file(rep, section["file"])
    key = section_key(path, rep.get("standard"))
    if key not in SECTION_CACHE:
        proj = wr.load_section_project(path)
        from ..reports import ensure_pages
        ensure_pages(proj)
        vals, calc, res = wr.calculate_section(proj, rep.get("standard"), progress)
        SECTION_CACHE[key] = (proj, calc, res, vals)
    return SECTION_CACHE[key]


# ------------------------------------------------------------------ drawing helpers
def _img(data):
    if not data:
        return None
    img = QImage.fromData(QByteArray(base64.b64decode(data)))
    return None if img.isNull() else img


def _draw_image(p, img, rect, keep=True, align_center=True):
    if img is None:
        return
    if keep:
        s = QSizeF(img.width(), img.height()).scaled(rect.size(), Qt.KeepAspectRatio)
        x = rect.x() + ((rect.width() - s.width()) / 2 if align_center else 0)
        y = rect.y() + ((rect.height() - s.height()) / 2 if align_center else 0)
        p.drawImage(QRectF(x, y, s.width(), s.height()), img)
    else:
        p.drawImage(rect, img)


def _cell(p, rect, text="", size=7, bold=False, fill=None, align=Qt.AlignCenter, color=INK, border=True):
    if fill or border:
        p.setPen(QPen(QColor("#555"), 0.12) if border else Qt.NoPen)
        p.setBrush(QBrush(QColor(fill)) if fill else Qt.NoBrush)
        p.drawRect(rect)
    if text:
        _text(p, rect.adjusted(0.8, 0, -0.8, 0), text, size, bold, align | Qt.AlignVCenter, color)


def _text_height(text, width_mm, size, bold=False):
    fm = QFontMetricsF(_font(size, bold))
    r = fm.boundingRect(QRectF(0, 0, width_mm * 10, 1e6), int(Qt.TextWordWrap | Qt.AlignLeft), text)
    return r.height() / 10.0


def _para(p, x, y, w, text, size=9, bold=False, color=INK):
    h = _text_height(text, w, size, bold) + 0.5
    _text(p, QRectF(x, y, w, h), text, size, bold, Qt.AlignLeft | Qt.AlignTop, color)
    return y + h


# ------------------------------------------------------------------ pages
class _Doc:
    def __init__(self, rep):
        self.rep = rep
        self.bg = _img(rep.get("background"))
        self.cover_bg = _img(rep.get("cover_background")) or self.bg
        self.sheet_bg = _img(rep.get("sheet_background"))
        self.top = content_top(rep)
        self.logos = {k: _img(v) for k, v in (rep.get("logos") or {}).items()}
        self.pages = []  # callables painter -> None

    def add(self, fn, background="letterhead"):
        self.pages.append((fn, background))

    def background_image(self, kind):
        return {"letterhead": self.bg, "sheet": self.sheet_bg}.get(kind) if kind else None


def content_top(rep) -> float:
    """Where page content starts below the letterhead (mm)."""
    v = rep.get("content_top")
    if v not in (None, "", 0):
        return float(v)
    return 50.0 if rep.get("background") else 22.0


def _background(p, img):
    if img is not None:
        p.drawImage(QRectF(0, 0, PAGE_W, PAGE_H), img)


def _cover(doc):
    rep = doc.rep

    def paint(p):
        _background(p, doc.cover_bg)
        boxes = {"left": QRectF(15, 12, 60, 28), "center": QRectF(80, 8, 50, 40), "right": QRectF(135, 12, 60, 28)}
        for k, r in boxes.items():
            _draw_image(p, doc.logos.get(k), r)
        y = 120
        _text(p, QRectF(15, y, 180, 14), rep.get("title") or wr.DEFAULT_TITLES[rep.get("standard", wr.ISO10077)],
              22, True, Qt.AlignHCenter | Qt.AlignVCenter)
        y += 22
        for t in ("For", rep.get("project", ""), rep.get("client", "")):
            if t:
                _text(p, QRectF(15, y, 180, 11), t, 15, True, Qt.AlignHCenter | Qt.AlignVCenter)
                y += 12
        y = max(y + 18, 210)
        info = [("Standard", wr.STANDARD_LABELS[rep.get("standard", wr.ISO10077)]),
                ("Reference", rep.get("reference", "")), ("Prepared by", rep.get("prepared_by", "")),
                ("Date", rep.get("date", ""))]
        for k, v in info:
            if v:
                _text(p, QRectF(55, y, 40, 6), k, 9, True, Qt.AlignLeft | Qt.AlignVCenter, "#333")
                _text(p, QRectF(95, y, 70, 6), v, 9, False, Qt.AlignLeft | Qt.AlignVCenter, "#333")
                y += 6.5
    doc.add(paint, background=None)


def _divider(doc, title):
    def paint(p):
        _text(p, QRectF(15, 110, 180, 30), title, 16, True, Qt.AlignHCenter | Qt.AlignVCenter)
    doc.add(paint)


def _pdf_pages(data, dpi=150):
    """Render the pages of a PDF given as base64 to images (QtPdf)."""
    from PySide6.QtPdf import QPdfDocument
    raw = base64.b64decode(data)
    fd, tmp = tempfile.mkstemp(suffix=".pdf")
    os.close(fd)
    Path(tmp).write_bytes(raw)
    out = []
    try:
        doc = QPdfDocument()
        doc.load(tmp)
        for i in range(doc.pageCount()):
            s = doc.pagePointSize(i)
            size = QSize(max(1, int(s.width() / 72 * dpi)), max(1, int(s.height() / 72 * dpi)))
            img = doc.render(i, size)
            if not img.isNull():
                out.append(img.copy())
        doc.close()
    finally:
        try:
            os.remove(tmp)
        except OSError:
            pass
    return out


def _glass_pages(doc):
    rep = doc.rep
    if not rep.get("glasses"):
        return
    _divider(doc, "Glass specs")
    plain = []
    for g in rep["glasses"]:
        ds = g.get("datasheet") or {}
        imgs = []
        if ds.get("data"):
            if ds.get("kind") == "pdf":
                try:
                    imgs = _pdf_pages(ds["data"])
                except Exception:  # noqa: BLE001 - fall back to the table
                    imgs = []
            else:
                im = _img(ds["data"])
                imgs = [im] if im is not None else []
        if not imgs:
            plain.append(g)
        for im in imgs:
            doc.add(lambda p, im=im: _draw_image(p, im, QRectF(8, 8, PAGE_W - 16, PAGE_H - 16)), background=None)
    if plain:
        def paint(p, glasses=plain):
            _text(p, QRectF(15, doc.top, 180, 10), "Glass data", 13, True)
            nfrc = rep.get("standard") == wr.NFRC100
            cols = [("Glass", 24), ("Make-up", 86), ("t [mm]", 16), ("Ucog" if nfrc else "Ug" + " [W/m²K]", 22),
                    ("SHGC", 14), ("VT", 14)]
            if nfrc:
                cols[3] = ("Ucog [W/m²K]", 22)
            y = doc.top + 14
            x = 15
            for t, w in cols:
                _cell(p, QRectF(x, y, w, 7), t, 7.5, True, fill=TEAL)
                x += w
            y += 7
            for g in glasses:
                vals = [g.get("name", ""), g.get("makeup", ""), wr.fmt(g.get("thickness"), 2),
                        wr.fmt(g.get("u_value"), 2), wr.fmt(g.get("shgc"), 2) if g.get("shgc") is not None else "–",
                        wr.fmt(g.get("vt"), 2) if g.get("vt") is not None else "–"]
                h = max(7, _text_height(vals[1], 84, 7) + 2)
                x = 15
                for (t, w), v in zip(cols, vals):
                    _cell(p, QRectF(x, y, w, h), v, 7, align=Qt.AlignLeft if t == "Make-up" else Qt.AlignCenter)
                    x += w
                y += h
            _para(p, 15, y + 4, 180, "Centre-of-glass values as given by the glass supplier "
                  f"({'NFRC 100' if nfrc else 'EN 673'}).", 7.5, color="#444")
        doc.add(paint)


def _arrow(p, a, b, head=2.2):
    p.drawLine(a, b)
    ang = math.atan2(b.y() - a.y(), b.x() - a.x())
    for s in (+1, -1):
        p.drawLine(b, QPointF(b.x() - head * math.cos(ang + s * 0.45), b.y() - head * math.sin(ang + s * 0.45)))


def draw_elevation(p, win, rect):
    """The window elevation with its dimensions, scaled into rect (mm on the page)."""
    img = _img(win.get("elevation_image"))
    if img is not None:
        _draw_image(p, img, rect)
        return
    W, H = float(win.get("width") or 1), float(win.get("height") or 1)
    pad = 11.0
    s = min((rect.width() - pad - 4) / W, (rect.height() - pad - 4) / H)
    ox = rect.x() + pad + (rect.width() - pad - W * s) / 2
    oy = rect.y() + pad
    b = wr.side_widths(win)
    sc = lambda v: max(v * s, 0.8)  # noqa: E731
    pen = QPen(QColor("#333"), 0.3)
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)
    p.drawRect(QRectF(ox, oy, W * s, H * s))
    cols, rows = wr.pane_grid(win)
    inner = QRectF(ox + sc(b["left"]), oy + sc(b["head"]), W * s - sc(b["left"]) - sc(b["right"]),
                   H * s - sc(b["head"]) - sc(b["sill"]))
    p.drawRect(inner)
    panes = win.get("panes") or ["fixed"]
    x = ox
    k = 0
    for ci, cw in enumerate(cols):
        y = oy
        for ri, rh in enumerate(rows):
            cell = QRectF(x, y, cw * s, rh * s)
            if ci > 0:
                p.drawLine(QPointF(x, oy + sc(b["head"])), QPointF(x, oy + H * s - sc(b["sill"])))
            if ri > 0:
                p.drawLine(QPointF(x, y), QPointF(x + cw * s, y))
            glass = cell.adjusted(sc(b["left"]) if ci == 0 else sc(b["vdiv"]) / 2,
                                  sc(b["head"]) if ri == 0 else sc(b["hdiv"]) / 2,
                                  -(sc(b["right"]) if ci == len(cols) - 1 else sc(b["vdiv"]) / 2),
                                  -(sc(b["sill"]) if ri == len(rows) - 1 else sc(b["hdiv"]) / 2))
            p.setPen(QPen(QColor("#555"), 0.2))
            p.drawRect(glass)
            _pane_symbol(p, panes[k] if k < len(panes) else "fixed", glass)
            p.setPen(pen)
            k += 1
            y += rh * s
        x += cw * s
    # dimensions
    p.setPen(QPen(QColor("#222"), 0.2))
    dy = oy - 5
    p.drawLine(QPointF(ox, dy), QPointF(ox + W * s, dy))
    for xx in (ox, ox + W * s):
        p.drawLine(QPointF(xx, dy - 1.5), QPointF(xx, dy + 1.5))
    _text(p, QRectF(ox, dy - 7, W * s, 6), f"{W:.0f}", 10, False, Qt.AlignHCenter | Qt.AlignVCenter)
    dx = ox - 5
    p.drawLine(QPointF(dx, oy), QPointF(dx, oy + H * s))
    for yy in (oy, oy + H * s):
        p.drawLine(QPointF(dx - 1.5, yy), QPointF(dx + 1.5, yy))
    p.save()
    p.translate(dx - 4, oy + H * s / 2)
    p.rotate(-90)
    _text(p, QRectF(-H * s / 2, -3, H * s, 6), f"{H:.0f}", 10, False, Qt.AlignHCenter | Qt.AlignVCenter)
    p.restore()


def _pane_symbol(p, kind, r):
    c = r.center()
    p.setPen(QPen(QColor("#666"), 0.2))
    w, h = r.width(), r.height()
    if kind == "fixed":
        for d in (-1.2, 1.2):
            p.drawLine(QPointF(c.x() - 2 + d, c.y() + 2 + d * 0), QPointF(c.x() + 2 + d, c.y() - 2))
    elif kind in ("slide_right", "slide_left"):
        a, b = QPointF(c.x() - w * 0.22, c.y()), QPointF(c.x() + w * 0.22, c.y())
        _arrow(p, a, b) if kind == "slide_right" else _arrow(p, b, a)
    elif kind in ("casement_left", "door_left", "tilt_turn_left"):
        p.drawPolyline(QPolygonF([r.topRight(), QPointF(r.left(), c.y()), r.bottomRight()]))
    elif kind in ("casement_right", "door_right", "tilt_turn_right"):
        p.drawPolyline(QPolygonF([r.topLeft(), QPointF(r.right(), c.y()), r.bottomLeft()]))
    if kind == "top_hung":
        p.drawPolyline(QPolygonF([r.bottomLeft(), QPointF(c.x(), r.top()), r.bottomRight()]))
    if kind in ("bottom_hung", "tilt_turn_left", "tilt_turn_right"):
        p.drawPolyline(QPolygonF([r.topLeft(), QPointF(c.x(), r.bottom()), r.topRight()]))
    _ = h


def _calc_sheet(doc, win):
    rep = doc.rep
    nfrc = rep.get("standard") == wr.NFRC100

    def paint(p):
        r = wr.calculate(rep, win)
        sysname = win.get("system", "")
        title = f"THERMAL TRANSMITTANCE OF {win.get('name', '')} {win.get('description', '')}".rstrip()
        if sysname:
            title += f" using {sysname} system"
        _cell(p, QRectF(15, 14, 180, 9), title, 10.5, True, fill=TEAL, align=Qt.AlignLeft, color="#163a8a",
              border=False)
        _text(p, QRectF(15, 24, 40, 5), "SPECIMEN :", 7, True)
        draw_elevation(p, win, QRectF(15, 29, 110, 110))
        # information block
        x0, y = 132, 32
        g = wr.glass_by_name(rep, win.get("glass"))
        gu = r["u_glass"]
        blocks = [("Calculation Type :", ["Simplified calculation method, EN ISO 10077-1" if not nfrc else
                                          "NFRC 100: frame, edge-of-glass and centre-of-glass area weighting",
                                          "(construction type: drawing beside)"]),
                  ("Data from Blixo", ["- Frame U-values and projected widths of the sections",
                                       "- Area of the glass", "- Area of the aluminium profiles"]),
                  ("Project Data", [f"- Window dimensions {r['width'] * 1000:.0f} × {r['height'] * 1000:.0f} mm",
                                    f"- Glass {'Ucog' if nfrc else 'Ug'} {gu:.2f} W/(m²·K)"
                                    + (f"   {g.get('makeup')}" if g and g.get("makeup") else ""),
                                    f"- Spacer: {wr.spacer_label(win)}"]),
                  ("Results", ["- Mean U-value of the frame",
                               "- " + ("Total product U-factor Ut" if nfrc else "Mean U-value of the window Uw")])]
        for head, lines in blocks:
            _text(p, QRectF(x0, y, 63, 4.5), head, 7, True)
            y += 4.5
            for t in lines:
                hh = _text_height(t, 63, 6.5) + 0.3
                _text(p, QRectF(x0, y, 63, hh), t, 6.5, False, Qt.AlignLeft | Qt.AlignTop,
                      RED if head == "Results" else "#334")
                y += hh
            y += 3
        _frame_table(p, r, win, nfrc)
    doc.add(paint, background="sheet")


def _frame_table(p, r, win, nfrc):
    rows = r["rows"]
    top = 146.0
    n_lines = 2 + 4 * len(rows) + 3
    rh = max(3.0, min(4.6, (284 - top) / max(n_lines, 1)))
    L = [15.0, 33.0, 6.0, 30.0, 11.0, 9.0]  # group, sym, (spare), label, unit, value  -> 104 mm
    X = [15.0]
    for w in (33.0, 9.0, 32.0, 15.0, 13.0):
        X.append(X[-1] + w)
    right = X[-1]
    _ = L

    def row(y, group, sym, label, unit, val, val_fill=BLUE, bold=False, red=False):
        _cell(p, QRectF(X[1], y, X[2] - X[1], rh), sym, 6.5, fill=None)
        _cell(p, QRectF(X[2], y, X[3] - X[2], rh), label, 6.5, bold, fill=None)
        _cell(p, QRectF(X[3], y, X[4] - X[3], rh), unit, 6.5)
        _cell(p, QRectF(X[4], y, X[5] - X[4], rh), val, 6.5, bold, fill=val_fill, align=Qt.AlignRight,
              color=RED if red else INK)

    y = top
    _cell(p, QRectF(X[0], y, right - X[0], rh * 1.4), "CALCULATION:", 7, True, fill=TEAL, color="#ffffff")
    y += rh * 1.4
    _cell(p, QRectF(X[0], y, X[1] - X[0], 2 * rh), "Window dimensions", 6.5, True, fill=GREY)
    row(y, "", "H", "Total window height", "[m]", f"{r['height']:.3f}", None, True)
    row(y + rh, "", "L", "Total window width", "[m]", f"{r['width']:.3f}", None, True)
    y += 2 * rh
    usym = "Uframe" if nfrc else "Uf"
    for k, s in enumerate(rows, start=1):
        _cell(p, QRectF(X[0], y, X[1] - X[0], 4 * rh), s["name"], 6.5, True, fill=GREY)
        row(y, "", str(k), "Projected width", "[m]", f"{s['bf'] / 1000:.3f}", None)
        row(y + rh, "", f"A{k}", "area (projected)", "[m²]", f"{s['area']:.3f}", None)
        row(y + 2 * rh, "", f"{usym}{k}", "thermal transmittance", "[W/m²K]", f"{s['u']:.3f}", TEAL)
        row(y + 3 * rh, "", "", "Energy transfer", "[W/K]", f"{s['flow']:.3f}", BLUE)
        y += 4 * rh
    n = len(rows)
    for label, sym, unit, val, red in ((f"Summary P1 to P{n}", "Qf", "[W/K]", f"{r['frame_flow']:.3f}", False),
                                       (f"Frame area P1 to P{n}", "Af", "m²", f"{r['frame_area']:.3f}", False),
                                       ("Mean U Value of Frame", "", "[W/m²K]", wr.fmt(r['uf_mean']), True)):
        _cell(p, QRectF(X[0], y, X[1] - X[0], rh), label, 6.5, red, align=Qt.AlignLeft, color=RED if red else INK)
        _cell(p, QRectF(X[1], y, X[2] - X[1], rh), sym, 6.5)
        _cell(p, QRectF(X[2], y, X[3] - X[2], rh), "Energy transfer" if sym == "Qf" else
              ("Total frame area" if sym == "Af" else ""), 6.5)
        _cell(p, QRectF(X[3], y, X[4] - X[3], rh), unit, 6.5, color=RED if red else INK)
        _cell(p, QRectF(X[4], y, X[5] - X[4], rh), val, 6.5, True, align=Qt.AlignRight, color=RED if red else INK)
        y += rh
    # right table: glass, edge, results
    gx = [right + 2, right + 18, right + 24, right + 56, right + 68, 195.0]
    rr = 4.4
    y = top

    def rrow(y, group, label, unit, val, fill=None, bold=False, span_label=False, h=rr):
        _cell(p, QRectF(gx[2], y, gx[3] - gx[2], h), label, 6.2, bold)
        _cell(p, QRectF(gx[3], y, gx[4] - gx[3], h), unit, 6.2)
        _cell(p, QRectF(gx[4], y, gx[5] - gx[4], h), val, 6.5, bold, fill=fill, align=Qt.AlignRight)

    gsym = "centre-of-glass U-factor Ucog" if nfrc else "thermal transmittance of glass"
    _cell(p, QRectF(gx[0], y, gx[2] - gx[0], 3 * rr), "Visual Glazing", 6.5, True, fill=GREY)
    rrow(y, "", "glazing area (projected)", "[m²]", f"{r['glass_area']:.3f}")
    rrow(y + rr, "", gsym, "[W/m²K]", f"{r['u_glass']:.3f}", bold=True)
    rrow(y + 2 * rr, "", "Glass energy transfer", "[W/K]", f"{r['glass_flow']:.3f}")
    y += 3 * rr
    if nfrc:
        _cell(p, QRectF(gx[0], y, gx[2] - gx[0], 6 * rr), "Edge of glass\n(63.5 mm)", 6.3, True, fill=GREY)
        rrow(y, "", "Visible glass perimeter", "[m]", f"{r['perimeter']:.3f}")
        rrow(y + rr, "", "Edge-of-glass area", "[m²]", f"{r['edge_area']:.3f}")
        rrow(y + 2 * rr, "", "Edge-of-glass U-factor Uedge", "[W/m²K]", f"{r['u_edge']:.3f}", bold=True)
        rrow(y + 3 * rr, "", "Edge energy transfer", "[W/K]", f"{r['edge_flow']:.3f}")
        rrow(y + 4 * rr, "", "Centre-of-glass area", "[m²]", f"{r['cog_area']:.3f}")
        rrow(y + 5 * rr, "", "Centre-of-glass energy transfer", "[W/K]", f"{r['cog_flow']:.3f}")
        y += 6 * rr
        _para(p, gx[0], y + 0.5, 195 - gx[0], f"Uedge {r['u_edge_source']}.", 5.5, color="#444")
        y += 6
    else:
        _cell(p, QRectF(gx[0], y, gx[1] - gx[0], 2 * rr), "Glass Edge", 6.5, True, fill=GREY)
        _cell(p, QRectF(gx[1], y, gx[2] - gx[1], 2 * rr), "ψ", 7, fill=GREY)
        rrow(y, "", "Visible glass perimeter", "[m]", f"{r['perimeter']:.3f}")
        rrow(y + rr, "", "ψ of the glass edge (spacer)", "[W/m.K]", f"{r['psi']:.3f}")
        y += 2 * rr
        _cell(p, QRectF(gx[0], y, 195 - gx[0], rr * 1.6), f"Spacer: {wr.spacer_label(win)} – {r['psi_source']}",
              5.3, align=Qt.AlignLeft)
        y += rr * 1.6
    _cell(p, QRectF(gx[0], y, 195 - gx[0], 2.4), "", fill=DARK, border=False)
    y += 2.4
    _cell(p, QRectF(gx[0], y, gx[2] - gx[0], 2 * rr), "Cumulated Results", 6.5, False)
    rrow(y, "", "Total energy flow", "[W/K]", f"{r['total_flow']:.3f}")
    rrow(y + rr, "", "Total area of the window", "[m²]", f"{r['total_area']:.3f}")
    y += 2 * rr
    sym = "Ut" if nfrc else "Uw"
    _cell(p, QRectF(gx[0], y, gx[2] - gx[0], 2.4 * rr), sym, 7.5, True, fill=TEAL)
    _cell(p, QRectF(gx[2], y, gx[3] - gx[2], 2.4 * rr),
          "total product U-factor" if nfrc else "mean thermal transmittance of total window", 6.3, True, fill=TEAL)
    _cell(p, QRectF(gx[3], y, gx[4] - gx[3], 2.4 * rr), "[W/m²K]", 6.3, True, fill=TEAL)
    _cell(p, QRectF(gx[4], y, gx[5] - gx[4], 2.4 * rr), f"{r['u_window']:.2f}", 8, True, fill=TEAL,
          align=Qt.AlignRight)
    y += 2.4 * rr
    if nfrc:
        _cell(p, QRectF(gx[2], y, gx[3] - gx[2], rr), "total product U-factor (IP)", 6.2)
        _cell(p, QRectF(gx[3], y, gx[4] - gx[3], rr), "Btu/h·ft²·°F", 5.5)
        _cell(p, QRectF(gx[4], y, gx[5] - gx[4], rr), f"{r['u_window_ip']:.2f}", 7, True, align=Qt.AlignRight)
        y += rr
    if r["warnings"]:
        _para(p, gx[0], y + 3, 195 - gx[0], "Check: " + " ".join(r["warnings"]), 5.5, color=RED)


def _section_pages(doc, win, progress=None, errors=None):
    rep = doc.rep
    top = doc.top
    for s in win.get("sections", []):
        if not s.get("file") or not s.get("include_pages", True):
            continue
        try:
            proj, calc, res, _vals = solved_section(rep, s, progress)
        except Exception as e:  # noqa: BLE001 - listed on the calculation sheet instead
            if errors is not None:
                errors.append(f"{s.get('name')}: {e}")
            continue
        for k, page in enumerate(proj.reports):
            def paint(p, page=page, proj=proj, calc=calc, res=res, k=k, name=s.get("name", "")):
                ctx = ReportContext(proj, res, calc, page=k + 1, pages=len(proj.reports))
                # the section page's content (below its own header at 20 mm) goes below the letterhead
                sc = (282.0 - top) / (282.0 - 20.0)
                p.save()
                p.translate(PAGE_W / 2 * (1 - sc), top - 20.0 * sc)
                p.scale(sc, sc)
                items = [d for d in page.get("items", [])]
                paint_page(p, {"items": items}, ctx, None, dpi=200)
                p.restore()
                _text(p, QRectF(15, PAGE_H - 13, 150, 5), f"{win.get('name', '')} – {name}", 7, False,
                      Qt.AlignLeft | Qt.AlignVCenter, "#555")
            doc.add(paint)


def _suggestion_pages(doc):
    rep = doc.rep
    items = []
    for w in rep.get("windows", []):
        sel = [s for s in w.get("suggestions", []) if s.get("include", True) and s.get("text", "").strip()]
        if sel:
            items.append((w, sel))
    if not items or not rep.get("show_suggestions", True):
        return
    # lay the text out over as many pages as needed
    y0 = doc.top + 16
    pages, cur, y = [], [], y0
    for w, sel in items:
        blocks = [("head", f"{w.get('name', '')} {w.get('description', '')}".strip(), 11, True)]
        for k, s in enumerate(sel, start=1):
            title = s.get("title") or ""
            blocks.append(("item", f"{k}. {title}" if title else f"{k}.", 9, True))
            blocks.append(("text", s.get("text", ""), 8.5, False))
        for kind, text, size, bold in blocks:
            h = _text_height(text, 170 if kind == "text" else 180, size, bold) + (4 if kind == "head" else 1.5)
            if y + h > 275:
                pages.append(cur)
                cur, y = [], y0
            cur.append((kind, text, size, bold, y))
            y += h
        y += 4
    pages.append(cur)
    for k, blocks in enumerate(pages):
        def paint(p, blocks=blocks, first=(k == 0)):
            _text(p, QRectF(15, doc.top, 180, 12), "Recommendations to improve the U-value" + ("" if first else " (cont.)"),
                  13, True)
            for kind, text, size, bold, y in blocks:
                x, w = (25, 170) if kind == "text" else (15, 180)
                _text(p, QRectF(x, y, w, _text_height(text, w, size, bold) + 0.5), text, size, bold,
                      Qt.AlignLeft | Qt.AlignTop, "#163a8a" if kind == "head" else INK)
        doc.add(paint)


def build(rep, progress=None):
    doc = _Doc(rep)
    errors = []
    _cover(doc)
    _glass_pages(doc)
    for w in rep.get("windows", []):
        title = f"{w.get('name', '')} – {w.get('description', '')}".strip(" –")
        if w.get("system"):
            title += f" using {w['system']} system"
        _divider(doc, title)
        _calc_sheet(doc, w)
        if rep.get("show_sections", True):
            _section_pages(doc, w, progress, errors)
    _suggestion_pages(doc)
    return doc, errors


def write_pdf(rep, path, progress=None) -> list:
    """Write the window report to a PDF; returns problems met on the way (empty if none)."""
    from PySide6.QtCore import QMarginsF
    from PySide6.QtGui import QPageLayout, QPageSize, QPdfWriter
    doc, errors = build(rep, progress)
    w = QPdfWriter(str(path))
    w.setResolution(300)
    w.setTitle(f"{rep.get('title', '')} {rep.get('project', '')}".strip() or "Window report")
    w.setCreator(f"Blixo {__version__}")
    w.setPageLayout(QPageLayout(QPageSize(QPageSize.A4), QPageLayout.Portrait, QMarginsF(0, 0, 0, 0)))
    painter = QPainter(w)
    try:
        full = w.pageLayout().fullRectPixels(w.resolution())
        s = min(full.width() / PAGE_W, full.height() / PAGE_H)
        n = len(doc.pages)
        for k, (fn, bg) in enumerate(doc.pages):
            if k:
                w.newPage()
            painter.save()
            painter.setTransform(QTransform().scale(s, s))
            painter.setRenderHint(QPainter.Antialiasing)
            painter.setRenderHint(QPainter.SmoothPixmapTransform)
            _background(painter, doc.background_image(bg))
            fn(painter)
            if k:
                _text(painter, QRectF(150, PAGE_H - 13, 45, 5), f"Page {k + 1} / {n}", 7, False,
                      Qt.AlignRight | Qt.AlignVCenter, "#555")
            painter.restore()
    finally:
        painter.end()
    return errors


def render_page_image(rep, index, dpi=60):
    """One page as an image (for the preview in the editor)."""
    doc, _ = build(rep)
    if not doc.pages:
        return None, 0
    index = max(0, min(index, len(doc.pages) - 1))
    img = QImage(int(PAGE_W / 25.4 * dpi), int(PAGE_H / 25.4 * dpi), QImage.Format_RGB32)
    img.fill(QColor("white"))
    painter = QPainter(img)
    try:
        s = img.width() / PAGE_W
        painter.setTransform(QTransform().scale(s, s))
        painter.setRenderHint(QPainter.Antialiasing)
        fn, bg = doc.pages[index]
        _background(painter, doc.background_image(bg))
        fn(painter)
    finally:
        painter.end()
    return img, len(doc.pages)


_ = (_r10, _Tenth)
