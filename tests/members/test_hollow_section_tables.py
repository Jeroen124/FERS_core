"""The library's tubes against their product standards.

EN 10210-2 (hot-finished) and EN 10219-2 (cold-formed) work a tube's properties out
with rounded corners. The library drew them square until 0.2.77, which put A, I and W
1 to 3 % high: on the unsafe side of a check.
"""

import math
import re

import pytest

from fers_core import Material, hollow_standard, list_sections
from fers_core.members.section import Section

S235 = Material(name="S235", e_mod=210e9, g_mod=81e9, density=7850, yield_stress=235e6)

# Corner radii over the wall, outside and inside. EN 10219-2 takes 2t outside up to a
# 6 mm wall, and no cold-formed row is thicker.
RADII = {"EN 10210-2": (1.5, 1.0), "EN 10219-2": (2.0, 1.0)}


def _dimensions(name):
    match = re.fullmatch(r"[RS]HS ([\d.]+)x([\d.]+)x([\d.]+)", name)
    return tuple(float(v) / 1000 for v in match.groups())


@pytest.mark.parametrize("name", list_sections("RHS") + list_sections("SHS"))
def test_a_tube_has_the_area_of_its_rounded_corners(name):
    h, b, t = _dimensions(name)
    standard = hollow_standard(name)
    k_out, k_in = RADII[standard]
    assert standard == "EN 10210-2" or t <= 0.006
    area = 2 * t * (h + b - 2 * t) - (4 - math.pi) * ((k_out * t) ** 2 - (k_in * t) ** 2)
    # 16-point corner arcs are 0.04 % out at most; square corners 0.7 % or more.
    assert Section.from_name(name, S235).area == pytest.approx(area, rel=1e-3)


# The printed tables: A in cm², then (strong, weak) I in cm⁴, W_el and W_pl in cm³.
# SCI Blue Book, BS EN 10210-2 and BS EN 10219-2 sections (steelforlifebluebook.co.uk).
PRINTED = {
    "SHS 80x80x5": ("EN 10210-2", "A", 14.7, (137, 137), (34.2, 34.2), (41.1, 41.1)),
    "RHS 200x100x8": ("EN 10210-2", "A", 44.8, (2230, 739), (223, 148), (282, 172)),
    "SHS 80x80x6": ("EN 10219-2", "C", 16.8, (149, 149), (37.3, 37.3), (45.8, 45.8)),
    "RHS 100x50x3": ("EN 10219-2", "C", 8.41, (106, 36.1), (21.3, 14.4), (26.7, 16.4)),
}


@pytest.mark.parametrize("name", PRINTED)
def test_a_tube_has_its_printed_properties(name):
    standard, curve, area, inertia, w_el, w_pl = PRINTED[name]
    s = Section.from_name(name, S235)
    # Three printed figures and 16-point arcs: 0.6 %. A concentric inner corner is 1.1 % out.
    rel = 6e-3
    assert hollow_standard(name) == standard
    assert s.area * 1e4 == pytest.approx(area, rel=rel)
    assert (s.i_z * 1e8, s.i_y * 1e8) == pytest.approx(inertia, rel=rel)
    assert (s.wel_z * 1e6, s.wel_y * 1e6) == pytest.approx(w_el, rel=rel)
    assert (s.wpl_z * 1e6, s.wpl_y * 1e6) == pytest.approx(w_pl, rel=rel)
    assert {s.ec3[f"buckling_curve_{axis}"] for axis in ("y", "z", "lt")} == {curve}


def test_only_an_en_hollow_section_has_a_standard():
    assert hollow_standard("CHS 168.3x5") == "EN 10210-2"
    assert hollow_standard("IPE200") is None
    assert hollow_standard("HSS6X4X1/4") is None


def test_an_inner_radius_that_cuts_through_the_corner_is_refused():
    with pytest.raises(ValueError, match="cut through"):
        Section.create_rhs("RHS", S235, h=0.200, b=0.200, t=0.005, r_out=0.020, r_in=0.0)
