"""Read materials and boundary conditions from Flixo template/project files (.flt).

This lets users bring the material and boundary-condition libraries they built
in their own .flt files into Blixo templates. Only the user's own data is read;
geometry, report layouts and other content are ignored.

Pictures placed on the report pages (a letterhead logo, a watermark) are read
too, so the template's Master-Report shows them.

A .flt file is an OLE compound document whose "Contents" stream holds named
styles. Each style has a list of (language, name) pairs followed by a 16-byte
id; the style's physical properties are stored in a separate record that
starts with the same id. The reader below finds those records by pattern, so
it does not depend on the full record layout.
"""
from __future__ import annotations

import base64
import re
import struct
import zlib
from dataclasses import dataclass, field
from pathlib import Path

from .model import BoundaryCondition, Material

_LANGS = b"de|en|fr|it|--|nl|es|pl|cs|ru|zh|ja|sv|da|fi|no|pt|tr|hu|ar"
_BLOCK = re.compile(rb"[\x01-\x08]\x00\x00\x00(?:" + _LANGS + rb")\x00\x00\xff\xfe\xff")
_ZERO_ID = bytes(16)


@dataclass
class FltLibrary:
    materials: dict = field(default_factory=dict)   # name -> Material
    boundary_conditions: dict = field(default_factory=dict)  # name -> BoundaryCondition
    used_materials: list = field(default_factory=list)  # names listed in the file's project tree
    used_bcs: list = field(default_factory=list)
    images: list = field(default_factory=list)  # FltImage, in drawing order


@dataclass
class FltImage:
    x: float  # mm from the left edge of the page
    y: float  # mm from the top edge of the page
    w: float
    h: float
    png: bytes


def read_contents(path) -> bytes:
    import olefile
    with olefile.OleFileIO(str(path)) as ole:
        if not ole.exists("Contents"):
            raise ValueError("Not a Flixo file: no Contents stream")
        return ole.openstream("Contents").read()


def _cstr(d, p):
    if d[p:p + 3] != b"\xff\xfe\xff":
        return None
    n = d[p + 3]
    p += 4
    if n == 0xFF:
        n = struct.unpack_from("<H", d, p)[0]
        p += 2
    return d[p:p + 2 * n].decode("utf-16-le", "replace"), p + 2 * n


def _blocks(d):
    """Yield (start, end, names) for every multilingual name list."""
    for m in _BLOCK.finditer(d):
        p = m.start()
        n = d[p]
        p += 4
        names = {}
        for _ in range(n):
            if d[p + 2:p + 4] != b"\x00\x00":
                break
            r = _cstr(d, p + 4)
            if not r:
                break
            names[d[p:p + 2].decode("latin1")], p = r
        else:
            yield m.start(), p, names


def _name(names):
    for k in ("en", "--", "de"):
        if names.get(k):
            return names[k].strip()
    return next((v.strip() for v in names.values() if v.strip()), "")


def _f64(d, p):
    try:
        return struct.unpack_from("<d", d, p)[0]
    except struct.error:
        return float("nan")


def _color(d, p):
    if p < 0:
        return None
    r, g, b, x = d[p:p + 4]
    if x != 0:
        return None
    return f"#{r:02x}{g:02x}{b:02x}"


def _skip_object_header(d, p):
    """Skip a serialized class header (new class) or a 2-byte class tag."""
    if d[p:p + 2] == b"\xff\xff":
        ln = struct.unpack_from("<H", d, p + 4)[0]
        return p + 6 + ln + 8
    return p + 2


def _material_at(d, gid):
    """λx, λy and colour from the property record starting with this id."""
    for m in re.finditer(re.escape(gid) + b"\x00\x00\x00\x00", d):
        q = m.end()
        a, b = _f64(d, q), _f64(d, q + 8)
        if 1e-4 <= a <= 1e4 and 1e-4 <= b <= 1e4:
            pre = d[m.start() - 2:m.start()]
            if pre == b"\x00\x00":
                continue
            start = m.start() - 2
            # new class header "ff ff ss ss ll ll Name" + 4 bytes
            hdr = d.rfind(b"\xff\xff\x01\x00\x11\x00CConstMatProperty", max(0, m.start() - 40), m.start())
            if hdr >= 0:
                start = hdr
            return a, b, _color(d, start - 12)
    return None


