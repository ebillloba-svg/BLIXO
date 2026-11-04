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


def _bitmap_record(x, y, w, h, width=4, height=2):
    """A picture as Flixo stores it: box in metres (y from the page bottom), sizes, zlib-packed DIB."""
    import zlib
    px = b"".join(bytes([255, 0, 0, 255]) for _ in range(width * height))  # BGRA blue
    dib = struct.pack("<IiiHHIIiiII", 40, width, height, 1, 32, 0, len(px), 0, 0, 0, 0) + px
    packed = zlib.compress(dib)
    return b"CBitmapGObj" + b"\x00" * 9 + struct.pack("<4d", x, y, w, h) + \
        struct.pack("<II", len(dib), len(packed)) + packed + b"\x00" * 8


def test_template_pictures_become_master_images():
    import base64

    from blixo.flt_import import fit_reports_below, master_with_images, read_images
    from blixo.reports import default_reports
    data = b"\x00" * 50 + _bitmap_record(0.005, 0.250, 0.200, 0.040) + _bitmap_record(0.0, 0.0, 0.2, 0.25)
    imgs = read_images(data)
    assert len(imgs) == 2
    logo = imgs[0]
    assert (round(logo.x, 3), round(logo.y, 3), round(logo.w, 3), round(logo.h, 3)) == (5, 7, 200, 40)
    assert logo.png.startswith(b"\x89PNG")
    master, start = master_with_images(imgs)
    pics = [i for i in master["items"] if i["type"] == "image"]
    assert len(pics) == 2 and master["items"][:2] == pics  # under the other objects
    assert base64.b64decode(pics[0]["data"]) == logo.png
    # the default header moves below the letterhead, and so does the report content
    header = next(i for i in master["items"] if i.get("text") == "{project}")
    assert header["y"] >= 47
    reports = fit_reports_below(default_reports(), start)
    assert min(i["y"] for p in reports for i in p["items"]) >= start
    assert max(i["y"] + i["h"] for p in reports for i in p["items"]) <= 280.5


def test_dib_colours():
    from blixo.flt_import import _dib_to_png
    import zlib
    px = bytes([10, 20, 30, 0]) * 2  # no alpha used: opaque
    dib = struct.pack("<IiiHHIIiiII", 40, 2, 1, 1, 32, 0, len(px), 0, 0, 0, 0) + px
    png = _dib_to_png(dib)
    idat = png[png.index(b"IDAT") + 4:]
    raw = zlib.decompressobj().decompress(idat)
    assert raw[1:5] == bytes([30, 20, 10, 255])
