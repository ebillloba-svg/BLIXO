"""Whole-window thermal report: overall U-value of windows and doors from Blixo frame sections.

A window report (``.bwr``, plain JSON) collects, for one project, the glass types (with their
supplier data sheets), and for each window type its size and elevation, the glazing, the spacer and
the frame sections. The frame U-values come from Blixo detail files (``.blx`` or Flixo ``.flx``)
that are imported again and calculated, so the overall value always uses what Blixo calculated.

Two standards:

``iso10077`` – EN ISO 10077-1 (simplified method)::

    Uw = (Σ Ag·Ug + Σ Af·Uf + Σ lg·ψg) / (Σ Ag + Σ Af)

``nfrc100`` – NFRC 100 area weighting (frame, edge-of-glass, centre-of-glass)::

    Ut = (Σ Af·Uframe + Σ Ae·Uedge + Acog·Ucog) / Apf

with the 63.5 mm edge-of-glass band (Ae = e·lg − 4e² per pane). Uframe and Uedge come from Blixo
sections calculated with NFRC 100, or Uedge = Ucog + ψ/e from the spacer.

The spacer ψg comes from the tables of EN ISO 10077-1 (aluminium/steel spacer and thermally
improved spacer, by frame type and glazing type) or is entered by hand.

Everything here is GUI-independent; the editor is ``gui/window_report.py`` and the PDF is
``gui/window_pdf.py``.
"""
from __future__ import annotations

import copy
import datetime as _dt
import json
import math
from pathlib import Path

FORMAT = "blixo-window-report"
FILE_VERSION = 1
NFRC_EDGE = 63.5  # mm
W_TO_IP = 0.17611  # W/(m²K) -> Btu/(h·ft²·°F)

ISO10077 = "iso10077"
NFRC100 = "nfrc100"
STANDARD_LABELS = {ISO10077: "EN ISO 10077-1", NFRC100: "NFRC 100"}
DEFAULT_TITLES = {ISO10077: "ISO THERMAL ANALYSIS", NFRC100: "NFRC 100 THERMAL ANALYSIS"}

# ---------------------------------------------------------------- spacers (EN ISO 10077-1)
FRAME_TYPES = {
    "metal_tb": "Metal frame with thermal break",
    "metal": "Metal frame without thermal break",
    "wood_pvc": "Wood or PVC frame",
}
GLAZING_TYPES = {
    "lowe": "Double glazing with low-e coating, triple glazing with two low-e coatings",
    "uncoated": "Double or triple glazing without coating (air or gas)",
}
# ψg in W/(m·K): EN ISO 10077-1, linear thermal transmittance of the frame/glazing junction.
# "ordinary" = aluminium or steel spacer, "improved" = spacer with improved thermal performance
PSI_TABLE = {
    "ordinary": {"wood_pvc": {"uncoated": 0.06, "lowe": 0.08},
                 "metal_tb": {"uncoated": 0.08, "lowe": 0.11},
                 "metal": {"uncoated": 0.02, "lowe": 0.05}},
    "improved": {"wood_pvc": {"uncoated": 0.05, "lowe": 0.06},
                 "metal_tb": {"uncoated": 0.06, "lowe": 0.08},
                 "metal": {"uncoated": 0.01, "lowe": 0.04}},
}
SPACERS = {
    "aluminium": ("Aluminium spacer", "ordinary"),
    "steel": ("Steel spacer", "ordinary"),
    "warm_standard": ("Warm edge, standard (stainless steel / plastic hybrid)", "improved"),
    "warm_high": ("Warm edge, high performance (polymer, foam, TPS)", "improved"),
    "manual": ("Manual input", None),
}
SPACER_TABLE_NOTE = ("ψg from EN ISO 10077-1 (table for aluminium/steel spacers and table for spacers with "
                     "improved thermal performance, Σ(d·λ) ≤ 0.007 W/K). Manufacturer data (e.g. BF data "
                     "sheets for warm edge spacers) can be entered as a manual value.")

