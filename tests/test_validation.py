import pytest

from blixo.analysis import analyse
from blixo.cavity import equivalent_conductivity
from blixo.model import BoundaryCondition, Material, Project, PsiReference
from blixo.validation import (ISO10211_CASE2_HEAT_FLOW, ISO10211_CASE2_POINTS, iso10211_case2,
                              sinusoid_case)


@pytest.fixture(scope="module")
def case2():
    return analyse(iso10211_case2())


@pytest.mark.parametrize("point", sorted(ISO10211_CASE2_POINTS))
def test_iso10211_case2_temperatures(case2, point):
    x, y, ref = ISO10211_CASE2_POINTS[point]
    # ISO 10211 requires agreement within 0.1 K
    assert abs(case2.temperature_at(x, y) - ref) <= 0.1


def test_iso10211_case2_heat_flow(case2):
    assert abs(case2.heat_in - ISO10211_CASE2_HEAT_FLOW) <= 0.1
    assert case2.imbalance < 1e-6


def test_analytical_sinusoid():
    project, exact = sinusoid_case()
    res = analyse(project)
    assert abs(res.temperature_at(500, 500) - exact) < 0.01


def layered_wall():
    p = Project(name="Wall")
    p.add_material(Material("Concrete", 2.3))
    p.add_material(Material("EPS", 0.035))
    p.add_bc(BoundaryCondition("In", temperature=20, resistance=0.13))
    p.add_bc(BoundaryCondition("Out", temperature=0, resistance=0.04))
    p.add_rect("Concrete", 0, 0, 200, 1000)
    p.add_rect("EPS", 200, 0, 300, 1000)
    p.assign((0, 0), (0, 1000), "In", tag="Wall")
    p.assign((300, 0), (300, 1000), "Out")
    return p


def test_u_value_matches_layer_method():
    p = layered_wall()
    res = analyse(p)
    u_exact = 1.0 / (0.13 + 0.2 / 2.3 + 0.1 / 0.035 + 0.04)
    assert res.tags["Wall"].u_total == pytest.approx(u_exact, rel=1e-6)
    assert res.tags["Wall"].u_y == pytest.approx(u_exact, rel=1e-6)
    assert res.f_rsi == pytest.approx(1 - 0.13 * u_exact, rel=1e-6)


def test_psi_of_plain_wall_is_zero():
    p = layered_wall()
    u = 1.0 / (0.13 + 0.2 / 2.3 + 0.1 / 0.035 + 0.04)
    p.psi_references.append(PsiReference("Wall", u, 1000))
    res = analyse(p)
    assert abs(res.psi) < 1e-6


def test_overlap_later_region_wins():
    p = layered_wall()
    p.add_material(Material("Steel", 50.0))
    p.add_rect("Steel", 0, 400, 300, 600)  # steel plate through the wall
    res = analyse(p)
    assert res.tags["Wall"].u_total > 1.0


def test_round_trip(tmp_path):
    p = iso10211_case2()
    f = tmp_path / "case.blx"
    p.save(f)
    q = Project.load(f)
    assert q.to_dict() == p.to_dict()


def test_cavity_conductivity_reasonable():
    lam = equivalent_conductivity(0.02, 0.02, 0.0004)
    assert 0.05 < lam < 0.2
    assert equivalent_conductivity(0.02, 0.02, 0.0004, ventilation="slightly") == pytest.approx(2 * lam)
