"""Window report: overall U-value (EN ISO 10077-1 and NFRC 100), spacers, suggestions, PDF and editor."""
import math
import os

import pytest

from blixo import window as wr
from nfrc_fixture import nfrc_sill

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def _fixed_window(report):
    report["glasses"].append({**wr.new_glass("GL-03"), "u_value": 1.10})
    w = wr.new_window("Fixed")
    w["glass"] = "GL-03"
    w["spacer"] = {"material": "manual", "psi": 0.09}
    w["sections"][0].update(bf=49, u_frame=3.028, area=0.215)
    w.update(glass_area=0.985, perimeter=4.008)
    return w


def test_iso_matches_hand_calculation():
    # the KSDS sample: 1000 x 1200 fixed window, Uf 3.028, Ug 1.10, psi 0.09 -> Uw 1.75
    rep = wr.new_report()
    w = _fixed_window(rep)
    r = wr.calculate(rep, w)
    assert r["total_flow"] == pytest.approx(2.095, abs=5e-4)
    assert r["u_window"] == pytest.approx(1.746, abs=1e-3)
    assert not r["warnings"]


def test_iso_five_sections_sliding_window():
    # the DAAFCO W01 sample: 3000 x 1200, five sections, Ug 1.658 -> Uw 2.54, mean Uf 3.248
    rep = wr.new_report()
    w = wr.new_window("W01")
    w.update(width=3000, height=1200, columns=[750] * 4, glass_u=1.658, glass_area=2.346, perimeter=12.96)
    w["spacer"] = {"material": "manual", "psi": 0.09}
    data = [("sides", "jambs", 105, 3.07, 0.126), ("interlock", "vdiv", 76, 3.48, 0.182),
            ("frame", "custom", 105, 2.81, 0.126), ("top bottom", "head_sill", 107, 3.08, 0.642),
            ("meeting", "vdiv", 148, 4.055, 0.178)]
    w["sections"] = [{**wr.new_section(n, role), "bf": bf, "u_frame": u, "area": a} for n, role, bf, u, a in data]
    r = wr.calculate(rep, w)
    assert r["uf_mean"] == pytest.approx(3.248, abs=2e-3)
    assert r["u_window"] == pytest.approx(2.54, abs=5e-3)


def test_areas_from_elevation_add_up():
    rep = wr.new_report()
    rep["glasses"].append(wr.new_glass("G"))
    w = wr.new_window()
    w.update(glass="G", width=2000, height=1500, columns=[1000, 1000])
    w["sections"] = [{**wr.new_section("outer", "outer"), "bf": 60, "u_frame": 3.0},
                     {**wr.new_section("mullion", "vdiv"), "bf": 80, "u_frame": 3.5, "edge_sides": 2}]
    r = wr.calculate(rep, w)
    assert r["frame_area"] + r["glass_area"] == pytest.approx(3.0)
    # two panes of (2000-120-80)/2 x (1500-120)
    assert r["perimeter"] == pytest.approx(2 * 2 * (0.9 + 1.38))
    assert r["rows"][1]["length"] == pytest.approx(1.38)


def test_nfrc_area_weighting_and_edge_band():
    rep = wr.new_report(wr.NFRC100)
    w = _fixed_window(rep)
    w["edge_source"] = "spacer"
    r = wr.calculate(rep, w)
    e = 0.0635
    assert r["edge_area"] == pytest.approx(e * 4.008 - 4 * e * e)
    assert r["edge_area"] + r["cog_area"] == pytest.approx(0.985)
    assert r["u_edge"] == pytest.approx(1.10 + 0.09 / e)
    u = (0.215 * 3.028 + r["edge_area"] * r["u_edge"] + r["cog_area"] * 1.10) / 1.2
    assert r["u_window"] == pytest.approx(u)
    assert r["u_window_ip"] == pytest.approx(u * 0.17611)


def test_spacer_table_values():
    w = wr.new_window()
    w["spacer"] = {"material": "aluminium", "frame_type": "metal_tb", "glazing_type": "lowe"}
    assert wr.spacer_psi(w)[0] == pytest.approx(0.11)
    w["spacer"]["material"] = "warm_standard"
    assert wr.spacer_psi(w)[0] == pytest.approx(0.08)
    w["spacer"].update(frame_type="wood_pvc", glazing_type="uncoated")
    assert wr.spacer_psi(w)[0] == pytest.approx(0.05)
    w["spacer"].update(material="manual", psi=0.035)
    assert wr.spacer_psi(w) == (0.035, "manual input")


def test_suggestions_lower_the_u_value_and_survive_regeneration():
    rep = wr.new_report()
    w = _fixed_window(rep)
    w["spacer"] = {"material": "aluminium", "frame_type": "metal_tb", "glazing_type": "lowe"}
    base = wr.calculate(rep, w)["u_window"]
    sug = wr.suggestions(rep, w)
    keys = {s["key"] for s in sug}
    assert {"glass", "spacer", "thermal_break"} <= keys
    assert all(s["estimate"] < base for s in sug)
    # the user edits one text, switches another off and adds an own comment
    sug[0]["text"], sug[0]["edited"] = "My own wording", True
    sug[1]["include"] = False
    sug.append({"key": "custom1", "title": "Note", "text": "Check the sill drainage", "include": True, "edited": True})
    merged = wr.merge_suggestions(sug, wr.suggestions(rep, w))
    assert merged[0]["text"] == "My own wording"
    assert merged[1]["include"] is False
    assert merged[-1]["key"] == "custom1"


