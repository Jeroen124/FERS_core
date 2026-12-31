"""NAFEMS LE10 - Thick plate under pressure (solid).

The quarter of a plate between the two ellipses of LE1, 0.6 m thick. E=210 GPa, nu=0.3.
1 MPa on its upper face. Symmetry on x=0 and y=0; the outer side is held along x and y, and at
half its height along z too. Target: sigma_yy = -5.38 MPa at D=(2, 0, 0.6).
"""

import json
import math
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import nafems_harness as H
from fers_core import FERS, Material, SolidBody, SolidLoad, SolidSupport
from solid_shapes import swept

E, NU = 210e9, 0.3
INNER, OUTER = (2.0, 1.0), (3.25, 2.75)  # semi-axes
THICK = 0.6
PRESSURE = 1e6
D = (2.0, 0.0, THICK)
TARGET = -5.38e6

INSIDE, LOW, AT_Y0, AT_X0, BELOW, TOP, HIGH = range(1, 8)  # LOW and HIGH: outside, below and above the middle


def _ellipse(axes, z, pieces=32):
    turn = [math.pi / 2 * i / pieces for i in range(pieces + 1)]
    line = [(axes[0] * math.cos(t), axes[1] * math.sin(t), z) for t in turn]
    line[-1] = (0.0, axes[1], z)
    return line


def build(size, at_d=None):
    """``at_d`` is a smaller size around the inside, where D is."""
    numbers = {"inner": INSIDE, "first": AT_Y0, "last": AT_X0, "below": BELOW, "above": TOP}
    points, triangles, faces = swept(
        [(_ellipse(INNER, z), _ellipse(OUTER, z)) for z in (0.0, THICK / 2, THICK)],
        lambda side, i, k: numbers.get(side) or (LOW, HIGH)[k],
    )
    steel = Material(name="Steel", e_mod=E, g_mod=E / (2 * (1 + NU)), density=7850, yield_stress=235e6)
    plate = SolidBody(points, triangles, faces, steel, mesh_size=size)
    if at_d:
        plate.refine([INSIDE], at_d)
    plate.add_support(
        SolidSupport.symmetry([AT_X0]),
        SolidSupport.symmetry([AT_Y0]),
        SolidSupport.axes([LOW, HIGH], "XY"),
        SolidSupport.axes([LOW, HIGH], "Z", shared_edge=True),
    )
    calc = FERS()
    calc.add_solid_body(plate)
    SolidLoad.pressure(calc.create_load_case("Pressure"), plate, [TOP], PRESSURE)
    return calc


def sigma_yy_at_D(calc):
    """The stress at D, which is a corner of the plate, and the number of elements."""
    calc.run_analysis()
    results = calc.resultsbundle
    ((body, mesh),) = results.solid_meshes.items()
    stresses = results.loadcases["Pressure"].solid_results[body].stresses
    return float(stresses[mesh.nearest(D)][1]), mesh.element_count


def main():
    rows = []
    for size, at_d in [(0.8, 0.3), (0.6, 0.2), (0.5, 0.2)]:
        calc = build(size, at_d)
        s, many = sigma_yy_at_D(calc)
        rows.append((many, s, H.rel_err_pct(s, TARGET)))
        print(f"{many:5d} elements  sigma_yy(D) = {s / 1e6:7.4f} MPa  target -5.38  err {rows[-1][2]:.2f}%")
    many, s, err = rows[-1]
    here = os.path.dirname(__file__)
    model = calc.to_dict(include_results=False)
    model["results"] = None
    with open(os.path.join(here, "LE10.json"), "w") as fh:
        json.dump(model, fh)
    with open(os.path.join(here, "LE10_result.json"), "w") as fh:
        json.dump(
            {
                "id": "LE10",
                "results": [
                    {
                        "quantity": "sigma_yy at D=(2,0,0.6)",
                        "target": TARGET,
                        "fers": round(s, 1),
                        "error_pct": round(err, 3),
                        "unit": "Pa",
                        "mesh_or_modes": f"{many} tetrahedra",
                    }
                ],
                "convergence": ", ".join(f"{n}:{e:.1f}%" for n, _, e in rows),
                "matched": err < 5.0,
            },
            fh,
            indent=2,
        )


if __name__ == "__main__":
    main()
