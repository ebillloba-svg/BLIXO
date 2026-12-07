"""Glass library: glass panes, gas fills and glass units (IGUs).

* Centre-of-glass U-value after EN 673 (Ug, fixed ΔT 15 K and Tm 10 °C, rounded to 0.1 in the
  standard) and an estimate under NFRC 100 conditions (Ucog, iterated with ISO 15099 gas and film
  correlations).
* A user library (JSON) seeded with generic panes in the usual thicknesses and common make-ups; every
  value is editable.
* Reading glass data sheets (text of a supplier PDF): U-values, SHGC / g, light transmittance, make-up.
* The shapes of a glass unit for the model (panes, gas gaps as equivalent solids, spacer, seal).

No Qt in this module.
"""
from __future__ import annotations

import copy
import json
import math
import os
import re
import sys
from pathlib import Path

SIGMA = 5.67e-8
G = 9.81
EPS_UNCOATED = 0.837  # corrected emissivity of uncoated soda lime glass (EN 673)
GLASS_LAMBDA = 1.0

# --------------------------------------------------------------------------- gases
# EN 673 Table B.1, at 10 °C: density, dynamic viscosity, conductivity, specific heat
GAS_EN673 = {
    "air": (1.232, 1.761e-5, 2.496e-2, 1008.0),
    "argon": (1.699, 2.164e-5, 1.684e-2, 519.0),
    "krypton": (3.56, 2.400e-5, 0.900e-2, 245.0),
}
# ISO 15099 Table B.1: (λ a, b), (μ a, b), (cp a, b), molar mass
GAS_ISO15099 = {
    "air": ((2.873e-3, 7.760e-5), (3.723e-6, 4.940e-8), (1002.737, 1.2324e-2), 28.97),
    "argon": ((2.285e-3, 5.149e-5), (3.379e-6, 6.451e-8), (521.9285, 0.0), 39.948),
    "krypton": ((9.443e-4, 2.826e-5), (2.213e-6, 7.777e-8), (248.0907, 0.0), 83.80),
}
GASES = {
    "Air": {"air": 1.0},
    "Argon 90%": {"argon": 0.9, "air": 0.1},
    "Argon 100%": {"argon": 1.0},
    "Krypton 90%": {"krypton": 0.9, "air": 0.1},
}
GAP_SIZES = (6, 8, 9, 10, 12, 14, 15, 16, 18, 20, 24)
INTERLAYERS = {"PVB": 0.20, "SentryGlas (ionoplast)": 0.25, "EVA": 0.23}

PANE_TYPES = {
    "clear": "Clear float",
    "extra_clear": "Extra clear (low iron)",
    "tinted": "Tinted (body tinted)",
    "lowe_hard": "Low-e hard coat",
    "lowe": "Low-e soft coat",
    "solar": "Solar control low-e (double silver)",
    "triple_silver": "Solar control (triple silver)",
    "reflective": "Reflective",
    "laminated": "Laminated",
}


def gas_mix(name_or_mix) -> dict:
    if isinstance(name_or_mix, dict):
        return name_or_mix
    return GASES.get(name_or_mix, GASES["Air"])


def _gas_en673(mix: dict):
    props = [0.0, 0.0, 0.0, 0.0]
    for g, f in mix.items():
        for i, v in enumerate(GAS_EN673[g]):
            props[i] += f * v
    return props


def _gas_iso15099(mix: dict, t_k: float):
    lam = mu = cp = m = 0.0
    for g, f in mix.items():
        (la, lb), (ma, mb), (ca, cb), mm = GAS_ISO15099[g]
        lam += f * (la + lb * t_k)
        mu += f * (ma + mb * t_k)
        cp += f * (ca + cb * t_k)
        m += f * mm
    rho = 101325.0 * m / (8314.462 * t_k)
    return rho, mu, lam, cp


def h_radiation_gap(e1: float, e2: float, tm_k: float) -> float:
    """Radiative conductance between two parallel glass surfaces (EN 673 / ISO 15099)."""
    return 4.0 * SIGMA / (1.0 / max(e1, 1e-3) + 1.0 / max(e2, 1e-3) - 1.0) * tm_k ** 3


def h_gas_en673(gap_mm: float, mix: dict, delta_t: float = 15.0, tm_k: float = 283.0) -> float:
    """Gas conductance of a vertical gap, EN 673: Nu = 0.035 (Gr Pr)^0.38, at least 1."""
    s = gap_mm / 1000.0
    rho, mu, lam, c = _gas_en673(mix)
    gr = G * s ** 3 * abs(delta_t) * rho ** 2 / (tm_k * mu ** 2)
    pr = mu * c / lam
    nu = max(1.0, 0.035 * (gr * pr) ** 0.38)
    return nu * lam / s


def h_gas_iso15099(gap_mm: float, mix: dict, delta_t: float, tm_k: float, height_m: float = 1.0) -> float:
    from .cavity import nusselt_vertical_cavity
    s = gap_mm / 1000.0
    rho, mu, lam, cp = _gas_iso15099(mix, tm_k)
    ra = rho ** 2 * s ** 3 * G * cp * abs(delta_t) / (tm_k * mu * lam)
    return nusselt_vertical_cavity(ra, height_m / s) * lam / s


# --------------------------------------------------------------------------- panes and units
def new_glass(name="Clear float 6 mm", kind="clear", thickness=6.0, e1=EPS_UNCOATED, e2=EPS_UNCOATED,
              vt=0.88, tsol=0.77, interlayer=0.0, interlayer_type="PVB", manufacturer="Generic", notes=""):
    """A glass pane. e1 is the emissivity of face 1 (outside), e2 of face 2; laminated panes have an
    interlayer thickness (mm) included in the thickness."""
    return {"name": name, "type": kind, "thickness": float(thickness), "lambda": GLASS_LAMBDA,
            "e1": float(e1), "e2": float(e2), "vt": vt, "tsol": tsol, "interlayer": float(interlayer),
            "interlayer_type": interlayer_type, "manufacturer": manufacturer, "notes": notes}


SPACER_TYPES = {
    "aluminium": "Aluminium",
    "steel": "Galvanised steel",
    "stainless": "Stainless steel",
    "warm_hybrid": "Warm edge, stainless steel / polymer",
    "warm_polymer": "Warm edge, polymer",
    "foam": "Silicone / EPDM foam",
    "tps": "Thermoplastic (TPS)",
    "other": "Other",
}
SPACER_MODELS = {"walls": "Hollow profile: walls + desiccant", "box": "Two-box model: one equivalent λ"}
DEFAULT_SPACER = "Warm edge, polymer with metal foil"


