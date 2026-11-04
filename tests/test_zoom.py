"""Mouse-wheel zoom keeps the point under the cursor in place, in and out."""
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
QtWidgets = pytest.importorskip("PySide6.QtWidgets")


@pytest.fixture(scope="module")
def app():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def _wheel(view, vp, delta):
    from PySide6.QtCore import QPoint, QPointF, Qt
    from PySide6.QtGui import QWheelEvent
    ev = QWheelEvent(QPointF(vp), QPointF(view.viewport().mapToGlobal(vp)), QPoint(0, 0), QPoint(0, delta),
                     Qt.NoButton, Qt.NoModifier, Qt.NoScrollPhase, False)
    view.wheelEvent(ev)


def _check(view, vp, steps, delta, tol):
    for _ in range(steps):
        before = view.mapToScene(vp)
        _wheel(view, vp, delta)
        after = view.mapToScene(vp)
        assert abs(after.x() - before.x()) <= tol(view) and abs(after.y() - before.y()) <= tol(view)


def test_model_wheel_zoom_keeps_cursor_point(app, tmp_path):
    from PySide6.QtCore import QPoint

    from blixo.gui.app import MainWindow
    from frame_fixture import make_transom_dxf
    path = tmp_path / "t.dxf"
    make_transom_dxf(str(path))
    w = MainWindow()
    w.resize(1200, 800)
    w.show()
    w.import_dxf(str(path), "Normal", None)
    w.convert_to_model()
    c = w.canvas
    c.zoom_fit()
    app.processEvents()
    px = lambda v: 2.5 * v.px()  # noqa: E731 - within a few screen pixels
    corner = QPoint(40, 40)
    z0 = c.zoom_percent()
    _check(c, corner, 25, 120, px)       # far in, at the corner
    assert c.zoom_percent() > z0 * 50
    _check(c, corner, 45, -120, px)      # far out again
    assert c.zoom_percent() < z0
    _check(c, QPoint(900, 600), 10, 60, px)  # half steps (smooth wheel / touchpad)
    # a horizontal-only wheel does not zoom
    z = c.zoom_percent()
    _wheel(c, corner, 0)
    assert c.zoom_percent() == pytest.approx(z)
    w.dirty = False
    w.close()


def test_report_wheel_zoom_keeps_cursor_point(app):
    from PySide6.QtCore import QPoint

    from blixo.gui.report_sheet import ReportCanvas
    from blixo.model import Project
    from blixo.reports import ensure_pages
    p = Project(name="z")
    ensure_pages(p)
    v = ReportCanvas()
    v.resize(800, 900)
    v.show()
    v.set_context(p, None, None)
    v.fit_page()
    app.processEvents()
    tol = lambda view: 2.5 / abs(view.transform().m11())  # noqa: E731
    _check(v, QPoint(60, 80), 15, 120, tol)
    _check(v, QPoint(60, 80), 25, -120, tol)
