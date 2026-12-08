"""Getting-started guide shown when Blixo starts, and the interface size setting."""
from __future__ import annotations

import os

from PySide6.QtCore import QSettings, Qt
from PySide6.QtWidgets import (QCheckBox, QDialog, QHBoxLayout, QListWidget, QPushButton, QTextBrowser,
                               QVBoxLayout)

from .. import __version__

# interface size (Qt scale factor); applied when the application starts
UI_SCALES = (0.5, 0.6, 0.7, 0.8, 0.9, 1.0, 1.15, 1.3)
DEFAULT_UI_SCALE = 0.7


def _settings() -> QSettings:
    return QSettings("Blixo", "Blixo")


def ui_scale() -> float:
    try:
        v = float(_settings().value("ui_scale", DEFAULT_UI_SCALE))
    except (TypeError, ValueError):
        v = DEFAULT_UI_SCALE
    return min(max(v, 0.4), 2.0)


def set_ui_scale(v: float):
    _settings().setValue("ui_scale", float(v))


def apply_ui_scale():
    """Set Qt's scale factor before the QApplication is created (QT_SCALE_FACTOR set by the user wins)."""
    if "QT_SCALE_FACTOR" not in os.environ:
        os.environ["QT_SCALE_FACTOR"] = f"{ui_scale():g}"


def show_at_startup() -> bool:
    return str(_settings().value("show_guide", "true")).lower() in ("true", "1")


_CSS = """
<style>
body { font-family: 'Segoe UI', sans-serif; color: #1f2937; }
h2 { color: #2563c9; margin-bottom: 4px; }
h3 { color: #1f2937; margin-top: 14px; margin-bottom: 2px; }
td, th { padding: 3px 8px; border-bottom: 1px solid #d5dae2; vertical-align: top; }
th { background: #eef1f5; text-align: left; }
.note { background: #eef4fd; border-left: 3px solid #2563c9; padding: 6px 10px; }
kbd { background: #eef1f5; border: 1px solid #c3cad5; padding: 0 4px; }
</style>
"""

