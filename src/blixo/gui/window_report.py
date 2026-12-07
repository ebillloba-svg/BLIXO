"""Window report editor: the whole-window U-value report (EN ISO 10077-1 or NFRC 100).

Left: the report, the glass types and the window types. Right: the editor of the selected item.
The frame sections of a window point to Blixo detail files; "Import / recalculate" solves them
and takes over Uf (or Uframe and Uedge) and the projected width bf.
"""
from __future__ import annotations

import base64
import math
import traceback
from pathlib import Path

from PySide6.QtCore import QObject, QRectF, QSettings, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QAction, QColor, QImage, QKeySequence, QPainter, QPixmap, QTransform
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDialog, QDoubleSpinBox, QFileDialog,
                               QFormLayout, QFrame, QGroupBox, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
                               QListWidget, QListWidgetItem, QMainWindow, QMessageBox, QPlainTextEdit,
                               QProgressDialog, QPushButton, QScrollArea, QSplitter, QStackedWidget,
                               QTableWidget, QTableWidgetItem, QToolBar, QVBoxLayout, QWidget)

from .. import window as wr

FILTER = "Blixo window report (*.bwr)"


def _b64_file(path):
    with open(path, "rb") as f:
        return base64.b64encode(f.read()).decode("ascii")


def _num_text(v, nd=3):
    if v is None or v == "" or (isinstance(v, float) and math.isnan(v)):
        return ""
    return f"{float(v):.{nd}f}".rstrip("0").rstrip(".") if nd else str(v)


def _parse(text):
    t = (text or "").strip().replace(",", ".") if text is not None else ""
    if not t:
        return None
    try:
        return float(t)
    except ValueError:
        return None


def _parse_list(text):
    out = []
    for part in (text or "").replace(";", ",").split(","):
        v = _parse(part)
        if v is not None and v > 0:
            out.append(v)
    return out


class SectionWorker(QObject):
    progress = Signal(str)
    finished = Signal(list)

    def __init__(self, rep, windows):
        super().__init__()
        self.rep, self.windows = rep, windows

    def run(self):
        from .window_pdf import solved_section
        out = []
        for w in self.windows:
            for s in w.get("sections", []):
                if not s.get("file"):
                    continue
                self.progress.emit(f"{w.get('name')}: {s.get('name')} – {Path(s['file']).name}")
                try:
                    _p, _c, _r, vals = solved_section(self.rep, s)
                    out.append((s, vals, ""))
                except Exception as e:  # noqa: BLE001 - shown to the user
                    out.append((s, None, f"{e}\n{traceback.format_exc(limit=2)}"))
        self.finished.emit(out)


# ------------------------------------------------------------------ small widgets
class ImagePicker(QWidget):
    """Thumbnail with Choose… / Clear for one base64 picture."""
    changed = Signal()

    def __init__(self, parent=None, pdf=False):
        super().__init__(parent)
        self.data = ""
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.thumb = QLabel()
        self.thumb.setFixedSize(84, 48)
        self.thumb.setFrameShape(QFrame.StyledPanel)
        self.thumb.setAlignment(Qt.AlignCenter)
        b1, b2 = QPushButton("Choose…"), QPushButton("Clear")
        b1.clicked.connect(self.choose)
        b2.clicked.connect(self.clear)
        lay.addWidget(self.thumb)
        lay.addWidget(b1)
        lay.addWidget(b2)
        lay.addStretch(1)

    def set_data(self, data):
        self.data = data or ""
        img = QImage.fromData(base64.b64decode(self.data)) if self.data else QImage()
        if img.isNull():
            self.thumb.setPixmap(QPixmap())
            self.thumb.setText("none")
        else:
            self.thumb.setPixmap(QPixmap.fromImage(img).scaled(84, 48, Qt.KeepAspectRatio, Qt.SmoothTransformation))

    def choose(self):
        st = QSettings()
        path, _ = QFileDialog.getOpenFileName(self, "Choose picture", st.value("imgdir", ""),
                                              "Pictures (*.png *.jpg *.jpeg *.bmp)")
        if path:
            st.setValue("imgdir", str(Path(path).parent))
            self.set_data(_b64_file(path))
            self.changed.emit()

    def clear(self):
        self.set_data("")
        self.changed.emit()


