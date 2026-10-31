"""Builds a small aluminium-profile style DXF for import tests."""
import ezdxf


def make_profile_dxf(path):
    doc = ezdxf.new(setup=True)
    doc.header["$INSUNITS"] = 4
    for name in ("ALU", "GLASS", "GASKET", "DIM"):
        doc.layers.add(name)
    blk = doc.blocks.new("PROFILE")
    # outer profile 60 x 100 with rounded top corners (lines + arcs, tiny gaps)
    blk.add_line((0, 0), (60, 0), dxfattribs={"layer": "ALU"})
    blk.add_line((60, 0), (60, 95.000004), dxfattribs={"layer": "ALU"})
    blk.add_arc((55, 95), 5, 0, 90, dxfattribs={"layer": "ALU"})
    blk.add_line((55, 100), (5, 100), dxfattribs={"layer": "ALU"})
    blk.add_arc((5, 95), 5, 90, 180, dxfattribs={"layer": "ALU"})
    blk.add_line((0, 95), (0, 0), dxfattribs={"layer": "ALU"})
    # two chambers
    blk.add_lwpolyline([(3, 3), (57, 3), (57, 47), (3, 47)], close=True, dxfattribs={"layer": "ALU"})
    blk.add_lwpolyline([(3, 50), (57, 50), (57, 97), (3, 97)], close=True, dxfattribs={"layer": "ALU"})
    # gasket inside the lower chamber
    blk.add_circle((30, 25), 6, dxfattribs={"layer": "GASKET"})
    msp = doc.modelspace()
    msp.add_blockref("PROFILE", (0, 0))
    # glass panel next to the profile
    msp.add_lwpolyline([(60, 20), (300, 20), (300, 44), (60, 44)], close=True, dxfattribs={"layer": "GLASS"})
    msp.add_text("Mullion", dxfattribs={"layer": "DIM"}).set_placement((0, -20))
    msp.add_linear_dim(base=(0, -10), p1=(0, 0), p2=(60, 0), dxfattribs={"layer": "DIM"}).render()
    doc.saveas(path)
