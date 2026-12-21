"""The AISC 360-22 steel check from Python: the builder, the section profile, ASTM
presets and catalogue sections in US units."""

import pytest

from fers_core import Material, MaterialLibrary, Section
from fers_core.unity_checks import aisc360_steel_check


def test_builder_writes_the_engines_spec():
    check = aisc360_steel_check("aisc", "AISC 360-22", design_method="asd", braced_frame=True, cb=1.0)
    spec = check["spec"]["Aisc360Steel"]
    assert spec["design_method"] == "Asd"
    assert spec["stability_method"] == "DirectAnalysis"
    assert (spec["braced_frame"], spec["cb"]) == (True, 1.0)
    assert "net_area_factor" not in spec
    # No limit state: the check picks its own design method's combinations.
    assert "limit_state" not in check


def test_builder_refuses_unknown_methods():
    with pytest.raises(ValueError):
        aisc360_steel_check("aisc", "AISC", design_method="WSD")
    with pytest.raises(ValueError):
        aisc360_steel_check("aisc", "AISC", stability_method="FirstOrder")


def test_a992_in_us_units():
    steel = MaterialLibrary.A992().in_units("ksi", "lb/ft3")
    assert steel.e_mod == pytest.approx(29_000.0)
    assert steel.g_mod == pytest.approx(11_200.0)
    assert (steel.yield_stress, steel.ultimate_stress) == (pytest.approx(50.0), pytest.approx(65.0))
    assert steel.density == pytest.approx(490.0)
    assert steel.pressure_unit == "ksi" and not steel.si_library
    assert steel.to_dict()["ultimate_stress"] == pytest.approx(65.0)


def test_ultimate_below_yield_is_refused():
    with pytest.raises(ValueError, match="ultimate_stress"):
        Material("x", 200e9, 80e9, 7850, 355e6, ultimate_stress=300e6)


def test_w18x50_in_inches_carries_its_profile():
    steel = MaterialLibrary.A992().in_units("ksi", "lb/ft3")
    s = Section.from_name("W18X50", steel, length_unit="in")
    # The catalogue's W18X50 may be British Steel's ASTM datasheet row, in metric
    # values: within half a percent of the AISC Shapes Database.
    assert s.area == pytest.approx(14.7, rel=5e-3)
    assert s.i_z == pytest.approx(800.0, rel=1e-2)
    assert s.wpl_z == pytest.approx(101.0, rel=5e-3)
    assert (s.h, s.b) == (pytest.approx(18.0, rel=5e-3), pytest.approx(7.50, rel=5e-3))
    p = s.profile
    assert p["kind"] == "IShape" and "welded" not in p
    assert p["t_f"] == pytest.approx(0.570, rel=5e-3)
    assert p["t_w"] == pytest.approx(0.355, rel=5e-3)
    # British Steel's root radius, 12.7 mm: the check takes the web h as d - 2·(t_f + r).
    assert p["r"] == pytest.approx(0.5, rel=1e-2)
    assert not s.si_library and s.curve_length_unit == "in"
    again = Section.from_dict(s.to_dict(), {steel.id: steel}, {})
    assert again.profile == p


def test_aisc_tubes_leave_the_corner_radius_to_the_check():
    steel = MaterialLibrary.A500_GrC_rect()
    s = Section.from_name("HSS6X4X1/4", steel)
    assert s.profile["kind"] == "RectHollow"
    assert "r" not in s.profile
    assert s.profile["t_w"] == pytest.approx(0.93 * 0.25 * 0.0254, rel=5e-3)


def test_factories_fill_the_profile():
    steel = MaterialLibrary.S355()
    welded = Section.create_welded_i_section("WI", steel, h=0.8, b=0.3, t_f=0.02, t_w=0.01)
    assert welded.profile == {"kind": "IShape", "t_f": 0.02, "t_w": 0.01, "welded": True}
    chs = Section.create_chs("CHS", steel, diameter=0.1683, thickness=0.005)
    assert chs.profile == {"kind": "RoundHollow", "t_w": 0.005}
