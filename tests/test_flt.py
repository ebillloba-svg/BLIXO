"""Reader for Flixo .flt templates, tested on synthetic records (no user files in the repo)."""
import struct

from blixo.flt_import import parse_contents


def _cstring(text):
    b = text.encode("utf-16-le")
    return b"\xff\xfe\xff" + bytes([len(text)]) + b


def _names(**langs):
    out = struct.pack("<I", len(langs))
    for lang, text in langs.items():
        out += lang.encode() + b"\x00\x00" + _cstring(text)
    return out


def _material(gid, en, lam, rgb):
    style = b"\xb8\x80" + _names(de=en + " DE", en=en) + gid
    style += b"\x04\x00\x00\x00" + b"\xff" * 4 + b"\x00" * 4 + bytes(rgb) + b"\x00" + b"\x00" * 4 + b"\x9a\x1a\xf1\x00"
    prop = b"\xbc\x80" + gid + b"\x00" * 4 + struct.pack("<ddd", lam, lam, 0.0)
    return style + prop


def _bc(gid, en, t, h, rgb):
    style = b"\xc0\x80" + _names(en=en) + gid
    style += b"\x04\x00\x00\x00" + b"\xff" * 4 + b"\x00" * 4 + b"P\x00\x00\x00" + bytes(rgb) + b"\x00" + b"\x00" * 4
    prop = b"\xc0\x80" + gid + b"\x00" * 4 + b"\xc2\x80" + struct.pack("<d", t + 273.15) + b"\xc2\x80" + \
        struct.pack("<d", h)
    return style + prop


def test_parse_materials_and_boundaries():
    d = b"\x00" * 32
    d += _material(bytes(range(1, 17)), "Aluminium alloy", 160.0, (0xc0, 0xc0, 0xc0))
    d += _material(bytes(range(21, 37)), "Gasket", 0.25, (0, 0, 0))
    d += _bc(bytes(range(41, 57)), "Interior, frame", 20.0, 1 / 0.13, (255, 0, 0))
    d += _bc(bytes(range(61, 77)), "Exterior, frame", 0.0, 25.0, (0, 0, 255))
    lib = parse_contents(d, "Office.flt")
    assert set(lib.materials) == {"Aluminium alloy", "Gasket"}
    al = lib.materials["Aluminium alloy"]
    assert al.conductivity == 160.0 and al.color == "#c0c0c0" and al.category == "Imported (Office)"
    assert set(lib.boundary_conditions) == {"Interior, frame", "Exterior, frame"}
    ext = lib.boundary_conditions["Exterior, frame"]
    assert abs(ext.temperature) < 1e-9 and abs(ext.resistance - 0.04) < 1e-9 and ext.color == "#0000ff"
    assert abs(lib.boundary_conditions["Interior, frame"].resistance - 0.13) < 1e-9
