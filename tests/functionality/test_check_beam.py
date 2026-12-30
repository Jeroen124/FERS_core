"""Coverage for the check_beam EC3 builder (fers_core.builders)."""

import math

import pytest

from fers_core import Material, check_beam


def _governing_rows(beam):
    """Run the model and return (result, {row-label: value}) for the governing entity."""
    beam.run_analysis()
    res = beam.unity_check_results()
    assert res, "expected a unity-check result"
    u = res[0]
    gov = u["governing"] if isinstance(u, dict) else u.governing
    trace = (gov.get("trace") if isinstance(gov, dict) else gov.trace) or []
    rows = {}
    for st in trace:
        lbl = st.get("label") if isinstance(st, dict) else st.label
        val = st.get("value") if isinstance(st, dict) else st.value
        if isinstance(val, (int, float)):
            rows[lbl] = val
    return u, rows


def test_ec3_bending_matches_hand_calc():
    # IPE300, 6 m, S235, simply supported, UDL 10 kN/m, default ULS factor 1.5.
    # MEd = 1.5*10*36/8 = 67.5 kNm; Mc,Rd = wpl_z*fy = 6.28e-4*235e6 = 147.6 kNm.
    beam = check_beam(6.0, "IPE300", material="S235", support="simply_supported", udl=10000.0)
    _u, rows = _governing_rows(beam)
    bending_z = rows.get("Bending z (6.2.5)")
    assert bending_z is not None
    assert bending_z == pytest.approx(67.5 / 147.6, rel=0.03)  # ~0.457


def test_ec3_ltb_governs_unrestrained_beam():
    # A 6 m unrestrained IPE300 gravity beam: lateral-torsional buckling (§6.3.2)
    # governs over pure cross-section bending. Requires fers_calculations >= 0.2.42
    # (the major-axis LTB fix); an older solver reports LTB as 0.
    beam = check_beam(6.0, "IPE300", material="S235", support="simply_supported", udl=10000.0)
    _u, rows = _governing_rows(beam)
    ltb = rows.get("LTB (6.3.2)")
    bending = rows.get("Bending z (6.2.5)")
    assert ltb is not None and ltb > 0.0, f"LTB should fire on the strong axis (got {ltb})"
    assert ltb > bending, f"LTB should govern over cross-section bending ({ltb} vs {bending})"
    assert rows.get("Governing") == pytest.approx(ltb, rel=1e-6)


def test_ec3_check_id_and_schema_gate():
    # from_name section + fixed supports; validate_schema also exercises the
    # LoadCombination limit_state serialization (regression guard).
    beam = check_beam(4.0, "HEA200", material="S355", support="fixed", udl=20000.0)
    beam.validate_schema()
    u, _rows = _governing_rows(beam)
    check_id = u["check_id"] if isinstance(u, dict) else u.check_id
    assert check_id == "ec3"


def test_point_load_and_grade():
    beam = check_beam(5.0, "IPE400", support="simply_supported", point_load=30000.0)
    u, rows = _governing_rows(beam)
    assert (rows.get("Governing") or 0) > 0


def test_invalid_inputs_raise():
    with pytest.raises(ValueError):
        check_beam(-1.0, "IPE200")
    with pytest.raises(ValueError):
        check_beam(3.0, "IPE200", support="floating")


def test_a_restrained_beam_leaves_ltb_out():
    _u, rows = _governing_rows(check_beam(6.0, "IPE300", udl=10000.0, restrained=True))
    assert not rows.get("LTB (6.3.2)")
    assert rows.get("Governing") == pytest.approx(rows["Bending z (6.2.5)"], rel=1e-6)