def new_spacer(name="New spacer", kind="warm_polymer", model="box", wall_lambda=0.16, wall_thickness=1.0,
               core_lambda=0.10, box_lambda=0.30, height=6.5, widths=None, psi_class="improved", psi=None,
               manufacturer="Generic", notes=""):
    """An air-space spacer bar. model "walls": a hollow profile of walls (λ, thickness) filled with
    desiccant; "box": one rectangle with the equivalent conductivity λeq of the two-box model (BF data
    sheets). psi_class picks the EN ISO 10077-1 ψg table ("ordinary" aluminium/steel, "improved" warm
    edge); psi is the manufacturer's ψ and wins when given."""
    return {"name": name, "type": kind, "model": model, "wall_lambda": wall_lambda, "wall_thickness": wall_thickness,
            "core_lambda": core_lambda, "box_lambda": box_lambda, "height": height,
            "widths": list(widths or GAP_SIZES), "psi_class": psi_class, "psi": psi,
            "manufacturer": manufacturer, "notes": notes}


def spacer_dlambda(sp: dict) -> float:
    """Σ(d·λ) of the walls in the heat flow direction (EN ISO 10077-1: ≤ 0.007 W/K is "improved")."""
    if sp.get("model") == "walls":
        return 2 * sp.get("wall_thickness", 0.0) / 1000.0 * sp.get("wall_lambda", 0.0)
    return 0.0


def register_gases(lib: dict):
    """Make the library's gas fills known by name to the calculation."""
    for g in lib.get("gases", []):
        ar, kr = float(g.get("argon", 0)) / 100.0, float(g.get("krypton", 0)) / 100.0
        mix = {k: v for k, v in (("argon", ar), ("krypton", kr), ("air", max(0.0, 1 - ar - kr))) if v > 0}
        GASES[g["name"]] = mix or {"air": 1.0}


def gap_sizes(lib: dict | None = None):
    return list((lib or {}).get("gaps") or GAP_SIZES)


def new_unit(name="New glass unit", layers=None, **kw):
    """A glass unit: layers alternate glass ({"glass": name, "flip": bool}) and gaps ({"gap": mm,
    "gas": name}). ug / ucog / shgc / vt left None are calculated or estimated."""
    u = {"name": name, "description": "", "layers": layers or [{"glass": "Clear float 6 mm", "flip": False}],
         "spacer": DEFAULT_SPACER, "ug": None, "ucog": None, "shgc": None, "vt": None,
         "manufacturer": "", "source": "user", "notes": "", "datasheet": None}
    u.update(kw)
    return u


def pane_resistance(g: dict) -> float:
    """Thermal resistance of a pane (m²K/W), interlayer included."""
    t_glass = (g["thickness"] - g.get("interlayer", 0.0)) / 1000.0
    r = t_glass / g.get("lambda", GLASS_LAMBDA)
    if g.get("interlayer"):
        r += g["interlayer"] / 1000.0 / INTERLAYERS.get(g.get("interlayer_type", "PVB"), 0.2)
    return r


def _faces(g: dict, flip: bool):
    return (g["e2"], g["e1"]) if flip else (g["e1"], g["e2"])


class UnitError(ValueError):
    pass


def resolve(unit: dict, lib: dict):
    """The unit's panes (with the orientation applied) and gaps: ([pane dict + "faces"], [gap dict])."""
    glasses = {g["name"]: g for g in lib.get("glasses", [])}
    panes, gaps = [], []
    for i, lay in enumerate(unit.get("layers", [])):
        if "glass" in lay:
            g = lay["glass"] if isinstance(lay["glass"], dict) else glasses.get(lay["glass"])
            if g is None:
                raise UnitError(f"Glass '{lay['glass']}' is not in the library.")
            panes.append({**g, "faces": _faces(g, lay.get("flip", False))})
        else:
            gaps.append({"gap": float(lay.get("gap", 12)), "gas": lay.get("gas", "Air")})
    if not panes or len(gaps) != len(panes) - 1:
        raise UnitError("A glass unit needs glass – gap – glass … starting and ending with glass.")
    return panes, gaps


def thickness(unit: dict, lib: dict) -> float:
    try:
        panes, gaps = resolve(unit, lib)
    except UnitError:
        return 0.0
    return sum(p["thickness"] for p in panes) + sum(g["gap"] for g in gaps)


def ug_en673(unit: dict, lib: dict, rounded=False) -> float:
    """Centre-of-glass U-value after EN 673 (vertical, he 25, hi 3.6 + 4.4 ε/0.837, ΔT 15 K)."""
    panes, gaps = resolve(unit, lib)
    r_glass = sum(pane_resistance(p) for p in panes)
    he = 25.0
    hi = 3.6 + 4.4 * panes[-1]["faces"][1] / EPS_UNCOATED
    tm = 283.0
    hr = [h_radiation_gap(panes[k]["faces"][1], panes[k + 1]["faces"][0], tm) for k in range(len(gaps))]
    dts = [15.0 / max(len(gaps), 1)] * len(gaps)
    hs = []
    for _ in range(30):  # ΔT 15 K over all gaps, shared by their resistances (multiple glazing)
        hs = [hr[k] + h_gas_en673(gaps[k]["gap"], gas_mix(gaps[k]["gas"]), dts[k], tm) for k in range(len(gaps))]
        rs = [1.0 / h for h in hs]
        tot = sum(rs) or 1.0
        new = [15.0 * r / tot for r in rs]
        if all(abs(a - b) < 1e-4 for a, b in zip(new, dts)):
            break
        dts = new
    u = 1.0 / (1.0 / he + 1.0 / hi + sum(1.0 / h for h in hs) + r_glass)
    return round(u, 1) if rounded else u


def ucog_nfrc(unit: dict, lib: dict, height_m: float = 1.0) -> float:
    """Centre-of-glass U-factor under NFRC 100 winter conditions (21 °C / −18 °C, 26 W/m²K outside),
    iterated with ISO 15099 gas properties, gap Nusselt numbers, indoor natural convection and
    linearised radiation. An estimate: ratings come from WINDOW / the data sheet."""
    return ucog_nfrc_detail(unit, lib, height_m)["u"]


def ucog_nfrc_detail(unit: dict, lib: dict, height_m: float = 1.0) -> dict:
    """ucog_nfrc with its parts: {"u", "r_out", "r_in", "r_panes", "r_gaps": [per gap]} in m²K/W."""
    from .cavity import natural_convection_h
    from .standards import NFRC_H_EXTERIOR, NFRC_T_EXTERIOR, NFRC_T_INTERIOR
    panes, gaps = resolve(unit, lib)
    ti, to = NFRC_T_INTERIOR, NFRC_T_EXTERIOR
    u = 2.0
    r_gaps, r_out, r_in = [], 0.0, 0.0
    for _ in range(60):
        r_gaps = []
        q = u * (ti - to)
        # walk from outside: exterior film, then layers
        e_out, e_in = panes[0]["faces"][0], panes[-1]["faces"][1]
        t_s1 = to + q / (NFRC_H_EXTERIOR + 4 * e_out * SIGMA * (to + 273.15 + 5) ** 3)
        r = 1.0 / (NFRC_H_EXTERIOR + e_out * SIGMA * ((t_s1 + 273.15) ** 2 + (to + 273.15) ** 2)
                   * (t_s1 + to + 546.3))
        t = to + q * r
        r_out = r
        for k, p in enumerate(panes):
            r += pane_resistance(p)
            t = to + q * r
            if k < len(gaps):
                # gap: guess ΔT from the current heat flow
                h = 1.0
                for _ in range(10):
                    dt = q / h
                    tm = t + dt / 2 + 273.15
                    h = (h_radiation_gap(p["faces"][1], panes[k + 1]["faces"][0], tm)
                         + h_gas_iso15099(gaps[k]["gap"], gas_mix(gaps[k]["gas"]), dt, tm, height_m))
                r += 1.0 / h
                r_gaps.append(1.0 / h)
                t = to + q * r
        t_si = t
        hc = float(natural_convection_h(t_si, ti, height_m))
        hr = e_in * SIGMA * ((t_si + 273.15) ** 2 + (ti + 273.15) ** 2) * (t_si + ti + 546.3)
        r_in = 1.0 / (hc + hr)
        r += r_in
        new = 1.0 / r
        if abs(new - u) < 1e-6:
            break
        u = 0.5 * (u + new)
    return {"u": u, "r_out": r_out, "r_in": r_in, "r_panes": sum(pane_resistance(p) for p in panes),
            "r_gaps": r_gaps}


