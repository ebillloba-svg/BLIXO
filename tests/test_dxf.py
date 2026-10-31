import os

import pytest

from blixo.analysis import analyse
from blixo.dxf_import import face_at, faces_to_regions, find_faces, layers_of, read_dxf_linework
from blixo.templates import list_templates, load_template
from dxf_fixture import make_profile_dxf


@pytest.fixture(scope="module")
def dxf(tmp_path_factory):
    path = tmp_path_factory.mktemp("dxf") / "profile.dxf"
    make_profile_dxf(str(path))
    return str(path)


def test_reads_blocks_and_skips_annotation(dxf):
    lines, scale = read_dxf_linework(dxf)
    assert scale == 1.0
    assert layers_of(lines) == ["ALU", "GASKET", "GLASS"]


def test_faces_and_nesting(dxf):
    faces = find_faces(read_dxf_linework(dxf)[0])
    depths = sorted((round(f.polygon.area), f.depth) for f in faces)
    assert len(faces) == 5
    assert (113, 2) in depths  # gasket inside a chamber inside the profile
    assert sum(1 for f in faces if f.depth == 1) == 2  # two chambers


def test_convert_with_template_and_calculate(dxf):
    p = load_template("Window frames (ISO 10077-2)")
    p.import_lines, _ = read_dxf_linework(dxf)
    faces = find_faces(p.import_lines)
    faces_to_regions(p, faces, "Undefined material", "Unventilated air cavity")
    mats = sorted(r.material for r in p.regions)
    assert mats == ["Aluminium alloy", "EPDM", "Soda lime glass", "Unventilated air cavity",
                    "Unventilated air cavity"]
    p.assign((0, 0), (0, 100), "Interior, frame normal (Rsi 0.13)", tag="Frame")
    p.assign((300, 20), (300, 44), "Exterior (Rse 0.04)")
    res = analyse(p)
    assert res.heat_in > 0 and res.imbalance < 1e-6


def test_fill_picks_smallest_area(dxf):
    faces = find_faces(read_dxf_linework(dxf)[0])
    assert round(face_at(faces, 30, 25).polygon.area) == 113  # gasket, not the chamber around it
    assert face_at(faces, -50, -50) is None


def test_bundled_templates():
    names = list(list_templates())
    assert names[0] == "Normal"
    assert {"Empty Template", "Window frames (ISO 10077-2)"} <= set(names)
