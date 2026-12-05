"""Equivalent thermal conductivity of air cavities.

Implements the simplified method for unventilated cavities of the kind
given in EN ISO 10077-2: the cavity is replaced by a rectangle with the same
area and aspect ratio as its bounding box, and a solid with conductivity

    lambda_eq = d / R,   R = 1 / (h_a + h_r)

where d is the cavity dimension in the heat flow direction, h_a the
convective/conductive coefficient and h_r the radiative coefficient.
Slightly ventilated cavities use twice the unventilated value.
"""
from __future__ import annotations

import math

SIGMA = 5.67e-8
C1 = 0.025  # W/(m K)
C2_HORIZONTAL = 0.73  # W/(m2 K^4/3)
C2_UPWARD = 1.14


def equivalent_conductivity(width_m: float, height_m: float, area_m2: float,
                            direction: str = "horizontal", ventilation: str = "unventilated",
                            eps1: float = 0.9, eps2: float = 0.9,
                            delta_t: float = 10.0, t_mean_c: float = 10.0) -> float:
    if width_m <= 0 or height_m <= 0:
        return C1
    # equivalent rectangle with same area and aspect ratio
    ratio = width_m / height_m
    w = math.sqrt(area_m2 * ratio) if area_m2 > 0 else width_m
    h = w / ratio
    if direction == "horizontal":
        d, b = w, h
    else:
        d, b = h, w

    if direction == "horizontal":
        ha = C1 / d if b < 0.005 else max(C1 / d, C2_HORIZONTAL * delta_t ** (1.0 / 3.0))
    elif direction == "up":
        ha = max(C1 / d, C2_UPWARD * delta_t ** (1.0 / 3.0))
    else:  # downward: convection suppressed
        ha = C1 / d

    tm = t_mean_c + 273.15
    f_term = 1.0 + math.sqrt(1.0 + (d / b) ** 2) - d / b
    hr = 4.0 * SIGMA * tm ** 3 / (1.0 / eps1 + 1.0 / eps2 - 2.0 + 2.0 / f_term)
    lam = d * (ha + hr)
    if ventilation == "slightly":
        lam *= 2.0
    return lam


# ---------------------------------------------------------------------------
# ISO 15099 frame cavities (the method NFRC 100 / THERM use)
# ---------------------------------------------------------------------------
P_ATM = 101325.0  # Pa
M_AIR = 28.97  # kg/kmol
R_UNIVERSAL = 8314.462  # J/(kmol K)
G = 9.81  # m/s2


def air_properties(t_kelvin: float) -> tuple:
    """Conductivity λ (W/mK), viscosity μ (Pa s), specific heat cp (J/kgK) and density ρ (kg/m3) of air.

    Linear fits of ISO 15099 Annex B, density from the ideal gas law at standard pressure."""
    lam = 2.873e-3 + 7.76e-5 * t_kelvin
    mu = 3.723e-6 + 4.94e-8 * t_kelvin
    cp = 1002.737 + 1.2324e-2 * t_kelvin
    rho = P_ATM * M_AIR / (R_UNIVERSAL * t_kelvin)
    return lam, mu, cp, rho


def rayleigh(length_m: float, delta_t: float, t_mean_c: float) -> float:
    tm = t_mean_c + 273.15
    lam, mu, cp, rho = air_properties(tm)
    return rho ** 2 * length_m ** 3 * G * cp * abs(delta_t) / (tm * mu * lam)


def nusselt_vertical_cavity(ra: float, aspect: float) -> float:
    """ISO 15099 vertical cavity (heat flow horizontal), aspect = height / thickness."""
    if ra > 5e4:
        nu1 = 0.0673838 * ra ** (1.0 / 3.0)
    elif ra > 1e4:
        nu1 = 0.028154 * ra ** 0.4134
    else:
        nu1 = 1.0 + 1.7596678e-10 * ra ** 2.2984755
    nu2 = 0.242 * (ra / max(aspect, 1e-9)) ** 0.272
    return max(nu1, nu2, 1.0)