def nfrc_gap_lambdas(unit: dict, lib: dict) -> list | None:
    """Equivalent conductivities of the gas gaps for an NFRC model, chosen (as THERM does with a
    WINDOW glazing system) so that the centre of glass gives the unit's NFRC U-factor: the data sheet
    value when there is one, else the estimate. Each gap keeps its share of the gas resistance."""
    panes, gaps = resolve(unit, lib)
    if not gaps:
        return None
    d = ucog_nfrc_detail(unit, lib)
    target = unit.get("ucog")
    try:
        target = float(target) if target not in (None, "") else d["u"]
    except (TypeError, ValueError):
        target = d["u"]
    r_gas = 1.0 / target - d["r_out"] - d["r_in"] - d["r_panes"]
    total = sum(d["r_gaps"])
    if target <= 0 or r_gas <= 0 or total <= 0:
        return None
    f = r_gas / total
    return [g["gap"] / 1000.0 / (rg * f) for g, rg in zip(gaps, d["r_gaps"])]


_SHGC_TYPICAL = {"clear": 0.76, "extra_clear": 0.80, "laminated": 0.72, "lowe_hard": 0.70, "lowe": 0.62,
                 "tinted": 0.50, "solar": 0.40, "reflective": 0.32, "triple_silver": 0.28}
_SELECTIVITY = ["triple_silver", "reflective", "solar", "tinted", "lowe", "lowe_hard", "laminated", "clear",
                "extra_clear"]


def estimates(unit: dict, lib: dict) -> dict:
    """Typical SHGC and VT of a unit from its panes (for the library defaults; replace them with
    the supplier's data)."""
    panes, gaps = resolve(unit, lib)
    vt = 1.0
    for p in panes:
        vt *= p.get("vt") or 0.88
    kinds = [p.get("type", "clear") for p in panes]
    best = next((k for k in _SELECTIVITY if k in kinds), "clear")
    shgc = _SHGC_TYPICAL.get(best, 0.7)
    if len(panes) == 1:
        shgc = min(0.87, shgc + 0.10)
    elif len(panes) >= 3:
        shgc *= 0.85
    glass = sum(p["thickness"] for p in panes)
    shgc -= 0.005 * max(0.0, glass - 12.0)
    return {"shgc": round(max(shgc, 0.1), 2), "vt": round(vt, 2)}


def performance(unit: dict, lib: dict) -> dict:
    """Values used for the unit: entered values win over calculated ones. Returns ug, ucog, shgc,
    vt, thickness, and which ones were calculated."""
    out = {"thickness": thickness(unit, lib), "calc": {}}
    try:
        ug = ug_en673(unit, lib)
        uc = ucog_nfrc(unit, lib)
        est = estimates(unit, lib)
    except UnitError as e:
        return {**out, "error": str(e), "ug": unit.get("ug"), "ucog": unit.get("ucog"),
                "shgc": unit.get("shgc"), "vt": unit.get("vt")}
    out["calc"] = {"ug": ug, "ucog": uc, **est}
    for k in ("ug", "ucog", "shgc", "vt"):
        out[k] = unit.get(k) if unit.get(k) not in (None, "") else out["calc"][k]
    return out


def makeup(unit: dict, lib: dict | None = None) -> str:
    """Short make-up text, e.g. "6 / 16 Ar / 6 low-e"."""
    glasses = {g["name"]: g for g in (lib or {}).get("glasses", [])}
    parts = []
    for lay in unit.get("layers", []):
        if "glass" in lay:
            g = lay["glass"] if isinstance(lay["glass"], dict) else glasses.get(lay["glass"], {"name": lay["glass"]})
            t = g.get("thickness")
            tag = {"lowe": " low-e", "lowe_hard": " low-e", "solar": " solar", "triple_silver": " solar",
                   "tinted": " tinted", "reflective": " refl."}.get(g.get("type"), "")
            parts.append((f"{t:g}" if t else g.get("name", "?")) + tag)
        else:
            gas = {"Air": "", "Argon 90%": " Ar", "Argon 100%": " Ar", "Krypton 90%": " Kr"}.get(lay.get("gas"), "")
            parts.append(f"{float(lay.get('gap', 0)):g}{gas}")
    return " / ".join(parts)


