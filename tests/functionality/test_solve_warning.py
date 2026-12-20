"""A solve whose numbers must not be used says so, and a plane frame can be held in its plane."""

import math
import warnings

import pytest

from fers_core import (
    FERS,
    AnalysisOrder,
    Material,
    Member,
    MemberSet,
    NodalLoad,
    NodalSupport,
    Node,
    Section,
    SolveWarning,
)
from fers_core.results.nodes import NodeForces
from fers_core.supports.supportcondition import SupportConditionType

E, I_STRONG, I_WEAK = 210e9, 3692e-8, 1336e-8
HEIGHT, AXIAL, PUSH = 10.0, 120_000.0, 100.0
FIXED, FREE = SupportConditionType.FIXED, SupportConditionType.FREE


def _section():
    steel = Material(name="S235", e_mod=E, g_mod=81e9, density=7850.0, yield_stress=235e6)
    return Section(name="HEA200", material=steel, i_y=I_WEAK, i_z=I_STRONG, j=21e-8, area=53.8e-4)


def _column():
    """A 10 m cantilever in the XY plane, strong axis in the plane, built in 3D.

    120 kN sits between its two Euler loads: pi^2 EI / (2L)^2 is 69 kN about the
    weak axis (out of the plane) and 191 kN about the strong one (in it).
    """
    model = FERS()
    model.settings.analysis_options.order = AnalysisOrder.NONLINEAR
    model.settings.analysis_options.include_shear_deformation = False
    section = _section()
    nodes = [Node(0.0, HEIGHT * i / 4, 0.0) for i in range(5)]
    nodes[0].nodal_support = NodalSupport()
    members = [
        Member(start_node=a, end_node=b, section=section, rotation_angle=90) for a, b in zip(nodes, nodes[1:])
    ]
    model.add_member_set(MemberSet(members=members))
    case = model.create_load_case(name="P")
    NodalLoad(node=nodes[-1], load_case=case, magnitude=AXIAL, direction=(0, -1, 0))
    NodalLoad(node=nodes[-1], load_case=case, magnitude=PUSH, direction=(1, 0, 0))
    model.create_load_combination("ULS", {case: 1.0}, limit_state="ULS")
    return model, nodes


def _solve(model):
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        model.run_analysis()
    return [w for w in caught if issubclass(w.category, SolveWarning)]


def test_an_unheld_plane_frame_warns_and_names_the_fix():
    model, _nodes = _column()
    (warning,) = _solve(model)
    text = str(warning.message)
    assert text.startswith("Do not use these results")
    assert "second_order_instability" in text
    assert "XY plane" in text and "hold_out_of_plane()" in text
    # The numbers are still there: the warning is all that stands between them and a report.
    assert model.resultsbundle.loadcombinations["ULS"].errors_and_warnings.errors


def test_a_mechanism_verdict_in_the_plane_names_no_out_of_plane_hold():
    # 400 N bends a 7 m cantilever of 1e-8 m^4 by 22 m, past its own size, so the engine
    # calls it singular_model; it moved in its plane alone, which its members hold.
    rod = Section(name="Rod", material=_section().material, i_y=1e-8, i_z=1e-8, j=1e-8, area=1e-4)
    model = FERS()
    nodes = [Node(float(i), 0.0, 0.0) for i in range(8)]
    nodes[0].nodal_support = NodalSupport()
    model.add_member_set(
        MemberSet(members=[Member(start_node=a, end_node=b, section=rod) for a, b in zip(nodes, nodes[1:])])
    )
    case = model.create_load_case(name="P")
    NodalLoad(node=nodes[-1], load_case=case, magnitude=400.0, direction=(0, -1, 0))
    (warning,) = _solve(model)
    text = str(warning.message)
    assert "singular_model" in text
    assert "hold_out_of_plane()" not in text


def test_a_mechanism_that_turns_out_of_the_plane_names_the_hold():
    # A beam pinned onto a support that lets it turn, a moment about Y there: the node
    # turns out of the XY plane (ry, not dz), and the hold is the fix.
    from fers_core import MemberHinge, NodalMoment

    model = FERS()
    model.settings.analysis_options.order = AnalysisOrder.LINEAR
    a, b = Node(0.0, 0.0, 0.0), Node(2.0, 0.0, 0.0)
    a.nodal_support = NodalSupport()
    b.nodal_support = NodalSupport(rotation_conditions={"X": "Free", "Y": "Free", "Z": "Free"})
    pin = MemberHinge(hinge_type="PIN", rotational_release_my=0.0, rotational_release_mz=0.0)
    model.add_member_set(
        MemberSet(members=[Member(start_node=a, end_node=b, section=_section(), end_hinge=pin)])
    )
    case = model.create_load_case(name="M")
    NodalMoment(node=b, load_case=case, magnitude=500.0, direction=(0, 1, 0))
    (warning,) = _solve(model)
    text = str(warning.message)
    assert "singular_model" in text
    assert "hold_out_of_plane()" in text


