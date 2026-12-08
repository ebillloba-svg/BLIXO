"""PDF calculation report."""
from __future__ import annotations

import datetime as _dt

import matplotlib

matplotlib.use("Agg", force=False)
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.backends.backend_pdf import PdfPages  # noqa: E402

from . import __version__  # noqa: E402
from .plotting import plot  # noqa: E402

A4 = (8.27, 11.69)


def key_figures(project, res) -> list:
    from .standards import NFRC100, label
    rows = [
        ("Calculation standard", label(getattr(res, "standard", project.standard))),
        ("Heat flow in", f"{res.heat_in:.4f} W/m"),
        ("Heat flow out", f"{-res.heat_out:.4f} W/m"),
        ("Temperature difference ΔT", f"{res.delta_t:.2f} K"),
        ("Thermal coupling coefficient L2D", f"{res.l2d:.5f} W/(m·K)"),
    ]
    if res.psi is not None:
        rows.append(("Linear thermal transmittance ψ", f"{res.psi:.4f} W/(m·K)"))
    if res.t_si_min is not None:
        rows.append(("Minimum interior surface temperature θsi,min", f"{res.t_si_min:.2f} °C"))
    if res.f_rsi is not None:
        rows.append(("Temperature factor fRsi", f"{res.f_rsi:.3f}"))
    for tag, t in res.tags.items():
        if t.u_total is not None:
            rows.append((f"U-value '{tag}' (total length {t.length * 1000:.0f} mm)", f"{t.u_total:.4f} W/(m²·K)"))
        if t.u_x is not None and abs(t.length_x - t.length) > 1e-9:
            rows.append((f"U-value '{tag}' (projected x {t.length_x * 1000:.0f} mm)", f"{t.u_x:.4f} W/(m²·K)"))
        if t.u_y is not None and abs(t.length_y - t.length) > 1e-9:
            rows.append((f"U-value '{tag}' (projected y {t.length_y * 1000:.0f} mm)", f"{t.u_y:.4f} W/(m²·K)"))
    if getattr(res, "standard", "") == NFRC100:
        from .nfrc import nfrc_u_factors
        n = nfrc_u_factors(project, res)
        if n is not None and not (n.error and n.u_frame != n.u_frame):
            rows.append((f"NFRC frame U-factor Uframe (b = {n.b_frame:.1f} mm)", f"{n.u_frame:.3f} W/(m²·K)"))
            if n.sides:
                rows.append((f"NFRC edge-of-glass U-factor Uedge ({n.sides} × {n.edge:g} mm)",
                             f"{n.u_edge:.3f} W/(m²·K)"))
            if n.b_cog:
                rows.append((f"NFRC centre-of-glass U-factor Ucog (model, {n.b_cog:.0f} mm)",
                             f"{n.u_cog:.3f} W/(m²·K)"))
        if n is not None and n.error:
            rows.append(("NFRC U-factors", n.error))
    rows.append(("Estimated discretisation error", f"{res.error_estimate:.2%}"))
    rows.append(("Heat balance error", f"{res.imbalance:.2e}"))
    rows.append(("Mesh", f"{res.mesh.n_nodes} nodes, {res.mesh.n_elements} elements"))
    return rows


def _table(ax, rows, header, widths):
    ax.axis("off")
    t = ax.table(cellText=rows, colLabels=header, colWidths=widths, loc="upper left", cellLoc="left")
    t.auto_set_font_size(False)
    t.set_fontsize(8)
    t.scale(1, 1.25)
    for (r, c), cell in t.get_celld().items():
        cell.set_edgecolor("#bbbbbb")
        if r == 0:
            cell.set_facecolor("#e8eef6")
            cell.set_text_props(weight="bold")


def write_report(project, res, path):
    with PdfPages(path) as pdf:
        for fig in report_figures(project, res):
            pdf.savefig(fig)
            plt.close(fig)