# --------------------------------------------------------------------------- default library
def _defaults():
    gl = []
    vt_clear = {3: 0.90, 4: 0.90, 5: 0.89, 6: 0.89, 8: 0.88, 10: 0.87, 12: 0.86, 15: 0.84, 19: 0.82}
    ts_clear = {3: 0.85, 4: 0.83, 5: 0.81, 6: 0.79, 8: 0.76, 10: 0.73, 12: 0.70, 15: 0.66, 19: 0.61}
    for t in (3, 4, 5, 6, 8, 10, 12, 15, 19):
        gl.append(new_glass(f"Clear float {t} mm", "clear", t, vt=vt_clear[t], tsol=ts_clear[t]))
    for t in (4, 6, 8, 10, 12):
        gl.append(new_glass(f"Extra clear {t} mm", "extra_clear", t, vt=0.91, tsol=0.89 - 0.005 * t))
    for colour, vt, ts in (("grey", 0.44, 0.45), ("bronze", 0.50, 0.48), ("green", 0.75, 0.48),
                           ("blue", 0.57, 0.50)):
        for t in (6, 8, 10):
            k = 1 - 0.04 * (t - 6)
            gl.append(new_glass(f"Tinted {colour} {t} mm", "tinted", t, vt=round(vt * k, 2), tsol=round(ts * k, 2)))
    for t in (4, 5, 6, 8, 10):
        gl.append(new_glass(f"Low-e soft coat {t} mm (ε 0.03)", "lowe", t, e2=0.03, vt=0.86, tsol=0.55))
    for t in (4, 6, 8):
        gl.append(new_glass(f"Low-e hard coat {t} mm (ε 0.15)", "lowe_hard", t, e2=0.15, vt=0.82, tsol=0.65))
    for t in (6, 8, 10, 12):
        gl.append(new_glass(f"Solar control low-e {t} mm (ε 0.03)", "solar", t, e2=0.03, vt=0.68, tsol=0.38))
    for t in (6, 8, 10):
        gl.append(new_glass(f"Solar control triple silver {t} mm (ε 0.02)", "triple_silver", t, e2=0.02,
                            vt=0.62, tsol=0.27))
    for t in (6, 8):
        gl.append(new_glass(f"Reflective {t} mm", "reflective", t, e1=0.84, e2=0.40, vt=0.30, tsol=0.25))
    # laminated: glass + interlayer + glass
    for g1, il, g2, typ in ((3, 0.38, 3, "PVB"), (4, 0.38, 4, "PVB"), (5, 0.38, 5, "PVB"), (6, 0.38, 6, "PVB"),
                            (4, 0.76, 4, "PVB"), (5, 0.76, 5, "PVB"), (6, 0.76, 6, "PVB"), (8, 0.76, 8, "PVB"),
                            (6, 1.52, 6, "PVB"), (8, 1.52, 8, "PVB"), (10, 1.52, 10, "PVB"),
                            (6, 1.52, 6, "SentryGlas (ionoplast)"), (8, 1.52, 8, "SentryGlas (ionoplast)"),
                            (10, 1.52, 10, "SentryGlas (ionoplast)")):
        t = g1 + il + g2
        short = "SG" if typ.startswith("Sentry") else "PVB"
        gl.append(new_glass(f"Laminated {t:g} mm ({g1}+{il:g} {short}+{g2})", "laminated", t,
                            vt=round(0.89 - 0.006 * (g1 + g2), 2), tsol=round(0.80 - 0.012 * (g1 + g2), 2),
                            interlayer=il, interlayer_type=typ))
    for g1, il, g2 in ((4, 0.76, 4), (6, 0.76, 6), (6, 1.52, 6), (8, 1.52, 8)):
        t = g1 + il + g2
        gl.append(new_glass(f"Laminated low-e {t:g} mm ({g1}+{il:g} PVB+{g2}, ε 0.03)", "lowe", t, e2=0.03,
                            vt=0.83, tsol=0.50, interlayer=il))

    def G(name, flip=False):
        return {"glass": name, "flip": flip}

    def S(mm, gas="Air"):
        return {"gap": mm, "gas": gas}

    units = []

    def U(name, layers, desc=""):
        units.append(new_unit(name, layers, description=desc, source="library"))

    for t in (4, 6, 8, 10, 12):
        U(f"Single clear {t} mm", [G(f"Clear float {t} mm")], "Single glazing")
    U("Single laminated 6.38", [G("Laminated 6.38 mm (3+0.38 PVB+3)")], "Single glazing")
    U("Single laminated 8.76", [G("Laminated 8.76 mm (4+0.76 PVB+4)")], "Single glazing")
    U("Single laminated 12.76", [G("Laminated 12.76 mm (6+0.76 PVB+6)")], "Single glazing")
    for t, s in ((4, 12), (4, 16), (6, 12), (6, 16), (8, 12), (8, 16)):
        U(f"Double clear {t}/{s}/{t} air", [G(f"Clear float {t} mm"), S(s), G(f"Clear float {t} mm")])
    for t, s in ((4, 16), (6, 12), (6, 16), (8, 16)):
        U(f"Double low-e {t}/{s} Ar/{t}", [G(f"Clear float {t} mm"), S(s, "Argon 90%"),
                                           G(f"Low-e soft coat {t} mm (ε 0.03)", True)],
          "Low-e on face 3, argon 90 %")
    for t, s in ((6, 12), (6, 16), (8, 16), (10, 16)):
        U(f"Double solar control {t}/{s} Ar/{t}", [G(f"Solar control low-e {t} mm (ε 0.03)"),
                                                   S(s, "Argon 90%"), G(f"Clear float {t} mm")],
          "Solar control coating on face 2, argon 90 %")
    U("Double solar control 6/12 air/6", [G("Solar control low-e 6 mm (ε 0.03)"), S(12), G("Clear float 6 mm")],
      "Solar control coating on face 2")
    U("Double triple silver 8/16 Ar/8", [G("Solar control triple silver 8 mm (ε 0.02)"), S(16, "Argon 90%"),
                                         G("Clear float 8 mm")], "Coating on face 2")
    U("Double tinted grey 6/12/6", [G("Tinted grey 6 mm"), S(12), G("Clear float 6 mm")])
    U("Double tinted grey 6/12 Ar/6 low-e", [G("Tinted grey 6 mm"), S(12, "Argon 90%"),
                                             G("Low-e soft coat 6 mm (ε 0.03)", True)])
    U("Double reflective 6/12/6", [G("Reflective 6 mm"), S(12), G("Clear float 6 mm")])
    U("Double solar 6/16 Ar/6.38 laminated", [G("Solar control low-e 6 mm (ε 0.03)"), S(16, "Argon 90%"),
                                              G("Laminated 6.38 mm (3+0.38 PVB+3)")])
    U("Double solar 8/16 Ar/12.76 laminated", [G("Solar control low-e 8 mm (ε 0.03)"), S(16, "Argon 90%"),
                                               G("Laminated 12.76 mm (6+0.76 PVB+6)")])
    U("Double laminated 13.52/16/13.52 SG", [G("Laminated 13.52 mm (6+1.52 SG+6)"), S(16),
                                             G("Laminated 13.52 mm (6+1.52 SG+6)")])
    U("Triple clear 4/12/4/12/4 air", [G("Clear float 4 mm"), S(12), G("Clear float 4 mm"), S(12),
                                       G("Clear float 4 mm")])
    U("Triple low-e 4/16 Ar/4/16 Ar/4", [G("Low-e soft coat 4 mm (ε 0.03)"), S(16, "Argon 90%"),
                                         G("Clear float 4 mm"), S(16, "Argon 90%"),
                                         G("Low-e soft coat 4 mm (ε 0.03)", True)], "Low-e on faces 2 and 5")
    U("Triple low-e 6/14 Ar/6/14 Ar/6", [G("Low-e soft coat 6 mm (ε 0.03)"), S(14, "Argon 90%"),
                                         G("Clear float 6 mm"), S(14, "Argon 90%"),
                                         G("Low-e soft coat 6 mm (ε 0.03)", True)], "Low-e on faces 2 and 5")
    U("Triple low-e 4/12 Kr/4/12 Kr/4", [G("Low-e soft coat 4 mm (ε 0.03)"), S(12, "Krypton 90%"),
                                         G("Clear float 4 mm"), S(12, "Krypton 90%"),
                                         G("Low-e soft coat 4 mm (ε 0.03)", True)], "Low-e on faces 2 and 5")
    sp = [
        new_spacer("Aluminium box spacer", "aluminium", "walls", 160.0, 0.40, psi_class="ordinary",
                   notes="Hollow aluminium profile with desiccant (EN ISO 10077-1: ordinary spacer)."),
        new_spacer("Galvanised steel box spacer", "steel", "walls", 50.0, 0.25, psi_class="ordinary"),
        new_spacer("Stainless steel box spacer", "stainless", "walls", 15.0, 0.15, psi_class="improved",
                   notes="Σ(d·λ) = 2 × 0.15 mm × 15 = 0.0045 W/K ≤ 0.007: improved spacer."),
        new_spacer("Warm edge, stainless steel / polymer hybrid", "warm_hybrid", "box", box_lambda=0.50,
                   notes="Typical two-box λeq; enter the value of the spacer's BF data sheet."),
        new_spacer(DEFAULT_SPACER, "warm_polymer", "box", box_lambda=0.30,
                   notes="Polymer profile with a thin metal diffusion foil. Typical two-box λeq."),
        new_spacer("Warm edge, high performance polymer", "warm_polymer", "box", box_lambda=0.15,
                   notes="Best polymer spacers. Typical two-box λeq; use the manufacturer value."),
        new_spacer("Silicone foam spacer", "foam", "box", box_lambda=0.17, height=7.0,
                   notes="Structural silicone foam with desiccant. Typical two-box λeq."),
        new_spacer("TPS thermoplastic spacer", "tps", "box", box_lambda=0.25, height=6.0,
                   notes="Thermoplastic spacer extruded onto the glass. Typical two-box λeq."),
    ]
    gases = [{"name": "Air", "argon": 0, "krypton": 0}, {"name": "Argon 90%", "argon": 90, "krypton": 0},
             {"name": "Argon 100%", "argon": 100, "krypton": 0}, {"name": "Krypton 90%", "argon": 0, "krypton": 90}]
    return {"format": "blixo-glass-library", "version": 1, "glasses": gl, "units": units, "spacers": sp,
            "gaps": list(GAP_SIZES), "gases": gases}


