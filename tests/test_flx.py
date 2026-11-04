"""Reader for Flixo project files (.flx), tested on a synthetic model (no user files in the repo)."""
import struct

from test_flt import _bc, _material

GID = {"alu": bytes(range(1, 17)), "panel": bytes(range(21, 37)), "int": bytes(range(41, 57)),
       "ext": bytes(range(61, 77))}


def _cls(name):
    return b"\xff\xff\x01\x00" + struct.pack("<H", len(name)) + name


def _poly(style, ids):
    return struct.pack("<iI", style, len(ids)) + struct.pack(f"<{len(ids)}i", *ids)


def _model():
    """Two boxes side by side: aluminium 0..100 mm, panel 100..300 mm, 50 mm high (in metres)."""
    v = [(0, 0), (0.1, 0), (0.3, 0), (0.3, 0.05), (0.1, 0.05), (0, 0.05)]
    e = [(1, 2), (2, 3), (3, 4), (4, 5), (5, 6), (6, 1), (2, 5)]  # vertex numbers from 1
    d = b"\x00" * 16
    d += _material(GID["alu"], "Aluminium alloy", 160.0, (0x19, 0x4c, 0xc2))
    d += _material(GID["panel"], "Panel", 0.035, (0xff, 0xff, 0x99))
    d += _bc(GID["int"], "Interior, frame", 20.0, 1 / 0.13, (255, 0, 0))
    d += _bc(GID["ext"], "Exterior, frame", 0.0, 25.0, (0, 0, 255))
    d += b"\x00" * 8 + struct.pack("<H", len(v)) + _cls(b"CVertex") + b"\x01\x00\x00\x00"
    d += struct.pack("<dd", *v[0]) + b"".join(b"\x1a\x87" + struct.pack("<dd", *p) for p in v[1:])
    d += b"\x01\x00\x00\x00\x01\x00\x00\x00" + struct.pack("<H", len(e)) + _cls(b"CLinEdge")
    d += b"\x01\x00\x00\x00\x02\x00\x00\x00"
    for k, (a, b) in enumerate(e):
        d += (b"\x1e\x8a" if k else b"") + struct.pack("<5i", -a, -b, -1, -1, 0)
    # domains: aluminium (style -1), panel (style -2), interior and exterior conditions (-3, -4)
    d += b"\x01\x00\x00\x00\x01\x00\x00\x00" + struct.pack("<H", 4)
    d += _cls(b"CMatDomain") + b"\x01\x00\x00\x00\x01\x00\x00\x00" + _poly(-1, [-1, -7, -5, -6]) + b"\x00" * 4
    d += b"\x4e\x8d" + _poly(-2, [-2, -3, -4, -7]) + b"\x00" * 4
    d += _cls(b"CBCDomain") + b"\x02\x00\x00\x00" + _poly(-3, [-6]) + b"\x00" * 4 + b"\x00" * 16
    d += b"\x52\x8d" + _poly(-4, [-3]) + b"\x00" * 4 + b"\x00" * 16
    # style table, then the mesh
    d += b"\x01\x00\x00\x00\x01\x00\x00\x00" + struct.pack("<H", 4)
    for key in ("alu", "panel", "int", "ext"):
        d += b"\x96\x80" + GID[key] + b"\x00" * 12
    d += b"\x00" * 6 + _cls(b"CFENumMdl")
    return d


def test_read_flx_model():
    from blixo.flx_import import contents_to_project, read_model
    m = read_model(_model())
    assert len(m.vertices) == 6 and len(m.edges) == 7 and len(m.domains) == 4
    assert m.styles == ["Aluminium alloy", "Panel", "Interior, frame", "Exterior, frame"]
    assert [x.kind for x in m.domains] == ["material", "material", "boundary", "boundary"]
    p = contents_to_project(_model(), "Box.flx")
    assert p.name == "Box"
    regions = {r.material: r for r in p.regions}
    assert set(regions) == {"Aluminium alloy", "Panel"}
    xs = sorted(x for x, _ in regions["Panel"].points)
    assert xs[0] == 100 and xs[-1] == 300
    assert p.materials["Panel"].conductivity == 0.035 and p.materials["Panel"].color == "#ffff99"
    bcs = {a.bc: a for a in p.assignments}
    assert set(bcs) == {"Interior, frame", "Exterior, frame"}
    ext = bcs["Exterior, frame"]
    assert sorted([tuple(ext.p1), tuple(ext.p2)]) == [(300.0, 0.0), (300.0, 50.0)]


def test_flx_frame_widths_from_report_text():
    from blixo.flx_import import read_frame_widths

    def u16(t):
        return t.encode("utf-16-le") + b"\x00\x00"
    d = b"".join(u16(t) for t in ("19.751", "30.0", "1.169·0.195", "1.169·0.195", "0.065",
                                    " 3.12 /dW/(m/p2/d·K)"))
    assert read_frame_widths(d) == (65.0, [195.0, 195.0])


def test_dxf_export_for_flixo(tmp_path):
    """The DXF for Flixo: one layer per material, named like it and in its colour; conditions as lines."""
    import ezdxf

    from blixo.flx_import import contents_to_project
    from blixo.dxf_import import export_dxf
    p = contents_to_project(_model(), "Box.flx")
    out = tmp_path / "box.dxf"
    export_dxf(p, str(out))
    doc = ezdxf.readfile(str(out))
    assert doc.header["$INSUNITS"] == 4
    layers = {e.dxf.layer for e in doc.modelspace()}
    assert {"Aluminium alloy", "Panel", "BC Interior, frame", "BC Exterior, frame"} <= layers
    assert doc.layers.get("Panel").rgb == (0xff, 0xff, 0x99)
    pl = [e for e in doc.modelspace().query("LWPOLYLINE") if e.dxf.layer == "Panel"][0]
    xs = sorted(x for x, y, *_ in pl.get_points())
    assert xs[0] == 100 and xs[-1] == 300
