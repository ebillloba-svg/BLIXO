"""Glass library: EN 673 Ug, NFRC Ucog estimate, data sheet reading, model shapes and the dialogs."""
import os

import pytest

from blixo import glazing as gz

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture
def lib(tmp_path, monkeypatch):
    monkeypatch.setattr(gz, "library_path", lambda: tmp_path / "glass_library.json")
    return gz.load_library()


def _unit(lib, name):
    return next(u for u in lib["units"] if u["name"] == name)


def test_en673_known_values(lib):
    assert gz.ug_en673(_unit(lib, "Double clear 4/16/4 air"), lib, rounded=True) in (2.7, 2.8)
    assert gz.ug_en673(_unit(lib, "Double low-e 4/16 Ar/4"), lib, rounded=True) == pytest.approx(1.1)
    assert gz.ug_en673(_unit(lib, "Triple low-e 4/16 Ar/4/16 Ar/4"), lib, rounded=True) == pytest.approx(0.6)
    assert gz.ug_en673(_unit(lib, "Single clear 6 mm"), lib) == pytest.approx(5.8, abs=0.1)


def test_nfrc_ucog_estimate(lib):
    single = gz.ucog_nfrc(_unit(lib, "Single clear 6 mm"), lib)
    double = gz.ucog_nfrc(_unit(lib, "Double clear 4/12/4 air"), lib)
    lowe = gz.ucog_nfrc(_unit(lib, "Double low-e 6/16 Ar/6"), lib)
    assert single == pytest.approx(5.85, abs=0.25)   # WINDOW: about 1.03 Btu/h·ft²·°F
    assert double == pytest.approx(2.73, abs=0.15)   # about 0.48
    assert 1.2 < lowe < 1.6


def test_library_has_thicknesses_and_round_trips(lib, tmp_path):
    clear = sorted(g["thickness"] for g in lib["glasses"] if g["type"] == "clear")
    assert clear == [3, 4, 5, 6, 8, 10, 12, 15, 19]
    assert any(g["type"] == "laminated" and g["interlayer_type"].startswith("Sentry") for g in lib["glasses"])
    lib["units"][0]["ug"] = 0.99
    gone = lib["units"].pop(1)["name"]
    lib["deleted"] = [gone]
    gz.save_library(lib)
    back = gz.load_library()
    assert back["units"][0]["ug"] == 0.99
    assert gone not in {u["name"] for u in back["units"]}


SAG = """Shading Coefficient - EN 410 0.23
Summer U Value (W/m2K) - EN 673 1.10
Visible Light - EN 410
Transmittance % 34
Solar Heat Gain Coefficient 0.20
Inner Pane 14.28MM (66.6) CLEAR HEAT STRENGTHENED
Outer Pane 8MM GREY ON CLEAR FULLY
Air Space 16MM AIRSPACE (ARGON)
Glass Reference: GL - 03
"""
AGC = """Visible transmittance : Tvis 0.47
Solar heat gain coefficient : SHGC 0.25
Thermal transmittance - NFRC 100-2010
U–factor (winter/night) : [W/(m².K)] 1.62
U–factor (summer/day) : [W/(m².K)] 1.26
U–factor (winter/night) : [Btu/(h.ft².F)] 0.29
Nominal thickness : [mm] 43.0
Heat strengthened 2 16 mm Air 100% 3 Laminated
"""
TABLE = """6mm HD Grey + 12AS + 6mm Clear
Solar Heat Gain Coefficient (SHGC)  U-Value Summer Day (W/m²·K)
18 12 13 15 14 0.27 2.542
Calculation Standard: NFRC 2010
GAP 1 100% Air, 12mm
Thickness = 1/4" (6mm)
Thickness = 1/4" (6mm)
Shading Coefficient (sc) is Solar Factor divided by 0.87. It is a measure of the solar heat gain
"""


def test_parse_supplier_datasheets(lib):
    a = gz.parse_datasheet(SAG)
    assert (a["u_en673"], a["shgc"], a["vt"], a["sc"], a["gap"], a["gas"]) == (1.1, 0.2, 0.34, 0.23, 16, "Argon 90%")
    assert a["panes"] == [8.0, 14.28] and a["name"] == "GL - 03"
    b = gz.parse_datasheet(AGC)
    assert (b["u_winter"], b["u_summer"], b["shgc"], b["vt"], b["thickness"]) == (1.62, 1.26, 0.25, 0.47, 43.0)
    c = gz.parse_datasheet(TABLE)
    assert (c["shgc"], c["u_candidates"][0][1], c["gap"], c["panes"]) == (0.27, 2.542, 12.0, [6.0, 6.0])
    assert "sc" not in c  # the glossary sentence is not a value
    u = gz.unit_from_datasheet(a, lib)
    assert gz.makeup(u, lib).startswith("8 / 16 Ar / ") and u["ug"] == 1.1 and u["shgc"] == 0.2


