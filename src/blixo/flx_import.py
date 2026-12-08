"""Open Flixo project files (.flx) in Blixo.

A .flx file is an OLE compound document; its "Contents" stream is an MFC
archive. The physical model in it is stored as

* the vertices: a count, then (x, y) in metres for each vertex,
* the edges: a count, then for each edge its two vertex ids and three more ids,
* the domains: a count, then one object per domain. A domain holds a style id
  and a list of edge ids that run round it; material domains may have holes
  (sub-domains) and boundary-condition domains are open chains of edges.
  EN ISO 10077-2 air-cavity domains carry 100 more bytes of cavity data, and
  boundary-condition domains 16 more bytes,
* the style table: one entry per style id, each naming a style by its 16-byte id.

Ids are negative and count from -1. The style names, conductivities and
boundary conditions are read with the .flt reader, which knows how styles are
stored. Only the model is read: meshes, results and report pages are left out.
"""
from __future__ import annotations

import re
import struct
from dataclasses import dataclass, field
from pathlib import Path

from .flt_import import _blocks, _name, parse_contents, read_contents
from .model import Project

_NEW = b"\xff\xff"
_DOMAIN_EXTRA = {"CMatDomain": 8, "CEN10077MatDomain": 8, "CSubDomain": 4, "CBCDomain": 4}
# bytes after a domain's edge list, tried in this order
_PAYLOADS = [0, 16, 100, 112] + [x for x in range(4, 200, 4) if x not in (16, 100, 112)]


class FlxError(ValueError):
    pass


@dataclass
class FlxDomain:
    style: int  # negative style id
    edges: tuple  # edge ids
    holes: list = field(default_factory=list)  # [edge ids, ...]
    kind: str = "material"  # material, cavity (EN ISO 10077-2) or boundary


@dataclass
class FlxModel:
    vertices: list  # [(x, y) in metres]
    edges: list  # [(v1, v2) vertex ids]
    domains: list
    styles: list  # style names, index = -id - 1


class _Reader:
    def __init__(self, d: bytes):
        self.d = d

    def u16(self, p):
        return struct.unpack_from("<H", self.d, p)[0]

    def class_at(self, p, name: bytes):
        d = self.d
        return d[p:p + 2] == _NEW and d[p + 6:p + 6 + len(name)] == name and self.u16(p + 4) == len(name)


def _find_class(d: bytes, name: bytes, start=0):
    m = re.compile(re.escape(_NEW) + b".." + struct.pack("<H", len(name)) + re.escape(name), re.S).search(d, start)
    return m