def nusselt_frame_cavity(ra: float, along_m: float, across_m: float, direction: str) -> float:
    """Nusselt number of a rectangular frame cavity (ISO 15099, 6.7).

    along_m is the dimension in the heat flow direction, across_m the other one.

    * heat flow downward: conduction only, Nu = 1;
    * heat flow upward: Rayleigh–Bénard correlation (Hollands) on the vertical dimension;
    * heat flow horizontal: shallow-cavity correlation for height/length ≤ 0.5, the vertical
      glazing-cavity correlation for height/length ≥ 5 and linear interpolation in between.
    """
    if direction == "down":
        return 1.0
    if direction == "up":
        if ra <= 0:
            return 1.0
        return 1.0 + 1.44 * max(0.0, 1.0 - 1708.0 / ra) + max(0.0, (ra / 5830.0) ** (1.0 / 3.0) - 1.0)
    a = across_m / along_m  # height / length

    def shallow(aa):
        if ra <= 0:
            return 1.0
        t1 = (2.756e-6 * ra ** 2 * aa ** 8) ** -0.386
        t2 = (0.623 * ra ** 0.2 * aa ** -0.2) ** -0.386
        return 1.0 + (t1 + t2) ** -2.59

    if a <= 0.5:
        return shallow(a)
    if a >= 5.0:
        return nusselt_vertical_cavity(ra, a)
    lo, hi = shallow(0.5), nusselt_vertical_cavity(ra, 5.0)
    return lo + (hi - lo) * (a - 0.5) / 4.5


def equivalent_conductivity_iso15099(width_m: float, height_m: float, area_m2: float,
                                     direction: str = "horizontal", ventilation: str = "unventilated",
                                     eps1: float = 0.9, eps2: float = 0.9,
                                     delta_t: float = 10.0, t_mean_c: float = 10.0) -> float:
    """Effective conductivity of a frame cavity after ISO 15099 (NFRC 100 / THERM).

    width_m is the bounding-box dimension along the heat flow, height_m across it. The cavity is
    replaced by the rectangle with the same area and aspect ratio (as in EN ISO 10077-2), then

        λ_eff = Nu · λ_air + h_r · d,    h_r = 4σT_m³ / (1/ε1 + 1/ε2 − 2 + 1/F)

    with F the view factor between the two faces normal to the heat flow. delta_t and t_mean_c are
    the temperature difference across the cavity and its mean temperature (taken from the
    temperature field during the calculation, as THERM's automatic cavity model does)."""
    if width_m <= 0 or height_m <= 0:
        return C1
    ratio = width_m / height_m
    d = math.sqrt(area_m2 * ratio) if area_m2 > 0 else width_m
    b = d / ratio
    tm = t_mean_c + 273.15
    lam_air = air_properties(tm)[0]
    ra = rayleigh(d, max(abs(delta_t), 1e-6), t_mean_c)
    nu = nusselt_frame_cavity(ra, d, b, direction)
    f = 0.5 * (1.0 + math.sqrt(1.0 + (d / b) ** 2) - d / b)
    hr = 4.0 * SIGMA * tm ** 3 / (1.0 / eps1 + 1.0 / eps2 - 2.0 + 1.0 / f)
    lam = nu * lam_air + hr * d
    if ventilation == "slightly":
        lam *= 2.0
    return lam


# ---------------------------------------------------------------------------
# Surface heat transfer used by NFRC 100 boundary conditions
# ---------------------------------------------------------------------------
def radiative_h(emissivity: float, t_surface_c, t_surround_c):
    """Linearised radiation coefficient to black surroundings, h_r = εσ(Ts² + Tr²)(Ts + Tr). Works on arrays."""
    ts = t_surface_c + 273.15
    tr = t_surround_c + 273.15
    return emissivity * SIGMA * (ts ** 2 + tr ** 2) * (ts + tr)


def natural_convection_h(t_surface_c, t_air_c: float, height_m: float = 1.0, tilt_deg: float = 90.0):
    """Indoor natural convection on a (vertical) surface, ISO 15099 8.3.2.2 (laminar range).

    Air properties at T_m = T_air + ¼(T_s − T_air); Nu = 0.56 (Ra · sin θ)^¼; h_c = Nu λ / H. Works on arrays."""
    import numpy as np
    ts = np.asarray(t_surface_c, float)
    tm = t_air_c + 0.25 * (ts - t_air_c) + 273.15
    lam = 2.873e-3 + 7.76e-5 * tm
    mu = 3.723e-6 + 4.94e-8 * tm
    cp = 1002.737 + 1.2324e-2 * tm
    rho = P_ATM * M_AIR / (R_UNIVERSAL * tm)
    ra = rho ** 2 * height_m ** 3 * G * cp * np.abs(ts - t_air_c) / (tm * mu * lam)
    nu = 0.56 * (ra * math.sin(math.radians(tilt_deg))) ** 0.25
    return np.maximum(nu * lam / height_m, 0.1)
