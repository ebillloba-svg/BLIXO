"""Run a complete thermal analysis of a project and derive key figures."""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Callable, Optional

import numpy as np

from . import cavity
from .geometry import build_pslg, insert_points, region_polygons, scale_of, visible_regions
from .mesh import Mesh, Mesher
from .bcpoints import apply_points, effective_bc
from .model import Project
from .solver import FIXED_T_H, EdgeLoad, edge_heat_flow, error_indicator, gradients, solve


@dataclass
class BoundaryResult:
    name: str
    heat_flow: float  # W/m into the section (negative = leaving)
    length: float  # m
    length_x: float  # m, projected onto x
    length_y: float  # m, projected onto y
    t_min: float
    t_max: float
    t_mean: float
    t_inf: float = 0.0


@dataclass
class TagResult(BoundaryResult):
    u_total: Optional[float] = None
    u_x: Optional[float] = None
    u_y: Optional[float] = None


@dataclass
class Results:
    mesh: Mesh
    temperatures: np.ndarray
    flux: np.ndarray  # (m, 2) W/m2 per element
    conductivities: np.ndarray  # (m, 2) kx, ky per element (W/mK)
    boundaries: dict
    tags: dict
    heat_in: float
    heat_out: float
    t_interior: float
    t_exterior: float
    delta_t: float
    l2d: float
    psi: Optional[float]
    f_rsi: Optional[float]
    t_si_min: Optional[float]
    t_si_min_at: Optional[tuple]
    error_estimate: float
    history: list = field(default_factory=list)
    warnings: list = field(default_factory=list)
    equivalent_conductivity: dict = field(default_factory=dict)
    elapsed: float = 0.0
    standard: str = "iso10077"
    # per boundary edge of the mesh (aligned with mesh.boundary_edges): heat flow into the
    # section (W/m), the assignment that owns it (-1 = none) and the region it belongs to
    edge_flow: Optional[np.ndarray] = None
    edge_owner: Optional[np.ndarray] = None
    edge_region: Optional[np.ndarray] = None
    # cavity region index -> (ΔT, T_mean) used for its equivalent conductivity
    cavity_conditions: dict = field(default_factory=dict)

    @property
    def imbalance(self) -> float:
        tot = max(abs(self.heat_in), abs(self.heat_out), 1e-30)
        return abs(self.heat_in + self.heat_out) / tot

    def temperature_at(self, x_mm: float, y_mm: float) -> float:
        import matplotlib.tri as mtri
        tri = mtri.Triangulation(self.mesh.nodes[:, 0], self.mesh.nodes[:, 1], self.mesh.triangles)
        interp = mtri.LinearTriInterpolator(tri, self.temperatures)
        v = interp(x_mm, y_mm)
        if np.ma.is_masked(v):
            # point on the outside boundary: use the nearest node
            d = np.linalg.norm(self.mesh.nodes - [x_mm, y_mm], axis=1)
            return float(self.temperatures[d.argmin()])
        return float(v)


def heat_flow_axis(project: Project) -> str:
    """The drawing axis the heat flows along ("x" or "y"): from the warm to the cold surfaces.

    Air cavities take their thickness d along this axis (EN ISO 10077-2)."""
    temps = [project.boundary_conditions[a.bc].temperature for a in project.assignments
             if a.bc in project.boundary_conditions
             and project.boundary_conditions[a.bc].kind in ("robin", "temperature")]
    if len(set(temps)) < 2:
        return "x"
    mid = (max(temps) + min(temps)) / 2
    acc = {True: np.zeros(3), False: np.zeros(3)}
    for a in project.assignments:
        bc = project.boundary_conditions.get(a.bc)
        if bc is None or bc.kind not in ("robin", "temperature"):
            continue
        p1, p2 = np.asarray(a.p1, float), np.asarray(a.p2, float)
        w = float(np.hypot(*(p2 - p1)))
        c = (p1 + p2) / 2
        acc[bc.temperature > mid] += (c[0] * w, c[1] * w, w)
    if acc[True][2] <= 0 or acc[False][2] <= 0:
        return "x"
    warm, cold = acc[True][:2] / acc[True][2], acc[False][:2] / acc[False][2]
    dx, dy = abs(warm[0] - cold[0]), abs(warm[1] - cold[1])
    return "y" if dy > dx else "x"


