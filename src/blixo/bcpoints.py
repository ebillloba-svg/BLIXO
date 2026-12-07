"""Boundary condition points, as in Flixo.

The boundary condition tool puts points on the outline of the section. Each point carries a boundary
condition, which runs counter-clockwise from the point to the next point on the same outline; one point
alone covers the whole outline, and outlines without points stay adiabatic. The project's assignments
(straight pieces with a condition) are generated from the points whenever the geometry or the points
change.

Two conditions split themselves into zones along the outline:

* ``window_frame`` (Flixo "Interior, frame", EN ISO 10077-2): the reduced surface resistance
  (Rsi 0.20) on the frame and on the panel/glazing up to `reduced_distance` (30 mm) from where it meets
  the frame; the normal resistance (Rsi 0.13) on the rest of the panel.
* ``nfrc_interior`` (NFRC 100): the frame surfaces get the frame's convection coefficient, the glazing
  surfaces ISO 15099 natural convection; both with radiation.
"""
from __future__ import annotations

import math
from dataclasses import replace

import numpy as np

TOL = 1e-6


def chain_loops(segs, tol=1e-6):
    """Join boundary pieces into closed loops of points."""
    if not segs:
        return []
    from collections import defaultdict
    key = lambda p: (round(p[0] / max(tol, 1e-12)), round(p[1] / max(tol, 1e-12)))  # noqa: E731
    adj = defaultdict(list)
    for k, (a, b) in enumerate(segs):
        adj[key(a)].append(k)
        adj[key(b)].append(k)
    used = [False] * len(segs)
    loops = []
    for k0 in range(len(segs)):
        if used[k0]:
            continue
        used[k0] = True
        a, b = segs[k0]
        pts = [tuple(a), tuple(b)]
        cur = b
        while True:
            nxt = next((k for k in adj[key(cur)] if not used[k]), None)
            if nxt is None:
                break
            used[nxt] = True
            p, q = segs[nxt]
            cur = q if key(p) == key(cur) else p
            if key(cur) == key(pts[0]):
                break
            pts.append(tuple(cur))
        if len(pts) >= 3:
            loops.append(pts)
    return loops


def _area(loop):
    a = 0.0
    for (x0, y0), (x1, y1) in zip(loop, loop[1:] + loop[:1]):
        a += x0 * y1 - x1 * y0
    return 0.5 * a


def outline_loops(project):
    """Closed outlines of the section, each counter-clockwise (holes clockwise), as lists of points."""
    from .geometry import boundary_segments
    if not project.regions:
        return []
    loops = chain_loops(boundary_segments(project))
    out = []
    for lp in loops:
        out.append(lp if _area(lp) > 0 else lp[::-1])
    # an inner outline (hole) runs the other way so that the section is always on the left
    from shapely.geometry import Polygon
    polys = [Polygon(lp) for lp in out]
    for i, lp in enumerate(out):
        depth = sum(1 for j in range(len(out)) if j != i and polys[j].area > polys[i].area
                    and polys[j].contains(polys[i].representative_point()))
        if depth % 2:
            out[i] = lp[::-1]
    return out


class Loop:
    def __init__(self, pts):
        self.pts = [tuple(map(float, p)) for p in pts]
        n = len(self.pts)
        self.seg_len = [math.dist(self.pts[k], self.pts[(k + 1) % n]) for k in range(n)]
        self.cum = np.concatenate([[0.0], np.cumsum(self.seg_len)])
        self.length = float(self.cum[-1])

    def locate(self, p):
        """(s along the loop, distance) of the closest point."""
        best = (0.0, float("inf"))
        n = len(self.pts)
        px, py = p
        for k in range(n):
            ax, ay = self.pts[k]
            bx, by = self.pts[(k + 1) % n]
            dx, dy = bx - ax, by - ay
            L2 = dx * dx + dy * dy
            t = 0.0 if L2 == 0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / L2))
            d = math.hypot(ax + t * dx - px, ay + t * dy - py)
            if d < best[1]:
                best = (float(self.cum[k] + t * self.seg_len[k]), d)
        return best

    def point(self, s):
        s %= self.length
        k = int(np.searchsorted(self.cum, s, side="right") - 1)
        k = min(max(k, 0), len(self.pts) - 1)
        t = 0.0 if self.seg_len[k] == 0 else (s - self.cum[k]) / self.seg_len[k]
        ax, ay = self.pts[k]
        bx, by = self.pts[(k + 1) % len(self.pts)]
        return (ax + t * (bx - ax), ay + t * (by - ay))

    def pieces(self, s0, s1):
        """Straight pieces from s0 to s1 counter-clockwise (s1 may be ≤ s0: wraps around)."""
        if s1 <= s0 + TOL:
            s1 += self.length
        cuts = [s0]
        base = 0.0
        while base < s1:
            for c in self.cum[1:-1]:
                v = base + c
                if s0 + TOL < v < s1 - TOL:
                    cuts.append(v)
            base += self.length
            if base + TOL < s1 and s0 + TOL < base < s1 - TOL:
                cuts.append(base)
        cuts = sorted(set(cuts)) + [s1]
        return [(cuts[i], cuts[i + 1]) for i in range(len(cuts) - 1) if cuts[i + 1] - cuts[i] > TOL]