def _bc_at(d, gid):
    """(temperature °C, h) for a climate boundary record starting with this id."""
    for m in re.finditer(re.escape(gid) + b"\x00\x00\x00\x00", d):
        q = _skip_object_header(d, m.end())
        t = _f64(d, q)
        h = _f64(d, q + 10)
        if 150 <= t <= 450 and 0 <= h <= 1e9:
            start = m.start() - 2
            hdr = d.rfind(b"CClimaBCProperty", max(0, m.start() - 40), m.start())
            if hdr >= 0:
                start = hdr - 6
            return t - 273.15, h, _color(d, start - 8)
    return None


def _project_tree(d):
    """Names listed under the project's Default/Additional and BC groups.

    The file ends with the project's style tree; its group nodes are named
    "Default", "Additional", "Interior", "Exterior" and "Special".
    """
    blocks = list(_blocks(d))
    names = [(s, _name(n)) for s, _, n in blocks]
    # the last "Default" group starts the tree
    idx = max((i for i, (_, n) in enumerate(names) if n in ("Default", "Standard")), default=None)
    if idx is None:
        return [], []
    mats, bcs, section = [], [], "mat"
    for _, n in names[idx + 1:]:
        if n in ("Interior", "Innen"):
            section = "bc"
            continue
        if n in ("U-Value", "Psi-Value", "U-Wert", "Psi-Wert"):
            break
        if n in ("Additional", "Zusätzlich", "Exterior", "Aussen", "Außen", "Special", "Spezial", ""):
            continue
        (mats if section == "mat" else bcs).append(n)
    return mats, bcs


def _png(width, height, rgba: bytes) -> bytes:
    """A minimal RGBA PNG."""
    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    rows = b"".join(b"\x00" + rgba[y * width * 4:(y + 1) * width * 4] for y in range(height))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows, 6)) + chunk(b"IEND", b""))


