"""Timber materials and the solid rectangle: family, EN 338 / EN 14080 values, exact J."""

import json

import pytest

from fers_core.builders import _resolve_material, check_beam, check_strut
from fers_core.members.material import Material, is_steel_like
from fers_core.members.material_library import MaterialLibrary
from fers_core.members.section import Section

# EN 338:2016 and EN 14080:2013, mean values: E0,mean, G_mean (Pa), rho_mean (kg/m3), f_m,k (Pa).
TIMBER = {
    "Timber C16": (8.0e9, 0.50e9, 370, 16e6),
    "Timber C24": (11.0e9, 0.69e9, 420, 24e6),
    "Glulam GL24h": (11.5e9, 0.65e9, 420, 24e6),
    "Glulam GL28h": (12.6e9, 0.65e9, 460, 28e6),
}


@pytest.mark.parametrize("name", sorted(TIMBER))
def test_timber_presets_match_the_standards(name):
    m = MaterialLibrary.get(name)
    assert (m.e_mod, m.g_mod, m.density, m.yield_stress) == TIMBER[name]
    assert m.family == "Timber"


def test_every_library_material_has_a_family():
    families = {n: MaterialLibrary.get(n).family for n in MaterialLibrary.list_available()}
    assert families["S355"] == "Steel"
    assert families["Aluminium 6061-T6"] == "Aluminium"
    assert families["Concrete C30/37"] == "Concrete"
    assert families["Bronze CuSn8"] == "Other"
    assert None not in families.values()


def test_family_round_trips_and_is_left_out_when_unset():
    m = Material("Timber C24", 11.0e9, 0.69e9, 420, 24e6, family="timber")
    assert m.family == "Timber"
    d = m.to_dict()
    assert d["family"] == "Timber"
    assert Material.from_dict(json.loads(json.dumps(d))).family == "Timber"
    assert "family" not in Material("Old", 210e9, 81e9, 7850, 235e6).to_dict()


def test_unknown_family_is_refused():
    with pytest.raises(ValueError, match="Unknown material family"):
        Material("Wood", 11e9, 0.69e9, 420, 24e6, family="Wood")


@pytest.mark.parametrize("name, expected", [("C24", "Timber C24"), ("gl24h", "Glulam GL24h")])
def test_builders_resolve_a_strength_class(name, expected):
    assert _resolve_material(name).name == expected


def test_builder_steel_grades_carry_the_steel_family():
    assert _resolve_material("S355").family == "Steel"


def test_steel_checks_refuse_timber():
    c24 = MaterialLibrary.timber_C24()
    joist = Section.create_rectangular_section("C24 75x225", c24, h=0.225, b=0.075)
    with pytest.raises(ValueError, match="C24 is timber"):
        check_beam(4.2, joist, material=c24, udl=2400.0)
    with pytest.raises(ValueError, match="C24 is timber"):
        check_strut(2.5, joist, material=c24, axial_load=10_000.0)


def test_steel_checks_refuse_timber_by_e_over_g_without_a_family():
    wood = Material("Wood", 11.0e9, 0.69e9, 420, 24e6)
    with pytest.raises(ValueError, match="not steel"):
        check_beam(4.2, "IPE200", material=wood, udl=2400.0)


def test_steel_with_its_torsion_freed_is_still_steel():
    # E/G far outside timber's band, as the engine's tests/051 model has it.
    assert is_steel_like(Material("S235 free torsion", 210e9, 210e9 / 2.6e6, 7850, 235e6))


# Roark, Table 10.7 case 4: J = beta * a * c^3 with a the long side and c the short.
@pytest.mark.parametrize("ratio, beta", [(1.0, 0.1406), (2.0, 0.229), (3.0, 0.263), (10.0, 0.312)])
def test_rectangle_torsion_matches_roark(ratio, beta):
    c = 0.075
    j = Section._rectangle_torsion_constant(ratio * c, c)
    assert j == pytest.approx(beta * ratio * c * c**3, rel=2e-3)
    assert Section._rectangle_torsion_constant(c, ratio * c) == j


def test_rectangle_torsion_of_a_square_is_exact():
    # Timoshenko & Goodier: 0.1406 a^4 for a square, to four digits.
    assert Section._rectangle_torsion_constant(1.0, 1.0) == pytest.approx(0.140577, rel=1e-5)


def test_rectangle_properties_bend_strongly_about_local_z():
    s = Section.create_rectangular_section("C24 75x225", MaterialLibrary.timber_C24(), h=0.225, b=0.075)
    assert s.area == pytest.approx(0.075 * 0.225)
    assert s.i_z == pytest.approx(0.075 * 0.225**3 / 12)
    assert s.i_y == pytest.approx(0.225 * 0.075**3 / 12)
    assert s.wel_z == pytest.approx(0.075 * 0.225**2 / 6)
    assert s.wpl_z == pytest.approx(0.075 * 0.225**2 / 4)
    assert s.i_z > s.i_y
    assert s.ec3 is None


def test_steel_flat_bar_gets_its_ec3_block():
    s = Section.create_rectangular_section("FL 100x20", MaterialLibrary.S235(), h=0.1, b=0.02)
    assert s.ec3 is not None
    assert s.ec3["buckling_curve_y"] == "C"


def test_rectangle_needs_positive_dimensions():
    with pytest.raises(ValueError):
        Section.create_rectangular_section("bad", MaterialLibrary.timber_C24(), h=0.0, b=0.075)
