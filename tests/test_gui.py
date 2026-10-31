import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
QtWidgets = pytest.importorskip("PySide6.QtWidgets")


@pytest.fixture(scope="module")
def app():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def test_draw_undo_and_calculate(app):
    from PySide6.QtCore import QPointF

    from bsaxo.analysis import analyse
    from bsaxo.examples import balcony_slab
    from bsaxo.gui.app import MainWindow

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
    from bsaxo.gui.app import MainWindow, new_project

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
