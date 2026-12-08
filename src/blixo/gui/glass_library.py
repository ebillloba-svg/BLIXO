"""Glass library editor, glass data sheet import and the Insert → Glass unit dialog."""
from __future__ import annotations

import base64
import copy
from pathlib import Path

from PySide6.QtCore import QSettings, Qt
from PySide6.QtWidgets import (QAbstractItemView, QButtonGroup, QCheckBox, QComboBox, QDialog, QDialogButtonBox,
                               QDoubleSpinBox, QFileDialog, QFormLayout, QGroupBox, QHBoxLayout, QHeaderView,
                               QLabel, QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QPushButton,
                               QRadioButton, QSplitter, QTableWidget, QTableWidgetItem, QTabWidget, QVBoxLayout,
                               QWidget)

from .. import glazing as gz


def _f(text):
    try:
        return float(str(text).replace(",", "."))
    except (TypeError, ValueError):
        return None


def _t(v, nd=3):
    return "" if v in (None, "") else f"{float(v):.{nd}f}".rstrip("0").rstrip(".")


def pdf_text(path, pages=6) -> str:
    """Text of the first pages of a PDF (QtPdf)."""
    from PySide6.QtPdf import QPdfDocument
    doc = QPdfDocument()
    doc.load(str(path))
    if doc.status() != QPdfDocument.Status.Ready:
        raise OSError(f"Could not read {Path(path).name} as a PDF.")
    return "\n".join(doc.getAllText(i).text() for i in range(min(doc.pageCount(), pages)))


def datasheet_record(path) -> dict:
    p = Path(path)
    return {"name": p.name, "kind": "pdf" if p.suffix.lower() == ".pdf" else "image",
            "data": base64.b64encode(p.read_bytes()).decode("ascii")}


# --------------------------------------------------------------------------- data sheet import
class DatasheetDialog(QDialog):
    """Shows what was read from a supplier data sheet; the user checks and corrects it."""

    def __init__(self, info: dict, lib: dict, path, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"Glass data sheet – {Path(path).name}")
        self.info, self.lib, self.path = info, lib, path
        lay = QVBoxLayout(self)
        found = [k for k in ("u_en673", "u_winter", "u_summer", "u_plain", "shgc", "g", "vt") if k in info]
        head = QLabel(("Values read from the data sheet. Check them against the PDF and correct what is "
                       "wrong before saving.") if found else
                      "No performance values could be read from this PDF (it may be a scanned picture). "
                      "Type them from the data sheet; the PDF is attached to the glass either way.")
        head.setWordWrap(True)
        lay.addWidget(head)
        f = QFormLayout()
        self.name = QLineEdit(info.get("name") or Path(path).stem)
        self.makeup = QLineEdit(info.get("makeup", ""))
        self.u_pick = QComboBox()
        for lab, v in info.get("u_candidates", []):
            self.u_pick.addItem(f"{lab}: {v:g} W/m²K", v)
        self.u_pick.addItem("Type the value", None)
        # Ug is an EN 673 value only; an NFRC U-factor goes to Ucog (an empty Ug is calculated)
        self.u = QLineEdit(_t(gz.datasheet_ug(info)))
        self.u.setPlaceholderText("empty: calculated after EN 673")
        self.u_pick.currentIndexChanged.connect(
            lambda i: self.u.setText(_t(self.u_pick.itemData(i))) if self.u_pick.itemData(i) is not None else None)
        self.ucog = QLineEdit(_t(info.get("u_winter")))
        self.shgc = QLineEdit(_t(info.get("shgc") or info.get("g")))
        self.vt = QLineEdit(_t(info.get("vt")))
        self.thick = QLineEdit(_t(info.get("thickness")))
        self.gap = QLineEdit(_t(info.get("gap")))
        self.gas = QComboBox()
        self.gas.addItems([g["name"] for g in lib.get("gases", [])] or list(gz.GASES))
        self.gas.setCurrentText(info.get("gas", "Air"))
        self.panes = QLineEdit(" / ".join(_t(p) for p in info.get("panes", [])))
        f.addRow("Name", self.name)
        f.addRow("Make-up", self.makeup)
        f.addRow("U-value found", self.u_pick)
        f.addRow("Ug (EN 673) [W/m²K]", self.u)
        f.addRow("Ucog NFRC winter [W/m²K]", self.ucog)
        f.addRow("SHGC / g", self.shgc)
        f.addRow("Light transmittance VT (0–1)", self.vt)
        f.addRow("Total thickness [mm]", self.thick)
        f.addRow("Panes, outside → inside [mm]", self.panes)
        f.addRow("Gap [mm]", self.gap)
        f.addRow("Gas", self.gas)
        lay.addLayout(f)
        notes = info.get("notes", [])
        if info.get("standard"):
            notes = [f"Calculation basis on the sheet: {info['standard']}."] + notes
        if notes:
            n = QLabel("\n".join("• " + x for x in notes))
            n.setWordWrap(True)
            n.setStyleSheet("color:#8a5a00")
            lay.addWidget(n)
        if info.get("layers"):
            mk = QLabel("Make-up read from the sheet (outside → inside): " + " | ".join(
                f"{x['t']:g} mm {x.get('desc') or x.get('gas', '')}" for x in info["layers"])
                + ". Coated panes become low-e / solar control panes; check them in the library.")
            mk.setWordWrap(True)
            lay.addWidget(mk)
        bb = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        for b in bb.buttons():  # Enter in a field must not save the unit unseen
            b.setAutoDefault(False)
            b.setDefault(False)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def unit(self) -> dict:
        info = dict(self.info)
        info.update(gap=_f(self.gap.text()), gas=self.gas.currentText(), thickness=_f(self.thick.text()))
        panes = [_f(x) for x in self.panes.text().replace("+", "/").split("/") if _f(x)]
        info["panes"] = panes
        read = [x["t"] for x in info.get("layers", []) if x["kind"] == "glass"]
        gaps = [x["t"] for x in info.get("layers", []) if x["kind"] == "gap"]
        if info.get("layers") and (panes != read or (info.get("gap") and gaps and info["gap"] != gaps[0])):
            info.pop("layers")  # the user changed the make-up: build it from the fields
        info = {k: v for k, v in info.items() if v not in (None, [])}
        u = gz.unit_from_datasheet(info, self.lib, self.name.text().strip())
        u.update(description=self.makeup.text().strip(), ug=_f(self.u.text()), ucog=_f(self.ucog.text()),
                 shgc=_f(self.shgc.text()), vt=_f(self.vt.text()), datasheet=datasheet_record(self.path))
        u["name"] = gz.unique_name(u["name"], [x["name"] for x in self.lib["units"]])
        return u