DEFAULT_LIBRARY = _defaults()


def library_path() -> Path:
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming")) / "Blixo"
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "blixo"
    return base / "glass_library.json"


def load_library(path=None) -> dict:
    """The user's glass library, created from the defaults on first use. Defaults added in a newer
    Blixo appear in an existing library unless the user deleted them."""
    p = Path(path) if path else library_path()
    lib = copy.deepcopy(DEFAULT_LIBRARY)
    if p.exists():
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return lib
        deleted = set(data.get("deleted", []))
        for key in ("gaps",):
            if data.get(key):
                lib[key] = data[key]
        for key in ("glasses", "units", "spacers", "gases"):
            own = data.get(key, [])
            names = {x["name"] for x in own}
            extra = [x for x in lib[key] if x["name"] not in names and x["name"] not in deleted]
            lib[key] = own + extra
        lib["deleted"] = sorted(deleted)
    register_gases(lib)
    return lib


def save_library(lib: dict, path=None):
    p = Path(path) if path else library_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    data = {k: lib.get(k, []) for k in ("glasses", "units", "spacers", "gaps", "gases", "deleted")}
    data.update(format="blixo-glass-library", version=1)
    p.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")


def unique_name(name: str, existing) -> str:
    existing = set(existing)
    if name not in existing:
        return name
    i = 2
    while f"{name} ({i})" in existing:
        i += 1
    return f"{name} ({i})"


# --------------------------------------------------------------------------- data sheets
_STD_REF = re.compile(r"\b(?:EN|ISO|NFRC|ASTM|ANSI|DIN)\s*\d+(?:[-–:/.]\d+)*(?:\s*&\s*\d+)*", re.I)
_NUM = re.compile(r"(?<![\w.,/])(\d+(?:[.,]\d+)?)(?![\w/]|[.,]\d)")


def _clean(s: str) -> str:
    s = _STD_REF.sub(" ", s)
    s = re.sub(r"\[[^\]]*\]|\((?:W|Btu|BTU|kg|mm|in)[^)]*\)", " ", s)  # unit brackets
    return re.sub(r"\b(?:W/m|m2K|m²K|W/\(m)\S*", " ", s)


def _numbers(s: str):
    return [float(x.replace(",", ".")) for x in _NUM.findall(_clean(s))]


_PROSE = re.compile(r"\b(?:is|are|divided|by|means|defined|ratio|refers?|sum)\b", re.I)


def _after(text: str, pattern: str, lo=None, hi=None, window=1):
    """First plausible number after a label (same line, or the next lines up to `window`). Glossary
    sentences ("… is Solar Factor divided by 0.87") are skipped."""
    lines = text.splitlines()
    rx = re.compile(pattern, re.I)
    for i, line in enumerate(lines):
        m = rx.search(line)
        if not m:
            continue
        chunks = [line[m.end():]] + lines[i + 1:i + 1 + window]
        for ch in chunks:
            c = _clean(ch)
            found = False
            for nm in _NUM.finditer(c):
                found = True
                prefix = c[:nm.start()]
                if _PROSE.search(prefix) or len(re.findall(r"[A-Za-z]{3,}", prefix)) > 6:
                    break
                v = float(nm.group(1).replace(",", "."))
                if (lo is None or v >= lo) and (hi is None or v <= hi):
                    return v
            if found:
                break
    return None


def _fraction(v):
    if v is None:
        return None
    return round(v / 100.0, 3) if v > 1.0 else v


_GAS_WORDS = re.compile(r"argon|krypton|xenon|\bair\b|\bgas\b|cavity|space|\bAr\b|\bKr\b", re.I)
_SOLAR_WORDS = re.compile(r"stopray|cool-?lite|suncool|solarban|sunguard|ipasol|antelio|sunergy|xtreme|reflect|"
                          r"solar\s*control|\bSKN\b|\bSKS\b|\bKN\s?\d|\bST\s?\d|vision-\d+\s*T", re.I)
_LOWE_WORDS = re.compile(r"low[- ]?e|planitherm|iplus|climaguard|energy\s*n|ultra\s*n|top\s*n|optitherm|"
                         r"neutralux|thermobel|clima\w*|silverstar|\blowe\b", re.I)
_LAYER_ITEM = re.compile(r"(?:^|\s)(?:\d\s+)?(\d+(?:[.,]\d+)?)\s*mm\b\s*(.*?)"
                         r"(?=\s\d\s+\d+(?:[.,]\d+)?\s*mm\b|\s*[+/|]|\s+-\s|$)", re.I)


def _gas_name(desc: str) -> str:
    d = desc.lower()
    pct = re.search(r"(\d{2,3})\s*%", d)
    if "krypton" in d or re.search(r"\bkr\b", d):
        return "Krypton 90%"
    if "argon" in d or re.search(r"\bar\b", d):
        return "Argon 100%" if pct and pct.group(1) == "100" else "Argon 90%"
    return "Air"


