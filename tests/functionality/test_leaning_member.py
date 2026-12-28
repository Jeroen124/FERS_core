"""Halfway a member that leans in second order, and a steel section without a section modulus."""

import pytest

from fers_core import (
    FERS,
    AnalysisOrder,
    DistributedLoad,
    Material,
    Member,
    MemberHinge,
    NodalLoad,
    NodalSupport,
    Node,
    Section,
)
from fers_core.builders import create_beam
from fers_core.unity_checks import ec3_steel_check


@pytest.mark.parametrize("from_the_foot", [True, False])
def test_the_moment_halfway_a_leaning_column(from_the_foot):
    model = FERS()
    model.settings.analysis_options.order = AnalysisOrder.NONLINEAR
    steel = Material(name="S235", e_mod=210e9, g_mod=81e9, density=0.0, yield_stress=235e6)
    heb = Section(
        name="HEB 160", material=steel, h=0.16, b=0.16, area=54.3e-4, i_y=2492e-8, i_z=2492e-8, j=31e-8
    )
    stiffer = Section(name="column", material=steel, h=0.3, b=0.3, area=0.01, i_y=12e-5, i_z=12e-5, j=1e-6)
    held = NodalSupport()
    in_plane = NodalSupport(
        displacement_conditions={"X": "Free", "Y": "Free", "Z": "Fixed"},
        rotation_conditions={"X": "Fixed", "Y": "Fixed", "Z": "Free"},
    )
    feet = [Node(x, 0.0, 0.0, nodal_support=held) for x in (0.0, 5.0)]
    heads = [Node(x, 6.0, 0.0, nodal_support=in_plane) for x in (0.0, 5.0)]
    ends = [feet[1], heads[1]] if from_the_foot else [heads[1], feet[1]]
    free = {"rotational_release_my": 0.0, "rotational_release_mz": 0.0}
    pinned = {"start_hinge": MemberHinge(**free), "end_hinge": MemberHinge(**free)}
    leaning = Member(*ends, section=heb, **pinned)
    model.add_member(Member(feet[0], heads[0], section=stiffer))
    model.add_member(Member(heads[0], heads[1], section=heb, **pinned))
    model.add_member(leaning)
    case = model.create_load_case("wind")
    NodalLoad(node=heads[1], load_case=case, magnitude=400e3, direction=(0.0, -1.0, 0.0))
    DistributedLoad(member=leaning, load_case=case, magnitude=6e3, direction=(1.0, 0.0, 0.0))
    model.run_analysis()

    results = model.resultsbundle.loadcases["wind"]
    assert results.displacement_nodes[str(heads[1].id)].dx > 0.05
    # w L² / 8 = 6 · 6² / 8. Engine 0.2.177 missed the axial force times half the sidestep.
    peak = max(
        max(abs(s.forces.my), abs(s.forces.mz))
        for s in results.member_results[str(leaning.id)].section_forces
    )
    assert peak == pytest.approx(27e3, rel=1e-3)


def test_a_section_without_a_modulus_is_not_checked_where_it_bends():
    steel = Material(name="S235", e_mod=210e9, g_mod=81e9, density=7850.0, yield_stress=235e6)
    bare = Section(name="bare", material=steel, h=0.3, b=0.15, area=53.8e-4, i_y=604e-8, i_z=8356e-8, j=20e-8)
    model = create_beam(6.0, bare, udl=20e3)
    model.create_load_combination("ULS", {model.load_cases[0]: 1.0}, limit_state="ULS")
    model.add_unity_check(ec3_steel_check("steel", "Bending", include_ltb=False))
    model.run_analysis()
    entry = model.unity_check_results()[0]["per_entity"][0]
    assert entry["status"].value == "NotChecked"
    assert "wel_z or wpl_z" in entry["message"]
