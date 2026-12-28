"""The EN 1993-1-1 check works out the section class from the plate sizes the library gives."""

import math

import pytest

from fers_core import MaterialLibrary, Section, check_strut

LENGTH = 3.0


def governing(section, axial_load):
    model = check_strut(LENGTH, section, material="S355", axial_load=axial_load)
    model.run_analysis()
    return model.unity_check_results()[0]["governing"]


def test_a_slender_tube_is_checked_on_its_effective_area():
    section = Section.from_name("SHS400x400x6", MaterialLibrary.S355())
    # EN 1993-1-5 §4.4: four walls of c = b - 3t in uniform compression.
    wall, t = 0.400 - 3 * 0.006, 0.006
    plate_slenderness = wall / t / (28.4 * math.sqrt(235 / 355) * 2)
    rho = (plate_slenderness - 0.22) / plate_slenderness**2
    n_c_rd = (section.area - 4 * (1 - rho) * wall * t) * 355e6
    # EN 1993-1-1 §6.3.1, curve c.
    slenderness = math.sqrt(n_c_rd / (math.pi**2 * 210e9 * section.i_y / LENGTH**2))
    phi = 0.5 * (1 + 0.49 * (slenderness - 0.2) + slenderness**2)
    n_b_rd = n_c_rd * min(1.0, 1 / (phi + math.sqrt(phi**2 - slenderness**2)))

    got = governing(section, 2850e3)
    assert got["utilization"] == pytest.approx(2850e3 / n_b_rd, rel=2e-3)
    assert got["utilization"] > 1.0
    assert "Class 4 (wall, c/t 63.67 over 34.17), from the section's profile" in got["message"]


def test_a_stocky_section_reads_as_with_its_class_given():
    section = Section.from_name("HEB200", MaterialLibrary.S355())
    worked_out = governing(section, 1000e3)
    section.ec3 = {**section.ec3, "section_class": 1}
    assert worked_out["utilization"] == governing(section, 1000e3)["utilization"]
    assert "Class 1, from the section's profile" in worked_out["message"]


def test_an_angle_says_that_its_class_is_assumed():
    angle = Section.from_name("L100x100x10", MaterialLibrary.S355())
    assert angle.profile is None
    assert "Class 1 assumed, not checked" in governing(angle, 50e3)["message"]
