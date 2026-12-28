"""The EN 1993-1-1 check has a row for the torque in a tube, and says so where it leaves one out (§6.2.7)."""

import math

import pytest

from fers_core import FERS, MaterialLibrary, Member, MemberSet, NodalMoment, NodalSupport, Node, Section
from fers_core.unity_checks import ec3_steel_check


def governing(section_name, torque):
    model = FERS()
    root, tip = Node(0, 0, 0, nodal_support=NodalSupport()), Node(2, 0, 0)
    section = Section.from_name(section_name, MaterialLibrary.S355())
    model.add_member_set(MemberSet([Member(root, tip, section)]))
    case = model.create_load_case("T")
    NodalMoment(tip, case, torque, (1, 0, 0))
    model.create_load_combination("ULS", {case: 1.0}, limit_state="ULS")
    model.add_unity_check(ec3_steel_check("ec3", "EN 1993-1-1"))
    model.run_analysis()
    return model.unity_check_results()[0]["governing"]


def test_a_tube_has_a_row_for_its_torque():
    # T_Rd = 2·A_m·t·f_y/√3, A_m inside the middle of the wall, whose corners have r = 7.5 mm outside.
    enclosed = 0.095**2 - (4 - math.pi) * 0.005**2
    t_rd = 2 * enclosed * 0.005 * 355e6 / math.sqrt(3)
    got = governing("SHS100x100x5", 2 * t_rd)
    assert got["utilization"] == pytest.approx(2.0, rel=1e-3)
    assert got["status"].value == "Red"


def test_an_open_section_says_that_its_torsion_is_not_checked():
    got = governing("IPE300", 1e3)
    assert got["status"].value == "NotChecked"
    assert "Torsion (EN 1993-1-1 §6.2.7) is not checked: an open section" in got["message"]
