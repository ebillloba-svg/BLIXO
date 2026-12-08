"""Project templates: material and boundary libraries plus import settings.

A template is an ordinary .blx project, usually without geometry. Templates
ship with Blixo (data/templates) and users can save their own, which are
stored in the user's application data folder.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

from .library import default_boundary_conditions, default_materials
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


_extra_dirs: list = []


def set_template_dirs(dirs) -> None:
    """Extra folders searched for templates (for example a shared office folder)."""
    _extra_dirs[:] = [Path(d) for d in dirs if d]


def template_dirs() -> list:
    return [BUNDLED, user_template_dir(), *_extra_dirs]


def list_templates() -> dict:
    """Template name -> file path. Later folders override earlier ones:
    bundled, then the user's saved templates, then any extra folders."""
    out = {}
    for d in template_dirs():
        if d.is_dir():
            for f in sorted([*d.glob("*.blx"), *d.glob("*.flt")]):
                if f.suffix.lower() == ".flt" and f.stem in out and out[f.stem].suffix.lower() == ".blx":
                    continue  # an imported copy already exists
                out[f.stem] = f
    if DEFAULT_TEMPLATE not in out:
        out[DEFAULT_TEMPLATE] = None
    return dict(sorted(out.items(), key=lambda kv: (kv[0] != DEFAULT_TEMPLATE, kv[0].lower())))


def load_template(name) -> Project:
    """A new, empty project based on a template name or a .blx file path."""
    if isinstance(name, Path) or (isinstance(name, str) and name.lower().endswith((".blx", ".flt"))
                                  and Path(name).is_file()):
        path = Path(name)
    else:
        path = list_templates().get(name)
    from .reports import copy_layout, ensure_pages
    if path is None:
        p = Project()
        p.materials = default_materials()
        p.boundary_conditions = default_boundary_conditions()
        ensure_pages(p)
        return p
    if path.suffix.lower() == ".flt":
        from .flt_import import flt_to_template
        t = flt_to_template(path)
    else:
        t = Project.load(path)
    p = Project(materials=t.materials, boundary_conditions=t.boundary_conditions,
                layer_materials=dict(t.layer_materials), mesh=t.mesh, psi_references=list(t.psi_references),
                author=t.author, standard=t.standard)
    for k, v in default_materials().items():
        if v.category == "Default":
            p.materials.setdefault(k, v)
    if "Adiabatic" not in p.boundary_conditions:
        p.boundary_conditions["Adiabatic"] = default_boundary_conditions()["Adiabatic"]
    from .library import ensure_flixo_bcs
    ensure_flixo_bcs(p)
    copy_layout(t, p)
    ensure_pages(p)
    return p


def save_template(project: Project, name: str) -> Path:
    """Save the project's libraries and settings (not its geometry) as a template."""
    d = user_template_dir()
    d.mkdir(parents=True, exist_ok=True)
    t = Project(name=name, materials=project.materials, boundary_conditions=project.boundary_conditions,
                layer_materials=project.layer_materials, mesh=project.mesh, author=project.author,
                standard=project.standard)
    from .reports import copy_layout
    copy_layout(project, t)
    safe = "".join(ch for ch in name if ch not in '<>:"/\\|?*').strip() or "Template"
    path = d / f"{safe}.blx"
    t.save(path)
    return path


def import_flt_templates(paths) -> list:
    """Convert Flixo .flt files to Blixo templates in the user's template folder."""
    from .flt_import import flt_to_template
    out = []
    for f in paths:
        t = flt_to_template(f)
        out.append(save_template(t, Path(f).stem))
    return out
