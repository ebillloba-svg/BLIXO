"""Built-in libraries of generic materials and boundary conditions.

Material conductivities are typical generic design values of the kind
tabulated in EN ISO 10456 and national annexes. Always check product data
(declared lambda values) for real projects.

Boundary conditions follow EN ISO 6946 (surface resistances for U-values),
EN ISO 10077-2 (frames) and EN ISO 13788 (surface condensation / fRsi).
"""
from __future__ import annotations

import json
from pathlib import Path

from .model import BoundaryCondition, Material

# name, lambda W/mK, category, color, density kg/m3, cp J/kgK
_MATERIALS = [
    # Concrete and masonry
    ("Concrete, reinforced (1% steel)", 2.30, "Concrete", "#9e9e9e", 2300, 1000),
    ("Concrete, reinforced (2% steel)", 2.50, "Concrete", "#8f8f8f", 2400, 1000),
    ("Concrete, normal 2200", 1.65, "Concrete", "#a8a8a8", 2200, 1000),
    ("Concrete, medium density 1800", 1.15, "Concrete", "#b4b4b4", 1800, 1000),
    ("Lightweight concrete 1200", 0.44, "Concrete", "#c2c2b8", 1200, 1000),
    ("Aerated concrete 500", 0.14, "Masonry", "#e0dccc", 500, 1000),
    ("Aerated concrete 600", 0.16, "Masonry", "#dcd8c6", 600, 1000),
    ("Clay brick, solid 1800", 0.80, "Masonry", "#b5552e", 1800, 1000),
    ("Clay brick, perforated 1200", 0.50, "Masonry", "#c46a40", 1200, 1000),
    ("Calcium silicate brick 1800", 1.00, "Masonry", "#d8d2c4", 1800, 1000),
    ("Concrete block, hollow 1400", 0.65, "Masonry", "#a9a9a0", 1400, 1000),
    ("Natural stone, granite", 2.80, "Masonry", "#7e7a78", 2600, 800),
    ("Natural stone, limestone", 1.70, "Masonry", "#cfc7a8", 2200, 1000),
    # Plasters, boards, screeds
    ("Cement screed", 1.40, "Finishes", "#bdbdb2", 2000, 1000),
    ("Cement plaster", 1.00, "Finishes", "#d6d2c8", 1800, 1000),
    ("Gypsum plaster", 0.40, "Finishes", "#ece9e2", 1000, 1000),
    ("Gypsum plasterboard", 0.25, "Finishes", "#f2efe8", 900, 1000),
    ("Fibre cement board", 0.35, "Finishes", "#c9cbc9", 1400, 1000),
    ("Ceramic tiles", 1.30, "Finishes", "#d9cbb0", 2300, 840),
    ("Asphalt / bitumen", 0.17, "Finishes", "#3a3a3a", 1100, 1000),
    ("Bitumen membrane", 0.23, "Membranes", "#2e2e2e", 1100, 1000),
    ("PE vapour barrier", 0.33, "Membranes", "#4f6f8f", 980, 1800),
    # Insulation
    ("Mineral wool 035", 0.035, "Insulation", "#f3e38a", 30, 1030),
    ("Mineral wool 040", 0.040, "Insulation", "#f2df7c", 25, 1030),
    ("Glass wool 032", 0.032, "Insulation", "#f6e99a", 20, 1030),
    ("EPS 035", 0.035, "Insulation", "#f6f6f6", 20, 1450),
    ("EPS graphite 031", 0.031, "Insulation", "#b9bcc4", 18, 1450),
    ("XPS 035", 0.035, "Insulation", "#9fd0f0", 35, 1450),
    ("PIR / PUR 023", 0.023, "Insulation", "#f2d29b", 32, 1400),
    ("Phenolic foam 021", 0.021, "Insulation", "#f5c2a0", 40, 1400),
    ("Wood fibre insulation 040", 0.040, "Insulation", "#c8a46c", 160, 2100),
    ("Cellular glass 040", 0.040, "Insulation", "#4b4b4b", 120, 1000),
    ("Vacuum insulation panel 007", 0.007, "Insulation", "#d0e8d0", 200, 800),
    ("Aerogel blanket 015", 0.015, "Insulation", "#e8eef8", 150, 1000),
    # Timber
    ("Softwood", 0.13, "Timber", "#d9a75c", 500, 1600),
    ("Hardwood", 0.18, "Timber", "#a0682e", 700, 1600),
    ("Plywood", 0.13, "Timber", "#d2a466", 500, 1600),
    ("OSB", 0.13, "Timber", "#cf9f5a", 650, 1700),
    ("Particle board", 0.14, "Timber", "#c9a87a", 600, 1700),
    # Metals
    ("Aluminium alloy", 160.0, "Metals", "#c0c8d0", 2800, 880),
    ("Aluminium, pure", 230.0, "Metals", "#d0d8e0", 2700, 880),
    ("Steel", 50.0, "Metals", "#6f7a86", 7800, 450),
    ("Stainless steel", 17.0, "Metals", "#9aa3ad", 7900, 500),
    ("Copper", 380.0, "Metals", "#c87533", 8900, 380),
    ("Zinc", 110.0, "Metals", "#a7b0b5", 7200, 380),
    ("Lead", 35.0, "Metals", "#6a6e72", 11300, 130),
    # Plastics, seals, glazing
    ("PVC-U (rigid)", 0.17, "Plastics", "#f4f4f0", 1390, 900),
    ("Polyamide 6.6 with 25% glass fibre", 0.30, "Plastics", "#5a5a5a", 1450, 1600),
    ("Polyamide 6.6", 0.25, "Plastics", "#606060", 1150, 1600),
    ("Polyurethane (rigid)", 0.25, "Plastics", "#e0c070", 1200, 1800),
    ("EPDM", 0.25, "Seals", "#202020", 1150, 1000),
    ("Silicone, pure", 0.35, "Seals", "#c8d0d8", 1200, 1000),
    ("Polysulfide", 0.40, "Seals", "#303038", 1700, 1200),
    ("Butyl (polyisobutylene)", 0.24, "Seals", "#1c1c1c", 1200, 1400),
    ("Polyethylene foam", 0.05, "Seals", "#e8e8f8", 70, 2300),
    ("Desiccant (molecular sieve)", 0.10, "Glazing", "#e0d0b0", 720, 1000),
    ("Soda lime glass", 1.00, "Glazing", "#a8d8e8", 2500, 750),
    ("Warm-edge spacer (generic)", 0.30, "Glazing", "#707090", 1500, 1000),
    # Ground and misc
    ("Soil, clay or silt", 1.50, "Ground", "#8a6a48", 1500, 2000),
    ("Soil, sand or gravel", 2.00, "Ground", "#b49a6a", 1950, 1050),
    ("Water (liquid, 10 C)", 0.60, "Misc", "#4a90d0", 1000, 4190),
    ("Ice (0 C)", 2.30, "Misc", "#d0f0ff", 900, 2000),
    ("Still air (solid equivalent)", 0.025, "Misc", "#ffffff", 1.23, 1008),
]

