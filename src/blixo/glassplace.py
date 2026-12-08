"""Replacing panel domains with a glass unit (no Qt).

Given the domain that stands for the glazing (an insulation panel from a DXF), find where the unit
goes: which way it runs, which face is outside, which end is at the frame (the spacer end), the
visible length and the anchor corner (exterior face × spacer end), so the glass lands exactly on
the panel.
"""
from __future__ import annotations

from dataclasses import dataclass

from shapely.geometry import Point
from shapely.ops import unary_union

from .geometry import region_polygons


@dataclass
class Placement:
    orientation: str  # "vertical" | "horizontal"
    exterior: str  # vertical: left/right, horizontal: bottom/top
    edge: str  # vertical: bottom/top, horizontal: left/right
    x: float
    y: float
    length: float
    thickness: float
    guessed: list  # what could not be read from the model and came from the dialog


def _face_temperature(project, a, b, tol):
    """Temperature of the boundary condition on the face a–b when the face is on the outline."""
    from shapely.geometry import LineString
    mid = Point((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
    for asg in project.assignments:
        bc = project.boundary_conditions.get(asg.bc)
        if bc is None or bc.kind not in ("robin", "temperature"):
            continue
        if LineString([asg.p1, asg.p2]).distance(mid) < tol:
            return bc.temperature
    return None


def plan_replacement(project, index: int, hint_exterior: str | None = None) -> Placement:
    """Placement of a glass unit over region `index` (its bounding box)."""
    polys = region_polygons(project)
    poly = polys[index]
    x0, y0, x1, y1 = poly.bounds
    w, h = x1 - x0, y1 - y0
    horizontal = w >= h
    guessed = []
    others = unary_union([p for i, p in enumerate(polys) if i != index and not p.is_empty])
    outline = unary_union(polys).boundary
    tol = max(w, h) * 1e-3 + 0.05

    def outside(p):  # a point on the section's outer boundary
        return outline.distance(Point(p)) < tol

    if horizontal:
        faces = {"bottom": ((x0, y0), (x1, y0)), "top": ((x0, y1), (x1, y1))}
        ends = {"left": ((x0, y0), (x0, y1)), "right": ((x1, y0), (x1, y1))}
    else:
        faces = {"left": ((x0, y0), (x0, y1)), "right": ((x1, y0), (x1, y1))}
        ends = {"bottom": ((x0, y0), (x1, y0)), "top": ((x0, y1), (x1, y1))}
    # exterior: the long face on the outline with the colder condition (or opposite the warm one)
    if getattr(project, "bc_points", None):
        from .bcpoints import apply_points
        apply_points(project)
    temps = [bc.temperature for bc in project.boundary_conditions.values() if bc.kind in ("robin", "temperature")
             and any(a.bc == bc.name for a in project.assignments)]
    exterior = None
    if temps and max(temps) - min(temps) > 1:
        cold = min(temps)
        keys = list(faces)
        for k in keys:
            t = _face_temperature(project, *faces[k], tol)
            if t is not None:
                exterior = k if abs(t - cold) < 0.5 else keys[1 - keys.index(k)]
                break
    if exterior is None:
        exterior = hint_exterior if hint_exterior in faces else list(faces)[0]
        guessed.append("exterior side")
    # spacer end: the end that touches the frame (not on the section outline); the other is the cut end
    inner = [k for k, (a, b) in ends.items() if not outside(((a[0] + b[0]) / 2, (a[1] + b[1]) / 2))]
    if len(inner) == 1:
        edge = inner[0]
    else:  # both or none on the outline: the end nearer the rest of the section (the frame)
        c = others.centroid if not others.is_empty else poly.centroid
        dist = {k: Point(((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)).distance(c) for k, (a, b) in ends.items()}
        edge = min(dist, key=dist.get)
        guessed.append("edge with the spacer")
    if horizontal:
        x = x0 if edge == "left" else x1
        y = y0 if exterior == "bottom" else y1
        length, thick = w, h
    else:
        x = x0 if exterior == "left" else x1
        y = y0 if edge == "bottom" else y1
        length, thick = h, w
    return Placement("horizontal" if horizontal else "vertical", exterior, edge, x, y, length, thick, guessed)


def covered_by(project, index: int, material: str, tol: float = 0.01) -> list:
    """Other regions of `material` lying inside region `index`'s bounding box (pieces of the same
    panel cut by gaskets in the DXF): they go with the panel when it is replaced."""
    from shapely.geometry import box
    polys = region_polygons(project)
    bb = box(*polys[index].bounds).buffer(tol)
    return [i for i, (r, p) in enumerate(zip(project.regions, polys))
            if i != index and r.material == material and not p.is_empty and bb.contains(p)]
