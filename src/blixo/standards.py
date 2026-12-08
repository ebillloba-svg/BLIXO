"""Calculation standards Blixo can follow.

``iso10077`` – DIN EN ISO 10077-2 (the default). Surface resistances are combined (convection and
radiation in one fixed value, Rsi 0.13 / 0.20, Rse 0.04), air cavities use the simplified
equivalent-conductivity method of EN ISO 10077-2 with ΔT = 10 K and T_m = 10 °C, and the frame is
reported as Uf = (Φ/ΔT − Up·bp)/bf with an insulation panel in place of the glazing.

``nfrc100`` – NFRC 100 (the method of LBNL THERM, based on ISO 15099). Interior 21 °C, exterior
−18 °C. Surfaces get a convective film coefficient (exterior 26 W/m²K for the 5.5 m/s design wind,
interior by frame type) plus radiation to the surroundings, which Blixo linearises per surface from
the surface temperature and the emissivity of the material at the surface. Frame cavities use the
ISO 15099 Nusselt correlations with the temperature difference and mean temperature of each cavity
taken from the temperature field. The real glazing is modelled, and the results are the frame
U-factor (heat flow through the interior frame surface up to the sight line, divided by ΔT and the
projected frame width) and the edge-of-glass U-factor (the 63.5 mm band of glazing next to the
sight line).

Blixo's NFRC mode follows the method, but it is not an NFRC-accredited program: for certified
ratings NFRC requires approved software (THERM/WINDOW) and an accredited simulator. Two simplifications
are worth knowing: radiation goes to black surroundings at the air temperature instead of THERM's
gray-body enclosure model with view factors (deep recesses lose a little more heat than in THERM),
and the centre-of-glass value and the total product U-factor are not calculated here.
"""
from __future__ import annotations

from .model import BoundaryCondition

ISO10077 = "iso10077"
NFRC100 = "nfrc100"

STANDARDS = {
    ISO10077: "DIN EN ISO 10077-2",
    NFRC100: "NFRC 100 (ISO 15099 / THERM method)",
}

# NFRC 100 environmental conditions (U-factor, winter)
NFRC_T_INTERIOR = 21.0  # °C
NFRC_T_EXTERIOR = -18.0  # °C
NFRC_H_EXTERIOR = 26.0  # W/(m²K), convective, 5.5 m/s wind
NFRC_EDGE_OF_GLASS = 63.5  # mm (2.5 in) from the sight line

# interior convective film coefficients for frames (vertical, convection only), W/(m²K)
NFRC_INTERIOR_FRAME_H = {
    "aluminium": ("Aluminium frame", 3.29),
    "improved": ("Thermally improved frame", 3.12),
    "broken": ("Thermally broken frame", 3.00),
    "wood": ("Wood/vinyl frame", 2.44),
}


def label(standard: str) -> str:
    return STANDARDS.get(standard, STANDARDS[ISO10077])


def is_nfrc(project) -> bool:
    return getattr(project, "standard", ISO10077) == NFRC100


def nfrc_boundary_conditions() -> dict:
    """The NFRC 100 boundary conditions (as named in THERM's library, with Blixo's surface model)."""
    from .library import SYMMETRY, flixo_boundary_conditions
    colors = {"aluminium": "#e04848", "improved": "#e0663a", "broken": "#d0603a", "wood": "#c0503a"}
    bcs = []
    # Window frame conditions as in THERM's NFRC 100 setup, one per frame type: the frame surfaces get the
    # frame's convection coefficient, the glazing surfaces ISO 15099 natural convection, both radiation.
    for key, (text, h) in NFRC_INTERIOR_FRAME_H.items():
        bcs.append(BoundaryCondition(
            nfrc_interior_name(key), temperature=NFRC_T_INTERIOR, resistance=1.0 / h, radiation=True,
            bc_type="nfrc_interior", height=1.0, group="Interior", color=colors[key],
            description=f"NFRC 100 interior, {text.lower()}: frame convection {h:.2f} W/m²K, glazing ISO 15099 "
                        f"natural convection (set automatically on glazing surfaces), radiation to black "
                        f"surroundings at 21 °C"))
    bcs += [
        BoundaryCondition("NFRC 100 Exterior (-18 °C, h 26)", temperature=NFRC_T_EXTERIOR, group="Exterior",
                          resistance=1.0 / NFRC_H_EXTERIOR, radiation=True, color="#2a50c8",
                          description="NFRC 100 exterior: convection 26 W/m²K (5.5 m/s) + radiation to black "
                                      "surroundings at -18 °C"),
    ]
    bcs += [b for b in flixo_boundary_conditions() if b.name == SYMMETRY]
    for key, (text, h) in NFRC_INTERIOR_FRAME_H.items():
        bcs.append(BoundaryCondition(
            f"NFRC 100 Interior, {text.lower()} (21 °C, hc {h:.2f})", temperature=NFRC_T_INTERIOR,
            resistance=1.0 / h, radiation=True, color=colors[key], group="Additional",
            description=f"NFRC 100 interior, {text.lower()}: convection only {h:.2f} W/m²K + radiation to "
                        f"black surroundings at 21 °C"))
    bcs.append(BoundaryCondition(
        "NFRC 100 Interior, glazing (21 °C, natural convection)", temperature=NFRC_T_INTERIOR,
        resistance=1.0 / 3.0, radiation=True, convection="natural", height=1.0, color="#e07890",
        group="Additional",
        description="NFRC 100 interior glazing: ISO 15099 natural convection on a 1 m high vertical "
                    "surface + radiation to black surroundings at 21 °C"))
    return {b.name: b for b in bcs}


def nfrc_interior_name(key: str = "aluminium") -> str:
    text, _ = NFRC_INTERIOR_FRAME_H[key]
    return f"NFRC Interior, {text.lower()} + glazing"


def default_conditions(standard: str) -> tuple:
    """(interior, exterior, symmetry) condition names Flixo-style projects start with."""
    if standard == NFRC100:
        return nfrc_interior_name("aluminium"), "NFRC 100 Exterior (-18 °C, h 26)", "Symmetry/Model section"
    return "Interior, frame", "Exterior, frame", "Symmetry/Model section"


def apply_standard(project, standard: str) -> None:
    """Switch a project to a standard. Switching to NFRC adds the NFRC boundary conditions to the
    project's library (nothing is removed and no assignment changes)."""
    if standard not in STANDARDS:
        raise ValueError(f"Unknown standard '{standard}'. Use one of: {', '.join(STANDARDS)}")
    from .library import ensure_flixo_bcs
    old = getattr(project, "standard", ISO10077)
    project.standard = standard
    ensure_flixo_bcs(project)
    if standard == NFRC100:
        for name, bc in nfrc_boundary_conditions().items():
            project.boundary_conditions.setdefault(name, bc)
    if old != standard and project.bc_points:
        # points on the other standard's default conditions follow the switch
        a, b = default_conditions(old), default_conditions(standard)
        swap = dict(zip(a[:2], b[:2]))
        for pt in project.bc_points:
            pt["bc"] = swap.get(pt["bc"], pt["bc"])
        from .bcpoints import apply_points
        apply_points(project)
