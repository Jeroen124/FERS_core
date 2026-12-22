"""A member in tension over one part and in compression over the rest is checked for both."""

import math

import pytest

from fers_core import (
    FERS,
    AnalysisOrder,
    MaterialLibrary,
    Member,
    MemberPointLoad,
    MemberSet,
    NodalSupport,
    Node,
    Section,
)
from fers_core.unity_checks import ec3_steel_check, ec5_timber_check

LENGTH = 5.0


def utilization(section, check, tension, compression):
    """Held along its axis at both ends; a load along it pulls the first part and presses the rest."""
    model = FERS()
    model.settings.analysis_options.order = AnalysisOrder.LINEAR

    def pinned():
        return NodalSupport(
            displacement_conditions={k: "Fixed" for k in "XYZ"},
            rotation_conditions={"X": "Fixed", "Y": "Free", "Z": "Free"},
        )

    member = Member(
        Node(0, 0, 0, nodal_support=pinned()), Node(LENGTH, 0, 0, nodal_support=pinned()), section
    )
    model.add_member_set(MemberSet([member]))
    case = model.create_load_case("G", action="Dead", load_duration="Permanent")
    total = tension + compression
    MemberPointLoad(member, case, total, (1, 0, 0), compression / total)
    model.create_load_combination(name="ULS", load_cases_factors={case: 1.0}, limit_state="ULS")
    model.add_unity_check(check)
    model.run_analysis()
    return model.unity_check_results()[0]["max_utilization"]


def test_steel_takes_the_smaller_compression_to_buckling():
    s235 = MaterialLibrary.S235()
    section = Section.from_name("HEA120", s235)
    # EN 1993-1-1 §6.3.1 about the weak axis, curve c.
    n_pl = section.area * 235e6
    slenderness = math.sqrt(n_pl / (math.pi**2 * 210e9 * section.i_y / LENGTH**2))
    phi = 0.5 * (1 + 0.49 * (slenderness - 0.2) + slenderness**2)
    n_b_rd = n_pl / (phi + math.sqrt(phi**2 - slenderness**2))
    got = utilization(section, ec3_steel_check("ec3", "EN 1993-1-1"), tension=240e3, compression=160e3)
    assert got == pytest.approx(160e3 / n_b_rd, rel=2e-3)
    assert got > 1.0 > 240e3 / n_pl


def test_timber_takes_the_smaller_compression_to_buckling():
    side = 0.2
    section = Section.create_rectangular_section("200x200", MaterialLibrary.glulam_GL24h(), h=side, b=side)
    # EN 1995-1-1 §6.3.2 for GL24h, k_mod 0.6, gamma_M 1.25.
    slenderness = LENGTH / (side / math.sqrt(12)) / math.pi * math.sqrt(24e6 / 9.6e9)
    k = 0.5 * (1 + 0.1 * (slenderness - 0.3) + slenderness**2)
    k_c = 1 / (k + math.sqrt(k**2 - slenderness**2))
    got = utilization(
        section, ec5_timber_check("ec5", "EN 1995-1-1", service_class=1), tension=18e3, compression=12e3
    )
    assert got == pytest.approx(12e3 / side**2 / (k_c * 0.6 * 24e6 / 1.25), rel=2e-3)
