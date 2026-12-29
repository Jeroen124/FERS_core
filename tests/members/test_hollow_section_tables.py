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


# Corner radii over the wall, outside and inside: EN 10219-2 takes 2t, 2.5t or 3t outside for
# a wall up to 6 mm, up to 10 mm or thicker.
def _radii(standard, t):
    if standard == "EN 10210-2":
        return 1.5, 1.0
    k = 2.0 if t <= 0.006 else 2.5 if t <= 0.010 else 3.0
    return k, k - 1.0


def _curves(section):
    return tuple(section.ec3[f"buckling_curve_{axis}"] for axis in ("y", "z", "lt"))


def _dimensions(name):
    match = re.fullmatch(r"[RS]HS ([\d.]+)x([\d.]+)x([\d.]+)", name)
    return tuple(float(v) / 1000 for v in match.groups())


@pytest.mark.parametrize("name", list_sections("RHS") + list_sections("SHS"))
def test_a_tube_has_the_area_of_its_rounded_corners(name):
    h, b, t = _dimensions(name)
    k_out, k_in = _radii(hollow_standard(name), t)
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
    assert _curves(s) == (curve, curve, curve if s.h == s.b else "D")


# Cold-formed sizes added from the same Blue Book (BS EN 10219-2): A in cm², then (strong, weak)
# I and I_t in cm⁴. They take 2t, 2.5t and 3t corners, and a CHS takes curve c.
PRINTED_COLD_FORMED = {
    "RHS 70x40x4": (7.75, (46.0, 18.9), 45.8),
    "RHS 140x80x8": (30.4, (708, 293), 731),
    "RHS 400x200x12": (132, (26200, 8980), 22800),
    "SHS 350x350x10": (133, (25200, 25200), 40100),
    "CHS 33.7x3": (2.89, (3.44, 3.44), 6.88),
}


@pytest.mark.parametrize("name", PRINTED_COLD_FORMED)
def test_an_added_cold_formed_tube_has_its_printed_properties(name):
    area, inertia, torsion = PRINTED_COLD_FORMED[name]
    s = Section.from_name(name, S235)
    assert hollow_standard(name) == "EN 10219-2"
    assert s.area * 1e4 == pytest.approx(area, rel=6e-3)
    assert (max(s.i_y, s.i_z) * 1e8, min(s.i_y, s.i_z) * 1e8) == pytest.approx(inertia, rel=6e-3)
    assert s.j * 1e8 == pytest.approx(torsion, rel=6e-3)
    assert _curves(s) == ("C", "C", "D" if name.startswith("RHS") else "C")


def test_only_an_en_hollow_section_has_a_standard():
    assert hollow_standard("CHS 168.3x5") == "EN 10210-2"
    assert hollow_standard("IPE200") is None
    assert hollow_standard("HSS6X4X1/4") is None


def test_an_inner_radius_that_cuts_through_the_corner_is_refused():
    with pytest.raises(ValueError, match="cut through"):
        Section.create_rhs("RHS", S235, h=0.200, b=0.200, t=0.005, r_out=0.020, r_in=0.0)
