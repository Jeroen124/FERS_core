"""ASCE 7-22 load combinations from the load cases' actions."""

import json
import warnings
from pathlib import Path

import pytest

from fers_core import FERS, NodalLoad, Node
from fers_core.loads import asce7
from fers_core.loads.loadcase import LoadCase
from fers_core.loads.loadcombination import LoadCombination

VECTOR = Path(__file__).resolve().parents[1] / "fixtures" / "asce7_22_combinations.json"


def test_generator_gives_the_shared_vector():
    doc = json.loads(VECTOR.read_text(encoding="utf-8"))
    cases = [(c[0], c[1]) for c in doc["cases"]]
    for scenario in doc["scenarios"]:
        got = asce7.generate(cases, **scenario["options"])
        expected = scenario["combinations"]
        assert [c.name for c in got] == [e["name"] for e in expected], scenario["options"]
        for c, e in zip(got, expected):
            assert c.design_basis == e["design_basis"]
            assert {str(k): round(v, 12) for k, v in c.factors.items()} == e["factors"], c.name


def test_dead_and_live_only():
    got = {c.name: c.factors for c in asce7.generate([(1, "Dead"), (2, "Live")])}
    assert got["LRFD 1.4D"] == {1: 1.4}
    assert got["LRFD 1.2D + 1.6L + (0.5Lr or 0.3S or 0.5R)"] == {1: 1.2, 2: 1.6}
    assert got["ASD D + L"] == {1: 1.0, 2: 1.0}
    # No roof, wind or seismic case: the rows that need one are not made.
    assert not any("W" in name or "Ev" in name for name in got)
    assert not any(name.startswith(("ASD D + (Lr", "LRFD 1.2D + (1.6Lr")) for name in got)


def test_loads_not_acting_are_investigated():
    """§2.3.1: "effects of one or more loads not acting shall be investigated": the
    rows come again without L, and without their companion roof load."""
    got = {c.name: c.factors for c in asce7.generate([(1, "Dead"), (2, "Live"), (3, "Wind"), (4, "Snow")])}
    assert got["LRFD 1.2D + 1.0W + L + (0.5Lr or 0.3S or 0.5R) (Wind 3, without L, without Lr, S or R)"] == {
        1: 1.2,
        3: 1.0,
    }
    assert got["LRFD 1.2D + 1.6L + (0.5Lr or 0.3S or 0.5R) (without Lr, S or R)"] == {1: 1.2, 2: 1.6}
    assert got[
        "ASD D + 0.75L + 0.75(0.6W) + 0.75(Lr or 0.7S or R) (Wind 3, without L, without Lr, S or R)"
    ] == {
        1: 1.0,
        3: 0.45,
    }


def test_live_half_vertical_seismic_and_redundancy():
    combos = asce7.generate(
        [(1, "Dead"), (2, "Live"), (3, "Seismic")], allowable=False, live_half=True, sds=1.0, rho=1.3
    )
    plus = next(c for c in combos if c.name.startswith("LRFD 1.2D + Ev") and "+Seismic" in c.name)
    # (1.2 + 0.2·S_DS)·D + 0.5·L + ρ·Q_E
    assert plus.factors == pytest.approx({1: 1.4, 2: 0.5, 3: 1.3})
    minus = next(c for c in combos if c.name.startswith("LRFD 0.9D - Ev") and "-Seismic" in c.name)
    assert minus.factors == pytest.approx({1: 0.7, 3: -1.3})
    # 1.6·L where L leads stays 1.6.
    assert next(c for c in combos if "1.6L" in c.name).factors[2] == 1.6


def test_snow_beside_an_earthquake():
    got = {c.name: c.factors for c in asce7.generate([(1, "Dead"), (2, "Live"), (3, "Snow"), (4, "Seismic")])}
    assert got["LRFD 1.2D + Ev + Eh + L + 0.15S (+Seismic 4, Snow 3)"] == {1: 1.2, 2: 1.0, 4: 1.0, 3: 0.15}
    # §2.4.5 equation 9; ASCE 7-22 slides of ICC and SEAU print the same.
    assert got["ASD D + 0.525Ev + 0.525Eh + 0.75L + 0.1S (+Seismic 4, Snow 3)"] == {
        1: 1.0,
        2: 0.75,
        4: 0.525,
        3: 0.1,
    }


def test_a_loaded_case_without_an_action_is_named():
    calc = FERS()
    calc.create_load_case("D", action="Dead")
    quake = calc.create_load_case("Quake +X")
    calc.create_load_case("Empty")
    NodalLoad(Node(0, 0, 0), quake, 1000.0, (1, 0, 0))
    with pytest.warns(UserWarning, match=r"'Quake \+X'") as caught:
        made = calc.generate_asce7_combinations()
    assert made and "Empty" not in str(caught[0].message)
    quake.action = "Seismic"
    calc.load_combinations.clear()
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        assert any("Seismic" in c.name for c in calc.generate_asce7_combinations())


def test_a_self_weight_case_without_an_action_is_named():
    calc = FERS()
    calc.create_load_case("G", self_weight=True)
    calc.create_load_case("Superimposed", action="Dead")
    for generate in (calc.generate_asce7_combinations, calc.analysis.generate_asce7_combinations):
        with pytest.warns(UserWarning, match="'G'") as caught:
            generate()
        assert caught[0].filename == __file__


def test_a_temperature_case_is_left_to_the_engineer():
    calc = FERS()
    calc.create_load_case("D", action="Dead")
    calc.create_load_case("Summer", action="Temperature")
    with pytest.warns(
        UserWarning, match=r"'Summer' \(id 2\): the factor on a temperature load is yours"
    ) as caught:
        made = calc.generate_asce7_combinations()
    assert len(caught) == 1
    assert made and all([case.id for case in c.load_cases_factors] == [1] for c in made)


def test_inputs_it_cannot_use_are_refused():
    with pytest.raises(ValueError, match="Dead"):
        asce7.generate([(1, "Live")])
    with pytest.raises(ValueError, match="Gravity"):
        asce7.generate([(1, "Dead"), (2, "Gravity")])
    with pytest.raises(ValueError):
        LoadCase(name="x", action="Gravity")


def test_model_gets_its_combinations_with_their_design_basis():
    calc = FERS()
    calc.create_load_case("D", action="Dead")
    calc.create_load_case("L", action="live")
    made = calc.generate_asce7_combinations()
    assert made and all(c in calc.load_combinations for c in made)
    bases = {c.design_basis for c in made}
    assert bases == {"Strength", "AllowableStress"}
    asd = next(c for c in made if c.design_basis == "AllowableStress").to_dict()
    assert asd["design_basis"] == "AllowableStress" and asd["limit_state"] == "ULS"


def test_action_and_design_basis_round_trip():
    lc = LoadCase(name="S", action="Snow")
    assert LoadCase.from_dict(lc.to_dict()).action == "Snow"
    combo = LoadCombination(name="ASD", load_cases_factors={lc: 0.7}, design_basis="AllowableStress")
    again = LoadCombination.from_dict(combo.to_dict(), load_cases=[lc])
    assert again.design_basis == "AllowableStress"
    with pytest.raises(ValueError):
        LoadCombination(name="x", design_basis="Service")
