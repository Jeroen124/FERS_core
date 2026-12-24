"""Columns that are hinged at their tops, and rods that only pull, against statics."""

import pytest

from fers_core import (
    FERS,
    AnalysisOrder,
    MaterialLibrary,
    Member,
    MemberHinge,
    MemberSet,
    NodalLoad,
    NodalSupport,
    Node,
    Section,
)


def first_order():
    model = FERS()
    model.settings.analysis_options.order = AnalysisOrder.LINEAR
    model.settings.analysis_options.include_shear_deformation = False
    return model


def solved(model, members, loads):
    model.add_member_set(MemberSet(members))
    case = model.create_load_case("Q")
    for node, force, direction in loads:
        NodalLoad(node, case, force, direction)
    model.run_analysis()
    result = model.resultsbundle.loadcases["Q"]
    said = result.errors_and_warnings
    assert said is None or said.errors == said.warnings == []
    return result


@pytest.mark.parametrize("weight", [0.0, 20e3])
def test_two_columns_under_a_hinged_beam_share_the_push(weight):
    model = first_order()
    steel = MaterialLibrary.S235()
    column, beam = Section.from_name("HEA140", steel), Section.from_name("IPE180", steel)
    hinge = MemberHinge(hinge_type="Pinned", rotational_release_my=0.0, rotational_release_mz=0.0)
    feet = [Node(x, 0, 0, nodal_support=NodalSupport()) for x in (0, 6)]
    tops = [Node(x, 4, 0) for x in (0, 6)]
    members = [Member(a, b, column, end_hinge=hinge) for a, b in zip(feet, tops)]
    members.append(Member(*tops, beam, start_hinge=hinge, end_hinge=hinge))
    loads = [(tops[0], 1000.0, (1, 0, 0))]
    loads += [(top, weight, (0, -1, 0)) for top in tops if weight]

    result = solved(model, members, loads)

    by_hand = 500.0 * 4**3 / (3 * steel.e_mod * min(column.i_y, column.i_z))
    # The beam shortens a little, so only the mean of the two is that of the formula.
    sway = sum(result.displacement_nodes[str(top.id)].dx for top in tops) / 2
    assert sway == pytest.approx(by_hand, rel=1e-6)
    for foot in feet:
        assert abs(result.reaction_nodes[str(foot.id)].nodal_forces.mz) == pytest.approx(2000.0, rel=1e-3)


@pytest.mark.parametrize("pretension", [None, 1.0, 5e3])
def test_a_rod_with_a_pretension_hangs_slack_where_it_would_push(pretension):
    """A bay of 4 x 3 m on pins, with 100 kN sideways: one diagonal carries 125 kN."""
    model = first_order()
    steel = MaterialLibrary.S355()
    bar = Section.from_name("HEA140", steel)
    rod = Section(name="Rod", material=steel, i_y=1e-8, i_z=1e-8, j=1e-8, area=3e-4)
    pin = NodalSupport(rotation_conditions={k: "Free" for k in "XYZ"})
    in_plane = NodalSupport(
        displacement_conditions={"X": "Free", "Y": "Free", "Z": "Fixed"},
        rotation_conditions={k: "Free" for k in "XYZ"},
    )
    a, d = Node(0, 0, 0, nodal_support=pin), Node(4, 0, 0, nodal_support=pin)
    b, c = Node(0, 3, 0, nodal_support=in_plane), Node(4, 3, 0, nodal_support=in_plane)
    pulls, slack = (
        Member(p, q, rod, member_type="Tension", pretension=pretension) for p, q in ((a, c), (d, b))
    )
    frame = [Member(p, q, bar, member_type="Truss") for p, q in ((a, b), (b, c), (d, c))]

    result = solved(model, [*frame, pulls, slack], [(b, 100e3, (1, 0, 0))])

    assert result.member_results[str(pulls.id)].N_start == pytest.approx(125e3, rel=1e-6)
    assert result.member_results[str(slack.id)].N_start == pytest.approx(0.0, abs=1.0)