def read_model(d: bytes) -> FlxModel:
    """The physical model of a Contents stream."""
    m = _find_class(d, b"CVertex")
    if m is None:
        raise FlxError("No model in this file")
    nv = struct.unpack_from("<H", d, m.start() - 2)[0]
    # vertices: the first one after the class name and a 4-byte header, the others after a 2-byte tag
    p = m.end() + 4
    verts = [struct.unpack_from("<dd", d, p)]
    p += 16
    tag = d[p:p + 2]
    while len(verts) < nv and d[p:p + 2] == tag:
        verts.append(struct.unpack_from("<dd", d, p + 2))
        p += 18
    if len(verts) != nv:
        raise FlxError(f"Read {len(verts)} of {nv} vertices")
    # edges
    m = _find_class(d, b"CLinEdge", p)
    if m is None or m.start() - p > 16:
        raise FlxError("No edge list after the vertices")
    ne = struct.unpack_from("<H", d, m.start() - 2)[0]
    p = m.end() + 4
    edges = []
    for k in range(ne):
        p += 4 if k == 0 else 2
        v1, v2 = struct.unpack_from("<ii", d, p)
        if not (-nv <= v1 <= -1 and -nv <= v2 <= -1):
            raise FlxError(f"Edge {k} has vertex ids {v1}, {v2}")
        edges.append((v1, v2))
        p += 20
    # domains
    p += 8
    nd = struct.unpack_from("<H", d, p)[0]
    p += 2

    def poly_ok(q):
        if q + 8 > len(d):
            return False
        a, cnt = struct.unpack_from("<iI", d, q)
        if not (-500 < a < 0 and 1 <= cnt <= 4 * ne) or q + 8 + 4 * cnt > len(d):
            return False
        return all(-ne <= i <= -1 for i in struct.unpack_from(f"<{cnt}i", d, q + 8))

    def head_ok(q):
        if d[q:q + 2] == _NEW:
            ln = struct.unpack_from("<H", d, q + 4)[0]
            return re.fullmatch(rb"C[A-Za-z0-9_]+", d[q + 6:q + 6 + ln]) is not None
        return q + 2 <= len(d) and bool(struct.unpack_from("<H", d, q)[0] & 0x8000) and poly_ok(q + 2)

    def obj(q):
        """Skip an object header; returns (class name or None, position of the data)."""
        if d[q:q + 2] == _NEW:
            ln = struct.unpack_from("<H", d, q + 4)[0]
            name = d[q + 6:q + 6 + ln].decode("latin1")
            q += 6 + ln
            for ex in (_DOMAIN_EXTRA.get(name, 4), 0, 4, 8, 12, 16):
                if poly_ok(q + ex):
                    return name, q + ex
            raise FlxError(f"Cannot read the {name} object")
        return None, q + 2

    def poly(q):
        a, cnt = struct.unpack_from("<iI", d, q)
        return a, struct.unpack_from(f"<{cnt}i", d, q + 8), q + 8 + 4 * cnt

    domains = []
    for k in range(nd):
        _, p = obj(p)
        if not poly_ok(p):
            raise FlxError(f"Cannot read domain {k + 1} of {nd}")
        style, ids, p = poly(p)
        n = struct.unpack_from("<i", d, p)[0]
        p += 4
        holes = []
        if n:
            w = struct.unpack_from("<H", d, p)[0]
            p += 2
            for _ in range(w):
                _, p = obj(p)
                if not poly_ok(p):
                    raise FlxError(f"Cannot read a hole of domain {k + 1}")
                _, hids, p = poly(p)
                p += 4
                holes.append(hids)
        last = k == nd - 1
        for extra in _PAYLOADS:
            q = p + extra
            if (d[q:q + 8] == b"\x01\x00\x00\x00\x01\x00\x00\x00") if last else head_ok(q):
                p = q
                break
        else:
            raise FlxError(f"Cannot find the end of domain {k + 1}")
        kind = {0: "material", 16: "boundary"}.get(extra, "cavity" if extra >= 100 else "material")
        domains.append(FlxDomain(style, ids, holes, kind))
    # style table: the style ids, in order, after the domains
    p += 8
    ns = struct.unpack_from("<H", d, p)[0]
    p += 2
    names = {}
    for s, e, nm in _blocks(d):
        gid = d[e:e + 16]
        if len(gid) == 16 and gid not in names:
            names[gid] = _name(nm)
    end = d.find(b"CFENumMdl", p)
    end = len(d) if end < 0 else end
    styles, q = [], p
    while q < end - 16 and len(styles) < ns:
        g = d[q:q + 16]
        if g in names:
            styles.append(names[g])
            q += 16
        else:
            q += 1
    if len(styles) < ns:
        raise FlxError(f"Found {len(styles)} of {ns} styles")
    return FlxModel(verts, edges, domains, styles)


def _ring(model: FlxModel, ids):
    """Vertex ids along a chain of edge ids."""
    es = [model.edges[-i - 1] for i in ids]
    a, b = es[0]
    if len(es) > 1 and a in es[1]:
        a, b = b, a
    pts = [a, b]
    for x, y in es[1:]:
        cur = pts[-1]
        if x == cur:
            pts.append(y)
        elif y == cur:
            pts.append(x)
        else:  # not connected: keep both ends
            pts += [x, y]
    return pts


def _snap_vertices(model: FlxModel, tol: float = 1e-6) -> None:
    """Merge vertices closer than tol (metres): Flixo keeps near-copies a fraction of a micrometre
    apart, which would leave needle triangles in the mesh."""
    import numpy as np
    from scipy.spatial import cKDTree
    v = np.asarray(model.vertices, float)
    if len(v) < 2:
        return
    parent = list(range(len(v)))

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    for i, j in cKDTree(v).query_pairs(tol):
        ri, rj = root(i), root(j)
        if ri != rj:
            parent[max(ri, rj)] = min(ri, rj)
    model.vertices = [tuple(v[root(i)]) for i in range(len(v))]


