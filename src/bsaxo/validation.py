"""Reference cases used to validate the solver.

ISO 10211 Annex C, case 2: a 2D thermal bridge made of a concrete slab,
insulation, a wooden batten and an aluminium profile. Reference results:
temperatures at nine points within 0.1 K and a heat flow of 9.5 W/m.

An analytical case (rectangle with a sinusoidal temperature on one side)
checks convergence against an exact solution.
"""
from __future__ import annotations

import math

from .model import BoundaryCondition, Material, Project

ISO10211_CASE2_POINTS = {
    # name: (x mm, y mm, reference degC)
    "A": (0.0, 47.5, 7.1),
    "B": (500.0, 47.5, 0.8),
    "C": (0.0, 41.5, 7.9),
    "D": (15.0, 41.5, 6.3),
    "E": (500.0, 41.5, 0.8),
    "F": (0.0, 36.5, 16.4),
    "G": (15.0, 36.5, 16.3),
    "H": (0.0, 0.0, 16.8),
    "I": (500.0, 0.0, 18.3),
}
ISO10211_CASE2_HEAT_FLOW = 9.5  # W/m


def iso10211_case2() -> Project:
    p = Project(name="ISO 10211 validation case 2",
                description="2D thermal bridge with concrete, insulation, wood and aluminium.")
    p.add_material(Material("Concrete", 1.15, color="#a0a0a0"))
    p.add_material(Material("Wood", 0.12, color="#d9a75c"))
    p.add_material(Material("Insulation", 0.029, color="#f3e38a"))
    p.add_material(Material("Aluminium", 230.0, color="#c0c8d0"))
    p.add_bc(BoundaryCondition("Interior 20 C, Rsi 0.11", temperature=20.0, resistance=0.11))
    p.add_bc(BoundaryCondition("Exterior 0 C, Rse 0.06", temperature=0.0, resistance=0.06, color="#3060e0"))
    p.add_rect("Insulation", 0, 0, 500, 41.5, "Insulation")
    p.add_rect("Concrete", 0, 41.5, 500, 47.5, "Concrete")
    p.add_rect("Wood", 0, 36.5, 15, 41.5, "Wood batten")
    p.add_region("Aluminium", [(0, 0), (500, 0), (500, 1.5), (1.5, 1.5), (1.5, 35.0), (15, 35.0),
                               (15, 36.5), (0, 36.5)], "Aluminium profile")
    p.assign((0, 0), (500, 0), "Interior 20 C, Rsi 0.11", tag="Interior")
    p.assign((0, 47.5), (500, 47.5), "Exterior 0 C, Rse 0.06", tag="Exterior")
    p.mesh.tolerance = 0.0002
    return p


def sinusoid_case(width=1000.0, height=1000.0, t_top=10.0) -> tuple:
    """Square with T = t_top*sin(pi x/W) on top and T = 0 on the other sides.

    The top edge is split into pieces with fixed temperatures that follow
    the sine; the exact centre temperature is returned for comparison.
    Returns (project, exact_centre_temperature).
    """
    p = Project(name="Analytical sinusoid")
    p.add_material(Material("Solid", 1.0))
    p.add_bc(BoundaryCondition("Zero", kind="temperature", temperature=0.0))
    p.add_rect("Solid", 0, 0, width, height)
    p.assign((0, 0), (width, 0), "Zero")
    p.assign((0, 0), (0, height), "Zero")
    p.assign((width, 0), (width, height), "Zero")
    n = 40
    for i in range(n):
        x0, x1 = width * i / n, width * (i + 1) / n
        xm = 0.5 * (x0 + x1)
        name = f"Top {i}"
        p.add_bc(BoundaryCondition(name, kind="temperature", temperature=t_top * math.sin(math.pi * xm / width)))
        p.assign((x0, height), (x1, height), name)
    # exact: T = t_top sin(pi x/W) sinh(pi y/W)/sinh(pi H/W)
    exact = t_top * math.sin(math.pi * 0.5) * math.sinh(math.pi * 0.5 * height / width) / math.sinh(
        math.pi * height / width)
    return p, exact