def test_loads_in_kN_match_loads_in_N():
    def governing(beam):
        return _governing_rows(beam)[1]["Governing"]

    assert governing(check_beam(5.0, "IPE300", load_kN_per_m=12.0)) == pytest.approx(
        governing(check_beam(5.0, "IPE300", udl=12000.0)), rel=1e-12
    )
    assert governing(check_beam(5.0, "IPE300", point_load_kN=30.0)) == pytest.approx(
        governing(check_beam(5.0, "IPE300", point_load=30000.0)), rel=1e-12
    )
    with pytest.raises(ValueError):
        check_beam(5.0, "IPE300", udl=12000.0, load_kN_per_m=12.0)


def test_the_cloud_spelling_of_a_grade_is_read():
    Material.reset_counter()  # the first model of a process numbers on from the library's materials
    assert (
        check_beam(5.0, "IPE300", material="steel_S355", udl=1.0).to_dict()
        == check_beam(5.0, "IPE300", material="S355", udl=1.0).to_dict()
    )


def test_c1_reaches_the_ltb_check():
    # IPE200, 6 m, 10 kN/m x 1.35 with C1 = 1.13: M_Ed / M_b,Rd = 2.857 by 6.3.2.2 on curve a.
    _u, rows = _governing_rows(check_beam(6.0, "IPE200", udl=10000.0, uls_factor=1.35, c1=1.13))
    assert rows["LTB (6.3.2)"] == pytest.approx(2.857, rel=0.01)
    _u, steeper = _governing_rows(check_beam(6.0, "IPE200", udl=10000.0, uls_factor=1.35, c1=2.0))
    assert steeper["LTB (6.3.2)"] < rows["LTB (6.3.2)"]
    with pytest.raises(ValueError, match="c1"):
        check_beam(6.0, "IPE200", udl=10000.0, c1=0.0)


def _ltb_row(beam):
    beam.run_analysis()
    trace = beam.unity_check_results()[0]["governing"]["trace"]
    return next(step for step in trace if step["label"] == "LTB (6.3.2)")


def test_the_ltb_row_states_what_it_was_worked_with():
    # Engine 0.2.144: these were only in the row's text.
    beam = check_beam(6.0, "IPE200", udl=10000.0, uls_factor=1.35, c1=1.13)
    row = _ltb_row(beam)
    ltb = row["ltb"]
    section = beam.member_sets[0].members[0].section
    e, g, length = section.material.e_mod, section.material.g_mod, 6.0
    # Fork ends, load at the shear centre. The weak axis is local y.
    euler = math.pi**2 * e * section.i_y / length**2
    m_cr = 1.13 * euler * math.sqrt(section.i_w / section.i_y + g * section.j / euler)
    assert ltb["m_cr"] == pytest.approx(m_cr, rel=1e-6)
    assert ltb["c1"] == 1.13
    assert getattr(ltb["curve"], "value", ltb["curve"]) == "A" and ltb["alpha_lt"] == 0.21
    lam = ltb["lambda_lt"]
    phi = 0.5 * (1 + 0.21 * (lam - 0.2) + lam**2)
    assert ltb["chi_lt"] == pytest.approx(1 / (phi + math.sqrt(phi**2 - lam**2)), rel=1e-9)
    # lambda_LT^2 M_cr = W_pl f_y, and gamma_M1 = 1.0.
    assert ltb["mb_rd"] == pytest.approx(ltb["chi_lt"] * lam**2 * ltb["m_cr"], rel=1e-9)
    assert ltb["mb_rd"] == pytest.approx(row["capacity"], rel=1e-9)

    # Without a C1 it states the one it came to: about 1.13 for a uniform load.
    assert _ltb_row(check_beam(6.0, "IPE200", udl=10000.0, uls_factor=1.35))["ltb"]["c1"] == pytest.approx(
        1.13, rel=0.01
    )


def test_the_engine_refuses_a_c1_of_0():
    from fers_core.unity_checks import ec3_steel_check

    beam = check_beam(6.0, "IPE200", udl=10000.0)
    beam.add_unity_check(ec3_steel_check("zero", "C1 of 0", c1=0.0))
    with pytest.raises(RuntimeError, match="C1 is a positive factor"):
        beam.run_analysis()