def _dib_to_png(dib: bytes) -> bytes | None:
    """PNG from a Windows device-independent bitmap (24 or 32 bits, uncompressed)."""
    if len(dib) < 40:
        return None
    hsize, w, h, planes, bpp, comp = struct.unpack_from("<IiiHHI", dib, 0)
    if hsize < 40 or w <= 0 or h == 0 or planes != 1 or bpp not in (24, 32) or comp not in (0, 3):
        return None
    off = hsize + (12 if comp == 3 and hsize == 40 else 0)
    ah = abs(h)
    stride = ((w * bpp // 8) + 3) & ~3
    if len(dib) < off + stride * ah:
        return None
    px = bytearray(w * ah * 4)
    any_alpha = False
    if bpp == 32:
        for y in range(ah):
            row = dib[off + y * stride: off + y * stride + w * 4]
            if any(row[3::4]):
                any_alpha = True
                break
    for y in range(ah):
        src = off + (ah - 1 - y if h > 0 else y) * stride
        row = dib[src: src + stride]
        o = y * w * 4
        if bpp == 32:
            px[o:o + w * 4] = row[:w * 4]
            px[o + 0:o + w * 4:4], px[o + 2:o + w * 4:4] = row[2:w * 4:4], row[0:w * 4:4]
            if not any_alpha:
                px[o + 3:o + w * 4:4] = b"\xff" * w
        else:
            px[o + 0:o + w * 4:4] = row[2:w * 3:3]
            px[o + 1:o + w * 4:4] = row[1:w * 3:3]
            px[o + 2:o + w * 4:4] = row[0:w * 3:3]
            px[o + 3:o + w * 4:4] = b"\xff" * w
    return _png(w, ah, bytes(px))


def read_images(d: bytes, page_h: float = 297.0) -> list:
    """Pictures on the report pages: zlib-packed bitmaps, each after its box (x, y, w, h in metres,
    y from the bottom of the page), the unpacked and the packed size."""
    out = []
    for m in re.finditer(rb"\x78[\x01\x5e\x9c\xda]", d):
        p = m.start()
        if p < 40:
            continue
        raw, packed = struct.unpack_from("<II", d, p - 8)
        if not (40 < raw < 200_000_000 and 2 < packed <= len(d) - p):
            continue
        try:
            dib = zlib.decompress(d[p:p + packed])
        except zlib.error:
            continue
        if len(dib) != raw or dib[:4] != b"(\x00\x00\x00":
            continue
        x, y, w, h = struct.unpack_from("<4d", d, p - 40)
        if not (0 < w < 2 and 0 < h < 2 and -1 < x < 2 and -1 < y < 2):
            continue
        png = _dib_to_png(dib)
        if png:
            x, y, w, h = (v * 1000.0 for v in (x, y, w, h))
            out.append(FltImage(x=x, y=page_h - (y + h), w=w, h=h, png=png))
    return out


def read_flt(path) -> FltLibrary:
    return parse_contents(read_contents(path), Path(path).name)


def parse_contents(d: bytes, filename: str = "template.flt") -> FltLibrary:
    lib = FltLibrary()
    seen = set()
    for start, end, names in _blocks(d):
        gid = d[end:end + 16]
        name = _name(names)
        if not name or gid == _ZERO_ID or len(gid) < 16 or gid in seen:
            continue
        mat = _material_at(d, gid)
        if mat and name not in lib.materials:
            seen.add(gid)
            kx, ky, color = mat
            lib.materials[name] = Material(
                name, kx, conductivity_y=None if abs(kx - ky) < 1e-12 else ky,
                color=color or "#b0b0b0", category=f"Imported ({Path(filename).stem})",
                source=f"Imported from {filename}")
            continue
        bc = _bc_at(d, gid)
        if bc and name not in lib.boundary_conditions:
            seen.add(gid)
            t, h, color = bc
            if h > 1e5:
                b = BoundaryCondition(name, temperature=round(t, 4), kind="temperature")
            else:
                b = BoundaryCondition(name, temperature=round(t, 4), resistance=1.0 / h if h > 0 else 0.0)
            if color:
                b.color = color
            lib.boundary_conditions[name] = b
    lib.used_materials, lib.used_bcs = _project_tree(d)
    lib.images = read_images(d)
    return lib


def master_with_images(images) -> tuple:
    """A Master-Report with the template's pictures, and where the report content can start (mm).

    Pictures come first, so they lie under the other objects. A letterhead at the top of the page
    pushes the default header (project, date and line) below it."""
    from .reports import default_master, item
    master = default_master()
    top = 0.0
    for im in images:
        if im.y < 60 and im.w * im.h < 0.5 * 210 * 297:
            top = max(top, im.y + im.h)
    shift = max(0.0, top + 2 - 10) if top > 8 else 0.0
    for it in master["items"]:
        if it["y"] < 25:
            it["y"] += shift
    pics = [item("image", round(im.x, 2), round(im.y, 2), round(im.w, 2), round(im.h, 2),
                 data=base64.b64encode(im.png).decode("ascii"), name="Template picture") for im in images]
    master["items"] = pics + master["items"]
    return master, 24.0 + shift


def fit_reports_below(reports, start, bottom=280.0, old_start=20.0):
    """Squeeze the report pages' content between start and bottom (mm) so it stays under a letterhead."""
    if start <= old_start + 4:
        return reports
    k = (bottom - start) / (bottom - old_start)
    for page in reports:
        for it in page.get("items", []):
            if it["y"] >= old_start:
                it["y"] = round(start + (it["y"] - old_start) * k, 2)
                it["h"] = round(it["h"] * k, 2)
                if it["type"] == "result":
                    it["w"] = round(it["w"] * k, 2)
                    it["x"] = round(it["x"] + it["w"] * (1 - k) / (2 * k), 2)
    return reports


def flt_to_template(path, name=None):
    """A Blixo template project holding the materials and boundary conditions of a .flt file."""
    from .library import default_boundary_conditions, default_materials
    from .model import Project
    lib = read_flt(path)
    p = Project(name=name or Path(path).stem)
    defaults = default_materials()
    p.materials = {k: v for k, v in defaults.items() if v.category == "Default"}
    used = [n for n in lib.used_materials if n in lib.materials] or list(lib.materials)
    for n in used:
        p.materials[n] = lib.materials[n]
    # keep the rest of the file's materials too, so the database is complete
    for n, m in lib.materials.items():
        p.materials.setdefault(n, m)
    p.boundary_conditions = {"Adiabatic": default_boundary_conditions()["Adiabatic"]}
    p.boundary_conditions.update(lib.boundary_conditions)
    from .library import ensure_flixo_bcs
    ensure_flixo_bcs(p)
    p.author = f"Imported from {Path(path).name}"
    if lib.images:
        from .reports import default_reports
        p.master, start = master_with_images(lib.images)
        p.reports = fit_reports_below(default_reports(), start)
    return p
