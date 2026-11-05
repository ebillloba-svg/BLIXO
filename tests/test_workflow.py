"""The Flixo-style workflow: DXF Conversion, Assign Properties, boundary conditions from
start point to end point, calculation, report pages, frame U-value and printing."""
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
QtWidgets = pytest.importorskip("PySide6.QtWidgets")


@pytest.fixture(scope="module")
def app():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def _mouse(canvas, x, y, kind="press", button=None):
    from PySide6.QtCore import QEvent, QPointF, Qt
    from PySide6.QtGui import QMouseEvent
    button = button or Qt.LeftButton
    vp = QPointF(canvas.mapFromScene(QPointF(x, y)))
    if kind == "press":
        canvas.mousePressEvent(QMouseEvent(QEvent.MouseButtonPress, vp, vp, button, button, Qt.NoModifier))
    else:
        canvas.mouseMoveEvent(QMouseEvent(QEvent.MouseMove, vp, vp, Qt.NoButton, Qt.NoButton, Qt.NoModifier))


def _build(w, tmp_path):
    from frame_fixture import make_transom_dxf

    from blixo.library import default_materials
    path = tmp_path / "transom.dxf"
    make_transom_dxf(str(path))
    w.resize(1400, 900)
    w.show()
    w.import_dxf(str(path), "Normal", None)
    w.convert_to_model()
    w.canvas.zoom_fit()
    p = w.project
    p.materials.setdefault("Aluminium alloy", default_materials()["Aluminium alloy"])
    w._on_material_pick("Aluminium alloy")
    _mouse(w.canvas, 1, 25)
    w._on_material_pick("Panel")
    _mouse(w.canvas, 17, 150)
    return p


def test_assign_properties_and_border_path(app, tmp_path):
    from blixo.gui.app import MainWindow

    w = MainWindow()
    p = _build(w, tmp_path)
    assert sorted(r.material for r in p.regions) == ["Aluminium alloy", "Panel", "Unventilated air cavity"]
    w.set_tool("boundary")
    assert w.lib_tabs.currentWidget() is w.bc_tab_left and w.bc_dock.isHidden()
    # the inner side first: start point, end point
    assert w.canvas.bc_side == "Interior"
    _mouse(w.canvas, 35.52, 240, "move")
    assert w.canvas.box.label.text().startswith("Interior: start point")
    w._on_bc_pick("Interior, horizontal flow (Rsi 0.13)")
    _mouse(w.canvas, 35.52, 240)
    _mouse(w.canvas, 150, 0, "move")
    assert w.canvas.box.label.text().startswith("Interior: end point")
    _mouse(w.canvas, 150, 0)
    segs = [(a.p1, a.p2) for a in p.assignments]
    assert len(segs) == 3 and segs[0] == ([35.52, 240.0], [35.52, 50.0]) and segs[-1][1] == [150.0, 0.0]
    assert all(a.bc.startswith("Interior") for a in p.assignments)
    # then the outer side, with its own condition (the coldest one by default)
    assert w.canvas.bc_side == "Exterior" and w.canvas.current_bc == "Exterior (Rse 0.04)"
    _mouse(w.canvas, 35.52, 100, "move")
    assert w.canvas.box.label.text().startswith("Exterior: start point")
    # a start point in the middle of an edge splits it; the new condition replaces the old part
    _mouse(w.canvas, 35.52, 100)
    _mouse(w.canvas, 35.52, 50)
    assert w.canvas.bc_side == "Interior"
    assert w.canvas.side_bc["Interior"] == "Interior, horizontal flow (Rsi 0.13)"
    interior = [a for a in p.assignments if a.bc.startswith("Interior")]
    exterior = [a for a in p.assignments if a.bc.startswith("Exterior")]
    assert len(exterior) == 1 and exterior[0].p1 == pytest.approx([35.52, 100.0])
    assert any(a.p1 == [35.52, 240.0] and a.p2 == pytest.approx([35.52, 100.0]) for a in interior)
    w.undo()
    assert len(w.project.assignments) == 3
    assert not any(a.bc.startswith("Exterior") for a in w.project.assignments)
    w.dirty = False
    w.close()


