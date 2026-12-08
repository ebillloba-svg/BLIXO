# Feature status and roadmap

Comparison against the capabilities that commercial and free 2D thermal bridge tools
commonly offer, based on their public documentation.

| Area | Capability | Blixo 0.2 |
|---|---|---|
| Drawing | Rectangles, polygons, snapping, typed coordinates | ✅ |
| Drawing | Corner editing, move, duplicate, draw order, undo/redo | ✅ |
| Drawing | DXF import / export | ✅ |
| Drawing | Arcs and circles as native shapes | ⏳ (DXF arcs are flattened on import) |
| Drawing | Dimensions, annotations, background image tracing | ⏳ |
| Drawing | DWG import | ⏳ |
| Materials | Generic library, custom materials, anisotropy | ✅ |
| Materials | Unventilated / slightly ventilated cavities (ISO 10077-2 style) | ✅ |
| Materials | Radiation enclosure model with view factors | ⏳ |
| Materials | Manufacturer libraries, import/export of libraries | ⏳ (JSON loader in API) |
| Boundaries | ISO 6946 / 10077-2 / 13788 presets, fixed T, flux, adiabatic | ✅ |
| Boundaries | U-value tags with projected lengths | ✅ |
| Boundaries | Flixo point method: condition runs counter-clockwise to the next point; folders Interior/Exterior/Special/Additional | ✅ |
| Boundaries | Window Frame type (Rsi 0.20 on frame and 30 mm of glazing, 0.13 elsewhere) | ✅ |
| Boundaries | NFRC 100 interior per frame type with automatic natural convection on glazing | ✅ |
| Boundaries | NFRC 100 film coefficients with per-surface radiation, ISO 15099 natural convection | ✅ |
| Standards | DIN EN ISO 10077-2 and NFRC 100 (ISO 15099 / THERM method), per project | ✅ |
| Materials | ISO 15099 frame cavities with each cavity's own ΔT and mean temperature | ✅ |
| Results | NFRC frame and edge-of-glass U-factors (automatic sight line) | ✅ |
| Results | NFRC total product U-factor Ut (frame, edge-of-glass, centre-of-glass area weighting) | ✅ (window report) |
| Results | Whole-window Uw (EN ISO 10077-1) from Blixo frame sections, glass and spacer ψg | ✅ (window report) |
| Materials | Glass library (panes, units, gases), EN 673 Ug, NFRC Ucog estimate, data sheet PDF import | ✅ |
| Drawing | Insert glass unit (real glazing with spacer and seal, or EN ISO panel) | ✅ |
| Output | Window thermal report PDF with glass data sheets, elevation, calculation sheet, section pages and editable recommendations | ✅ |
| Solver | Quality mesh, adaptive refinement, error estimate | ✅ |
| Solver | Validated against ISO 10211 case 2 | ✅ |
| Solver | ISO 10077-2 Annex D frame cases, ISO 10211 3D cases | ⏳ |
| Solver | Transient (time dependent) heat flow | ⏳ |
| Solver | Multiple load cases in one project | ⏳ |
| Results | Temperature, isotherms, heat flux, infrared, f-factor, mesh | ✅ |
| Results | U, L2D, ψ, fRsi, θsi,min, heat balance | ✅ |
| Results | Probe temperatures by hovering | ✅ |
| Results | Frame Uf / glazing ψg workflow (ISO 10077-2 panel substitution) | ⏳ |
| Results | Condensation / mould risk with humidity (ISO 13788) | ⏳ |
| Output | PDF report, CSV temperatures | ✅ |
| Output | Customisable report templates, Word export | ⏳ |
| Platform | Windows installer, file association | ✅ |
| Platform | Command line, Python API, open JSON format | ✅ |
| Platform | Translations | ⏳ |

## Next milestones

1. **0.2 – Windows and frames**: ISO 10077-2 frame validation cases, Uf calculation with
   calibration panel, glazing spacer library, radiation in cavities.
2. **0.3 – Productivity**: arcs, dimensions, layers, background image tracing, material
   library manager, thermal bridge catalogue templates.
3. **0.4 – Moisture and transient**: ISO 13788 surface humidity checks and transient
   conduction.
