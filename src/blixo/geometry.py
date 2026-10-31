"""Geometry helpers: planar straight line graph (PSLG) and outer boundary."""
from __future__ import annotations

import numpy as np
import shapely
from shapely.geometry import LinearRing, LineString, Polygon
from shapely.ops import unary_union


def region_polygons(project) -> list:
    """Valid shapely polygons for each region, in drawing order."""
    polys = []
    for r in project.regions:
        p = Polygon(r.as_tuples(), r.holes_as_tuples())
        if not p.is_valid:
            p = shapely.make_valid(p)
            if p.geom_type != "Polygon":
                parts = [g for g in getattr(p, "geoms", []) if g.geom_type == "Polygon"]
                p = max(parts, key=lambda g: g.area) if parts else Polygon()
        polys.append(p)
    return polys


def visible_regions(polys: list) -> list:
    """Clip regions so later ones sit on top of earlier ones (no overlaps)."""
    out = []
    above = None
    for p in reversed(polys):
        vis = p if above is None else p.difference(above)
        out.append(vis)
        above = p if above is None else unary_union([above, p])
    return list(reversed(out))


def scale_of(polys) -> float:
    xs0, ys0, xs1, ys1 = unary_union(polys).bounds
    return max(xs1 - xs0, ys1 - ys0, 1e-9)


def build_pslg(polys: list, tol: float = None):
    """Node all region outlines together.

    Returns (vertices (n,2), segments (m,2) int).
    """
    rings = []
    for p in visible_regions(polys):
        for g in getattr(p, "geoms", [p]):
            if g.is_empty or g.geom_type != "Polygon":
                continue
            rings.append(LinearRing(g.exterior.coords))
            rings.extend(LinearRing(i.coords) for i in g.interiors)
    if not rings:
        return np.zeros((0, 2)), np.zeros((0, 2), int)
    tol = tol if tol is not None else scale_of(polys) * 1e-9
    noded = unary_union(rings)
    lines = getattr(noded, "geoms", [noded])
    key = {}
    verts = []
    segs = set()

    def vid(x, y):
        k = (round(x / tol), round(y / tol)) if tol > 0 else (x, y)
        if k not in key:
            key[k] = len(verts)
            verts.append((x, y))
        return key[k]

    for ln in lines:
        c = list(ln.coords)
        for a, b in zip(c[:-1], c[1:]):
            i, j = vid(*a), vid(*b)
            if i != j:
                segs.add((min(i, j), max(i, j)))
    V = np.array(verts, float)
    S = np.array(sorted(segs), int)
    return V, S


def boundary_segments(project, polys=None, merge=False):
    """Pieces of the outer boundary of the section, as [(p1, p2), ...] in mm."""
    polys = polys if polys is not None else region_polygons(project)
    V, S = build_pslg(polys)
    if len(S) == 0:
        return []
    union = unary_union(polys)
    bnd = union.boundary
    tol = scale_of(polys) * 1e-7
    mids = 0.5 * (V[S[:, 0]] + V[S[:, 1]])
    d = shapely.distance(shapely.points(mids), bnd)
    out = []
    for (i, j), dist in zip(S, d):
        if dist < tol:
            out.append((tuple(V[i]), tuple(V[j])))
    return merge_collinear_chain(out, tol) if merge else out


def merge_collinear_chain(segs, tol):
    """Join consecutive collinear boundary pieces into longer edges."""
    if not segs:
        return segs
    from collections import defaultdict
    adj = defaultdict(list)
    for k, (a, b) in enumerate(segs):
        adj[_k(a, tol)].append(k)
        adj[_k(b, tol)].append(k)
    used = [False] * len(segs)
    out = []
    for k in range(len(segs)):
        if used[k]:
            continue
        used[k] = True
        a, b = segs[k]
        # extend at both ends while the neighbour is collinear and the joint has degree 2
        for _ in range(2):
            while True:
                nb = [m for m in adj[_k(b, tol)] if not used[m]]
                if len(adj[_k(b, tol)]) != 2 or len(nb) != 1:
                    break
                c, e = segs[nb[0]]
                nxt = e if _k(c, tol) == _k(b, tol) else c
                if not _collinear(a, b, nxt, tol):
                    break
                used[nb[0]] = True
                b = nxt
            a, b = b, a
        out.append((a, b))
    return out


def _k(p, tol):
    return (round(p[0] / tol), round(p[1] / tol))


def _collinear(a, b, c, tol):
    ab = np.subtract(b, a)
    bc = np.subtract(c, b)
    cross = ab[0] * bc[1] - ab[1] * bc[0]
    return abs(cross) <= 1e-9 * (np.linalg.norm(ab) * np.linalg.norm(bc) + tol)


def point_on_segment(p, a, b, tol):
    """True if point p lies on segment ab (within tol)."""
    return LineString([a, b]).distance(shapely.Point(p)) <= tol


def insert_points(V, S, points, tol):
    """Split PSLG segments at the given points where they lie on a segment.

    Used so that every boundary-condition endpoint is a mesh vertex.
    """
    V = [tuple(v) for v in V]
    S = [tuple(s) for s in S]
    for p in points:
        p = np.asarray(p, float)
        if any(np.hypot(*(np.asarray(v) - p)) <= tol for v in V):
            continue
        for k, (i, j) in enumerate(S):
            a, b = np.asarray(V[i]), np.asarray(V[j])
            d = b - a
            L2 = float(d @ d)
            t = float((p - a) @ d) / L2
            if 0 < t < 1 and np.hypot(*(a + t * d - p)) <= tol:
                V.append(tuple(p))
                n = len(V) - 1
                S[k] = (i, n)
                S.append((n, j))
                break
    return np.array(V, float), np.array(S, int)
