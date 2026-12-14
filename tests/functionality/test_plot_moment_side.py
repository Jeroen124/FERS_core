"""plot_results_2d and plot_results_3d draw a moment on its tension side, whichever way a member is drawn."""

import numpy as np
import pytest

from fers_core import FERS, Member, MemberSet, NodalSupport, Node
from fers_core.loads.distributedload import DistributedLoad
from fers_core.settings.enums import AnalysisOrder
from tests.common_functions import build_ipe180, build_steel_s235

PINNED = {"X": "Free", "Y": "Free", "Z": "Free"}
W = 10_000.0  # N/m
SPAN = 6.0  # m
SCALE = 1e-5  # m of diagram per N·m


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


def _beam(model, case, start, end, direction):
    a, b = Node(*start), Node(*end)
    a.nodal_support = NodalSupport(rotation_conditions={"X": "Fixed", "Y": "Free", "Z": "Free"})
    b.nodal_support = NodalSupport(rotation_conditions=PINNED, displacement_conditions={"X": "Free"})
    member = Member(start_node=a, end_node=b, section=build_ipe180(build_steel_s235()))
    model.add_member_set(MemberSet(members=[member]))
    DistributedLoad(member=member, load_case=case, magnitude=W, direction=direction)


@pytest.fixture(scope="module")
def frame():
    """A fixed-foot portal (left column drawn up, beam left to right, right column drawn down) and a
    simply supported beam drawn right to left, 10 kN/m on both beams, in the XY plane."""
    model = FERS()
    section = build_ipe180(build_steel_s235())
    foot_l, eave_l, eave_r, foot_r = Node(0, 0, 0), Node(0, 4, 0), Node(6, 4, 0), Node(6, 0, 0)
    foot_l.nodal_support, foot_r.nodal_support = NodalSupport(), NodalSupport()
    portal = [
        Member(start_node=foot_l, end_node=eave_l, section=section, rotation_angle=90),
        Member(start_node=eave_l, end_node=eave_r, section=section),
        Member(start_node=eave_r, end_node=foot_r, section=section, rotation_angle=90),
    ]
    model.add_member_set(MemberSet(members=portal))
    case = model.create_load_case(name="G")
    DistributedLoad(member=portal[1], load_case=case, magnitude=W, direction=(0, -1, 0))
    _beam(model, case, (9 + SPAN, 0, 0), (9, 0, 0), (0, -1, 0))
    model.settings.analysis_options.order = AnalysisOrder.LINEAR
    model.hold_out_of_plane()
    model.run_analysis()
    return model


@pytest.fixture(scope="module")
def flat_pair():
    """Two beams along X in the XZ plane, loaded toward -Z, drawn opposite ways: they bend about local y."""
    model = FERS()
    case = model.create_load_case(name="G")
    _beam(model, case, (0, 0, 0), (SPAN, 0, 0), (0, 0, -1))
    _beam(model, case, (SPAN, 0, 4), (0, 0, 4), (0, 0, -1))
    model.settings.analysis_options.order = AnalysisOrder.LINEAR
    model.run_analysis()
    return model


def _drawn_2d(model, component):
    import matplotlib.pyplot as plt

    model.plot_results_2d(
        loadcase="G",
        plot_local_bending_moment=component,
        moment_scale=SCALE,
        show_original_shape=False,
        show_nodes=False,
    )
    return [line.get_xydata() for line in plt.gca().lines]


def _drawn_3d(model, component):
    model.plot_results_3d(loadcase="G", plot_bending_moment=component, moment_scale=SCALE)
    ribbons = [mesh for mesh, kwargs in _Plotter.made[-1].meshes if kwargs.get("scalars") == "shown"]
    return [np.asarray(ribbon.points)[ribbon.n_points // 2 :] for ribbon in ribbons]


def _point_at(drawn, along, value):
    """The drawn point whose coordinate ``along`` (0 = x, 1 = y) is nearest ``value``."""
    return drawn[int(np.argmin(np.abs(drawn[:, along] - value)))]


def _assert_tension_sides(curves):
    left_column, beam, right_column, simple = curves
    assert _point_at(left_column, 1, 4.0)[0] < 0.0  # top: tension outside
    assert _point_at(left_column, 1, 0.0)[0] > 0.0  # fixed foot: tension inside
    assert _point_at(right_column, 1, 4.0)[0] > 6.0
    assert _point_at(right_column, 1, 0.0)[0] < 6.0
    assert _point_at(beam, 0, 3.0)[1] < 4.0  # sagging at mid-span
    assert _point_at(beam, 0, 0.0)[1] > 4.0 and _point_at(beam, 0, 6.0)[1] > 4.0  # hogging corners
    # The simple beam drawn right to left still sags below: -wL²/8 at mid-span.
    assert _point_at(simple, 0, 9 + SPAN / 2)[1] == pytest.approx(-SCALE * W * SPAN**2 / 8, rel=1e-6)


def test_the_2d_plot_draws_each_moment_on_its_tension_side(frame, pyplot):
    curves = _drawn_2d(frame, "M_z")
    _assert_tension_sides(curves)
    assert pyplot.gca().get_xlabel() == "X [m]" and pyplot.gca().get_ylabel() == "Y [m]"


def test_the_3d_plot_draws_each_moment_on_its_tension_side(frame, plotter):
    _assert_tension_sides([curve[:, :2] for curve in _drawn_3d(frame, "M_z")])


def test_2d_and_3d_draw_the_same_points(frame, pyplot, plotter):
    flat_curves, spatial_curves = _drawn_2d(frame, "M_z"), _drawn_3d(frame, "M_z")
    assert len(flat_curves) == len(spatial_curves) == 4
    for flat, spatial in zip(flat_curves, spatial_curves):
        assert flat == pytest.approx(spatial[:, :2], abs=1e-12)


def test_a_moment_about_local_y_goes_to_its_tension_side_too(flat_pair, pyplot, plotter):
    for curves in (_drawn_2d(flat_pair, "M_y"), [c[:, [0, 2]] for c in _drawn_3d(flat_pair, "M_y")]):
        for curve, level in zip(curves, (0.0, 4.0)):
            assert _point_at(curve, 0, SPAN / 2)[1] == pytest.approx(
                level - SCALE * W * SPAN**2 / 8, rel=1e-6
            )
    assert pyplot.gca().get_ylabel() == "Z [m]"


def test_between_the_engine_stations_the_moment_follows_the_parabola(frame, pyplot):
    simple = _drawn_2d(frame, "M_z")[3]
    x = SPAN / 8  # between the stations at 0 and L/4; a straight line there reads 14 % low
    hand = -W * x * (SPAN - x) / 2
    assert _point_at(simple, 0, 9 + SPAN - x)[1] == pytest.approx(SCALE * hand, rel=1e-9)
