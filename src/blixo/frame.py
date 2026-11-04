"""Frame U-value Uf of a window or curtain-wall section (EN ISO 10077-2).

The frame is calculated with an insulation panel in place of the glazing:

    Uf = (Φ / ΔT − Up · bp) / bf

Φ is the heat flow through the section, ΔT the temperature difference, Up the
1D U-value of the panel, bp the visible panel width and bf the projected frame
width. The frame is made of the "frame materials" (for example the aluminium
profiles, without glazing gaskets), and bf is the largest projection of those
materials along the panel direction.
"""
from __future__ import annotations

from dataclasses import dataclass

from shapely.geometry import Polygon
from shapely.ops import unary_union

DEFAULT_RSI, DEFAULT_RSE = 0.13, 0.04


@dataclass
class FrameResult:
    phi: float  # W/m
    delta_t: float  # K
    u_panel: float  # W/(m2K)
    b_panel: float  # mm, visible panel width
    b_frame: float  # mm, projected frame width
    d_panel: float  # mm, panel thickness
    lambda_panel: float
    rsi: float
    rse: float
    u_frame: float  # W/(m2K)
    axis: str  # "x" or "y": direction of the panel
    panel_box: tuple  # (x0, y0, x1, y1) mm
    frame_box: tuple
    frame_materials: list
    panel_material: str
    panel_sides: tuple = ()  # visible panel width on each side of the frame, mm


def frame_materials(project) -> list:
    """The frame materials chosen by the user, or the metals/plastics with λ ≥ 1 W/(mK) that are used."""
    chosen = [m for m in project.frame.get("materials", []) if m in project.materials]
    if chosen:
        return chosen
    used = list(dict.fromkeys(r.material for r in project.regions))
    return [n for n in used if project.materials[n].kind == "solid" and project.materials[n].conductivity >= 1.0
            and n != "Undefined material"]


def panel_material(project, frame=None) -> str | None:
    name = project.frame.get("panel") or ""
    used = list(dict.fromkeys(r.material for r in project.regions))
    if name in used:
        return name
    if "Panel" in used:
        return "Panel"
    frame = frame or frame_materials(project)
    best, area = None, 0.0
    for r in project.regions:
        m = project.materials.get(r.material)
        if m is None or m.kind != "solid" or r.material in frame:
            continue
        a = Polygon(r.as_tuples(), r.holes_as_tuples()).area
        if a > area:
            best, area = r.material, a
    return best


def _union(project, names):
    polys = [Polygon(r.as_tuples(), r.holes_as_tuples()).buffer(0) for r in project.regions if r.material in names]
    return unary_union(polys) if polys else None


def _touches(a, box, tol):
    x0, y0, x1, y1 = box
    return all(x0 - tol <= p[0] <= x1 + tol and y0 - tol <= p[1] <= y1 + tol for p in (a.p1, a.p2))


def frame_u_value(project, res) -> FrameResult | None:
    """Uf from a calculated model, or None when there is no frame or no panel."""
    if res is None or not res.delta_t:
        return None
    frame = frame_materials(project)
    pname = panel_material(project, frame)
    if not frame or not pname:
        return None
    fu, pu = _union(project, set(frame)), _union(project, {pname})
    if fu is None or pu is None or fu.is_empty or pu.is_empty:
        return None
    px0, py0, px1, py1 = pu.bounds
    fx0, fy0, fx1, fy1 = fu.bounds
    # the thickness comes from one panel: two panels (a sliding door's interlock) can sit at different depths
    big = max(getattr(pu, "geoms", [pu]), key=lambda g: g.area)
    bx0, by0, bx1, by1 = big.bounds
    axis = "y" if (by1 - by0) >= (bx1 - bx0) else "x"
    if axis == "y":
        d, p0, p1, f0, f1 = bx1 - bx0, py0, py1, fy0, fy1
    else:
        d, p0, p1, f0, f1 = by1 - by0, px0, px1, fx0, fx1
    bf = f1 - f0
    # visible panel width; a frame between two panels (a mullion or T-junction) counts both sides
    sides = tuple(w for w in (max(f0 - p0, 0.0), max(p1 - f1, 0.0)) if w > 0)
    # widths typed in by the user (or taken from a Flixo file) win over the measured ones
    if project.frame.get("bf"):
        bf = float(project.frame["bf"])
    if project.frame.get("bp"):
        sides = tuple(float(w) for w in project.frame["bp"] if float(w) > 0)
    bp = sum(sides)
    lam = project.materials[pname].conductivity
    # surface resistances of the conditions on the panel's surfaces
    tol = 1e-6 * max(abs(v) for v in (px0, py0, px1, py1, 1.0)) + 1e-6
    bcs = [project.boundary_conditions[a.bc] for a in project.assignments
           if a.bc in project.boundary_conditions and _touches(a, (px0, py0, px1, py1), tol)]
    bcs = [b for b in bcs if b.kind == "robin"]
    rsi = max(bcs, key=lambda b: b.temperature).resistance if bcs else DEFAULT_RSI
    rse = min(bcs, key=lambda b: b.temperature).resistance if bcs else DEFAULT_RSE
    if len({b.temperature for b in bcs}) < 2:
        rsi, rse = DEFAULT_RSI, DEFAULT_RSE
    up = 1.0 / (rsi + d / 1000.0 / lam + rse)
    phi = res.heat_in
    uf = (phi / res.delta_t - up * bp / 1000.0) / (bf / 1000.0) if bf > 0 else float("nan")
    return FrameResult(phi=phi, delta_t=res.delta_t, u_panel=up, b_panel=bp, b_frame=bf, d_panel=d,
                       lambda_panel=lam, rsi=rsi, rse=rse, u_frame=uf, axis=axis,
                       panel_box=(px0, py0, px1, py1), frame_box=(fx0, fy0, fx1, fy1),
                       frame_materials=frame, panel_material=pname, panel_sides=sides)
