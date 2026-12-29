"""Coverage for the check_strut EC3 compression builder (fers_core.builders)."""

import math

import pytest

from fers_core import Material, check_strut
from fers_core.members.section import Section

S390 = Material(name="S390GD", e_mod=210e9, g_mod=81e9, density=7850, yield_stress=390e6)


def brace_section():
    """The cold-formed plain channel this builder was written for."""
    return Section.create_u_section(
        "C 80x50x3",
        S390,
        h=0.080,
        b=0.050,
        t_f=0.003,
        t_w=0.003,
        r=0.003,
        fabrication="cold_formed",
        # Classification depends on the stress state, so it is opt-in. This
        # section is going into a strut.
        classify_for="compression",
    )


def _rows(model):
    res = model.unity_check_results()
    assert res, "expected a unity-check result"
    u = res[0]
    gov = u["governing"] if isinstance(u, dict) else u.governing
    trace = (gov.get("trace") if isinstance(gov, dict) else gov.trace) or []
    out = {}
    for st in trace:
        label = st.get("label") if isinstance(st, dict) else st.label
        out[label] = st
    return u, gov, out


def _f(step, key):
    return step.get(key) if isinstance(step, dict) else getattr(step, key, None)


def test_the_section_arrives_carrying_its_own_ec3_block():
    """Nothing downstream has to know it is class 4 - the factory derived it."""
    sec = brace_section()
    assert sec.ec3["section_class"] == 4
    assert sec.ec3["buckling_curve_y"] == "C"
    assert sec.ec3["buckling_curve_z"] == "C"
    assert sec.ec3["a_eff"] == pytest.approx(473.9e-6, abs=1.0e-6)
    # A channel's shear centre lies on its axis of symmetry, local z: z_s
    # carries the 32 mm offset and y_s is exactly 0.
    assert sec.y_s == 0.0
    assert sec.z_s == pytest.approx(-0.03226, abs=1e-4)


def test_a_class_4_strut_is_checked_on_its_effective_area():
    strut = check_strut(1.5, brace_section(), material=S390, axial_load=10_000.0)
    strut.run_analysis()
    _, gov, rows = _rows(strut)

    # N_c,Rd = A_eff * f_y = 473.9 mm2 * 390 MPa = 184.8 kN, not the gross 205.1 kN.
    assert _f(rows["Axial (6.2.3/4)"], "capacity") == pytest.approx(184.8e3, rel=2e-3)
    assert "effective section properties" in (
        (gov.get("message") if isinstance(gov, dict) else gov.message) or ""
    )


def test_torsional_flexural_buckling_governs_a_short_channel():
    """A channel's shear centre is well off its centroid, so 6.3.1.4 is the check
    that decides it until the weak-axis flexural mode overtakes it."""
    short = check_strut(0.6, brace_section(), material=S390, axial_load=10_000.0)
    short.run_analysis()
    _, _, rows = _rows(short)
    assert "Torsional-flexural buckling (6.3.1.4)" in rows
    assert _f(rows["Governing"], "formula") == "Torsional-flexural buckling (6.3.1.4)"

    long = check_strut(2.5, brace_section(), material=S390, axial_load=10_000.0)
    long.run_analysis()
    _, _, rows = _rows(long)
    assert _f(rows["Governing"], "formula") == "Flexural buckling (6.3.1)"


def test_capacity_is_independent_of_the_probe_load():
    """Every sub-check is linear in the axial force when there is no moment, so
    the allowable must not depend on what we happened to push with."""
    sec = brace_section()
    a = check_strut(1.5, sec, material=S390, axial_load=1_000.0)
    a.run_analysis()
    b = check_strut(1.5, sec, material=S390, axial_load=90_000.0)
    b.run_analysis()
    assert a.compression_capacity() == pytest.approx(b.compression_capacity(), rel=1e-9)


def test_capacity_matches_the_closed_form_at_2500_mm():
    """Hand calc, EN 1993-1-1 6.3.1 with curve c (alpha = 0.49):

    N_cr,y   = pi^2 E I_y / L^2, I_y = 133 623 mm4, L = 2.5 m -> 44.3 kN
    lambda   = sqrt(A_eff f_y / N_cr) = sqrt(473.9e-6 * 390e6 / 44.3e3)
    chi      = 1 / (phi + sqrt(phi^2 - lambda^2))
    N_b,Rd   = chi * A_eff * f_y
    """
    sec = brace_section()
    strut = check_strut(2.5, sec, material=S390, axial_load=10_000.0)
    strut.run_analysis()

    n_cr = math.pi**2 * 210e9 * sec.i_y / 2.5**2
    a_eff = sec.ec3["a_eff"]
    lam = math.sqrt(a_eff * 390e6 / n_cr)
    phi = 0.5 * (1.0 + 0.49 * (lam - 0.2) + lam**2)
    chi = 1.0 / (phi + math.sqrt(phi**2 - lam**2))
    expected = chi * a_eff * 390e6

    assert strut.compression_capacity() == pytest.approx(expected, rel=1e-6)


def test_effective_length_factor_reaches_the_check():
    """k = 2 on a 1 m strut has to land on the same answer as a 2 m strut."""
    sec = brace_section()
    scaled = check_strut(1.0, sec, material=S390, axial_load=10_000.0, k_y=2.0, k_z=2.0)
    scaled.run_analysis()
    plain = check_strut(2.0, sec, material=S390, axial_load=10_000.0)
    plain.run_analysis()
    # k_y/k_z act on the flexural row only; without k_t the torsional length is
    # still the member length, so only that row is comparable here.
    _, _, rows_scaled = _rows(scaled)
    _, _, rows_plain = _rows(plain)
    assert _f(rows_scaled["Flexural buckling (6.3.1)"], "capacity") == pytest.approx(
        _f(rows_plain["Flexural buckling (6.3.1)"], "capacity"), rel=1e-9
    )


