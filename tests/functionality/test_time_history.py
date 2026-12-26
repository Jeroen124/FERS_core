"""The time-history analysis: what is written, what is refused, and a solve against a closed form."""

import json
import math

import pytest

from fers_core import (
    FERS,
    GroundMotion,
    Material,
    Member,
    MemberSet,
    NodalLoad,
    NodalMass,
    NodalSupport,
    Node,
    Section,
    SeismicAnalysisSettings,
    TimeHistoryAnalysisSettings,
    cli,
)

HEIGHT = 4.0
MASS = 10_000.0
E, I = 210e9, 1.0e-4
SPECTRUM = SeismicAnalysisSettings.eurocode_spectrum(ag=2.0, ground_type="C", q=1.0)


def _mast() -> FERS:
    """A mass on a cantilever along Y."""
    model = FERS()
    steel = Material(name="S235", e_mod=E, g_mod=81e9, density=7850, yield_stress=235e6)
    bar = Section(name="Bar", material=steel, i_y=I, i_z=I, j=1e-5, area=1e-2)
    foot, top = Node(0, 0, 0, nodal_support=NodalSupport()), Node(0, HEIGHT, 0)
    model.add_member_set(MemberSet(members=[Member(foot, top, section=bar)]))
    model.add_nodal_mass(NodalMass(top, MASS))
    weight = model.create_load_case(name="G")
    NodalLoad(node=top, load_case=weight, magnitude=MASS * 9.81, direction=(0, -1, 0))
    return model


def test_what_is_not_given_is_not_written():
    settings = TimeHistoryAnalysisSettings(GroundMotion(x=GroundMotion.record([0.0, 1.0], 0.01)))
    assert settings.to_dict() == {
        "ground_motions": [{"x": {"Record": {"time_step": 0.01, "accelerations": [0.0, 1.0]}}}]
    }
    assert GroundMotion.artificial(SPECTRUM) == {"Artificial": {"spectrum": SPECTRUM}}


def test_every_setting_survives_a_file(tmp_path):
    model = _mast()
    foot, top = model.get_all_nodes()
    gravity = model.load_cases[0]
    motion = GroundMotion(
        x=GroundMotion.record([0.0, 0.1, -0.2], 0.01, scale=9.81),
        z=GroundMotion.artificial(SPECTRUM, seed=7, time_step=0.01, stationary_duration=12.0),
        name="Main shock",
    )
    settings = model.add_time_history_analysis(
        [motion],
        combination="envelope",
        damping=0.03,
        damping_periods=(0.8, 0.1),
        time_step=0.002,
        free_vibration=1.5,
        mass_formulation="Lumped",
        include_structural_mass=False,
        mass_sources=[(gravity, 0.3)],
        static_load=gravity,
        stiffness_reference=("LoadCase", gravity.id),
        include_geometric_stiffness=True,
        history_nodes=[top, foot.id],
        history_interval=0.01,
    )
    model.validate_schema()
    written = settings.to_dict()
    load = {"LoadCase": gravity.id}
    assert written == {
        "ground_motions": [motion.to_dict()],
        "combination": "ENVELOPE",
        "damping": 0.03,
        "damping_periods": [0.8, 0.1],
        "time_step": 0.002,
        "free_vibration": 1.5,
        "mass_formulation": "LUMPED",
        "include_structural_mass": False,
        "mass_sources": [{"load_case_id": gravity.id, "psi": 0.3}],
        "static_load": load,
        "stiffness_reference": load,
        "include_geometric_stiffness": True,
        "history_nodes": [top.id, foot.id],
        "history_interval": 0.01,
    }
    path = tmp_path / "model.json"
    model.save_to_json(str(path))
    assert json.loads(path.read_text(encoding="utf-8"))["analysis"]["time_history"] == written
    assert FERS.from_json(str(path)).analysis.time_history.to_dict() == written


def test_a_set_of_ground_motions_from_a_spectrum():
    motions = GroundMotion.from_spectrum(SPECTRUM, count=7, directions=["X", "y"], stationary_duration=15)
    record = {"Artificial": {"spectrum": SPECTRUM, "stationary_duration": 15.0}}
    assert [motion.to_dict() for motion in motions] == [{"x": record, "y": record}] * 7
    with pytest.raises(ValueError, match="count"):
        GroundMotion.from_spectrum(SPECTRUM, count=0)


def test_refusals():
    motion = GroundMotion(x=GroundMotion.record([1.0], 0.01))
    with pytest.raises(ValueError, match="at least one of x, y and z"):
        GroundMotion(name="nothing")
    with pytest.raises(ValueError, match="GroundMotion.record"):
        GroundMotion(x=[0.0, 1.0])
    with pytest.raises(ValueError, match="ground_motions is empty"):
        TimeHistoryAnalysisSettings([])
    with pytest.raises(ValueError, match="two periods"):
        TimeHistoryAnalysisSettings(motion, damping_periods=[0.5])
    with pytest.raises(ValueError, match="stiffness_reference or a static_load"):
        TimeHistoryAnalysisSettings(motion, include_geometric_stiffness=True)


def test_a_sudden_acceleration_gives_twice_the_static_response():
    model = _mast()
    top = model.get_all_nodes()[1]
    stiffness = 3 * E * I / HEIGHT**3
    period = 2 * math.pi * math.sqrt(MASS / stiffness)
    step = period / 400
    held = GroundMotion.record([1.0] * 1200, step)
    model.add_time_history_analysis(
        GroundMotion(x=held),
        damping=0.0,
        include_structural_mass=False,
        mass_sources=[(model.load_cases[0], 1.0)],
        history_nodes=[top],
    )
    model.run_analysis()

    history = model.resultsbundle.time_history
    (x,) = history["directions"]
    assert x["direction"] == "X"
    assert x["sway_period"] == pytest.approx(period, rel=1e-9)
    assert x["total_seismic_mass"] == pytest.approx(MASS)
    assert x["base_shear"] == pytest.approx(2 * MASS, rel=1e-4)
    foot = x["at_peak"]["reaction_nodes"]["1"]["nodal_forces"]
    assert abs(foot["mz"]) == pytest.approx(2 * MASS * HEIGHT, rel=1e-4)
    # The mast lags behind a ground that accelerates along +X.
    drift = history["minimum"]["displacement_nodes"][str(top.id)]["dx"]
    assert drift == pytest.approx(-2 * MASS / stiffness, rel=1e-4)
    (series,) = history["runs"][0]["nodes"]
    assert min(d[0] for d in series["displacements"]) == pytest.approx(drift, rel=1e-3)


def test_solve_counts_the_warnings_of_the_time_history(tmp_path, capsys):
    model = _mast()
    model.add_time_history_analysis(GroundMotion.from_spectrum(SPECTRUM, count=2, directions=["X"]))
    path = tmp_path / "shaken.json"
    model.save_to_json(str(path))
    assert cli.main(["solve", str(path), "--out", str(tmp_path / "r.json")]) == cli.EXIT_OK
    assert "1 warning (time_history_few_ground_motions)" in capsys.readouterr().out