def import_datasheet(parent, lib) -> dict | None:
    """Pick a PDF, read it and return the new unit (or None)."""
    st = QSettings("Blixo", "Blixo")
    path, _ = QFileDialog.getOpenFileName(parent, "Import glass data sheet", st.value("glassdir", ""),
                                          "Glass data sheet (*.pdf)")
    if not path:
        return None
    st.setValue("glassdir", str(Path(path).parent))
    try:
        info = gz.parse_datasheet(pdf_text(path))
    except Exception as e:  # noqa: BLE001 - shown to the user
        QMessageBox.warning(parent, "Glass data sheet", str(e))
        return None
    dlg = DatasheetDialog(info, lib, path, parent)
    return dlg.unit() if dlg.exec() == QDialog.Accepted else None


# --------------------------------------------------------------------------- library editor
class UnitEditor(QWidget):
    def __init__(self, lib, parent=None):
        super().__init__(parent)
        self.lib, self.unit, self._loading = lib, None, False
        self.on_change = lambda: None
        lay = QVBoxLayout(self)
        f = QFormLayout()
        self.name = QLineEdit()
        self.desc = QLineEdit()
        self.manu = QLineEdit()
        f.addRow("Name", self.name)
        f.addRow("Description", self.desc)
        f.addRow("Manufacturer", self.manu)
        lay.addLayout(f)
        g = QGroupBox("Make-up, outside → inside")
        gl = QVBoxLayout(g)
        self.layers = QTableWidget(0, 3)
        self.layers.setHorizontalHeaderLabels(["Layer", "Glass / gap [mm]", "Turn pane / gas"])
        self.layers.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.layers.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.layers.setToolTip("Turn pane: the pane's face 2 (its coating) faces outside instead of inside. "
                               "A low-e on face 3 is the inner pane turned.")
        self.layers.verticalHeader().setVisible(False)
        gl.addWidget(self.layers)
        row = QHBoxLayout()
        for text, fn in (("Add gap + glass", self.add_pane), ("Remove last gap + glass", self.remove_pane)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            row.addWidget(b)
        row.addStretch(1)
        gl.addLayout(row)
        lay.addWidget(g)
        g2 = QGroupBox("Values (leave empty to use the calculated value)")
        f2 = QFormLayout(g2)
        self.spacer = QComboBox()
        self.ug, self.ucog, self.shgc, self.vt = QLineEdit(), QLineEdit(), QLineEdit(), QLineEdit()
        f2.addRow("Air-space spacer", self.spacer)
        f2.addRow("Ug EN 673 [W/m²K]", self.ug)
        f2.addRow("Ucog NFRC 100 [W/m²K]", self.ucog)
        f2.addRow("SHGC / g", self.shgc)
        f2.addRow("VT", self.vt)
        lay.addWidget(g2)
        self.result = QLabel()
        self.result.setWordWrap(True)
        self.result.setTextFormat(Qt.RichText)
        lay.addWidget(self.result)
        ds = QHBoxLayout()
        self.ds_label = QLabel()
        b1, b2 = QPushButton("Attach data sheet…"), QPushButton("Remove data sheet")
        b1.clicked.connect(self.attach)
        b2.clicked.connect(self.detach)
        ds.addWidget(QLabel("Data sheet:"))
        ds.addWidget(self.ds_label, 1)
        ds.addWidget(b1)
        ds.addWidget(b2)
        lay.addLayout(ds)
        for w in (self.name, self.desc, self.manu, self.ug, self.ucog, self.shgc, self.vt):
            w.editingFinished.connect(self.store)
        self.spacer.currentIndexChanged.connect(self.store)

    def load(self, unit):
        self.unit = unit
        self.setEnabled(unit is not None)
        if unit is None:
            return
        self._loading = True
        self.name.setText(unit.get("name", ""))
        self.desc.setText(unit.get("description", ""))
        self.manu.setText(unit.get("manufacturer", ""))
        self.spacer.blockSignals(True)
        self.spacer.clear()
        self.spacer.addItems([sp["name"] for sp in self.lib.get("spacers", [])])
        self.spacer.setCurrentText(gz.find_spacer(self.lib, unit.get("spacer"))["name"])
        self.spacer.blockSignals(False)
        for w, k in ((self.ug, "ug"), (self.ucog, "ucog"), (self.shgc, "shgc"), (self.vt, "vt")):
            w.setText(_t(unit.get(k)))
        self._fill_layers()
        self._loading = False
        self.update_result()

    def _glass_combo(self, current):
        c = QComboBox()
        c.addItems([g["name"] for g in self.lib["glasses"]])
        if current and c.findText(current) < 0:
            c.addItem(current)
        c.setCurrentText(current or "")
        c.currentIndexChanged.connect(self._layers_edited)
        return c

    def _fill_layers(self):
        t = self.layers
        t.setRowCount(0)
        for lay in self.unit.get("layers", []):
            r = t.rowCount()
            t.insertRow(r)
            if "glass" in lay:
                t.setItem(r, 0, QTableWidgetItem("Glass"))
                name = lay["glass"]["name"] if isinstance(lay["glass"], dict) else lay["glass"]
                t.setCellWidget(r, 1, self._glass_combo(name))
                cb = QCheckBox("flip")
                cb.setChecked(lay.get("flip", False))
                cb.toggled.connect(self._layers_edited)
                t.setCellWidget(r, 2, cb)
            else:
                t.setItem(r, 0, QTableWidgetItem("Gap"))
                c = QComboBox()
                c.setEditable(True)
                c.addItems([_t(x) for x in gz.gap_sizes(self.lib)])
                c.setCurrentText(_t(lay.get("gap", 12)))
                c.currentTextChanged.connect(self._layers_edited)
                t.setCellWidget(r, 1, c)
                gcb = QComboBox()
                gcb.addItems([g["name"] for g in self.lib.get("gases", [])] or list(gz.GASES))
                gcb.setCurrentText(lay.get("gas", "Air"))
                gcb.currentIndexChanged.connect(self._layers_edited)
                t.setCellWidget(r, 2, gcb)
            t.item(r, 0).setFlags(Qt.ItemIsEnabled)

    def _layers_edited(self, *_):
        if self._loading or self.unit is None:
            return
        layers = []
        for r in range(self.layers.rowCount()):
            if self.layers.item(r, 0).text() == "Glass":
                layers.append({"glass": self.layers.cellWidget(r, 1).currentText(),
                               "flip": self.layers.cellWidget(r, 2).isChecked()})
            else:
                layers.append({"gap": _f(self.layers.cellWidget(r, 1).currentText()) or 12.0,
                               "gas": self.layers.cellWidget(r, 2).currentText()})
        self.unit["layers"] = layers
        self.update_result()
        self.on_change()

    def add_pane(self):
        if self.unit is None:
            return
        last = next((x for x in reversed(self.unit["layers"]) if "glass" in x), {"glass": "Clear float 6 mm"})
        self.unit["layers"] += [{"gap": 16.0, "gas": "Argon 90%"}, {"glass": last["glass"], "flip": False}]
        self.load(self.unit)
        self.on_change()

    def remove_pane(self):
        if self.unit and len(self.unit["layers"]) >= 3:
            del self.unit["layers"][-2:]
            self.load(self.unit)
            self.on_change()

    def store(self, *_):
        if self._loading or self.unit is None:
            return
        u = self.unit
        u.update(name=self.name.text().strip() or u["name"], description=self.desc.text(),
                 manufacturer=self.manu.text(), spacer=self.spacer.currentText(),
                 ug=_f(self.ug.text()), ucog=_f(self.ucog.text()), shgc=_f(self.shgc.text()), vt=_f(self.vt.text()))
        self.update_result()
        self.on_change()

    def update_result(self):
        u = self.unit
        if u is None:
            return
        p = gz.performance(u, self.lib)
        if p.get("error"):
            self.result.setText(f"<span style='color:#b00020'>{p['error']}</span>")
        else:
            c = p["calc"]
            self.ug.setPlaceholderText(f"calculated {c['ug']:.2f} (EN 673: {round(c['ug'], 1):.1f})")
            self.ucog.setPlaceholderText(f"estimated {c['ucog']:.2f}")
            self.shgc.setPlaceholderText(f"typical {c['shgc']:.2f}")
            self.vt.setPlaceholderText(f"estimated {c['vt']:.2f}")
            self.result.setText(
                f"<b>{gz.makeup(u, self.lib)}</b> – {p['thickness']:g} mm<br>"
                f"Ug = <b>{gz.fmt_u(p['ug'])}</b> W/m²K &nbsp; Ucog (NFRC) = <b>{gz.fmt_u(p['ucog'])}</b> W/m²K "
                f"({p['ucog'] * 0.17611:.3f} Btu/h·ft²·°F) &nbsp; SHGC {gz.fmt_u(p['shgc'])} &nbsp; VT {gz.fmt_u(p['vt'])}"
                "<br><small>Calculated: Ug after EN 673; Ucog with NFRC 100 conditions and ISO 15099 "
                "correlations (estimate); SHGC and VT typical values. Values you type (from the data sheet) "
                "are used instead.</small>")
        ds = u.get("datasheet") or {}
        self.ds_label.setText(ds.get("name", "—") if ds.get("data") else "—")

    def attach(self):
        if self.unit is None:
            return
        st = QSettings("Blixo", "Blixo")
        path, _ = QFileDialog.getOpenFileName(self, "Glass data sheet", st.value("glassdir", ""),
                                              "PDF or picture (*.pdf *.png *.jpg *.jpeg)")
        if path:
            st.setValue("glassdir", str(Path(path).parent))
            self.unit["datasheet"] = datasheet_record(path)
            self.update_result()
            self.on_change()

    def detach(self):
        if self.unit is not None:
            self.unit["datasheet"] = None
            self.update_result()
            self.on_change()


class PaneTable(QWidget):
    COLS = ["Name", "Type", "Thickness [mm]", "ε face 1", "ε face 2", "Interlayer [mm]", "Interlayer",
            "VT", "Tsol", "Manufacturer"]
    KEYS = ["name", "type", "thickness", "e1", "e2", "interlayer", "interlayer_type", "vt", "tsol", "manufacturer"]

    def __init__(self, lib, parent=None):
        super().__init__(parent)
        self.lib, self._loading = lib, False
        self.on_change = lambda: None
        lay = QVBoxLayout(self)
        tip = QLabel("Glass panes used in the glass units. ε face 1 is the outside face of the pane as listed, "
                     "ε face 2 the other one (uncoated 0.837, soft low-e 0.02–0.04, hard low-e 0.15). Double-click "
                     "a cell to edit it.")
        tip.setWordWrap(True)
        lay.addWidget(tip)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search panes…")
        self.search.textChanged.connect(self._filter)
        lay.addWidget(self.search)
        self.table = QTableWidget(0, len(self.COLS))
        self.table.setHorizontalHeaderLabels(self.COLS)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.itemChanged.connect(self._edited)
        lay.addWidget(self.table, 1)
        row = QHBoxLayout()
        for text, fn in (("Add pane", self.add), ("Duplicate", self.duplicate), ("Delete", self.delete)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            row.addWidget(b)
        row.addStretch(1)
        lay.addLayout(row)
        self.load()

    def load(self):
        self._loading = True
        t = self.table
        t.setRowCount(0)
        for g in self.lib["glasses"]:
            r = t.rowCount()
            t.insertRow(r)
            for c, k in enumerate(self.KEYS):
                if k == "type":
                    cb = QComboBox()
                    for key, lab in gz.PANE_TYPES.items():
                        cb.addItem(lab, key)
                    cb.setCurrentIndex(max(0, cb.findData(g.get("type", "clear"))))
                    cb.currentIndexChanged.connect(lambda _i, r=r, cb=cb: self._set(r, "type", cb.currentData()))
                    t.setCellWidget(r, c, cb)
                elif k == "interlayer_type":
                    cb = QComboBox()
                    cb.addItems(list(gz.INTERLAYERS))
                    cb.setCurrentText(g.get(k, "PVB"))
                    cb.currentTextChanged.connect(lambda v, r=r: self._set(r, "interlayer_type", v))
                    t.setCellWidget(r, c, cb)
                else:
                    v = g.get(k, "")
                    t.setItem(r, c, QTableWidgetItem(_t(v, 3) if isinstance(v, (int, float)) else str(v or "")))
        self._loading = False
        self._filter(self.search.text())

    def _filter(self, text):
        text = text.lower()
        for r in range(self.table.rowCount()):
            it = self.table.item(r, 0)
            self.table.setRowHidden(r, bool(text) and text not in (it.text().lower() if it else ""))

    def _set(self, r, key, value):
        if not self._loading:
            self.lib["glasses"][r][key] = value
            self.on_change()

    def _edited(self, item):
        if self._loading:
            return
        r, k = item.row(), self.KEYS[item.column()]
        g = self.lib["glasses"][r]
        if k in ("name", "manufacturer"):
            old = g.get(k)
            g[k] = item.text().strip()
            if k == "name":
                for u in self.lib["units"]:
                    for lay in u["layers"]:
                        if lay.get("glass") == old:
                            lay["glass"] = g["name"]
        else:
            v = _f(item.text())
            if v is not None:
                g[k] = v
        self.on_change()

    def add(self):
        names = [g["name"] for g in self.lib["glasses"]]
        self.lib["glasses"].append(gz.new_glass(gz.unique_name("New glass 6 mm", names)))
        self.load()
        self.table.selectRow(self.table.rowCount() - 1)
        self.on_change()

    def duplicate(self):
        r = self.table.currentRow()
        if r >= 0:
            g = copy.deepcopy(self.lib["glasses"][r])
            g["name"] = gz.unique_name(g["name"], [x["name"] for x in self.lib["glasses"]])
            self.lib["glasses"].insert(r + 1, g)
            self.load()
            self.on_change()

    def delete(self):
        r = self.table.currentRow()
        if r < 0:
            return
        name = self.lib["glasses"][r]["name"]
        used = [u["name"] for u in self.lib["units"] if any(lay.get("glass") == name for lay in u["layers"])]
        if used:
            QMessageBox.information(self, "Glass library", f"{name} is used in: " + ", ".join(used[:8]))
            return
        del self.lib["glasses"][r]
        self.lib.setdefault("deleted", []).append(name)
        self.load()
        self.on_change()


class SpacerTab(QWidget):
    """Air-space spacers (spacer bars) and the air spaces themselves: gap widths and gas fills."""
    COLS = ["Name", "Type", "Model", "Wall λ [W/mK]", "Wall [mm]", "Desiccant λ", "λeq two-box", "Height [mm]",
            "ψ table", "Maker ψ [W/mK]", "Widths [mm]", "Manufacturer", "Notes"]
    KEYS = ["name", "type", "model", "wall_lambda", "wall_thickness", "core_lambda", "box_lambda", "height",
            "psi_class", "psi", "widths", "manufacturer", "notes"]
    CHOICES = {"type": gz.SPACER_TYPES, "model": gz.SPACER_MODELS,
               "psi_class": {"ordinary": "Aluminium / steel (ordinary)", "improved": "Warm edge (improved)"}}

    def __init__(self, lib, parent=None):
        super().__init__(parent)
        self.lib, self._loading = lib, False
        self.on_change = lambda: None
        lay = QVBoxLayout(self)
        g1 = QGroupBox("Air-space spacers")
        l1 = QVBoxLayout(g1)
        tip = QLabel("The spacer bar that forms the air space. <b>Hollow profile</b>: walls of the given λ and "
                     "thickness filled with desiccant (aluminium, steel). <b>Two-box model</b>: one rectangle "
                     "with the equivalent conductivity λeq,2B from the spacer's BF data sheet (warm edge). The ψ "
                     "table decides ψg in the window report (EN ISO 10077-1); a manufacturer ψ is used instead "
                     "when you enter one. Values marked typical should be replaced with the manufacturer's data.")
        tip.setWordWrap(True)
        l1.addWidget(tip)
        self.table = QTableWidget(0, len(self.COLS))
        self.table.setHorizontalHeaderLabels(self.COLS)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(len(self.COLS) - 1, QHeaderView.Stretch)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.itemChanged.connect(self._edited)
        l1.addWidget(self.table, 1)
        row = QHBoxLayout()
        for text, fn in (("Add spacer", self.add), ("Duplicate", self.duplicate), ("Delete", self.delete)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            row.addWidget(b)
        row.addStretch(1)
        l1.addLayout(row)
        lay.addWidget(g1, 3)
        g2 = QGroupBox("Air spaces: gap widths and gas fills")
        l2 = QVBoxLayout(g2)
        f = QFormLayout()
        self.gaps = QLineEdit()
        self.gaps.setToolTip("Gap widths offered in the glass unit make-up, separated by spaces or commas.")
        self.gaps.editingFinished.connect(self._gaps)
        f.addRow("Gap widths [mm]", self.gaps)
        l2.addLayout(f)
        self.gases = QTableWidget(0, 3)
        self.gases.setHorizontalHeaderLabels(["Gas fill", "Argon [%]", "Krypton [%]"])
        self.gases.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.gases.itemChanged.connect(self._gas_edited)
        l2.addWidget(self.gases, 1)
        row2 = QHBoxLayout()
        for text, fn in (("Add gas fill", self.add_gas), ("Delete gas fill", self.del_gas)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            row2.addWidget(b)
        row2.addStretch(1)
        l2.addLayout(row2)
        lay.addWidget(g2, 2)
        self.load()

    def load(self):
        self._loading = True
        t = self.table
        t.setRowCount(0)
        for sp in self.lib.get("spacers", []):
            r = t.rowCount()
            t.insertRow(r)
            for c, k in enumerate(self.KEYS):
                if k in self.CHOICES:
                    cb = QComboBox()
                    for key, lab in self.CHOICES[k].items():
                        cb.addItem(lab, key)
                    cb.setCurrentIndex(max(0, cb.findData(sp.get(k))))
                    cb.currentIndexChanged.connect(lambda _i, r=r, k=k, cb=cb: self._set(r, k, cb.currentData()))
                    t.setCellWidget(r, c, cb)
                    continue
                v = sp.get(k)
                text = " ".join(_t(x) for x in v) if k == "widths" else (
                    _t(v, 4) if isinstance(v, (int, float)) else str(v or ""))
                t.setItem(r, c, QTableWidgetItem(text))
        self.gaps.setText(" ".join(_t(x) for x in gz.gap_sizes(self.lib)))
        self.gases.setRowCount(0)
        for g in self.lib.get("gases", []):
            r = self.gases.rowCount()
            self.gases.insertRow(r)
            for c, k in enumerate(("name", "argon", "krypton")):
                self.gases.setItem(r, c, QTableWidgetItem(_t(g.get(k)) if c else g.get("name", "")))
        self._loading = False

    def _set(self, r, k, v):
        if not self._loading:
            self.lib["spacers"][r][k] = v
            self.on_change()

    def _edited(self, item):
        if self._loading:
            return
        r, k = item.row(), self.KEYS[item.column()]
        sp = self.lib["spacers"][r]
        if k in ("name", "manufacturer", "notes"):
            old = sp.get(k)
            sp[k] = item.text().strip()
            if k == "name":
                for u in self.lib.get("units", []):
                    if u.get("spacer") == old:
                        u["spacer"] = sp["name"]
        elif k == "widths":
            sp[k] = [x for x in (_f(v) for v in item.text().replace(",", " ").split()) if x]
        else:
            sp[k] = _f(item.text())
        self.on_change()

    def _gaps(self):
        vals = sorted({x for x in (_f(v) for v in self.gaps.text().replace(",", " ").split()) if x and x > 0})
        if vals:
            self.lib["gaps"] = vals
            self.on_change()

    def _gas_edited(self, item):
        if self._loading:
            return
        g = self.lib["gases"][item.row()]
        k = ("name", "argon", "krypton")[item.column()]
        g[k] = item.text().strip() if k == "name" else max(0.0, min(100.0, _f(item.text()) or 0.0))
        gz.register_gases(self.lib)
        self.on_change()

    def add(self):
        names = [x["name"] for x in self.lib["spacers"]]
        self.lib["spacers"].append(gz.new_spacer(gz.unique_name("New spacer", names)))
        self.load()
        self.table.selectRow(self.table.rowCount() - 1)
        self.on_change()

    def duplicate(self):
        r = self.table.currentRow()
        if r >= 0:
            sp = copy.deepcopy(self.lib["spacers"][r])
            sp["name"] = gz.unique_name(sp["name"], [x["name"] for x in self.lib["spacers"]])
            self.lib["spacers"].insert(r + 1, sp)
            self.load()
            self.on_change()

    def delete(self):
        r = self.table.currentRow()
        if r >= 0 and len(self.lib["spacers"]) > 1:
            name = self.lib["spacers"].pop(r)["name"]
            self.lib.setdefault("deleted", []).append(name)
            self.load()
            self.on_change()

    def add_gas(self):
        names = [g["name"] for g in self.lib["gases"]]
        self.lib["gases"].append({"name": gz.unique_name("Argon 85%", names), "argon": 85, "krypton": 0})
        gz.register_gases(self.lib)
        self.load()
        self.on_change()

    def del_gas(self):
        r = self.gases.currentRow()
        if r >= 0 and self.lib["gases"][r]["name"] != "Air":
            name = self.lib["gases"].pop(r)["name"]
            self.lib.setdefault("deleted", []).append(name)
            self.load()
            self.on_change()


class GlassLibraryDialog(QDialog):
    """Tools → Glass library. With choose=True a "Use this glass" button returns the selected unit."""

    def __init__(self, parent=None, choose=False, standard="iso10077"):
        super().__init__(parent)
        self.setWindowTitle("Glass library")
        self.resize(1100, 720)
        self.lib = gz.load_library()
        self.standard = standard
        self.dirty = False
        self.chosen = None
        tabs = QTabWidget()
        # units tab
        w = QWidget()
        h = QHBoxLayout(w)
        left = QVBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search glass units…")
        self.search.textChanged.connect(self._fill)
        left.addWidget(self.search)
        self.list = QListWidget()
        self.list.currentRowChanged.connect(self._select)
        left.addWidget(self.list, 1)
        grid = QHBoxLayout()
        for text, fn in (("New", self.new_unit), ("Duplicate", self.dup_unit), ("Delete", self.del_unit)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            grid.addWidget(b)
        left.addLayout(grid)
        imp = QPushButton("Import data sheet PDF…")
        imp.clicked.connect(self.import_pdf)
        left.addWidget(imp)
        lw = QWidget()
        lw.setLayout(left)
        self.editor = UnitEditor(self.lib)
        self.editor.on_change = self._changed
        sp = QSplitter()
        sp.addWidget(lw)
        sp.addWidget(self.editor)
        sp.setSizes([330, 770])
        h.addWidget(sp)
        tabs.addTab(w, "Glass units")
        self.panes = PaneTable(self.lib)
        self.panes.on_change = self._panes_changed
        tabs.addTab(self.panes, "Glass panes")
        self.spacers = SpacerTab(self.lib)
        self.spacers.on_change = self._panes_changed
        tabs.addTab(self.spacers, "Spacers and air spaces")
        lay = QVBoxLayout(self)
        lay.addWidget(tabs, 1)
        foot = QHBoxLayout()
        rest = QPushButton("Restore missing defaults")
        rest.clicked.connect(self.restore)
        foot.addWidget(rest)
        foot.addWidget(QLabel(f"Saved in {gz.library_path()}"))
        foot.addStretch(1)
        if choose:
            use = QPushButton("Use this glass")
            use.setDefault(True)
            use.clicked.connect(self.use)
            foot.addWidget(use)
        close = QPushButton("Close")
        close.clicked.connect(self.accept if not choose else self.reject)
        foot.addWidget(close)
        lay.addLayout(foot)
        self._fill()

    def _visible_units(self):
        q = self.search.text().lower()
        return [u for u in self.lib["units"] if not q or q in u["name"].lower() or q in u.get("description", "").lower()]

    def _fill(self, *_, select=None):
        self.list.blockSignals(True)
        self.list.clear()
        self._shown = self._visible_units()
        for u in self._shown:
            p = gz.performance(u, self.lib)
            val = p.get("ucog") if self.standard == "nfrc100" else p.get("ug")
            it = QListWidgetItem(f"{u['name']}   ({gz.fmt_u(val)})")
            it.setToolTip(gz.makeup(u, self.lib))
            self.list.addItem(it)
        self.list.blockSignals(False)
        row = self._shown.index(select) if select in self._shown else (0 if self._shown else -1)
        self.list.setCurrentRow(row)
        self._select(row)

    def _select(self, row):
        self.editor.load(self._shown[row] if 0 <= row < len(self._shown) else None)

    def _changed(self):
        self.dirty = True
        it = self.list.currentItem()
        u = self.editor.unit
        if it and u:
            p = gz.performance(u, self.lib)
            val = p.get("ucog") if self.standard == "nfrc100" else p.get("ug")
            it.setText(f"{u['name']}   ({gz.fmt_u(val)})")

    def _panes_changed(self):
        self.dirty = True
        self.editor.load(self.editor.unit)

    def new_unit(self):
        u = gz.new_unit(gz.unique_name("New glass unit", [x["name"] for x in self.lib["units"]]),
                        [{"glass": "Clear float 6 mm", "flip": False}, {"gap": 16.0, "gas": "Argon 90%"},
                         {"glass": "Low-e soft coat 6 mm (ε 0.03)", "flip": True}])
        self.lib["units"].insert(0, u)
        self.search.clear()
        self._fill(select=u)
        self.dirty = True

    def dup_unit(self):
        u = self.editor.unit
        if u:
            c = copy.deepcopy(u)
            c["name"] = gz.unique_name(u["name"], [x["name"] for x in self.lib["units"]])
            c["source"] = "user"
            self.lib["units"].insert(self.lib["units"].index(u) + 1, c)
            self._fill(select=c)
            self.dirty = True

    def del_unit(self):
        u = self.editor.unit
        if u and QMessageBox.question(self, "Glass library", f"Delete {u['name']}?") == QMessageBox.Yes:
            self.lib["units"].remove(u)
            self.lib.setdefault("deleted", []).append(u["name"])
            self._fill()
            self.dirty = True

    def import_pdf(self):
        u = import_datasheet(self, self.lib)
        if u:
            same = [x for x in self.lib["units"] if (x.get("datasheet") or {}).get("name")
                    and x["datasheet"]["name"] == (u.get("datasheet") or {}).get("name")]
            if same:
                box = QMessageBox(QMessageBox.Question, "Glass data sheet",
                                  f"This data sheet was imported before as \"{same[0]['name']}\".",
                                  parent=self)
                rep = box.addButton("Replace it", QMessageBox.AcceptRole)
                box.addButton("Keep both", QMessageBox.ActionRole)
                cancel = box.addButton(QMessageBox.Cancel)
                box.exec()
                if box.clickedButton() is cancel:
                    return
                if box.clickedButton() is rep:
                    for x in same:
                        self.lib["units"].remove(x)
                    u["name"] = gz.unique_name(same[0]["name"], [x["name"] for x in self.lib["units"]])
            self.lib["units"].insert(0, u)
            self.search.clear()
            self._fill(select=u)
            self.dirty = True

    def restore(self):
        self.lib["deleted"] = []
        names_g = {g["name"] for g in self.lib["glasses"]}
        names_u = {u["name"] for u in self.lib["units"]}
        self.lib["glasses"] += [copy.deepcopy(g) for g in gz.DEFAULT_LIBRARY["glasses"] if g["name"] not in names_g]
        self.lib["units"] += [copy.deepcopy(u) for u in gz.DEFAULT_LIBRARY["units"] if u["name"] not in names_u]
        for key in ("spacers", "gases"):
            have = {x["name"] for x in self.lib.get(key, [])}
            self.lib.setdefault(key, []).extend(copy.deepcopy(x) for x in gz.DEFAULT_LIBRARY[key]
                                                if x["name"] not in have)
        gz.register_gases(self.lib)
        self.spacers.load()
        self.panes.load()
        self._fill()
        self.dirty = True

    def save(self):
        if self.dirty:
            try:
                gz.save_library(self.lib)
            except OSError as e:
                QMessageBox.warning(self, "Glass library", f"Could not save the library:\n{e}")
            self.dirty = False

    def use(self):
        self.chosen = self.editor.unit
        self.accept()

    def done(self, r):
        self.save()
        super().done(r)


def report_glass_from_unit(unit: dict, lib: dict, standard: str, name: str) -> dict:
    """A window report glass entry from a library unit."""
    p = gz.performance(unit, lib)
    u = p.get("ucog") if standard == "nfrc100" else p.get("ug")
    return {"name": name, "makeup": unit.get("description") or gz.makeup(unit, lib) or unit["name"],
            "thickness": round(p["thickness"], 2) or None, "u_value": round(u, 3) if u else None,
            "shgc": p.get("shgc"), "vt": p.get("vt"), "supplier": unit.get("manufacturer", ""),
            "datasheet": copy.deepcopy(unit.get("datasheet")), "library_unit": unit["name"]}


# --------------------------------------------------------------------------- Insert → Glass unit
class InsertGlassDialog(QDialog):
    def __init__(self, parent=None, standard="iso10077", n_selected=0):
        super().__init__(parent)
        self.setWindowTitle("Insert glass unit")
        self.lib = gz.load_library()
        self.standard = standard
        st = QSettings("Blixo", "Blixo")
        lay = QVBoxLayout(self)
        f = QFormLayout()
        row = QHBoxLayout()
        self.unit = QComboBox()
        self.unit.addItems([u["name"] for u in self.lib["units"]])
        last = st.value("insert_glass/unit", "Double low-e 6/16 Ar/6")
        if self.unit.findText(last) >= 0:
            self.unit.setCurrentText(last)
        lib_btn = QPushButton("Library…")
        lib_btn.clicked.connect(self.open_library)
        row.addWidget(self.unit, 1)
        row.addWidget(lib_btn)
        f.addRow("Glass unit", row)
        self.info = QLabel()
        self.info.setWordWrap(True)
        f.addRow("", self.info)
        self.real = QRadioButton("Real glazing (glass, gas, spacer, seal) – NFRC 100, ψ of the glass edge")
        self.panel = QRadioButton("Insulation panel λ 0.035 of the unit thickness – EN ISO 10077-2 frame Uf")
        self._g1 = QButtonGroup(self)
        self._g1.addButton(self.real)
        self._g1.addButton(self.panel)
        (self.real if standard == "nfrc100" else self.panel).setChecked(True)
        f.addRow("Model as", self.real)
        f.addRow("", self.panel)
        self.length = QDoubleSpinBox()
        self.length.setRange(10, 2000)
        self.length.setSuffix(" mm")
        self.length.setValue(190.0)
        f.addRow("Visible length", self.length)
        self.spacer = QComboBox()
        self.spacer.addItems([sp["name"] for sp in self.lib.get("spacers", [])])
        self.spacer.currentTextChanged.connect(
            lambda n: self.sp_h.setValue(gz.find_spacer(self.lib, n).get("height", 6.5)))
        self.sp_h = QDoubleSpinBox()
        self.sp_h.setRange(2, 30)
        self.sp_h.setValue(6.5)
        self.sp_h.setSuffix(" mm")
        self.seal = QComboBox()
        self.seal.addItems(list(gz.SEALS))
        self.seal_d = QDoubleSpinBox()
        self.seal_d.setRange(0, 30)
        self.seal_d.setValue(5.0)
        self.seal_d.setSuffix(" mm")
        f.addRow("Air-space spacer", self.spacer)
        f.addRow("Spacer height", self.sp_h)
        f.addRow("Secondary seal", self.seal)
        f.addRow("Seal depth", self.seal_d)
        self.orient = QComboBox()
        self.orient.addItems(["Vertical (glass runs up/down)", "Horizontal (glass runs left/right)"])
        self.ext = QComboBox()
        self.edge = QComboBox()
        self.orient.currentIndexChanged.connect(self._orient)
        f.addRow("Orientation", self.orient)
        f.addRow("Exterior side", self.ext)
        f.addRow("Edge with the spacer", self.edge)
        self.click = QRadioButton("Click the position in the drawing (corner of exterior face and edge)")
        self.typed = QRadioButton("At the coordinates")
        self._g2 = QButtonGroup(self)
        self._g2.addButton(self.click)
        self._g2.addButton(self.typed)
        self.replace = QRadioButton(f"Replace the {n_selected} selected domain(s): the unit takes their place, "
                                    "length, exterior side and spacer end")
        self._g2.addButton(self.replace)
        self.replace.setVisible(n_selected > 0)
        self.click.setChecked(True)
        xy = QHBoxLayout()
        self.x, self.y = QDoubleSpinBox(), QDoubleSpinBox()
        for s in (self.x, self.y):
            s.setRange(-1e5, 1e5)
            s.setDecimals(3)
            xy.addWidget(s)
        f.addRow("Position", self.click)
        f.addRow(self.typed, xy)
        f.addRow("", self.replace)
        lay.addLayout(f)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText("Insert")
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self.unit.currentIndexChanged.connect(self._info)
        self.real.toggled.connect(self._info)
        self._orient(0)
        self._info()
        self._load_settings(st, n_selected)

    def _load_settings(self, st, n_selected):
        def num(key, w):
            try:
                v = st.value(key)
                if v is not None:
                    w.setValue(float(v))
            except (TypeError, ValueError):
                pass
        num("insert_glass/length", self.length)
        num("insert_glass/x", self.x)
        num("insert_glass/y", self.y)
        try:
            self.orient.setCurrentIndex(int(st.value("insert_glass/orientation", 0)))
        except (TypeError, ValueError):
            pass
        for key, w in (("insert_glass/exterior", self.ext), ("insert_glass/edge", self.edge),
                       ("insert_glass/seal", self.seal)):
            v = st.value(key)
            if v and w.findText(str(v)) >= 0:
                w.setCurrentText(str(v))
        num("insert_glass/seal_depth", self.seal_d)
        mode = st.value("insert_glass/position", "click")
        if n_selected > 0:
            self.replace.setChecked(True)
        elif mode == "typed":
            self.typed.setChecked(True)

    def _save_settings(self):
        st = QSettings("Blixo", "Blixo")
        st.setValue("insert_glass/unit", self.unit.currentText())
        st.setValue("insert_glass/length", self.length.value())
        st.setValue("insert_glass/orientation", self.orient.currentIndex())
        st.setValue("insert_glass/exterior", self.ext.currentText())
        st.setValue("insert_glass/edge", self.edge.currentText())
        st.setValue("insert_glass/seal", self.seal.currentText())
        st.setValue("insert_glass/seal_depth", self.seal_d.value())
        st.setValue("insert_glass/x", self.x.value())
        st.setValue("insert_glass/y", self.y.value())
        if not self.replace.isChecked():
            st.setValue("insert_glass/position", "typed" if self.typed.isChecked() else "click")

    def _orient(self, i):
        self.ext.clear()
        self.edge.clear()
        if i == 0:
            self.ext.addItems(["left", "right"])
            self.edge.addItems(["bottom", "top"])
        else:
            self.ext.addItems(["bottom", "top"])
            self.edge.addItems(["left", "right"])

    def current_unit(self):
        return next((u for u in self.lib["units"] if u["name"] == self.unit.currentText()), None)

    def _info(self, *_):
        u = self.current_unit()
        if u is None:
            return
        p = gz.performance(u, self.lib)
        self.spacer.setCurrentText(gz.find_spacer(self.lib, u.get("spacer"))["name"])
        for w in (self.spacer, self.sp_h, self.seal, self.seal_d):
            w.setEnabled(self.real.isChecked())
        self.info.setText(f"{gz.makeup(u, self.lib)} – {p['thickness']:g} mm, Ug {gz.fmt_u(p.get('ug'))}, "
                          f"Ucog {gz.fmt_u(p.get('ucog'))} W/m²K")

    def open_library(self):
        dlg = GlassLibraryDialog(self, choose=True, standard=self.standard)
        dlg.exec()
        self.lib = gz.load_library()
        cur = dlg.chosen["name"] if dlg.chosen else self.unit.currentText()
        self.spacer.blockSignals(True)
        cur_sp = self.spacer.currentText()
        self.spacer.clear()
        self.spacer.addItems([sp["name"] for sp in self.lib.get("spacers", [])])
        self.spacer.setCurrentText(cur_sp)
        self.spacer.blockSignals(False)
        self.unit.blockSignals(True)
        self.unit.clear()
        self.unit.addItems([u["name"] for u in self.lib["units"]])
        self.unit.setCurrentText(cur)
        self.unit.blockSignals(False)
        self._info()

    def params(self) -> dict:
        self._save_settings()
        return {"replace": self.replace.isChecked(), "unit": self.current_unit(), "lib": self.lib, "panel": self.panel.isChecked(),
                "length": self.length.value(), "spacer": self.spacer.currentText(),
                "spacer_height": self.sp_h.value(), "seal": self.seal.currentText(),
                "seal_depth": self.seal_d.value(),
                "orientation": "vertical" if self.orient.currentIndex() == 0 else "horizontal",
                "exterior": self.ext.currentText(), "edge": self.edge.currentText(),
                "click": self.click.isChecked(), "x": self.x.value(), "y": self.y.value()}


def glass_unit_regions(params: dict, standard: str):
    """(materials, [(material, points)]) of the unit with the anchor at (0, 0)."""
    mats, shapes = gz.unit_shapes(params["unit"], params["lib"], params["length"], standard,
                                  params["spacer"], params["spacer_height"], params["seal"],
                                  params["seal_depth"], params["panel"])
    if params["panel"]:  # the frame calculation looks for the material "Panel"
        d = next(iter(mats.values()))
        mats = {"Panel": d}
        shapes = [("Panel", *sh[1:]) for sh in shapes]
    return mats, gz.place_shapes(shapes, 0.0, 0.0, params["orientation"], params["exterior"], params["edge"])
