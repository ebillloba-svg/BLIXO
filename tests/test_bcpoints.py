"""Flixo boundary condition points: a condition runs counter-clockwise from its point to the next point."""
import os

import pytest

from blixo.bcpoints import apply_points, effective_bc
from blixo.library import FRAME_INTERIOR, SYMMETRY, default_boundary_conditions, default_materials
from blixo.model import Material, Project
from blixo.standards import NFRC100, apply_standard, nfrc_interior_name

W, H = 432.8, 32.0


def _rect_project():
    p = Project()
    p.materials = default_materials()
    p.boundary_conditions = default_boundary_conditions()
    p.add_rect("Softwood", -W / 2, -104.82, W / 2, -72.82)
    return p


def _by_side(p):
    """{"top"/"bottom"/"left"/"right": set of conditions} of the assignments of the rectangle."""
    out = {}
    for a in p.assignments:
        (x1, y1), (x2, y2) = a.p1, a.p2
        if abs(y1 - y2) < 1e-9:
            side = "top" if y1 > -90 else "bottom"
        else:
            side = "right" if x1 > 0 else "left"
        out.setdefault(side, set()).add(a.bc)
    return out


def test_single_point_covers_the_whole_outline():
    p = _rect_project()
    p.bc_points = [{"p": [W / 2, -72.82], "bc": FRAME_INTERIOR}]
    assert apply_points(p) == 0
    assert len(p.assignments) == 4 and {a.bc for a in p.assignments} == {FRAME_INTERIOR}
    assert sum(abs(a.p2[0] - a.p1[0]) + abs(a.p2[1] - a.p1[1]) for a in p.assignments) == pytest.approx(2 * (W + H))


def test_video_sequence_runs_counter_clockwise():
    p = _rect_project()
    p.bc_points = [
        {"p": [W / 2, -72.82], "bc": FRAME_INTERIOR},      # top right
        {"p": [-W / 2, -72.82], "bc": SYMMETRY},           # top left
        {"p": [-W / 2, -104.82], "bc": "Exterior, frame"},  # bottom left
        {"p": [W / 2, -104.82], "bc": SYMMETRY},           # bottom right
    ]
    apply_points(p)
    assert _by_side(p) == {"top": {FRAME_INTERIOR}, "left": {SYMMETRY}, "bottom": {"Exterior, frame"},
                           "right": {SYMMETRY}}
    # the top runs from right to left (counter-clockwise with y up)
    top = next(a for a in p.assignments if a.bc == FRAME_INTERIOR)
    assert top.p1[0] > top.p2[0]


def test_points_follow_geometry_and_lost_points_are_counted():
    p = _rect_project()
    p.bc_points = [{"p": [W / 2, -72.82], "bc": FRAME_INTERIOR}, {"p": [500, 500], "bc": SYMMETRY}]
    assert apply_points(p) == 1
    assert {a.bc for a in p.assignments} == {FRAME_INTERIOR}


def _frame_and_glass():
    p = Project()
    p.materials = default_materials()
    p.add_material(Material("Glass", 1.0, category="Glazing"))
    p.boundary_conditions = default_boundary_conditions()
    p.add_rect("Aluminium alloy", 0, 0, 50, 60)
    p.add_rect("Glass", 50, 18, 250, 42)
    return p


def test_window_frame_reduced_zone_30mm_on_the_glazing():
    p = _frame_and_glass()
    p.bc_points = [{"p": [250, 42], "bc": FRAME_INTERIOR}]
    apply_points(p)
    top = [a for a in p.assignments if abs(a.p1[1] - 42) < 1e-9 and abs(a.p2[1] - 42) < 1e-9]
    reduced = [a for a in top if a.zone == "reduced"]
    normal = [a for a in top if a.zone == ""]
    assert len(reduced) == 1 and sorted([reduced[0].p1[0], reduced[0].p2[0]]) == pytest.approx([50, 80])
    assert sum(abs(a.p2[0] - a.p1[0]) for a in normal) == pytest.approx(170)
    # the frame surfaces are reduced, the far end of the glass is normal
    frame = [a for a in p.assignments if max(a.p1[0], a.p2[0]) <= 50 + 1e-9]
    assert frame and all(a.zone == "reduced" for a in frame)
    end = [a for a in p.assignments if a.p1[0] == pytest.approx(250) and a.p2[0] == pytest.approx(250)]
    assert end and all(a.zone == "" for a in end)
    bc = p.boundary_conditions[FRAME_INTERIOR]
    assert effective_bc(bc, "reduced").resistance == pytest.approx(0.20)
    assert effective_bc(bc, "").resistance == pytest.approx(0.13)


