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
    kind: str = "uf"  # one of U_TYPES
    error: str = ""  # why the value cannot be calculated from these inputs ("" = fine)
    u_panel_entered: bool = False

    @property
    def symbol(self) -> str:
        return U_TYPES.get(self.kind, U_TYPES["uf"])[0]

    @property
    def value(self) -> float:
        """The figure the chosen U-value type asks for."""
        return self.u_panel if self.kind == "up" else self.u_frame

    @property
    def ok(self) -> bool:
        return not self.error


# the U-values the U-value tool can calculate: key -> (symbol, description)
U_TYPES = {
    "uf": ("Uf", "Uf – frame (EN ISO 10077-2)"),
    "um": ("Um", "Um – mullion (EN ISO 12631)"),
    "ut": ("Ut", "Ut – transom (EN ISO 12631)"),
    "utj": ("Utj", "Utj – transom/mullion joint, 2 constructions (EN ISO 12631)"),
    "u1": ("U", "U – one construction, U = Φ / (ΔT · b)"),
    "up": ("Up", "Up – panel, one-dimensional"),
    "nfrc_frame": ("Uframe", "Uframe – frame U-factor (NFRC 100)"),
    "nfrc_edge": ("Uedge", "Uedge – edge-of-glass U-factor (NFRC 100)"),
    "nfrc_cog": ("Ucog", "Ucog – centre-of-glass U-factor (NFRC 100, from the model)"),
}
NFRC_KINDS = ("nfrc_frame", "nfrc_edge", "nfrc_cog")
# where the panel sits next to the frame; "auto" counts every side that has panel
SUBKINDS = {"auto": "Automatic (every side with panel)", "low": "Panel left / below the frame",
            "high": "Panel right / above the frame"}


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


def frame_u_value(project, res, spec: dict | None = None) -> FrameResult | None:
    """The U-value chosen in spec (default: project.frame) from a calculated model.

    Returns None when there are no results or nothing to work with. When the inputs do not fit
    the model, the result carries a message in .error and its figures must not be used."""
    if res is None:
        return None
    from .standards import is_nfrc
    spec = dict(project.frame if spec is None else spec)
    kind = spec.get("type") or ("nfrc_frame" if is_nfrc(project) else "uf")
    if kind not in U_TYPES:
        kind = "uf"
    if kind in NFRC_KINDS:
        return _nfrc(project, res, spec, kind)
    saved = project.frame
    project.frame = spec
    try:
        fr = _calc(project, res, spec, kind)
    finally:
        project.frame = saved
    return fr


