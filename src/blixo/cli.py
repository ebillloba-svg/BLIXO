"""Command line interface: `blixo solve project.blx --report report.pdf`."""
from __future__ import annotations

import argparse
import json
import sys

from . import __version__


def _summary(project, res) -> dict:
    out = {
        "project": project.name,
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
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="blixo", description="Blixo thermal bridge analysis")
    ap.add_argument("--version", action="version", version=f"Blixo {__version__}")
    sub = ap.add_subparsers(dest="cmd")
    s = sub.add_parser("solve", help="Analyse a project file")
    s.add_argument("project")
    s.add_argument("--report", help="Write a PDF report")
    s.add_argument("--json", help="Write results as JSON")
    s.add_argument("--point", action="append", default=[], metavar="X,Y",
                   help="Print the temperature at a point (mm)")
    v = sub.add_parser("validate", help="Run the ISO 10211 validation cases")
    v.add_argument("--report", help="Write a PDF report of case 2")
    sub.add_parser("gui", help="Start the desktop application")
    args = ap.parse_args(argv)

    if args.cmd in (None, "gui"):
        from .gui.app import run
        return run()

    from .analysis import analyse
    if args.cmd == "solve":
        from .model import Project
        project = Project.load(args.project)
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
