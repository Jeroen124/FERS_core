"""The AISC 360-22 steel check from Python: the builder, the section profile, ASTM
presets and catalogue sections in US units."""

import pytest

from fers_core import (
    FERS,
    AnalysisOrder,
    Material,
    MaterialLibrary,
    Member,
    MemberSet,
    NodalLoad,
    NodalSupport,
    Node,
    Section,
)
from fers_core.sections import aisc, british_steel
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


def test_webs_beyond_g21a_at_50_ksi_are_the_specifications_eight():
    """The note to G2.1(a): every current W and HP shape has h/t_w ≤ 2.24·√(E/F_y) at
    50 ksi (φ_v = 1.00) but these eight."""
    beyond = set()
    for source in (british_steel, aisc):
        for family in ("W", "HP"):
            for name in source.FAMILIES[family][0]:
                d = source.dimensions(name)
                k_des = aisc.k_des(name) or d["t_f"] + d["r"]
                if (d["h"] - 2 * k_des) / d["t_w"] > 2.24 * (29_000 / 50) ** 0.5:
                    beyond.add(name)
    assert beyond == {
        "W44X230",
        "W40X149",
        "W36X135",
        "W33X118",
        "W30X90",
        "W24X55",
        "W16X26",
        "W12X14",
    }


def _checked_cantilever(section, load):
    """The AISC result of a cantilever of 0.5 m with a load at its tip."""
    model = FERS()
    model.settings.analysis_options.order = AnalysisOrder.LINEAR
    fixed, free = Node(0, 0, 0, nodal_support=NodalSupport()), Node(0.5, 0, 0)
    model.add_member_set(MemberSet([Member(fixed, free, section)]))
    case = model.create_load_case("D", action="Dead")
    NodalLoad(free, case, load, (0, -1, 0))
    model.create_load_combination("1.0D", {case: 1.0}, limit_state="ULS")
    model.add_unity_check(
        aisc360_steel_check(
            "shear", "AISC 360-22", stability_method="EffectiveLength", braced_frame=True, include_ltb=False
        )
    )
    model.run_analysis()
    return model.unity_check_results()[0]["per_entity"][0]


def test_w24x55_in_shear_takes_phi_090():
    section = Section.from_name("W24X55", MaterialLibrary.A992())
    assert section.profile["k_des"] == pytest.approx(1.01 * 0.0254)
    trace = _checked_cantilever(section, 1_115e3)["trace"]
    shear = [row for row in trace if "shear" in row["label"].lower()]
    # φ_v·V_n = 0.90·0.6·F_y·d·t_w = 1,115 kN; with φ_v = 1.00 it read 0.90.
    assert max(row["value"] for row in shear) == pytest.approx(1.0, abs=2e-3)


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
    flat = Section.create_rectangular_section("FL", steel, h=0.1, b=0.02)
    assert flat.profile == {"kind": "SolidRect"}
    for material in (MaterialLibrary.timber_C24(), MaterialLibrary.concrete_C30_37()):
        assert Section.create_rectangular_section("other", material, h=0.3, b=0.2).profile is None


def test_a_flat_bar_is_checked_in_bending():
    bar = Section.create_rectangular_section("FL100x20", MaterialLibrary.S355(), h=0.1, b=0.02)
    result = _checked_cantilever(bar, 20e3)
    # F11.1: φ_b·F_y·Z = 0.9·355·(20·100²/4) N·mm = 15.975 kN·m
    assert result["utilization"] == pytest.approx(10.0 / 15.975)