def parse_layers(text: str) -> list:
    """The make-up of a unit from a line of the data sheet: "1 8 mm Stopray … 2 16 mm Argon 90% 3 8 mm
    Float Clear" or "6 mm Planitherm + 16 mm argon + 6 mm clear". Returns [{"kind": "glass", "t", "desc"}
    or {"kind": "gap", "t", "gas", "desc"}] outside → inside, or [] when no line has glass/gap/glass."""
    best = []
    for line in text.replace("–", "-").splitlines():
        if line.count("mm") < 3:
            continue
        items = []
        for m in _LAYER_ITEM.finditer(line):
            t = float(m.group(1).replace(",", "."))
            desc = re.sub(r"\s+", " ", m.group(2)).strip(" ,;/")
            if not 0.5 < t < 60:
                continue
            if _GAS_WORDS.search(desc) and not re.search(r"float|glass|clear|lami", desc, re.I):
                items.append({"kind": "gap", "t": t, "gas": _gas_name(desc), "desc": desc})
            else:
                items.append({"kind": "glass", "t": t, "desc": desc})
        ok = (len(items) >= 3 and len(items) % 2 == 1
              and all(it["kind"] == ("glass" if k % 2 == 0 else "gap") for k, it in enumerate(items)))
        if ok and len(items) > len(best):
            best = items
    return best


def coating_of(desc: str):
    """("solar" | "lowe" | None, face number or None) of a pane description."""
    kind = "solar" if _SOLAR_WORDS.search(desc) else ("lowe" if _LOWE_WORDS.search(desc) else None)
    m = re.search(r"pos(?:ition)?\.?\s*(\d)|(?:face|surface)\s*#?\s*(\d)|#\s*(\d)", desc, re.I)
    face = int(next(g for g in m.groups() if g)) if m else None
    return kind, face


def parse_datasheet(text: str) -> dict:
    """Read the values of a glass performance data sheet (text of the PDF).

    Returns a dict with any of: name, makeup, thickness, u_en673, u_winter, u_summer, u_winter_ip,
    shgc, g, vt, sc, gap, gas, panes [mm], standard, plus "u_candidates" [(label, value)] and
    "notes" (what to check). Values that are not found are left out."""
    t = text.replace("–", "-").replace("—", "-").replace("\xa0", " ")
    out: dict = {}
    w_unit = r"(?:(?!btu).)*$"
    # U-values: EN 673 Ug, NFRC winter / summer, plain U
    out["u_en673"] = _after(t, r"\bU\s*g\b(?:[- ]value)?(?=.*673)|U[- ]?value.*EN\s*673|EN\s*673.*U[- ]?value",
                            0.3, 6.5)
    if out["u_en673"] is None:
        out["u_en673"] = _after(t, r"\bUg[- ]?value\b|\bUg\b\s*[:=(]", 0.3, 6.5)
    out["u_winter"] = _after(t, r"U[- ]?(?:factor|value)?[^\n]{0,20}\(?winter(?:/night)?\)?" + r"(?![^\n]*btu)",
                             0.3, 6.5) or _after(t, r"winter[^\n]{0,12}night[^\n]{0,30}U(?![^\n]*btu)", 0.3, 6.5)
    out["u_summer"] = _after(t, r"(?:summer[^\n]{0,15}U[- ]?value|U[- ]?(?:factor|value)?[^\n]{0,20}summer)"
                                r"(?![^\n]*btu)", 0.3, 6.5)
    out["u_winter_ip"] = _after(t, r"U[- ]?(?:factor|value)?[^\n]{0,20}winter[^\n]*btu", 0.05, 1.2)
    if out["u_winter"] is None and out["u_winter_ip"] is not None:
        out["u_winter"] = round(out["u_winter_ip"] / 0.17611, 2)
    plain = _after(t, r"\bU[- ]?(?:value|factor)\b(?![^\n]*(?:summer|winter|btu|frame|window|section|alumin))",
                   0.3, 6.5)
    # light and solar
    vt = _after(t, r"visible\s+(?:light\s+)?transmittance|light\s+transmi(?:ttance|ssion)|\bT\s*vis\b|τ\s*v\b|"
                   r"\bLT\b|\bVLT\b", 0, 100)
    if vt is None:
        vt = _after(t, r"^\s*visible light", 0, 100, window=2)
    out["vt"] = _fraction(vt)
    out["shgc"] = _after(t, r"solar heat gain coefficient|\bSHGC\b", 0.02, 0.95)
    g = _after(t, r"solar factor|\bg[- ]value\b|total solar energy transmittance|\bg\s*\(EN\s*410\)", 0, 100)
    out["g"] = _fraction(g)
    out["sc"] = _after(t, r"shading coefficient", 0.02, 1.1)
    # thickness and make-up
    out["thickness"] = _after(t, r"nominal thickness|total unit(?: \(nominal\))?|unit thickness|total thickness",
                              3, 120)
    m = re.search(r"glass (?:reference|type|code)\s*:\s*([^\n]{2,40})", t, re.I)
    if m:
        name = re.split(r"\s{2,}", m.group(1).strip())[0].strip()
        if name:
            out["name"] = name
    mk = re.search(r"^[ \t]*(\d+(?:[.,]\d+)?\s*mm[^\n]*?\+\s*\d+[^\n]*)$", t, re.I | re.M)
    if mk:
        out["makeup"] = re.sub(r"\s+", " ", mk.group(1)).strip()
    gapm = (re.search(r"(\d+(?:[.,]\d+)?)\s*mm\s*(?:air\s*space|airspace|gap|cavity)?\s*\(?\s*(argon|krypton|air)",
                      t, re.I)
            or re.search(r"gap[^\n]{0,15}?(?:\d+\s*%\s*)?(argon|krypton|air)[^\n]{0,4}?(\d+(?:[.,]\d+)?)\s*mm", t, re.I)
            or re.search(r"(\d+(?:[.,]\d+)?)\s*(AS|AR|KR)\b", t))
    if gapm:
        a, b = gapm.group(1), gapm.group(2)
        if re.match(r"\d", a):
            gap, gas = float(a.replace(",", ".")), b
        else:
            gap, gas = float(b.replace(",", ".")), a
        gas = gas.lower()
        out["gap"] = gap
        out["gas"] = {"argon": "Argon 90%", "ar": "Argon 90%", "krypton": "Krypton 90%",
                      "kr": "Krypton 90%"}.get(gas, "Air")
        if out["gas"] != "Air" and re.search(r"100\s*%\s*(argon|krypton)", t, re.I):
            out["gas"] = out["gas"].replace("90%", "100%") if "Argon" in out["gas"] else out["gas"]
    panes, named = [], {}
    for line in t.splitlines():
        mm = re.search(r"(outer|inner|middle)\s+pane\s+(\d+(?:[.,]\d+)?)\s*mm", line, re.I)
        if mm:
            named[mm.group(1).lower()] = float(mm.group(2).replace(",", "."))
            continue
        mm = re.search(r"thickness\s*=\s*[^\n(]*\((\d+(?:[.,]\d+)?)\s*mm\)", line, re.I)
        if mm:
            panes.append(float(mm.group(1).replace(",", ".")))
    if named:
        panes = [named[k] for k in ("outer", "middle", "inner") if k in named]
    layers = parse_layers(t)
    if layers:
        out["layers"] = layers
        panes = [x["t"] for x in layers if x["kind"] == "glass"]
        gaps = [x for x in layers if x["kind"] == "gap"]
        out["gap"], out["gas"] = gaps[0]["t"], gaps[0]["gas"]
        out["makeup"] = " + ".join(f"{x['t']:g} {x['desc'] or x.get('gas', '')}".strip() for x in layers)
    if panes:
        out["panes"] = panes
    # a performance table with only the row of values (Guardian calculator): last two are SHGC and U
    if out["shgc"] is None and re.search(r"SHGC", t) and re.search(r"U-?Value", t, re.I):
        for line in t.splitlines():
            tail = re.search(r"((?:\d+(?:[.,]\d+)?\s+){4,}\d+(?:[.,]\d+)?)\s*$", line)
            nums = [float(x.replace(",", ".")) for x in tail.group(1).split()] if tail else []
            if len(nums) >= 5 and 0.05 < nums[-2] < 0.95 and 0.3 < nums[-1] < 6.5:
                out["shgc"], plain = nums[-2], nums[-1]
                if out.get("vt") is None and nums[0] <= 100:
                    out["vt"] = _fraction(nums[0])
                out.setdefault("notes", []).append("SHGC and U-value were read from the performance table row.")
                break
    if plain is not None and not any(out.get(k) for k in ("u_en673", "u_winter", "u_summer")):
        out["u_plain"] = plain
    cand = [(lab, out[k]) for k, lab in (("u_en673", "Ug EN 673"), ("u_winter", "U winter / night (NFRC)"),
                                         ("u_summer", "U summer / day"), ("u_plain", "U-value"))
            if out.get(k) is not None]
    out["u_candidates"] = cand
    if re.search(r"NFRC", t):
        out["standard"] = "NFRC"
    elif re.search(r"EN\s*673|EN\s*410", t):
        out["standard"] = "EN"
    if out.get("u_summer") is not None and out.get("u_en673") is None and out.get("u_winter") is None:
        out.setdefault("notes", []).append("Only a summer U-value is given; EN 673 / NFRC winter Ug is usually "
                                           "higher. Check before using it.")
    return {k: v for k, v in out.items() if v not in (None, [], "")}


