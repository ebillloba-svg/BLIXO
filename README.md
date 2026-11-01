# Blixo

**Open-source 2D thermal bridge and heat transfer analysis.**

Blixo calculates steady-state heat flow through building details such as wall junctions,
balcony slabs, window frames and fixings. It gives you U-values, linear thermal
transmittances (ψ), the temperature factor fRsi and the minimum surface temperature,
with temperature, isotherm, heat-flux and infrared-style plots and a PDF report.

![Blixo](docs/screenshot.png)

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
  validation* or `blixo validate`.
- **Open**: plain JSON project files (`.blx`), a command line for batch work and a Python API.

## Working with manufacturer drawings (DXF)

1. **File → Import DXF** (Ctrl+I). Pick the drawing and a **template** in the same dialog
   (Normal, Empty Template, Window frames, Walls and junctions, or your own). Units are
   read from the drawing, or chosen in the dialog.
2. The drawing opens on the **Import** sheet. Block references are exploded, text and
   dimensions are ignored. Hide layers you don't need in the **Layers** tab.
3. **Convert to model** turns every closed area into a region: profile walls become solid
   (by the template's layer table, else *Undefined material*), chambers become
   *Unventilated air cavity*. Or, on the **Model** sheet, use the **fill tool** (A) to click
   closed areas one by one.
4. Paint the remaining red *Undefined material* regions with the **paint tool** (M), set
   boundary conditions with the **boundary tool** (B) and press **F5**.
5. **File → Save as template** stores your materials, boundary conditions and layer table
   for the next project. Saved templates appear in the Template list of the Import and Open
   dialogs and under **File → New from template**. **Browse…** in those dialogs picks a template
   file from anywhere, and **File → Template folders…** adds a shared folder (for example an
   office network drive) whose templates are always listed.
6. **Flixo templates (.flt)**: **File → Import Flixo templates (.flt)…** reads the materials
   (conductivity, colour) and boundary conditions (temperature, surface resistance) from your
   own .flt files and saves them as Blixo templates. A .flt file in a template folder, or picked
   with **Browse…**, also works directly. Drawings, reports and other content in the file are
   not read.

The Model screen has the project materials (Default and Additional) above the material
database on the left (double-click a database entry to add it), and a **Toolbox** on the right
with the tools (select, assign material, fill, erase, measure distance), objects (rectangle,
ellipse, polygon, air cavity, boundary condition), the workflow steps and recent documents.

## Install

**Windows:** download `Blixo-x.y.z-setup.exe` from the Releases page (built automatically
by GitHub Actions) and run it.

**From source (any OS):**

```bash
pip install -e .
blixo-gui            # desktop application
blixo validate       # ISO 10211 check
blixo solve examples/balcony_slab.blx --report balcony.pdf
```

## Python API

```python
from blixo.model import Project, Material, BoundaryCondition
from blixo.analysis import analyse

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

MIT. Blixo is an independent project written from scratch. It is not affiliated with, and
contains no code or assets from, any commercial thermal bridge program.
