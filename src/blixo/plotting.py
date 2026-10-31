"""Result plots drawn with matplotlib (used by the GUI and the PDF report)."""
from __future__ import annotations

import matplotlib.tri as mtri
import numpy as np
from matplotlib.collections import LineCollection
from matplotlib.patches import PathPatch
from matplotlib.path import Path

from .geometry import region_polygons, visible_regions

VIEWS = {
    "materials": "Materials",
    "temperature": "Temperature",
    "isotherms": "Isotherms",
    "flux": "Heat flux",
    "infrared": "Infrared view",
    "frsi": "Temperature factor",
    "mesh": "Mesh",
}


def _triangulation(res):
    m = res.mesh
    return mtri.Triangulation(m.nodes[:, 0], m.nodes[:, 1], m.triangles)


def draw_geometry(ax, project, fill=True, edge_color="#222", lw=0.6, alpha=1.0):
    for r, p in zip(project.regions, visible_regions(region_polygons(project))):
        color = project.materials[r.material].color if r.material in project.materials else "#ccc"
        for g in getattr(p, "geoms", [p]):
            if g.is_empty or g.geom_type != "Polygon":
                continue
            ax.add_patch(PathPatch(_polygon_path(g), facecolor=color if fill else "none",
                                   edgecolor=edge_color, lw=lw, alpha=alpha))
    _frame(ax, project)


def _polygon_path(g):
    verts, codes = [], []
    for ring in [g.exterior, *g.interiors]:
        c = np.asarray(ring.coords)
        verts.extend(c)
        codes.extend([Path.MOVETO] + [Path.LINETO] * (len(c) - 2) + [Path.CLOSEPOLY])
    return Path(np.asarray(verts), codes)


def draw_boundaries(ax, project, lw=3):
    segs, colors = [], []
    for a in project.assignments:
        bc = project.boundary_conditions.get(a.bc)
        if bc is None or bc.kind == "adiabatic":
            continue
        segs.append([a.p1, a.p2])
        colors.append(bc.color)
    if segs:
        ax.add_collection(LineCollection(segs, colors=colors, linewidths=lw, zorder=5))


def _frame(ax, project):
    pts = np.array([p for r in project.regions for p in r.points], float)
    if len(pts):
        x0, y0 = pts.min(0)
        x1, y1 = pts.max(0)
        pad = 0.04 * max(x1 - x0, y1 - y0)
        ax.set_xlim(x0 - pad, x1 + pad)
        ax.set_ylim(y0 - pad, y1 + pad)
    ax.set_aspect("equal")
    ax.set_xlabel("x [mm]")
    ax.set_ylabel("y [mm]")


def plot(ax, project, res, view="temperature", fig=None, isotherm_step=None, arrows=True):
    """Draw one result view on a matplotlib axes. Returns the colour mappable."""
    ax.clear()
    tri = _triangulation(res) if res is not None else None
    T = res.temperatures if res is not None else None
    mappable = None
    if view == "materials" or res is None:
        draw_geometry(ax, project)
        draw_boundaries(ax, project)
        ax.set_title("Materials and boundary conditions")
        return None
    if view in ("temperature", "infrared", "isotherms"):
        cmap = {"temperature": "turbo", "infrared": "inferno", "isotherms": "coolwarm"}[view]
        levels = np.linspace(T.min(), T.max(), 41)
        mappable = ax.tricontourf(tri, T, levels=levels, cmap=cmap,
                                  alpha=0.35 if view == "isotherms" else 1.0)
        draw_geometry(ax, project, fill=False, edge_color="#000" if view != "infrared" else "#ffffff55",
                      lw=0.4)
        if view in ("isotherms", "temperature"):
            step = isotherm_step or _nice_step(T.max() - T.min())
            lv = np.arange(np.ceil(T.min() / step) * step, T.max(), step)
            if len(lv):
                cs = ax.tricontour(tri, T, levels=lv, colors="k", linewidths=0.6)
                if view == "isotherms":
                    ax.clabel(cs, fmt="%.1f", fontsize=7)
        ax.set_title({"temperature": "Temperature [°C]", "infrared": "Infrared view [°C]",
                      "isotherms": "Isotherms [°C]"}[view])
    elif view == "frsi":
        dt = res.t_interior - res.t_exterior or 1.0
        f = (T - res.t_exterior) / dt
        mappable = ax.tricontourf(tri, f, levels=np.linspace(0, 1, 41), cmap="RdYlGn")
        cs = ax.tricontour(tri, f, levels=[0.7, 0.75, 0.8, 0.9], colors="k", linewidths=0.6)
        ax.clabel(cs, fmt="%.2f", fontsize=7)
        draw_geometry(ax, project, fill=False, lw=0.4)
        ax.set_title("Temperature factor f [-]")
    elif view == "flux":
        mag = np.hypot(res.flux[:, 0], res.flux[:, 1])
        mappable = ax.tripcolor(tri, facecolors=mag, cmap="viridis",
                                norm=_log_norm(mag), shading="flat")
        draw_geometry(ax, project, fill=False, edge_color="#ffffff88", lw=0.4)
        if arrows:
            _flux_arrows(ax, res)
        ax.set_title("Heat flux density [W/m²]")
    elif view == "mesh":
        draw_geometry(ax, project, alpha=0.5, lw=0)
        ax.triplot(tri, color="#203040", lw=0.25)
        ax.set_title(f"Mesh: {res.mesh.n_nodes} nodes, {res.mesh.n_elements} elements")
    _frame(ax, project)
    if res.t_si_min_at and view in ("temperature", "isotherms", "infrared", "frsi"):
        x, y = res.t_si_min_at
        ax.plot([x], [y], marker="v", color="#00e5ff", ms=8, mec="k", zorder=6)
        ax.annotate(f"θsi,min {res.t_si_min:.2f} °C", (x, y), xytext=(6, 6),
                    textcoords="offset points", fontsize=8,
                    bbox=dict(boxstyle="round", fc="white", alpha=0.8))
    return mappable


def _flux_arrows(ax, res, n=28):
    m = res.mesh
    x0, y0 = m.nodes.min(0)
    x1, y1 = m.nodes.max(0)
    step = max(x1 - x0, y1 - y0) / n
    gx, gy = np.meshgrid(np.arange(x0 + step / 2, x1, step), np.arange(y0 + step / 2, y1, step))
    tri = _triangulation(res)
    finder = tri.get_trifinder()
    idx = finder(gx.ravel(), gy.ravel())
    ok = idx >= 0
    if not ok.any():
        return
    q = res.flux[idx[ok]]
    mag = np.hypot(q[:, 0], q[:, 1])
    mag[mag == 0] = 1
    ax.quiver(gx.ravel()[ok], gy.ravel()[ok], q[:, 0] / mag, q[:, 1] / mag, color="white",
              scale=n * 1.3, width=0.002, headwidth=4, alpha=0.85, zorder=4)


def _log_norm(v):
    from matplotlib.colors import LogNorm
    v = v[v > 0]
    if len(v) == 0:
        return None
    lo = max(np.percentile(v, 1), v.max() * 1e-4)
    return LogNorm(vmin=lo, vmax=v.max())


def _nice_step(span):
    if span <= 0:
        return 1.0
    raw = span / 12
    mag = 10 ** np.floor(np.log10(raw))
    for m in (1, 2, 2.5, 5, 10):
        if raw <= m * mag:
            return m * mag
    return 10 * mag
