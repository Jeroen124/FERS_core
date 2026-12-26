"""A load on a truss, tie or strut, against the simple span it stands on."""

import pytest

from fers_core import (
    FERS,
    AnalysisOrder,
    DistributedLoad,
    MaterialLibrary,
    Member,
    MemberSet,
    NodalSupport,
    Node,
    Section,
)


def loaded(member_type, load, end):
    model = FERS()
    model.settings.analysis_options.order = AnalysisOrder.LINEAR
    a, b = Node(0, 0, 0, nodal_support=NodalSupport()), Node(6, 0, 0, nodal_support=NodalSupport())
    section = Section.from_name("HEA120", MaterialLibrary.S235())
    member = Member(a, b, section, member_type=member_type)
    model.add_member_set(MemberSet([member]))
    case = model.create_load_case("Q")
    DistributedLoad(member, case, load, direction=(0, -1, 0), end_frac=end)
    model.run_analysis()
    result = model.resultsbundle.loadcases["Q"]
    ends = [abs(result.reaction_nodes[str(n.id)].nodal_forces.fy) for n in (a, b)]
    stations = result.member_results[str(member.id)].internal_force_series
    return ends, max(abs(station.forces.mz) for station in stations)


@pytest.mark.parametrize("member_type", ["Truss", "Tension", "Compression"])
def test_a_load_bends_it_as_a_simple_span(member_type):
    ends, moment = loaded(member_type, 4e3, 1.0)
    assert ends == pytest.approx([12e3, 12e3])
    assert moment == pytest.approx(4e3 * 6**2 / 8)


@pytest.mark.parametrize("member_type", ["Truss", "Tension", "Compression"])
def test_a_load_on_one_part_goes_to_the_ends_by_its_lever_arm(member_type):
    ends, _ = loaded(member_type, 1e3, 0.25)
    assert ends == pytest.approx([1312.5, 187.5])
