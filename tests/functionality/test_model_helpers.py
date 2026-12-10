"""The model-building helpers: dead load from member weight, and model patterns."""

import copy
from collections import Counter

import pytest

from fers_core import (
    FERS,
    BucklingRestraint,
    LoadCase,
    Material,
    Member,
    MemberSet,
    MemberType,
    NodalLoad,
    NodalSupport,
    Node,
    ScissorHinge,
    Section,
    SurfaceLoad,
)
from fers_core.builders import create_beam
from fers_core.loads.surfaceload import SurfaceLoadVertex
from tests.functionality.test_round_trip import VARIANTS, kitchen_sink

G = 9.81


def _steel():
    return Material(name="S355", e_mod=210e9, g_mod=81e9, density=7850.0, yield_stress=355e6)


# LoadCase.apply_deadload_to_members


def test_dead_load_is_the_members_weight_spread_over_its_length():
    FERS()
    section = Section(name="box", material=_steel(), i_y=2e-5, i_z=2e-5, j=1e-6, area=2.0e-3)
    member = Member(Node(0.0, 0.0, 0.0), Node(5.0, 0.0, 0.0), section=section)
    case = LoadCase(name="Dead")

    (load,) = LoadCase.apply_deadload_to_members([member], case, (0.0, 1.0, 0.0))

    # 7850 kg/m³ x 2.0e-3 m² = 15.7 kg/m, so 154.017 N/m; 770.085 N over the 5 m.
    assert load.magnitude == pytest.approx(-154.017)
    assert load.magnitude * member.length() == pytest.approx(-member.weight * G)
    assert (load.start_frac, load.end_frac) == (0, 1)
    assert case.distributed_loads == [load]


def test_a_given_weight_is_the_members_total_mass():
    FERS()
    section = Section(name="box", material=_steel(), i_y=2e-5, i_z=2e-5, j=1e-6, area=2.0e-3)
    member = Member(Node(0.0, 0.0, 0.0), Node(5.0, 0.0, 0.0), section=section, weight=500.0)
    (load,) = LoadCase.apply_deadload_to_members([member], LoadCase(name="Dead"), "Y")
    assert load.magnitude == pytest.approx(-G * 100.0)  # 500 kg over 5 m
    assert load.direction == (0.0, 1.0, 0.0)


def test_dead_load_direction_must_be_a_vector_or_an_axis():
    FERS()
    member = Member(Node(0.0, 0.0, 0.0), Node(1.0, 0.0, 0.0), member_type=MemberType.RIGID)
    with pytest.raises(ValueError, match="X, Y, Z"):
        LoadCase.apply_deadload_to_members([member], LoadCase(name="Dead"), "W")


def test_dead_load_reactions_equal_the_solvers_own_self_weight():
    helper = create_beam(5.0, "IPE180")
    LoadCase.apply_deadload_to_members(helper.members, helper.load_cases[0], "Y")
    helper.run_analysis()
    applied = sum(r.nodal_forces.fy for r in helper.resultsbundle.loadcases["Load"].reaction_nodes.values())

    solver = create_beam(5.0, "IPE180")
    solver.settings.analysis_options.enable_self_weight = True
    solver.run_analysis()
    computed = solver.resultsbundle.loadcases["Self-weight"].reaction_nodes.values()

    mass = sum(member.weight for member in helper.members)
    assert applied == pytest.approx(mass * G, rel=1e-9)
    assert applied == pytest.approx(sum(r.nodal_forces.fy for r in computed), rel=1e-9)


# FERS.create_combined_model_pattern


def _portal() -> FERS:
    model = FERS()
    steel = _steel()
    section = Section(name="box", material=steel, i_y=2e-5, i_z=2e-5, j=1e-6, area=5e-3)
    left_base = Node(0.0, 0.0, 0.0, nodal_support=NodalSupport())
    left_top = Node(0.0, 3.0, 0.0)
    right_top = Node(4.0, 3.0, 0.0)
    right_base = Node(4.0, 0.0, 0.0, nodal_support=NodalSupport())
    column = Member(left_base, left_top, section=section)
    beam = Member(left_top, right_top, section=section, end_offset={"Y": -0.1}, reference_member=column)
    other_column = Member(right_base, right_top, section=section)
    tie = Member(left_base, right_top, section=section, member_type=MemberType.TENSION)
    bracket = Member(right_top, Node(4.0, 3.0, 0.5), member_type=MemberType.RIGID)
    model.add_member_set(
        MemberSet(
            members=[column, beam, other_column, tie, bracket],
            buckling_restraints=[BucklingRestraint(left_top.id, restrains_local_y=True)],
            buckling_length_y=3.0,
        )
    )
    return model