_CAVITIES = [
    ("Air cavity, unventilated (horizontal flow)", "horizontal", "unventilated"),
    ("Air cavity, unventilated (upward flow)", "up", "unventilated"),
    ("Air cavity, unventilated (downward flow)", "down", "unventilated"),
    ("Air cavity, slightly ventilated", "horizontal", "slightly"),
]


UNDEFINED = "Undefined material"
AIR_CAVITY = "Unventilated air cavity"
PANEL = "Panel"


def default_materials() -> dict:
    out = {
        AIR_CAVITY: Material(AIR_CAVITY, 0.025, category="Default", color="#d2f3fb", kind="cavity",
                             source="Equivalent conductivity per EN ISO 10077-2"),
        UNDEFINED: Material(UNDEFINED, 1.0, category="Default", color="#ff2020",
                            source="Placeholder: assign a real material before calculating"),
        PANEL: Material(PANEL, 0.035, category="Default", color="#3f6fd8",
                        source="Insulation panel replacing the glazing, EN ISO 10077-2 (λ = 0.035)"),
    }
    for name, lam, cat, color, rho, cp in _MATERIALS:
        out[name] = Material(name=name, conductivity=lam, category=cat, color=color,
                             density=rho, specific_heat=cp, source="Generic (ISO 10456 type value)")
    for name, direction, vent in _CAVITIES:
        out[name] = Material(name=name, conductivity=0.025, category="Cavities", color="#eaf6ff",
                             kind="cavity", cavity_direction=direction, cavity_ventilation=vent,
                             source="Equivalent conductivity per EN ISO 10077-2 / EN ISO 6946")
    return out


FRAME_INTERIOR = "Interior, frame"
SYMMETRY = "Symmetry/Model section"