def _region_conductivities(project: Project, polys, axes: Optional[dict] = None,
                           conditions: Optional[dict] = None) -> tuple:
    """Conductivities per region. Air cavities take their thickness d along their own
    heat flow axis (axes[idx], "x" or "y"); before the first solution the overall axis is used.

    With the NFRC 100 standard the cavities use the ISO 15099 frame cavity model, with the
    temperature difference and mean temperature of each cavity (conditions[idx] = (ΔT, T_m));
    before the first solution THERM's defaults ΔT = 10 K and T_m = 10 °C are used."""
    from .standards import is_nfrc
    kx, ky, eq = [], [], {}
    axis = heat_flow_axis(project)
    axes = axes or {}
    conditions = conditions or {}
    nfrc = is_nfrc(project)
    for idx, (r, p) in enumerate(zip(project.regions, polys)):
        m = project.materials[r.material]
        if m.kind == "cavity":
            x0, y0, x1, y1 = p.bounds
            along, across = (x1 - x0, y1 - y0) if axes.get(idx, axis) == "x" else (y1 - y0, x1 - x0)
            if nfrc:
                dt, tm = conditions.get(idx, (10.0, 10.0))
                lam = cavity.equivalent_conductivity_iso15099(
                    along * 1e-3, across * 1e-3, p.area * 1e-6,
                    direction=m.cavity_direction, ventilation=m.cavity_ventilation,
                    eps1=m.emissivity, eps2=m.cavity_emissivity_2, delta_t=dt, t_mean_c=tm)
            else:
                lam = cavity.equivalent_conductivity(
                    along * 1e-3, across * 1e-3, p.area * 1e-6,
                    direction=m.cavity_direction, ventilation=m.cavity_ventilation,
                    eps1=m.emissivity, eps2=m.cavity_emissivity_2)
            kx.append(lam)
            ky.append(lam)
            eq[idx] = lam
        else:
            kx.append(m.kx)
            ky.append(m.ky)
    return np.array(kx), np.array(ky), eq


def cavity_axes(mesh: Mesh, T: np.ndarray, cavities) -> dict:
    """The axis ("x" or "y") along which heat flows through each cavity region, from the temperature field.

    EN ISO 10077-2 takes a cavity's thickness d in its own heat flow direction. In a frame the
    heat can run across one chamber and along the next, so each cavity gets its own direction."""
    area, gx, gy = gradients(mesh.nodes, mesh.triangles, T)
    out = {}
    for idx in cavities:
        sel = mesh.tri_region == idx
        if not sel.any():
            continue
        mx, my = (area[sel] * gx[sel]).sum(), (area[sel] * gy[sel]).sum()
        out[idx] = "x" if abs(mx) > abs(my) else "y"
    return out


def cavity_conditions(mesh: Mesh, T: np.ndarray, cavities, axes: dict) -> dict:
    """(ΔT, T_mean) of each cavity region from the temperature field.

    ΔT is the difference between the mean temperatures of the two faces normal to the cavity's
    heat flow axis (nodes within 10 % of the extent from each face), T_mean the area-weighted mean."""
    out = {}
    P = mesh.nodes
    for idx in cavities:
        sel = mesh.tri_region == idx
        if not sel.any():
            continue
        tris = mesh.triangles[sel]
        nodes = np.unique(tris)
        k = 0 if axes.get(idx, "x") == "x" else 1
        c = P[nodes, k]
        lo, hi = c.min(), c.max()
        band = 0.1 * (hi - lo)
        if hi - lo <= 0:
            continue
        t_lo = T[nodes[c <= lo + band]].mean()
        t_hi = T[nodes[c >= hi - band]].mean()
        tm = T[tris].mean()
        out[idx] = (float(max(abs(t_hi - t_lo), 0.1)), float(tm))
    return out