def test_nfrc_interior_sets_natural_convection_on_glazing():
    from nfrc_fixture import EXT, INT_FRAME, INT_GLASS, nfrc_sill

    from blixo.analysis import analyse
    ref = nfrc_sill()
    r_ref = analyse(ref)
    p = nfrc_sill()
    p.assignments = []
    p.bc_points = [{"p": [10, 250], "bc": nfrc_interior_name("aluminium")}, {"p": [0, 0], "bc": SYMMETRY},
                   {"p": [60, 0], "bc": EXT}, {"p": [34, 250], "bc": SYMMETRY}]
    apply_points(p)
    glass = [a for a in p.assignments if a.zone == "glazing"]
    assert len(glass) == 1 and {glass[0].p1[0], glass[0].p2[0]} == {10.0}
    assert effective_bc(p.boundary_conditions[glass[0].bc], "glazing").convection == "natural"
    frame = [a for a in p.assignments if a.bc == nfrc_interior_name("aluminium") and a.zone == ""]
    assert frame
    res = analyse(p)
    assert res.heat_in == pytest.approx(r_ref.heat_in, rel=0.02)
    assert INT_FRAME and INT_GLASS


def test_round_trip_and_analysis(tmp_path):
    from blixo.analysis import analyse
    p = _frame_and_glass()
    p.bc_points = [{"p": [50, 60], "bc": FRAME_INTERIOR}, {"p": [0, 60], "bc": SYMMETRY},
                   {"p": [0, 0], "bc": "Exterior, frame"}, {"p": [50, 0], "bc": SYMMETRY},
                   {"p": [250, 18], "bc": SYMMETRY}, {"p": [250, 42], "bc": FRAME_INTERIOR}]
    # make it a section: interior on the top, exterior below
    path = tmp_path / "pts.blixo"
    p.save(path)
    q = Project.load(path)
    assert q.bc_points == p.bc_points
    assert q.boundary_conditions[FRAME_INTERIOR].bc_type == "window_frame"
    res = analyse(q)
    assert res.delta_t == pytest.approx(20)
    assert res.heat_in > 0 and res.imbalance < 0.01
    assert any(a.zone == "reduced" for a in q.assignments)


def test_switching_standard_moves_points_to_nfrc_conditions():
    p = _rect_project()
    p.bc_points = [{"p": [W / 2, -72.82], "bc": FRAME_INTERIOR}, {"p": [-W / 2, -104.82], "bc": "Exterior, frame"}]
    apply_points(p)
    apply_standard(p, NFRC100)
    assert [x["bc"] for x in p.bc_points] == [nfrc_interior_name("aluminium"), "NFRC 100 Exterior (-18 °C, h 26)"]
    assert {a.bc for a in p.assignments} == {x["bc"] for x in p.bc_points}
    apply_standard(p, "iso10077")
    assert [x["bc"] for x in p.bc_points] == [FRAME_INTERIOR, "Exterior, frame"]


def test_flixo_frame_condition_from_files():
    from blixo.library import flixo_type
    from blixo.model import BoundaryCondition
    b = BoundaryCondition("Interior, frame", temperature=20, resistance=0.13)
    flixo_type(b)
    assert b.bc_type == "window_frame" and b.resistance_reduced == 0.20


def test_canvas_places_points(tmp_path):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    QtWidgets = pytest.importorskip("PySide6.QtWidgets")
    QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    from blixo.gui.app import MainWindow
    w = MainWindow()
    p = _rect_project()
    w.set_project(p)
    w.set_tool("boundary")
    c = w.canvas
    assert c.current_bc == FRAME_INTERIOR
    assert c.place_point((W / 2, -72.82))
    assert len(w.project.bc_points) == 1 and len(w.project.assignments) == 4
    hover = (0, 0, (-W / 2, -104.82))
    assert c.preview_path(hover)  # from the hovered corner round to the point
    c.current_bc = SYMMETRY
    c.place_point((-W / 2, -104.82))
    assert _by_side(w.project)["top"] == {FRAME_INTERIOR}
    assert c.delete_point((-W / 2, -104.82))
    assert {a.bc for a in w.project.assignments} == {FRAME_INTERIOR}
    w.undo()
    assert len(w.project.bc_points) == 2
    w.dirty = False
    w.close()


def test_assignments_inside_the_section_are_dropped():
    """A domain added against an exposed face: the old condition on that face must go."""
    p = _rect_project()
    p.bc_points = [{"p": [W / 2, -72.82], "bc": FRAME_INTERIOR}]
    apply_points(p)
    p.add_rect("Softwood", W / 2, -104.82, W / 2 + 50, -72.82)
    apply_points(p)
    inner = [a for a in p.assignments if abs(a.p1[0] - W / 2) < 1e-9 and abs(a.p2[0] - W / 2) < 1e-9]
    assert inner == []