def flixo_boundary_conditions() -> list:
    """The boundary conditions of Flixo's Boundary tab (EN ISO 10077-2), in their folders."""
    return [
        BoundaryCondition(FRAME_INTERIOR, temperature=20.0, resistance=0.13, color="#7cee12",
                          bc_type="window_frame", resistance_reduced=0.20, reduced_distance=30.0,
                          group="Interior",
                          description="EN ISO 10077-2 interior, Window Frame type: Rsi 0.20 on the frame and "
                                      "on the glazing/panel up to 30 mm from the frame, Rsi 0.13 on the rest"),
        BoundaryCondition("Interior, normal", temperature=20.0, resistance=0.13, color="#ff0000",
                          group="Interior", description="EN ISO 6946 / 10077-2 interior, Rsi 0.13"),
        BoundaryCondition("Exterior, frame", temperature=0.0, resistance=0.04, color="#0000ff",
                          group="Exterior", description="EN ISO 10077-2 exterior, Rse 0.04"),
        BoundaryCondition("Exterior, normal", temperature=0.0, resistance=0.04, color="#00a0ff",
                          group="Exterior", description="EN ISO 6946 exterior, Rse 0.04"),
        BoundaryCondition(SYMMETRY, kind="adiabatic", color="#323232", group="Special",
                          description="Symmetry plane or model cut: no heat flow"),
        BoundaryCondition("Source", kind="flux", heat_flux=0.0, color="#ff4040", group="Special",
                          description="Heat source/sink: fixed heat flux into the section (W/m²)"),
    ]


def default_boundary_conditions() -> dict:
    bcs = flixo_boundary_conditions() + [
        BoundaryCondition("Adiabatic", kind="adiabatic", color="#808080", group="Special",
                          description="No heat flow (symmetry or cut plane)"),
        BoundaryCondition("Interior, horizontal flow (Rsi 0.13)", temperature=20.0, resistance=0.13,
                          color="#e04030", description="EN ISO 6946 interior, walls"),
        BoundaryCondition("Interior, upward flow (Rsi 0.10)", temperature=20.0, resistance=0.10,
                          color="#f06030", description="EN ISO 6946 interior, ceilings/roofs"),
        BoundaryCondition("Interior, downward flow (Rsi 0.17)", temperature=20.0, resistance=0.17,
                          color="#c03020", description="EN ISO 6946 interior, floors"),
        BoundaryCondition("Interior, condensation check (Rsi 0.25)", temperature=20.0, resistance=0.25,
                          color="#ff7a50", description="EN ISO 13788 for fRsi / surface temperature"),
        BoundaryCondition("Interior, frame normal (Rsi 0.13)", temperature=20.0, resistance=0.13,
                          color="#e05a60", description="EN ISO 10077-2 interior"),
        BoundaryCondition("Interior, frame reduced (Rsi 0.20)", temperature=20.0, resistance=0.20,
                          color="#d07080", description="EN ISO 10077-2 interior, edges/corners"),
        BoundaryCondition("Exterior (Rse 0.04)", temperature=0.0, resistance=0.04,
                          color="#3060e0", description="EN ISO 6946 exterior"),
        BoundaryCondition("Exterior, ventilated cladding (Rse 0.13)", temperature=0.0, resistance=0.13,
                          color="#5080e0", description="Behind well ventilated layer"),
        BoundaryCondition("Exterior, cold (-10 C, Rse 0.04)", temperature=-10.0, resistance=0.04,
                          color="#2040b0", description="Design winter condition"),
        BoundaryCondition("Unheated space (Rsi 0.13, 5 C)", temperature=5.0, resistance=0.13,
                          color="#40a0a0", description="Garage, attic or similar"),
        BoundaryCondition("Ground contact (10 C, R 0)", kind="temperature", temperature=10.0,
                          color="#806040", description="Fixed temperature"),
    ]
    for b in bcs[len(flixo_boundary_conditions()) + 1:]:
        b.group = "Additional"
    return {b.name: b for b in bcs}


def ensure_flixo_bcs(project) -> None:
    """Give a project Flixo's standard conditions (Interior/Exterior frame and normal, Symmetry, Source)
    and treat an imported Flixo "Interior, frame" as the Window Frame type."""
    for b in project.boundary_conditions.values():
        flixo_type(b)
    for b in flixo_boundary_conditions():
        project.boundary_conditions.setdefault(b.name, b)


def flixo_type(bc) -> None:
    """Flixo files store "Interior, frame" as a plain condition: give it the Window Frame type."""
    if bc.bc_type or bc.kind != "robin":
        return
    n = bc.name.lower()
    if n.startswith("interior") and "frame" in n and "reduced" not in n and "normal" not in n \
            and abs(bc.resistance - 0.13) < 0.005:
        bc.bc_type = "window_frame"
        bc.resistance_reduced = 0.20
        bc.reduced_distance = 30.0
        bc.group = bc.group or "Interior"


def load_library_file(path) -> dict:
    """Load extra materials from a JSON file: a list of Material dicts."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return {d["name"]: Material(**d) for d in data}
