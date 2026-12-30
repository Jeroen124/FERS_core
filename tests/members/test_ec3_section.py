"""EN 1993-1-1 classification and EN 1993-1-5 effective areas.

Every expected value here is a hand calculation against the code clauses, not a
capture of what the module happens to return.
"""

import math

import pytest

from fers_core import Material, Section
from fers_core.members.ec3_section import (
    angle_class,
    buckling_curves,
    channel_plates,
    effective_section,
    epsilon,
    i_plates,
    older_curves,
    plate_class,
    plate_rho,
    rhs_plates,
    tube_class,
)

# The brace this module was written for: a cold-formed plain channel,
# 80 x 50 x 3, in S390GD. Gross area from a meshed section-properties run.
CHANNEL = dict(h=0.080, b=0.050, t_f=0.003, t_w=0.003, r=0.003)
CHANNEL_A_GROSS = 526.0e-6
S390 = 390.0e6


def test_epsilon_matches_the_definition():
    assert epsilon(235.0e6) == pytest.approx(1.0)
    assert epsilon(355.0e6) == pytest.approx(math.sqrt(235.0 / 355.0), rel=1e-12)
    assert epsilon(S390) == pytest.approx(0.77625, abs=5e-6)
    with pytest.raises(ValueError):
        epsilon(0.0)


def test_table_5_2_limits_at_the_boundaries():
    eps = 1.0  # S235
    # Internal: 33 / 38 / 42
    assert plate_class("internal", 33.0, eps) == 1
    assert plate_class("internal", 33.01, eps) == 2
    assert plate_class("internal", 38.0, eps) == 2
    assert plate_class("internal", 42.0, eps) == 3
    assert plate_class("internal", 42.01, eps) == 4
    # Outstand: 9 / 10 / 14
    assert plate_class("outstand", 9.0, eps) == 1
    assert plate_class("outstand", 10.0, eps) == 2
    assert plate_class("outstand", 14.0, eps) == 3
    assert plate_class("outstand", 14.01, eps) == 4


def test_en_1993_1_5_reduction_factors():
    eps = 1.0
    # Internal, psi = 1: plateau at lambda_p = 0.5 + sqrt(0.03) = 0.6732, which
    # is c/t = 0.6732 * 28.4 * 2 = 38.24.
    rho, lam = plate_rho("internal", 38.0, eps)
    assert lam == pytest.approx(38.0 / (28.4 * 2.0), rel=1e-12)
    assert rho == 1.0
    rho, lam = plate_rho("internal", 60.0, eps)
    assert lam == pytest.approx(60.0 / 56.8, rel=1e-12)
    assert rho == pytest.approx((lam - 0.22) / lam**2, rel=1e-12)

    # Outstand, psi = 1: plateau at lambda_p = 0.748, i.e. c/t = 13.93. Note
    # that this sits just BELOW the class 3 limit of 14 eps, so the raw factor
    # already dips under 1 while the element is still class 3 - which is why
    # effective_section() reduces class 4 elements only.
    rho, _ = plate_rho("outstand", 13.9, eps)
    assert rho == 1.0
    rho, _ = plate_rho("outstand", 14.0, eps)
    assert rho < 1.0
    rho, lam = plate_rho("outstand", 25.0, eps)
    assert lam == pytest.approx(25.0 / (28.4 * math.sqrt(0.43)), rel=1e-12)
    assert rho == pytest.approx((lam - 0.188) / lam**2, rel=1e-12)
    assert rho < 1.0


def test_channel_flat_widths_are_the_notional_flats():
    web, top, bottom = channel_plates(**CHANNEL)
    # web: h - 2*t_f - 2*r ; flange: b - t_w - r
    assert web.c == pytest.approx(0.068)
    assert top.c == pytest.approx(0.044)
    assert bottom.c == pytest.approx(0.044)
    assert web.kind == "internal"
    assert top.kind == "outstand"


