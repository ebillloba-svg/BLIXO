"""A small curtain-wall transom: an insulation panel standing on a hollow aluminium profile."""
import ezdxf


def make_transom_dxf(path):
    doc = ezdxf.new(setup=True)
    doc.header["$INSUNITS"] = 4
    msp = doc.modelspace()
    for name in ("PROFILE", "PANEL"):
        doc.layers.add(name)
    # profile 150 x 50 with a 2 mm wall and one chamber
    msp.add_lwpolyline([(0, 0), (150, 0), (150, 50), (35.52, 50), (0, 50)], close=True,
                       dxfattribs={"layer": "PROFILE"})
    msp.add_lwpolyline([(2, 2), (148, 2), (148, 48), (2, 48)], close=True, dxfattribs={"layer": "PROFILE"})
    # panel 35.52 thick, 190 visible above the profile
    msp.add_lwpolyline([(0, 50), (35.52, 50), (35.52, 240), (0, 240)], close=True, dxfattribs={"layer": "PANEL"})
    doc.saveas(path)
