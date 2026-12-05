"""NFRC 100 calculation mode: surface model, ISO 15099 cavities, frame and edge-of-glass U-factors."""
import json
import math

import pytest

from blixo import cavity
from blixo.analysis import analyse
from blixo.frame import frame_u_value
from blixo.model import BoundaryCondition, Material, Project
from blixo.nfrc import nfrc_u_factors
from blixo.standards import (ISO10077, NFRC100, NFRC_EDGE_OF_GLASS, apply_standard,
                             nfrc_boundary_conditions)
from blixo.templates import list_templates, load_template
from nfrc_fixture import EXT, INT_FRAME, nfrc_sill


def test_radiation_and_convection_match_1d_solution():
    """A plain wall with NFRC surfaces equals the 1D solution with the same nonlinear surface model."""
    p = Project()
    p.add_material(Material("EPS", 0.035, emissivity=0.9))
    for bc in nfrc_boundary_conditions().values():
        p.add_bc(bc)
    p.add_rect("EPS", 0, 0, 100, 1000)
    p.assign((0, 0), (0, 1000), INT_FRAME, tag="Wall")
    p.assign((100, 0), (100, 1000), EXT)
    res = analyse(p)
    tsi, tse = 15.0, -15.0
    for _ in range(200):
        hi = 3.29 + cavity.radiative_h(0.9, tsi, 21.0)
        he = 26.0 + cavity.radiative_h(0.9, tse, -18.0)
        u = 1.0 / (1.0 / hi + 0.1 / 0.035 + 1.0 / he)
        q = u * 39.0
        tsi, tse = 21.0 - q / hi, -18.0 + q / he
    assert res.tags["Wall"].u_total == pytest.approx(u, rel=1e-6)
    assert res.t_si_min == pytest.approx(tsi, abs=1e-4)
    assert res.delta_t == pytest.approx(39.0)


def test_natural_convection_iso15099():
    # 1 m vertical surface, 8 K below 21 °C air: laminar Nu = 0.56 Ra^1/4 gives about 2.3 W/m²K
    h = float(cavity.natural_convection_h(13.0, 21.0, 1.0))
    assert 2.0 < h < 2.7
    assert float(cavity.natural_convection_h(17.0, 21.0, 1.0)) < h


def test_iso15099_cavity_model():
    # downward heat flow: conduction plus radiation only
    lam_down = cavity.equivalent_conductivity_iso15099(0.01, 0.02, 0.0002, direction="down", delta_t=10)
    lam_air = cavity.air_properties(283.15)[0]
    assert lam_down > lam_air
    # a tall narrow cavity with a small ΔT is close to conduction + radiation
    small = cavity.equivalent_conductivity_iso15099(0.005, 0.05, 0.00025, delta_t=1, t_mean_c=10)
    big = cavity.equivalent_conductivity_iso15099(0.03, 0.05, 0.0015, delta_t=10, t_mean_c=10)
    assert big > small
    # interpolation between the two correlations is continuous at the ends
    ra = cavity.rayleigh(0.02, 10, 10)
    lo = cavity.nusselt_frame_cavity(ra, 0.02, 0.02 * 0.5, "horizontal")
    lo2 = cavity.nusselt_frame_cavity(ra, 0.02, 0.02 * 0.5001, "horizontal")
    assert lo == pytest.approx(lo2, rel=1e-3)
    hi = cavity.nusselt_frame_cavity(ra, 0.02, 0.1, "horizontal")
    hi2 = cavity.nusselt_frame_cavity(ra, 0.02, 0.09999, "horizontal")
    assert hi == pytest.approx(hi2, rel=1e-3)
    assert cavity.nusselt_frame_cavity(ra, 0.02, 0.05, "down") == 1.0


@pytest.fixture(scope="module")
def sill():
    p = nfrc_sill()
    return p, analyse(p)


def test_nfrc_u_factors(sill):
    p, res = sill
    n = nfrc_u_factors(p, res)
    assert n.ok, n.error
    assert n.axis == "y" and n.sight_lines == [50.0] and n.sides == 1
    assert n.b_frame == pytest.approx(50.0)
    assert set(n.glazing) == {"Soda lime glass", "Gas gap (equivalent)"}
    # by definition: U · ΔT · width gives back the heat flow of each part
    assert n.u_frame * res.delta_t * 0.050 == pytest.approx(n.phi_frame)
    assert n.u_edge * res.delta_t * NFRC_EDGE_OF_GLASS / 1000 == pytest.approx(n.phi_edge)
    # the frame and edge parts are less than all the heat entering the interior
    assert n.phi_frame + n.phi_edge < res.heat_in
    # an aluminium frame with a thermal break: a few W/m²K; edge of glass lower than the frame
    assert 3.0 < n.u_frame < 8.0
    assert 2.0 < n.u_edge < n.u_frame
    # cavities got their own ΔT and mean temperature from the field
    assert res.cavity_conditions and all(dt > 0 for dt, _ in res.cavity_conditions.values())