def test_channel_80x50x3_s390_is_class_4_on_the_flanges():
    """Hand calc: eps = 0.77625.

    web      c/t = 68/3  = 22.67 <= 33 eps = 25.61          -> class 1, rho = 1
    flange   c/t = 44/3  = 14.67 >  14 eps = 10.87          -> class 4
             lambda_p = 14.667 / (28.4 * 0.77625 * 0.65574) = 1.0146
             rho      = (1.0146 - 0.188) / 1.0146^2         = 0.8030
             b_eff    = 0.8030 * 44                         = 35.3 mm
    A_eff = 526.0 - 2 * (1 - 0.8030) * 44 * 3               = 474.0 mm2
    """
    es = effective_section(channel_plates(**CHANNEL), CHANNEL_A_GROSS, S390)

    web, top, bottom = es.elements
    assert web.section_class == 1
    assert web.rho == 1.0
    for fl in (top, bottom):
        assert fl.section_class == 4
        assert fl.lambda_p == pytest.approx(1.0146, abs=5e-4)
        assert fl.rho == pytest.approx(0.8030, abs=5e-4)
        assert fl.b_eff == pytest.approx(0.0353, abs=5e-5)

    assert es.section_class == 4
    assert es.is_class4
    assert es.a_eff == pytest.approx(474.0e-6, abs=0.5e-6)
    assert es.area_ratio == pytest.approx(0.901, abs=1e-3)


def test_effective_centroid_shifts_toward_the_web():
    """Losing the flange tips pulls the centroid back across the section.

    The channel is symmetric about local z, so nothing moves along y; the flange
    tips both sit on the +z side, so the shift has to be negative.
    """
    es = effective_section(channel_plates(**CHANNEL), CHANNEL_A_GROSS, S390)
    assert es.e_n_y == pytest.approx(0.0, abs=1e-12)
    assert es.e_n_z < 0.0
    assert abs(es.e_n_z) == pytest.approx(0.0034, abs=2e-4)


def test_a_class_1_to_3_element_is_never_reduced():
    """rho dips below 1 just inside the class 3 limit; applying it there would
    double-count the slenderness, so only class 4 elements get reduced."""
    # An outstand at exactly c/t = 14 eps is class 3, yet its raw factor has
    # already left the plateau (which ends at c/t = 13.93).
    eps = epsilon(235.0e6)
    assert plate_class("outstand", 14.0, eps) == 3
    rho_raw, _ = plate_rho("outstand", 14.0, eps)
    assert rho_raw < 1.0, "the raw factor does dip below 1 here"

    # A stocky I-section: everything class 1-3, so A_eff == A_gross exactly.
    plates = i_plates(h=0.300, b=0.150, t_f=0.0107, t_w=0.0071, r=0.015)
    es = effective_section(plates, 53.8e-4, 235.0e6)
    assert es.section_class <= 3
    assert es.a_eff == pytest.approx(53.8e-4, rel=1e-12)
    assert es.e_n_y == pytest.approx(0.0, abs=1e-12)
    assert es.e_n_z == pytest.approx(0.0, abs=1e-12)


def test_rhs_walls_are_all_internal():
    plates = rhs_plates(h=0.100, b=0.050, t=0.005, r_out=0.010)
    assert [p.kind for p in plates] == ["internal"] * 4
    es = effective_section(plates, 13.4e-4, 235.0e6)
    assert es.section_class == 1


def test_rhs_walls_have_the_c_over_t_the_tube_tables_print():
    # Hot-finished RHS 200x100x8 (corners 1.5t) prints c_w/t 22.0 and c_f/t 9.5; cold-formed
    # RHS 100x50x3 (corners 2t) prints c_w/t 30.3. Both take c = h - 3t.
    hot = rhs_plates(h=0.200, b=0.100, t=0.008, r_out=0.012)
    cold = rhs_plates(h=0.100, b=0.050, t=0.003, r_out=0.006)
    assert (hot[0].c / 0.008, hot[2].c / 0.008) == pytest.approx((22.0, 9.5))
    assert cold[0].c / 0.003 == pytest.approx(30.3, abs=0.05)


