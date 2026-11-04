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
    assert w.canvas.box.label.text() == "Interior: start point"
    w._on_bc_pick("Interior, horizontal flow (Rsi 0.13)")
    _mouse(w.canvas, 35.52, 240)
    _mouse(w.canvas, 150, 0, "move")
    assert w.canvas.box.label.text() == "Interior: end point"
    _mouse(w.canvas, 150, 0)
    segs = [(a.p1, a.p2) for a in p.assignments]
    assert len(segs) == 3 and segs[0] == ([35.52, 240.0], [35.52, 50.0]) and segs[-1][1] == [150.0, 0.0]
    assert all(a.bc.startswith("Interior") for a in p.assignments)
    # then the outer side, with its own condition (the coldest one by default)
    assert w.canvas.bc_side == "Exterior" and w.canvas.current_bc == "Exterior (Rse 0.04)"
    _mouse(w.canvas, 35.52, 100, "move")
    assert w.canvas.box.label.text() == "Exterior: start point"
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
    # the U-value tool: choose the value, then the frame materials, then it is placed on the page
    from PySide6.QtWidgets import QDialog

    from blixo.gui import workflow_dialogs as wd
    monkeypatch.setattr(wd.UValueDialog, "exec", lambda self: (self._buttons["u_frame"].setChecked(True),
                                                                QDialog.Accepted)[1])
    monkeypatch.setattr(wd.FrameMaterialsDialog, "exec", lambda self: QDialog.Accepted)
    n = len(w.project.reports[2]["items"])
    w.set_report_tool("uvalue")
    w._insert_report_object("uvalue", 30, 270)
    new = w.project.reports[2]["items"][n:]
    assert len(new) == 1 and new[0]["type"] == "value" and new[0]["kind"] == "u_frame"
    assert w.project.frame["panel"] == "Panel" and "Aluminium alloy" in w.project.frame["materials"]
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