def test_a_check_that_evaluates_nothing_says_why():
    # Engine 0.2.144: a ULS check without a ULS combination read Green at 0.
    beam = check_beam(6.0, "IPE300", udl=10000.0)
    for combination in beam.load_combinations:
        combination.limit_state = None
    beam.run_analysis()
    u = beam.unity_check_results()[0]
    assert getattr(u["status"], "value", u["status"]) == "NotChecked"
    assert u["message"] == "Not checked: no load combination has limit_state ULS."


def test_a_check_does_not_read_a_combination_the_solver_flags():
    # Engine 0.2.145: this pinned cantilever, a mechanism, read Green at 0.50.
    from fers_core import NodalSupport

    beam = check_beam(6.0, "IPE300", support="cantilever", udl=1000.0)
    beam.get_all_members()[0].start_node.nodal_support = NodalSupport(rotation_conditions={"Z": "Free"})
    beam.run_analysis()
    u = beam.unity_check_results()[0]
    assert getattr(u["status"], "value", u["status"]) == "Indeterminate"
    assert u["unsolved_combination_ids"] == [beam.get_all_load_combinations()[0].id]


def test_a_check_without_a_number_is_not_checked():
    # Engine 0.2.141: max() no longer drops a NaN, so this read Green with 0.2.140.
    from fers_core.unity_checks import generic_check, var, member_force, material, all_members

    beam = check_beam(6.0, "IPE300", udl=10000.0)
    beam.add_unity_check(
        generic_check(
            "nan",
            "No number",
            variables=[var("M", member_force("My", "MaxAbs")), var("fy", material("Fy"))],
            demand="max(M, sqrt(-1))",
            capacity="fy",
            applies_to=all_members(),
            limit_state="ULS",
        )
    )
    beam.run_analysis()
    u = next(u for u in beam.unity_check_results() if u["check_id"] == "nan")
    assert getattr(u["status"], "value", u["status"]) == "NotChecked"


def test_a_zero_capacity_reads_red():
    # Engine 0.2.142: the utilization was infinite, written as null, and the results did not load.
    from fers_core.unity_checks import generic_check, var, member_force, all_members

    beam = check_beam(6.0, "IPE300", udl=10000.0)
    beam.add_unity_check(
        generic_check(
            "zero",
            "Zero capacity",
            variables=[var("M", member_force("Mz", "MaxAbs"))],
            demand="M",
            capacity="0",
            applies_to=all_members(),
            limit_state="ULS",
        )
    )
    beam.run_analysis()
    u = next(u for u in beam.unity_check_results() if u["check_id"] == "zero")
    assert getattr(u["status"], "value", u["status"]) == "Red"


def test_a_load_height_needs_c2():
    from fers_core.unity_checks import ec3_steel_check

    beam = check_beam(6.0, "IPE300", udl=10000.0)
    beam.add_unity_check(ec3_steel_check("ltb", "LTB with a load height", z_g=0.15))
    with pytest.raises(RuntimeError, match="z_g = 0.15 with c2 = 0"):
        beam.run_analysis()


