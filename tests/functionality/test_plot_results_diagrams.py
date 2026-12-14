"""plot_results_2d and plot_results_3d draw member forces through hand values at the start, inside and end."""

import numpy as np
import pytest

from fers_core import FERS, Member, MemberSet, NodalLoad, NodalSupport, Node
from fers_core.loads.memberpointload import MemberPointLoad
from fers_core.members.enums import MemberType
from fers_core.settings.enums import AnalysisOrder
from tests.common_functions import build_ipe180, build_steel_s235

PINNED = {"X": "Free", "Y": "Free", "Z": "Free"}
LENGTH = 4.0  # m
P = 1_000.0  # N
SCALE = 1e-3  # m per N or N·m of diagram


def _mz_fixed_fixed(x):
    """Fixed-fixed beam, P down at mid-span: PL/8 at the ends (hogging positive), -PL/8 under the load."""
    return P * LENGTH / 8 - P * min(x, LENGTH - x) / 2


@pytest.fixture
def pyplot(monkeypatch):
    matplotlib = pytest.importorskip("matplotlib")
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    monkeypatch.setattr(plt, "show", lambda *args, **kwargs: None)
    yield plt
    plt.close("all")


class _Plotter:
    """Stands in for pyvista.Plotter: keeps what add_mesh got, opens no window."""

    window_size = (1024, 768)
    made: list = []

    def __init__(self, *args, **kwargs):
        self.meshes = []
        _Plotter.made.append(self)

    def add_mesh(self, mesh, **kwargs):
        self.meshes.append((mesh, kwargs))

    def __getattr__(self, name):
        return lambda *args, **kwargs: None


@pytest.fixture
def plotter(monkeypatch):
    pyvista = pytest.importorskip("pyvista")
    _Plotter.made = []
    monkeypatch.setattr(pyvista, "Plotter", _Plotter)
    return _Plotter


def _solve(model):
    model.settings.analysis_options.order = AnalysisOrder.LINEAR
    model.hold_out_of_plane()
    model.run_analysis()
    return model


@pytest.fixture(scope="module")
def fixed_fixed():
    model = FERS()
    a, b = Node(0.0, 0.0, 0.0), Node(LENGTH, 0.0, 0.0)
    a.nodal_support, b.nodal_support = NodalSupport(), NodalSupport()
    beam = Member(start_node=a, end_node=b, section=build_ipe180(build_steel_s235()))
    model.add_member_set(MemberSet(members=[beam]))
    case = model.create_load_case(name="P")
    MemberPointLoad(member=beam, load_case=case, magnitude=P, direction=(0.0, -1.0, 0.0), position=0.5)
    return _solve(model)


@pytest.fixture(scope="module")
def pulled_bar():
    """One truss bar along x, pulled at its free end: N = +P."""
    model = FERS()
    a, b = Node(0.0, 0.0, 0.0), Node(LENGTH, 0.0, 0.0)
    a.nodal_support = NodalSupport(rotation_conditions=PINNED)
    b.nodal_support = NodalSupport(rotation_conditions=PINNED, displacement_conditions={"X": "Free"})
    bar = Member(
        start_node=a, end_node=b, section=build_ipe180(build_steel_s235()), member_type=MemberType.TRUSS
    )
    model.add_member_set(MemberSet(members=[bar]))
    case = model.create_load_case(name="P")
    NodalLoad(node=b, load_case=case, magnitude=P, direction=(1.0, 0.0, 0.0))
    return _solve(model)


def _drawn_2d(model, component, **kwargs):
    """(x, value) of the diagram line: the member lies on the x axis, so the offset is SCALE * value in y."""
    model.plot_results_2d(
        plane="xy",
        loadcase="P",
        plot_local_bending_moment=component,
        moment_scale=SCALE,
        show_deformations=False,
        show_original_shape=False,
        show_nodes=False,
        **kwargs,
    )
    import matplotlib.pyplot as plt

    (line,) = plt.gca().lines
    x, y = line.get_xydata().T
    return x, y / SCALE


def _drawn_3d(model, component):
    model.plot_results_3d(
        loadcase="P", plot_bending_moment=component, show_supports=False, show_reactions=False
    )
    (ribbon,) = [mesh for mesh, kwargs in _Plotter.made[-1].meshes if kwargs.get("scalars") == "shown"]
    n = ribbon.n_points // 2
    return np.asarray(ribbon.points)[:n, 0], np.asarray(ribbon.point_data["moment"])[:n]


def _at(drawn, x):
    xs, values = drawn
    return float(np.interp(x, xs, values))


CASES = [
    # The shear jumps under the load, so it is read either side of mid-span.
    ("fixed_fixed", "M_z", _mz_fixed_fixed, (0.0, LENGTH / 4, LENGTH / 2, 3 * LENGTH / 4, LENGTH)),
    (
        "fixed_fixed",
        "V_y",
        lambda x: P / 2 if x < LENGTH / 2 else -P / 2,
        (0.0, LENGTH / 4, 3 * LENGTH / 4, LENGTH),
    ),
    ("pulled_bar", "N", lambda x: P, (0.0, LENGTH / 2, LENGTH)),
]


@pytest.mark.parametrize("model_name, component, hand, stations", CASES)
def test_plot_results_2d_draws_the_hand_values(request, pyplot, model_name, component, hand, stations):
    drawn = _drawn_2d(request.getfixturevalue(model_name), component)
    assert drawn[0][0] == 0.0 and drawn[0][-1] == pytest.approx(LENGTH)
    for x in stations:
        assert _at(drawn, x) == pytest.approx(hand(x), abs=1e-6 * P * LENGTH)


@pytest.mark.parametrize("model_name, component, hand, stations", CASES)
def test_plot_results_3d_draws_the_hand_values(request, plotter, model_name, component, hand, stations):
    drawn = _drawn_3d(request.getfixturevalue(model_name), component)
    for x in stations:
        assert _at(drawn, x) == pytest.approx(hand(x), abs=1e-6 * P * LENGTH)


def test_a_coarse_grid_still_reaches_the_moment_under_the_load(fixed_fixed, pyplot):
    drawn = _drawn_2d(fixed_fixed, "M_z", moment_num_points=4)
    assert _at(drawn, LENGTH / 2) == pytest.approx(-P * LENGTH / 8, rel=1e-6)


def test_the_interactive_axial_layer_is_tension_positive(pulled_bar, plotter):
    pulled_bar.plot_results_3d(
        loadcase="P", interactive_diagrams=True, diagram_plane="local", moment_scale=SCALE
    )
    (ribbon,) = [
        mesh
        for mesh, kwargs in _Plotter.made[-1].meshes
        if kwargs.get("color") == "#E65100" and kwargs.get("opacity") == 0.35
    ]
    # Local y of a bar along x is global Y, the axis the axial diagram is offset along.
    offsets = np.asarray(ribbon.points)[ribbon.n_points // 2 :, 1] / SCALE
    assert offsets == pytest.approx([P] * len(offsets), rel=1e-6)
