"""M_cr of the steel check where the moment jumps inside a member, and between braces along equal spans."""

import pytest

from fers_core import (
    FERS,
    AnalysisOrder,
    Dimensionality,
    DistributedLoad,
    Material,
    Member,
    MemberPointMoment,
    MemberSet,
    NodalMoment,
    NodalSupport,
    Node,
    Section,
)
from fers_core.unity_checks import ec3_steel_check


def _beam(xs, held, **lengths):
    """An IPE300 through `xs` under 3 kN/m, on supports at `held` that also hold it sideways and in twist."""
    model = FERS()
    model.settings.analysis_options.dimensionality = Dimensionality.TWO_DIMENSIONAL
    model.settings.analysis_options.order = AnalysisOrder.LINEAR
    steel = Material(name="S355", e_mod=210e9, g_mod=81e9, density=0.0, yield_stress=355e6)
    section = Section.from_name("IPE300", steel)
    nodes = [Node(x, 0.0, 0.0) for x in xs]
    for node in nodes:
        if node.X in held:
            slides = {} if node.X == xs[0] else {"displacement_conditions": {"X": "Free"}}
            node.nodal_support = NodalSupport(rotation_conditions={"Z": "Free"}, **slides)
    members = [Member(a, b, section=section) for a, b in zip(nodes, nodes[1:])]
    model.add_member_set(MemberSet(members=members, **lengths))
    case = model.create_load_case("load")
    for member in members:
        DistributedLoad(member=member, load_case=case, magnitude=3e3)
    model.create_load_combination("ULS", {case: 1.0}, limit_state="ULS")
    model.add_unity_check(ec3_steel_check("steel", "Bending"))
    return model, nodes, members, case


def _critical_moments(model):
    model.run_analysis()
    rows = model.unity_check_results()[0]["per_entity"]
    return [next(step["ltb"]["m_cr"] for step in row["trace"] if step.get("ltb")) for row in rows]


def test_a_bracket_on_a_member_counts_as_at_a_node():
    turn = {"magnitude": 40e3, "direction": (0.0, 0.0, -1.0)}
    drawn_as_one, _, (member,), case = _beam([0.0, 8.0], (0.0, 8.0))
    MemberPointMoment(member, case, position=5.8 / 8.0, **turn)
    in_two, nodes, _, case = _beam([0.0, 5.8, 8.0], (0.0, 8.0))
    NodalMoment(node=nodes[1], load_case=case, **turn)

    # Engine 0.2.179 read 13 % more for the beam in one piece.
    assert _critical_moments(drawn_as_one) == pytest.approx(_critical_moments(in_two)[:1], rel=1e-3)


def test_spans_that_mirror_each_other_read_the_same():
    supports = [5.0 * i for i in range(12)]
    model, *_ = _beam(supports, supports, ltb_length=3.75)
    spans = _critical_moments(model)
    assert len(spans) == 11
    assert spans == pytest.approx(spans[::-1], rel=1e-3)
