"""A small window sill for NFRC tests: an aluminium profile with a chamber and a double glazing on top."""
from blixo.library import default_materials
from blixo.model import Material, Project
from blixo.standards import NFRC100, apply_standard

INT_FRAME = "NFRC 100 Interior, aluminium frame (21 °C, hc 3.29)"
INT_GLASS = "NFRC 100 Interior, glazing (21 °C, natural convection)"
EXT = "NFRC 100 Exterior (-18 °C, h 26)"


def nfrc_sill(standard=NFRC100) -> Project:
    p = Project(name="NFRC sill")
    lib = default_materials()
    for n in ("Aluminium alloy", "Soda lime glass", "EPDM", "Unventilated air cavity"):
        p.add_material(lib[n])
    p.add_material(Material("Gas gap (equivalent)", 0.07, category="Glazing", color="#d8f0ff"))
    p.add_material(Material("Polyamide 6.6 with 25% glass fibre", 0.30, category="Plastics"))
    apply_standard(p, NFRC100)
    p.standard = standard
    # profile x 0..60, y 0..50 with a chamber; a thermal break in the middle
    p.add_region("Aluminium alloy", [(0, 0), (26, 0), (26, 50), (0, 50)], holes=[[(2, 2), (24, 2), (24, 48), (2, 48)]])
    p.add_region("Unventilated air cavity", [(2, 2), (24, 2), (24, 48), (2, 48)])
    p.add_rect("Polyamide 6.6 with 25% glass fibre", 26, 10, 34, 40)
    p.add_region("Unventilated air cavity", [(26, 0), (34, 0), (34, 10), (26, 10)])
    p.add_region("Unventilated air cavity", [(26, 40), (34, 40), (34, 50), (26, 50)])
    p.add_rect("Aluminium alloy", 34, 0, 60, 50)
    # double glazing 4/16/4 from x 10 to 34, 200 mm above the frame
    p.add_rect("Soda lime glass", 10, 50, 14, 250)
    p.add_rect("Gas gap (equivalent)", 14, 50, 30, 250)
    p.add_rect("Soda lime glass", 30, 50, 34, 250)
    # interior: frame face, top of the frame up to the glass, glass face
    p.assign((0, 0), (0, 50), INT_FRAME)
    p.assign((0, 50), (10, 50), INT_FRAME)
    p.assign((10, 50), (10, 250), INT_GLASS)
    # exterior
    p.assign((60, 0), (60, 50), EXT)
    p.assign((34, 50), (60, 50), EXT)
    p.assign((34, 50), (34, 250), EXT)
    return p
