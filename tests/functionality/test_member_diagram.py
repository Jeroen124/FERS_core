"""Member force diagrams against hand values at the start, inside and at the end."""

import numpy as np
import pytest

from fers_core import FERS, Member, MemberSet, NodalLoad, NodalSupport, Node
from fers_core.members.enums import MemberType
from fers_core.results.member import MemberResult
from fers_core.settings.enums import AnalysisOrder
from tests.common_functions import build_ipe180, build_steel_s235

PINNED = {"X": "Free", "Y": "Free", "Z": "Free"}
LENGTH = 4.0  # m
P = 1_000.0  # N


@pytest.fixture(autouse=True)
def agg():
    matplotlib = pytest.importorskip("matplotlib")
    matplotlib.use("Agg")
    pyplot = pytest.importorskip("matplotlib.pyplot")
    yield
    pyplot.close("all")


def _solve(model, case_name):
    model.settings.analysis_options.order = AnalysisOrder.LINEAR
    model.hold_out_of_plane()
    model.run_analysis()
    return model.resultsbundle.loadcases[case_name].member_results


@pytest.fixture(scope="module")
def cantilever():
    """Fixed at x = 0, P down at the tip: Vy = P, Mz = P (L - x)."""
    model = FERS()
    root, tip = Node(0.0, 0.0, 0.0), Node(LENGTH, 0.0, 0.0)
    root.nodal_support = NodalSupport()
    beam = Member(start_node=root, end_node=tip, section=build_ipe180(build_steel_s235()))
    model.add_member_set(MemberSet(members=[beam]))
    case = model.create_load_case(name="P")
    NodalLoad(node=tip, load_case=case, magnitude=P, direction=(0.0, -1.0, 0.0))
    return beam, _solve(model, "P")[str(beam.id)]


def _bar(direction):
    """One truss bar along x, pulled (+1) or pushed (-1) at its free end: N = direction * P."""
    model = FERS()
    a, b = Node(0.0, 0.0, 0.0), Node(LENGTH, 0.0, 0.0)
    a.nodal_support = NodalSupport(rotation_conditions=PINNED)
    b.nodal_support = NodalSupport(rotation_conditions=PINNED, displacement_conditions={"X": "Free"})
    bar = Member(
        start_node=a, end_node=b, section=build_ipe180(build_steel_s235()), member_type=MemberType.TRUSS
    )
    model.add_member_set(MemberSet(members=[bar]))
    case = model.create_load_case(name="P")
    NodalLoad(node=b, load_case=case, magnitude=P, direction=(direction, 0.0, 0.0))
    return bar, _solve(model, "P").copy()[str(bar.id)]


def _plotted(result, member, diagram_type):
    """The (x, value) points of the diagram line plot_diagram draws."""
    fig = result.plot_diagram(member, diagram_type)
    return fig.axes[0].lines[0].get_xydata()


def _value_at(points, x):
    return float(np.interp(x, points[:, 0], points[:, 1]))


@pytest.mark.parametrize(
    "diagram_type, hand",
    [("Vy", lambda x: P), ("Mz", lambda x: P * (LENGTH - x))],
)
def test_cantilever_diagram_runs_through_the_hand_values(cantilever, diagram_type, hand):
    beam, result = cantilever
    without_series = MemberResult(
        local_start_forces=result.local_start_forces,
        local_end_forces=result.local_end_forces,
        section_forces=list(result.section_forces),
    )
    assert result.internal_force_series
    for source in (result, without_series):
        points = _plotted(source, beam, diagram_type)
        assert points[0, 0] == 0.0 and points[-1, 0] == pytest.approx(LENGTH)
        for x in (0.0, LENGTH / 2, LENGTH):
            assert _value_at(points, x) == pytest.approx(hand(x), abs=1e-6 * P * LENGTH)


@pytest.mark.parametrize("ends_only", [False, True], ids=["stations", "engine before 0.2.166"])
@pytest.mark.parametrize("direction", [1.0, -1.0])
def test_a_truss_bar_draws_a_constant_axial_force_tension_positive(direction, ends_only):
    bar, result = _bar(direction)
    if ends_only:
        result.internal_force_series = result.section_forces = []
    axial = _plotted(result, bar, "N")
    assert axial[:, 1] == pytest.approx([direction * P] * len(axial), rel=1e-6)
    assert _plotted(result, bar, "fx")[:, 1] == pytest.approx([-direction * P] * len(axial), rel=1e-6)


def test_render_diagram_offsets_by_the_same_values(cantilever):
    pytest.importorskip("pyvista")
    beam, result = cantilever
    scale = 1e-3
    line = result.render_diagram(beam, "Mz", scale=scale)[1][0]
    points = np.asarray(line.points)
    # Mz goes to its tension side along local y: up, for this hogging cantilever along X.
    for x in (0.0, LENGTH / 2, LENGTH):
        offset = float(np.interp(x, points[:, 0], points[:, 1]))
        assert offset == pytest.approx(scale * P * (LENGTH - x), abs=1e-9)

    bar, bar_result = _bar(1.0)
    line = bar_result.render_diagram(bar, "N", scale=scale)[1][0]
    assert np.asarray(line.points)[:, 1] == pytest.approx([scale * P] * line.n_points, rel=1e-6)
