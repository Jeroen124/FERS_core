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


def _bends_off(r_out, t):
    """What rounding one right-angle bend takes off a sharp-cornered outline."""
    r_in = max(r_out - t, 0.0)
    return (1.0 - math.pi / 4.0) * (r_out**2 - r_in**2)


# The cold-formed Z drew its bottom flange out and back along one line, so it had
# no thickness: Z 200x75x20x2 enclosed 0.708 of its area. The C without lips cut
# both flange tips at 45 degrees. Neither drew its bends.
@pytest.mark.parametrize("r_out", [0.0, 0.004])
@pytest.mark.parametrize(
    "name, commands, h, b1, b2, lip, t",
    [
        (
            "C lipped",
            lambda r: ShapePath.create_cfs_c_profile(0.2, 0.075, 0.02, 0.002, r),
            0.2,
            0.075,
            0.075,
            0.02,
            0.002,
        ),
        (
            "C plain",
            lambda r: ShapePath.create_cfs_c_profile(0.2, 0.075, 0.0, 0.002, r),
            0.2,
            0.075,
            0.075,
            0.0,
            0.002,
        ),
        (
            "Z lipped",
            lambda r: ShapePath.create_cfs_z_profile(0.2, 0.075, 0.075, 0.02, 0.002, r),
            0.2,
            0.075,
            0.075,
            0.02,
            0.002,
        ),
        (
            "Z plain",
            lambda r: ShapePath.create_cfs_z_profile(0.2, 0.075, 0.075, 0.0, 0.002, r),
            0.2,
            0.075,
            0.075,
            0.0,
            0.002,
        ),
        (
            "Z unequal",
            lambda r: ShapePath.create_cfs_z_profile(0.2, 0.09, 0.06, 0.02, 0.002, r),
            0.2,
            0.09,
            0.06,
            0.02,
            0.002,
        ),
    ],
)
def test_cold_formed_outline_encloses_the_section(name, commands, h, b1, b2, lip, t, r_out):
    loops, pen_to_arc = _loops(commands(r_out))

    assert len(loops) == 1
    assert max(pen_to_arc, default=0.0) < 1e-12
    assert not _crosses_itself(loops[0])

    lips = 2 * (lip - t) * t if lip > t else 0.0
    bends = 4 if lip > t else 2
    area = h * t + (b1 - t) * t + (b2 - t) * t + lips - bends * _bends_off(r_out, t)
    assert abs(_signed_area(loops[0])) == pytest.approx(area, rel=2e-3)


def test_cold_formed_outline_encloses_the_meshed_area():
    pytest.importorskip("sectionproperties")
    from fers_core.members.material import Material
    from fers_core.members.section import Section

    steel = Material(name="S355", e_mod=210e9, g_mod=80.77e9, density=7850, yield_stress=355e6)
    for section in (
        Section.create_cfs_c("C", steel, h=0.2, b=0.075, lip=0.02, t=0.002, r_out=0.004),
        Section.create_cfs_z("Z", steel, h=0.2, b_top=0.075, b_bot=0.075, lip=0.02, t=0.002, r_out=0.004),
    ):
        loops, _ = _loops(section.shape_path.shape_commands)
        assert abs(_signed_area(loops[0])) == pytest.approx(section.area, rel=0.01)


def _drawn_properties(loops):
    """Area, centroid (y, z) and centroidal (i_y, i_z, i_yz) of an outline, holes taken out."""
    a = s_y = s_z = s_yy = s_zz = s_yz = 0.0
    for k, loop in enumerate(loops):
        area = _signed_area(loop)
        weight = math.copysign(1.0, area) * (1.0 if k == 0 else -1.0)
        for (y0, z0), (y1, z1) in zip(loop, loop[1:] + loop[:1]):
            c = weight * (y0 * z1 - y1 * z0)
            a += c / 2.0
            s_y += (y0 + y1) * c / 6.0
            s_z += (z0 + z1) * c / 6.0
            s_yy += (y0 * y0 + y0 * y1 + y1 * y1) * c / 12.0
            s_zz += (z0 * z0 + z0 * z1 + z1 * z1) * c / 12.0
            s_yz += (y0 * z1 + 2.0 * y0 * z0 + 2.0 * y1 * z1 + y1 * z0) * c / 24.0
    y_c, z_c = s_y / a, s_z / a
    return a, y_c, z_c, s_zz - a * z_c**2, s_yy - a * y_c**2, s_yz - a * y_c * z_c