def test_frame_u_value_formula():
    from types import SimpleNamespace

    from blixo.frame import frame_u_value
    from blixo.library import default_boundary_conditions, default_materials
    from blixo.model import Project

    p = Project()
    p.materials = default_materials()
    p.boundary_conditions = default_boundary_conditions()
    p.add_rect("Aluminium alloy", 0, 0, 100, 50)
    p.add_rect("Panel", 0, 50, 35.52, 240)
    p.frame = {"materials": ["Aluminium alloy"], "panel": "Panel"}
    res = SimpleNamespace(heat_in=7.456, delta_t=20.0)
    fr = frame_u_value(p, res)
    # the example in the usage video: Up 0.844, bp 0.19 m, bf 0.05 m, Uf 4.249
    assert fr.u_panel == pytest.approx(0.844, abs=5e-4)
    assert fr.b_panel == pytest.approx(190) and fr.b_frame == pytest.approx(50)
    assert fr.u_frame == pytest.approx(4.249, abs=2e-3)


def test_calculate_reports_and_print(app, tmp_path, monkeypatch):
    from PySide6.QtCore import QEventLoop, QTimer

    from blixo.gui.app import MainWindow

    w = MainWindow()
    _build(w, tmp_path)
    w.set_tool("boundary")
    w._on_bc_pick("Interior, horizontal flow (Rsi 0.13)")
    _mouse(w.canvas, 35.52, 240)
    _mouse(w.canvas, 150, 0)
    w._on_bc_pick("Exterior (Rse 0.04)")
    _mouse(w.canvas, 0, 240)
    _mouse(w.canvas, 0, 0)
    w.calculate()
    assert w.calc_dialog.isVisible()
    # wait for the calculation thread (polling, so a fast finish is not missed)
    loop = QEventLoop()
    timer = QTimer()
    timer.timeout.connect(lambda: loop.quit() if w._thread is None else None)
    timer.start(50)
    QTimer.singleShot(60000, loop.quit)
    loop.exec()
    timer.stop()
    app.processEvents()
    assert w.res is not None and w.sheet() == "Model"
    assert w.calc_dialog.protocol.count() >= 3
    # sheets: Import, Model, Master-Report, Report 1-3, +
    names = [w.sheet_tabs.tabText(i) for i in range(w.sheet_tabs.count())]
    assert names == ["Import", "Model", "Master-Report", "Report 1", "Report 2", "Report 3", "+"]
    w.set_sheet("+")
    assert w.sheet() == "Report 4" and len(w.project.reports) == 4
    w.set_sheet("Report 3")
    assert w.toolbox.kind == "Report"
    rc = w.report_canvas
    objs = [it for it in rc.scene().items() if hasattr(it, "d") and it.flags()]
    assert any(o.d["type"] == "frame_formula" for o in objs)
    w.project.frame = {"materials": ["Aluminium alloy"], "panel": "Panel"}
    w._report_context()
    assert rc.context().frame is not None and rc.context().frame.u_panel == pytest.approx(0.844, abs=1e-3)
    # move a label and change a result object switch in Properties
    objs = [it for it in rc.scene().items() if hasattr(it, "d") and it.flags()]
    value = next(o for o in objs if o.d["type"] == "value")
    value.setPos(value.pos().x() + 10, value.pos().y())
    value.d["x"] = value.pos().x()
    rc.item_changed("Move")
    assert w.res is not None  # arranging the report keeps the results
    res_obj = next(o for o in objs if o.d["type"] == "result")
    w.props.show_report_item(res_obj.d, w._on_report_edit)
    layers = w.props.tree.topLevelItem(0).child(1)
    from PySide6.QtCore import Qt
    layers.child(1).setCheckState(1, Qt.Checked)  # temperature field on
    assert res_obj.d["layers"]["temperature"] is True
    # the U-value tool: choose the type from a drop-down; the dialog shows the result or what is wrong
    from PySide6.QtWidgets import QDialog

    from blixo.gui import workflow_dialogs as wd
    seen = {}

    def run(self):
        self.type.setCurrentIndex(self.type.findData("utj"))
        seen["utj"] = self.result.text()  # Utj needs the panel side
        self.bf_mode.setCurrentIndex(1)
        self.bf.setText("-5")
        seen["bad_bf"] = self.result.text()
        self.bf_mode.setCurrentIndex(0)
        self.type.setCurrentIndex(self.type.findData("uf"))
        seen["uf"] = self.result.text()
        self.display.setCurrentIndex(1)
        return QDialog.Accepted
    monkeypatch.setattr(wd.UValueDialog, "exec", run)
    n = len(w.project.reports[2]["items"])
    w.set_report_tool("uvalue")
    w._insert_report_object("uvalue", 30, 270)
    new = w.project.reports[2]["items"][n:]
    assert len(new) == 1 and new[0]["type"] == "value" and new[0]["kind"] == "u_frame"
    assert new[0]["calc"]["type"] == "uf"
    assert w.project.frame["panel"] == "Panel" and "Aluminium alloy" in w.project.frame["materials"]
    assert "not possible" in seen["bad_bf"] and "bf" in seen["bad_bf"]
    assert seen["uf"].startswith("Uf = (")
    # a logo on the master page is shared by every page and saved in templates
    w.set_sheet("Master-Report")
    rc.add_item({"type": "text", "x": 150, "y": 30, "w": 40, "h": 8, "text": "Office logo"})
    assert any(d.get("text") == "Office logo" for d in w.project.master["items"])
    out = tmp_path / "report.pdf"
    w.write_pdf(str(out))
    data = out.read_bytes()
    assert data.startswith(b"%PDF") and data.count(b"/Type /Page") >= 4
    from blixo.templates import load_template, save_template
    os.environ["XDG_CONFIG_HOME"] = str(tmp_path)
    t = save_template(w.project, "With logo")
    q = load_template(str(t))
    assert any(d.get("text") == "Office logo" for d in q.master["items"]) and len(q.reports) == 4
    w.dirty = False
    w.close()


