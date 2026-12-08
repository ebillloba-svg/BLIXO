"""Replacing a panel domain by a glass unit: orientation, exterior face, spacer end, anchor."""
from blixo.glassplace import covered_by, plan_replacement
from blixo.library import default_boundary_conditions, default_materials
from blixo.model import Project


def _section(horizontal=True):
    p = Project()
    p.materials = default_materials()
    p.boundary_conditions = default_boundary_conditions()
    if horizontal:  # frame on the left, panel to the right, exterior below
        p.add_rect("Softwood", 0, 0, 50, 40)
        p.add_rect("Softwood", 50, 4, 250, 36)  # the panel (index 1)
        p.add_rect("Softwood", 120, 4, 130, 10)  # a cut piece of the same panel inside it
        p.assign((50, 4), (250, 4), "Exterior, normal")
        p.assign((250, 36), (50, 36), "Interior, normal")
    else:  # frame below, panel above, exterior on the right
        p.add_rect("Softwood", 0, 0, 40, 50)
        p.add_rect("Softwood", 4, 50, 36, 250)
        p.assign((36, 50), (36, 250), "Exterior, normal")
        p.assign((4, 250), (4, 50), "Interior, normal")
    return p


def test_horizontal_panel():
    p = _section()
    pl = plan_replacement(p, 1)
    assert (pl.orientation, pl.exterior, pl.edge) == ("horizontal", "bottom", "left")
    assert (pl.x, pl.y) == (50, 4)
    assert abs(pl.length - 200) < 1e-9 and abs(pl.thickness - 32) < 1e-9
    assert pl.guessed == []
    assert covered_by(p, 1, "Softwood") == [2]


def test_vertical_panel():
    p = _section(horizontal=False)
    pl = plan_replacement(p, 1)
    assert (pl.orientation, pl.exterior, pl.edge) == ("vertical", "right", "bottom")
    assert (pl.x, pl.y) == (36, 50)
    assert abs(pl.length - 200) < 1e-9