def boundary_edge_regions(mesh: Mesh) -> np.ndarray:
    """The region index of the triangle each boundary edge belongs to."""
    T = mesh.triangles
    e = np.sort(np.vstack([T[:, [0, 1]], T[:, [1, 2]], T[:, [2, 0]]]), axis=1)
    reg = np.tile(mesh.tri_region, 3)
    n = int(mesh.n_nodes)
    key = e[:, 0].astype(np.int64) * n + e[:, 1]
    order = np.argsort(key)
    bk = np.sort(mesh.boundary_edges, axis=1)
    bkey = bk[:, 0].astype(np.int64) * n + bk[:, 1]
    pos = np.searchsorted(key[order], bkey)
    pos = np.clip(pos, 0, len(order) - 1)
    out = reg[order[pos]]
    out[key[order[pos]] != bkey] = -1
    return out


def surface_h(bc, t_surface, emissivity) -> np.ndarray:
    """Surface heat transfer coefficient of an NFRC-style condition per edge (convection + radiation)."""
    t_surface = np.asarray(t_surface, float)
    if bc.convection == "natural":
        hc = cavity.natural_convection_h(t_surface, bc.temperature, bc.height or 1.0)
    else:
        hc = np.full(len(t_surface), bc.h)
    if bc.radiation:
        hc = hc + cavity.radiative_h(np.asarray(emissivity, float), t_surface, bc.temperature)
    return hc


def _edge_assignments(project: Project, mesh: Mesh, tol: float) -> np.ndarray:
    """Index of the assignment that applies to each boundary edge (-1 = none)."""
    E = mesh.boundary_edges
    P = mesh.nodes
    a = P[E[:, 0]]
    b = P[E[:, 1]]
    owner = -np.ones(len(E), int)
    for k, asg in enumerate(project.assignments):
        p1 = np.asarray(asg.p1, float)
        p2 = np.asarray(asg.p2, float)
        owner[_on_segment(a, p1, p2, tol) & _on_segment(b, p1, p2, tol)] = k
    return owner


def _on_segment(pts, p1, p2, tol):
    d = p2 - p1
    L2 = float(d @ d)
    if L2 == 0:
        return np.zeros(len(pts), bool)
    t = ((pts - p1) @ d) / L2
    proj = p1 + np.outer(np.clip(t, 0, 1), d)
    return np.linalg.norm(pts - proj, axis=1) <= tol