def _points(model, vids, scale=1000.0):
    """Coordinates in mm along a ring, without repeated points."""
    out = []
    for v in vids:
        x, y = model.vertices[-v - 1]
        q = (x * scale, y * scale)
        if not out or q != out[-1]:
            out.append(q)
    while len(out) > 1 and out[0] == out[-1]:
        out.pop()
    return out


def read_frame_widths(d: bytes):
    """bf and the panel widths (mm) of the first Uf formula on the file's report pages, or None.

    Flixo writes the formula's numbers as text: Φ, ΔT, "Up·bp" once per panel, bf, then Uf."""
    strs = [m.group().decode("utf-16-le") for m in re.finditer(rb"(?:[\x20-\x7e\xb0-\xff]\x00){2,}", d)]
    num = re.compile(r"\s*-?\d+(?:\.\d+)?\s*$")
    for i, s in enumerate(strs):
        if "W/(m/p2/d" not in s or not re.match(r"\s*-?\d", s):
            continue
        win = strs[max(0, i - 8):i]
        prods = [w for w in win if re.fullmatch(r"\s*\d+(?:\.\d+)?\u00b7\d+(?:\.\d+)?\s*", w)]
        nums = [w for w in win if num.match(w)]
        if not prods or not nums:
            continue
        try:
            bf = float(nums[-1]) * 1000.0
            bp = [float(w.split("\u00b7")[1]) * 1000.0 for w in prods]
        except (ValueError, IndexError):
            continue
        if 0 < bf < 2000 and all(0 < b < 5000 for b in bp):
            return round(bf, 3), [round(b, 3) for b in bp]
    return None


def read_flx(path) -> Project:
    """A Blixo project with the regions, materials and boundary conditions of a Flixo .flx file."""
    return contents_to_project(read_contents(path), Path(path).name)


def contents_to_project(d: bytes, filename: str = "model.flx") -> Project:
    """A Blixo project from the Contents stream of a .flx file."""
    from .library import AIR_CAVITY, default_boundary_conditions, default_materials
    path = Path(filename)
    model = read_model(d)
    _snap_vertices(model)
    lib = parse_contents(d, path.name)
    p = Project(name=path.stem)
    defaults = default_materials()
    p.materials = {k: v for k, v in defaults.items() if v.category == "Default"}
    p.boundary_conditions = {"Adiabatic": default_boundary_conditions()["Adiabatic"]}
    p.author = f"Imported from {path.name}"

    def style(i):
        return model.styles[-i - 1] if 0 <= -i - 1 < len(model.styles) else ""

    used = set()
    for dom in model.domains:
        name = style(dom.style)
        if dom.kind == "boundary":
            vids = _ring(model, dom.edges)
            pts = _points(model, vids)
            bc = lib.boundary_conditions.get(name)
            if bc is None:
                if "symmetr" in name.lower() or "adiabat" in name.lower():
                    name = "Adiabatic"
                else:
                    continue  # radiation (epsilon) and other special conditions
            else:
                p.boundary_conditions.setdefault(name, bc)
            for a, b in zip(pts, pts[1:]):
                if a != b:
                    p.assign(a, b, name)
            continue
        if dom.kind == "cavity" or name not in lib.materials:
            if name in defaults:
                mat = defaults[name]
            elif dom.kind == "cavity" or "cavity" in name.lower():
                mat = defaults[AIR_CAVITY]
            else:
                mat = defaults.get("Undefined material")
            name = mat.name
            p.materials.setdefault(name, mat)
        elif name not in used:
            # the file's own definition wins over a Blixo default of the same name
            m = lib.materials[name]
            if name in p.materials:
                m.category = p.materials[name].category
            p.materials[name] = m
        used.add(name)
        outer = _points(model, _ring(model, dom.edges))
        holes = [_points(model, _ring(model, h)) for h in dom.holes]
        if len(outer) >= 3:
            p.add_region(name, outer, holes=[h for h in holes if len(h) >= 3])
    for n, b in lib.boundary_conditions.items():  # the rest of the file's conditions, for later use
        p.boundary_conditions.setdefault(n, b)
    from .library import ensure_flixo_bcs
    ensure_flixo_bcs(p)
    widths = read_frame_widths(d)
    if widths:
        p.frame = {"bf": widths[0], "bp": widths[1]}
    return p
