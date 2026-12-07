"""Report pages that follow the calculation standard (no Qt).

A template's U-value page is written for one standard: "Frame U-value Uf (EN ISO 10077-2)" with the
Uf formula. When the project switches to NFRC 100 the page becomes the NFRC page (Uframe, Uedge and
the centre of glass Ucog from the model), and back again.
"""
from __future__ import annotations

import copy
import re

from .frame import NFRC_KINDS

NFRC_TITLE = "NFRC 100 U-factors: frame, edge and centre of glass"
ISO_TITLE = "Frame U-value Uf (EN ISO 10077-2)"
_ISO_TITLE_RX = re.compile(r"U[- ]?value\s+Uf\b|\bUf\b.*10077|Frame U-value", re.I)
_NFRC_TITLE_RX = re.compile(r"^NFRC 100 U-factors", re.I)


def is_uvalue_item(d: dict) -> bool:
    return d.get("type") == "frame_formula" or (d.get("type") == "value" and d.get("kind") in ("u_frame", "u_panel"))


def freeze_uvalue_items(project):
    """Give every U-value object that still follows the project's U-value settings its own copy of
    them, so choosing another U-value elsewhere does not change it."""
    for page in project.reports:
        for d in page.get("items", []):
            if is_uvalue_item(d) and not d.get("calc"):
                d["calc"] = copy.deepcopy(project.frame or {})


def adapt_reports(project, standard: str):
    """Turn the U-value pages into the pages of `standard` ("nfrc100" or "iso10077")."""
    nfrc = standard == "nfrc100"
    freeze_uvalue_items(project)
    fr = dict(project.frame or {})
    if nfrc and fr.get("type") not in NFRC_KINDS:
        fr["type"] = "nfrc_frame"
    elif not nfrc and fr.get("type") in NFRC_KINDS:
        fr["type"] = "uf"
    project.frame = fr
    for page in project.reports:
        items = page.setdefault("items", [])
        if not nfrc:
            items[:] = [d for d in items if d.get("auto") != "nfrc"]
        has_u = False
        for d in items:
            if d.get("type") == "text":
                txt = d.get("text", "")
                if nfrc and _ISO_TITLE_RX.search(txt):
                    d["text"] = NFRC_TITLE
                elif not nfrc and _NFRC_TITLE_RX.search(txt):
                    d["text"] = ISO_TITLE
            if not is_uvalue_item(d):
                continue
            has_u = True
            calc = d.setdefault("calc", copy.deepcopy(fr))
            t = calc.get("type") or "uf"
            if nfrc and t not in NFRC_KINDS:
                calc["type"] = "nfrc_frame"
                if d.get("kind") == "u_panel":
                    d["kind"] = "u_frame"
            elif not nfrc and t in NFRC_KINDS:
                calc["type"] = "uf"
        if not (nfrc and has_u):
            continue
        formulas = [d for d in items if d.get("type") == "frame_formula"]
        kinds = {(d.get("calc") or {}).get("type") for d in formulas}
        if not formulas or {"nfrc_edge", "nfrc_cog"} <= kinds:
            continue
        last = max(formulas, key=lambda d: float(d.get("y", 0)))
        last["h"] = min(float(last.get("h", 10)), 10.0)
        y = float(last["y"]) + float(last["h"]) + 1.0
        for kind in ("nfrc_edge", "nfrc_cog"):
            if kind in kinds:
                continue
            items.append({"type": "frame_formula", "x": last.get("x", 20.0), "y": round(y, 2),
                          "w": last.get("w", 170.0), "h": 10.0, "calc": {**fr, "type": kind}, "auto": "nfrc"})
            y += 11.0