# ------------------------------------------------------------------ pages of the editor
class ReportPage(QWidget):
    changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.rep = None
        outer = QVBoxLayout(self)
        box = QGroupBox("Report")
        f = QFormLayout(box)
        self.standard = QComboBox()
        for k, v in wr.STANDARD_LABELS.items():
            self.standard.addItem(v + (" (simplified method, Uw)" if k == wr.ISO10077 else
                                       " (frame, edge and centre of glass, Ut)"), k)
        self.title = QLineEdit()
        self.project = QLineEdit()
        self.client = QLineEdit()
        self.prepared = QLineEdit()
        self.date = QLineEdit()
        self.reference = QLineEdit()
        f.addRow("Calculation standard", self.standard)
        f.addRow("Title", self.title)
        f.addRow("Project", self.project)
        f.addRow("Client / for", self.client)
        f.addRow("Prepared by", self.prepared)
        f.addRow("Date", self.date)
        f.addRow("Reference", self.reference)
        outer.addWidget(box)
        box2 = QGroupBox("Letterhead and logos")
        g = QFormLayout(box2)
        self.logo_l, self.logo_c, self.logo_r = ImagePicker(), ImagePicker(), ImagePicker()
        self.cover_bg, self.bg, self.sheet_bg = ImagePicker(), ImagePicker(), ImagePicker()
        g.addRow("Cover logo, left", self.logo_l)
        g.addRow("Cover logo, centre", self.logo_c)
        g.addRow("Cover logo, right", self.logo_r)
        g.addRow("Cover background (full page)", self.cover_bg)
        g.addRow("Letterhead (full page, under every page)", self.bg)
        g.addRow("Calculation sheet background", self.sheet_bg)
        self.top = QDoubleSpinBox()
        self.top.setRange(0, 120)
        self.top.setSuffix(" mm")
        self.top.setSpecialValueText("automatic")
        g.addRow("Page content starts at", self.top)
        self.show_sections = QCheckBox("Add the Blixo pages of each frame section (materials, isotherms, Uf)")
        self.show_suggestions = QCheckBox("Add the recommendations to improve the U-value")
        g.addRow(self.show_sections)
        g.addRow(self.show_suggestions)
        outer.addWidget(box2)
        hint = QLabel("Tip: make the letterhead from a page of your current report (logos at the top and the "
                      "watermark), saved as a PNG picture. Use a picture with only the watermark for the "
                      "calculation sheets.")
        hint.setWordWrap(True)
        hint.setStyleSheet("color:#666")
        outer.addWidget(hint)
        outer.addStretch(1)
        for wdg in (self.title, self.project, self.client, self.prepared, self.date, self.reference):
            wdg.textEdited.connect(self._store)
        self.standard.currentIndexChanged.connect(self._standard_changed)
        for wdg in (self.logo_l, self.logo_c, self.logo_r, self.cover_bg, self.bg, self.sheet_bg):
            wdg.changed.connect(self._store)
        self.top.valueChanged.connect(self._store)
        self.show_sections.toggled.connect(self._store)
        self.show_suggestions.toggled.connect(self._store)
        self._loading = False

    def load(self, rep):
        self._loading = True
        self.rep = rep
        self.standard.setCurrentIndex(max(0, self.standard.findData(rep.get("standard"))))
        for wdg, k in ((self.title, "title"), (self.project, "project"), (self.client, "client"),
                       (self.prepared, "prepared_by"), (self.date, "date"), (self.reference, "reference")):
            wdg.setText(rep.get(k, "") or "")
        self.logo_l.set_data(rep["logos"].get("left"))
        self.logo_c.set_data(rep["logos"].get("center"))
        self.logo_r.set_data(rep["logos"].get("right"))
        self.cover_bg.set_data(rep.get("cover_background"))
        self.bg.set_data(rep.get("background"))
        self.sheet_bg.set_data(rep.get("sheet_background"))
        self.top.setValue(float(rep.get("content_top") or 0))
        self.show_sections.setChecked(rep.get("show_sections", True))
        self.show_suggestions.setChecked(rep.get("show_suggestions", True))
        self._loading = False

    def _standard_changed(self):
        if self._loading or self.rep is None:
            return
        new = self.standard.currentData()
        if self.rep.get("title") in wr.DEFAULT_TITLES.values():
            self.rep["title"] = wr.DEFAULT_TITLES[new]
            self.title.setText(self.rep["title"])
        self.rep["standard"] = new
        self.changed.emit()

    def _store(self, *_):
        if self._loading or self.rep is None:
            return
        r = self.rep
        r["title"], r["project"], r["client"] = self.title.text(), self.project.text(), self.client.text()
        r["prepared_by"], r["date"], r["reference"] = self.prepared.text(), self.date.text(), self.reference.text()
        r["logos"] = {"left": self.logo_l.data, "center": self.logo_c.data, "right": self.logo_r.data}
        r["cover_background"], r["background"], r["sheet_background"] = (self.cover_bg.data, self.bg.data,
                                                                         self.sheet_bg.data)
        r["content_top"] = self.top.value() or None
        r["show_sections"] = self.show_sections.isChecked()
        r["show_suggestions"] = self.show_suggestions.isChecked()
        self.changed.emit()


