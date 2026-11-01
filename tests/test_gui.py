import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
QtWidgets = pytest.importorskip("PySide6.QtWidgets")


@pytest.fixture(scope="module")
def app():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def test_draw_undo_and_calculate(app):
    from PySide6.QtCore import QPointF

    from blixo.analysis import analyse
    from blixo.examples import balcony_slab
    from blixo.gui.app import MainWindow

    w = MainWindow()
    w.set_project(balcony_slab())
    n = len(w.project.regions)
    w.set_tool("rect")
    w.canvas.current_material = "Steel"
    w.canvas.add_point(QPointF(500, 500))
    w.canvas.add_point(QPointF(700, 600))
    assert len(w.project.regions) == n + 1
    w.undo()
    assert len(w.project.regions) == n
    w.redo()
    assert len(w.project.regions) == n + 1
    w.undo()
    res = analyse(w.project)
    w.results.set_results(w.project, res)
    for i in range(w.results.view.count()):
        w.results.view.setCurrentIndex(i)
    w.dirty = False
    w.close()


def test_boundary_tool_assigns(app):
    from blixo.gui.app import MainWindow, new_project

    w = MainWindow()
    p = new_project()
    p.add_rect("Softwood", 0, 0, 100, 50)
    w.set_project(p)
    w.set_tool("boundary")
    w.canvas.current_bc = "Exterior (Rse 0.04)"
    assert len(w.canvas._bsegs) == 4
    w.canvas.assign_segment(0, w.canvas.current_bc)
    assert len(w.project.assignments) == 1
    w.canvas.assign_segment(0, None)  # back to adiabatic replaces it
    assert len(w.project.assignments) == 1 and w.project.assignments[0].bc == "Adiabatic"
    w.dirty = False
    w.close()


def test_import_convert_and_fill(app, tmp_path):
    from dxf_fixture import make_profile_dxf

    from blixo.gui.app import MainWindow

    path = tmp_path / "p.dxf"
    make_profile_dxf(str(path))
    w = MainWindow()
    w.import_dxf(str(path), "Window frames (ISO 10077-2)", None)
    assert w.sheet() == "Import" and len(w.project.import_lines) == 10
    w.set_sheet("Model")
    w.canvas.current_material = "Steel"
    w.canvas.fill_at(30, 25)
    assert len(w.project.regions) == 1 and w.project.regions[0].material == "Steel"
    w.undo()
    assert len(w.project.regions) == 0
    w.dirty = False
    w.close()


def test_menu_actions_pass_no_arguments(app, monkeypatch):
    """QAction.triggered sends checked=False; it must not reach optional parameters like a path."""
    from blixo.gui.app import MainWindow

    calls = []
    for name in ("import_dxf", "file_open", "file_new"):
        monkeypatch.setattr(MainWindow, name, lambda self, *a, n=name: calls.append((n, a)))
    w = MainWindow()
    for key in ("import", "open", "new"):
        w.actions[key].trigger()
    assert calls == [("import_dxf", ()), ("file_open", ()), ("file_new", ())]
    w.dirty = False
    w.close()


def test_assign_on_import_sheet_then_keep(app, tmp_path):
    from dxf_fixture import make_profile_dxf

    from blixo.dxf_import import find_faces, unassigned_faces
    from blixo.gui.app import MainWindow

    path = tmp_path / "p.dxf"
    make_profile_dxf(str(path))
    w = MainWindow()
    w.import_dxf(str(path), "Window frames (ISO 10077-2)", None)
    assert w.import_canvas.tool == "fill"
    w._on_material_pick("Panel")
    w.import_canvas.fill_at(150, 30)  # the glass area becomes a panel
    assert [r.material for r in w.project.regions] == ["Panel"]
    rest = unassigned_faces(w.project, find_faces(w.project.import_lines))
    assert len(rest) == 4
    assert "Panel" in w.project.materials
    w.dirty = False
    w.close()
