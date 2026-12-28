"""
094 - Temperature Load on a Long Hall
=====================================

The side of a hall: five bays of 12 m, pinned columns, an eaves beam of 60 m and
tension rods as bracing. The eaves beam warms up by 30 °C and wants to grow
21.6 mm. Solved twice: braced in the middle bay, and braced in both end bays.

Cross-check:  the rods hold the eaves beam over the length L between the outer
              braced columns. Each rod gives way under the push N by N·f:

                  N = -α·ΔT·L / (L / (E·A) + 2·f)
                  f = (L_rod / (E·A_rod) + sin²θ · H / (E·A_column)) / cos²θ

              With the bracing in the middle, L is one bay and the ends of the
              hall are free to move. With a brace at each end it is the whole hall.
"""

import math

from fers_core import (
    FERS,
    AnalysisOrder,
    MaterialLibrary,
    Member,
    MemberSet,
    NodalSupport,
    Node,
    Section,
    TemperatureLoad,
)

# Parameters
BAY = 12.0  # [m]
BAYS = 5
HEIGHT = 6.0  # [m]
WARMER = 30.0  # [°C]

steel = MaterialLibrary.S235()
eaves_section = Section.from_name("IPE240", steel)
column_section = Section.from_name("HEA160", steel)
rod_section = Section("Rod 20", steel, i_y=7.85e-9, i_z=7.85e-9, j=1.57e-8, area=math.pi * 0.020**2 / 4)


def solve(braced_bays):
    """The end's movement [m] and the forces in the eaves beam and a rod [N]."""
    model = FERS()
    model.settings.analysis_options.order = AnalysisOrder.LINEAR
    pinned = NodalSupport(rotation_conditions={"X": "Free", "Y": "Free", "Z": "Free"})
    feet = [Node(i * BAY, 0.0, 0.0, nodal_support=pinned) for i in range(BAYS + 1)]
    tops = [Node(i * BAY, HEIGHT, 0.0) for i in range(BAYS + 1)]

    eaves = MemberSet(
        members=[Member(a, b, section=eaves_section, member_type="Truss") for a, b in zip(tops, tops[1:])]
    )
    columns = [Member(a, b, section=column_section, member_type="Truss") for a, b in zip(feet, tops)]
    rods = [
        Member(foot, top, section=rod_section, member_type="Tension")
        for i in braced_bays
        for foot, top in ((feet[i], tops[i + 1]), (feet[i + 1], tops[i]))
    ]
    model.add_member_set(eaves, MemberSet(members=columns), MemberSet(members=rods))
    model.hold_out_of_plane()

    summer = model.create_load_case("Summer", action="Temperature")
    TemperatureLoad(summer, delta_t=WARMER, member_set=eaves)
    model.run_analysis()

    result = model.resultsbundle.loadcases["Summer"]
    in_eaves = [result.member_results[str(m.id)].N_start for m in eaves.members]
    in_rods = [result.member_results[str(m.id)].N_start for m in rods]
    return result.displacement_nodes[str(tops[-1].id)].dx, min(in_eaves), max(in_rods)


def by_hand(length):
    rod = math.hypot(BAY, HEIGHT)
    cos, sin = BAY / rod, HEIGHT / rod
    give = (rod / rod_section.area + sin**2 * HEIGHT / column_section.area) / steel.e_mod / cos**2
    growth = steel.thermal_expansion * WARMER * length
    return -growth / (length / (steel.e_mod * eaves_section.area) + 2 * give)


print("=" * 72)
print(f"{'Braced in':<22}{'end moves':>11}{'eaves beam':>13}{'by hand':>11}{'rod':>10}")
for name, bays, length in (
    ("the middle bay", [BAYS // 2], BAY),
    ("both end bays", [0, BAYS - 1], BAYS * BAY),
):
    moved, eaves_force, rod_force = solve(bays)
    expected = by_hand(length)
    assert math.isclose(eaves_force, expected, rel_tol=1e-6)
    print(
        f"{name:<22}{moved * 1000:8.1f} mm{eaves_force / 1000:10.1f} kN"
        f"{expected / 1000:8.1f} kN{rod_force / 1000:7.1f} kN"
    )
print("=" * 72)
