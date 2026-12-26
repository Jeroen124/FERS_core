"""NAFEMS T1 - Membrane with a hot spot (plane stress).

A 20 x 20 sheet, 1 thick, warms up by 100 degC inside a circle of radius 1 at its middle.
E=100 GPa, nu=0.3, alpha=1e-5 per degC. The cold sheet around the spot holds it: hoop stress
E*alpha*dT/2 = 50 MPa just outside the circle, -50 MPa all through the inside. A quarter is
modelled, with symmetry on x=0 and y=0. Target: sigma_yy = 50 MPa at D=(1,0). The lengths are
millimetres in the benchmark and metres here: only their ratios reach the stress.

An element gives the stress at its middle, and outside the spot it falls off as 1/r^2:
the first row reads low by its own width, which the mesh sweep takes away.
"""

import json
import math
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import nafems_harness as H
from fers_core import (
    FERS,
    AnalysisOrder,
    LoadCase,
    Material,
    NodalSupport,
    Node,
    Plate,
    SupportCondition,
    TemperatureLoad,
)

E, NU, ALPHA = 100e9, 0.3, 1e-5
SPOT, HALF, T = 1.0, 10.0, 1.0  # hot radius, half the sheet's side, thickness [m]
HOTTER = 100.0  # [degC]
TARGET = 50e6  # Pa (sigma_yy at D)

FX, FR = SupportCondition.fixed(), SupportCondition.free()


def _sup(ux, uy):
    return NodalSupport(
        displacement_conditions={"X": ux, "Y": uy, "Z": FX}, rotation_conditions={"X": FX, "Y": FX, "Z": FX}
    )


def build(sectors):
    """``sectors`` in the quarter turn, the rings outside the spot wider towards the edge."""
    step = math.pi / 2 / sectors
    rings_in, rings_out = sectors // 8, sectors // 2

    c = FERS()
    c.settings.analysis_options.order = AnalysisOrder.LINEAR
    mat = Material(
        name="T1", e_mod=E, g_mod=E / (2 * (1 + NU)), density=0, yield_stress=235e6, thermal_expansion=ALPHA
    )

    def radii(angle):
        edge = HALF / max(math.cos(angle), math.sin(angle))
        yield from (SPOT * k / rings_in for k in range(1, rings_in + 1))
        yield from (SPOT * (edge / SPOT) ** ((k / rings_out) ** 1.5) for k in range(1, rings_out + 1))

    middle = Node(X=0.0, Y=0.0, Z=0.0, nodal_support=_sup(FX, FX))
    spokes = []
    for i in range(sectors + 1):
        ux, uy = FX if i == sectors else FR, FX if i == 0 else FR
        angle = i * step
        spokes.append(
            [
                Node(X=r * math.cos(angle), Y=r * math.sin(angle), Z=0.0, nodal_support=_sup(ux, uy))
                for r in radii(angle)
            ]
        )

    hot = LoadCase(name="Hot spot")
    for a, b in zip(spokes, spokes[1:]):
        for k in range(rings_in + rings_out):
            nodes = [middle, a[0], b[0]] if k == 0 else [a[k - 1], a[k], b[k], b[k - 1]]
            plate = Plate(
                nodes=nodes, material=mat, thickness=T, local_x_direction=(1, 0, 0), behavior="Membrane"
            )
            c.add_plate(plate)
            if k < rings_in:
                TemperatureLoad(hot, delta_t=HOTTER, plate_element_id=plate.id)
    c.add_load_case(hot)
    return c


def sigma_yy_at_D(res):
    """sigma_yy = ny/t in the element outside the spot that is nearest to D."""
    outside = [
        p
        for p in res["loadcases"]["Hot spot"]["plate_results"].values()
        if math.hypot(p["centroid"]["X"], p["centroid"]["Y"]) > SPOT
    ]
    nearest = min(outside, key=lambda p: math.hypot(p["centroid"]["X"] - SPOT, p["centroid"]["Y"]))
    return H.membrane_stress(nearest["resultants"]["ny"], T), nearest["centroid"]


def main():
    rows = []
    for sectors in (8, 16, 32, 64):
        c = build(sectors)
        s, at = sigma_yy_at_D(H.static_results(c))
        err = H.rel_err_pct(s, TARGET)
        rows.append((sectors, c, s, err))
        print(f"{sectors:3d} sectors  sigma_yy(D) = {s / 1e6:7.3f} MPa  err {err:.2f}%  read at {at}")
    conv = ", ".join(f"{n}:{e:.1f}%" for n, _, _, e in rows)
    sectors, c, s, err = rows[2]
    here = os.path.dirname(__file__)
    d = c.to_dict(include_results=False)
    d["results"] = None
    with open(os.path.join(here, "T1.json"), "w") as fh:
        json.dump(d, fh)
    with open(os.path.join(here, "T1_result.json"), "w") as fh:
        json.dump(
            {
                "id": "T1",
                "results": [
                    {
                        "quantity": "sigma_yy at D=(1,0), just outside the hot spot",
                        "target": TARGET,
                        "fers": round(s, 1),
                        "error_pct": round(err, 3),
                        "unit": "Pa",
                        "mesh_or_modes": f"{sectors} sectors, membrane",
                    }
                ],
                "convergence": conv,
                "matched": err < 5.0,
            },
            fh,
            indent=2,
        )


if __name__ == "__main__":
    main()
