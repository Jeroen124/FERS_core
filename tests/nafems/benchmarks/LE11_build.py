"""NAFEMS LE11 - Solid cylinder, taper and sphere under temperature (solid).

A quarter of a hollow ball that runs through a taper into a pipe. E=210 GPa, nu=0.3,
alpha=2.3e-4 per degree. Warmed by sqrt(x^2 + y^2) + z. Symmetry on x=0 and y=0, no
displacement along z at both ends. Target: sigma_zz = -105 MPa at A=(1, 0, 0).
"""

import json
import math
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import nafems_harness as H
from fers_core import FERS, Material, SolidBody, SolidSupport, TemperatureLoad
from solid_shapes import swept

E, NU, ALPHA = 210e9, 0.3, 2.3e-4
A = (1.0, 0.0, 0.0)
TARGET = -105e6

BALL, PIPE, BALL_OUT, TAPER, PIPE_OUT, LOW, TOP, AT_Y0, AT_X0 = range(1, 10)


def _lines(pieces=16):
    """The inner and the outer side as (r, z), from the lower end up."""

    def ball(radius, to):
        turn = [to * i / pieces for i in range(pieces)]
        return [(radius * math.cos(t), radius * math.sin(t)) for t in turn]

    thin, out = math.sqrt(0.5), 1.4 * math.sqrt(0.75)
    return (
        ball(1.0, math.pi / 4) + [(thin, thin), (thin, 1.39), (thin, 1.79)],
        ball(1.4, math.pi / 6) + [(out, 0.7), (1.0, 1.39), (1.0, 1.79)],
    )


def build(size, at_a=None, pieces=16, around=24):
    """``at_a`` is a smaller size on the inside of the ball, where A is."""
    ways = [(math.cos(math.pi / 2 * k / around), math.sin(math.pi / 2 * k / around)) for k in range(around)]
    ways.append((0.0, 1.0))
    lines = [[[(r * c, r * s, z) for r, z in line] for line in _lines(pieces)] for c, s in ways]
    numbers = {"first": LOW, "last": TOP, "below": AT_Y0, "above": AT_X0}

    def face(side, i, k):
        if side == "inner":
            return PIPE if i >= pieces else BALL
        if side == "outer":
            return BALL_OUT if i < pieces else TAPER if i == pieces else PIPE_OUT
        return numbers[side]

    steel = Material(
        name="Steel",
        e_mod=E,
        g_mod=E / (2 * (1 + NU)),
        density=7850,
        yield_stress=235e6,
        thermal_expansion=ALPHA,
    )
    part = SolidBody(*swept(lines, face), steel, mesh_size=size)
    if at_a:
        part.refine([BALL], at_a)
    part.add_support(*(SolidSupport.symmetry([held]) for held in (LOW, TOP, AT_Y0, AT_X0)))
    calc = FERS()
    calc.add_solid_body(part)
    TemperatureLoad(calc.create_load_case("Heat"), solid_body=part, delta_t_formula="sqrt(X^2 + Y^2) + Z")
    return calc


def sigma_zz_at_A(calc):
    """The stress at A, which is a corner of the part, and the number of elements."""
    calc.run_analysis()
    results = calc.resultsbundle
    ((body, mesh),) = results.solid_meshes.items()
    stresses = results.loadcases["Heat"].solid_results[body].stresses
    return float(stresses[mesh.nearest(A)][2]), mesh.element_count


def main():
    rows = []
    for size, at_a in [(0.4, None), (0.4, 0.25), (0.4, 0.15)]:
        calc = build(size, at_a)
        s, many = sigma_zz_at_A(calc)
        rows.append((many, s, H.rel_err_pct(s, TARGET)))
        print(f"{many:5d} elements  sigma_zz(A) = {s / 1e6:8.3f} MPa  target -105  err {rows[-1][2]:.2f}%")
    many, s, err = rows[-1]
    here = os.path.dirname(__file__)
    model = calc.to_dict(include_results=False)
    model["results"] = None
    with open(os.path.join(here, "LE11.json"), "w") as fh:
        json.dump(model, fh)
    with open(os.path.join(here, "LE11_result.json"), "w") as fh:
        json.dump(
            {
                "id": "LE11",
                "results": [
                    {
                        "quantity": "sigma_zz at A=(1,0,0)",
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
