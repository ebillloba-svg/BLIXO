"""NFRC 100 frame and edge-of-glass U-factors (the THERM method).

THERM tags the interior surface of a cross-section: the "Frame" part runs over the interior frame
surface up to the sight line, the "Edge" part over the 63.5 mm (2.5 in) of glazing next to the
sight line. Each U-factor is the heat flow through its part of the interior surface divided by ΔT
and by its length projected onto the glazing plane:

    U_frame = Φ_frame / (ΔT · b_frame)        U_edge = Φ_edge / (ΔT · 63.5 mm · sides)

Blixo finds the parts itself. The interior surface is every edge with the warmest boundary
condition. Edges of the glazing materials are glazing, everything else is frame; the sight line is
where the interior surface goes from frame to glazing. A frame between two glazings (a mullion or
a meeting rail) has a sight line and an edge-of-glass band on each side.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from .standards import NFRC_EDGE_OF_GLASS


@dataclass
class NfrcResult:
    u_frame: float  # W/(m²K)
    u_edge: float  # W/(m²K), nan when there is no glazing beside the frame
    phi_frame: float  # W/m through the interior frame surface
    phi_edge: float  # W/m through the edge-of-glass band(s)
    b_frame: float  # mm, projected frame width (interior surface up to the sight line)
    edge: float  # mm, width of one edge-of-glass band
    sides: int  # number of edge-of-glass bands
    delta_t: float
    axis: str  # "x" or "y": the glazing plane runs along this axis
    frame_range: tuple  # (s0, s1) mm along the axis
    sight_lines: list = field(default_factory=list)  # mm along the axis
    glazing: list = field(default_factory=list)
    error: str = ""
    u_cog: float = float("nan")  # W/(m²K), centre of glass: the glazing beyond the edge band
    phi_cog: float = float("nan")
    b_cog: float = 0.0  # mm, summed over the sides

    @property
    def ok(self) -> bool:
        return not self.error


def glazing_materials(project, spec: dict | None = None) -> list:
    """The glazing materials: chosen in the NFRC settings, else the used materials of the "Glazing"
    category (glass, spacers…), else the panel of the frame calculation."""
    spec = project.nfrc if spec is None else spec
    used = list(dict.fromkeys(r.material for r in project.regions))
    chosen = [m for m in spec.get("glazing", []) if m in used]
    if chosen:
        return chosen
    glz = [m for m in used if project.materials[m].category == "Glazing" and project.materials[m].kind == "solid"]
    if glz:
        return glz
    from .frame import panel_material
    pm = panel_material(project)
    return [pm] if pm else []


def nfrc_u_factors(project, res, spec: dict | None = None) -> NfrcResult | None:
    """Frame and edge-of-glass U-factors from a calculated model, or None without results."""
    if res is None or res.edge_flow is None:
        return None
    spec = dict(project.nfrc if spec is None else spec)
    edge_len = _num(spec.get("edge")) or NFRC_EDGE_OF_GLASS
    glazing = glazing_materials(project, spec)
    nan = float("nan")
    mesh = res.mesh

    def bad(msg, axis="x"):
        return NfrcResult(nan, nan, nan, nan, 0.0, edge_len, 0, res.delta_t, axis, (0.0, 0.0), [], glazing, msg)

    if not res.delta_t:
        return bad("ΔT is zero: give the interior and exterior sides different temperatures.")
    warm_k = [k for k, a in enumerate(project.assignments)
              if a.bc in project.boundary_conditions
              and project.boundary_conditions[a.bc].kind in ("robin", "temperature")
              and project.boundary_conditions[a.bc].temperature == res.t_interior]
    sel = np.isin(res.edge_owner, warm_k)
    if not sel.any():
        return bad("No interior surface: assign the interior boundary condition first.")
    E = mesh.boundary_edges[sel]
    flow = res.edge_flow[sel]
    names = [project.regions[i].material if 0 <= i < len(project.regions) else "" for i in res.edge_region[sel]]
    is_glz = np.array([n in glazing for n in names])
    P = mesh.nodes
    if not glazing or not is_glz.any():
        return bad("No glazing on the interior surface: choose the glazing materials (NFRC settings).")
    # the glazing plane runs along the larger extent of the glazing's interior surface
    g = P[np.unique(E[is_glz])]
    axis = "x" if np.ptp(g[:, 0]) >= np.ptp(g[:, 1]) else "y"
    k = 0 if axis == "x" else 1
    s0 = np.minimum(P[E[:, 0], k], P[E[:, 1], k])
    s1 = np.maximum(P[E[:, 0], k], P[E[:, 1], k])
    if is_glz.all():
        return bad("The whole interior surface is glazing: there is no frame surface.", axis)
    fmin, fmax = float(s0[~is_glz].min()), float(s1[~is_glz].max())
    tol = 1e-6 * max(1.0, float(np.abs(P).max()))
    gmin, gmax = float(s0[is_glz].min()), float(s1[is_glz].max())
    sides = []
    if gmax > fmax + tol:
        sides.append(("high", fmax))
    if gmin < fmin - tol:
        sides.append(("low", fmin))

    def flow_in(a, b):
        """Heat flow through the interior surface between a and b along the axis (edges split pro rata)."""
        length = s1 - s0
        overlap = np.clip(np.minimum(s1, b) - np.maximum(s0, a), 0.0, None)
        frac = np.where(length > tol, overlap / np.where(length > tol, length, 1.0),
                        ((s0 >= a - tol) & (s0 <= b + tol)).astype(float))
        return float((flow * frac).sum())

    bf = fmax - fmin
    phi_f = flow_in(fmin, fmax)
    # edges lying exactly on the sight line with no projected length were counted for the frame
    phi_e = 0.0
    errors = []
    phi_c, b_c = 0.0, 0.0
    for side, sl in sides:
        # centre of glass: from the end of the edge band to the end of the modelled glazing
        ca, cb = (sl + edge_len, gmax) if side == "high" else (gmin, sl - edge_len)
        if cb - ca > 1.0:
            mask = (s0 >= sl - tol) if side == "high" else (s1 <= sl + tol)
            phi_c += _flow_masked(s0, s1, flow, mask & is_glz, ca, cb, tol)
            b_c += cb - ca
    for side, sl in sides:
        a, b = (sl, sl + edge_len) if side == "high" else (sl - edge_len, sl)
        if (side == "high" and gmax < b - 0.01) or (side == "low" and gmin > a + 0.01):
            reach = (gmax - sl) if side == "high" else (sl - gmin)
            errors.append(f"The glazing reaches only {reach:.1f} mm past the sight line; NFRC needs at least "
                          f"{edge_len:g} mm for the edge-of-glass band (model the glazing longer).")
        # only the glazing beyond the sight line belongs to the edge band
        mask = (s0 >= sl - tol) if side == "high" else (s1 <= sl + tol)
        phi_e += _flow_masked(s0, s1, flow, mask, a, b, tol)
    if bf <= 0:
        errors.append("The interior frame surface has no width along the glazing plane.")
    u_f = abs(phi_f) / (res.delta_t * bf / 1000.0) if bf > 0 else nan
    u_e = abs(phi_e) / (res.delta_t * edge_len * len(sides) / 1000.0) if sides else nan
    return NfrcResult(u_frame=u_f, u_edge=u_e, phi_frame=abs(phi_f), phi_edge=abs(phi_e), b_frame=bf,
                      edge=edge_len, sides=len(sides), delta_t=res.delta_t, axis=axis,
                      frame_range=(fmin, fmax), sight_lines=[sl for _, sl in sides], glazing=glazing,
                      error=" ".join(errors),
                      u_cog=abs(phi_c) / (res.delta_t * b_c / 1000.0) if b_c > 0 else nan,
                      phi_cog=abs(phi_c) if b_c > 0 else nan, b_cog=b_c)


def _flow_masked(s0, s1, flow, mask, a, b, tol):
    length = s1 - s0
    overlap = np.clip(np.minimum(s1, b) - np.maximum(s0, a), 0.0, None)
    frac = np.where(length > tol, overlap / np.where(length > tol, length, 1.0), 0.0)
    return float((flow * frac * mask).sum())


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None
