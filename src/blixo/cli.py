"""Command line interface: `blixo solve project.blx --report report.pdf`."""
from __future__ import annotations

import argparse
import json
import sys

from . import __version__


def _summary(project, res) -> dict:
    out = {
        "project": project.name,
        "standard": project.standard,
        "heat_in_W_per_m": res.heat_in,
        "heat_out_W_per_m": res.heat_out,
        "delta_t_K": res.delta_t,
        "L2D_W_per_mK": res.l2d,
        "psi_W_per_mK": res.psi,
        "f_Rsi": res.f_rsi,
        "t_si_min_C": res.t_si_min,
        "error_estimate": res.error_estimate,
        "nodes": res.mesh.n_nodes,
        "u_values": {k: {"total": t.u_total, "projected_x": t.u_x, "projected_y": t.u_y}
                     for k, t in res.tags.items()},
        "boundaries": {k: {"heat_flow_W_per_m": b.heat_flow, "t_min_C": b.t_min, "t_max_C": b.t_max}
                       for k, b in res.boundaries.items()},
        "warnings": res.warnings,
    }
    from .standards import NFRC100
    if project.standard == NFRC100:
        from .nfrc import nfrc_u_factors
        n = nfrc_u_factors(project, res)
        if n is not None:
            out["nfrc"] = {"u_frame_W_per_m2K": n.u_frame, "u_edge_W_per_m2K": n.u_edge if n.sides else None,
                           "frame_width_mm": n.b_frame, "edge_of_glass_mm": n.edge, "edge_bands": n.sides,
                           "sight_lines_mm": n.sight_lines, "glazing": n.glazing, "error": n.error}
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="blixo", description="Blixo thermal bridge analysis")
    ap.add_argument("--version", action="version", version=f"Blixo {__version__}")
    sub = ap.add_subparsers(dest="cmd")
    s = sub.add_parser("solve", help="Analyse a project file")
    s.add_argument("project")
    s.add_argument("--report", help="Write a PDF report")
    s.add_argument("--json", help="Write results as JSON")
    s.add_argument("--standard", choices=["iso10077", "nfrc100"],
                   help="Calculate to DIN EN ISO 10077-2 (iso10077) or NFRC 100 (nfrc100) instead of the "
                        "standard saved in the project")
    s.add_argument("--point", action="append", default=[], metavar="X,Y",
                   help="Print the temperature at a point (mm)")
    v = sub.add_parser("validate", help="Run the ISO 10211 validation cases")
    v.add_argument("--report", help="Write a PDF report of case 2")
    sub.add_parser("gui", help="Start the desktop application")
    w = sub.add_parser("window-report", help="Calculate a window report (.bwr) and write its PDF")
    w.add_argument("report", help="Window report file (.bwr)")
    w.add_argument("-o", "--pdf", help="Write the PDF report here")
    w.add_argument("--save", action="store_true", help="Save the recalculated section values into the .bwr")
    args = ap.parse_args(argv)

    if args.cmd in (None, "gui"):
        from .gui.app import run
        return run()

    from .analysis import analyse
    if args.cmd == "solve":
        from .model import Project
        project = Project.load(args.project)
        if args.standard:
            from .standards import apply_standard
            apply_standard(project, args.standard)
        res = analyse(project, progress=lambda m, f: print(f"[{f:4.0%}] {m}", file=sys.stderr))
        summary = _summary(project, res)
        for pt in args.point:
            x, y = map(float, pt.split(","))
            summary.setdefault("points", {})[pt] = res.temperature_at(x, y)
        print(json.dumps(summary, indent=2))
        if args.json:
            with open(args.json, "w", encoding="utf-8") as fh:
                json.dump(summary, fh, indent=2)
        if args.report:
            from .report import write_report
            write_report(project, res, args.report)
        return 0

    if args.cmd == "window-report":
        return _window_report(args)

    if args.cmd == "validate":
        from .validation import ISO10211_CASE2_HEAT_FLOW, ISO10211_CASE2_POINTS, iso10211_case2
        project = iso10211_case2()
        res = analyse(project)
        ok = True
        print("ISO 10211 case 2 (tolerance 0.1 K)")
        for name, (x, y, ref) in sorted(ISO10211_CASE2_POINTS.items()):
            t = res.temperature_at(x, y)
            good = abs(t - ref) <= 0.1
            ok &= good
            print(f"  {name}: {t:7.3f} °C  reference {ref:5.1f}  {'OK' if good else 'FAIL'}")
        good = abs(res.heat_in - ISO10211_CASE2_HEAT_FLOW) <= 0.1
        ok &= good
        print(f"  Heat flow: {res.heat_in:.3f} W/m  reference {ISO10211_CASE2_HEAT_FLOW}  {'OK' if good else 'FAIL'}")
        if args.report:
            from .report import write_report
            write_report(project, res, args.report)
        print("PASSED" if ok else "FAILED")
        return 0 if ok else 1
    return 0


def _window_report(args) -> int:
    from . import window as wr
    rep = wr.load(args.report)
    std = wr.STANDARD_LABELS[rep.get("standard", wr.ISO10077)]
    print(f"{rep.get('title', '')} – {rep.get('project', '')} ({std})")
    for w in rep["windows"]:
        for s, msg in wr.import_sections(rep, w):
            print(f"  {w.get('name')}: {s.get('name')}: U {wr.fmt(s.get('u_frame'))}, bf {wr.fmt(s.get('bf'), 1)} mm"
                  + (f"  ({msg})" if msg else ""))
        r = wr.calculate(rep, w)
        sym = "Ut" if rep.get("standard") == wr.NFRC100 else "Uw"
        print(f"  {w.get('name')}: {sym} = {wr.fmt(r['u_window'], 2)} W/(m²K)"
              + (f" = {wr.fmt(r['u_window_ip'], 2)} Btu/(h·ft²·°F)" if sym == "Ut" else ""))
        for x in r["warnings"]:
            print(f"    check: {x}")
    if args.save:
        wr.save(rep, args.report)
    if args.pdf:
        import os
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication
        _app = QApplication.instance() or QApplication([])
        from .gui.window_pdf import write_pdf
        for e in write_pdf(rep, args.pdf):
            print(f"  missing pages: {e}")
        print(f"Wrote {args.pdf}")
    return 0