# ---------------------------------------------------------------- elevation
PANE_TYPES = {
    "fixed": "Fixed",
    "slide_right": "Sliding →",
    "slide_left": "Sliding ←",
    "casement_left": "Casement, hinged left",
    "casement_right": "Casement, hinged right",
    "door_left": "Door, hinged left",
    "door_right": "Door, hinged right",
    "top_hung": "Top hung / awning",
    "bottom_hung": "Bottom hung / tilt",
    "tilt_turn_left": "Tilt & turn, hinged left",
    "tilt_turn_right": "Tilt & turn, hinged right",
}
ROLES = {
    "outer": "Outer frame, all four sides",
    "head_sill": "Head and sill (top and bottom)",
    "jambs": "Both jambs (sides)",
    "head": "Head (top)",
    "sill": "Sill / threshold (bottom)",
    "jamb_left": "Left jamb",
    "jamb_right": "Right jamb",
    "vdiv": "Vertical members (mullion, interlock, meeting stile)",
    "hdiv": "Horizontal members (transom, kick plate rail)",
    "custom": "Other: enter the length",
}
_SIDES = {"outer": ("head", "sill", "left", "right"), "head_sill": ("head", "sill"), "jambs": ("left", "right"),
          "head": ("head",), "sill": ("sill",), "jamb_left": ("left",), "jamb_right": ("right",)}


# ---------------------------------------------------------------- data
def new_report(standard: str = ISO10077) -> dict:
    return {
        "format": FORMAT, "version": FILE_VERSION, "standard": standard,
        "title": DEFAULT_TITLES[standard], "project": "", "client": "", "prepared_by": "",
        "date": _dt.date.today().strftime("%d %B %Y"), "reference": "", "notes": "",
        "logos": {"left": "", "center": "", "right": ""},  # base64 PNG/JPEG
        "background": "",  # full-page letterhead / watermark image under every page
        "cover_background": "",  # optional own background for the cover
        "sheet_background": "",  # optional background of the calculation sheets (e.g. watermark only)
        "content_top": None,  # mm where page content starts below the letterhead (None: automatic)
        "glasses": [], "windows": [],
        "show_sections": True,  # add the Blixo report pages of each frame section
        "show_suggestions": True,
    }


def new_glass(name="GL-01") -> dict:
    return {"name": name, "makeup": "", "thickness": 0.0, "u_value": 1.1, "shgc": None, "vt": None,
            "supplier": "", "datasheet": None}  # datasheet: {"name", "kind": "pdf"|"image", "data": b64}


def new_section(name="Frame", role="outer") -> dict:
    return {"name": name, "role": role, "length": 0.0, "file": "", "bf": 0.0, "u_frame": None, "u_edge": None,
            "edge_sides": 1, "area": None, "calc": {}, "include_pages": True}


def new_window(name="W01") -> dict:
    return {
        "name": name, "description": "Fixed window", "system": "", "width": 1000.0, "height": 1200.0,
        "columns": [], "rows": [],  # widths / heights in mm; empty = one column / one row
        "panes": ["fixed"],  # one symbol per pane, left to right, top to bottom
        "elevation_image": "",  # base64 picture used instead of the drawn elevation
        "glass": "", "glass_u": None,  # glass type name, or an own U-value
        "spacer": {"material": "aluminium", "frame_type": "metal_tb", "glazing_type": "lowe", "psi": None},
        "edge_source": "sections",  # NFRC: Uedge from the sections or from the spacer ψ
        "glass_area": None, "perimeter": None, "pane_count": None,  # m², m, - (override the drawing)
        "sections": [new_section("Frame sides, top and bottom", "outer")],
        "suggestions": [], "notes": "",
    }


def normalise(rep: dict) -> dict:
    """Fill missing keys (older files, hand-written files) with defaults."""
    if rep.get("format") != FORMAT:
        raise ValueError("Not a Blixo window report file")
    base = new_report(rep.get("standard") or ISO10077)
    base.update(rep)
    base["logos"] = {**new_report()["logos"], **(rep.get("logos") or {})}
    base["glasses"] = [{**new_glass(), **g} for g in rep.get("glasses", [])]
    wins = []
    for w in rep.get("windows", []):
        nw = {**new_window(), **w}
        nw["spacer"] = {**new_window()["spacer"], **(w.get("spacer") or {})}
        nw["sections"] = [{**new_section(), **s} for s in w.get("sections", [])]
        wins.append(nw)
    base["windows"] = wins
    return base