def _ltb_of_a_beam_in_pieces(pieces):
    # check_beam's 6 m IPE300 under 10 kN/m, cut into `pieces` members, with ltb_length = 3 m.
    from fers_core import FERS, Node, Member, MemberSet, NodalSupport, DistributedLoad, LoadCombination
    from fers_core import LimitState
    from fers_core.settings.enums import AnalysisOrder, Dimensionality
    from fers_core.unity_checks import ec3_steel_check, all_members

    section = check_beam(6.0, "IPE300").member_sets[0].members[0].section
    calc = FERS()
    calc.settings.analysis_options.dimensionality = Dimensionality.TWO_DIMENSIONAL
    calc.settings.analysis_options.order = AnalysisOrder.LINEAR
    nodes = [Node(6.0 * i / pieces, 0.0, 0.0) for i in range(pieces + 1)]
    nodes[0].nodal_support = NodalSupport(rotation_conditions={"Z": "Free"})
    nodes[-1].nodal_support = NodalSupport(
        displacement_conditions={"X": "Free"}, rotation_conditions={"Z": "Free"}
    )
    members = [Member(start_node=a, end_node=b, section=section) for a, b in zip(nodes, nodes[1:])]
    calc.add_member_set(MemberSet(members=members, ltb_length=3.0))
    lc = calc.create_load_case(name="Q")
    for m in members:
        DistributedLoad(member=m, load_case=lc, magnitude=10000.0, direction=(0.0, -1.0, 0.0))
    calc.add_load_combination(
        LoadCombination(name="ULS", load_cases_factors={lc: 1.5}, check="ULS", limit_state=LimitState.ULS)
    )
    calc.add_unity_check(ec3_steel_check("ec3", "EC3", applies_to=all_members(), limit_state="ULS"))
    _u, rows = _governing_rows(calc)
    return rows["LTB (6.3.2)"]


def test_ltb_length_does_not_depend_on_the_mesh():
    # Engine 0.2.142 gave LTB 0.55, 0.53 and 0.56 for 1, 2 and 3 pieces of the same beam.
    one = _ltb_of_a_beam_in_pieces(1)
    assert _ltb_of_a_beam_in_pieces(2) == pytest.approx(one, rel=1e-6)
    assert _ltb_of_a_beam_in_pieces(3) == pytest.approx(one, rel=1e-6)


def test_an_angle_bends_about_both_principal_axes():
    # L 100x75x10 in S235, 3 m under 5 kN/m: M = 5.625 kNm acts at 28.6 degrees to the strong
    # principal axis, so M_u = 4.94 and M_v = 2.69 kNm. With W_pl 50.21 and 22.69 cm3 and
    # chi_LT 0.647: 4.94 / (0.647 * 11.80) + 0.95 * 2.69 / 5.33 = 1.127.
    beam = check_beam(3.0, "L 100x75x10", udl=5000.0, uls_factor=1.0)
    _u, rows = _governing_rows(beam)
    assert rows["Bending y (6.2.5)"] == pytest.approx(4.94 / 11.80, rel=2e-3)
    assert rows["Bending z (6.2.5)"] == pytest.approx(2.69 / 5.33, rel=2e-3)
    assert rows["Governing"] == pytest.approx(1.127, rel=2e-3)


def test_a_channel_says_that_its_torsion_is_not_checked():
    for load in ({"udl": 5_000.0}, {"point_load": 10_000.0}):
        beam = check_beam(6.0, "UPE200", **load)
        beam.run_analysis()
        message = beam.unity_check_results()[0]["governing"]["message"]
        assert "Torsion (EN 1993-1-1 §6.2.7) is not checked" in message


def test_a_restrained_beam_is_held_in_its_plane():
    beam = check_beam(6.0, "IPE300", udl=10000.0, restrained=True)
    beam.add_modal_analysis(num_modes=1)
    beam.run_analysis()
    # One element: up and down 28.1 Hz by hand; sideways 7.6 Hz would come first.
    assert beam.resultsbundle.modal["modes"][0]["natural_frequency"] > 25.0


def test_a_rectangular_tube_buckles_sideways_on_curve_d():
    # RHS 400x200x10 in S355, 16 m, I_y 8,080 cm4, I_t 19,300 cm4, W_pl 1,480 cm3:
    # M_cr = 1.35 pi/L sqrt(E I_y G I_t) = 4,317 kNm, slenderness 0.349, chi_LT 0.887,
    # M_b,Rd = 466 kNm under P L / 4 = 480 kNm.
    row = _ltb_row(
        check_beam(16.0, "RHS 400x200x10", material="S355", point_load=120e3, uls_factor=1.0, c1=1.35)
    )
    assert getattr(row["ltb"]["curve"], "value", row["ltb"]["curve"]) == "D"
    assert row["value"] == pytest.approx(1.029, rel=2e-3)