def datasheet_ug(info: dict):
    """The EN 673 Ug of a data sheet, never an NFRC U-factor (those go to Ucog)."""
    if info.get("u_en673") is not None:
        return info["u_en673"]
    if info.get("u_plain") is not None and info.get("standard") != "NFRC":
        return info["u_plain"]
    return None


def unit_from_datasheet(info: dict, lib: dict, name: str = "") -> dict:
    """A library unit from parsed data sheet values: the make-up when it was read (coated panes as
    low-e / solar control panes, the coating on the face the sheet names), else a double unit from
    the gap and pane thicknesses, with the sheet's U / SHGC / VT entered as the unit's values. Ug is
    only an EN 673 value; an NFRC winter U-factor is the unit's Ucog."""
    glasses = lib.get("glasses", [])

    def nearest(kind_pred, t):
        cands = [g for g in glasses if kind_pred(g)]
        if not cands:
            return None
        return min(cands, key=lambda g: abs(g["thickness"] - t))["name"]

    def plain(t):
        if abs(t - round(t)) > 0.05:  # 6.38, 13.52 … are laminated
            n = nearest(lambda g: g["type"] == "laminated", t)
            if n:
                return n
        return nearest(lambda g: g["type"] == "clear", t) or nearest(lambda g: True, t)

    def pane(t, desc="", k=0, n=2):
        kind, face = coating_of(desc) if desc else (None, None)
        if kind:
            names = {"solar": ("Solar control low-e", "solar"), "lowe": ("Low-e soft coat", "lowe")}[kind]
            g = nearest(lambda g: g["type"] == names[1] and g["name"].startswith(names[0])
                        and "aminated" not in g["name"], t)
            if g:
                # pane k has faces 2k+1 (outside) and 2k+2 (inside); the coating is on face 2 of the pane
                # (inside) unless the sheet puts it on its outside face, e.g. a low-e on face 3
                if face is None:
                    face = 2 * k + 2 if k < n - 1 else 2 * k + 1
                return {"glass": g, "flip": face == 2 * k + 1}
        return {"glass": plain(t), "flip": False}

    layers = []
    rows = info.get("layers") or []
    if rows:
        n = sum(1 for r in rows if r["kind"] == "glass")
        k = 0
        for r in rows:
            if r["kind"] == "glass":
                layers.append(pane(r["t"], r.get("desc", ""), k, n))
                k += 1
            else:
                layers.append({"gap": r["t"], "gas": r.get("gas", "Air")})
    else:
        panes = info.get("panes") or []
        gap = info.get("gap")
        if gap and len(panes) >= 2:
            layers = [pane(panes[0]), {"gap": gap, "gas": info.get("gas", "Air")}, pane(panes[1], "", 1, 2)]
        elif gap and info.get("thickness"):
            half = (info["thickness"] - gap) / 2
            layers = [pane(half), {"gap": gap, "gas": info.get("gas", "Air")}, pane(half, "", 1, 2)]
        else:
            layers = [pane(info.get("thickness", 6.0))]
    return new_unit(name or info.get("name") or info.get("makeup") or "Glass from data sheet", layers,
                    description=info.get("makeup", ""), ug=datasheet_ug(info), ucog=info.get("u_winter"),
                    shgc=info.get("shgc") or info.get("g"), vt=info.get("vt"), source="datasheet")


# --------------------------------------------------------------------------- model shapes
SEALS = {"Silicone": 0.35, "Polysulfide": 0.40, "Polyurethane": 0.30}
# old spacer names (glass units saved before the spacer library) -> library spacer
SPACER_ALIASES = {"Aluminium": "Aluminium box spacer", "Stainless steel": "Stainless steel box spacer",
                  "Warm edge (polymer)": "Warm edge, polymer with metal foil",
                  "TPS (thermoplastic)": "TPS thermoplastic spacer"}


def find_spacer(lib: dict, name: str | None) -> dict:
    name = SPACER_ALIASES.get(name, name)
    sps = lib.get("spacers") or DEFAULT_LIBRARY["spacers"]
    return next((s for s in sps if s["name"] == name), None) or next(
        s for s in DEFAULT_LIBRARY["spacers"] if s["name"] == DEFAULT_SPACER)


def gap_equivalent_lambda(gap_mm: float, gas: str, e1: float, e2: float, standard: str = "iso10077") -> float:
    """Equivalent conductivity of a gas gap as a solid: (hr + hg) · s."""
    mix = gas_mix(gas)
    if standard == "nfrc100":
        tm = 275.0
        h = h_radiation_gap(e1, e2, tm) + h_gas_iso15099(gap_mm, mix, 15.0, tm)
    else:
        h = h_radiation_gap(e1, e2, 283.0) + h_gas_en673(gap_mm, mix)
    return h * gap_mm / 1000.0


