"""Project templates: material and boundary libraries plus import settings.

A template is an ordinary .blx project, usually without geometry. Templates
ship with Blixo (data/templates) and users can save their own, which are
stored in the user's application data folder.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

from .library import AIR_CAVITY, UNDEFINED, default_boundary_conditions, default_materials
from .model import Project

BUNDLED = Path(__file__).resolve().parent / "data" / "templates"
DEFAULT_TEMPLATE = "Normal"


def user_template_dir() -> Path:
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
        d = base / "Blixo" / "templates"
    else:
        d = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "blixo" / "templates"
    return d


def list_templates() -> dict:
    """Template name -> file path. User templates override bundled ones."""
    out = {}
    for d in (BUNDLED, user_template_dir()):
        if d.is_dir():
            for f in sorted(d.glob("*.blx")):
                out[f.stem] = f
    if DEFAULT_TEMPLATE not in out:
        out[DEFAULT_TEMPLATE] = None
    return dict(sorted(out.items(), key=lambda kv: (kv[0] != DEFAULT_TEMPLATE, kv[0].lower())))


def load_template(name: str) -> Project:
    """A new, empty project based on the named template."""
    path = list_templates().get(name)
    if path is None:
        p = Project()
        p.materials = default_materials()
        p.boundary_conditions = default_boundary_conditions()
        return p
    t = Project.load(path)
    p = Project(materials=t.materials, boundary_conditions=t.boundary_conditions,
                layer_materials=dict(t.layer_materials), mesh=t.mesh, psi_references=list(t.psi_references),
                author=t.author)
    for k, v in default_materials().items():
        if k in (UNDEFINED, AIR_CAVITY):
            p.materials.setdefault(k, v)
    if "Adiabatic" not in p.boundary_conditions:
        p.boundary_conditions["Adiabatic"] = default_boundary_conditions()["Adiabatic"]
    return p


def save_template(project: Project, name: str) -> Path:
    """Save the project's libraries and settings (not its geometry) as a template."""
    d = user_template_dir()
    d.mkdir(parents=True, exist_ok=True)
    t = Project(name=name, materials=project.materials, boundary_conditions=project.boundary_conditions,
                layer_materials=project.layer_materials, mesh=project.mesh, author=project.author)
    safe = "".join(ch for ch in name if ch not in '<>:"/\\|?*').strip() or "Template"
    path = d / f"{safe}.blx"
    t.save(path)
    return path