def load(path) -> dict:
    rep = normalise(json.loads(Path(path).read_text(encoding="utf-8")))
    rep["_path"] = str(path)
    return rep


def save(rep: dict, path) -> None:
    out = {k: v for k, v in rep.items() if not k.startswith("_")}
    Path(path).write_text(json.dumps(out, indent=1), encoding="utf-8")
    rep["_path"] = str(path)


def glass_by_name(rep, name):
    for g in rep.get("glasses", []):
        if g.get("name") == name:
            return g
    return None


def glass_u(rep, win):
    if win.get("glass_u") not in (None, ""):
        return float(win["glass_u"])
    g = glass_by_name(rep, win.get("glass"))
    return float(g["u_value"]) if g and g.get("u_value") not in (None, "") else None


def spacer_psi(win) -> tuple:
    """(ψg in W/(m·K) or None, description of where it comes from)."""
    sp = win.get("spacer") or {}
    mat = sp.get("material", "aluminium")
    ft = sp.get("frame_type", "metal_tb")
    gt = sp.get("glazing_type", "lowe")
    if mat == "library":
        # a spacer from the glass library, kept in the report: its manufacturer ψ, else the EN ISO table
        name = sp.get("name", "spacer")
        if sp.get("lib_psi") not in (None, ""):
            return float(sp["lib_psi"]), f"{name}: manufacturer ψ (glass library)"
        table = sp.get("psi_class") or "improved"
        which = "aluminium/steel spacer" if table == "ordinary" else "spacer with improved thermal performance"
        return PSI_TABLE[table][ft][gt], (f"{name}: EN ISO 10077-1 table, {which}: {FRAME_TYPES[ft].lower()}, "
                                          f"{GLAZING_TYPES[gt].split(',')[0].lower()}")
    if mat == "manual" or mat not in SPACERS:
        v = sp.get("psi")
        return (float(v) if v not in (None, "") else None), "manual input"
    label, table = SPACERS.get(mat, SPACERS["aluminium"])
    psi = PSI_TABLE[table][ft][gt]
    which = "aluminium/steel spacer" if table == "ordinary" else "spacer with improved thermal performance"
    return psi, f"EN ISO 10077-1 table, {which}: {FRAME_TYPES[ft].lower()}, {GLAZING_TYPES[gt].split(',')[0].lower()}"


def spacer_label(win) -> str:
    sp = win.get("spacer") or {}
    if sp.get("material") == "library":
        return sp.get("name", "Spacer")
    return SPACERS.get((win.get("spacer") or {}).get("material", "aluminium"), SPACERS["manual"])[0]


# ---------------------------------------------------------------- geometry
def _sizes(total, parts):
    parts = [float(p) for p in (parts or []) if p not in (None, "") and float(p) > 0]
    return parts if parts else [float(total)]


def pane_grid(win):
    """Column widths and row heights in mm (scaled so they add up to the window size)."""
    W, H = float(win.get("width") or 0), float(win.get("height") or 0)
    cols, rows = _sizes(W, win.get("columns")), _sizes(H, win.get("rows"))
    sc, sr = (W / sum(cols)) if sum(cols) else 1.0, (H / sum(rows)) if sum(rows) else 1.0
    return [c * sc for c in cols], [r * sr for r in rows]


def side_widths(win) -> dict:
    """Projected width in mm of head, sill, left, right and of the vertical / horizontal members."""
    b = {"head": 0.0, "sill": 0.0, "left": 0.0, "right": 0.0, "vdiv": 0.0, "hdiv": 0.0}
    for s in win.get("sections", []):
        bf = float(s.get("bf") or 0.0)
        for side in _SIDES.get(s.get("role"), ()):
            b[side] = max(b[side], bf)
        if s.get("role") in ("vdiv", "hdiv"):
            b[s["role"]] = max(b[s["role"]], bf)
    return b


