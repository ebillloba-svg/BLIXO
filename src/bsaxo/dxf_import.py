"""Import closed outlines from DXF drawings as regions."""
from __future__ import annotations

import ezdxf
from ezdxf import path as ezpath
from shapely.geometry import LineString, Polygon
from shapely.ops import polygonize, unary_union


def read_dxf_polygons(path, layers=None, scale=1.0, tolerance=0.05):
    """Return a list of (layer, [(x, y), ...]) closed outlines in mm.

    Closed polylines and circles are taken as they are; loose lines, arcs and
    open polylines are joined into closed loops where they meet. `scale`
    converts drawing units to mm; curves are flattened to `tolerance` mm.
    """
    doc = ezdxf.readfile(path)
    out = []
    loose = {}
    for e in doc.modelspace():
        layer = e.dxf.layer
        if layers and layer not in layers:
            continue
        if e.dxftype() not in _SUPPORTED:
            continue
        try:
            p = ezpath.make_path(e)
        except (TypeError, ValueError):
            continue
        pts = [(v.x * scale, v.y * scale) for v in p.flattening(tolerance / max(scale, 1e-12))]
        if len(pts) < 2:
            continue
        closed = e.dxftype() == "CIRCLE" or getattr(e, "closed", False) or getattr(e, "is_closed", False)
        if closed or (len(pts) > 3 and pts[0] == pts[-1]):
            out.append((layer, _clean(pts)))
        else:
            loose.setdefault(layer, []).append(LineString(pts))
    for layer, lines in loose.items():
        for poly in polygonize(unary_union(lines)):
            out.append((layer, _clean(list(poly.exterior.coords))))
    return out


_SUPPORTED = {"LINE", "LWPOLYLINE", "POLYLINE", "ARC", "CIRCLE", "ELLIPSE", "SPLINE"}


def _clean(pts):
    if len(pts) > 1 and pts[0] == pts[-1]:
        pts = pts[:-1]
    p = Polygon(pts)
    if p.is_valid and p.exterior.is_ccw is False:
        pts = pts[::-1]
    return [(round(x, 6), round(y, 6)) for x, y in pts]


def import_into(project, path, material, scale=1.0, layer_materials=None):
    """Add DXF outlines to a project. Returns number of regions added."""
    n = 0
    for layer, pts in read_dxf_polygons(path, scale=scale):
        mat = (layer_materials or {}).get(layer, material)
        if mat not in project.materials:
            mat = material
        project.add_region(mat, pts, name=layer)
        n += 1
    return n


def export_dxf(project, path):
    """Write region outlines to DXF, one layer per material."""
    doc = ezdxf.new()
    msp = doc.modelspace()
    for r in project.regions:
        layer = "".join(ch if ch.isalnum() else "_" for ch in r.material)[:200]
        if layer not in doc.layers:
            doc.layers.add(layer)
        msp.add_lwpolyline(r.points, close=True, dxfattribs={"layer": layer})
    doc.saveas(path)