def report_figures(project, res):
    """Yield the report pages as matplotlib figures."""
    # page 1: summary
    fig = plt.figure(figsize=A4)
    fig.text(0.08, 0.95, "Blixo thermal analysis report", fontsize=17, weight="bold")
    fig.text(0.08, 0.925, project.name, fontsize=12)
    info = f"Generated {_dt.datetime.now():%Y-%m-%d %H:%M} with Blixo {__version__}"
    if project.author:
        info += f" · {project.author}"
    fig.text(0.08, 0.905, info, fontsize=8, color="#555")
    if project.description:
        fig.text(0.08, 0.885, project.description, fontsize=9, wrap=True)
    ax = fig.add_axes([0.08, 0.50, 0.84, 0.36])
    _table(ax, key_figures(project, res), ["Quantity", "Value"], [0.68, 0.32])
    ax = fig.add_axes([0.08, 0.06, 0.84, 0.40])
    used = list(dict.fromkeys(r.material for r in project.regions))
    mrows = []
    for n in used:
        m = project.materials[n]
        idxs = [i for i, r in enumerate(project.regions) if r.material == n]
        if m.kind == "cavity":
            lam = ", ".join(f"{res.equivalent_conductivity.get(i, m.conductivity):.4f}" for i in idxs)
            mrows.append([n, f"{lam} (equivalent)"])
        elif m.conductivity_y is not None:
            mrows.append([n, f"x {m.kx:g} / y {m.ky:g}"])
        else:
            mrows.append([n, f"{m.conductivity:g}"])
    brows = []
    for name in dict.fromkeys(a.bc for a in project.assignments):
        bc = project.boundary_conditions[name]
        r = res.boundaries.get(name)
        robin = f"θ={bc.temperature:g} °C, R={bc.resistance:g} m²K/W"
        if bc.kind == "robin" and bc.nonlinear:
            conv = "natural convection" if bc.convection == "natural" else f"hc={bc.h:.2f} W/m²K"
            robin = f"θ={bc.temperature:g} °C, {conv}" + (" + radiation" if bc.radiation else "")
        desc = {"robin": robin,
                "temperature": f"θ={bc.temperature:g} °C fixed",
                "flux": f"q={bc.heat_flux:g} W/m²", "adiabatic": "adiabatic"}[bc.kind]
        brows.append([name, desc + (f"  ·  Q={r.heat_flow:.3f} W/m" if r else "")])
    _table(ax, mrows + [["", ""]] + brows, ["Material / boundary condition", "λ [W/(m·K)] / data"],
           [0.5, 0.5])
    yield fig

    # result pages: landscape for wide sections
    x0, y0 = res.mesh.nodes.min(0)
    x1, y1 = res.mesh.nodes.max(0)
    size = A4[::-1] if (x1 - x0) > 1.3 * (y1 - y0) else A4
    for view in ("materials", "temperature", "isotherms", "flux", "frsi", "mesh"):
        fig = plt.figure(figsize=size)
        ax = fig.add_axes([0.1, 0.12, 0.78, 0.78])
        m = plot(ax, project, res, view)
        if m is not None:
            fig.colorbar(m, ax=ax, fraction=0.04, pad=0.02, shrink=0.6)
        fig.text(0.1, 0.04, f"{project.name} · Blixo {__version__}", fontsize=7, color="#777")
        yield fig

    # convergence
    fig = plt.figure(figsize=A4)
    ax = fig.add_axes([0.12, 0.55, 0.76, 0.35])
    hs = res.history
    ax.plot([h["nodes"] for h in hs], [h["heat_flow"] for h in hs], "o-")
    ax.set_xlabel("Nodes")
    ax.set_ylabel("Heat flow [W/m]")
    ax.set_title("Adaptive mesh convergence")
    ax.grid(alpha=0.3)
    ax2 = fig.add_axes([0.12, 0.08, 0.76, 0.38])
    _table(ax2, [[h["pass"], h["nodes"], h["elements"], f"{h['heat_flow']:.5f}", f"{h['error']:.2%}"]
                 for h in hs], ["Pass", "Nodes", "Elements", "Heat flow [W/m]", "Error"],
           [0.1, 0.2, 0.2, 0.3, 0.2])
    yield fig