def section_geometry(win) -> list:
    """Per section: length (m) and projected area (m²), from the elevation or the overrides."""
    W, H = float(win.get("width") or 0) / 1000.0, float(win.get("height") or 0) / 1000.0
    cols, rows = pane_grid(win)
    nc, nr = len(cols), len(rows)
    b = {k: v / 1000.0 for k, v in side_widths(win).items()}
    jamb_len = max(H - b["head"] - b["sill"], 0.0)
    out = []
    for s in win.get("sections", []):
        bf = float(s.get("bf") or 0.0) / 1000.0
        role = s.get("role", "custom")
        if role == "outer":
            length = 2 * W + 2 * jamb_len
        elif role == "head_sill":
            length = 2 * W
        elif role in ("head", "sill"):
            length = W
        elif role == "jambs":
            length = 2 * jamb_len
        elif role in ("jamb_left", "jamb_right"):
            length = jamb_len
        elif role == "vdiv":
            length = (nc - 1) * jamb_len
        elif role == "hdiv":
            length = (nr - 1) * max(W - b["left"] - b["right"] - (nc - 1) * b["vdiv"], 0.0)
        else:
            length = float(s.get("length") or 0.0) / 1000.0
        area = length * bf
        overridden = s.get("area") not in (None, "")
        if overridden:
            area = float(s["area"])
        out.append({"length": length, "area": area, "area_overridden": overridden})
    return out


def glazing_geometry(win, frame_area) -> dict:
    """Glass area, visible glass perimeter and number of panes (drawn, or the overrides)."""
    W, H = float(win.get("width") or 0) / 1000.0, float(win.get("height") or 0) / 1000.0
    cols, rows = pane_grid(win)
    b = {k: v / 1000.0 for k, v in side_widths(win).items()}
    dlo_w = max(W - b["left"] - b["right"] - (len(cols) - 1) * b["vdiv"], 0.0)
    dlo_h = max(H - b["head"] - b["sill"] - (len(rows) - 1) * b["hdiv"], 0.0)
    ws = [dlo_w * c / sum(cols) for c in cols]
    hs = [dlo_h * r / sum(rows) for r in rows]
    perim = sum(2 * (w + h) for w in ws for h in hs)
    panes = len(ws) * len(hs)
    area = W * H - frame_area
    d = {"area": area, "perimeter": perim, "panes": panes, "area_overridden": False,
         "perimeter_overridden": False, "pane_widths": ws, "pane_heights": hs}
    if win.get("glass_area") not in (None, ""):
        d["area"], d["area_overridden"] = float(win["glass_area"]), True
    if win.get("perimeter") not in (None, ""):
        d["perimeter"], d["perimeter_overridden"] = float(win["perimeter"]), True
    if win.get("pane_count") not in (None, ""):
        d["panes"] = int(win["pane_count"])
    return d


