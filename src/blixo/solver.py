"""Steady-state 2D heat conduction with linear triangular finite elements.

Solves  div(K grad T) = 0  with K = diag(kx, ky) per element and boundary
conditions on mesh edges:

* convective / surface resistance:  q_n = h (T_inf - T)
* fixed temperature:                 enforced with a stiff surface coefficient
* fixed heat flux:                   q_n = q
* adiabatic:                         q_n = 0 (natural condition)

Coordinates come in mm and are converted to metres here, so heat flows are
in W per metre length of the section.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import scipy.sparse as sp
import scipy.sparse.linalg as spla

MM = 1e-3
FIXED_T_H = 1e7  # W/(m2 K) used to impose fixed temperatures


@dataclass
class EdgeLoad:
    edges: np.ndarray  # (k, 2) node indices
    h: float  # W/(m2 K): one value, or an array with one value per edge
    t_inf: float
    q: float = 0.0

    @property
    def has_h(self) -> bool:
        return bool(np.any(np.asarray(self.h) > 0))


def element_geometry(nodes_m, tris):
    a, b, c = nodes_m[tris[:, 0]], nodes_m[tris[:, 1]], nodes_m[tris[:, 2]]
    # shape function gradients: dN/dx = y_jk / 2A, dN/dy = x_kj / 2A
    y = np.stack([b[:, 1] - c[:, 1], c[:, 1] - a[:, 1], a[:, 1] - b[:, 1]], axis=1)
    x = np.stack([c[:, 0] - b[:, 0], a[:, 0] - c[:, 0], b[:, 0] - a[:, 0]], axis=1)
    area2 = (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0])
    area = 0.5 * area2
    dNdx = y / area2[:, None]
    dNdy = x / area2[:, None]
    return area, dNdx, dNdy


def solve(nodes_mm, tris, kx, ky, loads):
    """Return nodal temperatures."""
    P = np.asarray(nodes_mm) * MM
    n = len(P)
    area, dNdx, dNdy = element_geometry(P, tris)
    Ke = area[:, None, None] * (kx[:, None, None] * dNdx[:, :, None] * dNdx[:, None, :] +
                                ky[:, None, None] * dNdy[:, :, None] * dNdy[:, None, :])
    rows = np.repeat(tris, 3, axis=1).ravel()
    cols = np.tile(tris, (1, 3)).ravel()
    vals = Ke.ravel()
    f = np.zeros(n)
    r_list, c_list, v_list = [rows], [cols], [vals]
    for ld in loads:
        if len(ld.edges) == 0:
            continue
        i, j = ld.edges[:, 0], ld.edges[:, 1]
        L = np.linalg.norm(P[i] - P[j], axis=1)
        if ld.has_h:
            m = ld.h * L / 6.0
            r_list += [i, j, i, j]
            c_list += [i, j, j, i]
            v_list += [2 * m, 2 * m, m, m]
            np.add.at(f, i, ld.h * ld.t_inf * L / 2)
            np.add.at(f, j, ld.h * ld.t_inf * L / 2)
        if ld.q:
            np.add.at(f, i, ld.q * L / 2)
            np.add.at(f, j, ld.q * L / 2)
    K = sp.csr_matrix((np.concatenate(v_list), (np.concatenate(r_list), np.concatenate(c_list))),
                      shape=(n, n))
    if not any(ld.has_h for ld in loads if len(ld.edges)):
        raise ValueError("At least one boundary with a temperature (convective or fixed) is required.")
    T = spla.spsolve(K.tocsc(), f)
    return T


def edge_heat_flow(nodes_mm, T, ld: EdgeLoad):
    """Heat flow into the section through each edge of a load (W/m)."""
    if len(ld.edges) == 0:
        return np.zeros(0), np.zeros(0)
    P = np.asarray(nodes_mm) * MM
    i, j = ld.edges[:, 0], ld.edges[:, 1]
    L = np.linalg.norm(P[i] - P[j], axis=1)
    q = ld.h * (ld.t_inf - 0.5 * (T[i] + T[j])) + ld.q
    return q * L, L


def gradients(nodes_mm, tris, T):
    P = np.asarray(nodes_mm) * MM
    area, dNdx, dNdy = element_geometry(P, tris)
    gx = (dNdx * T[tris]).sum(1)
    gy = (dNdy * T[tris]).sum(1)
    return area, gx, gy


def error_indicator(nodes_mm, tris, T, kx, ky, region=None):
    """Zienkiewicz-Zhu flux recovery error per element (energy norm squared).

    Flux is recovered separately inside each region, because the tangential
    flux jumps across material interfaces.
    Returns (eta2 per element, relative global error).
    """
    area, gx, gy = gradients(nodes_mm, tris, T)
    qx, qy = -kx * gx, -ky * gy
    region = np.zeros(len(tris), int) if region is None else np.asarray(region)
    keys = tris.astype(np.int64) * (int(region.max()) + 1) + region[:, None]
    uniq, inv = np.unique(keys.ravel(), return_inverse=True)
    inv = inv.reshape(tris.shape)
    n = len(uniq)
    w = np.zeros(n)
    sx = np.zeros(n)
    sy = np.zeros(n)
    for c in range(3):
        np.add.at(w, inv[:, c], area)
        np.add.at(sx, inv[:, c], area * qx)
        np.add.at(sy, inv[:, c], area * qy)
    w = np.maximum(w, 1e-300)
    rx, ry = sx / w, sy / w
    rcx = rx[inv].mean(1)
    rcy = ry[inv].mean(1)
    eta2 = area * ((rcx - qx) ** 2 / kx + (rcy - qy) ** 2 / ky)
    energy = area * (qx ** 2 / kx + qy ** 2 / ky)
    rel = float(np.sqrt(eta2.sum() / max(energy.sum() + eta2.sum(), 1e-300)))
    return eta2, rel