def test_boundary_snaps_esc_and_wheel_double_click(app, tmp_path):
    from PySide6.QtCore import QEvent, QPointF, Qt
    from PySide6.QtGui import QKeyEvent, QMouseEvent

    from blixo.gui.app import MainWindow

    w = MainWindow()
    _build(w, tmp_path)
    c = w.canvas
    # Assign Properties: the clicked domain is selected; Esc clears it, a second Esc leaves the tool
    w.set_tool("paint")
    w._on_material_pick("Panel")
    _mouse(c, 17, 150)
    assert c.selected
    esc = QKeyEvent(QEvent.KeyPress, Qt.Key_Escape, Qt.NoModifier)
    c.keyPressEvent(esc)
    assert c.selected == [] and c.tool == "paint"
    c.keyPressEvent(esc)
    assert c.tool == "select"
    # boundary tool: corners, crossings and midpoints of the border pull the cursor in
    w.set_tool("boundary")
    kinds = {k for *_, k in c.boundary_snaps()}
    assert {"end", "mid"} <= kinds
    corner = next(q for _, _, q, k in c.boundary_snaps() if k == "end")
    _mouse(c, corner[0] + 3 * c.px(), corner[1] - 2 * c.px(), "move")
    assert c._bsnap_kind == "end" and c._bhover[2] == corner
    assert "Endpoint" in c.box.label.text()
    mid = next(q for _, _, q, k in c.boundary_snaps() if k == "mid")
    _mouse(c, mid[0] + 2 * c.px(), mid[1], "move")
    assert c._bsnap_kind in ("mid", "cross") and c._bhover[2] == pytest.approx(mid)
    # double-click the wheel: zoom to the whole drawing
    c.scale(8, 8)
    zoomed = c.zoom_percent()
    vp = QPointF(c.viewport().rect().center())
    c.mouseDoubleClickEvent(QMouseEvent(QEvent.MouseButtonDblClick, vp, vp, Qt.MiddleButton, Qt.MiddleButton,
                                        Qt.NoModifier))
    assert c.zoom_percent() < zoomed / 4
    w.dirty = False
    w.close()