def test_tube_and_angle_use_their_own_table_5_2_sheets():
    # CHS: class boundaries at 50 / 70 / 90 eps^2.
    assert tube_class(d=0.1143, t=0.005, f_y=235.0e6) == 1  # d/t = 22.9
    assert tube_class(d=0.1143, t=0.0018, f_y=235.0e6) == 2  # d/t = 63.5
    assert tube_class(d=0.1143, t=0.0014, f_y=235.0e6) == 3  # d/t = 81.6
    assert tube_class(d=0.1143, t=0.001, f_y=235.0e6) == 4  # d/t = 114
    # Angle: both conditions must hold.
    assert angle_class(h=0.100, b=0.100, t=0.010, f_y=235.0e6) == 3  # 10.0 / 10.0
    assert angle_class(h=0.100, b=0.100, t=0.005, f_y=235.0e6) == 4  # 20.0 > 15


# Table 6.2 as (weak, strong): local z is the strong axis here, the table's y-y.
TABLE_6_2 = [
    # kind, make, h, b, t_f, S235 to S420, S460
    ("i", "hot_rolled", 0.500, 0.300, 0.040, ("b", "a"), ("a0", "a0")),
    ("i", "hot_rolled", 0.500, 0.300, 0.041, ("c", "b"), ("a", "a")),
    ("i", "hot_rolled", 0.350, 0.300, 0.100, ("c", "b"), ("a", "a")),
    ("i", "hot_rolled", 0.350, 0.300, 0.101, ("d", "d"), ("c", "c")),
    ("i", "welded", 0.500, 0.300, 0.040, ("c", "b"), ("c", "b")),
    ("i", "welded", 0.500, 0.300, 0.041, ("d", "c"), ("d", "c")),
    ("rhs", "hot_finished", 0.200, 0.100, None, ("a", "a"), ("a0", "a0")),
    ("rhs", "cold_formed", 0.200, 0.100, None, ("c", "c"), ("c", "c")),
    ("rhs", "welded", 0.200, 0.100, None, ("b", "b"), ("b", "b")),
    ("chs", "hot_finished", 0.200, 0.200, None, ("a", "a"), ("a0", "a0")),
    ("chs", "cold_formed", 0.200, 0.200, None, ("c", "c"), ("c", "c")),
    ("channel", "hot_rolled", 0.200, 0.075, 0.0115, ("c", "c"), ("c", "c")),
    ("t", "welded", 0.200, 0.200, 0.010, ("c", "c"), ("c", "c")),
    ("solid", "hot_rolled", 0.100, 0.050, None, ("c", "c"), ("c", "c")),
    ("angle", "hot_rolled", 0.100, 0.100, None, ("b", "b"), ("b", "b")),
]


@pytest.mark.parametrize("kind, make, h, b, t_f, up_to_s420, s460", TABLE_6_2)
def test_buckling_curves_follow_table_6_2(kind, make, h, b, t_f, up_to_s420, s460):
    def curves(f_y):
        return buckling_curves(kind, make, f_y, h=h, b=b, t_f=t_f)[:2]

    # S450 (440 MPa) is in neither column.
    assert {curves(f_y) for f_y in (235.0e6, 355.0e6, 420.0e6, 440.0e6)} == {up_to_s420}
    assert curves(460.0e6) == s460


def test_an_unknown_make_is_refused():
    with pytest.raises(ValueError, match="cold_formed"):
        buckling_curves("rhs", "cold-formed", 235.0e6)


