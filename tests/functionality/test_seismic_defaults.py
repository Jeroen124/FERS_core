"""What the solver does with a seismic request that leaves ``directions`` or ``storeys`` out."""

import pytest

from fers_core import (
    FERS,
    Material,
    Member,
    MemberSet,
    NodalMass,
    NodalSupport,
    Node,
    Section,
    SeismicAnalysisSettings,
)

PLAN = [(0.0, 0.0), (6.0, 0.0), (6.0, 4.0), (0.0, 4.0)]
STOREY = 3.0  # m
MASS = 10_000.0  # kg on each beam end


def _building(floors: int, **seismic) -> FERS:
    model = FERS()
    steel = Material(name="S235", e_mod=210e9, g_mod=81e9, density=7850.0, yield_stress=235e6)
    box = Section(name="box", material=steel, i_y=1e-4, i_z=1e-4, j=1.5e-4, area=0.01)
    foot = NodalSupport()
    levels = [
        [Node(x, STOREY * level, z, nodal_support=foot if level == 0 else None) for x, z in PLAN]
        for level in range(floors + 1)
    ]
    members = [Member(a, b, section=box) for low, high in zip(levels, levels[1:]) for a, b in zip(low, high)]
    members += [Member(a, b, section=box) for at in levels[1:] for a, b in zip(at, at[1:] + at[:1])]
    model.add_member_set(MemberSet(members=members))
    for node in sum(levels[1:], []):
        model.add_nodal_mass(NodalMass(node, MASS))
    model.add_seismic_analysis(
        SeismicAnalysisSettings.direct_spectrum(ag=2.0, s=1.2, tb=0.15, tc=0.5, td=2.0, q=1.5),
        method="BOTH",
        num_modes=6,
        **seismic,
    )
    model.run_analysis()
    return model


def _base_shears(model: FERS) -> dict:
    lateral = model.resultsbundle.seismic["lateral_force"]["per_direction"]
    return {entry["direction"].value: entry["base_shear"] for entry in lateral}


def _codes(model: FERS) -> list:
    return [warning["code"] for warning in model.resultsbundle.seismic["warnings"]]


def test_left_out_directions_are_the_two_horizontal_axes():
    left_out = _building(1)
    assert "directions" not in left_out.seismic_analysis.to_dict()
    assert _base_shears(left_out) == pytest.approx({"X": 170.0e3, "Z": 170.0e3}, rel=1e-3)
    # Nodal masses say nothing of which way is up: only the supports show it.
    assert _codes(left_out) == ["seismic_directions_assume_y_up"]
    assert _codes(_building(1, directions=["X", "Z"])) == []


def test_fifteen_percent_off_takes_the_number_of_storeys():
    left_out = _building(3, directions=["X", "Z"])
    given = _building(3, directions=["X", "Z"], storeys=3)
    assert "storeys" not in left_out.seismic_analysis.to_dict()
    assert _codes(left_out) == ["seismic_storeys_not_given"]
    assert _codes(given) == []
    whole = _base_shears(left_out)
    assert _base_shears(given) == pytest.approx({axis: 0.85 * shear for axis, shear in whole.items()})


def test_a_building_has_at_least_one_storey():
    with pytest.raises(ValueError, match="storeys must be >= 1"):
        SeismicAnalysisSettings(SeismicAnalysisSettings.custom_spectrum([[0.0, 1.0]]), storeys=0)
