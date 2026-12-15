"""A section factory meshes a profile alike in m, mm and in, so its meshed values are
one set of numbers in three units. It sized the mesh by b/1000 in model units, which
sectionproperties reads as an element area: in mm that mesh was a thousand times finer
than in m, took minutes, and gave another J, i_w and shear areas."""

import time

import pytest

from fers_core import Material, Section
from fers_core.members import _mesh_table
from fers_core.members import section as section_module
from fers_core.settings.units_settings import LENGTH_TO_M

STEEL = Material("S355", e_mod=210e9, g_mod=81e9, density=7850.0, yield_stress=355e6)
UNITS = ("m", "mm", "in")

# Dimensions in m.
CASES = {
    "HEB300": (Section.create_he, dict(h=0.300, b=0.300, t_f=0.019, t_w=0.011, r=0.027)),
    "IPE300": (Section.create_ipe_section, dict(h=0.300, b=0.150, t_f=0.0107, t_w=0.0071, r=0.015)),
    "welded I 24x8": (Section.create_welded_i_section, dict(h=0.6096, b=0.2032, t_f=0.0127, t_w=0.00635)),
}
LENGTH_POWER = {
    "area": 2,
    "i_y": 4,
    "i_z": 4,
    "j": 4,
    "i_w": 6,
    "a_sy": 2,
    "a_sz": 2,
    "wel_y": 3,
    "wel_z": 3,
    "wpl_y": 3,
    "wpl_z": 3,
}


@pytest.fixture
def element_counts(monkeypatch):
    """Every section meshed afresh, the catalogue table bypassed, its element count kept."""
    counts = []
    sectionproperties = section_module._sp_analysis

    class Counting:
        @staticmethod
        def Section(geometry, **kwargs):
            analysis = sectionproperties.Section(geometry, **kwargs)
            counts.append(len(analysis.elements))
            return analysis

    monkeypatch.setattr(section_module, "_sp_analysis", Counting)
    monkeypatch.setattr(_mesh_table, "recording", {})
    return counts


def _build(name, unit):
    factory, dims_m = CASES[name]
    dims = {k: v / LENGTH_TO_M[unit] for k, v in dims_m.items()}
    return factory(name, STEEL, **dims, length_unit=unit)


@pytest.mark.parametrize("unit", ["mm", "in"])
@pytest.mark.parametrize("name", CASES)
def test_a_section_has_the_mesh_it_has_in_m(name, unit, element_counts):
    _build(name, "m")
    _build(name, unit)
    in_m, in_unit = element_counts
    assert in_unit == in_m


@pytest.mark.parametrize("unit", ["mm", "in"])
@pytest.mark.parametrize("name", CASES)
def test_the_meshed_values_are_the_m_values_scaled(name, unit, element_counts):
    in_m, section = _build(name, "m"), _build(name, unit)
    for prop, power in LENGTH_POWER.items():
        value = getattr(section, prop) * LENGTH_TO_M[unit] ** power
        assert value == pytest.approx(getattr(in_m, prop), rel=1e-9), prop
    # Doubly symmetric: no product of inertia to turn it to principal axes.
    assert section.i_yz is None and section.principal_axis_angle is None


@pytest.mark.parametrize("unit", UNITS)
def test_j_of_a_thin_walled_i_is_the_sum_of_b_t3_over_3(unit, element_counts):
    h, b, t_f, t_w = (v / LENGTH_TO_M[unit] for v in (0.600, 0.300, 0.006, 0.004))
    section = Section.create_welded_i_section("I", STEEL, h=h, b=b, t_f=t_f, t_w=t_w, length_unit=unit)
    # The sum leaves out the free flange tips (-1%) and the web-flange junctions (+0.5%).
    assert section.j == pytest.approx((2 * b * t_f**3 + (h - 2 * t_f) * t_w**3) / 3, rel=0.01)


def test_sections_in_mm_build_in_seconds(element_counts):
    started = time.perf_counter()
    for name in CASES:
        _build(name, "mm")
    assert time.perf_counter() - started < 20.0
