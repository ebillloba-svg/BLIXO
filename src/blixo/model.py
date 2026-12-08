"""Project data model for Blixo.

All geometry is stored in millimetres (what people draw in). The solver
converts to metres. A project file (.blx) is plain JSON so it diffs well
and can be produced by other tools.
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Optional

FILE_VERSION = 1


@dataclass
class Material:
    name: str
    conductivity: float  # W/(m K), isotropic value (or x-direction if anisotropic)
    conductivity_y: Optional[float] = None  # set for anisotropic materials
    category: str = "General"
    color: str = "#b0b0b0"
    emissivity: float = 0.9
    density: Optional[float] = None
    specific_heat: Optional[float] = None
    # kind: "solid" uses the conductivity as given; "cavity" computes an
    # equivalent conductivity from the cavity shape (see cavity.py).
    kind: str = "solid"
    cavity_direction: str = "horizontal"  # horizontal | up | down
    cavity_ventilation: str = "unventilated"  # unventilated | slightly | well
    cavity_emissivity_2: float = 0.9
    source: str = ""

    @property
    def kx(self) -> float:
        return self.conductivity

    @property
    def ky(self) -> float:
        return self.conductivity if self.conductivity_y is None else self.conductivity_y


@dataclass
class BoundaryCondition:
    name: str
    # robin: convective/surface resistance; temperature: fixed T;
    # flux: fixed heat flux into the section; adiabatic: no heat flow
    kind: str = "robin"
    temperature: float = 20.0  # degC
    resistance: float = 0.13  # m2K/W (robin); h = 1/R
    heat_flux: float = 0.0  # W/m2, positive into the section
    color: str = "#d04040"
    description: str = ""
    # NFRC 100 / ISO 15099 surface model (robin only). With radiation=True the resistance is the
    # convective part only and a linearised radiation exchange with black surroundings at
    # `temperature` is added, using the emissivity of the material at the surface.
    radiation: bool = False
    # "fixed": convection from `resistance`; "natural": indoor natural convection on a vertical
    # surface of height `height` (ISO 15099 8.3.2.2), recalculated from the surface temperature.
    convection: str = "fixed"
    height: float = 1.0  # m, for natural convection
    # Flixo boundary condition type. "" (normal); "window_frame" (EN ISO 10077-2 "Interior, frame":
    # `resistance_reduced` on the frame and on the glazing/panel up to `reduced_distance` mm from the
    # frame, `resistance` on the rest); "nfrc_interior" (NFRC 100: frame convection from `resistance`,
    # natural convection on the glazing, radiation on both).
    bc_type: str = ""
    resistance_reduced: float = 0.20
    reduced_distance: float = 30.0
    # Folder in the boundary tab: "Interior", "Exterior", "Special", "Additional" ("" = by temperature)
    group: str = ""

    @property
    def nonlinear(self) -> bool:
        return self.kind == "robin" and (self.radiation or self.convection == "natural")

    @property
    def h(self) -> float:
        if self.kind == "temperature":
            return 1e9
        if self.kind == "robin":
            return 1.0 / self.resistance if self.resistance > 0 else 1e9
        return 0.0


@dataclass
class Region:
    material: str
    points: list  # [[x, y], ...] in mm, closed implicitly
    name: str = ""
    holes: list = field(default_factory=list)  # inner outlines left empty

    def as_tuples(self):
        return [(float(x), float(y)) for x, y in self.points]

    def holes_as_tuples(self):
        return [[(float(x), float(y)) for x, y in h] for h in self.holes]


@dataclass
class BCAssignment:
    """Boundary condition applied to a straight piece of the outer boundary."""
    p1: list
    p2: list
    bc: str
    tag: str = ""  # U-value tag: segments sharing a tag are reported together
    zone: str = ""  # "reduced" / "glazing" for zoned conditions (generated from the points)


@dataclass
class PsiReference:
    """One flanking element used to derive a linear thermal transmittance."""
    name: str
    u_value: float  # W/(m2 K)
    length: float  # mm


@dataclass
class MeshSettings:
    max_size: float = 0.0  # mm, 0 = automatic
    min_angle: float = 25.0  # degrees
    adaptive: bool = True
    max_iterations: int = 12
    tolerance: float = 0.001  # relative change in heat flow
    max_nodes: int = 60000


@dataclass
class Project:
    name: str = "Untitled"
    description: str = ""
    author: str = ""
    regions: list = field(default_factory=list)
    materials: dict = field(default_factory=dict)
    boundary_conditions: dict = field(default_factory=dict)
    assignments: list = field(default_factory=list)
    psi_references: list = field(default_factory=list)
    mesh: MeshSettings = field(default_factory=MeshSettings)
    # Explicit delta-T for U/psi; None derives it from the boundary conditions.
    delta_t: Optional[float] = None
    # Imported CAD linework: [{"layer": str, "points": [[x, y], ...]}] in mm
    import_lines: list = field(default_factory=list)
    import_source: str = ""
    # DXF layer name -> material name, used when converting imports
    layer_materials: dict = field(default_factory=dict)
    # Report sheets: the master page (letterhead shown under every page) and
    # the report pages. A page is {"name": str, "items": [dict, ...]}; see reports.py.
    master: dict = field(default_factory=dict)
    reports: list = field(default_factory=list)
    # Frame U-value (EN ISO 10077-2): {"materials": [...], "panel": name or ""}
    frame: dict = field(default_factory=dict)
    # Calculation standard: "iso10077" (DIN EN ISO 10077-2, default) or "nfrc100" (NFRC 100 / ISO 15099).
    # It decides the air cavity model; see standards.py.
    standard: str = "iso10077"
    # NFRC U-factor settings: {"glazing": [material, ...], "edge": 63.5, "sight_lines": [mm, ...]}
    nfrc: dict = field(default_factory=dict)
    # Boundary condition points (Flixo): [{"p": [x, y], "bc": name, "tag": ""}]. Each condition runs
    # counter-clockwise from its point to the next point on the same outline; see bcpoints.py.
    bc_points: list = field(default_factory=list)

    # ---- convenience -------------------------------------------------
    def add_material(self, m: Material) -> Material:
        self.materials[m.name] = m
        return m

    def add_bc(self, bc: BoundaryCondition) -> BoundaryCondition:
        self.boundary_conditions[bc.name] = bc
        return bc

    def add_region(self, material: str, points, name: str = "", holes=()) -> Region:
        r = Region(material=material, points=[list(map(float, p)) for p in points], name=name,
                   holes=[[list(map(float, p)) for p in h] for h in holes])
        self.regions.append(r)
        return r

    def add_rect(self, material: str, x0, y0, x1, y1, name: str = "") -> Region:
        return self.add_region(material, [(x0, y0), (x1, y0), (x1, y1), (x0, y1)], name)

    def assign(self, p1, p2, bc: str, tag: str = "") -> BCAssignment:
        a = BCAssignment(list(map(float, p1)), list(map(float, p2)), bc, tag)
        self.assignments.append(a)
        return a

    # ---- serialisation -----------------------------------------------
    def to_dict(self) -> dict:
        return {
            "format": "blixo",
            "version": FILE_VERSION,
            "name": self.name,
            "description": self.description,
            "author": self.author,
            "materials": [asdict(m) for m in self.materials.values()],
            "boundary_conditions": [asdict(b) for b in self.boundary_conditions.values()],
            "regions": [asdict(r) for r in self.regions],
            "assignments": [asdict(a) for a in self.assignments],
            "psi_references": [asdict(p) for p in self.psi_references],
            "mesh": asdict(self.mesh),
            "delta_t": self.delta_t,
            "import_lines": self.import_lines,
            "import_source": self.import_source,
            "layer_materials": self.layer_materials,
            "master": self.master,
            "reports": self.reports,
            "frame": self.frame,
            "standard": self.standard,
            "nfrc": self.nfrc,
            "bc_points": self.bc_points,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "Project":
        if d.get("format") not in ("blixo", "bsaxo"):
            raise ValueError("Not a Blixo project file")
        p = cls(name=d.get("name", "Untitled"), description=d.get("description", ""),
                author=d.get("author", ""), delta_t=d.get("delta_t"))
        for m in d.get("materials", []):
            p.add_material(Material(**m))
        for b in d.get("boundary_conditions", []):
            p.add_bc(BoundaryCondition(**b))
        p.regions = [Region(**r) for r in d.get("regions", [])]
        p.assignments = [BCAssignment(**a) for a in d.get("assignments", [])]
        p.bc_points = [dict(x) for x in d.get("bc_points", []) or []]
        p.psi_references = [PsiReference(**x) for x in d.get("psi_references", [])]
        if "mesh" in d:
            p.mesh = MeshSettings(**d["mesh"])
        p.import_lines = d.get("import_lines", [])
        p.import_source = d.get("import_source", "")
        p.layer_materials = d.get("layer_materials", {})
        p.master = d.get("master", {}) or {}
        p.reports = d.get("reports", []) or []
        p.frame = d.get("frame", {}) or {}
        p.standard = d.get("standard") or "iso10077"
        p.nfrc = d.get("nfrc", {}) or {}
        return p

    def save(self, path) -> None:
        Path(path).write_text(json.dumps(self.to_dict(), indent=2), encoding="utf-8")

    @classmethod
    def load(cls, path) -> "Project":
        return cls.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))

    def validate(self) -> list:
        """Return a list of human readable problems (empty if fine)."""
        problems = []
        if not self.regions:
            problems.append("The section has no regions.")
        for i, r in enumerate(self.regions):
            if r.material not in self.materials:
                problems.append(f"Region {i + 1} uses unknown material '{r.material}'.")
            if r.material == "Undefined material":
                problems.append(f"Region {i + 1} ({r.name or 'unnamed'}) still has 'Undefined material'.")
            if len(r.points) < 3:
                problems.append(f"Region {i + 1} has fewer than 3 points.")
        for a in self.assignments:
            if a.bc not in self.boundary_conditions:
                problems.append(f"Boundary segment uses unknown condition '{a.bc}'.")
        active = [b for b in self.boundary_conditions.values() if b.kind != "adiabatic"]
        used = {a.bc for a in self.assignments}
        if not any(b.name in used for b in active):
            problems.append("No boundary condition with heat exchange is assigned.")
        return problems