TOPICS: list[tuple[str, str]] = [
    ("Welcome", f"""
<h2>Welcome to Blixo {__version__}</h2>
<p>Blixo is a 2D thermal bridge and heat transfer program for building details such as window frames,
curtain wall sections, wall junctions and balcony slabs. It calculates the temperature field and the heat
flow with the finite element method and gives you:</p>
<ul>
<li>Frame U-values <b>Uf</b> (EN ISO 10077-2), mullion, transom and joint values, panel U-values</li>
<li><b>NFRC 100</b> frame and edge-of-glass U-factors (Uframe, Uedge) with the ISO 15099 / THERM method</li>
<li>U-values, linear thermal transmittance <b>ψ</b>, L2D, temperature factor <b>fRsi</b>, minimum surface temperature</li>
<li>Temperature, isotherm, heat flux, infrared and mesh pictures</li>
<li>Printable report pages for each detail, and a complete <b>window thermal report</b> (overall Uw to
EN ISO 10077-1 or total product Ut to NFRC 100) with your letterhead, glass data sheets, elevation,
calculation sheet and improvement recommendations</li>
</ul>
<h3>The screen</h3>
<table>
<tr><th>Area</th><th>What it is for</th></tr>
<tr><td>Left: Library</td><td>Tabs Layers, Materials, Boundary, Components, Style, Documents, with Properties below</td></tr>
<tr><td>Middle: drawing</td><td>Sheets <b>Import · Model · Master-Report · Report 1 · 2 · 3 · +</b> at the bottom</td></tr>
<tr><td>Right: Toolbox</td><td>Drawing and report tools; it changes with the sheet</td></tr>
<tr><td>Status bar</td><td>Cursor position, snap, and the calculation standard of the project</td></tr>
</table>
<p class="note"><b>New to Blixo?</b> Read <b>Complete procedure: details to final report</b> (next
topic): it goes step by step from the DXF of each frame detail to the finished window thermal report PDF.</p>
<p class="note">Pick a topic on the left to read the procedures. You can open this guide again at any time from
<b>Help → Getting started guide</b> (<kbd>F1</kbd>). The interface size is under <b>View → Interface size</b>.</p>
"""),
    ("Complete procedure: details to final report", """
<h2>Complete procedure: from the frame details to the final window report</h2>
<p>This is the whole job in order. Part A is done once for every frame section of the window (head, sill,
jambs, mullion, transom, interlock…). Part B combines them into the overall U-value and the final PDF.</p>

<h3>Before you start</h3>
<ul>
<li>The DXF (or Flixo .flx) of every frame section, cut through the frame with the glass or panel.</li>
<li>The window elevation: overall width and height, column widths, row heights and opening types.</li>
<li>The glass data: make-up, Ug (EN 673) or Ucog (NFRC), and the supplier data sheet as PDF or picture.</li>
<li>The spacer type (aluminium, steel, warm edge) or its ψ value from the manufacturer.</li>
<li>Your logos and letterhead picture for the report.</li>
<li>Decide the standard: <b>EN ISO</b> (Uw, EN ISO 10077-1 with sections to EN ISO 10077-2) or
<b>NFRC 100</b> (Ut, sections with the ISO 15099 method). All sections of one report use the same one.</li>
</ul>

<h3>Part A – calculate the U-value of each frame detail (repeat for every section)</h3>
<ol>
<li><b>Start the project.</b> EN ISO: <b>File → New</b>. NFRC: <b>File → New from template → Window frames
(NFRC 100)</b>, or <b>Tools → Calculation standard → NFRC 100</b>.</li>
<li><b>Bring in the drawing.</b> <b>File → Import DXF</b> (<kbd>Ctrl+I</kbd>) and choose the template in the
same dialog, or <b>File → Open</b> for a Flixo .flx (then go straight to step 6).</li>
<li><b>Clean up the layers.</b> On the <b>Import</b> sheet hide the layers you don't need (hatches,
dimensions, text) in the Layers tab.</li>
<li><b>Convert.</b> Press <b>DXF Conversion</b>. Every closed area becomes a domain and the chambers become
unventilated air cavities. The Model sheet opens.</li>
<li><b>Glazing or panel.</b> Use <b>Insert → Glass unit…</b> (Ctrl+Shift+G). EN ISO: the insulation panel
(λ 0.035) at the glass thickness, at least 190 mm long. NFRC: keep the real glazing (glass, spacer, gas) at least 63.5 mm past the
sight line and give its materials the "Glazing" category.</li>
<li><b>Materials.</b> <b>Assign Properties</b> (<kbd>M</kbd>): pick aluminium, polyamide, EPDM, glass,
etc. in the Materials list and click the domains. Check that nothing is left as <i>Undefined material</i>.</li>
<li><b>Boundary conditions</b> (as in Flixo). Select the <b>Boundary condition</b> tool (<kbd>B</kbd>), pick a
condition in the Boundary tab and click a corner of the outline: the condition runs counter-clockwise from
that point to the next point. For a typical frame section: <i>Interior, frame</i> at the inner end of the
room-side face, <i>Symmetry/Model section</i> at the start of the cut end, <i>Exterior, frame</i> at the
outer end of the cut, and <i>Symmetry/Model section</i> again at the start of the glazing cut. <i>Interior,
frame</i> is the Window Frame type: Rsi 0.20 on the frame and on the glass/panel up to 30 mm from the frame,
Rsi 0.13 on the rest (drawn in two colours). NFRC 100: use <i>NFRC Interior, &lt;frame type&gt; + glazing</i>
(the glazing gets natural convection by itself) and <i>NFRC 100 Exterior</i>.</li>
<li><b>Check.</b> <b>Tools → Check model</b> and fix what it lists.</li>
<li><b>Calculate</b> (<kbd>F5</kbd>) and wait until the Calculation window says it is finished.</li>
<li><b>Read the U-value.</b> <b>Go to the report</b> (<kbd>F6</kbd>). On Report 3 select the U-value object
and use <b>Edit U-value…</b>: EN ISO type <b>Uf</b> (or Um / Ut / Utj for mullions, transoms and joints),
the panel side and width, and the frame width bf. NFRC: types <b>Uframe</b> and <b>Uedge</b>. Check that the
value is plausible.</li>
<li><b>Report pages of the detail.</b> Report 1 (materials table), Report 2 (isotherms and temperature
scale) and Report 3 (Uf formula) are filled in automatically. Put your logo on the <b>Master-Report</b>
once and save it as a template so every detail gets it.</li>
<li><b>Save</b> the detail as a .blx file, for example <i>W01 sill.blx</i>, in the same folder where the
window report will be. These pages go into the final report as the section pages.</li>
</ol>

<h3>Part B – prepare the full window thermal report</h3>
<ol>
<li><b>Open the report editor</b>: <b>File → Window thermal report</b> (<kbd>Ctrl+W</kbd>), then
<b>File → Save</b> it as a .bwr in the folder with the details.</li>
<li><b>Report and letterhead</b> page: choose <b>EN ISO 10077-1</b> or <b>NFRC 100</b>; fill in the title,
project, client, prepared by, date and reference; choose the cover logos (left, centre, right), the
cover background, the <b>letterhead</b> picture shown under every page and the calculation sheet
background. Keep <i>Add the Blixo pages of each frame section</i> and <i>Add the recommendations</i>
ticked.</li>
<li><b>Glass types</b> page: <b>Import data sheet PDF…</b> reads the supplier sheet (U-value, SHGC, VT,
make-up) and attaches it, <b>Add from glass library…</b> takes a unit from the library, or <b>Add glass</b>
and type the values and <b>Attach data sheet (PDF or picture)…</b>. The data sheets become the "Glass
specs" pages.</li>
<li><b>Add a window type</b>: <b>Windows → Add window type</b>. Type the name (e.g. W01), description and
system, the width and height, the column widths and row heights, and pick each pane's opening type in
the panes table (or choose your own elevation picture). Watch the preview.</li>
<li><b>Glass and spacer</b>: choose the glass type. Choose the spacer (aluminium, steel, warm edge standard,
warm edge high performance) with the frame type and glazing type, or <b>Manual</b> and type ψ. For NFRC
choose whether the edge-of-glass value comes from the Blixo sections or from the spacer.</li>
<li><b>Frame sections</b>: <b>Add section</b> for every detail of Part A. Give each a name, its
<b>Position</b> (outer frame, head, sill, jambs, vertical member, horizontal member or custom length) and
<b>Choose Blixo file…</b>. A mullion or interlock with glass on both sides counts both edges.</li>
<li><b>Import</b>: press <b>Import / recalculate from the files</b>. Blixo calculates every file and fills in
U, bf (and Uedge for NFRC); the Status column shows OK or the reason for a problem. Lengths and areas follow
from the elevation. If your CAD gives exact areas, type them in the Area column and in the area
overrides (glass area, visible glass perimeter, number of panes).</li>
<li><b>Check the result</b> shown next to the preview: frame area, mean Uf, glass area, edge, and the
overall <b>Uw</b> (or <b>Ut</b> with the IP value). Compare with your hand calculation if you like.</li>
<li><b>Recommendations</b>: Blixo writes them from the results with the estimated new U-value. Edit the
texts, untick <i>Keep in the report</i> for the ones to leave out, <b>Remove</b> them or <b>Add your own
comment</b>. After changing the window, press <b>Generate again from the results</b> (your edited texts can
be kept).</li>
<li><b>More window types</b>: repeat steps 4–9, or <b>Windows → Duplicate window type</b> and change what
differs. <b>Windows → Import / recalculate all sections</b> refreshes every window after you change a
detail file.</li>
<li><b>Preview</b> (<kbd>Ctrl+Shift+P</kbd>) page by page, then <b>Export PDF…</b> (<kbd>Ctrl+P</kbd>).</li>
</ol>

<h3>What the final PDF contains</h3>
<ol>
<li>Cover: title, project and client with your logos</li>
<li>"Glass specs" divider and the glass data sheets</li>
<li>For each window type: a title page, the calculation sheet (elevation with dimensions, frame table
with lengths, widths, areas, U and heat loss per section, glazing table, glass edge with ψ, total and
the overall Uw / Ut), and the Blixo pages of each section (materials, isotherms, Uf)</li>
<li>The recommendations to improve the U-value</li>
</ol>
<p class="note">Changed a detail later? Open it, recalculate and save it, then in the report press
<b>Import / recalculate all sections</b> and export the PDF again. The command line does the same in one
step: <kbd>blixo window-report project.bwr -o report.pdf</kbd>.</p>
"""),
    ("Quick start: frame U-value", """
<h2>Quick start: calculate a frame U-value (Uf)</h2>
<ol>
<li><b>File → Import DXF</b> (<kbd>Ctrl+I</kbd>). Pick the DXF of the section and a <b>Template</b>
(Normal, your own, or a Flixo .flt template). Units are read from the drawing.</li>
<li>On the <b>Import</b> sheet hide layers you don't need (Layers tab), then press <b>DXF Conversion</b>.
Every closed area becomes a domain; chambers inside the profile become <i>Unventilated air cavity</i>.</li>
<li><b>Assign Properties</b> (<kbd>M</kbd>): pick a material in the Materials list and click the domains.
Double-click a database material to add it to the project.</li>
<li><b>Boundary Condition</b> (<kbd>B</kbd>): pick a condition in the Boundary tab and click a corner of the
outline. Each point's condition runs counter-clockwise to the next point; one point alone covers the whole
outline. Click a point again to change its condition, right-click to delete it.</li>
<li><b>Calculate</b> (<kbd>F5</kbd>). The Calculation window shows the progress and the protocol.</li>
<li><b>Go to the report</b> (<kbd>F6</kbd>). Report 3 shows Uf = (Φ/ΔT − Up·bp)/bf with bf and bp drawn.
Use the <b>U-value…</b> tool to change the type (Uf, Um, Ut, Utj, U, Up), the panel and the frame width.</li>
<li><b>File → Save</b> (.blx). Keep this file: the window report imports it.</li>
</ol>
<p class="note">Check your model first with <b>Tools → Check model</b>. Problems such as undefined
materials or missing boundary conditions are listed with the reason.</p>
"""),
    ("Drawing and editing", """
<h2>Drawing and editing</h2>
<table>
<tr><th>Tool</th><th>Key</th><th>Use</th></tr>
<tr><td>Select</td><td>S</td><td>Select, move and edit corners</td></tr>
<tr><td>Polygon domain</td><td>P</td><td>Click the corners; type <kbd>x,y</kbd> or <kbd>@dx,dy</kbd> for exact points</td></tr>
<tr><td>Rectangular domain</td><td>R</td><td>Two corners</td></tr>
<tr><td>Elliptical domain</td><td>E</td><td>Bounding box</td></tr>
<tr><td>Fill closed area</td><td>A</td><td>Fills a closed area of lines with a domain</td></tr>
<tr><td>Assign Properties</td><td>M</td><td>Click domains to give them the current material</td></tr>
<tr><td>Air cavity</td><td>C</td><td>Mark a domain as an air cavity</td></tr>
<tr><td>Erase</td><td>X</td><td>Delete domains</td></tr>
<tr><td>Measure distance</td><td>D</td><td>Measure between two points</td></tr>
<tr><td>Boundary condition</td><td>B</td><td>Assign surface conditions along the border</td></tr>
</table>
<h3>Navigation</h3>
<p>Mouse wheel zooms around the cursor, the pressed wheel pans, double-clicking the wheel (or <kbd>F</kbd>)
zooms to fit. <b>Arrange</b> has bring to front / send to back, mirror, rotate 90° and duplicate
(<kbd>Ctrl+D</kbd>). Undo / redo with <kbd>Ctrl+Z</kbd> / <kbd>Ctrl+Y</kbd>.</p>
<h3>Files</h3>
<ul>
<li><b>.blx</b>: Blixo project (plain JSON)</li>
<li><b>.flx</b>: Flixo projects open directly (geometry, materials, cavities, boundary conditions, bf/bp); Blixo then calculates them itself</li>
<li><b>.dxf</b>: import with <b>File → Import DXF</b>, export with <b>File → Export DXF for Flixo or CAD…</b></li>
<li><b>.flt</b>: <b>File → Import Flixo templates</b> reads materials, boundary conditions and report pictures</li>
<li><b>.bwr</b>: window thermal report</li>
</ul>
"""),
    ("Materials and cavities", """
<h2>Materials and air cavities</h2>
<p>The Materials tab lists the project materials above the material database (about 70 generic materials:
concrete, masonry, insulation, timber, metals, plastics, polyamide, seals, glazing). Double-click a database
entry to add it, or create your own with conductivity λ, emissivity ε and colour. Anisotropic materials
have separate λx and λy.</p>
<h3>Air cavities</h3>
<ul>
<li><b>EN ISO 10077-2</b>: unventilated and slightly ventilated cavities get an equivalent conductivity
from the simplified method (ΔT 10 K, Tm 10 °C). The thickness d is taken along each cavity's own heat
flow direction, found from the temperature field.</li>
<li><b>NFRC 100</b>: ISO 15099 Nusselt correlations, using each cavity's own ΔT and mean temperature.</li>
</ul>
<p class="note">Use the frame materials of your system supplier where you have them (for example the
polyamide grade of the thermal break). The result is only as good as the λ values.</p>
"""),
    ("Boundary conditions", """
<h2>Boundary conditions</h2>
<p>Boundary conditions work as in Flixo, with <b>points</b> on the outline:</p>
<ol>
<li>Select the <b>Boundary condition</b> tool (<kbd>B</kbd>). The Boundary tab opens on the left.</li>
<li>Pick a condition in the Boundary tab (or in the box next to the cursor).</li>
<li>Click a corner of the outline. A small square in the condition's colour marks the point. The condition
runs <b>counter-clockwise</b> from this point to the next point on the same outline; while you move the
cursor the stretch the next click would cover is shown. One point alone covers the whole outline.</li>
<li>Pick the next condition and click the corner where it starts, and so on round the section.</li>
<li>Click an existing point to give it the selected condition; right-click a point to delete it.
Ctrl+Z undoes. When you edit the geometry the conditions follow the points.</li>
</ol>
<p>The cursor snaps to corners, material interfaces and edge midpoints. Outlines without points stay
adiabatic.</p>
<p>The Boundary tab has Flixo's folders:</p>
<table>
<tr><th>Folder</th><th>Conditions</th></tr>
<tr><td>Interior</td><td><b>Interior, frame</b> (20 °C, Window Frame type: Rsi 0.20 on the frame and on the
glass/panel up to 30 mm from the frame, Rsi 0.13 on the rest, drawn green and red); <b>Interior, normal</b>
(20 °C, Rsi 0.13). NFRC 100: <b>NFRC Interior, &lt;frame type&gt; + glazing</b> (21 °C, the frame type's
convection coefficient on the frame, ISO 15099 natural convection on the glazing surfaces automatically,
radiation on both)</td></tr>
<tr><td>Exterior</td><td><b>Exterior, frame</b> and <b>Exterior, normal</b> (0 °C, Rse 0.04); NFRC 100:
<b>NFRC 100 Exterior</b> (−18 °C, h 26 + radiation)</td></tr>
<tr><td>Special</td><td><b>Symmetry/Model section</b> (adiabatic cut), <b>Source</b> (fixed heat flux),
Adiabatic</td></tr>
<tr><td>Additional</td><td>EN ISO 6946/13788 presets, the separate frame normal/reduced conditions, the
separate NFRC frame and glazing conditions</td></tr>
</table>
<p>The reduced distance (30 mm) and the two resistances of a Window Frame condition can be edited in the
condition's properties. Switching the calculation standard moves points on <i>Interior, frame</i> /
<i>Exterior, frame</i> to the NFRC interior/exterior conditions and back.</p>
<p>A boundary condition can carry a <b>U-value tag</b> so that U and ψ are reported for that part of the
border with its projected length.</p>
"""),
    ("Calculation standards", """
<h2>Calculation standards: EN ISO 10077-2 and NFRC 100</h2>
<p>Choose per project in <b>Tools → Calculation standard</b>. The status bar shows the current one.</p>
<table>
<tr><th></th><th>DIN EN ISO 10077-2</th><th>NFRC 100 (ISO 15099 / THERM method)</th></tr>
<tr><td>Temperatures</td><td>usually 20 °C / 0 °C</td><td>21 °C / −18 °C</td></tr>
<tr><td>Surfaces</td><td>Rsi 0.13 / 0.20, Rse 0.04</td><td>convective film + radiation per surface</td></tr>
<tr><td>Glazing</td><td>insulation panel λ 0.035</td><td>the real glazing (glass, spacer, gas as equivalent solid)</td></tr>
<tr><td>Frame result</td><td>Uf = (Φ/ΔT − Up·bp)/bf</td><td>Uframe up to the sight line</td></tr>
<tr><td>Glazing result</td><td>–</td><td>Uedge over 63.5 mm of glazing next to the sight line</td></tr>
</table>
<h3>NFRC 100 procedure</h3>
<ol>
<li>Start from <b>File → New from template → Window frames (NFRC 100)</b>, or switch an existing project
in <b>Tools → Calculation standard → NFRC 100</b>. Place the boundary condition points: <i>NFRC Interior,
&lt;frame type&gt; + glazing</i> on the room side (frame and glass in one go), <i>NFRC 100 Exterior</i> outside,
<i>Symmetry/Model section</i> at the cut ends.</li>
<li>Model the real glazing, at least 63.5 mm past the sight line. Give glass and spacer materials of the
"Glazing" category so Blixo finds the sight line.</li>
<li>Calculate. The <b>U-value…</b> tool has the types <i>Uframe</i> and <i>Uedge</i>.</li>
<li>Save; the window report uses Uframe, Uedge and the frame width from this file.</li>
</ol>
<p class="note">Blixo follows the NFRC 100 method but is not NFRC-accredited software. Certified ratings
still need an accredited simulator.</p>
"""),
    ("Results and reports", """
<h2>Results and report pages</h2>
<p>After <b>Calculate</b> (<kbd>F5</kbd>) the results are: heat flow per boundary, U-values (total and
projected), L2D, ψ, fRsi, θsi,min, the error estimate and the heat balance. <b>Results → Result viewer</b>
shows temperature, isotherms, heat flux, infrared, fRsi and mesh, with the temperature under the mouse.</p>
<h3>Report pages</h3>
<ul>
<li><b>Report 1</b>: materials with the materials table. <b>Report 2</b>: isotherms and temperatures with
the colour scale. <b>Report 3</b>: the frame U-value with bf and bp.</li>
<li><b>Insert → Report object</b> or the Toolbox adds result pictures, values (U, Φ, ψ, fRsi, θsi,min),
tables, text, lines, shapes and images (logos). <b>+</b> adds a page; double-click a tab to rename it.</li>
<li><b>Master-Report</b>: logo, company name and footer shown under every page. <b>File → Save as
template</b> keeps it with your materials and boundary conditions.</li>
<li><b>File → Print</b> (<kbd>Ctrl+P</kbd>) prints or saves a PDF. <b>File → Export calculation protocol</b>
writes the numbers; <b>Export temperatures (CSV)</b> the field.</li>
</ul>
"""),
    ("Window thermal report", """
<h2>Window thermal report (EN ISO 10077-1 Uw or NFRC 100 Ut)</h2>
<p>The overall U-value of a window or door from the frame sections you calculated in Blixo, the glass and
the spacer, as a complete PDF report. Open it with <b>File → Window thermal report</b> (<kbd>Ctrl+W</kbd>).
It is saved as a <b>.bwr</b> file.</p>
<h3>Procedure</h3>
<ol>
<li><b>Calculate each frame section in Blixo first</b> (head, sill, jambs, mullion, interlock…) and save
each as a .blx. For EN ISO use the U-value (Uf) settings in the file; for NFRC calculate the file with the
NFRC 100 standard and the real glazing.</li>
<li><b>Report</b> page: choose the standard, type the title, project, client, prepared by, date and
reference, and add the cover logos, the letterhead picture (drawn on every page) and backgrounds.</li>
<li><b>Glass types</b>: name, make-up, thickness, Ug (EN 673) or Ucog (NFRC), SHGC, VT, and attach the
supplier data sheet (PDF or picture).</li>
<li><b>Window types</b> (Windows → Add): size, column widths and row heights, opening type of each pane
(or your own elevation picture), glass type and <b>spacer</b>.</li>
<li><b>Frame sections</b>: add a row per section, set its position in the window and choose its Blixo
file. Press <b>Import / recalculate</b>: Blixo calculates each file and takes over Uf and bf (or Uframe,
Uedge and bf). Lengths and areas follow from the elevation; you can type your CAD areas instead.</li>
<li>Check the live result, the <b>Recommendations</b>, then <b>File → Preview</b> and <b>Export PDF</b>.</li>
</ol>
<h3>Formulas</h3>
<p><b>EN ISO 10077-1</b>: Uw = (Σ Ag·Ug + Σ Af·Uf + Σ lg·ψg) / (Ag + Af)</p>
<p><b>NFRC 100</b>: Ut = (Σ Af·Uframe + Ae·Uedge + Acog·Ucog) / Apf, edge band 63.5 mm; also shown in
Btu/h·ft²·°F.</p>
<h3>Report contents</h3>
<p>Cover, glass specs with the data sheets, then for each window type a title page, the calculation sheet
(elevation, frame table, glass, glass edge, overall result) and the Blixo pages of each section, and at the
end the recommendations.</p>
"""),
    ("Spacer (ψ) selection", """
<h2>Spacer selection (ψg)</h2>
<p>In the window type choose the spacer material, the frame type and the glazing type. Blixo takes ψg from
the EN ISO 10077-1 tables:</p>
<table>
<tr><th>Frame type</th><th>Aluminium / steel<br>uncoated · low-e</th><th>Warm edge<br>uncoated · low-e</th></tr>
<tr><td>Wood or PVC</td><td>0.06 · 0.08</td><td>0.05 · 0.06</td></tr>
<tr><td>Metal with thermal break</td><td>0.08 · 0.11</td><td>0.06 · 0.08</td></tr>
<tr><td>Metal without thermal break</td><td>0.02 · 0.05</td><td>0.01 · 0.04</td></tr>
</table>
<p>Choose <b>Manual ψ</b> to type the value from the spacer manufacturer's certificate (for example a
ψ of 0.035 from a warm-edge data sheet, or your own calculation). For NFRC you can also take the edge
value from the Blixo sections (Uedge) instead of the spacer.</p>
"""),
    ("Glass library and data sheets", """
<h2>Glass library, glass data sheets and Insert → Glass unit</h2>
<h3>Glass library (Tools → Glass library…)</h3>
<p><b>Glass panes</b>: clear float 3–19 mm, extra clear, tinted, low-e soft and hard coat, solar control
(double and triple silver), reflective, and laminated panes (PVB and SentryGlas, 6.38 to 21.52 mm). Every
value (thickness, emissivity of each face, interlayer, VT, Tsol, manufacturer) is editable, and you can
add your own panes.</p>
<p><b>Glass units</b>: single, double and triple units built from the panes, with gaps of 6–24 mm filled with
air, argon or krypton. Blixo calculates <b>Ug after EN 673</b> and estimates <b>Ucog for NFRC 100</b>, SHGC and
VT; values you type (from the supplier) are used instead. <b>Turn pane</b> puts a pane's coating on the
other side (a low-e on face 3 is the inner pane turned). The library is saved in your user folder and kept
between versions.</p>
<h3>Spacers and air spaces</h3>
<p>The <b>Spacers and air spaces</b> tab lists the air-space spacer bars: aluminium, galvanised steel,
stainless steel, warm edge (stainless/polymer hybrid, polymer, high performance polymer), silicone foam and
TPS, each with its widths, height, model (hollow profile with walls and desiccant, or the two-box λeq of the
BF data sheet), the EN ISO 10077-1 ψ table it belongs to and an optional manufacturer ψ. Add your own
spacers (for example a product's BF data). Below are the <b>air spaces</b>: the gap widths offered in the
make-up and the gas fills (argon / krypton percentage, the rest air).</p>
<p>The spacer is chosen in each glass unit, in <b>Insert → Glass unit</b> (it is drawn into the model) and in
the window report (<b>Spacer → Library: …</b>), where its manufacturer ψ or its ψ table gives ψg.</p>
<h3>Importing a supplier data sheet (PDF)</h3>
<ol>
<li>In the glass library press <b>Import data sheet PDF…</b> (or in the window report, Glass types →
<b>Import data sheet PDF…</b>).</li>
<li>Blixo reads the U-values (EN 673 Ug, NFRC winter / summer), SHGC or g, light transmittance, shading
coefficient, thickness, panes, gap and gas from the text of the PDF. Tested with Guardian, AGC and Saudi
American Glass sheets.</li>
<li>Check the values in the window that opens, choose which U-value to use and correct anything that is
wrong, then <b>Save</b>. The PDF is attached to the glass and goes into the report under "Glass specs".</li>
</ol>
<p class="note">A scanned data sheet (a picture inside the PDF) has no text to read: type the values, the
PDF is still attached.</p>
<h3>Insert → Glass unit… (Ctrl+Shift+G)</h3>
<ol>
<li>Choose the unit (or open the library), the visible length (190 mm for EN ISO 10077-2), and the model:
<b>Real glazing</b> (panes, gas gaps as equivalent solids from EN 673 / ISO 15099, spacer and secondary seal;
for NFRC 100 and the glass edge ψ) or <b>Insulation panel</b> λ 0.035 of the unit thickness (EN ISO 10077-2
frame Uf).</li>
<li>Choose the orientation, the exterior side and the edge where the spacer is.</li>
<li>Click the position in the drawing: the corner of the exterior glass face at the spacer edge (corners
and edges snap), or type the coordinates.</li>
<li>Then assign the boundary conditions to the exposed glass faces and calculate as usual.</li>
</ol>
"""),
    ("Recommendations", """
<h2>Improvement recommendations</h2>
<p>At the end of the report Blixo proposes how to lower the calculated U-value, each with the estimated new
value:</p>
<ul>
<li>Better performance glass (lower Ug: low-e coating, argon or krypton, triple glazing)</li>
<li>Warm edge spacer instead of aluminium</li>
<li>Less frame and more glass (slimmer sections, fewer divisions)</li>
<li>More efficient thermal break: longer or better polyamide strips, foam-filled chambers</li>
</ul>
<h3>Editing</h3>
<ul>
<li>Edit any text; your edits are kept when you generate the recommendations again.</li>
<li>Untick <b>Keep in the report</b> to leave one out, or press <b>Remove</b>.</li>
<li><b>Add your own comment</b> adds a free text recommendation.</li>
<li><b>Generate again from the results</b> refreshes the estimates after you change the window.</li>
</ul>
"""),
    ("Shortcuts and command line", """
<h2>Keyboard shortcuts</h2>
<table>
<tr><th>Key</th><th>Action</th></tr>
<tr><td>Ctrl+N / Ctrl+O / Ctrl+S</td><td>New / open / save</td></tr>
<tr><td>Ctrl+I</td><td>Import DXF</td></tr>
<tr><td>Ctrl+W</td><td>Window thermal report</td></tr>
<tr><td>Ctrl+P</td><td>Print / PDF</td></tr>
<tr><td>F5 / F6</td><td>Calculate / go to the report</td></tr>
<tr><td>F</td><td>Zoom to fit</td></tr>
<tr><td>S P R E A M C X D B</td><td>Drawing tools (see Drawing and editing)</td></tr>
<tr><td>Ctrl+D, Ctrl+R</td><td>Duplicate, rotate 90°</td></tr>
<tr><td>Esc</td><td>Clear selection / back to Select</td></tr>
<tr><td>F1</td><td>This guide</td></tr>
</table>
<h2>Command line</h2>
<table>
<tr><td><kbd>blixo solve detail.blx --report detail.pdf</kbd></td><td>Calculate a detail</td></tr>
<tr><td><kbd>blixo solve detail.blx --standard nfrc100</kbd></td><td>Calculate with NFRC 100</td></tr>
<tr><td><kbd>blixo window-report project.bwr -o report.pdf</kbd></td><td>Window report PDF</td></tr>
<tr><td><kbd>blixo validate</kbd></td><td>EN ISO 10211 validation</td></tr>
</table>
<h3>Validation</h3>
<p><b>Results → Run ISO 10211 validation</b> checks the solver against EN ISO 10211 case 2 (nine reference
temperatures within 0.1 K, heat flow 9.5 W/m).</p>
"""),
]