# ---------------------------------------------------------------- calculation
def calculate(rep: dict, win: dict, changes: dict | None = None) -> dict:
    """The overall U-value of one window type. `changes` overrides inputs for "what if" estimates:
    {"ug": value, "psi": value, "uf_factor": f, "frame_factor": f, "u_edge": value}."""
    changes = changes or {}
    std = rep.get("standard", ISO10077)
    warnings = []
    W, H = float(win.get("width") or 0) / 1000.0, float(win.get("height") or 0) / 1000.0
    total = W * H
    geo = section_geometry(win)
    rows = []
    ff = float(changes.get("frame_factor", 1.0))
    for s, g in zip(win.get("sections", []), geo):
        u = s.get("u_frame")
        if u in (None, ""):
            warnings.append(f"“{s.get('name')}” has no frame U-value: import its Blixo file or enter the value.")
            u = 0.0
        u = float(u) * float(changes.get("uf_factor", 1.0))
        area = g["area"] * ff
        if area <= 0:
            warnings.append(f"“{s.get('name')}” has no frame area: enter its projected width bf or its area.")
        rows.append({"name": s.get("name", ""), "role": s.get("role"), "bf": float(s.get("bf") or 0.0) * ff,
                     "length": g["length"], "area": area, "u": u, "flow": area * u,
                     "u_edge": s.get("u_edge"), "edge_sides": int(s.get("edge_sides") or 1),
                     "area_overridden": g["area_overridden"]})
    af = sum(r["area"] for r in rows)
    qf = sum(r["flow"] for r in rows)
    uf_mean = qf / af if af > 0 else float("nan")
    glz = glazing_geometry(win, sum(g["area"] for g in geo))
    ag = glz["area"] + (sum(g["area"] for g in geo) - af)  # a slimmer frame gives its area to the glass
    if ag <= 0:
        warnings.append("The glass area is zero or negative: check the window size and the frame areas.")
    ug = changes.get("ug", glass_u(rep, win))
    if ug is None:
        warnings.append("Choose the glass type (or enter the glass U-value).")
        ug = 0.0
    ug = float(ug)
    psi, psi_src = spacer_psi(win)
    if "psi" in changes:
        psi, psi_src = float(changes["psi"]), "estimate"
    if psi is None:
        warnings.append("Enter the spacer ψ value.")
        psi = 0.0
    lg = glz["perimeter"]
    res = {"standard": std, "width": W, "height": H, "total_area": total, "rows": rows, "frame_area": af,
           "frame_flow": qf, "uf_mean": uf_mean, "glass_area": ag, "u_glass": ug, "glass_flow": ag * ug,
           "perimeter": lg, "panes": glz["panes"], "psi": psi, "psi_source": psi_src, "warnings": warnings,
           "glazing": glz, "frame_fraction": af / total if total > 0 else float("nan")}
    if std == NFRC100:
        e = NFRC_EDGE / 1000.0
        ae = max(e * lg - 4 * e * e * glz["panes"], 0.0)
        acog = max(ag - ae, 0.0)
        ue, ue_src = None, ""
        if "u_edge" in changes:
            ue, ue_src = float(changes["u_edge"]), "estimate"
        elif win.get("edge_source", "sections") == "sections":
            num = den = 0.0
            for r in rows:
                if r["u_edge"] not in (None, "") and not (isinstance(r["u_edge"], float) and math.isnan(r["u_edge"])):
                    wgt = r["length"] * r["edge_sides"]
                    num += float(r["u_edge"]) * wgt
                    den += wgt
            if den > 0:
                ue, ue_src = num / den, "Blixo sections (NFRC 100 edge-of-glass U-factor), length weighted"
            else:
                warnings.append("No section has an edge-of-glass U-factor: Uedge is taken from the spacer ψ.")
        if ue is None:
            ue, ue_src = ug + psi / e, f"from the spacer: Uedge = Ucog + ψ/63.5 mm (ψ = {psi:.3f} W/(m·K))"
        q_edge, q_cog = ae * ue, acog * ug
        q_tot = qf + q_edge + q_cog
        u_tot = q_tot / total if total > 0 else float("nan")
        res.update({"edge_area": ae, "cog_area": acog, "u_edge": ue, "u_edge_source": ue_src, "edge_flow": q_edge,
                    "cog_flow": q_cog, "total_flow": q_tot, "u_window": u_tot, "u_window_ip": u_tot * W_TO_IP,
                    "area_check": total - af - ag})
    else:
        q_edge = lg * psi
        q_tot = qf + ag * ug + q_edge
        a_tot = ag + af
        u_tot = q_tot / a_tot if a_tot > 0 else float("nan")
        res.update({"edge_flow": q_edge, "total_flow": q_tot, "u_window": u_tot, "u_window_ip": u_tot * W_TO_IP,
                    "area_check": total - a_tot})
    if total > 0 and abs(res["area_check"]) > 0.005 * total:
        warnings.append(f"Frame and glass areas add up to {total - res['area_check']:.3f} m², the window is "
                        f"{total:.3f} m². Check the area entries.")
    return res