def test_save_and_load_roundtrip(tmp_path):
    rep = wr.new_report(wr.NFRC100)
    rep["windows"].append(_fixed_window(rep))
    path = tmp_path / "r.bwr"
    wr.save(rep, path)
    back = wr.load(path)
    assert back["standard"] == wr.NFRC100
    assert back["windows"][0]["sections"][0]["u_frame"] == 3.028
    assert wr.calculate(back, back["windows"][0])["u_window"] == pytest.approx(
        wr.calculate(rep, rep["windows"][0])["u_window"])


def test_import_nfrc_section(tmp_path):
    f = tmp_path / "sill.blx"
    nfrc_sill().save(f)
    rep = wr.new_report(wr.NFRC100)
    rep["_path"] = str(tmp_path / "r.bwr")
    rep["glasses"].append({**wr.new_glass("G"), "u_value": 1.6})
    w = wr.new_window()
    w["glass"] = "G"
    w["sections"][0]["file"] = "sill.blx"  # relative to the report
    (s, msg), = wr.import_sections(rep, w)
    assert msg == ""
    assert s["u_frame"] > 0 and s["u_edge"] > 0 and s["bf"] == pytest.approx(50.0, abs=0.5)
    r = wr.calculate(rep, w)
    assert "Blixo sections" in r["u_edge_source"]
    assert math.isfinite(r["u_window"])
    # the same file in an EN ISO report is refused with a reason
    rep2 = wr.new_report(wr.ISO10077)
    rep2["_path"] = rep["_path"]
    w2 = wr.duplicate(w)
    (_s, msg2), = wr.import_sections(rep2, w2)
    assert "NFRC 100" in msg2


def _app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def test_pdf_has_all_pages(tmp_path):
    _app()
    from blixo.gui.window_pdf import write_pdf
    f = tmp_path / "sill.blx"
    nfrc_sill().save(f)
    rep = wr.new_report(wr.NFRC100)
    rep.update(project="Test", client="Client")
    rep["glasses"].append({**wr.new_glass("G"), "u_value": 1.6, "makeup": "4/16/4"})
    w = wr.new_window()
    w.update(glass="G", columns=[500, 500], panes=["casement_left", "fixed"])
    w["sections"] = [{**wr.new_section("frame", "outer"), "file": str(f)},
                     {**wr.new_section("mullion", "vdiv"), "bf": 70, "u_frame": 4.0, "u_edge": 2.5}]
    wr.import_sections(rep, w)
    w["suggestions"] = wr.suggestions(rep, w)
    rep["windows"].append(w)
    out = tmp_path / "report.pdf"
    assert write_pdf(rep, out) == []
    data = out.read_bytes()
    assert data.startswith(b"%PDF")
    # cover, glass divider, glass table, window divider, calculation sheet, 3 section pages, recommendations
    import re
    assert len(re.findall(rb"/Type\s*/Page[^s]", data)) == 9


def test_editor_smoke(tmp_path):
    _app()
    from blixo.gui.window_report import WindowReportWindow
    rep = wr.new_report()
    w = _fixed_window(rep)
    rep["windows"].append(w)
    path = tmp_path / "r.bwr"
    wr.save(rep, path)
    win = WindowReportWindow(path=str(path))
    assert win.nav.count() == 3
    win.nav.setCurrentRow(2)
    assert "Uw = 1.75" in win.window_page.result.text()
    win.window_page.regenerate()
    assert win.rep["windows"][0]["suggestions"]
    win.nav.setCurrentRow(1)
    win.glass_page.add()
    assert len(win.rep["glasses"]) == 2
    win.dirty = False
    win.close()


def test_cli_window_report(tmp_path, capsys):
    from blixo.cli import main
    rep = wr.new_report()
    rep["windows"].append(_fixed_window(rep))
    path = tmp_path / "r.bwr"
    wr.save(rep, path)
    assert main(["window-report", str(path)]) == 0
    assert "Uw = 1.75" in capsys.readouterr().out


def test_help_guide_and_interface_size(monkeypatch):
    _app()
    from blixo.gui import help as h
    dlg = h.HelpDialog(topic=len(h.TOPICS) - 1)
    assert dlg.topics.count() == len(h.TOPICS) >= 10
    assert "blixo window-report" in dlg.view.toPlainText()
    dlg.topics.setCurrentRow(0)
    assert not dlg.prev_btn.isEnabled()
    monkeypatch.delenv("QT_SCALE_FACTOR", raising=False)
    monkeypatch.setattr(h, "ui_scale", lambda: 0.7)
    h.apply_ui_scale()
    assert os.environ["QT_SCALE_FACTOR"] == "0.7"
    dlg.close()