def test_unit_shapes(lib):
    u = _unit(lib, "Double low-e 6/16 Ar/6")
    mats, shapes = gz.unit_shapes(u, lib, length=190, spacer="Aluminium")
    assert max(s[3] for s in shapes) == pytest.approx(28.0)
    gas = [m for m in mats if m.startswith("Gas gap")]
    assert len(gas) == 1 and 0.01 < mats[gas[0]]["conductivity"] < 0.03
    assert all(d["category"] == "Glazing" for d in mats.values())
    pm, ps = gz.unit_shapes(u, lib, length=190, panel=True)
    assert len(ps) == 1 and ps[0][3] == pytest.approx(28.0)
    placed = gz.place_shapes(ps, 10, 20, "vertical", "right", "top")
    xs = [p[0] for p in placed[0][1]]
    ys = [p[1] for p in placed[0][1]]
    assert (min(xs), max(xs), min(ys), max(ys)) == pytest.approx((-18, 10, -170, 20))


def _app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def test_dialogs_and_insert(lib, monkeypatch):
    _app()
    from blixo.gui import glass_library as gl
    dlg = gl.GlassLibraryDialog(choose=True)
    assert dlg.list.count() == len(lib["units"])
    dlg.editor.add_pane()  # triple from the first unit
    assert "Glass" in dlg.editor.result.text() or "/" in dlg.editor.result.text()
    dlg.reject()
    ins = gl.InsertGlassDialog(standard="nfrc100")
    ins.typed.setChecked(True)
    prm = ins.params()
    assert not prm["panel"] and prm["click"] is False
    from blixo.gui.app import MainWindow
    w = MainWindow()
    w.set_standard("nfrc100")
    assert w._confirm_discard()  # an empty project is not asked to be saved
    mats, regions = gl.glass_unit_regions(prm, "nfrc100")
    w._pending_glass = (mats, regions, "test")
    w._place_glass(0, 0)
    assert len(w.project.regions) == len(regions) and all(m in w.project.materials for m in mats)
    w.dirty = False
    w.close()


def test_spacer_library_and_air_spaces(lib):
    names = [s["name"] for s in lib["spacers"]]
    assert {"Aluminium box spacer", "Stainless steel box spacer", "TPS thermoplastic spacer"} <= set(names)
    st = gz.find_spacer(lib, "Stainless steel box spacer")
    assert gz.spacer_dlambda(st) <= 0.007 and st["psi_class"] == "improved"
    assert gz.find_spacer(lib, "Aluminium")["name"] == "Aluminium box spacer"  # old name
    u = _unit(lib, "Double low-e 6/16 Ar/6")
    m_al, s_al = gz.unit_shapes(u, lib, spacer="Aluminium box spacer")
    m_we, s_we = gz.unit_shapes(u, lib, spacer="Warm edge, high performance polymer")
    assert len(s_al) == len(s_we) + 4  # hollow walls + desiccant vs one two-box rectangle
    assert any("λeq 0.15" in m for m in m_we)
    # own gas fill and gap widths survive saving
    lib["gases"].append({"name": "Argon 85%", "argon": 85, "krypton": 0})
    lib["gaps"] = [10, 14, 22]
    gz.save_library(lib)
    back = gz.load_library()
    assert back["gaps"] == [10, 14, 22] and gz.GASES["Argon 85%"]["argon"] == pytest.approx(0.85)
    u2 = gz.new_unit("x", [{"glass": "Clear float 4 mm"}, {"gap": 14, "gas": "Argon 85%"}, {"glass": "Clear float 4 mm"}])
    assert gz.ug_en673(u2, back) < gz.ug_en673({**u2, "layers": [u2["layers"][0], {"gap": 14, "gas": "Air"},
                                                                  u2["layers"][2]]}, back)


