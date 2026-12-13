"""A member's axial force N, tension positive, against hand calculations."""

import pytest

from fers_core import FERS, Member, MemberSet, NodalLoad, NodalSupport, Node
from fers_core.members.enums import MemberType
from fers_core.settings.enums import AnalysisOrder
from tests.common_functions import build_ipe180, build_steel_s235

PINNED = {"X": "Free", "Y": "Free", "Z": "Free"}
APEX_LOAD = 10_000.0  # N


@pytest.fixture(scope="module")
def truss():
    """Span 6 m, rise 4 m, 10 kN down on the apex; each support takes 5 kN.

    Joint at a support: the rafter's vertical part carries the 5 kN, so the rafter
    takes 5 / (4/5) = 6.25 kN compression and the tie its horizontal part,
    6.25 * 3/5 = 3.75 kN tension.
    """
    section = build_ipe180(build_steel_s235())
    model = FERS()
    a, b, apex = Node(0.0, 0.0, 0.0), Node(6.0, 0.0, 0.0), Node(3.0, 4.0, 0.0)
    a.nodal_support = NodalSupport(rotation_conditions=PINNED)
    b.nodal_support = NodalSupport(rotation_conditions=PINNED, displacement_conditions={"X": "Free"})
    tie = Member(start_node=a, end_node=b, section=section, member_type=MemberType.TRUSS)
    up = Member(start_node=a, end_node=apex, section=section, member_type=MemberType.TRUSS)
    down = Member(start_node=apex, end_node=b, section=section, member_type=MemberType.TRUSS)
    model.add_member_set(MemberSet(members=[tie, up, down]))
    case = model.create_load_case(name="P")
    NodalLoad(node=apex, load_case=case, magnitude=APEX_LOAD, direction=(0.0, -1.0, 0.0))
    model.settings.analysis_options.order = AnalysisOrder.LINEAR
    model.hold_out_of_plane()
    model.run_analysis()
    results = model.resultsbundle.loadcases["P"].member_results
    return {name: results[str(m.id)] for name, m in (("tie", tie), ("up", up), ("down", down))}


def _axial(result):
    return (result.N_start, result.N_end, result.N_max, result.N_min)


def test_the_tie_reads_tension(truss):
    tie = truss["tie"]
    assert _axial(tie) == pytest.approx((3_750.0,) * 4, rel=1e-6)
    assert tie.local_start_forces.fx == pytest.approx(-3_750.0, rel=1e-6)
    assert "N_start=3750, N_end=3750" in repr(tie)


@pytest.mark.parametrize("name", ["up", "down"])
def test_a_rafter_reads_compression_whichever_way_it_is_drawn(truss, name):
    rafter = truss[name]
    assert _axial(rafter) == pytest.approx((-6_250.0,) * 4, rel=1e-6)
    assert rafter.local_start_forces.fx == pytest.approx(6_250.0, rel=1e-6)
    assert rafter.local_end_forces.fx == pytest.approx(-6_250.0, rel=1e-6)


def test_the_extremes_of_a_column_under_its_own_weight():
    """N = -P at the top and -(P + rho*A*g*L) at the base."""
    steel = build_steel_s235()
    section = build_ipe180(steel)
    height, top_load = 3.0, 50_000.0
    model = FERS()
    base, top = Node(0.0, 0.0, 0.0), Node(0.0, height, 0.0)
    base.nodal_support = NodalSupport()
    column = Member(start_node=base, end_node=top, section=section)
    model.add_member_set(MemberSet(members=[column]))
    case = model.create_load_case(name="G", self_weight=True)
    NodalLoad(node=top, load_case=case, magnitude=top_load, direction=(0.0, -1.0, 0.0))
    model.settings.analysis_options.order = AnalysisOrder.LINEAR
    model.hold_out_of_plane()
    model.run_analysis()
    result = model.resultsbundle.loadcases["G"].member_results[str(column.id)]

    at_base = -(top_load + steel.density * section.area * 9.81 * height)
    assert result.N_start == pytest.approx(at_base, rel=1e-6)
    assert result.N_min == pytest.approx(at_base, rel=1e-6)
    assert result.N_end == pytest.approx(-top_load, rel=1e-6)
    assert result.N_max == pytest.approx(-top_load, rel=1e-6)
