"""A load's offset from the member's axis reaches the engine, which carries it to the axis with its torque."""

import pytest

from fers_core import FERS, Member, MemberSet, NodalSupport, Node
from fers_core.loads.distributedload import DistributedLoad
from fers_core.loads.memberpointload import MemberPointLoad
from fers_core.settings.enums import AnalysisOrder
from tests.common_functions import build_ipe180, build_steel_s235

LENGTH = 2.0  # m
W = 1000.0  # N/m, along -Y
P = 500.0  # N at the tip, along -Y
ARM = 0.1  # m


def _cantilever(offset_udl=None, offset_point=None):
    """Along X, fixed at x = 0: local y is +Y and local z is +Z."""
    steel = build_steel_s235()
    section = build_ipe180(steel)
    model = FERS()
    base, tip = Node(0.0, 0.0, 0.0), Node(LENGTH, 0.0, 0.0)
    base.nodal_support = NodalSupport()
    member = Member(start_node=base, end_node=tip, section=section)
    model.add_member_set(MemberSet(members=[member]))
    case = model.create_load_case(name="Q")
    DistributedLoad(member=member, load_case=case, magnitude=W, direction=(0.0, -1.0, 0.0), offset=offset_udl)
    MemberPointLoad(
        member=member,
        load_case=case,
        magnitude=P,
        direction=(0.0, -1.0, 0.0),
        position=1.0,
        offset=offset_point,
    )
    model.settings.analysis_options.order = AnalysisOrder.LINEAR
    model.run_analysis()
    result = model.resultsbundle.loadcases["Q"]
    return result, steel.g_mod * section.j


def test_a_load_on_the_axis_twists_nothing():
    result, _ = _cantilever()
    reaction = result.reaction_nodes["1"].nodal_forces
    assert reaction.fy == pytest.approx(W * LENGTH + P, rel=1e-9)
    assert reaction.mx == pytest.approx(0.0, abs=1e-9)


def test_a_load_off_the_axis_along_z_twists_by_arm_times_load():
    # r x F about X: (0, 0, ARM) x (0, -F, 0) = +ARM * F, so the base answers -ARM * F.
    result, gj = _cantilever(offset_udl=(0.0, ARM), offset_point=(0.0, ARM))
    reaction = result.reaction_nodes["1"].nodal_forces
    assert reaction.fy == pytest.approx(W * LENGTH + P, rel=1e-9)
    assert reaction.mx == pytest.approx(-ARM * (W * LENGTH + P), rel=1e-6)
    twist = ARM * W * LENGTH**2 / (2 * gj) + ARM * P * LENGTH / gj
    assert result.displacement_nodes["2"].rx == pytest.approx(twist, rel=1e-6)


def test_an_offset_along_the_load_twists_nothing():
    result, _ = _cantilever(offset_udl=(ARM, 0.0), offset_point=(ARM, 0.0))
    assert result.reaction_nodes["1"].nodal_forces.mx == pytest.approx(0.0, abs=1e-9)


def test_the_offset_is_written_only_when_set_and_must_be_two_numbers():
    model = FERS()
    a, b = Node(0.0, 0.0, 0.0), Node(1.0, 0.0, 0.0)
    member = Member(start_node=a, end_node=b, section=build_ipe180(build_steel_s235()))
    model.add_member_set(MemberSet(members=[member]))
    case = model.create_load_case(name="Q")
    on_axis = DistributedLoad(member=member, load_case=case, magnitude=1.0)
    off_axis = MemberPointLoad(member=member, load_case=case, magnitude=1.0, offset=(0.0, 0.05))
    assert "offset" not in on_axis.to_dict()
    assert off_axis.to_dict()["offset"] == [0.0, 0.05]
    with pytest.raises(ValueError, match=r"\(y, z\)"):
        DistributedLoad(member=member, load_case=case, magnitude=1.0, offset=(0.1,))
