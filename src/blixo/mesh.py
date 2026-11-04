"""Quality triangular mesher with adaptive refinement.

A conforming Delaunay mesher in the spirit of Ruppert's algorithm, built on
Qhull (via scipy) so it needs no compiled code of its own:

1. Every region outline and material interface becomes a constrained
   segment. Segments are split until no mesh vertex lies inside the
   diametral circle of any subsegment; a Delaunay triangulation then
   contains every subsegment as an edge (conforming Delaunay).
2. Triangles that are too large or have too small an angle get their
   circumcentre inserted, unless that point would encroach a segment, in
   which case the segment is split instead.
3. `refine()` splits the edges of triangles flagged by an error estimator
   and re-runs the quality loop, which gives smooth graded meshes.

All coordinates are in the units of the input (Blixo uses mm).
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
import shapely
from scipy.spatial import Delaunay, cKDTree


@dataclass
class Mesh:
    nodes: np.ndarray  # (n, 2)
    triangles: np.ndarray  # (m, 3), counter-clockwise
    tri_region: np.ndarray  # (m,) index into project regions
    boundary_edges: np.ndarray  # (k, 2) edges on the outside of the meshed domain
    warnings: list

    @property
    def n_nodes(self):
        return len(self.nodes)

    @property
    def n_elements(self):
        return len(self.triangles)


class MeshError(RuntimeError):
    pass


class Mesher:
    def __init__(self, vertices, segments, regions, max_size=None, min_angle=25.0,
                 max_nodes=200000):
        """regions: list of shapely (multi)polygons, disjoint, index = region id."""
        self.pts = np.asarray(vertices, float).copy()
        self.segs = np.asarray(segments, int).copy()
        self.regions = regions
        for r in regions:
            shapely.prepare(r)
        x0, y0 = self.pts.min(axis=0)
        x1, y1 = self.pts.max(axis=0)
        self.scale = float(max(x1 - x0, y1 - y0))
        self.max_size = float(max_size) if max_size else self.scale / 15.0
        self.min_size = self.scale * 2e-5
        self.min_angle = min(max(min_angle, 5.0), 33.0)
        self.max_nodes = max_nodes
        self.warnings = []
        self._tri = None
        self._split_long_segments()
        self._fix_encroached()
        self.quality()

    # ------------------------------------------------------------------
    def _add_points(self, p):
        start = len(self.pts)
        self.pts = np.vstack([self.pts, p])
        return np.arange(start, len(self.pts))

    def _split_segments(self, idx):
        idx = np.unique(idx)
        if len(idx) == 0:
            return 0
        a, b = self.segs[idx, 0], self.segs[idx, 1]
        mids = 0.5 * (self.pts[a] + self.pts[b])
        new = self._add_points(mids)
        keep = np.ones(len(self.segs), bool)
        keep[idx] = False
        self.segs = np.vstack([self.segs[keep], np.c_[a, new], np.c_[new, b]])
        return len(idx)

    def _seg_geometry(self):
        a = self.pts[self.segs[:, 0]]
        b = self.pts[self.segs[:, 1]]
        return 0.5 * (a + b), 0.5 * np.linalg.norm(b - a, axis=1)

    def _split_long_segments(self):
        for _ in range(60):
            mids, half = self._seg_geometry()
            long_ = np.nonzero(2 * half > self.max_size)[0]
            if len(long_) == 0:
                break
            self._split_segments(long_)

    def _fix_encroached(self):
        for _ in range(200):
            mids, half = self._seg_geometry()
            tree = cKDTree(self.pts)
            hits = tree.query_ball_point(mids, half * (1 + 1e-9))
            bad = []
            for s, h in enumerate(hits):
                if len(h) > 2 and 2 * half[s] > 2 * self.min_size:
                    i, j = self.segs[s]
                    if any(k != i and k != j for k in h):
                        bad.append(s)
            if not bad:
                return
            self._split_segments(np.array(bad))
            if len(self.pts) > self.max_nodes:
                raise MeshError("Mesh became too large while resolving small features.")
        self.warnings.append("Some segments could not be fully resolved (very small angles).")

    def _encroaching(self, cand):
        """For each candidate point, list of segments it encroaches."""
        mids, half = self._seg_geometry()
        tree = cKDTree(mids)
        hits = tree.query_ball_point(cand, half.max() * (1 + 1e-9))
        out = []
        for c, h in zip(cand, hits):
            if not h:
                out.append(())
                continue
            h = np.asarray(h)
            d = np.linalg.norm(mids[h] - c, axis=1)
            out.append(tuple(h[d < half[h] * (1 + 1e-9)]))
        return out

    def _region_of(self, xy):
        reg = np.full(len(xy), -1, int)
        for k, r in enumerate(self.regions):
            if r.is_empty:
                continue
            m = (reg < 0)
            if not m.any():
                break
            inside = shapely.contains_xy(r, xy[m, 0], xy[m, 1])
            idx = np.nonzero(m)[0][inside]
            reg[idx] = k
        return reg

    def _triangulate(self):
        tri = Delaunay(self.pts, qhull_options="Qbb Qc Qz Q12")
        T = tri.simplices
        P = self.pts
        cen = P[T].mean(axis=1)
        reg = self._region_of(cen)
        self._tri = (T, reg)
        return T, reg

    # ------------------------------------------------------------------
    def quality(self, max_rounds=80):
        B = 1.0 / (2.0 * math.sin(math.radians(self.min_angle)))
        rmax = self.max_size / math.sqrt(3.0)
        stalled = 0
        for _ in range(max_rounds):
            n_before = len(self.pts)
            T, reg = self._triangulate()
            inside = reg >= 0
            P = self.pts
            a, b, c = P[T[:, 0]], P[T[:, 1]], P[T[:, 2]]
            la = np.linalg.norm(b - c, axis=1)
            lb = np.linalg.norm(c - a, axis=1)
            lc = np.linalg.norm(a - b, axis=1)
            area = 0.5 * np.abs((b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) -
                                (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0]))
            area = np.maximum(area, 1e-300)
            R = la * lb * lc / (4 * area)
            lmin = np.minimum(np.minimum(la, lb), lc)
            ratio = R / np.maximum(lmin, 1e-300)
            bad = inside & ((ratio > B) | (R > rmax)) & (lmin > self.min_size)
            if not bad.any():
                return
            if len(self.pts) > self.max_nodes:
                self.warnings.append("Node limit reached; mesh quality targets not fully met.")
                return
            ids = np.nonzero(bad)[0]
            order = np.argsort(-(ratio[ids] / B + R[ids] / rmax))
            ids = ids[order]
            with np.errstate(divide="ignore", invalid="ignore"):
                cc = _circumcentres(a[ids], b[ids], c[ids])
            # a flat triangle (three points on a line) has no circumcentre: split its longest side
            flat = ~np.isfinite(cc).all(axis=1) | (area[ids] <= 1e-300)
            if flat.any():
                fa, fb, fc = a[ids][flat], b[ids][flat], c[ids][flat]
                sides = np.stack([np.linalg.norm(fb - fc, axis=1), np.linalg.norm(fc - fa, axis=1),
                                  np.linalg.norm(fa - fb, axis=1)], axis=1)
                k = sides.argmax(axis=1)
                mids = np.stack([(fb + fc) / 2, (fc + fa) / 2, (fa + fb) / 2], axis=1)
                cc[flat] = mids[np.arange(len(k)), k]
            rad = np.where(np.isfinite(R[ids]), R[ids], lmin[ids])
            keep = np.isfinite(cc).all(axis=1)
            if not keep.any():
                self.warnings.append("Some flat triangles could not be refined.")
                return
            self._insert(cc[keep], rad[keep])
            # a few awkward spots (near-flat corners) can take many rounds for a handful of points
            stalled = stalled + 1 if len(self.pts) - n_before < max(8, 0.0005 * n_before) else 0
            if stalled >= 3:
                return

    def _insert(self, cand, radius):
        """Insert candidate points, splitting segments they would encroach."""
        enc = self._encroaching(cand)
        split = set()
        ok = []
        for i, e in enumerate(enc):
            if e:
                split.update(e)
            else:
                ok.append(i)
        if ok:
            cand_ok = cand[ok]
            rad = radius[ok]
            inside = self._region_of(cand_ok) >= 0
            cand_ok, rad = cand_ok[inside], rad[inside]
            # thin out candidates that are close to each other
            keep = _thin(cand_ok, 0.5 * rad)
            if len(keep):
                self._add_points(cand_ok[keep])
        if split:
            mids, half = self._seg_geometry()
            sp = [s for s in split if half[s] > self.min_size]
            self._split_segments(np.array(sp, int))
        self._fix_encroached()

    # ------------------------------------------------------------------
    def refine(self, marked):
        """Split the edges of the marked triangles (indices into last mesh)."""
        T, reg = self._tri
        inside_ids = np.nonzero(reg >= 0)[0]
        tris = T[inside_ids[np.asarray(marked, int)]]
        edges = np.vstack([tris[:, [0, 1]], tris[:, [1, 2]], tris[:, [2, 0]]])
        edges = np.unique(np.sort(edges, axis=1), axis=0)
        seg_lookup = {(min(i, j), max(i, j)): s for s, (i, j) in enumerate(self.segs)}
        split = []
        interior = []
        for i, j in edges:
            s = seg_lookup.get((i, j))
            if s is not None:
                split.append(s)
            else:
                interior.append((i, j))
        if split:
            mids, half = self._seg_geometry()
            self._split_segments(np.array([s for s in split if half[s] > self.min_size], int))
        if interior:
            e = np.array(interior)
            m = 0.5 * (self.pts[e[:, 0]] + self.pts[e[:, 1]])
            r = 0.5 * np.linalg.norm(self.pts[e[:, 0]] - self.pts[e[:, 1]], axis=1)
            keep = r > self.min_size
            if keep.any():
                self._insert(m[keep], r[keep])
        self._fix_encroached()
        self.quality()

    def mesh(self) -> Mesh:
        T, reg = self._tri if self._tri is not None else self._triangulate()
        inside = reg >= 0
        T = T[inside].copy()
        reg = reg[inside]
        P = self.pts
        a, b, c = P[T[:, 0]], P[T[:, 1]], P[T[:, 2]]
        cross = (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0])
        # flat triangles (three points on a line) carry no area and would break the solver
        solid = np.abs(cross) > 1e-12 * self.scale ** 2
        if not solid.all():
            T, reg, cross = T[solid], reg[solid], cross[solid]
        flip = cross < 0
        T[flip] = T[flip][:, [0, 2, 1]]
        # drop unused nodes
        used = np.unique(T)
        remap = -np.ones(len(P), int)
        remap[used] = np.arange(len(used))
        T = remap[T]
        nodes = P[used]
        edges = np.sort(np.vstack([T[:, [0, 1]], T[:, [1, 2]], T[:, [2, 0]]]), axis=1)
        uniq, counts = np.unique(edges, axis=0, return_counts=True)
        bnd = uniq[counts == 1]
        return Mesh(nodes, T, reg, bnd, list(self.warnings))


def _circumcentres(a, b, c):
    d = 2 * (a[:, 0] * (b[:, 1] - c[:, 1]) + b[:, 0] * (c[:, 1] - a[:, 1]) + c[:, 0] * (a[:, 1] - b[:, 1]))
    a2 = (a ** 2).sum(1)
    b2 = (b ** 2).sum(1)
    c2 = (c ** 2).sum(1)
    ux = (a2 * (b[:, 1] - c[:, 1]) + b2 * (c[:, 1] - a[:, 1]) + c2 * (a[:, 1] - b[:, 1])) / d
    uy = (a2 * (c[:, 0] - b[:, 0]) + b2 * (a[:, 0] - c[:, 0]) + c2 * (b[:, 0] - a[:, 0])) / d
    return np.c_[ux, uy]


def _thin(pts, radius):
    """Greedy selection of points so none is closer than radius to a kept one."""
    if len(pts) == 0:
        return np.zeros(0, int)
    tree = cKDTree(pts)
    taken = np.zeros(len(pts), bool)
    blocked = np.zeros(len(pts), bool)
    for i in range(len(pts)):
        if blocked[i]:
            continue
        taken[i] = True
        for j in tree.query_ball_point(pts[i], radius[i]):
            blocked[j] = True
    return np.nonzero(taken)[0]