def test_lt_curve_follows_table_6_4():
    """The solver evaluates the §6.3.2.2 general case, whose curves are Table 6.4."""
    lt = lambda **kw: buckling_curves("i", "hot_rolled", 235.0e6, **kw)[2]  # noqa: E731
    # Rolled I: a up to h/b = 2, b beyond.
    assert lt(h=0.300, b=0.150, t_f=0.0107) == "a"  # IPE300, h/b = 2.0
    assert lt(h=0.4534, b=0.1899, t_f=0.0127) == "b"  # UB 457x191x67, h/b = 2.39
    assert lt(h=0.300, b=0.300, t_f=0.019) == "a"  # HEB300
    # Welded I: c up to h/b = 2, d beyond.
    assert buckling_curves("i", "welded", 235.0e6, h=0.300, b=0.300, t_f=0.019)[2] == "c"
    assert buckling_curves("i", "welded", 235.0e6, h=0.900, b=0.300, t_f=0.019)[2] == "d"
    # Channels, angles and tubes are "other cross-sections".
    assert buckling_curves("channel", "hot_rolled", 235.0e6)[2] == "d"
    assert buckling_curves("angle", "hot_rolled", 235.0e6)[2] == "d"
    for make in ("hot_finished", "cold_formed", "welded"):
        assert buckling_curves("rhs", make, 235.0e6, h=0.200, b=0.100)[2] == "d"


def test_a_square_tube_keeps_its_column_curve_sideways():
    # §6.3.2.1(2): it does not buckle sideways, but the solver works the row out.
    for make, curve in (("hot_finished", "a"), ("cold_formed", "c"), ("welded", "b")):
        assert buckling_curves("rhs", make, 235.0e6, h=0.200, b=0.200)[2] == curve


# FERS 0.2.118 wrote these: the kind, its size, the grade in MPa, and the three curves.
SAVED = [
    ("RectHollow", 0.4, 0.2, 355.0, "AAA", "a/a/d"),
    ("RectHollow", 0.3, 0.2, 235.0, "CCC", "c/c/d"),
    ("RectHollow", 0.2, 0.2, 235.0, "AAA", None),
    ("RectHollow", 0.2, 0.2, 420.0, ("A0", "A0", "A0"), "a/a/a"),
    ("RectHollow", 0.3, 0.2, 460.0, ("A0", "A0", "A0"), "a0/a0/d"),
    ("RoundHollow", 0.2, 0.2, 355.0, "AAA", None),
    ("IShape", 0.19, 0.2, 420.0, "AAA", "c/b/a"),
    ("IShape", 0.19, 0.2, 460.0, "AAA", None),
    ("IShape", 0.19, 0.2, 355.0, "CBA", None),
    (None, 0.1, 0.075, 235.0, "BBB", "b/b/d"),
]


@pytest.mark.parametrize("kind, h, b, grade, curves, right", SAVED)
@pytest.mark.parametrize("units", ["m", "mm"])
def test_a_saved_model_says_which_curves_are_of_an_older_version(kind, h, b, grade, curves, right, units):
    per_m, per_mpa = (1.0, 1.0e6) if units == "m" else (1000.0, 1.0)
    section = {
        "name": "saved",
        "material": 1,
        "h": h * per_m,
        "b": b * per_m,
        "i_yz": None if kind else -6.6e-7 * per_m**4,
        "ec3": {f"buckling_curve_{axis}": curve for axis, curve in zip(("y", "z", "lt"), curves)},
        "profile": {"kind": kind, "t_f": 0.01 * per_m} if kind else None,
    }
    note = older_curves(
        {
            "settings": {
                "unit_settings": {"lengthUnit": units, "pressureUnit": "Pa" if units == "m" else "MPa"}
            },
            "model": {"materials": [{"id": 1, "yield_stress": grade * per_mpa}], "sections": [section]},
        }
    )
    assert note is None if right is None else f"saved ({'/'.join(curves).lower()}, right is {right})" in note


def test_a_model_of_this_version_has_no_older_curves():
    steel = Material("S420", 210e9, 81e9, 7850, 420e6)
    made = [
        Section.from_name(name, steel)
        for name in ("RHS 400x200x10", "L 100x75x10", "HEA200", "SHS 200x200x8")
    ]
    made += [
        Section.create_rhs("box", steel, 0.3, 0.2, 0.01, fabrication=make)
        for make in ("welded", "cold_formed")
    ]
    sections = [{**s.to_dict(), "material": 1} for s in made]
    assert (
        older_curves({"model": {"materials": [{"id": 1, "yield_stress": 420e6}], "sections": sections}})
        is None
    )