def test_every_copy_of_a_pattern_has_its_own_ids():
    original = _portal()
    original_members = original.get_all_members()
    original_nodes = original.get_all_nodes()

    combined = FERS.create_combined_model_pattern(original, 3, (5.0, 0.0, 0.0))

    members = combined.get_all_members()
    nodes = combined.get_all_nodes()
    assert len(combined.member_sets) == 3
    assert len(members) == 3 * len(original_members)
    assert len({member.id for member in members}) == len(members)
    # The solver needs node ids 1..n without gaps.
    assert sorted(node.id for node in nodes) == list(range(1, 3 * len(original_nodes) + 1))
    assert [member.id for member in original_members] == [member.id for member in members[:5]]
    assert Counter(member.member_type for member in members) == Counter(
        {MemberType.NORMAL: 9, MemberType.TENSION: 3, MemberType.RIGID: 3}
    )

    new_node = Node(0.0, 9.0, 0.0)
    assert new_node.id not in {node.id for node in nodes}


def test_a_copy_refers_to_its_own_members_and_nodes():
    combined = FERS.create_combined_model_pattern(_portal(), 3, (5.0, 0.0, 0.0))
    for member_set in combined.member_sets:
        column, beam = member_set.members[:2]
        assert beam.reference_member is column
        assert beam.end_offset == {"X": 0.0, "Y": -0.1, "Z": 0.0}
        (restraint,) = member_set.buckling_restraints
        assert restraint.node_id == column.end_node.id
        assert member_set.buckling_length_y == 3.0
    x_of_left_base = [member_set.members[0].start_node.X for member_set in combined.member_sets]
    assert x_of_left_base == [0.0, 5.0, 10.0]


def test_a_pattern_keeps_the_originals_settings_and_solves():
    original = _portal()
    original.settings.unit_settings.force_unit = "kN"
    combined = FERS.create_combined_model_pattern(original, 2, (5.0, 0.0, 0.0))
    assert combined.settings is not original.settings
    assert combined.settings.unit_settings.force_unit == "kN"

    load = combined.create_load_case("Wind")
    NodalLoad(combined.member_sets[1].members[1].end_node, load, 1.0, (1.0, 0.0, 0.0))
    combined.run_analysis()
    reactions = combined.resultsbundle.loadcases["Wind"].reaction_nodes
    assert sum(r.nodal_forces.fx for r in reactions.values()) == pytest.approx(-1.0)


def test_a_member_in_two_sets_is_copied_once():
    original = _portal()
    column, beam = original.member_sets[0].members[:2]
    original.add_member_set(MemberSet(members=[column, beam], classification="knee"))
    combined = FERS.create_combined_model_pattern(original, 2, (5.0, 0.0, 0.0))
    assert len(combined.get_all_members()) == 2 * len(original.get_all_members())
    frame, knee = combined.member_sets[2:]
    assert knee.members == frame.members[:2]


def test_a_pattern_keeps_the_scissor_hinges():
    original = _portal()
    beam = original.member_sets[0].members[1]
    original.member_sets[0].scissor_hinge = ScissorHinge(rotational_release_x=0.0)
    original.member_sets[0].scissor_hinge_nodes = [beam.end_node]
    _, copied = FERS.create_combined_model_pattern(original, 2, (5.0, 0.0, 0.0)).member_sets
    assert copied.scissor_hinge is original.member_sets[0].scissor_hinge
    assert copied.scissor_hinge_nodes == [copied.members[1].end_node]


# FERS.translate_model and FERS.translate_member_set

SHIFT = (5.0, 1.0, -2.0)