def test_u_value_types_and_wrong_inputs():
    from types import SimpleNamespace

    from blixo.frame import frame_u_value
    from blixo.library import default_boundary_conditions, default_materials
    from blixo.model import Project

    p = Project()
    p.materials = default_materials()
    p.boundary_conditions = default_boundary_conditions()
    p.add_rect("Aluminium alloy", 0, 0, 100, 50)
    p.add_rect("Panel", 0, 50, 35.52, 240)  # panel above the frame only
    base = {"materials": ["Aluminium alloy"], "panel": "Panel"}
    res = SimpleNamespace(heat_in=7.456, delta_t=20.0)
    uf = frame_u_value(p, res, dict(base, type="uf"))
    assert uf.ok and uf.symbol == "Uf" and uf.b_frame == pytest.approx(50) and uf.b_panel == pytest.approx(190)
    # Utj with the panel on the side where it is
    utj = frame_u_value(p, res, dict(base, type="utj", subkind="high"))
    assert utj.ok and utj.symbol == "Utj" and utj.u_frame == pytest.approx(uf.u_frame)
    # ... and on a side without panel: not possible, with the reason
    bad = frame_u_value(p, res, dict(base, type="utj", subkind="low"))
    assert not bad.ok and "no panel" in bad.error
    # an entered panel U-value is used as it is
    up = frame_u_value(p, res, dict(base, type="ut", up=1.2))
    assert up.ok and up.u_panel == 1.2 and up.symbol == "Ut"
    assert up.u_frame == pytest.approx((7.456 / 20 - 1.2 * 0.19) / 0.05)
    # wrong inputs are refused instead of giving a number
    assert "longer than" in frame_u_value(p, res, dict(base, bp=[400])).error
    assert "greater than zero" in frame_u_value(p, res, dict(base, bf="abc")).error
    assert "also ticked" in frame_u_value(p, res, {"materials": ["Aluminium alloy", "Panel"], "panel": "Panel"}).error
    assert "negative" in frame_u_value(p, res, dict(base, up=5.0)).error
    one = frame_u_value(p, res, dict(base, type="u1", bf=100))
    assert one.ok and one.u_frame == pytest.approx(7.456 / 20 / 0.1)
    panel = frame_u_value(p, res, dict(base, type="up"))
    assert panel.ok and panel.value == pytest.approx(1 / (0.13 + 0.03552 / 0.035 + 0.04), rel=1e-3)


def test_each_cavity_follows_its_own_heat_flow():
    """A tall chamber with warm air on one side and cold on the other takes its thickness d across
    the chamber, whatever the main direction through the whole section (EN ISO 10077-2)."""
    from blixo.analysis import analyse
    from blixo.cavity import equivalent_conductivity
    from blixo.library import AIR_CAVITY, default_boundary_conditions, default_materials
    from blixo.model import Project, Region

    p = Project()
    p.materials = default_materials()
    p.boundary_conditions = default_boundary_conditions()
    solid = next(m for m in p.materials if p.materials[m].kind == "solid" and 0.1 < p.materials[m].conductivity < 0.3)
    p.add_rect("Panel", 0, 0, 400, 100)  # the main flow runs down through this panel (along y)
    p.regions.append(Region(solid, [[400, 0], [450, 0], [450, 200], [400, 200]],
                            holes=[[[405, 5], [445, 5], [445, 195], [405, 195]]]))
    p.add_rect(AIR_CAVITY, 405, 5, 445, 195)  # ...but across this chamber (along x)
    warm, cold = "Interior, frame normal (Rsi 0.13)", "Exterior (Rse 0.04)"
    p.assign((0, 100), (400, 100), warm)
    p.assign((400, 100), (400, 200), warm)
    p.assign((0, 0), (450, 0), cold)
    p.assign((450, 0), (450, 200), cold)
    from blixo.analysis import heat_flow_axis
    assert heat_flow_axis(p) == "y"
    r = analyse(p)
    lam = r.equivalent_conductivity[2]
    across = equivalent_conductivity(0.040, 0.190, 0.040 * 0.190)
    along = equivalent_conductivity(0.190, 0.040, 0.040 * 0.190)
    assert lam == pytest.approx(across) and along > 2 * across
