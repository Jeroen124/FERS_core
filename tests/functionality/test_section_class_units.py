"""A section factory classifies with the material's yield stress in Pa, whatever
unit the material is in, and a model refuses a class read in another unit."""

import pytest

from fers_core import FERS, Material, Member, MemberSet, NodalSupport, Node, Section
from fers_core.members.material_library import MaterialLibrary
from fers_core.settings.units_settings import PRESSURE_TO_PA, UnitSettings, pressure_symbol

# A welded I in inches. In compression at 50 ksi its web is class 4:
# c/t = 23/0.25 = 92 > 42·eps = 34.7. Read as 50 Pa, eps is 2168 and it was class 1.
WELDED_I = dict(h=24.0, b=8.0, t_f=0.5, t_w=0.25, classify_for="compression", length_unit="in")
F_Y_PA = 50.0 * PRESSURE_TO_PA["ksi"]
IPE600 = dict(h=0.600, b=0.220, t_f=0.0190, t_w=0.0120, r=0.024, classify_for="compression")


def _steel(yield_stress, pressure_unit=None):
    per_pa = 1.0 / PRESSURE_TO_PA[pressure_symbol(pressure_unit or "Pa")]
    return Material(
        "A992",
        e_mod=200e9 * per_pa,
        g_mod=77e9 * per_pa,
        density=7850.0,
        yield_stress=yield_stress,
        family="Steel",
        pressure_unit=pressure_unit,
    )


def _model(pressure_unit):
    model = FERS()
    units = UnitSettings(length_unit="in", force_unit="kip", pressure_unit=pressure_unit)
    model.settings.unit_settings = units
    return model


def _add_beam(model, section):
    base, tip = Node(0, 0, 0, nodal_support=NodalSupport()), Node(144, 0, 0)
    model.add_member_set(MemberSet(members=[Member(start_node=base, end_node=tip, section=section)]))


@pytest.mark.parametrize("unit", ["ksi", "psi", "MPa"])
def test_a_factory_classifies_a_material_in_any_unit_as_in_pa(unit):
    reference = Section.create_welded_i_section("W", _steel(F_Y_PA), **WELDED_I)
    section = Section.create_welded_i_section("W", _steel(F_Y_PA / PRESSURE_TO_PA[unit], unit), **WELDED_I)
    assert reference.ec3["section_class"] == 4
    assert section.ec3.keys() == reference.ec3.keys()
    for key, expected in reference.ec3.items():
        if isinstance(expected, float):
            assert section.ec3[key] == pytest.approx(expected, rel=1e-12), key
        else:
            assert section.ec3[key] == expected, key
    assert section.class_pressure_unit == unit


@pytest.mark.parametrize("unit", ["Pa", "MPa", "ksi"])
def test_an_ipe600_in_s355_has_one_class_and_effective_area_in_pa_mpa_and_ksi(unit):
    steel = _steel(355e6 / PRESSURE_TO_PA[unit], unit)
    ipe = Section.create_ipe_section("IPE600", steel, **IPE600)
    # EN 1993-1-5 §4.4 on the web, c/t = 0.514/0.012 = 42.8 > 42·eps = 34.2; the flanges are class 1.
    lambda_p = (0.514 / 0.012) / (28.4 * (235 / 355) ** 0.5 * 2.0)
    rho = (lambda_p - 0.22) / lambda_p**2
    assert ipe.ec3["section_class"] == 4
    assert ipe.ec3["a_eff"] == pytest.approx(ipe.area - (1.0 - rho) * 0.514 * 0.012, rel=1e-9)


def test_a_model_read_back_gives_its_materials_its_pressure_unit():
    model = _model("ksi")
    _add_beam(model, Section.create_welded_i_section("W", _steel(50.0, "ksi"), **WELDED_I))
    steel = FERS.from_dict(model.to_dict()).get_unique_materials_from_all_member_sets()[0]
    assert steel.pressure_unit == "ksi"
    assert Section.create_welded_i_section("W2", steel, **WELDED_I).ec3["section_class"] == 4


def test_a_pa_model_read_back_can_be_given_other_units():
    model = FERS()
    _add_beam(model, Section("W", _steel(355e6), i_y=1.0, i_z=1.0, j=1.0, area=1.0))
    loaded = FERS.from_dict(model.to_dict())
    loaded.settings.unit_settings = UnitSettings(pressure_unit="MPa")
    loaded.to_dict()


def test_the_engines_lowercase_pressure_tokens_read_as_their_units():
    pa_model = FERS()
    pa_model.settings.unit_settings = UnitSettings(pressure_unit="pa")
    _add_beam(pa_model, Section.from_name("IPE200", MaterialLibrary.S355()))
    pa_model.to_dict()

    model = _model("mpa")
    _add_beam(model, Section.create_welded_i_section("W", _steel(345.0, "mpa"), **WELDED_I))
    steel = FERS.from_dict(model.to_dict()).get_unique_materials_from_all_member_sets()[0]
    assert steel.pressure_unit == "MPa"
    assert Section.create_welded_i_section("W2", steel, **WELDED_I).ec3["section_class"] == 4


def test_the_s460_buckling_curve_reads_the_unit_too():
    rhs = Section.create_rhs("RHS", _steel(460.0, "MPa"), h=0.2, b=0.1, t=0.008)
    assert rhs.ec3["buckling_curve_y"] == "A0"


def test_a_ksi_model_takes_a_section_classified_in_ksi():
    model = _model("ksi")
    _add_beam(model, Section.create_welded_i_section("W", _steel(50.0, "ksi"), **WELDED_I))
    assert model.to_dict()["model"]["sections"][0]["ec3"]["section_class"] == 4


def test_a_ksi_model_refuses_a_section_classified_with_f_y_read_in_pa():
    model = _model("ksi")
    _add_beam(model, Section.create_welded_i_section("W", _steel(50.0), **WELDED_I))
    with pytest.raises(ValueError, match="read in Pa; this model's pressureUnit is 'ksi'"):
        model.to_dict()


def test_a_material_in_another_unit_than_the_model_is_refused():
    model = _model("ksi")
    _add_beam(model, Section("W", _steel(345.0, "MPa"), i_y=1.0, i_z=1.0, j=1.0, area=1.0))
    with pytest.raises(ValueError, match="Material 'A992' is in MPa; this model's pressureUnit is 'ksi'"):
        model.to_dict()


def test_an_unclassified_section_needs_no_unit():
    model = _model("MPa")
    unclassified = {**WELDED_I, "classify_for": None}
    _add_beam(model, Section.create_welded_i_section("W", _steel(355.0), **unclassified))
    assert "section_class" not in model.to_dict()["model"]["sections"][0]["ec3"]


def test_an_unknown_pressure_unit_is_refused():
    with pytest.raises(ValueError, match="Unknown pressure_unit 'N/mm2'"):
        Material("S355", e_mod=210e3, g_mod=81e3, density=7850, yield_stress=355.0, pressure_unit="N/mm2")