def _moved_document(document: dict) -> dict:
    """``document`` with every position in it moved by SHIFT, and nothing else."""
    document = copy.deepcopy(document)
    dx, dy, dz = SHIFT
    points = list(document["model"]["nodes"])
    for case in document["analysis"]["load_cases"]:
        for load in case["surface_loads"]:
            points += load["polygon"]
    for point in points:
        point.update(X=point["X"] + dx, Y=point["Y"] + dy, Z=point["Z"] + dz)
    workspace = document["model"]["workspace"]
    for entry in workspace["work_axes"] + workspace["work_planes"]:
        entry["origin_x"] += dx
        entry["origin_y"] += dy
        entry["origin_z"] += dz
    for case in document["analysis"]["imperfection_cases"]:
        for sway in case["sway_imperfections"]:
            sway["reference_point"] = [a + b for a, b in zip(sway["reference_point"], SHIFT)]
    return document


def _renumbered(document: dict) -> dict:
    """The member sets, members and nodes of ``document``, numbered in order."""
    model = copy.deepcopy(document["model"])
    node = {entry["id"]: i for i, entry in enumerate(model["nodes"])}
    member = {entry["id"]: i for i, entry in enumerate(model["members"])}
    for entry in model["nodes"]:
        entry["id"] = node[entry["id"]]
    for entry in model["members"]:
        entry["id"] = member[entry["id"]]
        for key in ("start_node_id", "end_node_id", "reference_node"):
            entry[key] = node.get(entry[key])
        entry["reference_member"] = member.get(entry["reference_member"])
    for i, entry in enumerate(model["member_sets"]):
        entry["id"] = i
        entry["member_ids"] = [member[m] for m in entry["member_ids"]]
        for restraint in entry["buckling_restraints"]:
            restraint["node_id"] = node[restraint["node_id"]]
        if "scissor_hinge_nodes" in entry:
            entry["scissor_hinge_nodes"] = [node[n] for n in entry["scissor_hinge_nodes"]]
    return model


def _holding(member_set) -> FERS:
    model = FERS(reset_counters=False)
    model.add_member_set(member_set)
    return model


@pytest.mark.parametrize("buckling,results", VARIANTS)
def test_a_moved_model_is_the_original_at_another_place(buckling, results):
    """kitchen_sink() sets every input field, so a field the copy loses shows here."""
    original = kitchen_sink(buckling, results)
    before = original.to_dict()
    moved = FERS.translate_model(original, SHIFT)
    assert moved.to_dict() == _moved_document(before)
    assert original.to_dict() == before


def test_a_moved_model_keeps_what_no_member_set_names():
    original = _portal()
    loose = Member(Node(9.0, 0.0, 0.0), Node(9.0, 3.0, 0.0), section=original.members[0].section, weight=42.0)
    original.add_member(loose)
    moved = FERS.translate_model(original, SHIFT)
    assert moved.to_dict() == _moved_document(original.to_dict())
    assert moved.members[0].weight == 42.0
    assert Member.find_members_with_node(moved.members[0].start_node) == [moved.members[0]]


def test_a_moved_model_shares_nothing_with_the_original():
    original = kitchen_sink()
    before = original.to_dict()
    moved = FERS.translate_model(original, SHIFT)
    moved.members[0].section.area = 1.0
    moved.members[0].start_offset["X"] = 9.0
    moved.settings.unit_settings.force_unit = "kN"
    moved.load_cases[0].nodal_loads[0].magnitude = 0.0
    moved.model.nodes[0].nodal_support = None
    assert moved.nodes[0].nodal_support is None
    assert original.to_dict() == before


def test_a_point_is_moved_once_however_often_it_is_used():
    model = _portal()
    corners = [SurfaceLoadVertex(x, 3.0, 0.0) for x in (0.0, 2.0, 4.0)]
    roof = model.create_load_case("Roof")
    for magnitude in (1.0, 2.0):
        SurfaceLoad(roof, corners, magnitude)
    # Two objects for one node: the same id at the same place.
    twin = Node(4.0, 3.0, 0.0, id=model.members[1].end_node.id)
    model.add_member(Member(twin, Node(8.0, 3.0, 0.0), member_type=MemberType.RIGID))
    moved = FERS.translate_model(model, SHIFT)
    assert moved.to_dict() == _moved_document(model.to_dict())
    assert [member.length() for member in moved.members] == [member.length() for member in model.members]