def test_held_in_its_plane_it_solves_to_the_beam_column_formula():
    model, nodes = _column()
    model.hold_out_of_plane()
    assert _solve(model) == []
    result = model.resultsbundle.loadcombinations["ULS"]
    assert result.errors_and_warnings.errors == []
    assert result.solver_diagnostics.converged is True

    # Tip sway of a cantilever under P and H: H L^3 / (3EI) * 3 (tan u - u) / u^3, u = L sqrt(P / EI).
    u = HEIGHT * math.sqrt(AXIAL / (E * I_STRONG))
    expected = PUSH * HEIGHT**3 / (3 * E * I_STRONG) * 3 * (math.tan(u) - u) / u**3
    tip = result.displacement_nodes[str(nodes[-1].id)]
    assert tip.dx == pytest.approx(expected, rel=0.001)
    assert abs(tip.dz) < 1e-12
    # At a tolerance of 0.01 the sway was 3.6 % short and the base held 99.19 N of the 100 N pushed.
    base = result.reaction_nodes[str(nodes[0].id)].nodal_forces
    assert base.fx == pytest.approx(-PUSH, abs=0.1)


def test_a_p_delta_sway_does_not_grow_as_the_column_shortens():
    # Engine 0.2.146: P-Delta read the axial force off the extension, P/(1 - eps), so a
    # column a hundred times thinner (eps 1e-2 here) swayed 1.8 % further at P/Pcr 0.63.
    from fers_core.settings.enums import NonlinearMethod

    sways = []
    for area in (53.8e-4, 53.8e-6):
        model, nodes = _column()
        model.hold_out_of_plane()
        model.settings.analysis_options.nonlinear_method = NonlinearMethod.P_DELTA
        model.get_all_members()[0].section.area = area
        assert _solve(model) == []
        result = model.resultsbundle.loadcombinations["ULS"]
        sways.append(result.displacement_nodes[str(nodes[-1].id)].dx)
        base = result.reaction_nodes[str(nodes[0].id)].nodal_forces
        assert base.fy == pytest.approx(AXIAL, rel=1e-6)
    assert sways[1] == pytest.approx(sways[0], rel=1e-4)


def test_hold_out_of_plane_adds_only_the_out_of_plane_holds():
    model, nodes = _column()
    model.hold_out_of_plane()
    support = nodes[2].nodal_support
    assert [support.displacement_conditions[a].condition_type for a in "XYZ"] == [FREE, FREE, FIXED]
    assert [support.rotation_conditions[a].condition_type for a in "XYZ"] == [FIXED, FIXED, FREE]
    # The free nodes share one support; the base keeps its own.
    assert nodes[1].nodal_support is nodes[4].nodal_support
    assert nodes[1].nodal_support is not nodes[0].nodal_support
    assert model._free_out_of_plane("XY") == []


def test_hold_out_of_plane_keeps_what_a_support_does_in_the_plane():
    model = FERS()
    pin = NodalSupport(rotation_conditions={"X": "Free", "Y": "Free", "Z": "Free"})
    roller = NodalSupport(
        displacement_conditions={"X": "Free", "Z": 2.0e6}, rotation_conditions={"Z": "Free"}
    )
    start, end = Node(0, 0, 0, nodal_support=pin), Node(6, 0, 0, nodal_support=roller)
    model.add_member_set(MemberSet(members=[Member(start_node=start, end_node=end, section=_section())]))
    model.hold_out_of_plane()
    assert [pin.rotation_conditions[a].condition_type for a in "XYZ"] == [FIXED, FIXED, FREE]
    assert roller.displacement_conditions["X"].condition_type is FREE
    # A spring out of the plane already holds it.
    assert roller.displacement_conditions["Z"].condition_type is SupportConditionType.SPRING


def test_hold_out_of_plane_needs_a_plane():
    model = FERS()
    section = _section()
    a, b, c = Node(0, 0, 0, nodal_support=NodalSupport()), Node(1, 2, 0), Node(1, 2, 3)
    members = [Member(start_node=start, end_node=end, section=section) for start, end in ((a, b), (b, c))]
    model.add_member_set(MemberSet(members=members))
    with pytest.raises(ValueError, match="plane"):
        model.hold_out_of_plane()
    model.hold_out_of_plane("xy")
    assert c.nodal_support.displacement_conditions["Z"].condition_type is FIXED


def test_a_clean_solve_does_not_warn():
    model, _nodes = _column()
    model.settings.analysis_options.order = AnalysisOrder.LINEAR
    assert _solve(model) == []


def test_solver_blocks_read_by_attribute_and_by_key():
    model, _nodes = _column()
    _solve(model)
    result = model.resultsbundle.loadcombinations["ULS"]
    (error,) = result.errors_and_warnings.errors
    assert error.code == error["code"] == "second_order_instability"
    assert result.solver_diagnostics.converged is result.solver_diagnostics["converged"]
    assert type(result.to_dict()["errors_and_warnings"]) is dict
    with pytest.raises(AttributeError):
        result.errors_and_warnings.no_such_field


def test_results_print_as_numbers():
    forces = NodeForces.from_dict({"fx": -100.0, "fy": 120000.0, "mz": 2372.123456})
    assert repr(forces) == "NodeForces(fx=-100, fy=120000, fz=0, mx=0, my=0, mz=2372.12, bw=0)"

    # What a loaded result hands out: the read-only classes print the same way.
    model, nodes = _column()
    model.hold_out_of_plane()
    _solve(model)
    result = model.resultsbundle.loadcombinations["ULS"]
    base = repr(result.reaction_nodes[str(nodes[0].id)])
    assert base.startswith("ReactionNodeResult(support_id=1, location=NodeLocation(X=0, Y=0, Z=0), ")
    assert repr(result.displacement_nodes[str(nodes[-1].id)]).startswith("NodeDisplacement(dx=0.011")
    member = repr(result.member_results["1"])
    assert member.startswith("MemberResult(") and "local_start_forces=NodeForces(fx=" in member
    assert "object at 0x" not in base + member