def _nfrc(project, res, spec, kind) -> FrameResult | None:
    """Uframe / Uedge (NFRC 100) in the form the report and the U-value dialog use."""
    from .nfrc import nfrc_u_factors
    nspec = dict(project.nfrc)
    if spec.get("glazing"):
        nspec["glazing"] = spec["glazing"]
    n = nfrc_u_factors(project, res, nspec)
    if n is None:
        return None
    errors = [n.error] if n.error else []
    if kind in ("nfrc_edge", "nfrc_cog") and not n.sides and not errors:
        errors.append("There is no glazing beside the frame on the interior surface, so there is no edge of glass.")
    if kind == "nfrc_cog" and not errors and not n.b_cog:
        errors.append(f"The glazing ends within the {n.edge:g} mm edge band: model it longer to get the centre of "
                      f"glass.")
    edge = kind == "nfrc_edge"
    lo, hi = n.frame_range
    box = (lo, 0.0, hi, 0.0) if n.axis == "x" else (0.0, lo, 0.0, hi)
    phi, b, u = {"nfrc_frame": (n.phi_frame, n.b_frame, n.u_frame),
                 "nfrc_edge": (n.phi_edge, n.edge * n.sides, n.u_edge),
                 "nfrc_cog": (n.phi_cog, n.b_cog, n.u_cog)}[kind]
    return FrameResult(phi=phi, delta_t=n.delta_t, u_panel=float("nan"),
                       b_panel=0.0, b_frame=b, d_panel=0.0,
                       lambda_panel=0.0, rsi=DEFAULT_RSI, rse=DEFAULT_RSE,
                       u_frame=u, axis="y" if n.axis == "x" else "x",
                       panel_box=box, frame_box=box, frame_materials=[], panel_material=", ".join(n.glazing),
                       kind=kind, error=" ".join(errors))


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _calc(project, res, spec, kind) -> FrameResult | None:
    sym = U_TYPES[kind][0]
    frame = frame_materials(project)
    pname = panel_material(project, frame)
    errors = []
    if not res.delta_t:
        errors.append("ΔT is zero: give the interior and exterior sides different temperatures.")
    chosen = [m for m in spec.get("materials", []) if m in project.materials]
    if spec.get("materials") and not chosen:
        errors.append("None of the ticked frame materials is used in the model.")
    if kind != "u1" and not pname:
        return None if not frame else _bad(res, kind, frame, "", "Choose the panel material.")
    if kind != "u1" and pname in frame:
        errors.append(f"The panel material “{pname}” is also ticked as a frame material.")
    if not frame and kind != "up":
        return None
    fu = _union(project, set(frame)) if frame else None
    if kind == "u1":
        allu = _union(project, {r.material for r in project.regions})
        from .analysis import heat_flow_axis
        flow = heat_flow_axis(project)
        x0, y0, x1, y1 = allu.bounds
        width = (x1 - x0) if flow == "y" else (y1 - y0)
        b = _num(spec.get("bf")) or width
        if b <= 0:
            errors.append("The width b must be greater than zero.")
        u = res.heat_in / res.delta_t / (b / 1000.0) if (res.delta_t and b > 0) else float("nan")
        return FrameResult(phi=res.heat_in, delta_t=res.delta_t, u_panel=float("nan"), b_panel=0.0, b_frame=b,
                           d_panel=0.0, lambda_panel=0.0, rsi=DEFAULT_RSI, rse=DEFAULT_RSE, u_frame=u,
                           axis="x" if flow == "y" else "y", panel_box=(x0, y0, x1, y1), frame_box=(x0, y0, x1, y1),
                           frame_materials=frame, panel_material=pname or "", kind=kind, error=" ".join(errors))
    pu = _union(project, {pname})
    if pu is None or pu.is_empty:
        return _bad(res, kind, frame, pname, f"The panel material “{pname}” is not used in the model.")
    px0, py0, px1, py1 = pu.bounds
    if fu is None or fu.is_empty:
        fx0, fy0, fx1, fy1 = px0, py0, px0, py0
    else:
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
    low, high = max(f0 - p0, 0.0), max(p1 - f1, 0.0)
    sub = spec.get("subkind") or "auto"
    side_name = {"low": "left of / below", "high": "right of / above"}
    if sub == "low":
        sides = (low,) if low > 0 else ()
    elif sub == "high":
        sides = (high,) if high > 0 else ()
    else:
        sides = tuple(w for w in (low, high) if w > 0)
    if not sides and kind != "up":
        if sub in side_name:
            errors.append(f"There is no panel {side_name[sub]} the frame. Choose the other side.")
        else:
            errors.append("The panel does not stick out beside the frame materials, so bp is zero.")
    if kind == "utj" and sub == "auto" and len(sides) > 1:
        errors.append("Utj uses two constructions: choose on which side of the frame the panel is.")
    # widths typed in by the user (or taken from a Flixo file) win over the measured ones
    typed_bf = _num(spec.get("bf"))
    if spec.get("bf") not in (None, "", 0) and (typed_bf is None or typed_bf <= 0):
        errors.append("The frame width bf must be a number greater than zero.")
    elif typed_bf:
        bf = typed_bf
    if spec.get("bp"):
        typed = [_num(w) for w in spec["bp"]]
        if any(w is None or w <= 0 for w in typed):
            errors.append("Each panel width bp must be a number greater than zero.")
        else:
            measured = sum(sides) if sides else max(low, high)
            if sum(typed) > (p1 - p0) + 1e-6:
                errors.append(f"The panel width bp ({sum(typed):g} mm) is longer than the panel in the model "
                              f"({p1 - p0:.1f} mm).")
            elif measured and sum(typed) > measured + 0.5:
                errors.append(f"The panel width bp ({sum(typed):g} mm) is longer than the visible panel beside the "
                              f"frame ({measured:.1f} mm).")
            sides = tuple(typed)
    bp = sum(sides)
    if kind != "up" and bf <= 0:
        errors.append("The frame materials have no width beside the panel: check the ticked frame materials.")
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
    typed_up = _num(spec.get("up"))
    entered = False
    if spec.get("up") not in (None, ""):
        if typed_up is None or typed_up <= 0:
            errors.append("The panel U-value Up must be a number greater than zero.")
        else:
            up, entered = typed_up, True
    phi = res.heat_in
    uf = (phi / res.delta_t - up * bp / 1000.0) / (bf / 1000.0) if (bf > 0 and res.delta_t) else float("nan")
    if kind != "up" and not errors and uf < 0:
        errors.append(f"{sym} comes out negative: Up·bp is larger than Φ/ΔT. Check the panel width bp, the panel "
                      f"U-value and the boundary conditions.")
    return FrameResult(phi=phi, delta_t=res.delta_t, u_panel=up, b_panel=bp, b_frame=bf, d_panel=d,
                       lambda_panel=lam, rsi=rsi, rse=rse, u_frame=uf, axis=axis,
                       panel_box=(px0, py0, px1, py1), frame_box=(fx0, fy0, fx1, fy1),
                       frame_materials=frame, panel_material=pname, panel_sides=sides, kind=kind,
                       error=" ".join(errors), u_panel_entered=entered)



def _bad(res, kind, frame, pname, msg) -> FrameResult:
    nan = float("nan")
    return FrameResult(phi=res.heat_in, delta_t=res.delta_t, u_panel=nan, b_panel=0.0, b_frame=0.0, d_panel=0.0,
                       lambda_panel=0.0, rsi=DEFAULT_RSI, rse=DEFAULT_RSE, u_frame=nan, axis="x",
                       panel_box=(0, 0, 0, 0), frame_box=(0, 0, 0, 0), frame_materials=frame,
                       panel_material=pname, kind=kind, error=msg)
