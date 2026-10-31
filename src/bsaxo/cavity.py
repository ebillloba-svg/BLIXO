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
