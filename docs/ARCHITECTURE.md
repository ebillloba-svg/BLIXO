# Architecture

Blixo is a Python package with a GUI-independent core, so the same engine drives the
desktop app, the command line and scripts.

```
src/blixo/
  model.py        Project, Material, BoundaryCondition, Region, BCAssignment (JSON .blx)
  library.py      built-in generic materials and boundary conditions
  cavity.py       cavity conductivity (EN ISO 10077-2 and ISO 15099), air properties, NFRC surface h
  standards.py    calculation standards (DIN EN ISO 10077-2, NFRC 100) and the NFRC boundary conditions
  frame.py        Uf / Um / Ut / Utj / U / Up (EN ISO 10077-2, EN ISO 12631) and the U-value tool types
  nfrc.py         NFRC 100 frame and edge-of-glass U-factors from the interior surface heat flow
  window.py       whole-window report (.bwr): Uw (EN ISO 10077-1) / Ut (NFRC 100), spacer ψg tables,
                  frame sections imported from .blx/.flx, improvement suggestions
  geometry.py     region clipping (later regions on top), PSLG noding, outer boundary pieces
  mesh.py         conforming Delaunay mesher, quality refinement, adaptive refinement
  solver.py       P1 finite elements, Robin / Dirichlet / flux conditions, ZZ error estimator
  analysis.py     adaptive solve loop, heat flows, U, L2D, psi, fRsi, probing
  plotting.py     matplotlib result views
  report.py       PDF report
  dxf_import.py   DXF import/export (ezdxf)
  validation.py   ISO 10211 case 2 and an analytical case
  examples.py     example projects
  cli.py          `blixo solve | validate | gui`
  gui/            PySide6 desktop application (canvas, dialogs, results, main window);
                  window_report.py is the window report editor, window_pdf.py its PDF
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
   Conditions with radiation or natural convection (NFRC 100) get a coefficient per edge that
   depends on the surface temperature; each pass repeats the solve until the temperatures change
   by less than 10⁻⁵ K. With NFRC 100 the cavity conductivities follow each cavity's ΔT and mean
   temperature, updated between passes like the cavity heat-flow directions.
5. **Post-process**: heat flow through each edge is integrated consistently with the
   discrete system, so the heat balance closes to machine precision.

## Key formulas

- U-value of a tag: `U = |Q| / (ΔT · L)` for the total and projected lengths.
- Thermal coupling coefficient: `L2D = Q / ΔT`.
- Linear thermal transmittance: `ψ = L2D − Σ Uᵢ·lᵢ` (references entered in the ψ panel,
  with a layer-based U-value calculator).
- Temperature factor: `fRsi = (θsi,min − θe) / (θi − θe)`.
- NFRC 100: `Uframe = Φframe / (ΔT · bframe)`, `Uedge = Φedge / (ΔT · 63.5 mm)`, with the heat flows
  taken over the interior surface up to the sight line and over the 63.5 mm band beyond it.

## Window report

- EN ISO 10077-1: `Uw = (Σ Ag·Ug + Σ Af·Uf + Σ lg·ψg) / (Σ Ag + Σ Af)`.
- NFRC 100: `Ut = (Σ Af·Uframe + Ae·Uedge + Acog·Ucog) / Apf`, `Ae = e·lg − 4e²` per pane with e = 63.5 mm;
  Uedge is the length-weighted Uedge of the sections, or `Ucog + ψ/e` from the spacer.
- Frame areas: length of each section's position in the elevation × bf (or an entered CAD area);
  glass area = window area − frame area; visible glass perimeter from the pane grid.

## Windows installer

`packaging/blixo.spec` freezes the app with PyInstaller; `packaging/installer.iss` wraps it
with Inno Setup (Start menu, desktop icon, `.blx` file association). The
`windows-installer` GitHub Actions workflow validates the solver, builds, smoke-tests the
frozen executable and uploads the installer; tagging `vX.Y.Z` publishes a release.

## Dependencies

All permissively licensed: NumPy, SciPy, Shapely, Matplotlib, ezdxf (BSD/MIT/PSF) and
PySide6 (LGPL, dynamically linked).