class GlassPage(QWidget):
    changed = Signal()
    COLS = ["Name", "Make-up", "Thickness [mm]", "U-value [W/m²K]", "SHGC", "VT", "Supplier data sheet"]

    def __init__(self, parent=None):
        super().__init__(parent)
        self.rep = None
        lay = QVBoxLayout(self)
        self.info = QLabel()
        self.info.setWordWrap(True)
        lay.addWidget(self.info)
        self.table = QTableWidget(0, len(self.COLS))
        self.table.setHorizontalHeaderLabels(self.COLS)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.itemChanged.connect(self._edited)
        lay.addWidget(self.table, 1)
        row = QHBoxLayout()
        for text, fn in (("Add glass", self.add), ("Add from glass library…", self.add_from_library),
                         ("Import data sheet PDF…", self.import_pdf), ("Remove", self.remove),
                         ("Attach data sheet (PDF or picture)…", self.attach), ("Remove data sheet", self.detach)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            row.addWidget(b)
        row.addStretch(1)
        lay.addLayout(row)
        self._loading = False

    def load(self, rep):
        self.rep = rep
        nfrc = rep.get("standard") == wr.NFRC100
        self.info.setText("Centre-of-glass U-value from the glass supplier: "
                          + ("Ucog at NFRC 100 conditions (e.g. from LBNL WINDOW)." if nfrc else
                             "Ug after EN 673.") + " The data sheets are added to the report under “Glass specs”.")
        self._loading = True
        self.table.setRowCount(0)
        for g in rep["glasses"]:
            r = self.table.rowCount()
            self.table.insertRow(r)
            vals = [g.get("name", ""), g.get("makeup", ""), _num_text(g.get("thickness"), 2),
                    _num_text(g.get("u_value"), 3), _num_text(g.get("shgc"), 2), _num_text(g.get("vt"), 2)]
            for c, v in enumerate(vals):
                self.table.setItem(r, c, QTableWidgetItem(v))
            ds = g.get("datasheet") or {}
            it = QTableWidgetItem(ds.get("name", "") if ds.get("data") else "—")
            it.setFlags(it.flags() & ~Qt.ItemIsEditable)
            self.table.setItem(r, 6, it)
        self._loading = False

    def _edited(self, item):
        if self._loading or self.rep is None:
            return
        r, c = item.row(), item.column()
        g = self.rep["glasses"][r]
        key = ["name", "makeup", "thickness", "u_value", "shgc", "vt"][c] if c < 6 else None
        if key is None:
            return
        if key in ("name", "makeup"):
            old = g.get(key)
            g[key] = item.text()
            if key == "name":
                for w in self.rep["windows"]:
                    if w.get("glass") == old:
                        w["glass"] = item.text()
        else:
            g[key] = _parse(item.text())
        self.changed.emit()

    def add(self):
        n = len(self.rep["glasses"]) + 1
        self.rep["glasses"].append(wr.new_glass(f"GL-{n:02d}"))
        self.load(self.rep)
        self.changed.emit()

    def _next_name(self):
        names = {g.get("name") for g in self.rep["glasses"]}
        n = len(self.rep["glasses"]) + 1
        while f"GL-{n:02d}" in names:
            n += 1
        return f"GL-{n:02d}"

    def _add_unit(self, unit, lib):
        from .glass_library import report_glass_from_unit
        self.rep["glasses"].append(report_glass_from_unit(unit, lib, self.rep.get("standard"), self._next_name()))
        self.load(self.rep)
        self.table.selectRow(self.table.rowCount() - 1)
        self.changed.emit()

    def add_from_library(self):
        from .glass_library import GlassLibraryDialog
        dlg = GlassLibraryDialog(self, choose=True, standard=self.rep.get("standard"))
        dlg.exec()
        if dlg.chosen:
            self._add_unit(dlg.chosen, dlg.lib)

    def import_pdf(self):
        """Read a supplier data sheet, keep it in the glass library and add it to the report."""
        from .. import glazing as gz
        from .glass_library import import_datasheet
        lib = gz.load_library()
        unit = import_datasheet(self, lib)
        if unit:
            lib["units"].insert(0, unit)
            try:
                gz.save_library(lib)
            except OSError:
                pass
            self._add_unit(unit, lib)

    def remove(self):
        r = self.table.currentRow()
        if r >= 0:
            del self.rep["glasses"][r]
            self.load(self.rep)
            self.changed.emit()

    def attach(self):
        r = self.table.currentRow()
        if r < 0:
            QMessageBox.information(self, "Glass", "Select a glass first.")
            return
        st = QSettings()
        path, _ = QFileDialog.getOpenFileName(self, "Supplier data sheet", st.value("glassdir", ""),
                                              "PDF or picture (*.pdf *.png *.jpg *.jpeg)")
        if not path:
            return
        st.setValue("glassdir", str(Path(path).parent))
        kind = "pdf" if path.lower().endswith(".pdf") else "image"
        self.rep["glasses"][r]["datasheet"] = {"name": Path(path).name, "kind": kind, "data": _b64_file(path)}
        self.load(self.rep)
        self.changed.emit()

    def detach(self):
        r = self.table.currentRow()
        if r >= 0:
            self.rep["glasses"][r]["datasheet"] = None
            self.load(self.rep)
            self.changed.emit()


class SuggestionItem(QFrame):
    changed = Signal()
    removed = Signal(object)

    def __init__(self, s, parent=None):
        super().__init__(parent)
        self.s = s
        self.setFrameShape(QFrame.StyledPanel)
        lay = QVBoxLayout(self)
        top = QHBoxLayout()
        self.include = QCheckBox("Keep in the report")
        self.include.setChecked(s.get("include", True))
        self.title = QLineEdit(s.get("title", ""))
        self.title.setPlaceholderText("Heading")
        rm = QPushButton("Remove")
        top.addWidget(self.include)
        top.addWidget(self.title, 1)
        top.addWidget(rm)
        lay.addLayout(top)
        self.text = QPlainTextEdit(s.get("text", ""))
        self.text.setFixedHeight(84)
        lay.addWidget(self.text)
        self.include.toggled.connect(self._store)
        self.title.textEdited.connect(lambda *_: self._store(edited=True))
        self.text.textChanged.connect(lambda: self._store(edited=True))
        rm.clicked.connect(lambda: self.removed.emit(self.s))

    def _store(self, *_, edited=False):
        self.s["include"] = self.include.isChecked()
        self.s["title"] = self.title.text()
        self.s["text"] = self.text.toPlainText()
        if edited:
            self.s["edited"] = True
        self.changed.emit()


class WindowPage(QWidget):
    changed = Signal()
    importRequested = Signal()
    openInBlixo = Signal(str)
    SCOLS = ["Section", "Position", "Length [mm]", "Blixo file", "bf [mm]", "U [W/m²K]", "Uedge [W/m²K]",
             "Area [m²]", "Pages", "Status"]

    def __init__(self, parent=None):
        super().__init__(parent)
        self.rep = self.win = None
        self._loading = False
        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll)
        body = QWidget()
        scroll.setWidget(body)
        lay = QVBoxLayout(body)

        top = QHBoxLayout()
        lay.addLayout(top)
        g1 = QGroupBox("Window type")
        f = QFormLayout(g1)
        self.name, self.desc, self.system = QLineEdit(), QLineEdit(), QLineEdit()
        self.width, self.height = QDoubleSpinBox(), QDoubleSpinBox()
        for sp in (self.width, self.height):
            sp.setRange(1, 50000)
            sp.setDecimals(0)
            sp.setSuffix(" mm")
        self.cols, self.rows = QLineEdit(), QLineEdit()
        self.cols.setPlaceholderText("e.g. 750, 750, 750, 750 (empty: one column)")
        self.rows.setPlaceholderText("e.g. 2100, 560 (empty: one row)")
        f.addRow("Name", self.name)
        f.addRow("Description", self.desc)
        f.addRow("System", self.system)
        f.addRow("Width", self.width)
        f.addRow("Height", self.height)
        f.addRow("Column widths", self.cols)
        f.addRow("Row heights", self.rows)
        self.panes = QTableWidget(0, 1)
        self.panes.setHorizontalHeaderLabels(["Opening type of each pane"])
        self.panes.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.panes.setFixedHeight(110)
        f.addRow("Panes", self.panes)
        self.elev = ImagePicker()
        f.addRow("Own elevation picture", self.elev)
        top.addWidget(g1, 3)
        right = QVBoxLayout()
        self.preview = QLabel()
        self.preview.setFixedSize(340, 260)
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setFrameShape(QFrame.StyledPanel)
        right.addWidget(self.preview)
        self.result = QLabel()
        self.result.setWordWrap(True)
        self.result.setTextFormat(Qt.RichText)
        self.result.setMinimumWidth(260)
        right.addWidget(self.result, 1)
        top.addLayout(right, 2)

        g2 = QGroupBox("Glass and spacer")
        f2 = QFormLayout(g2)
        self.glass = QComboBox()
        self.glass_u = QLineEdit()
        self.glass_u.setPlaceholderText("empty: from the glass type")
        f2.addRow("Glass type", self.glass)
        f2.addRow("Own glass U-value [W/m²K]", self.glass_u)
        self.sp_mat, self.sp_frame, self.sp_glz = QComboBox(), QComboBox(), QComboBox()
        for k, (label, _t) in wr.SPACERS.items():
            if k != "manual":
                self.sp_mat.addItem(label, k)
        from .. import glazing as gz
        self._lib_spacers = {sp["name"]: sp for sp in gz.load_library().get("spacers", [])}
        self.sp_mat.insertSeparator(self.sp_mat.count())
        for name in self._lib_spacers:
            self.sp_mat.addItem(f"Library: {name}", "lib:" + name)
        self.sp_mat.insertSeparator(self.sp_mat.count())
        self.sp_mat.addItem(wr.SPACERS["manual"][0], "manual")
        for k, v in wr.FRAME_TYPES.items():
            self.sp_frame.addItem(v, k)
        for k, v in wr.GLAZING_TYPES.items():
            self.sp_glz.addItem(v, k)
        self.sp_psi = QLineEdit()
        self.sp_psi.setPlaceholderText("ψ in W/(m·K), e.g. from the spacer manufacturer")
        self.sp_info = QLabel()
        self.sp_info.setWordWrap(True)
        self.sp_info.setStyleSheet("color:#555")
        f2.addRow("Spacer", self.sp_mat)
        f2.addRow("Frame type", self.sp_frame)
        f2.addRow("Glazing type", self.sp_glz)
        f2.addRow("Manual ψ", self.sp_psi)
        f2.addRow("", self.sp_info)
        self.edge_src = QComboBox()
        self.edge_src.addItem("From the Blixo sections (NFRC edge-of-glass U-factor)", "sections")
        self.edge_src.addItem("From the spacer: Uedge = Ucog + ψ / 63.5 mm", "spacer")
        self.edge_label = QLabel("NFRC Uedge")
        f2.addRow(self.edge_label, self.edge_src)
        lay.addWidget(g2)

        g3 = QGroupBox("Frame sections (U-values from Blixo detail files)")
        v3 = QVBoxLayout(g3)
        self.sections = QTableWidget(0, len(self.SCOLS))
        self.sections.setHorizontalHeaderLabels(self.SCOLS)
        hh = self.sections.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.Stretch)
        hh.setSectionResizeMode(3, QHeaderView.Stretch)
        self.sections.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.sections.setMinimumHeight(190)
        self.sections.itemChanged.connect(self._section_edited)
        v3.addWidget(self.sections)
        row = QHBoxLayout()
        for text, fn in (("Add section", self.add_section), ("Remove", self.remove_section),
                         ("Choose Blixo file…", self.choose_file), ("Open in Blixo", self.open_file),
                         ("Import / recalculate from the files", self.importRequested.emit)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            row.addWidget(b)
        row.addStretch(1)
        v3.addLayout(row)
        note = QLabel("Areas come from the elevation (length × bf). Enter an area to use your CAD value instead. "
                      "A frame U-value can also be typed in when there is no Blixo file.")
        note.setWordWrap(True)
        note.setStyleSheet("color:#666")
        v3.addWidget(note)
        lay.addWidget(g3)

        g4 = QGroupBox("Glass area and perimeter (empty: from the elevation)")
        f4 = QHBoxLayout(g4)
        self.ag, self.lg, self.np = QLineEdit(), QLineEdit(), QLineEdit()
        for lab, wdg in (("Glass area [m²]", self.ag), ("Visible glass perimeter [m]", self.lg),
                         ("Number of panes", self.np)):
            f4.addWidget(QLabel(lab))
            f4.addWidget(wdg)
        lay.addWidget(g4)

        g5 = QGroupBox("Recommendations to improve the U-value (edit, keep or remove each)")
        v5 = QVBoxLayout(g5)
        self.sugg_box = QVBoxLayout()
        v5.addLayout(self.sugg_box)
        r5 = QHBoxLayout()
        b1, b2 = QPushButton("Generate again from the results"), QPushButton("Add your own comment")
        b1.clicked.connect(self.regenerate)
        b2.clicked.connect(self.add_custom)
        r5.addWidget(b1)
        r5.addWidget(b2)
        r5.addStretch(1)
        v5.addLayout(r5)
        lay.addWidget(g5)
        lay.addStretch(1)

        for wdg in (self.name, self.desc, self.system, self.cols, self.rows, self.glass_u, self.sp_psi,
                    self.ag, self.lg, self.np):
            wdg.textEdited.connect(self._store)
        for wdg in (self.width, self.height):
            wdg.valueChanged.connect(self._store)
        for wdg in (self.glass, self.sp_mat, self.sp_frame, self.sp_glz, self.edge_src):
            wdg.currentIndexChanged.connect(self._store)
        self.elev.changed.connect(self._store)
        self.cols.editingFinished.connect(self._fill_panes)
        self.rows.editingFinished.connect(self._fill_panes)

    # ---------------------------------------------------------------- load / store
    def load(self, rep, win):
        self._loading = True
        self.rep, self.win = rep, win
        self.name.setText(win.get("name", ""))
        self.desc.setText(win.get("description", ""))
        self.system.setText(win.get("system", ""))
        self.width.setValue(float(win.get("width") or 1000))
        self.height.setValue(float(win.get("height") or 1000))
        self.cols.setText(", ".join(f"{v:g}" for v in win.get("columns", [])))
        self.rows.setText(", ".join(f"{v:g}" for v in win.get("rows", [])))
        self.elev.set_data(win.get("elevation_image"))
        self.glass.clear()
        self.glass.addItem("—", "")
        for g in rep["glasses"]:
            self.glass.addItem(f"{g['name']}  (U {_num_text(g.get('u_value'), 2)})", g["name"])
        self.glass.setCurrentIndex(max(0, self.glass.findData(win.get("glass", ""))))
        self.glass_u.setText(_num_text(win.get("glass_u")))
        sp = win["spacer"]
        key = sp.get("material")
        if key == "library":
            key = "lib:" + sp.get("name", "")
            if self.sp_mat.findData(key) < 0:  # a spacer from another computer's library
                self.sp_mat.addItem(f"Report: {sp.get('name', '')}", key)
        self._report_spacer = dict(sp) if sp.get("material") == "library" else None
        self.sp_mat.setCurrentIndex(max(0, self.sp_mat.findData(key)))
        self.sp_frame.setCurrentIndex(max(0, self.sp_frame.findData(sp.get("frame_type"))))
        self.sp_glz.setCurrentIndex(max(0, self.sp_glz.findData(sp.get("glazing_type"))))
        self.sp_psi.setText(_num_text(sp.get("psi")))
        self.sp_psi.setEnabled(sp.get("material") == "manual")
        self.edge_src.setCurrentIndex(max(0, self.edge_src.findData(win.get("edge_source", "sections"))))
        nfrc = rep.get("standard") == wr.NFRC100
        self.edge_src.setVisible(nfrc)
        self.edge_label.setVisible(nfrc)
        self.ag.setText(_num_text(win.get("glass_area")))
        self.lg.setText(_num_text(win.get("perimeter")))
        self.np.setText(_num_text(win.get("pane_count"), 0))
        self._fill_panes(store=False)
        self._fill_sections()
        self._fill_suggestions()
        self._loading = False
        self.update_result()

    def _store(self, *_):
        if self._loading or self.win is None:
            return
        w = self.win
        w["name"], w["description"], w["system"] = self.name.text(), self.desc.text(), self.system.text()
        w["width"], w["height"] = self.width.value(), self.height.value()
        w["columns"], w["rows"] = _parse_list(self.cols.text()), _parse_list(self.rows.text())
        w["elevation_image"] = self.elev.data
        w["glass"] = self.glass.currentData() or ""
        w["glass_u"] = _parse(self.glass_u.text())
        manual = self.sp_mat.currentData() == "manual"
        self.sp_psi.setEnabled(manual)
        key = self.sp_mat.currentData() or "aluminium"
        w["spacer"] = {"material": key, "frame_type": self.sp_frame.currentData(),
                       "glazing_type": self.sp_glz.currentData(), "psi": _parse(self.sp_psi.text())}
        if key.startswith("lib:"):
            name = key[4:]
            lsp = self._lib_spacers.get(name) or (getattr(self, "_report_spacer", None) or {})
            w["spacer"].update(material="library", name=name, psi_class=lsp.get("psi_class", "improved"),
                               lib_psi=lsp.get("psi", lsp.get("lib_psi")))
        w["edge_source"] = self.edge_src.currentData()
        w["glass_area"], w["perimeter"] = _parse(self.ag.text()), _parse(self.lg.text())
        n = _parse(self.np.text())
        w["pane_count"] = int(n) if n else None
        self.update_result()
        self.changed.emit()

    def _fill_panes(self, store=True):
        if self.win is None:
            return
        if store and not self._loading:
            self.win["columns"], self.win["rows"] = _parse_list(self.cols.text()), _parse_list(self.rows.text())
        cols, rows = wr.pane_grid(self.win)
        n = len(cols) * len(rows)
        panes = list(self.win.get("panes") or [])
        panes = (panes + ["fixed"] * n)[:n]
        self.win["panes"] = panes
        self.panes.setRowCount(n)
        for i in range(n):
            cb = QComboBox()
            for k, v in wr.PANE_TYPES.items():
                cb.addItem(v, k)
            cb.setCurrentIndex(max(0, cb.findData(panes[i])))
            cb.currentIndexChanged.connect(lambda _=0, i=i, cb=cb: self._pane_changed(i, cb))
            self.panes.setCellWidget(i, 0, cb)
            c, r = i // len(rows), i % len(rows)
            self.panes.setVerticalHeaderItem(i, QTableWidgetItem(f"col {c + 1}, row {r + 1}"))
        if store:
            self._store()

    def _pane_changed(self, i, cb):
        self.win["panes"][i] = cb.currentData()
        self.update_result()
        self.changed.emit()

    def _fill_sections(self):
        self._loading = True
        t = self.sections
        t.setRowCount(0)
        geo = wr.section_geometry(self.win)
        for s, g in zip(self.win["sections"], geo):
            r = t.rowCount()
            t.insertRow(r)
            t.setItem(r, 0, QTableWidgetItem(s.get("name", "")))
            cb = QComboBox()
            for k, v in wr.ROLES.items():
                cb.addItem(v, k)
            cb.setCurrentIndex(max(0, cb.findData(s.get("role"))))
            cb.currentIndexChanged.connect(lambda _=0, s=s, cb=cb: self._role_changed(s, cb))
            t.setCellWidget(r, 1, cb)
            ln = QTableWidgetItem(_num_text(s.get("length"), 0) if s.get("role") == "custom"
                                  else f"{g['length'] * 1000:.0f}")
            if s.get("role") != "custom":
                ln.setFlags(ln.flags() & ~Qt.ItemIsEditable)
                ln.setForeground(QColor("#777"))
            t.setItem(r, 2, ln)
            fi = QTableWidgetItem(Path(s["file"]).name if s.get("file") else "")
            fi.setToolTip(s.get("file", ""))
            fi.setFlags(fi.flags() & ~Qt.ItemIsEditable)
            t.setItem(r, 3, fi)
            t.setItem(r, 4, QTableWidgetItem(_num_text(s.get("bf"), 2)))
            t.setItem(r, 5, QTableWidgetItem(_num_text(s.get("u_frame"), 3)))
            t.setItem(r, 6, QTableWidgetItem(_num_text(s.get("u_edge"), 3)))
            ar = QTableWidgetItem(_num_text(s.get("area"), 4))
            ar.setToolTip(f"From the elevation: {g['area']:.4f} m². Type a value to use your own area.")
            if s.get("area") in (None, ""):
                ar.setText("")
            t.setItem(r, 7, ar)
            pg = QTableWidgetItem()
            pg.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled)
            pg.setCheckState(Qt.Checked if s.get("include_pages", True) else Qt.Unchecked)
            t.setItem(r, 8, pg)
            err = (s.get("calc") or {}).get("error", "")
            st = QTableWidgetItem("⚠ " + err if err else ("calculated" if s.get("calc") else ""))
            st.setToolTip(err)
            st.setFlags(st.flags() & ~Qt.ItemIsEditable)
            if err:
                st.setForeground(QColor("#c03030"))
            t.setItem(r, 9, st)
        self._loading = False

    def _role_changed(self, s, cb):
        s["role"] = cb.currentData()
        if s["role"] == "vdiv":
            s["edge_sides"] = max(int(s.get("edge_sides") or 1), 2)
        self._fill_sections()
        self.update_result()
        self.changed.emit()

    def _section_edited(self, item):
        if self._loading or self.win is None:
            return
        s = self.win["sections"][item.row()]
        c = item.column()
        if c == 0:
            s["name"] = item.text()
        elif c == 2:
            s["length"] = _parse(item.text()) or 0.0
        elif c == 4:
            s["bf"] = _parse(item.text()) or 0.0
        elif c == 5:
            s["u_frame"] = _parse(item.text())
        elif c == 6:
            s["u_edge"] = _parse(item.text())
        elif c == 7:
            s["area"] = _parse(item.text())
        elif c == 8:
            s["include_pages"] = item.checkState() == Qt.Checked
        self.update_result()
        self.changed.emit()
        if c in (4,):
            QTimer.singleShot(0, self._fill_sections)

    def add_section(self):
        n = len(self.win["sections"]) + 1
        self.win["sections"].append(wr.new_section(f"Section {n}", "custom"))
        self._fill_sections()
        self.update_result()
        self.changed.emit()

    def remove_section(self):
        r = self.sections.currentRow()
        if r >= 0:
            del self.win["sections"][r]
            self._fill_sections()
            self.update_result()
            self.changed.emit()

    def choose_file(self):
        r = self.sections.currentRow()
        if r < 0:
            QMessageBox.information(self, "Sections", "Select a section first.")
            return
        st = QSettings()
        path, _ = QFileDialog.getOpenFileName(self, "Blixo detail of this section", st.value("dir", ""),
                                              "Blixo or Flixo detail (*.blx *.flx)")
        if not path:
            return
        st.setValue("dir", str(Path(path).parent))
        s = self.win["sections"][r]
        s["file"] = path
        if s.get("name", "").startswith("Section ") or not s.get("name"):
            s["name"] = Path(path).stem
        self._fill_sections()
        self.changed.emit()
        self.importRequested.emit()

    def open_file(self):
        r = self.sections.currentRow()
        if r >= 0 and self.win["sections"][r].get("file"):
            self.openInBlixo.emit(str(wr.resolve_file(self.rep, self.win["sections"][r]["file"])))

    # ---------------------------------------------------------------- suggestions
    def _fill_suggestions(self):
        while self.sugg_box.count():
            w = self.sugg_box.takeAt(0).widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()
        for s in self.win.get("suggestions", []):
            it = SuggestionItem(s)
            it.changed.connect(self.changed.emit)
            it.removed.connect(self._remove_suggestion)
            self.sugg_box.addWidget(it)
        if not self.win.get("suggestions"):
            lab = QLabel("No recommendations yet: press “Generate again from the results”.")
            lab.setStyleSheet("color:#777")
            self.sugg_box.addWidget(lab)

    def _remove_suggestion(self, s):
        self.win["suggestions"] = [x for x in self.win["suggestions"] if x is not s]
        self._fill_suggestions()
        self.changed.emit()

    def regenerate(self):
        new = wr.suggestions(self.rep, self.win)
        old = self.win.get("suggestions", [])
        if any(s.get("edited") for s in old):
            ans = QMessageBox.question(self, "Recommendations",
                                       "Keep the recommendations you edited?\n\nYes: keep your edited texts and "
                                       "update the others.\nNo: replace all with new texts.",
                                       QMessageBox.Yes | QMessageBox.No | QMessageBox.Cancel)
            if ans == QMessageBox.Cancel:
                return
            self.win["suggestions"] = wr.merge_suggestions(old, new) if ans == QMessageBox.Yes else new
        else:
            self.win["suggestions"] = wr.merge_suggestions(old, new)
        self._fill_suggestions()
        self.changed.emit()

    def add_custom(self):
        k = sum(1 for s in self.win.get("suggestions", []) if str(s.get("key", "")).startswith("custom")) + 1
        self.win.setdefault("suggestions", []).append({"key": f"custom{k}", "title": "", "text": "",
                                                       "include": True, "edited": True})
        self._fill_suggestions()
        self.changed.emit()

    # ---------------------------------------------------------------- results
    def update_result(self):
        if self.win is None:
            return
        from .window_pdf import draw_elevation
        img = QImage(680, 520, QImage.Format_RGB32)
        img.fill(QColor("white"))
        p = QPainter(img)
        try:
            s = img.width() / 130.0
            p.setTransform(QTransform().scale(s, s))
            p.setRenderHint(QPainter.Antialiasing)
            draw_elevation(p, self.win, QRectF(2, 2, 126, 96))
        finally:
            p.end()
        self.preview.setPixmap(QPixmap.fromImage(img).scaled(336, 256, Qt.KeepAspectRatio,
                                                             Qt.SmoothTransformation))
        r = wr.calculate(self.rep, self.win)
        psi, src = wr.spacer_psi(self.win)
        self.sp_info.setText(f"ψg = {wr.fmt(psi, 3)} W/(m·K) – {src}")
        nfrc = self.rep.get("standard") == wr.NFRC100
        lines = [f"Frame area Af: <b>{r['frame_area']:.3f} m²</b> ({r['frame_fraction'] * 100:.0f} %)"
                 if r["frame_fraction"] == r["frame_fraction"] else "",
                 f"Mean frame U: <b>{wr.fmt(r['uf_mean'])} W/(m²K)</b>",
                 f"Glass area Ag: <b>{r['glass_area']:.3f} m²</b>, perimeter lg {r['perimeter']:.3f} m",
                 ]
        if nfrc:
            lines += [f"Edge-of-glass area {r['edge_area']:.3f} m², Uedge {wr.fmt(r['u_edge'])}",
                      f"Centre-of-glass area {r['cog_area']:.3f} m², Ucog {wr.fmt(r['u_glass'], 2)}",
                      f"<span style='font-size:15pt;color:#0a7d72'><b>Ut = {wr.fmt(r['u_window'], 2)} W/(m²K)"
                      f"</b></span> ({wr.fmt(r['u_window_ip'], 2)} Btu/h·ft²·°F)"]
        else:
            lines += [f"Ug {wr.fmt(r['u_glass'], 2)}, ψg {wr.fmt(r['psi'], 3)}",
                      f"<span style='font-size:15pt;color:#0a7d72'><b>Uw = {wr.fmt(r['u_window'], 2)} W/(m²K)"
                      f"</b></span>"]
        if r["warnings"]:
            lines.append("<span style='color:#c03030'>" + "<br>".join(r["warnings"]) + "</span>")
        self.result.setText("<br>".join(x for x in lines if x))
        if not self._loading:
            for row, g in enumerate(wr.section_geometry(self.win)):
                s = self.win["sections"][row]
                it = self.sections.item(row, 2)
                if it is not None and s.get("role") != "custom":
                    self._loading = True
                    it.setText(f"{g['length'] * 1000:.0f}")
                    self._loading = False