def test_a_moved_model_solves_to_the_same_reactions():
    original = _portal()
    wind = original.create_load_case("Wind")
    NodalLoad(original.members[1].end_node, wind, 1000.0, (1.0, 0.0, 0.0))
    original.run_analysis()
    moved = FERS.translate_model(original, SHIFT)
    assert moved.resultsbundle is None
    assert original.resultsbundle is not None

    moved.run_analysis()
    expected, actual = (m.resultsbundle.loadcases["Wind"].reaction_nodes for m in (original, moved))
    assert actual.keys() == expected.keys()
    for node_id, reaction in expected.items():
        assert actual[node_id].nodal_forces.fx == pytest.approx(reaction.nodal_forces.fx, rel=1e-6)
        assert actual[node_id].nodal_forces.fy == pytest.approx(reaction.nodal_forces.fy, rel=1e-6)


def test_new_objects_after_moving_a_model_never_reuse_its_ids():
    original = _portal()
    FERS()  # a second model: its counters start at 1 again
    moved = FERS.translate_model(original, SHIFT)
    assert Node(0.0, 0.0, 0.0).id not in {node.id for node in moved.nodes}
    rigid = Member(Node(0.0, 0.0, 0.0), Node(1.0, 0.0, 0.0), member_type=MemberType.RIGID)
    assert rigid.id not in {member.id for member in moved.members}


@pytest.mark.parametrize("index", [0, 1], ids=["frame", "rail"])
def test_a_moved_member_set_is_the_original_at_another_place(index):
    original = kitchen_sink().member_sets[index]
    before = _holding(original).to_dict()
    moved = FERS.translate_member_set(original, SHIFT)
    assert _renumbered(_holding(moved).to_dict()) == _renumbered(_moved_document(before))
    assert _holding(original).to_dict() == before


def test_a_moved_member_set_refers_to_its_own_members_and_nodes():
    original = _portal().member_sets[0]
    moved = FERS.translate_member_set(original, SHIFT)
    column, beam, other_column, tie, _ = moved.members
    assert beam.start_node is column.end_node
    assert tie.start_node is column.start_node
    assert tie.end_node is other_column.end_node
    assert beam.reference_member is column
    assert moved.buckling_restraints[0].node_id == column.end_node.id
    assert moved.buckling_restraints[0] is not original.buckling_restraints[0]
    assert beam.end_offset == original.members[1].end_offset
    assert beam.end_offset is not original.members[1].end_offset
    assert Member.find_members_with_node(column.end_node) == [column, beam]


def test_a_moved_member_set_still_refers_to_a_member_outside_it():
    column, beam = _portal().members[:2]
    (moved,) = FERS.translate_member_set(MemberSet(members=[beam]), SHIFT).members
    assert moved.reference_member is column


def test_a_moved_member_set_goes_next_to_the_original_in_one_model():
    model = FERS()
    section = Section(name="box", material=_steel(), i_y=2e-5, i_z=2e-5, j=1e-6, area=5e-3)
    # Ids given by hand do not move the counters on.
    base, knee, tip = (
        Node(0.0, 0.0, 0.0, id=1, nodal_support=NodalSupport()),
        Node(0.0, 3.0, 0.0, id=2),
        Node(2.0, 3.0, 0.0, id=3),
    )
    original = MemberSet(
        members=[Member(base, knee, section=section, id=1), Member(knee, tip, section=section, id=2)], id=1
    )
    moved = FERS.translate_member_set(original, SHIFT)
    model.add_member_set(original, moved)
    assert moved.id != original.id
    assert [node.id for node in model.nodes] == [1, 2, 3, 4, 5, 6]
    assert [member.id for member in model.members] == [1, 2, 3, 4]
    assert Node(0.0, 0.0, 0.0).id == 7

    load = model.create_load_case("Tip")
    NodalLoad(moved.members[1].end_node, load, 1000.0, (0.0, -1.0, 0.0))
    model.run_analysis()
    reaction = model.resultsbundle.loadcases["Tip"].reaction_nodes[str(moved.members[0].start_node.id)]
    assert reaction.nodal_forces.fy == pytest.approx(1000.0, rel=1e-6)


def test_nodes_are_found_by_location():
    # find_at_location called isinstance() with one argument, so it raised on any node.
    a, b = Node(0, 0, 0), Node(4.0, 0, 0.0005)
    assert Node.find_at_location([a, b], 4, 0, 0) == [b]
    assert Node.find_at_location([a, b], 2, 0, 0) == []
    assert Node.find_closest([a, b], 1, 0, 0) is a
    with pytest.raises(TypeError):
        Node.find_at_location([a, "not a node"], 0, 0, 0)
