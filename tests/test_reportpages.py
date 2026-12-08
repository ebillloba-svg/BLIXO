"""Report pages follow the calculation standard."""
from blixo.model import Project
from blixo.reportpages import NFRC_TITLE, adapt_reports, freeze_uvalue_items


def _project():
    p = Project()
    p.frame = {"type": "uf", "materials": ["Aluminium"]}
    p.reports = [{"name": "Report 3", "items": [
        {"type": "text", "x": 15, "y": 64, "w": 180, "h": 7, "text": "Frame U-value Uf (EN ISO 10077-2)"},
        {"type": "value", "x": 25, "y": 222, "w": 80, "h": 6, "kind": "u_panel"},
        {"type": "value", "x": 25, "y": 229, "w": 80, "h": 6, "kind": "phi"},
        {"type": "frame_formula", "x": 20, "y": 239.65, "w": 170, "h": 23.54}]}]
    return p


def test_switch_to_nfrc_and_back():
    p = _project()
    adapt_reports(p, "nfrc100")
    items = p.reports[0]["items"]
    assert items[0]["text"] == NFRC_TITLE
    kinds = [d["calc"]["type"] for d in items if d["type"] == "frame_formula"]
    assert kinds == ["nfrc_frame", "nfrc_edge", "nfrc_cog"]
    assert max(d["y"] + d["h"] for d in items) < 280  # stays above the footer
    assert items[1]["kind"] == "u_frame" and p.frame["type"] == "nfrc_frame"
    adapt_reports(p, "nfrc100")  # twice: nothing added again
    assert len([d for d in p.reports[0]["items"] if d["type"] == "frame_formula"]) == 3
    adapt_reports(p, "iso10077")
    items = p.reports[0]["items"]
    assert items[0]["text"].startswith("Frame U-value Uf")
    assert [d["calc"]["type"] for d in items if d["type"] == "frame_formula"] == ["uf"]


def test_objects_keep_their_settings():
    p = _project()
    freeze_uvalue_items(p)
    p.frame = {"type": "nfrc_edge"}
    f = next(d for d in p.reports[0]["items"] if d["type"] == "frame_formula")
    assert f["calc"]["type"] == "uf"
