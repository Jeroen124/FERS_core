"""NodalLoad(load_type="moment") is a moment: it is written to nodal_moments."""

import pytest

from fers_core import FERS, Member, MemberSet, NodalLoad, NodalMoment, NodalSupport, Node
from fers_core.settings.enums import AnalysisOrder
from tests.common_functions import build_ipe180, build_steel_s235

LENGTH = 2.0  # m
COMPRESSION = 2000.0  # N
TORQUE = 1000.0  # N·m about +X


def _shaft(moment_as_nodal_load: bool):
    """Shaft along X, fixed at its base, under compression and a torque at the free end."""
    steel = build_steel_s235()
    section = build_ipe180(steel)
    model = FERS()
    base, tip = Node(0.0, 0.0, 0.0), Node(LENGTH, 0.0, 0.0)
    base.nodal_support = NodalSupport()
    model.add_member_set(MemberSet(members=[Member(start_node=base, end_node=tip, section=section)]))
    case = model.create_load_case(name="Q")
    NodalLoad(node=tip, load_case=case, magnitude=COMPRESSION, direction=(-1.0, 0.0, 0.0))
    if moment_as_nodal_load:
        NodalLoad(node=tip, load_case=case, magnitude=TORQUE, direction=(1.0, 0.0, 0.0), load_type="moment")
    else:
        NodalMoment(node=tip, load_case=case, magnitude=TORQUE, direction=(1.0, 0.0, 0.0))
    model.settings.analysis_options.order = AnalysisOrder.LINEAR
    return model, case, steel.g_mod * section.j


def test_a_moment_nodal_load_is_a_nodal_moment():
    model, case, _ = _shaft(moment_as_nodal_load=True)
    torque = case.nodal_moments[0]
    assert isinstance(torque, NodalMoment)
    assert [nl.load_type for nl in case.nodal_loads] == ["force"]
    written = model.to_dict(include_results=False)["analysis"]["load_cases"][0]
    assert [nl["load_type"] for nl in written["nodal_loads"]] == ["force"]
    assert written["nodal_moments"][0]["magnitude"] == TORQUE


def test_the_torque_twists_the_shaft_whichever_way_it_is_written():
    for moment_as_nodal_load in (True, False):
        model, _, gj = _shaft(moment_as_nodal_load)
        model.run_analysis()
        result = model.resultsbundle.loadcases["Q"]
        reaction = result.reaction_nodes["1"].nodal_forces
        assert reaction.fx == pytest.approx(COMPRESSION, rel=1e-6)
        assert reaction.mx == pytest.approx(-TORQUE, rel=1e-6)
        assert result.displacement_nodes["2"].rx == pytest.approx(TORQUE * LENGTH / gj, rel=1e-6)


def test_a_moment_in_saved_nodal_loads_loads_as_a_nodal_moment():
    model, _, _ = _shaft(moment_as_nodal_load=False)
    data = model.to_dict(include_results=False)
    case = data["analysis"]["load_cases"][0]
    moment = case.pop("nodal_moments")[0]
    case["nodal_moments"] = []
    case["nodal_loads"].append(moment)

    loaded = FERS.from_dict(data).load_cases[0]
    assert [type(m) for m in loaded.nodal_moments] == [NodalMoment]
    assert [nl.load_type for nl in loaded.nodal_loads] == ["force"]


def test_an_unknown_load_type_is_refused():
    _, case, _ = _shaft(moment_as_nodal_load=False)
    with pytest.raises(ValueError, match="'force' or 'moment'"):
        NodalLoad(
            node=Node(0.0, 0.0, 0.0), load_case=case, magnitude=1.0, direction=(1, 0, 0), load_type="Moment"
        )
