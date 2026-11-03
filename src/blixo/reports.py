"""Report pages: the master page and the report sheets.

A page is a dict {"name": str, "items": [item, ...]}. Items are dicts with a
"type", a box ("x", "y", "w", "h" in millimetres from the top-left corner of an
A4 portrait page) and type-specific fields:

result           model picture; "layers" switches materials, temperature,
                 isotherms, boundaries, mesh, frame (dimensions of the Uf
                 calculation) and legend
materials_table  materials used with λ, ε and area
color_scale      temperature colour scale
results_table    key figures (heat flow, L2D, ψ, fRsi, θsi,min, U-values)
frame_formula    Uf = (Φ/ΔT − Up·bp)/bf with the numbers filled in
value            one figure as text; "kind" is phi, u_panel, u_frame, l2d,
                 psi, frsi or t_si_min
text             free text; {project}, {date}, {page}, {pages}, {author} and
                 {version} are replaced
image            a picture (base64 PNG/JPEG in "data"), for example a logo
line, rect, ellipse, dimension
                 drawing objects ("color", "width")

The master page is drawn under every report page, so a letterhead placed there
appears on all pages. Both are stored in projects and templates.
"""
from __future__ import annotations

import copy

PAGE_W, PAGE_H = 210.0, 297.0

RESULT_LAYERS = ("materials", "temperature", "isotherms", "boundaries", "mesh", "frame", "legend")
LAYER_LABELS = {"materials": "Materials", "temperature": "Temperature field", "isotherms": "Isotherms",
                "boundaries": "Boundary conditions", "mesh": "Mesh", "frame": "Frame dimensions (Uf)",
                "legend": "Material legend"}
VALUE_KINDS = {"phi": "Heat flow Φ", "u_panel": "Panel U-value Up", "u_frame": "Frame U-value Uf",
               "l2d": "Thermal coupling L2D", "psi": "ψ-value", "frsi": "fRsi", "t_si_min": "θsi,min"}


def item(type_, x, y, w, h, **kw) -> dict:
    d = {"type": type_, "x": float(x), "y": float(y), "w": float(w), "h": float(h)}
    d.update(kw)
    return d


def result_item(x, y, w, h, **layers) -> dict:
    ly = {k: False for k in RESULT_LAYERS}
    ly.update(layers)
    return item("result", x, y, w, h, layers=ly)


def default_master() -> dict:
    return {"name": "Master-Report", "items": [
        item("text", 15, 10, 120, 8, text="{project}", size=11, bold=True),
        item("text", 135, 10, 60, 8, text="{date}", size=9, align="right"),
        item("line", 15, 19, 180, 0, color="#3a4a66", width=0.4),
        item("line", 15, 282, 180, 0, color="#3a4a66", width=0.3),
        item("text", 15, 284, 120, 6, text="{author}", size=7),
        item("text", 135, 284, 60, 6, text="Page {page} / {pages}", size=7, align="right"),
    ]}


def default_reports() -> list:
    return [
        {"name": "Report 1", "items": [
            item("text", 15, 24, 180, 9, text="Materials", size=13, bold=True),
            result_item(20, 36, 170, 150, materials=True),
            item("materials_table", 20, 192, 170, 80),
        ]},
        {"name": "Report 2", "items": [
            item("text", 15, 24, 180, 9, text="Isotherms and temperatures", size=13, bold=True),
            result_item(20, 36, 170, 150, temperature=True, isotherms=True),
            item("color_scale", 22, 194, 22, 78),
            item("results_table", 62, 194, 133, 80),
        ]},
        {"name": "Report 3", "items": [
            item("text", 15, 24, 180, 9, text="Frame U-value Uf (EN ISO 10077-2)", size=13, bold=True),
            result_item(20, 36, 170, 170, materials=True, frame=True),
            item("value", 25, 212, 80, 7, kind="u_panel"),
            item("value", 25, 220, 80, 7, kind="phi"),
            item("frame_formula", 20, 232, 170, 28),
        ]},
    ]


def ensure_pages(project) -> None:
    """Give a project the default master page and report pages if it has none."""
    if not project.master or "items" not in project.master:
        project.master = default_master()
    if not project.reports:
        project.reports = default_reports()


def copy_layout(src, dst) -> None:
    """Copy the master page and report layouts of a template into a project."""
    if src.master:
        dst.master = copy.deepcopy(src.master)
    if src.reports:
        dst.reports = copy.deepcopy(src.reports)
    if src.frame:
        dst.frame = copy.deepcopy(src.frame)


def new_report_name(project) -> str:
    names = {p.get("name") for p in project.reports}
    k = 1
    while f"Report {k}" in names:
        k += 1
    return f"Report {k}"