class PreviewDialog(QDialog):
    def __init__(self, rep, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Report preview")
        self.rep, self.k, self.n = rep, 0, 0
        lay = QVBoxLayout(self)
        self.label = QLabel()
        self.label.setAlignment(Qt.AlignCenter)
        sc = QScrollArea()
        sc.setWidget(self.label)
        sc.setWidgetResizable(True)
        lay.addWidget(sc, 1)
        row = QHBoxLayout()
        self.prev, self.next = QPushButton("◀ Previous"), QPushButton("Next ▶")
        self.info = QLabel()
        self.prev.clicked.connect(lambda: self.show_page(self.k - 1))
        self.next.clicked.connect(lambda: self.show_page(self.k + 1))
        row.addWidget(self.prev)
        row.addWidget(self.info, 1, Qt.AlignCenter)
        row.addWidget(self.next)
        lay.addLayout(row)
        self.resize(720, 980)
        self.show_page(0)

    def show_page(self, k):
        from .window_pdf import render_page_image
        img, n = render_page_image(self.rep, max(0, k), dpi=90)
        self.n = n
        if img is None:
            self.info.setText("Nothing to show yet")
            return
        self.k = max(0, min(k, n - 1))
        self.label.setPixmap(QPixmap.fromImage(img))
        self.info.setText(f"Page {self.k + 1} of {n}")
        self.prev.setEnabled(self.k > 0)
        self.next.setEnabled(self.k < n - 1)


# ------------------------------------------------------------------ main window
class WindowReportWindow(QMainWindow):
    openInBlixo = Signal(str)

    def __init__(self, parent=None, path=None, standard=wr.ISO10077):
        super().__init__(parent)
        self.setAttribute(Qt.WA_DeleteOnClose, True)
        self.settings = QSettings()
        self.rep = wr.new_report(standard)
        self.dirty = False
        self._thread = None
        split = QSplitter()
        self.nav = QListWidget()
        self.nav.setMinimumWidth(190)
        self.nav.currentRowChanged.connect(self._nav_changed)
        split.addWidget(self.nav)
        self.stack = QStackedWidget()
        self.report_page, self.glass_page, self.window_page = ReportPage(), GlassPage(), WindowPage()
        for pg in (self.report_page, self.glass_page, self.window_page):
            self.stack.addWidget(pg)
            pg.changed.connect(self._changed)
        self.report_page.changed.connect(self._standard_maybe_changed)
        self.window_page.importRequested.connect(lambda: self.import_sections(current_only=True))
        self.window_page.openInBlixo.connect(self.openInBlixo.emit)
        split.addWidget(self.stack)
        split.setStretchFactor(1, 1)
        self.setCentralWidget(split)
        self._build_actions()
        self.resize(1250, 900)
        if path:
            self.open_path(path)
        else:
            self._fill_nav(0)
            self._set_title()

    def _build_actions(self):
        tb = QToolBar("Window report")
        tb.setObjectName("windowreport")
        self.addToolBar(tb)
        m = self.menuBar().addMenu("&File")

        def act(text, fn, key=None, menu=m, bar=True):
            a = QAction(text, self)
            if key:
                a.setShortcut(QKeySequence(key))
            a.triggered.connect(lambda *_: fn())
            menu.addAction(a)
            if bar:
                tb.addAction(a)
            return a

        act("New", self.file_new, QKeySequence.New)
        act("Open…", self.file_open, QKeySequence.Open)
        act("Save", self.file_save, QKeySequence.Save)
        act("Save as…", self.file_save_as, QKeySequence.SaveAs, bar=False)
        m.addSeparator()
        act("Preview", self.preview, "Ctrl+Shift+P")
        act("Export PDF…", self.export_pdf, "Ctrl+P")
        m.addSeparator()
        act("Close", self.close, QKeySequence.Close, bar=False)
        tb.addSeparator()
        w = self.menuBar().addMenu("&Windows")
        act("Add window type", self.add_window, menu=w)
        act("Duplicate window type", self.duplicate_window, menu=w)
        act("Remove window type", self.remove_window, menu=w)
        tb.addSeparator()
        act("Import / recalculate all sections", lambda: self.import_sections(False), menu=w)
        hm = self.menuBar().addMenu("&Help")
        act("Complete procedure (guide)", lambda: self._guide(1), "F1", menu=hm, bar=False)
        act("Window thermal report help", lambda: self._guide(None), menu=hm, bar=False)

    def _guide(self, topic):
        from .help import TOPICS, HelpDialog
        if topic is None:
            topic = next(i for i, (t, _) in enumerate(TOPICS) if t == "Window thermal report")
        HelpDialog(self, topic).exec()

    # ---------------------------------------------------------------- navigation
    def _fill_nav(self, select=0):
        self.nav.blockSignals(True)
        self.nav.clear()
        QListWidgetItem("Report and letterhead", self.nav)
        QListWidgetItem(f"Glass types ({len(self.rep['glasses'])})", self.nav)
        for w in self.rep["windows"]:
            QListWidgetItem(f"   {w.get('name', '')} – {w.get('description', '')}", self.nav)
        self.nav.blockSignals(False)
        self.nav.setCurrentRow(min(select, self.nav.count() - 1))
        self._nav_changed(self.nav.currentRow())

    def _nav_changed(self, row):
        if row == 0:
            self.report_page.load(self.rep)
            self.stack.setCurrentWidget(self.report_page)
        elif row == 1:
            self.glass_page.load(self.rep)
            self.stack.setCurrentWidget(self.glass_page)
        elif row >= 2:
            self.window_page.load(self.rep, self.rep["windows"][row - 2])
            self.stack.setCurrentWidget(self.window_page)

    def _current_window(self):
        r = self.nav.currentRow()
        return self.rep["windows"][r - 2] if r >= 2 else None

    def _changed(self):
        self.dirty = True
        self._set_title()
        r = self.nav.currentRow()
        if r == 1:
            self.nav.item(1).setText(f"Glass types ({len(self.rep['glasses'])})")
        elif r >= 2:
            w = self.rep["windows"][r - 2]
            self.nav.item(r).setText(f"   {w.get('name', '')} – {w.get('description', '')}")

    def _standard_maybe_changed(self):
        pass

    def _set_title(self):
        name = Path(self.rep.get("_path", "")).name or "Untitled window report"
        self.setWindowTitle(f"{name}{' *' if self.dirty else ''} – Blixo window report "
                            f"({wr.STANDARD_LABELS[self.rep.get('standard', wr.ISO10077)]})")

    # ---------------------------------------------------------------- windows
    def add_window(self):
        n = len(self.rep["windows"]) + 1
        w = wr.new_window(f"W{n:02d}")
        if self.rep["glasses"]:
            w["glass"] = self.rep["glasses"][0]["name"]
        self.rep["windows"].append(w)
        self._changed()
        self._fill_nav(len(self.rep["windows"]) + 1)

    def duplicate_window(self):
        w = self._current_window()
        if w is None:
            return
        c = wr.duplicate(w)
        c["name"] = (c.get("name") or "W") + " copy"
        self.rep["windows"].append(c)
        self._changed()
        self._fill_nav(len(self.rep["windows"]) + 1)

    def remove_window(self):
        w = self._current_window()
        if w is None:
            return
        if QMessageBox.question(self, "Remove", f"Remove the window type {w.get('name')}?") != QMessageBox.Yes:
            return
        self.rep["windows"].remove(w)
        self._changed()
        self._fill_nav(1)

    # ---------------------------------------------------------------- sections
    def import_sections(self, current_only=True):
        if self._thread is not None:
            return
        wins = [self._current_window()] if current_only else list(self.rep["windows"])
        wins = [w for w in wins if w is not None and any(s.get("file") for s in w["sections"])]
        if not wins:
            QMessageBox.information(self, "Sections", "No section has a Blixo file yet: choose the files first.")
            return
        self._prog = QProgressDialog("Calculating the frame sections…", None, 0, 0, self)
        self._prog.setWindowTitle("Blixo")
        self._prog.setMinimumDuration(0)
        self._prog.setWindowModality(Qt.WindowModal)
        self._prog.show()
        self._thread = QThread(self)
        self._worker = SectionWorker(self.rep, wins)
        self._worker.moveToThread(self._thread)
        self._thread.started.connect(self._worker.run)
        self._worker.progress.connect(self._prog.setLabelText)
        self._worker.finished.connect(self._sections_done)
        self._thread.start()

    def _sections_done(self, out):
        self._thread.quit()
        self._thread.wait()
        self._thread = None
        self._prog.close()
        problems = []
        for s, vals, err in out:
            if vals is None:
                s["calc"] = {"error": err.splitlines()[0] if err else "failed"}
                problems.append(f"{s.get('name')}: {err.splitlines()[0] if err else 'failed'}")
                continue
            wr.apply_section_values(s, vals)
            if vals.get("error"):
                problems.append(f"{s.get('name')}: {vals['error']}")
        for w in self.rep["windows"]:
            if not w.get("suggestions"):
                w["suggestions"] = wr.suggestions(self.rep, w)
        self._changed()
        self._nav_changed(self.nav.currentRow())
        if problems:
            QMessageBox.warning(self, "Frame sections", "\n\n".join(problems[:12]))

    # ---------------------------------------------------------------- files
    def _confirm(self):
        # a new report without glasses or windows has nothing worth saving (choosing the standard is not work)
        blank = not self.rep.get("_path") and not self.rep["glasses"] and not self.rep["windows"]
        if not self.dirty or blank:
            return True
        ans = QMessageBox.question(self, "Window report", "Save the changes to the window report?",
                                   QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel)
        if ans == QMessageBox.Save:
            return self.file_save()
        return ans == QMessageBox.Discard

    def file_new(self):
        if not self._confirm():
            return
        self.rep = wr.new_report(self.rep.get("standard", wr.ISO10077))
        self.dirty = False
        self._fill_nav(0)
        self._set_title()

    def file_open(self):
        if not self._confirm():
            return
        path, _ = QFileDialog.getOpenFileName(self, "Open window report", self.settings.value("bwrdir", ""), FILTER)
        if path:
            self.open_path(path)

    def open_path(self, path):
        try:
            self.rep = wr.load(path)
        except Exception as e:  # noqa: BLE001
            QMessageBox.critical(self, "Window report", f"Could not open the file:\n{e}")
            return
        self.settings.setValue("bwrdir", str(Path(path).parent))
        self.dirty = False
        self._fill_nav(2 if self.rep["windows"] else 0)
        self._set_title()

    def file_save(self):
        if not self.rep.get("_path"):
            return self.file_save_as()
        wr.save(self.rep, self.rep["_path"])
        self.dirty = False
        self._set_title()
        return True

    def file_save_as(self):
        name = (self.rep.get("project") or "window report").strip() or "window report"
        path, _ = QFileDialog.getSaveFileName(self, "Save window report",
                                              str(Path(self.settings.value("bwrdir", "")) / f"{name}.bwr"), FILTER)
        if not path:
            return False
        if not path.lower().endswith(".bwr"):
            path += ".bwr"
        self.settings.setValue("bwrdir", str(Path(path).parent))
        wr.save(self.rep, path)
        self.dirty = False
        self._set_title()
        return True

    def preview(self):
        PreviewDialog(self.rep, self).exec()

    def export_pdf(self):
        from .window_pdf import write_pdf
        name = (self.rep.get("project") or "window report").strip() or "window report"
        base = Path(self.rep["_path"]).with_suffix(".pdf") if self.rep.get("_path") else \
            Path(self.settings.value("pdfdir", "")) / f"{name}.pdf"
        path, _ = QFileDialog.getSaveFileName(self, "Export window report", str(base), "PDF document (*.pdf)")
        if not path:
            return
        if not path.lower().endswith(".pdf"):
            path += ".pdf"
        self.settings.setValue("pdfdir", str(Path(path).parent))
        prog = QProgressDialog("Writing the report (frame sections are calculated if needed)…", None, 0, 0, self)
        prog.setMinimumDuration(0)
        prog.show()
        try:
            errors = write_pdf(self.rep, path)
        except Exception as e:  # noqa: BLE001
            prog.close()
            QMessageBox.critical(self, "Window report", f"Could not write the PDF:\n{e}")
            return
        prog.close()
        msg = f"Saved {path}"
        if errors:
            QMessageBox.warning(self, "Window report", msg + "\n\nSome section pages are missing:\n" + "\n".join(errors))
        self.statusBar().showMessage(msg, 10000)

    def closeEvent(self, ev):
        if self._confirm():
            ev.accept()
        else:
            ev.ignore()