class HelpDialog(QDialog):
    def __init__(self, parent=None, topic: int = 0):
        super().__init__(parent)
        self.setWindowTitle("Blixo – Getting started guide")
        self.resize(980, 680)
        self.topics = QListWidget()
        self.topics.setMaximumWidth(230)
        self.topics.addItems([t for t, _ in TOPICS])
        self.view = QTextBrowser()
        self.view.setOpenExternalLinks(True)
        self.topics.currentRowChanged.connect(self._show)
        body = QHBoxLayout()
        body.addWidget(self.topics)
        body.addWidget(self.view, 1)
        self.startup = QCheckBox("Show this guide when Blixo starts")
        self.startup.setChecked(show_at_startup())
        self.startup.toggled.connect(lambda v: _settings().setValue("show_guide", "true" if v else "false"))
        self.prev_btn, self.next_btn = QPushButton("◀ Previous"), QPushButton("Next ▶")
        self.prev_btn.clicked.connect(lambda: self.topics.setCurrentRow(max(0, self.topics.currentRow() - 1)))
        self.next_btn.clicked.connect(
            lambda: self.topics.setCurrentRow(min(len(TOPICS) - 1, self.topics.currentRow() + 1)))
        close = QPushButton("Close")
        close.setDefault(True)
        close.clicked.connect(self.accept)
        foot = QHBoxLayout()
        foot.addWidget(self.startup)
        foot.addStretch(1)
        foot.addWidget(self.prev_btn)
        foot.addWidget(self.next_btn)
        foot.addWidget(close)
        lay = QVBoxLayout(self)
        lay.addLayout(body, 1)
        lay.addLayout(foot)
        self.topics.setCurrentRow(topic)

    def _show(self, row: int):
        if 0 <= row < len(TOPICS):
            self.view.setHtml(_CSS + TOPICS[row][1])
            self.prev_btn.setEnabled(row > 0)
            self.next_btn.setEnabled(row < len(TOPICS) - 1)


