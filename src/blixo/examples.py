"""Ready-made example projects."""
from __future__ import annotations

from .library import default_boundary_conditions, default_materials
from .model import Project, PsiReference


def balcony_slab(thermal_break: bool = False) -> Project:
    """Concrete balcony slab running through an externally insulated wall."""
    p = Project(name="Balcony slab through insulated wall" + (" (thermal break)" if thermal_break else ""),
                description="Externally insulated concrete wall with a cantilevered balcony slab.")
    p.materials = default_materials()
    p.boundary_conditions = default_boundary_conditions()
    conc, eps = "Concrete, reinforced (1% steel)", "EPS 035"
    p.add_rect(conc, 0, -1300, 200, 1500, "Wall")
    p.add_rect(conc, -1200, 0, 1800, 200, "Slab")
    p.add_rect(eps, 200, -1300, 360, 0, "Insulation below")
    p.add_rect(eps, 200, 200, 360, 1500, "Insulation above")
    if thermal_break:
        from .model import Material
        p.add_material(Material("Thermal break (equivalent)", 0.12, category="Products", color="#7fc97f"))
        p.add_rect("Thermal break (equivalent)", 200, 0, 360, 200, "Thermal break")
    interior = "Interior, horizontal flow (Rsi 0.13)"
    exterior = "Exterior (Rse 0.04)"
    for a, b in [((0, 1500), (0, 200)), ((0, 200), (-1200, 200)), ((-1200, 0), (0, 0)), ((0, 0), (0, -1300))]:
        p.assign(a, b, interior, tag="Interior")
    for a, b in [((360, -1300), (360, 0)), ((360, 0), (1800, 0)), ((1800, 0), (1800, 200)),
                 ((1800, 200), (360, 200)), ((360, 200), (360, 1500))]:
        p.assign(a, b, exterior, tag="Exterior")
    u_wall = 1.0 / (0.13 + 0.2 / 2.3 + 0.16 / 0.035 + 0.04)
    p.psi_references.append(PsiReference("Wall (external dimension)", round(u_wall, 4), 3000.0))
    return p
