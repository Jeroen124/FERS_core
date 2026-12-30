"""Coverage for the create_beam convenience builder (fers_core.builders)."""

import math

import pytest

from fers_core import Dimensionality, NodalLoad, create_beam
from tests.common_functions import build_ipe180, build_steel_s235

E = 210e9
I = 13.21e-6  # IPE180 strong-axis second moment (matches the analytical constant used across the suite)


def _ipe180():
    return build_ipe180(build_steel_s235())


def _max_abs_dy(load_case_result) -> float:
    """Largest downward deflection over all nodes (robust to node numbering)."""
    return max(abs(n.dy) for n in load_case_result.displacement_nodes.values())


def test_simply_supported_udl_matches_analytical():
    w, L = 10_000.0, 6.0
    beam = create_beam(L, _ipe180(), support="simply_supported", udl=w)
    beam.run_analysis()
    dmax = _max_abs_dy(beam.resultsbundle.loadcases["Load"])
    analytic = 5 * w * L**4 / (384 * E * I)  # mid-span
    assert math.isclose(dmax, analytic, rel_tol=0.06)


def test_cantilever_tip_point_load_matches_analytical():
    P, L = 5_000.0, 4.0
    beam = create_beam(L, _ipe180(), support="cantilever", point_load=P)
    beam.run_analysis()
    dmax = _max_abs_dy(beam.resultsbundle.loadcases["Load"])
    analytic = P * L**3 / (3 * E * I)  # free end (point_load defaults to the tip)
    assert math.isclose(dmax, analytic, rel_tol=0.08)


def test_named_section_and_schema_gate():
    # from_name path (needs sectionproperties, a declared dependency) + schema conformance.
    beam = create_beam(5.0, "IPE200", support="fixed", udl=8_000.0)
    beam.validate_schema()


def test_invalid_inputs_raise():
    with pytest.raises(ValueError):
        create_beam(-1.0, _ipe180())
    with pytest.raises(ValueError):
        create_beam(3.0, _ipe180(), support="floating")


def test_an_angle_sags_sideways_too():
    # q I_y / (I_y I_z - I_yz^2) down and q I_yz / (...) sideways: 23.0 and 19.2 mm, where a beam
    # held in its plane sags 15.3 mm.
    w, L = 5_000.0, 3.0
    beam = create_beam(L, "L 100x75x10", udl=w)
    beam.run_analysis()
    s = beam.members[0].section
    q = 5 * w * L**4 / (384 * E) / (s.i_y * s.i_z - s.i_yz**2)
    nodes = beam.resultsbundle.loadcases["Load"].displacement_nodes.values()
    assert _max_abs_dy(beam.resultsbundle.loadcases["Load"]) == pytest.approx(q * s.i_y, rel=0.03)
    assert max(abs(n.dz) for n in nodes) == pytest.approx(q * abs(s.i_yz), rel=0.03)
    assert q * s.i_y == pytest.approx(22.98e-3, rel=1e-3)


def test_the_loads_do_not_twist_a_channel():
    # Through the shear centre, 52 mm from the axis of a UPE200; on that axis they turn it 0.151 rad.
    beam = create_beam(6.0, "UPE200", udl=5_000.0)
    beam.run_analysis()
    case = beam.resultsbundle.loadcases["Load"]
    assert max(abs(n.rx) for n in case.displacement_nodes.values()) == pytest.approx(0.0, abs=1e-9)
    assert _max_abs_dy(case) == pytest.approx(5 * 5_000.0 * 6.0**4 / (384 * E * 1.9096e-5), rel=0.02)


def test_a_beam_buckles_and_vibrates_sideways_first():
    # IPE300 over 6 m, 100 kN along it: Euler about the weak axis 3.48 (48.1 about the strong one),
    # first frequency 7.56 Hz (28.1 up and down).
    L, N = 6.0, 100_000.0
    beam = create_beam(L, "IPE300")
    case = beam.load_cases[0]
    NodalLoad(beam.members[-1].end_node, case, N, (-1.0, 0.0, 0.0))
    beam.add_buckling_analysis(reference=case, num_modes=1)
    beam.add_modal_analysis(num_modes=1)
    beam.run_analysis()
    s = beam.members[0].section
    euler = math.pi**2 * E * s.i_y / L**2 / N
    frequency = math.pi / 2 / L**2 * math.sqrt(E * s.i_y / (7850 * s.area))
    bundle = beam.resultsbundle
    assert bundle.buckling["modes"][0]["critical_load_factor"] == pytest.approx(euler, rel=0.01)
    assert bundle.modal["modes"][0]["natural_frequency"] == pytest.approx(frequency, rel=0.01)
    assert (euler, frequency) == pytest.approx((3.476, 7.559), rel=1e-3)


def test_a_clamped_beam_keeps_its_ends_clamped():
    # 17.1 Hz sideways, 2.27 times the simple beam's; the first mode, 15.3 Hz, twists it.
    beam = create_beam(6.0, "IPE300", support="fixed")
    beam.add_modal_analysis(num_modes=2)
    beam.run_analysis()
    s = beam.members[0].section
    frequency = 4.730**2 / (2 * math.pi * 6.0**2) * math.sqrt(E * s.i_y / (7850 * s.area))
    assert beam.resultsbundle.modal["modes"][1]["natural_frequency"] == pytest.approx(frequency, rel=0.01)


def test_a_2d_beam_stays_in_its_plane():
    # Engine 0.2.139 held only the supports: 1 kN across the span moved mid-span 5.3 mm out of plane.
    from fers_core.cli import _assess

    beam = create_beam(6.0, _ipe180(), support="simply_supported", udl=10_000.0)
    beam.settings.analysis_options.dimensionality = Dimensionality.TWO_DIMENSIONAL
    mid = min(beam.get_all_nodes(), key=lambda n: abs(n.X - 3.0))
    NodalLoad(mid, beam.load_cases[0], 1_000.0, (0, 0, 1))
    beam.run_analysis()
    assert all(n.dz == 0.0 for n in beam.resultsbundle.loadcases["Load"].displacement_nodes.values())
    assert "dimensionality_2d_out_of_plane_load" in _assess(beam.resultsbundle)["warning_codes"]
