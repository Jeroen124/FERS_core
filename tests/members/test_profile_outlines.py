"""
The outlines the ShapePath generators draw, measured as a reader draws them:
every arc must start where the pen is, no loop may cross itself, and a hollow
section's outer loop minus its hole must enclose the section's area.

create_rhs_profile swept its corner arcs the wrong way: each ended inside the
section, 2r from where the next arc began, and RHS 60x40x2 with 4 mm corners
enclosed 0.91e-4 m2 instead of 3.74e-4.
"""

import math

import pytest

from fers_core.members.shapepath import ShapePath

ARC_STEP = math.radians(2.0)


def _loops(commands):
    """Closed (y, z) polygons, and the distance from the pen to each arc's start."""
    loops, pen_to_arc = [], []
    points = []
    for c in commands:
        if c.command == "moveTo":
            if points:
                loops.append(points)
            points = [(c.y, c.z)]
        elif c.command == "lineTo":
            points.append((c.y, c.z))
        elif c.command == "arcTo":

            def at(theta):
                return (c.center_y + c.r * math.cos(theta), c.center_z + c.r * math.sin(theta))

            sweep = c.theta1 - c.theta0
            steps = math.ceil(abs(sweep) / ARC_STEP)
            pen_to_arc.append(math.dist(points[-1], at(c.theta0)))
            points.extend(at(c.theta0 + sweep * i / steps) for i in range(1, steps + 1))
        elif c.command == "closePath":
            loops.append(points)
            points = []
    if points:
        loops.append(points)

    for loop in loops:
        if math.dist(loop[0], loop[-1]) < 1e-12:
            loop.pop()
    return loops, pen_to_arc


def _signed_area(loop):
    return 0.5 * sum(y0 * z1 - y1 * z0 for (y0, z0), (y1, z1) in zip(loop, loop[1:] + loop[:1]))


def _crosses_itself(loop):
    def side(a, b, c):
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])

    edges = list(zip(loop, loop[1:] + loop[:1]))
    for i, (a, b) in enumerate(edges):
        # The next edge shares a point, and so does the last with the first.
        for c, d in edges[i + 2 : len(edges) - (1 if i == 0 else 0)]:
            if side(a, b, c) * side(a, b, d) < 0 and side(c, d, a) * side(c, d, b) < 0:
                return True
    return False


def _rounded_rectangle(h, b, r):
    return h * b - (4.0 - math.pi) * r * r


@pytest.mark.parametrize(
    "h, b, t, r_out, r_in",
    [
        (0.060, 0.040, 0.002, 0.004, None),  # RHS 60x40x2
        (0.040, 0.040, 0.002, 0.004, None),  # SHS 40x40x2
        (0.100, 0.050, 0.005, 0.005, None),  # r_out = t: the hole has sharp corners
        (0.200, 0.100, 0.008, 0.0, None),
        (0.080, 0.080, 0.005, 0.0075, 0.005),  # hot-finished, EN 10210-2: 1.5t outside, 1.0t inside
    ],
)
def test_rhs_outline_encloses_the_tube(h, b, t, r_out, r_in):
    loops, pen_to_arc = _loops(ShapePath.create_rhs_profile(h=h, b=b, t=t, r_out=r_out, r_in=r_in))
    outer, hole = loops

    assert max(pen_to_arc, default=0.0) < 1e-12
    assert not _crosses_itself(outer)
    assert not _crosses_itself(hole)

    if r_in is None:
        r_in = max(0.0, r_out - t)
    area_outer = _rounded_rectangle(h, b, r_out)
    area_hole = _rounded_rectangle(h - 2 * t, b - 2 * t, r_in)
    assert abs(_signed_area(outer)) == pytest.approx(area_outer, rel=1e-4)
    assert abs(_signed_area(hole)) == pytest.approx(area_hole, rel=1e-4)
    assert abs(_signed_area(outer)) - abs(_signed_area(hole)) == pytest.approx(
        area_outer - area_hole, rel=0.01
    )

    # The hole runs the other way round, as create_chs_profile draws it.
    assert _signed_area(outer) * _signed_area(hole) < 0


@pytest.mark.parametrize(
    "commands, area",
    [
        (
            ShapePath.create_ipe_profile(h=0.200, b=0.100, t_f=0.0085, t_w=0.0056, r=0.012),
            2 * 0.100 * 0.0085 + (0.200 - 2 * 0.0085) * 0.0056 + (4 - math.pi) * 0.012**2,
        ),
        (
            ShapePath.create_u_profile(h=0.200, b=0.080, t_f=0.011, t_w=0.006, r=0.013),
            2 * 0.080 * 0.011 + (0.200 - 2 * 0.011) * 0.006 + 2 * (1 - math.pi / 4) * 0.013**2,
        ),
        (
            ShapePath.create_angle_profile(h=0.100, b=0.065, t=0.007, r_root=0.010),
            (0.100 + 0.065 - 0.007) * 0.007 + (1 - math.pi / 4) * 0.010**2,
        ),
        (
            ShapePath.create_chs_profile(d=0.0483, t=0.0032),
            math.pi / 4 * (0.0483**2 - (0.0483 - 2 * 0.0032) ** 2),
        ),
    ],
    ids=["ipe", "u", "angle", "chs"],
)
def test_other_generators_with_arcs_enclose_their_section(commands, area):
    loops, pen_to_arc = _loops(commands)

    assert max(pen_to_arc) < 1e-12
    assert not any(_crosses_itself(loop) for loop in loops)
    enclosed = abs(_signed_area(loops[0])) - sum(abs(_signed_area(loop)) for loop in loops[1:])
    assert enclosed == pytest.approx(area, rel=2e-3)