def _steel():
    from fers_core.members.material import Material

    return Material(name="S235", e_mod=210e9, g_mod=81e9, density=7850, yield_stress=235e6)


def _section(make):
    pytest.importorskip("sectionproperties")
    from fers_core.members.section import Section

    return make(Section, _steel())


# A viewer moves the outline by -(centroid_y, centroid_z) to put the centroid on the
# member axis. The centroid was stored crossed, and the C, Z and angle were meshed
# away from their outlines: channels, angles, Cs and Zs were drawn 18 to 47 mm off it.
@pytest.mark.parametrize(
    "make",
    [
        pytest.param(lambda S, m: S.create_u_section("U", m, 0.18, 0.075, 0.0105, 0.0055, 0.012), id="U"),
        pytest.param(lambda S, m: S.from_name("UPE200", m), id="UPE200"),
        pytest.param(lambda S, m: S.from_name("PFC 300x100x46", m), id="PFC"),
        pytest.param(lambda S, m: S.from_name("L 150x90x10", m), id="L unequal"),
        # The outline leaves the toe radii out: 0.2 mm on this one.
        pytest.param(
            lambda S, m: S.create_angle_section("L", m, 0.1, 0.1, 0.01, 0.012, 0.006), id="L toe radii"
        ),
        pytest.param(lambda S, m: S.create_cfs_c("C", m, 0.2, 0.075, 0.02, 0.002, 0.004), id="C lipped"),
        pytest.param(lambda S, m: S.create_cfs_c("C", m, 0.2, 0.075, 0.0, 0.002, 0.004), id="C plain"),
        pytest.param(
            lambda S, m: S.create_cfs_z("Z", m, 0.2, 0.075, 0.075, 0.02, 0.002, 0.004), id="Z lipped"
        ),
        pytest.param(
            lambda S, m: S.create_cfs_z("Z", m, 0.2, 0.09, 0.06, 0.02, 0.002, 0.004), id="Z unequal"
        ),
        pytest.param(lambda S, m: S.create_cfs_z("Z", m, 0.2, 0.075, 0.075, 0.0, 0.002, 0.0), id="Z plain"),
        pytest.param(lambda S, m: S.from_name("IPE200", m), id="IPE200"),
    ],
)
def test_the_stored_centroid_is_the_drawn_one(make):
    section = _section(make)
    loops, _ = _loops(section.shape_path.shape_commands)
    _, y_c, z_c, *_ = _drawn_properties(loops)
    size = max(section.h, section.b)
    assert section.centroid_y == pytest.approx(y_c, abs=3e-3 * size)
    assert section.centroid_z == pytest.approx(z_c, abs=3e-3 * size)


# The Z was meshed turned over, its top flange down: i_yz and principal_axis_angle
# had the other sign, and with unequal flanges so had y_s.
@pytest.mark.parametrize("b_top, b_bot", [(0.075, 0.075), (0.09, 0.06)])
def test_the_z_is_meshed_as_it_is_drawn(b_top, b_bot):
    section = _section(lambda S, m: S.create_cfs_z("Z", m, 0.2, b_top, b_bot, 0.02, 0.002, 0.004))
    loops, _ = _loops(section.shape_path.shape_commands)
    _, _, _, i_y, i_z, i_yz = _drawn_properties(loops)

    assert i_yz > 0.0
    assert section.i_yz == pytest.approx(i_yz, rel=0.01)
    mohr = math.degrees(0.5 * math.atan2(-2.0 * i_yz, i_y - i_z))
    assert section.principal_axis_angle == pytest.approx(mohr, abs=0.5)
