"""DXF import: read CAD linework, find closed areas and turn them into regions.

The workflow mirrors how thermal bridge models are usually built from
manufacturer drawings:

1. `read_dxf_linework` reads every curve of the drawing (block references are
   exploded, arcs and splines flattened) into plain polylines.
2. `find_faces` nodes all lines together and returns every closed area of
   the drawing, with its nesting depth (0 = outermost).
3. `faces_to_regions` adds the areas to a project, either all at once or one
   at a time (the fill tool), choosing materials by layer or by nesting.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import ezdxf
import numpy as np
import shapely
from ezdxf import path as ezpath
from shapely.geometry import Point, Polygon
from shapely.ops import polygonize, unary_union

_CURVES = {"LINE", "LWPOLYLINE", "POLYLINE", "ARC", "CIRCLE", "ELLIPSE", "SPLINE"}

# $INSUNITS code -> millimetres per drawing unit
INSUNITS_MM = {0: 1.0, 1: 25.4, 2: 304.8, 4: 1.0, 5: 10.0, 6: 1000.0, 8: 0.0254, 14: 100.0}
UNIT_NAMES = {"mm": 1.0, "cm": 10.0, "m": 1000.0, "inch": 25.4, "foot": 304.8}


@dataclass
class Face:
    polygon: Polygon
    depth: int
    layer: str


def drawing_units_mm(path) -> float:
    """Millimetres per drawing unit according to the DXF header (1 if unknown)."""
    try:
        doc = ezdxf.readfile(path)
    except (IOError, ezdxf.DXFStructureError):
        return 1.0
    return INSUNITS_MM.get(int(doc.header.get("$INSUNITS", 0) or 0), 1.0)


def read_dxf_linework(path, scale=None, tolerance=0.02):
    """Return (lines, scale) where lines is [{"layer", "points"}] in mm.

    `scale` is mm per drawing unit; None takes it from the file header.
    Curves are flattened to `tolerance` mm.
    """
    doc = ezdxf.readfile(path)
    if scale is None:
        scale = INSUNITS_MM.get(int(doc.header.get("$INSUNITS", 0) or 0), 1.0)
    lines = []
    for e in _primitives(doc.modelspace()):
        try:
            pts = _flatten(e, tolerance / max(scale, 1e-12))
        except (TypeError, ValueError, AttributeError, ZeroDivisionError):
            continue
        if pts is None or len(pts) < 2:
            continue
        pts = np.round(pts * scale, 6)
        keep = np.r_[True, np.any(np.abs(np.diff(pts, axis=0)) > 1e-9, axis=1)]
        pts = pts[keep]
        if len(pts) >= 2:
            lines.append({"layer": e.dxf.layer, "points": pts.tolist()})
    return lines, scale


def _flatten(e, tol):
    """Polyline points (drawing units) of one curve entity."""
    kind = e.dxftype()
    if kind == "LINE":
        s, t = e.dxf.start, e.dxf.end
        return np.array([[s.x, s.y], [t.x, t.y]])
    if kind in ("CIRCLE", "ARC"):
        c, r = e.dxf.center, e.dxf.radius
        if r <= 0:
            return None
        if kind == "CIRCLE":
            a0, sweep = 0.0, 2 * math.pi
        else:
            a0 = math.radians(e.dxf.start_angle)
            sweep = (math.radians(e.dxf.end_angle) - a0) % (2 * math.pi) or 2 * math.pi
        step = 2 * math.acos(max(-1.0, 1 - min(tol / r, 1.0)))
        n = int(min(max(math.ceil(sweep / max(step, 1e-6)), 8 if kind == "CIRCLE" else 2), 720))
        a = a0 + np.linspace(0, sweep, n + 1)
        return np.c_[c.x + r * np.cos(a), c.y + r * np.sin(a)]
    if kind == "LWPOLYLINE" and not e.has_arc:
        pts = np.array([(x, y) for x, y in e.get_points("xy")], float)
        return np.vstack([pts, pts[:1]]) if e.closed and len(pts) > 2 else pts
    p = ezpath.make_path(e)
    pts = np.array([(v.x, v.y) for v in p.flattening(tol)], float)
    if getattr(e, "is_closed", False) and len(pts) > 2 and np.any(pts[0] != pts[-1]):
        pts = np.vstack([pts, pts[:1]])
    return pts


def _primitives(entities, depth=0):
    """Curves of a layout with block references exploded (dimensions, text and
    hatches are skipped: they are annotation, not geometry)."""
    for e in entities:
        kind = e.dxftype()
        if kind == "INSERT" and depth < 12:
            try:
                yield from _primitives(e.virtual_entities(), depth + 1)
            except (ezdxf.DXFError, ValueError, ZeroDivisionError):
                continue
        elif kind in _CURVES:
            yield e


def layers_of(lines) -> list:
    return sorted({ln["layer"] for ln in lines})


def find_faces(lines, layers=None, grid=0.001, min_area=0.01) -> list:
    """All closed areas formed by the linework, largest first."""
    sel = [ln for ln in lines if layers is None or ln["layer"] in layers]
    if not sel:
        return []
    owner = [ln["layer"] for ln in sel]
    coords = np.concatenate([np.asarray(ln["points"], float) for ln in sel])
    index = np.repeat(np.arange(len(sel)), [len(ln["points"]) for ln in sel])
    geoms = shapely.linestrings(coords, indices=index)
    merged = shapely.set_precision(unary_union(shapely.set_precision(np.array(geoms), grid)), grid)
    faces = [f for f in polygonize(merged) if f.area >= min_area and f.is_valid]
    if not faces:
        return []
    faces.sort(key=lambda f: -f.area)
    # nesting depth: number of other faces whose outline encloses this one
    shells = [Polygon(f.exterior) for f in faces]
    tree = shapely.STRtree(shells)
    line_tree = shapely.STRtree(geoms)
    out = []
    for i, f in enumerate(faces):
        rp = f.representative_point()
        hits = tree.query(rp, predicate="within")
        depth = sum(1 for j in hits if j != i and shells[j].area > shells[i].area)
        probe = Point(f.exterior.coords[0])
        k = line_tree.nearest(probe)
        out.append(Face(f, depth, owner[int(k)]))
    return out


def face_at(faces, x, y):
    """Smallest face containing the point, or None."""
    p = Point(x, y)
    best = None
    for f in faces:
        if f.polygon.contains(p) and (best is None or f.polygon.area < best.polygon.area):
            best = f
    return best


def faces_to_regions(project, faces, solid_material, cavity_material=None, use_layers=True):
    """Add faces to a project as regions. Returns the number added.

    Material choice: with a cavity material, areas at odd nesting depth
    (chambers inside a profile) become cavities; other areas take the material
    mapped to their layer (if `use_layers`), else the solid material.
    """
    n = 0
    for f in faces:
        if cavity_material and f.depth % 2 == 1:
            mat = cavity_material
        else:
            mat = (material_for_layer(project, f.layer) if use_layers else None) or solid_material
        add_face(project, f, mat)
        n += 1
    return n


def unassigned_faces(project, faces):
    """Faces not already covered by a region of the project."""
    from .geometry import region_polygons
    covered = [g for g in region_polygons(project) if not g.is_empty]
    if not covered:
        return list(faces)
    tree = shapely.STRtree(covered)
    out = []
    for f in faces:
        rp = f.polygon.representative_point()
        if len(tree.query(rp, predicate="within")) == 0:
            out.append(f)
    return out


def material_for_layer(project, layer):
    """Material mapped to a layer: exact name first (any case), then a mapped
    name contained in the layer name (e.g. 'A-ALU-PROFILE' matches 'ALU')."""
    table = {k.upper(): v for k, v in project.layer_materials.items() if v in project.materials}
    up = layer.upper()
    if up in table:
        return table[up]
    for key in sorted(table, key=len, reverse=True):
        if key and key in up:
            return table[key]
    return None


def add_face(project, face, material):
    g = face.polygon
    ext = list(g.exterior.coords)[:-1]
    holes = [list(r.coords)[:-1] for r in g.interiors]
    return project.add_region(material, ext, name=face.layer, holes=holes)


def import_into(project, path, material, scale=1.0, layer_materials=None):
    """Read a DXF and add every closed area as a region. Returns the count."""
    lines, _ = read_dxf_linework(path, scale=scale)
    if layer_materials:
        project.layer_materials.update(layer_materials)
    return faces_to_regions(project, find_faces(lines), material)


def dxf_layer_name(name: str) -> str:
    """A material or condition name as a DXF layer name (only the characters DXF forbids are replaced)."""
    out = "".join("_" if ch in '<>/\\":;?*|=`' else ch for ch in name).strip()
    return out[:255] or "0"


def export_dxf(project, path):
    """Write the model as a DXF drawing for Flixo or CAD, in millimetres.

    Every material gets its own layer, named like the material and drawn in its colour, so a
    layer table (Flixo's or Blixo's) can give the areas their materials again. Boundary
    conditions go on layers named "BC <condition>" as lines."""
    doc = ezdxf.new("R2010")
    doc.header["$INSUNITS"] = 4
    doc.header["$MEASUREMENT"] = 1
    msp = doc.modelspace()

    def layer(name, color):
        if name not in doc.layers:
            lay = doc.layers.add(name)
            try:
                c = color.lstrip("#")
                lay.rgb = (int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16))
            except (ValueError, AttributeError, IndexError):
                pass
        return name

    for r in project.regions:
        m = project.materials.get(r.material)
        name = layer(dxf_layer_name(r.material), m.color if m else "#808080")
        msp.add_lwpolyline(r.points, close=True, dxfattribs={"layer": name})
        for h in r.holes:
            msp.add_lwpolyline(h, close=True, dxfattribs={"layer": name})
    for a in project.assignments:
        bc = project.boundary_conditions.get(a.bc)
        name = layer(dxf_layer_name(f"BC {a.bc}"), bc.color if bc else "#d04040")
        msp.add_line(tuple(a.p1), tuple(a.p2), dxfattribs={"layer": name})
    doc.saveas(path)