def test_u_value_tool_nfrc_types(sill):
    p, res = sill
    n = nfrc_u_factors(p, res)
    fr = frame_u_value(p, res, {"type": "nfrc_frame"})
    assert fr.ok and fr.symbol == "Uframe" and fr.u_frame == pytest.approx(n.u_frame)
    fe = frame_u_value(p, res, {"type": "nfrc_edge"})
    assert fe.ok and fe.symbol == "Uedge" and fe.u_frame == pytest.approx(n.u_edge)
    # an NFRC project without a chosen type reports Uframe
    assert frame_u_value(p, res, {}).symbol == "Uframe"


def test_short_glazing_is_refused():
    p = nfrc_sill()
    for r in p.regions:
        if r.points[2][1] == 250:
            for pt in r.points:
                if pt[1] == 250:
                    pt[1] = 100.0
    for a in p.assignments:
        for pt in (a.p1, a.p2):
            if pt[1] == 250:
                pt[1] = 100.0
    n = nfrc_u_factors(p, analyse(p))
    assert "63.5" in n.error


def test_iso_mode_unchanged_by_nfrc_fields():
    """The same model in ISO mode keeps the EN ISO 10077-2 cavity values."""
    p = nfrc_sill(ISO10077)
    res = analyse(p)
    assert res.standard == ISO10077 and not res.cavity_conditions
    for idx, lam in res.equivalent_conductivity.items():
        r = p.regions[idx]
        assert lam > 0 and p.materials[r.material].kind == "cavity"


def test_standard_saved_and_loaded(tmp_path):
    p = nfrc_sill()
    p.nfrc = {"glazing": ["Soda lime glass"]}
    path = tmp_path / "w.blx"
    p.save(path)
    q = Project.load(path)
    assert q.standard == NFRC100 and q.nfrc == {"glazing": ["Soda lime glass"]}
    bc = q.boundary_conditions[EXT]
    assert bc.radiation and bc.h == pytest.approx(26.0)
    # files written before NFRC mode open in ISO mode
    d = json.loads(path.read_text())
    d.pop("standard")
    d.pop("nfrc")
    for b in d["boundary_conditions"]:
        for k in ("radiation", "convection", "height"):
            b.pop(k)
    assert Project.from_dict(d).standard == ISO10077


def test_apply_standard_adds_conditions():
    p = Project()
    apply_standard(p, NFRC100)
    assert EXT in p.boundary_conditions and p.standard == NFRC100
    with pytest.raises(ValueError):
        apply_standard(p, "en673")


def test_nfrc_template():
    assert "Window frames (NFRC 100)" in list_templates()
    p = load_template("Window frames (NFRC 100)")
    assert p.standard == NFRC100 and EXT in p.boundary_conditions


def test_cli_standard_switch(tmp_path, capsys):
    from blixo.cli import main
    p = nfrc_sill(ISO10077)
    path = tmp_path / "sill.blx"
    p.save(path)
    assert main(["solve", str(path), "--standard", "nfrc100"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["standard"] == NFRC100 and out["nfrc"]["u_frame_W_per_m2K"] > 0
    assert out["nfrc"]["edge_bands"] == 1


def test_key_figures_show_nfrc(sill):
    from blixo.report import key_figures
    p, res = sill
    rows = dict(key_figures(p, res))
    assert rows["Calculation standard"].startswith("NFRC 100")
    assert any(k.startswith("NFRC frame U-factor") for k in rows)
    assert any(k.startswith("NFRC edge-of-glass U-factor") for k in rows)


def test_nonlinear_flag():
    assert not BoundaryCondition("x").nonlinear
    assert BoundaryCondition("x", radiation=True).nonlinear
    assert not BoundaryCondition("x", kind="temperature", radiation=True).nonlinear
    assert math.isclose(BoundaryCondition("x", resistance=0.25).h, 4.0)
