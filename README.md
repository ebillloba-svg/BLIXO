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
  undo/redo. DXF import and export. The mouse wheel zooms around the cursor, the pressed wheel pans,
  and double-clicking the wheel zooms to the whole drawing (or the whole report page).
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
- **Two calculation standards**: DIN EN ISO 10077-2 (default) and **NFRC 100** (the ISO 15099 /
  THERM method) for the North American market, chosen per project. See
  [Calculation standards](#calculation-standards).
- **Window thermal report** (EN ISO 10077-1 Uw or NFRC 100 Ut): the whole window from your Blixo frame
  details, the glass and the spacer, as a complete PDF report. See [Window thermal report](#window-thermal-report).
- **Glass library**: panes in the usual thicknesses (clear, extra clear, tinted, low-e, solar control,
  laminated PVB / SentryGlas), single, double and triple units with air, argon or krypton, Ug after EN 673 and
  an NFRC 100 Ucog estimate, all editable. Supplier data sheet PDFs are read (U, SHGC / g, VT, make-up) and
  **Insert → Glass unit** puts a unit into the model as real glazing (panes, gas, spacer, seal) or as the
  EN ISO 10077-2 panel.
- **Open**: plain JSON project files (`.blx`), a command line for batch work and a Python API.

## Workflow

The screen has the library on the left (Layers, Materials, Boundary, Components, Style, Documents) with
Properties below it, the drawing in the middle with the sheets **Import · Model · Master-Report ·
Report 1 · Report 2 · Report 3 · +** underneath, and the **Toolbox** on the right. The Toolbox changes
with the sheet.

1. **Open a drawing.** Use **File → Import DXF** (Ctrl+I) or **Open**, pick the DXF and choose the
   **Template** in the same dialog (Normal, your own, or a Flixo .flt template). **Browse…** picks a
   template file from anywhere. Units are read from the drawing.
2. **Import sheet.** The drawing is shown with a bar on top that has the buttons **Materials · Model ·
   DXF Conversion**. You can hide layers you don't need in the Layers tab.
3. **DXF Conversion** (one click). Every closed area becomes a domain. If the template's layer table
   maps a layer to a material, that layer's areas get it. Every other area, and every chamber inside a
   profile, becomes *Unventilated air cavity*. The Model sheet then opens with **Assign Properties**.
4. **Assign Properties.** Pick a material in the Materials list (project materials above the material
   database; double-click a database entry to add it) and click the domains. The box next to the cursor
   shows the current material, and you can change it there. Esc clears the selection; a second Esc
   goes back to the Select tool.
5. **Boundary Condition** (as in Flixo). Pick a condition in the Boundary tab (folders Interior,
   Exterior, Special, Additional) and click a corner of the outline: a small square marks the point and
   the condition runs **counter-clockwise** from it to the next point on the same outline (one point
   alone covers the whole outline). While you move, the stretch the next click covers is previewed.
   Click a point again to change its condition, right-click to delete it. Typical frame section:
   *Interior, frame* on the room side, *Symmetry/Model section* at the cut ends, *Exterior, frame*
   outside. *Interior, frame* is Flixo's Window Frame type: Rsi 0.20 on the frame and on the
   glazing/panel up to 30 mm from the frame, Rsi 0.13 on the rest (drawn in two colours). The cursor
   snaps to corners, material interfaces and edge midpoints. Outlines without points stay adiabatic,
   and the conditions follow the points when the geometry changes.
6. **Calculate** (F5 or ▶). The Calculation window shows the status, the time, the progress and a
   protocol, and has a Stop button. You stay on the Model sheet. Each air cavity takes its thickness d
   along its own heat flow direction (EN ISO 10077-2), found from the temperature field.
7. **Report pages.** Report 1 shows the materials with a materials table (λ, ε, area). Report 2 shows the
   isotherms and the temperature field with a colour scale and the key figures. Report 3 shows the
   **frame U-value Uf** (EN ISO 10077-2), Uf = (Φ/ΔT − Up·bp)/bf, with Up (1D through the panel), bp and
   bf drawn as dimensions. The **U-value…** tool in the Toolbox opens one dialog, as in Flixo: the
   **Type** drop-down (Uf frame, Um mullion, Ut transom, Utj transom/mullion joint with 2 constructions,
   U of one construction, Up panel), the panel position (automatic, left/below or right/above the frame),
   the frame width (max. of projections or an entered value), the panel and its width, the panel
   U-value (calculated 1D or entered), the frame materials and whether to show the formula or the value.
   The result is shown live, and inputs that do not fit the model (no panel on the chosen side, a panel
   width longer than the panel, the panel ticked as a frame material, a negative result and so on) are
   refused with the reason instead of giving a number. Each U-value object keeps its own settings;
   select it and use **Edit U-value…** in Properties to change them. **Results → Frame materials…**
   opens the same dialog for the project's default. A frame between two panels (a mullion, a T-profile or an interlock) counts both
   panel widths. You can drag and resize every object, and delete it with Del. The Toolbox
   inserts result objects, values (U, Φ, ψ, fRsi, θsi,min), tables, text, lines, rectangles, ellipses and
   images. Properties switches a result object's layers (materials, temperature field, isotherms,
   boundary conditions, mesh, frame dimensions, legend). **+** adds a page, and double-clicking a page
   tab renames it.
8. **Master-Report.** What you put on the master page (for example your logo, company name and footer)
   appears under every report page. **File → Save as template** keeps it, together with the materials,
   boundary conditions, layer table and report pages, for the next project.
9. **Print** (Ctrl+P). Choose the active report, the entire document or the master report, and print or
   save a PDF.
10. **Results → Result viewer** has all the result plots (temperature, isotherms, heat flux, infrared,
    fRsi, mesh), with temperatures shown under the mouse pointer.

**Flixo projects (.flx)**: **File → Open** opens a Flixo project: its domains with their materials, the
air cavities, the boundary conditions and the frame widths bf and bp of its Uf formula. Blixo then
calculates the model itself; the mesh and results in the .flx are not used, and the file is saved as a
new Blixo project. The other way round, **File → Export DXF for Flixo or CAD…** writes the model with one
layer per material, named and coloured like the material, and the boundary conditions as lines on
"BC …" layers, for Flixo's DXF import and its layer table. Blixo does not write .flx files.

**Flixo templates (.flt)**: **File → Import Flixo templates (.flt)…** reads the materials (conductivity,
colour), boundary conditions (temperature, surface resistance) and the pictures on the report pages
(logo, watermark) from your own .flt files and saves them as Blixo templates. A .flt file in a template folder, or one picked with **Browse…**, also works
directly. **File → Template folders…** adds a shared folder (for example an office network drive) whose
templates are always listed.

## Calculation standards

**Tools → Calculation standard** (or the Calculation settings) chooses the standard for the project. The
status bar shows the current one and it is saved in the .blx file.

| | DIN EN ISO 10077-2 (default) | NFRC 100 (ISO 15099 / THERM method) |
|---|---|---|
| Temperatures | from the conditions you assign (usually 20 °C / 0 °C) | 21 °C inside, −18 °C outside |
| Surfaces | combined resistances Rsi 0.13 / 0.20, Rse 0.04 | convective film coefficient + radiation, per surface |
| Exterior | Rse 0.04 | hc 26 W/m²K (5.5 m/s wind) + radiation to −18 °C |
| Interior frame | Rsi 0.13, 0.20 in corners | hc 3.29 aluminium, 3.12 thermally improved, 3.00 thermally broken, 2.44 wood/vinyl, + radiation |
| Interior glazing | Rsi 0.13 | ISO 15099 natural convection on a 1 m surface + radiation |
| Air cavities | EN ISO 10077-2 simplified method (ΔT 10 K, Tm 10 °C) | ISO 15099 Nusselt correlations with each cavity's own ΔT and mean temperature from the temperature field |
| Glazing | insulation panel λ 0.035 in place of the glazing | the real glazing (glass, spacer, gas fill as an equivalent solid) |
| Frame result | Uf = (Φ/ΔT − Up·bp)/bf | **Uframe** = Φframe/(ΔT·bframe) over the interior frame surface up to the sight line |
| Glazing result | – | **Uedge** = Φedge/(ΔT·63.5 mm) over the 63.5 mm (2.5 in) of glazing next to the sight line |

Switching to NFRC adds the NFRC 100 boundary conditions to the Boundary tab and moves points on
*Interior, frame* / *Exterior, frame* to *NFRC Interior, aluminium frame + glazing* / *NFRC 100 Exterior*.
The NFRC interior conditions (one per frame type) give the frame surfaces the frame type's convection
coefficient and the glazing surfaces ISO 15099 natural convection automatically, both with radiation; the template **Window frames (NFRC 100)** starts a
project with them. Radiation is linearised per surface from the surface temperature and the emissivity
of the material at the surface, so it is recalculated until the temperatures settle. Blixo finds the
sight line itself: the interior surface is frame up to where it meets the glazing materials (the
"Glazing" category, or the materials chosen in the project's NFRC settings), and a mullion or meeting
rail gets an edge-of-glass band on each side. The glazing must reach at least 63.5 mm past the sight
line. The **U-value…** tool has the types *Uframe* and *Uedge*, and the results, the report and
`blixo solve` (with `--standard nfrc100` to override the file) list both.

Blixo follows the NFRC 100 method but is not NFRC-accredited software; certified ratings still need
THERM/WINDOW and an accredited simulator. Two simplifications to know: radiation goes to black
surroundings at the air temperature (THERM uses a gray-body enclosure model with view factors, so deep
recesses lose slightly more heat in Blixo), and the centre-of-glass U-factor and the total product
U-factor are not calculated yet.

## Window thermal report

**File → Window thermal report** (Ctrl+W) opens the report editor for the overall U-value of windows and
doors, to **EN ISO 10077-1** (Uw) or **NFRC 100** (Ut, total product U-factor). It is saved as a `.bwr` file.

1. **Report and letterhead**: standard, title, project, client, prepared by, date, reference, the cover
   logos (left, centre, right), a cover background, a **letterhead** picture drawn under every page (your
   logos and watermark) and an optional background for the calculation sheets.
2. **Glass types**: name, make-up, thickness, the centre-of-glass U-value (Ug after EN 673 or Ucog after
   NFRC 100), SHGC, VT and the supplier's **data sheet** (PDF or picture), which goes into the report under
   "Glass specs".
3. **Window types**: name, description, system, width and height, column widths and row heights, and the
   opening type of each pane (fixed, sliding, casement, door, top hung, tilt & turn) for the elevation, or
   your own elevation picture. Choose the glass type and the **spacer**: aluminium, steel, warm edge
   standard, warm edge high performance or a manual ψ. The table values come from EN ISO 10077-1 by frame
   type (metal with/without thermal break, wood/PVC) and glazing type (low-e or uncoated).
4. **Frame sections**: each section gets a position in the window (outer frame, head, sill, jambs,
   vertical members such as mullions and interlocks, horizontal members such as transoms, or another
   length) and its **Blixo detail file** (.blx, or a Flixo .flx). **Import / recalculate** calculates the
   files and takes over Uf and bf (EN ISO, from the U-value settings saved in the file) or Uframe, Uedge
   and bf (NFRC 100, from a section calculated with the NFRC standard and the real glazing). The area is
   length × bf from the elevation, or type your CAD area; glass area, visible glass perimeter and number of
   panes can be typed in too. The result updates while you type.
5. **Recommendations**: Blixo proposes improvements from the results (better glass, warm edge spacer, less
   frame and more glass, better thermal break / polyamide) with the estimated new U-value of each. Edit
   the texts, untick the ones to leave out, remove them or add your own comments.
6. **Preview** and **Export PDF**: cover, glass specs with the data sheets, and per window type a title
   page, the calculation sheet (elevation, frame sections, glass, edge, overall U-value, and for NFRC the IP
   value) and the Blixo pages of each section (materials, isotherms, Uf), then the recommendations.

From the command line: `blixo window-report project.bwr -o report.pdf`.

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