# ---------------------------------------------------------------- improvement suggestions
def suggestions(rep: dict, win: dict, result: dict | None = None) -> list:
    """Proposals to improve the window U-value, each with an estimate from the same calculation.
    Returns [{"key", "title", "text", "include", "estimate"}]; the text can be edited afterwards."""
    r = result or calculate(rep, win)
    nfrc = rep.get("standard") == NFRC100
    sym = "Ut" if nfrc else "Uw"
    gsym = "Ucog" if nfrc else "Ug"
    base = r["u_window"]
    out = []

    def est(changes):
        return calculate(rep, win, changes)["u_window"]

    def line(new):
        if not (base > 0 and new == new):
            return ""
        return (f" Estimated effect: {sym} from {base:.2f} to {new:.2f} W/(m²·K) "
                f"({(new - base) / base * 100:+.0f} %).")

    ug = r["u_glass"]
    if ug > 0.75:
        target = 1.0 if ug > 1.25 else 0.7
        kind = ("double glazing with a soft low-e coating and argon filling" if target >= 1.0
                else "triple glazing with two low-e coatings and argon filling")
        new = est({"ug": target})
        out.append({"key": "glass", "title": "Use better performance glass", "include": True, "estimate": new,
                    "text": f"Use higher performance glazing, for example {kind} ({gsym} ≈ {target:.1f} W/(m²·K) "
                            f"instead of {ug:.2f}). A low-e coating facing the cavity, argon or krypton filling and "
                            f"a wider cavity (14–16 mm) each reduce the glass U-value." + line(new)})
    sp = (win.get("spacer") or {})
    ft, gt = sp.get("frame_type", "metal_tb"), sp.get("glazing_type", "lowe")
    warm = PSI_TABLE["improved"][ft][gt]
    if r["psi"] > warm + 1e-9:
        new = est({"psi": warm, **({"u_edge": ug + warm / (NFRC_EDGE / 1000.0)} if nfrc else {})})
        out.append({"key": "spacer", "title": "Use a warm edge spacer", "include": True, "estimate": new,
                    "text": f"Replace the {spacer_label(win).lower()} by a warm edge spacer (stainless steel/plastic "
                            f"or polymer spacer). EN ISO 10077-1 gives ψg = {warm:.2f} instead of {r['psi']:.2f} "
                            f"W/(m·K) for this frame and glazing; high-performance warm edge spacers reach lower "
                            f"values (manufacturer data)." + line(new)})
    if r["frame_fraction"] == r["frame_fraction"] and r["frame_fraction"] > 0.20:
        new = est({"frame_factor": 0.85})
        out.append({"key": "frame_area", "title": "Reduce the frame and increase the glass area", "include": True,
                    "estimate": new,
                    "text": f"The frame takes {r['frame_fraction'] * 100:.0f} % of the window area. Slimmer profiles "
                            f"(smaller face widths), fewer intermediate members or larger panes move area from the "
                            f"frame (U ≈ {r['uf_mean']:.2f}) to the glass ({gsym} = {ug:.2f}). Example with 15 % less "
                            f"frame area:" + line(new).replace(" Estimated effect:", "")})
    if r["uf_mean"] == r["uf_mean"] and r["uf_mean"] > max(1.6, ug * 1.2):
        new = est({"uf_factor": 0.75})
        out.append({"key": "thermal_break", "title": "Improve the thermal break (polyamide)", "include": True,
                    "estimate": new,
                    "text": f"Improve the frame (mean U = {r['uf_mean']:.2f} W/(m²·K)): longer polyamide insulating "
                            f"bars (for example 24 → 34 mm), more efficient polyamide (low-λ or foamed PA 6.6, "
                            f"bars with low-e foil), foam or insulating inserts in the frame and glazing rebate "
                            f"cavities, a deeper glazing rebate and a centre gasket. Example with a 25 % lower frame "
                            f"U-value:" + line(new).replace(" Estimated effect:", "")})
    return out


def merge_suggestions(old: list, new: list) -> list:
    """Regenerate the automatic proposals but keep what the user edited, switched off or added."""
    by_key = {s.get("key"): s for s in old}
    out = []
    for s in new:
        prev = by_key.get(s["key"])
        if prev is not None and prev.get("edited"):
            out.append(prev)
            continue
        if prev is not None:
            s["include"] = prev.get("include", True)
        out.append(s)
    new_keys = {s["key"] for s in new}
    out += [s for s in old if s.get("key") not in new_keys and (s.get("edited") or str(s.get("key", "")).startswith("custom"))]
    return out


# ---------------------------------------------------------------- frame sections from Blixo files
def resolve_file(rep, path_str: str) -> Path:
    p = Path(path_str)
    if not p.is_absolute() and rep.get("_path"):
        p = Path(rep["_path"]).parent / p
    return p


