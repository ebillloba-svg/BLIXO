# Architecture

BSAXO is a Python package with a GUI-independent core, so the same engine drives the
desktop app, the command line and scripts.

```
src/bsaxo/
  model.py        Project, Material, BoundaryCondition, Region, BCAssignment (JSON .bsx)
  library.py      built-in generic materials and boundary conditions
  cavity.py       equivalent conductivity of unventilated / slightly ventilated cavities
  geometry.py     region clipping (later regions on top), PSLG noding, outer boundary pieces
  mesh.py         conforming Delaunay mesher, quality refinement, adaptive refinement
  solver.py       P1 finite elements, Robin / Dirichlet / flux conditions, ZZ error estimator
  analysis.py     adaptive solve loop, heat flows, U, L2D, psi, fRsi, probing
  plotting.py     matplotlib result views
  report.py       PDF report
  dxf_import.py   DXF import/export (ezdxf)
  validation.py   ISO 10211 case 2 and an analytical case
  examples.py     example projects
  cli.py          `bsaxo solve | validate | gui`
  gui/            PySide6 desktop application (canvas, dialogs, results, main window)
```

## Calculation pipeline

1. **Geometry**: region polygons are clipped so later regions sit on top of earlier ones.
   All outlines and interfaces are noded together into a planar straight line graph.
   Boundary-condition endpoints are inserted as vertices.
2. **Mesh**: subsegments are split until no vertex encroaches a segment's diametral
   circle, so the Delaunay triangulation (Qhull) contains every interface. Poor or large
   triangles get their circumcentre inserted (Ruppert-style) with a minimum angle target
   (25° by default).
3. **Solve**: element conductivity matrices (isotropic or anisotropic) and boundary terms
   are assembled into a sparse system and solved directly (SciPy).
4. **Adapt**: a Zienkiewicz-Zhu flux recovery per region estimates the error per element.
   Elements holding half of the error are refined (Dörfler marking) until the heat flow
   changes by less than the tolerance (0.1% by default) and the estimated error is below 5%.
5. **Post-process**: heat flow through each edge is integrated consistently with the
   discrete system, so the heat balance closes to machine precision.

## Key formulas

- U-value of a tag: `U = |Q| / (ΔT · L)` for the total and projected lengths.
- Thermal coupling coefficient: `L2D = Q / ΔT`.
- Linear thermal transmittance: `ψ = L2D − Σ Uᵢ·lᵢ` (references entered in the ψ panel,
  with a layer-based U-value calculator).
- Temperature factor: `fRsi = (θsi,min − θe) / (θi − θe)`.

## Windows installer

`packaging/bsaxo.spec` freezes the app with PyInstaller; `packaging/installer.iss` wraps it
with Inno Setup (Start menu, desktop icon, `.bsx` file association). The
`windows-installer` GitHub Actions workflow validates the solver, builds, smoke-tests the
frozen executable and uploads the installer; tagging `vX.Y.Z` publishes a release.

## Dependencies

All permissively licensed: NumPy, SciPy, Shapely, Matplotlib, ezdxf (BSD/MIT/PSF) and
PySide6 (LGPL, dynamically linked).