def interface_size_menu(menu, parent):
    """Fill a menu with the interface sizes; the choice applies after a restart."""
    from PySide6.QtGui import QAction, QActionGroup
    from PySide6.QtWidgets import QMessageBox
    group = QActionGroup(menu)
    group.setExclusive(True)
    current = ui_scale()
    for s in UI_SCALES:
        a = QAction(f"{round(s * 100)} %" + ("  (default)" if s == DEFAULT_UI_SCALE else ""), menu)
        a.setCheckable(True)
        a.setChecked(abs(s - current) < 1e-6)
        group.addAction(a)
        menu.addAction(a)

        def choose(_=False, s=s):
            set_ui_scale(s)
            r = QMessageBox.question(parent, "Interface size",
                                     f"The interface size is set to {round(s * 100)} %.\n"
                                     "It applies when Blixo starts. Restart Blixo now?")
            if r == QMessageBox.Yes:
                restart(parent)
        a.triggered.connect(choose)


def restart(window):
    import sys
    from PySide6.QtCore import QProcess
    from PySide6.QtWidgets import QApplication
    if window is not None and not window.close():
        return
    os.environ.pop("QT_SCALE_FACTOR", None)
    if getattr(sys, "frozen", False):
        QProcess.startDetached(sys.executable, sys.argv[1:])
    else:
        QProcess.startDetached(sys.executable, ["-m", "blixo.gui.app"])
    QApplication.quit()
