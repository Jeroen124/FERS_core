"""Temperature loads: the forces by hand, the degrees, and what is refused."""

import pytest

from fers_core import (
    FERS,
    AnalysisOrder,
    Material,
    MaterialLibrary,
    Member,
    MemberSet,
    NodalSupport,
    Node,
    Section,
    TemperatureLoad,
)
from fers_core.settings.units_settings import UnitSettings, temperature_symbol

LENGTH = 10.0
E, ALPHA = 210e9, 12e-6


def _beam(far_support=None, steel=None):
    """A 10 m IPE 300 in S235, clamped at its start."""
    model = FERS()
    model.settings.analysis_options.order = AnalysisOrder.LINEAR
    section = Section.from_name("IPE300", steel or MaterialLibrary.S235())
    start = Node(0, 0, 0, nodal_support=NodalSupport())
    middle, end = Node(LENGTH / 2, 0, 0), Node(LENGTH, 0, 0, nodal_support=far_support)
    halves = [Member(start, middle, section), Member(middle, end, section)]
    model.add_member_set(MemberSet(members=halves))
    return model, section, halves


def _solved(model):
    model.run_analysis()
    return next(iter(model.resultsbundle.loadcases.values()))


def test_a_beam_held_at_both_ends_is_pressed():
    model, section, halves = _beam(NodalSupport())
    TemperatureLoad(model.create_load_case("Summer"), 30.0, whole_model=True)
    held = _solved(model).member_results[str(halves[0].id)]
    assert held.N_start == pytest.approx(-E * section.area * ALPHA * 30.0, rel=1e-9)


def test_a_beam_free_at_one_end_grows_without_a_force():
    model, _, halves = _beam()
    TemperatureLoad(model.create_load_case("Summer"), 30.0, member_set=model.member_sets[0])
    free = _solved(model)
    assert free.displacement_nodes[str(halves[1].end_node.id)].dx == pytest.approx(
        ALPHA * 30.0 * LENGTH, rel=1e-9
    )
    assert abs(free.member_results[str(halves[0].id)].N_start) < 1e-3


def test_a_warm_top_bends_a_clamped_beam():
    model, section, halves = _beam(NodalSupport())
    warm = model.create_load_case("Sun on the top")
    for member in halves:
        TemperatureLoad(warm, delta_t_y=15.0, member=member)
    clamped = _solved(model).member_results[str(halves[0].id)]
    moment = E * section.i_z * ALPHA * 15.0 / section.h
    assert abs(clamped.local_maximums.mz) == pytest.approx(moment, rel=1e-9)


@pytest.mark.parametrize("degree,change", [("celsius", 30.0), ("kelvin", 30.0), ("fahrenheit", 54.0)])
def test_a_library_steel_expands_as_much_in_either_degree(degree, change):
    model, section, halves = _beam(NodalSupport())
    model.settings.unit_settings.temperature_unit = degree
    TemperatureLoad(model.create_load_case("Summer"), change, whole_model=True)
    held = _solved(model).member_results[str(halves[0].id)]
    assert held.N_start == pytest.approx(-E * section.area * ALPHA * 30.0, rel=1e-9)


def test_only_a_preset_s_own_value_is_converted():
    a992 = MaterialLibrary.A992().in_units("ksi", "lb/ft3")
    assert a992.to_dict("fahrenheit")["thermal_expansion"] == pytest.approx(6.5e-6)
    assert a992.to_dict()["thermal_expansion"] == pytest.approx(11.7e-6)
    a992.thermal_expansion = 6.4e-6
    mine = Material("mine", 29_000.0, 11_200.0, 490.0, 50.0, thermal_expansion=6.6e-6)
    assert a992.to_dict("fahrenheit")["thermal_expansion"] == 6.4e-6
    assert mine.to_dict("fahrenheit")["thermal_expansion"] == 6.6e-6


def test_the_degree_is_written_as_the_solver_reads_it():
    assert "temperatureUnit" not in UnitSettings().to_dict()
    assert UnitSettings(temperature_unit="°F").to_dict()["temperatureUnit"] == "fahrenheit"
    assert [temperature_symbol(t) for t in ("C", "K", "Celsius")] == ["celsius", "kelvin", "celsius"]
    with pytest.raises(ValueError, match="rankine"):
        UnitSettings(temperature_unit="rankine")


def test_a_load_says_what_it_heats():
    model, _, halves = _beam()
    warm = model.create_load_case("Summer")
    # A member looked up and not found is None: that is not the whole model.
    for targets in (
        {},
        {"member": None},
        {"member": halves[0], "surface_id": 1},
        {"surface_id": 1, "whole_model": True},
    ):
        with pytest.raises(ValueError, match="takes one of"):
            TemperatureLoad(warm, 30.0, **targets)
    assert not warm.has_loads()


def test_a_material_without_an_expansion_is_refused():
    steel = Material("no expansion", 210e9, 81e9, 7850.0, 235e6)
    model, _, _ = _beam(steel=steel)
    TemperatureLoad(model.create_load_case("Summer"), 30.0, whole_model=True)
    with pytest.raises(RuntimeError, match="has no thermal_expansion"):
        model.run_analysis()


def test_the_plot_names_the_change():
    model, _, halves = _beam()
    warm = model.create_load_case("Summer")
    load = TemperatureLoad(warm, 30.0, delta_t_y=-15.0, member=halves[1])
    assert load.label(1.5) == "ΔT +45 °C, ΔTy -22.5 °C"
    assert model._heated_points(load) == [(5.0, 0, 0), (10.0, 0, 0)]
    assert len(model._heated_points(TemperatureLoad(warm, 1.0, whole_model=True))) == 3