def load_section_project(path):
    from .model import Project
    path = Path(path)
    if path.suffix.lower() == ".flx":
        from .flx_import import read_flx
        return read_flx(path)
    return Project.load(path)


def calculate_section(project, standard: str, progress=None) -> tuple:
    """Solve a section and return (values dict, calculated project, results)."""
    from .analysis import analyse
    from .frame import NFRC_KINDS, frame_u_value
    from .model import Project
    calc = Project.from_dict(project.to_dict())
    calc.import_lines = []
    probs = calc.validate()
    if probs:
        raise ValueError("; ".join(probs[:5]))
    res = analyse(calc, progress=progress)
    vals = {"standard": calc.standard, "phi": res.heat_in, "delta_t": res.delta_t, "error": ""}
    if standard == NFRC100:
        if calc.standard != NFRC100:
            vals["error"] = ("This section is calculated with EN ISO 10077-2 (panel in place of the glass). For "
                             "NFRC 100, switch the section to NFRC 100 in Blixo (Tools → Calculation standard), model "
                             "the glazing, assign the NFRC 100 conditions, save it and import it again.")
            return vals, calc, res
        fr = frame_u_value(calc, res, {**calc.frame, "type": "nfrc_frame"})
        ed = frame_u_value(calc, res, {**calc.frame, "type": "nfrc_edge"})
        from .nfrc import nfrc_u_factors
        n = nfrc_u_factors(calc, res)
        vals.update({"u_frame": fr.u_frame if fr else None, "bf": fr.b_frame if fr else 0.0,
                     "u_edge": (ed.u_frame if ed and ed.ok else None), "edge_sides": n.sides if n else 1,
                     "error": (fr.error if fr else "No frame result.")})
    else:
        spec = dict(calc.frame)
        if spec.get("type") in NFRC_KINDS or not spec.get("type"):
            spec["type"] = "uf"
        fr = frame_u_value(calc, res, spec)
        if fr is None:
            vals["error"] = "Blixo could not find the frame and the panel: set the frame materials in the file."
            return vals, calc, res
        vals.update({"u_frame": fr.u_frame, "bf": fr.b_frame, "up": fr.u_panel, "bp": fr.b_panel,
                     "type": fr.kind, "error": fr.error,
                     "nfrc_note": "NFRC 100 section" if calc.standard == NFRC100 else ""})
        if calc.standard == NFRC100:
            vals["error"] = ("This section is calculated with NFRC 100. For EN ISO 10077-1 use a section calculated "
                             "with EN ISO 10077-2 (insulation panel, Rsi/Rse).")
    return vals, calc, res


def apply_section_values(section: dict, vals: dict) -> None:
    def ok(v):
        return v is not None and not (isinstance(v, float) and math.isnan(v))
    if ok(vals.get("u_frame")):
        section["u_frame"] = round(float(vals["u_frame"]), 4)
    if ok(vals.get("bf")) and vals.get("bf"):
        section["bf"] = round(float(vals["bf"]), 2)
    section["u_edge"] = round(float(vals["u_edge"]), 4) if ok(vals.get("u_edge")) else None
    section["edge_sides"] = int(vals.get("edge_sides") or (2 if section.get("role") == "vdiv" else 1))
    section["calc"] = {k: (round(v, 6) if isinstance(v, float) and ok(v) else v) for k, v in vals.items()
                       if not isinstance(v, float) or ok(v)}


def import_sections(rep: dict, win: dict, progress=None) -> list:
    """Calculate every section of a window that has a file; returns [(section, message)]."""
    msgs = []
    for s in win.get("sections", []):
        if not s.get("file"):
            continue
        try:
            proj = load_section_project(resolve_file(rep, s["file"]))
            vals, _calc, _res = calculate_section(proj, rep.get("standard", ISO10077), progress)
            apply_section_values(s, vals)
            msgs.append((s, vals.get("error", "")))
        except Exception as e:  # noqa: BLE001 - reported to the user
            msgs.append((s, f"Could not calculate {s['file']}: {e}"))
    return msgs


def duplicate(obj):
    return copy.deepcopy(obj)


def fmt(v, nd=3):
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return "–"
    return f"{v:.{nd}f}"