def runs(project, loops=None, tol=None):
    """[(loop, s_start, s_end, point dict)] for every boundary condition point."""
    loops = [Loop(lp) for lp in (loops if loops is not None else outline_loops(project))]
    if not loops:
        return [], loops
    span = max(max(abs(x), abs(y)) for lp in loops for x, y in lp.pts) or 1.0
    tol = tol if tol is not None else max(0.5, span * 1e-3)
    by_loop = {i: [] for i in range(len(loops))}
    for pt in project.bc_points:
        best = None
        for i, lp in enumerate(loops):
            s, d = lp.locate(pt["p"])
            if best is None or d < best[2]:
                best = (i, s, d)
        if best is not None and best[2] <= tol:
            by_loop[best[0]].append((best[1], pt))
    out = []
    for i, items in by_loop.items():
        items.sort(key=lambda x: x[0])
        for k, (s, pt) in enumerate(items):
            s_next = items[(k + 1) % len(items)][0]
            out.append((loops[i], s, s_next, pt))
    return out, loops


def _material_left(project, polys, a, b, eps=0.05):
    """Material of the region just left of the piece a→b (inside the section)."""
    from shapely.geometry import Point
    mx, my = 0.5 * (a[0] + b[0]), 0.5 * (a[1] + b[1])
    dx, dy = b[0] - a[0], b[1] - a[1]
    L = math.hypot(dx, dy) or 1.0
    q = Point(mx - dy / L * eps, my + dx / L * eps)
    for i in range(len(polys) - 1, -1, -1):
        if polys[i].contains(q):
            return project.regions[i].material
    return None


def _glazing_set(project, bc) -> set:
    if bc.bc_type == "nfrc_interior":
        from .nfrc import glazing_materials
        return set(glazing_materials(project))
    from .frame import panel_material
    s = {m for m, mat in project.materials.items() if mat.category == "Glazing" and mat.kind == "solid"}
    pm = panel_material(project)
    if pm:
        s.add(pm)
    return s


def _zones(project, polys, lp: Loop, s0, s1, bc):
    """[(sa, sb, zone)] of a run of a zoned condition."""
    pcs = lp.pieces(s0, s1)
    if bc.bc_type not in ("window_frame", "nfrc_interior"):
        return [(a, b, "") for a, b in pcs]
    glz = _glazing_set(project, bc)
    cls = []
    for a, b in pcs:
        m = _material_left(project, polys, lp.point(a), lp.point(b))
        cls.append((a, b, m in glz))
    if bc.bc_type == "nfrc_interior":
        return [(a, b, "glazing" if g else "") for a, b, g in cls]
    # window frame: reduced on the frame and on the panel near the frame
    d = float(bc.reduced_distance or 0.0)
    trans = [cls[k][0] for k in range(1, len(cls)) if cls[k][2] != cls[k - 1][2]]
    if not any(not g for *_, g in cls):  # no frame in this run: all normal
        return [(a, b, "") for a, b, _ in cls]
    out = []
    for a, b, g in cls:
        if not g:
            out.append((a, b, "reduced"))
            continue
        cuts = {a, b}
        for t in trans:
            for c in (t - d, t + d):
                if a + TOL < c < b - TOL:
                    cuts.add(c)
        cuts = sorted(cuts)
        for u, v in zip(cuts, cuts[1:]):
            mid = 0.5 * (u + v)
            near = any(abs(mid - t) <= d + TOL for t in trans)
            out.append((u, v, "reduced" if near else ""))
    return out


def apply_points(project) -> int:
    """Regenerate the assignments on the outlines that have boundary condition points. Returns the
    number of points that were not on any outline (after the geometry changed)."""
    if not getattr(project, "bc_points", None):
        return 0
    from .geometry import region_polygons
    from .model import BCAssignment
    rs, loops = runs(project)
    placed = {id(pt) for *_, pt in rs}
    lost = sum(1 for pt in project.bc_points if id(pt) not in placed)
    used_loops = {id(lp) for lp, *_ in rs}
    # keep assignments that are on an outline without points; drop those on an outline with points
    # (regenerated below) and those no longer on any outline (the geometry changed under them)
    keep = []
    for a in project.assignments:
        mid = (0.5 * (a.p1[0] + a.p2[0]), 0.5 * (a.p1[1] + a.p2[1]))
        near = [lp for lp in loops if lp.locate(mid)[1] < 1e-3]
        if near and not any(id(lp) in used_loops for lp in near):
            keep.append(a)
    polys = region_polygons(project)
    new = []
    for lp, s0, s1, pt in rs:
        bc = project.boundary_conditions.get(pt["bc"])
        if bc is None:
            continue
        if len([r for r in rs if r[0] is lp]) == 1:
            s1 = s0  # a single point covers the whole outline
        for a, b, zone in _zones(project, polys, lp, s0, s1, bc):
            p, q = lp.point(a), lp.point(b)
            if math.dist(p, q) > 1e-9:
                new.append(BCAssignment([float(p[0]), float(p[1])], [float(q[0]), float(q[1])], pt["bc"],
                                        pt.get("tag", ""), zone))
    project.assignments = keep + new
    return lost


def effective_bc(bc, zone: str):
    """The boundary condition used on an assignment of the given zone."""
    if zone == "reduced" and bc.bc_type == "window_frame":
        return replace(bc, resistance=bc.resistance_reduced)
    if zone == "glazing" and bc.bc_type == "nfrc_interior":
        return replace(bc, convection="natural", height=bc.height or 1.0)
    return bc