def analyse(project: Project, progress: Optional[Callable[[str, float], None]] = None) -> Results:
    t0 = time.time()
    apply_points(project)
    problems = project.validate()
    if problems:
        raise ValueError("\n".join(problems))
    say = progress or (lambda msg, frac: None)

    polys = region_polygons(project)
    vis = visible_regions(polys)
    V, S = build_pslg(polys)
    scale = scale_of(polys)
    tol = scale * 1e-7
    V, S = insert_points(V, S, [p for a in project.assignments for p in (a.p1, a.p2)], tol)
    kx_r, ky_r, eq = _region_conductivities(project, vis)

    settings = project.mesh
    say("Meshing", 0.05)
    mesher = Mesher(V, S, vis, max_size=settings.max_size or None, min_angle=settings.min_angle,
                    max_nodes=settings.max_nodes)

    bc_by_asg = [effective_bc(project.boundary_conditions[a.bc], a.zone) for a in project.assignments]
    emissivity_r = np.array([project.materials[r.material].emissivity for r in project.regions] + [0.9])
    active_t = [bc.temperature for bc in bc_by_asg if bc.kind in ("robin", "temperature")]
    t_mid = 0.5 * (max(active_t) + min(active_t)) if active_t else 0.0
    conditions: dict = {}
    history = []
    q_prev = None
    iterations = settings.max_iterations if settings.adaptive else 1
    axes: dict = {}
    max_passes = max(iterations, 1) + 3  # room to settle the cavity directions
    it = -1
    while it + 1 < max_passes:
        it += 1
        mesh = mesher.mesh()
        kx = kx_r[mesh.tri_region]
        ky = ky_r[mesh.tri_region]
        owner = _edge_assignments(project, mesh, tol)
        edge_region = boundary_edge_regions(mesh)
        loads, load_asg, nonlinear = [], [], []
        for k, bc in enumerate(bc_by_asg):
            if bc.kind == "adiabatic":
                continue
            sel = owner == k
            edges = mesh.boundary_edges[sel]
            h = FIXED_T_H if bc.kind == "temperature" else (bc.h if bc.kind == "robin" else 0.0)
            q = bc.heat_flux if bc.kind == "flux" else 0.0
            if bc.nonlinear and len(edges):
                eps = emissivity_r[edge_region[sel]]
                # first guess of the surface temperature: a fifth of the way to the middle
                h = surface_h(bc, np.full(len(edges), bc.temperature + 0.2 * (t_mid - bc.temperature)), eps)
                nonlinear.append((len(loads), bc, eps))
            loads.append(EdgeLoad(edges, h, bc.temperature, q))
            load_asg.append(k)
        say(f"Solving (pass {it + 1}, {mesh.n_nodes} nodes)", 0.1 + 0.8 * it / max(iterations, 1))
        T = solve(mesh.nodes, mesh.triangles, kx, ky, loads)
        # NFRC surfaces: convection and radiation depend on the surface temperature
        for _ in range(30 if nonlinear else 0):
            for li, bc, eps in nonlinear:
                e = loads[li].edges
                loads[li].h = surface_h(bc, 0.5 * (T[e[:, 0]] + T[e[:, 1]]), eps)
            T_new = solve(mesh.nodes, mesh.triangles, kx, ky, loads)
            change = float(np.abs(T_new - T).max())
            T = T_new
            if change < 1e-5:
                break
        q_in = 0.0
        for ld in loads:
            qe, _ = edge_heat_flow(mesh.nodes, T, ld)
            q_in += qe[qe > 0].sum()
        eta2, rel = error_indicator(mesh.nodes, mesh.triangles, T, kx, ky, mesh.tri_region)
        history.append({"pass": it + 1, "nodes": int(mesh.n_nodes), "elements": int(mesh.n_elements),
                        "heat_flow": float(q_in), "error": rel})
        # each cavity's thickness follows its own heat flow direction (found from this solution)
        new_axes = cavity_axes(mesh, T, eq) if eq else {}
        settled = new_axes == axes
        if eq and project.standard == "nfrc100":
            # ISO 15099 cavities also follow their own ΔT and mean temperature
            new_cond = cavity_conditions(mesh, T, eq, new_axes)
            _, _, eq_new = _region_conductivities(project, vis, new_axes, new_cond)
            settled = settled and all(abs(eq_new[i] - eq[i]) <= 0.002 * eq[i] for i in eq)
            conditions = new_cond
        settled = settled or it >= max(iterations, 1) + 2
        if not settled:
            axes = new_axes
            kx_r, ky_r, eq = _region_conductivities(project, vis, axes, conditions)
        converged = (q_prev is not None and it >= 3 and rel < 0.05 and
                     abs(q_in - q_prev) <= settings.tolerance * max(abs(q_in), 1e-30))
        done = converged or it >= iterations - 1 or mesh.n_nodes > settings.max_nodes * 0.5
        if done and settled:
            break
        q_prev = q_in if settled else None
        if done:
            continue  # same mesh, new cavity conductivities
        # Doerfler marking: refine the elements holding half of the error
        order = np.argsort(-eta2)
        cum = np.cumsum(eta2[order])
        n_mark = int(np.searchsorted(cum, 0.5 * cum[-1]) + 1)
        mesher.refine(order[:max(n_mark, 1)])

    say("Post-processing", 0.95)
    area, gx, gy = gradients(mesh.nodes, mesh.triangles, T)
    flux = np.c_[-kx * gx, -ky * gy]

    # boundary results per condition name and per U-value tag
    t_inf_values = [bc.temperature for bc in bc_by_asg if bc.kind != "adiabatic"]
    t_int = max(t_inf_values)
    t_ext = min(t_inf_values)
    delta_t = project.delta_t if project.delta_t else (t_int - t_ext)

    def collect(edge_mask, name, t_inf):
        E = mesh.boundary_edges[edge_mask]
        P = mesh.nodes * 1e-3
        if len(E) == 0:
            return None
        d = P[E[:, 1]] - P[E[:, 0]]
        L = np.linalg.norm(d, axis=1)
        tv = T[np.unique(E)]
        return dict(name=name, length=float(L.sum()), length_x=float(np.abs(d[:, 0]).sum()),
                    length_y=float(np.abs(d[:, 1]).sum()), t_min=float(tv.min()), t_max=float(tv.max()),
                    t_mean=float((0.5 * (T[E[:, 0]] + T[E[:, 1]]) * L).sum() / L.sum()), t_inf=t_inf)

    asg_flow = np.zeros(len(project.assignments))
    edge_flow = np.zeros(len(mesh.boundary_edges))
    for ld, k in zip(loads, load_asg):
        qe, _ = edge_heat_flow(mesh.nodes, T, ld)
        asg_flow[k] = qe.sum()
        edge_flow[owner == k] = qe

    boundaries = {}
    for name in dict.fromkeys(a.bc for a in project.assignments):
        ks = [k for k, a in enumerate(project.assignments) if a.bc == name]
        info = collect(np.isin(owner, ks), name, project.boundary_conditions[name].temperature)
        if info:
            boundaries[name] = BoundaryResult(heat_flow=float(asg_flow[ks].sum()), **info)

    tags = {}
    for tag in dict.fromkeys(a.tag for a in project.assignments if a.tag):
        ks = [k for k, a in enumerate(project.assignments) if a.tag == tag]
        info = collect(np.isin(owner, ks), tag, project.boundary_conditions[project.assignments[ks[0]].bc].temperature)
        if not info:
            continue
        qf = float(asg_flow[ks].sum())
        tr = TagResult(heat_flow=qf, **info)
        if delta_t:
            tr.u_total = abs(qf) / (delta_t * tr.length) if tr.length else None
            tr.u_x = abs(qf) / (delta_t * tr.length_x) if tr.length_x > 1e-12 else None
            tr.u_y = abs(qf) / (delta_t * tr.length_y) if tr.length_y > 1e-12 else None
        tags[tag] = tr

    heat_in = float(asg_flow[asg_flow > 0].sum())
    heat_out = float(asg_flow[asg_flow < 0].sum())
    l2d = heat_in / delta_t if delta_t else 0.0
    psi = None
    if project.psi_references and delta_t:
        psi = l2d - sum(r.u_value * r.length * 1e-3 for r in project.psi_references)

    # minimum interior surface temperature and fRsi
    f_rsi = t_si_min = at = None
    warm = [k for k, bc in enumerate(bc_by_asg) if bc.kind != "adiabatic" and bc.temperature == t_int]
    if warm and delta_t:
        E = mesh.boundary_edges[np.isin(owner, warm)]
        if len(E):
            nodes = np.unique(E)
            i = nodes[T[nodes].argmin()]
            t_si_min = float(T[i])
            at = (float(mesh.nodes[i, 0]), float(mesh.nodes[i, 1]))
            f_rsi = (t_si_min - t_ext) / (t_int - t_ext) if t_int > t_ext else None

    warnings = list(mesh.warnings)
    if project.standard == "nfrc100" and not any(bc.nonlinear for bc in bc_by_asg):
        warnings.append("NFRC 100 is chosen but no NFRC boundary condition is assigned: assign the NFRC 100 "
                        "interior and exterior conditions (21 °C / -18 °C, film coefficients with radiation).")
    if history and history[-1]["error"] > 0.1:
        warnings.append(f"Estimated discretisation error {history[-1]['error']:.1%} is above 10%.")
    res = Results(mesh=mesh, temperatures=T, flux=flux, conductivities=np.c_[kx, ky],
                  boundaries=boundaries, tags=tags, heat_in=heat_in, heat_out=heat_out,
                  t_interior=t_int, t_exterior=t_ext, delta_t=delta_t, l2d=l2d, psi=psi, f_rsi=f_rsi,
                  t_si_min=t_si_min, t_si_min_at=at, error_estimate=history[-1]["error"],
                  history=history, warnings=warnings, equivalent_conductivity=eq,
                  elapsed=time.time() - t0, standard=project.standard, edge_flow=edge_flow,
                  edge_owner=owner, edge_region=edge_region, cavity_conditions=dict(conditions))
    if res.imbalance > 0.01:
        res.warnings.append(f"Heat balance error {res.imbalance:.2%}.")
    say("Done", 1.0)
    return res
