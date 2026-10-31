# BSAXO

**Open-source 2D thermal bridge and heat transfer analysis.**

BSAXO calculates steady-state heat flow through building details such as wall junctions,
balcony slabs, window frames and fixings. It gives you U-values, linear thermal
transmittances (ψ), the temperature factor fRsi and the minimum surface temperature,
with temperature, isotherm, heat-flux and infrared-style plots and a PDF report.

![BSAXO](docs/screenshot.png)

## Features

- **Drawing**: rectangles and polygons with snapping to grid, corners and edges, typed
  coordinates (`x,y` or relative `@dx,dy`), corner editing, move, duplicate, draw order,
  undo/redo. DXF import and export.
- **Materials library**: about 70 generic materials (concrete, masonry, insulation,
  timber, metals, plastics, seals, glazing, ground), anisotropic materials, custom
  materials, and air cavities with equivalent conductivity (EN ISO 10077-2 style method).
- **Boundary conditions**: surface resistances (EN ISO 6946, EN ISO 10077-2,
  EN ISO 13788), fixed temperature, fixed heat flux and adiabatic edges, with U-value tags.
- **Solver**: linear finite elements on a quality Delaunay mesh, written from scratch, with
  adaptive refinement driven by a flux-recovery error estimator until the heat flow converges.
- **Results**: heat flows per boundary, U-values (total and projected lengths), L2D, ψ,
  fRsi, θsi,min, error estimate and heat balance. Views for materials, temperature,
  isotherms, heat flux with arrows, infrared, temperature factor and mesh. Hover to read
  temperatures. PDF report and CSV export.
- **Validated**: matches EN ISO 10211 Annex C case 2 at all nine reference points within
  0.1 K and the reference heat flow of 9.5 W/m. Run it yourself from *Help → Run ISO 10211
  validation* or `bsaxo validate`.
- **Open**: plain JSON project files (`.bsx`), a command line for batch work and a Python API.

## Install

**Windows:** download `BSAXO-x.y.z-setup.exe` from the Releases page (built automatically
by GitHub Actions) and run it.

**From source (any OS):**

```bash
pip install -e .
bsaxo-gui            # desktop application
bsaxo validate       # ISO 10211 check
bsaxo solve examples/balcony_slab.bsx --report balcony.pdf
```

## Python API

```python
from bsaxo.model import Project, Material, BoundaryCondition
from bsaxo.analysis import analyse

p = Project(name="Wall")
p.add_material(Material("Concrete", 2.3))
p.add_material(Material("EPS", 0.035))
p.add_bc(BoundaryCondition("In", temperature=20, resistance=0.13))
p.add_bc(BoundaryCondition("Out", temperature=0, resistance=0.04))
p.add_rect("Concrete", 0, 0, 200, 1000)
p.add_rect("EPS", 200, 0, 300, 1000)
p.assign((0, 0), (0, 1000), "In", tag="Wall")
p.assign((300, 0), (300, 1000), "Out")
res = analyse(p)
print(res.tags["Wall"].u_total, res.f_rsi)
```

## Documentation

- [Architecture](docs/ARCHITECTURE.md)
- [Feature status and roadmap](docs/FEATURES.md)

## Contributing

Issues and pull requests are welcome. Please run `pytest` before submitting; the ISO 10211
tests must keep passing.

## License

MIT. BSAXO is an independent project written from scratch. It is not affiliated with, and
contains no code or assets from, any commercial thermal bridge program.