def test_k_t_carries_the_torsional_length_too():
    """With every length factor at 2, a 1 m strut has to reproduce a 2 m strut
    outright - envelope included, not just the flexural row.

    This is what k_t is for. Scaling k_y and k_z alone leaves 6.3.1.4 forming
    N_cr,T over the un-scaled member length, and on a channel that row is often
    the one that governs, so the envelope came out unconservative with no sign
    that anything had been missed.
    """
    # 0.3 m doubled to 0.6 m, the length the test above pins as 6.3.1.4's own -
    # at 2 m the flexural row governs and k_t would have nothing to move.
    sec = brace_section()
    scaled = check_strut(0.3, sec, material=S390, axial_load=10_000.0, k_y=2.0, k_z=2.0, k_t=2.0)
    scaled.run_analysis()
    plain = check_strut(0.6, sec, material=S390, axial_load=10_000.0)
    plain.run_analysis()
    assert scaled.compression_capacity() == pytest.approx(plain.compression_capacity(), rel=1e-9)
    _, _, rows = _rows(scaled)
    assert _f(rows["Governing"], "formula") == "Torsional-flexural buckling (6.3.1.4)"

    # ... and leaving k_t behind really does read higher, so the assertion above
    # is not passing for want of anything to measure.
    partial = check_strut(0.3, sec, material=S390, axial_load=10_000.0, k_y=2.0, k_z=2.0)
    partial.run_analysis()
    assert partial.compression_capacity() > scaled.compression_capacity()


def test_rejects_nonsense_inputs():
    sec = brace_section()
    with pytest.raises(ValueError):
        check_strut(0.0, sec, material=S390)
    with pytest.raises(ValueError):
        check_strut(1.0, sec, material=S390, axial_load=-5.0)


def _strut_held_halfway(section, axial_load):
    # A 3 m pin-ended strut, cut at mid-height by a support that holds it sideways and against twist.
    from fers_core import FERS, LimitState, LoadCombination, Member, MemberSet, NodalLoad, NodalSupport, Node
    from fers_core.unity_checks import all_members, ec3_steel_check

    def fork(x_free):
        return NodalSupport(
            displacement_conditions={"X": "Free" if x_free else "Fixed", "Y": "Fixed", "Z": "Fixed"},
            rotation_conditions={"X": "Fixed", "Y": "Free", "Z": "Free"},
        )

    calc = FERS()
    nodes = [Node(x, 0.0, 0.0) for x in (0.0, 1.5, 3.0)]
    for node, x_free in zip(nodes, (False, True, True)):
        node.nodal_support = fork(x_free)
    members = [Member(start_node=a, end_node=b, section=section) for a, b in zip(nodes, nodes[1:])]
    calc.add_member_set(MemberSet(members=members))
    lc = calc.create_load_case(name="N")
    NodalLoad(node=nodes[-1], load_case=lc, magnitude=axial_load, direction=(-1.0, 0.0, 0.0))
    calc.add_load_combination(
        LoadCombination(name="ULS", load_cases_factors={lc: 1.0}, check="ULS", limit_state=LimitState.ULS)
    )
    calc.add_unity_check(
        ec3_steel_check(
            "ec3",
            "EC3",
            applies_to=all_members(),
            limit_state="ULS",
            include_buckling=True,
            include_ltb=False,
        )
    )
    return calc


def test_a_support_halfway_up_halves_the_buckling_lengths():
    # Engine 0.2.142 kept all three lengths at 3 m: a support inside a member set did not count.
    short = check_strut(1.5, "HEA200", axial_load=200e3)
    held = _strut_held_halfway(short.member_sets[0].members[0].section, 200e3)
    held.run_analysis()
    short.run_analysis()
    u_held, _, _ = _rows(held)
    u_short, _, _ = _rows(short)
    assert _f(u_held, "max_utilization") == pytest.approx(_f(u_short, "max_utilization"), rel=1e-6)


S355 = Material(name="S355", e_mod=210e9, g_mod=81e9, density=7850, yield_stress=355e6)
S420 = Material(name="S420", e_mod=210e9, g_mod=81e9, density=7850, yield_stress=420e6)


def _box_of_plates(side):
    return Section.create_rhs("Box", S355, h=side, b=side, t=0.010, fabrication="welded")


@pytest.mark.parametrize(
    "section, material, length, load, utilization, section_class",
    [
        # A 5,383 mm2, I_y 1,336 cm4: N_cr 1,731 kN, slenderness 1.143, chi 0.462 on curve c.
        ("HEA200", S420, 4.0, 1200e3, 1.149, "Class 3"),
        # A 11,600 mm2, I 16,274 cm4: N_cr 5,272 kN, slenderness 0.884, chi 0.672 on curve b.
        (_box_of_plates(0.300), S355, 8.0, 2500e3, 0.904, "Class 2"),
        # The plates are 346 mm between the welds: c/t 34.6 > 34.2, rho 0.943, A_eff 13,454 mm2,
        # slenderness 0.263, chi 0.978 on curve b.
        (_box_of_plates(0.366), S355, 3.0, 3000e3, 0.642, "Class 4"),
    ],
    ids=["HEA200 in S420", "box 300", "box 366"],
)
def test_a_column_takes_the_curve_of_its_steel_and_make(
    section, material, length, load, utilization, section_class
):
    strut = check_strut(length, section, material=material, axial_load=load)
    strut.run_analysis()
    u, gov, _ = _rows(strut)
    assert _f(u, "max_utilization") == pytest.approx(utilization, rel=2e-3)
    assert _f(gov, "message").startswith(section_class)