def unit_shapes(unit: dict, lib: dict, length: float = 190.0, standard: str = "iso10077",
                spacer: str | None = None, spacer_height: float | None = None, seal: str = "Silicone",
                seal_depth: float = 5.0, panel: bool = False, panel_lambda: float = 0.035):
    """Rectangles of a glass unit in local coordinates: u across the unit (0 at the exterior face),
    v along it (0 at the edge where the spacer is). Returns (materials, shapes): materials is
    {name: dict(conductivity, emissivity, color, category)}, shapes [(material, u0, v0, u1, v1)]."""
    panes, gaps = resolve(unit, lib)
    total = sum(p["thickness"] for p in panes) + sum(g["gap"] for g in gaps)
    mats, shapes = {}, []
    if panel:
        name = f"Panel λ {panel_lambda:g} ({total:g} mm)"
        mats[name] = {"conductivity": panel_lambda, "emissivity": 0.9, "color": "#f2e6a0", "category": "Glazing"}
        shapes.append((name, 0.0, 0.0, total, length))
        return mats, shapes
    sp = find_spacer(lib, spacer or unit.get("spacer"))
    spacer_height = spacer_height or sp.get("height", 6.5)
    solid = sp.get("model") != "walls"
    if solid:
        wall_mat, wall_l = f"{sp['name']} (λeq {sp.get('box_lambda', 0.3):g})", sp.get("box_lambda", 0.3)
    else:
        wall_mat, wall_l = f"{sp['name']} wall (λ {sp.get('wall_lambda', 160):g})", sp.get("wall_lambda", 160.0)
    wall_t = sp.get("wall_thickness", 0.4)
    core_mat, core_l = "Desiccant (molecular sieve)", sp.get("core_lambda", 0.10)
    seal_name = f"{seal} (secondary seal)"
    u = 0.0
    n = len(panes)
    nfrc_lams = nfrc_gap_lambdas(unit, lib) if standard == "nfrc100" else None
    for k, p in enumerate(panes):
        r = pane_resistance(p)
        lam_eff = p["thickness"] / 1000.0 / r
        e_exposed = p["faces"][0] if k == 0 else (p["faces"][1] if k == n - 1 else EPS_UNCOATED)
        name = f"Glass {p['thickness']:g} mm" + (f" (ε {e_exposed:g})" if abs(e_exposed - EPS_UNCOATED) > 1e-6 else "")
        if p.get("interlayer"):
            name = f"Laminated glass {p['thickness']:g} mm (λeq {lam_eff:.3f})"
        mats[name] = {"conductivity": round(lam_eff, 4), "emissivity": e_exposed, "color": "#a8d8e8",
                      "category": "Glazing"}
        shapes.append((name, u, 0.0, u + p["thickness"], length))
        u += p["thickness"]
        if k < len(gaps):
            gp = gaps[k]
            if nfrc_lams:
                lam = nfrc_lams[k]
            else:
                lam = gap_equivalent_lambda(gp["gap"], gp["gas"], p["faces"][1], panes[k + 1]["faces"][0],
                                            standard)
            gname = f"Gas gap {gp['gap']:g} mm {gp['gas']} (λeq {lam:.4f})"
            mats[gname] = {"conductivity": round(lam, 5), "emissivity": 0.9, "color": "#e6f4fb", "category": "Glazing"}
            v0 = seal_depth + spacer_height
            shapes.append((gname, u, v0, u + gp["gap"], length))
            # secondary seal and spacer at the edge
            mats[seal_name] = {"conductivity": SEALS.get(seal, 0.35), "emissivity": 0.9, "color": "#3a3a44",
                               "category": "Glazing"}
            if seal_depth > 0:
                shapes.append((seal_name, u, 0.0, u + gp["gap"], seal_depth))
            s0, s1 = seal_depth, seal_depth + spacer_height
            if solid:
                mats[wall_mat] = {"conductivity": wall_l, "emissivity": 0.9, "color": "#505060", "category": "Glazing"}
                shapes.append((wall_mat, u, s0, u + gp["gap"], s1))
            else:
                mats[wall_mat] = {"conductivity": wall_l, "emissivity": 0.9, "color": "#707090", "category": "Glazing"}
                mats[core_mat] = {"conductivity": core_l, "emissivity": 0.9, "color": "#e0d0b0", "category": "Glazing"}
                w = min(wall_t, gp["gap"] / 4, spacer_height / 4)
                shapes.append((core_mat, u + w, s0 + w, u + gp["gap"] - w, s1 - w))
                shapes.append((wall_mat, u, s0, u + gp["gap"], s0 + w))
                shapes.append((wall_mat, u, s1 - w, u + gp["gap"], s1))
                shapes.append((wall_mat, u, s0 + w, u + w, s1 - w))
                shapes.append((wall_mat, u + gp["gap"] - w, s0 + w, u + gp["gap"], s1 - w))
            u += gp["gap"]
    return mats, shapes


def place_shapes(shapes, x, y, orientation="vertical", exterior="left", edge="bottom"):
    """Rectangles in model coordinates. The anchor (x, y) is the corner where the exterior face meets
    the edge with the spacer. vertical: the unit runs along y, exterior 'left' or 'right', edge
    'bottom' or 'top'. horizontal: the unit runs along x, exterior 'bottom' or 'top', edge 'left'
    or 'right'. Returns [(material, [(x, y) × 4])]."""
    out = []
    for mat, u0, v0, u1, v1 in shapes:
        if orientation == "vertical":
            su = 1 if exterior == "left" else -1
            sv = 1 if edge == "bottom" else -1
            xa, xb = x + su * u0, x + su * u1
            ya, yb = y + sv * v0, y + sv * v1
        else:
            su = 1 if exterior == "bottom" else -1
            sv = 1 if edge == "left" else -1
            ya, yb = y + su * u0, y + su * u1
            xa, xb = x + sv * v0, x + sv * v1
        x0, x1 = sorted((xa, xb))
        y0, y1 = sorted((ya, yb))
        out.append((mat, [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]))
    return out


def snap_anchor(points, x, y, tol=0.5, reach=50.0):
    """Snap the insert corner (x, y) onto the drawing: each axis moves to the nearest vertex
    coordinate within tol, looking at vertices up to reach mm away. Typed coordinates have two
    decimals and DXF points often three, so without this a hair-thin gap opens between the glass
    and the frame and the glass edge becomes an exposed surface."""
    bx = by = None
    for px, py in points:
        if math.hypot(px - x, py - y) > reach:
            continue
        dx, dy = abs(px - x), abs(py - y)
        if dx <= tol and (bx is None or dx < abs(bx - x)):
            bx = px
        if dy <= tol and (by is None or dy < abs(by - y)):
            by = py
    return (x if bx is None else bx), (y if by is None else by)


def fmt_u(v):
    return "–" if v in (None, "") else f"{float(v):.2f}"