def test_window_report_library_spacer():
    from blixo import window as wr
    w = wr.new_window()
    w["spacer"] = {"material": "library", "name": "Aluminium box spacer", "psi_class": "ordinary",
                   "frame_type": "metal_tb", "glazing_type": "lowe"}
    assert wr.spacer_psi(w)[0] == pytest.approx(0.11) and wr.spacer_label(w) == "Aluminium box spacer"
    w["spacer"]["lib_psi"] = 0.041
    assert wr.spacer_psi(w) == (0.041, "Aluminium box spacer: manufacturer ψ (glass library)")


def test_snap_anchor_closes_hairline_gap():
    from blixo.glazing import snap_anchor
    pts = [(-17902.438, -7218.951), (-17902.438, -7186.951), (-17950.0, -7300.0)]
    assert snap_anchor(pts, -17902.44, -7218.95) == (-17902.438, -7218.951)
    # each axis snaps on its own (no vertex at the exact corner)
    assert snap_anchor([(-17902.438, -7200.0), (-17920.0, -7218.951)], -17902.44, -7218.95) == \
        (-17902.438, -7218.951)
    # nothing within tolerance: unchanged
    assert snap_anchor(pts, -17900.0, -7210.0) == (-17900.0, -7210.0)


def test_nfrc_gap_lambda_reproduces_the_unit_ucog():
    """As THERM with a WINDOW glazing system: the centre of glass of the model gives the NFRC U."""
    from blixo import glazing as gz
    lib = gz.load_library()
    unit = dict(next(u for u in lib["units"] if u["name"] == "Double solar control 8/16 Ar/8"))
    unit["ucog"] = 1.39
    mats, shapes = gz.unit_shapes(unit, lib, 200.0, "nfrc100")
    lam = next(m["conductivity"] for n, m in mats.items() if n.startswith("Gas gap"))
    d = gz.ucog_nfrc_detail(unit, lib)
    u = 1.0 / (d["r_out"] + d["r_in"] + d["r_panes"] + 0.016 / lam)
    assert abs(u - 1.39) < 0.01
    # without a data sheet value the model follows the estimate
    unit["ucog"] = None
    mats, _ = gz.unit_shapes(unit, lib, 200.0, "nfrc100")
    lam = next(m["conductivity"] for n, m in mats.items() if n.startswith("Gas gap"))
    assert abs(1.0 / (d["r_out"] + d["r_in"] + d["r_panes"] + 0.016 / lam) - d["u"]) < 0.01


AGC_SHEET = """Calculated on 13 SEPTEMBER 2026 Country United Arab Emirates
 1 8 mm Stopray Vision-51T pos.2 Thermally toughened 2 16 mm Argon 90% 3 8 mm Float Clear Thermally toughened
Visible transmittance : Tvis 0.49
Solar heat gain coefficient : SHGC 0.25
Thermal transmittance - NFRC 100-2010
U-factor (winter/night) : [W/(m².K)] 1.39
U-factor (summer/day) : [W/(m².K)] 1.01
U-factor (winter/night) : [Btu/(h.ft².F)] 0.25
Nominal thickness : [mm] 32.0
"""


def test_datasheet_makeup_coating_and_nfrc_u():
    from blixo import glazing as gz
    lib = gz.load_library()
    info = gz.parse_datasheet(AGC_SHEET)
    assert info["panes"] == [8.0, 8.0] and info["gap"] == 16.0 and info["gas"] == "Argon 90%"
    assert "Stopray" in info["makeup"]
    u = gz.unit_from_datasheet(info, lib, "AGC")
    assert u["layers"][0]["glass"].startswith("Solar control low-e 8") and not u["layers"][0]["flip"]
    assert u["layers"][2]["glass"] == "Clear float 8 mm"
    assert u["ug"] is None and u["ucog"] == 1.39  # an NFRC U-factor is never an EN 673 Ug
    assert abs(gz.ug_en673(u, lib) - 1.1) < 0.05


def test_layer_lines_in_other_formats():
    from blixo import glazing as gz
    lib = gz.load_library()
    u = gz.unit_from_datasheet({"layers": gz.parse_layers("6mm Clear / 12mm Air / 6mm Low-E (#3)")}, lib)
    assert u["layers"][2]["glass"].startswith("Low-e soft coat 6") and u["layers"][2]["flip"]
    assert len(gz.parse_layers("6 mm SKN 154 #2 - 16 mm Argon - 6 mm Clear")) == 3
