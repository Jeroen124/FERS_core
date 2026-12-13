"""A factory I-section gets the same EN 1993-1-1 Table 6.2 buckling curves whatever
length unit its dimensions are in, and a model refuses curves set for another unit."""

import pytest

from fers_core import FERS, Material, Member, MemberSet, NodalSupport, Node, Section
from fers_core.settings.units_settings import LENGTH_TO_M, UnitSettings

STEEL = Material("S355", e_mod=210e9, g_mod=81e9, density=7850.0, yield_stress=355e6)

# Dimensions in m; (curve_y, curve_z, curve_lt) with local z the strong axis.
CASES = {
    # h/b = 1.0 <= 1.2, t_f = 19 mm <= 100 mm: strong b, weak c.
    "HEB300": (Section.create_he, dict(h=0.300, b=0.300, t_f=0.019, t_w=0.011, r=0.027), ("C", "B", "A")),
    # h/b = 2.0 > 1.2, t_f = 10.7 mm <= 40 mm: strong a, weak b.
    "IPE300": (
        Section.create_ipe_section,
        dict(h=0.300, b=0.150, t_f=0.0107, t_w=0.0071, r=0.015),
        ("B", "A", "A"),
    ),
    # 24 x 8 x 0.5 in, t_f = 12.7 mm <= 40 mm: strong b, weak c; h/b = 3 > 2 for LT.
    "welded I": (
        Section.create_welded_i_section,
        dict(h=0.6096, b=0.2032, t_f=0.0127, t_w=0.00635),
        ("C", "B", "D"),
    ),
    # t_f = 50 mm > 40 mm: strong c, weak d.
    "welded I, thick flanges": (
        Section.create_welded_i_section,
        dict(h=0.800, b=0.300, t_f=0.050, t_w=0.020),
        ("D", "C", "D"),
    ),
}


@pytest.fixture(autouse=True)
def _no_meshing(monkeypatch):
    # The curves do not read the mesh, and a mesh sized b/1000 is very fine in mm.
    def meshed(shape, p, shift, mesh_size):
        return {
            "area": 2 * p["b"] * p["t_f"] + (p["d"] - 2 * p["t_f"]) * p["t_w"],
            "i_y": 1.0,
            "i_z": 1.0,
            "j": 1.0,
        }

    monkeypatch.setattr(Section, "_meshed", staticmethod(meshed))


def _curves(section):
    return tuple(section.ec3[f"buckling_curve_{axis}"] for axis in ("y", "z", "lt"))


@pytest.mark.parametrize("unit", ["m", "mm", "in"])
@pytest.mark.parametrize("name", CASES)
def test_an_i_section_has_the_same_curves_in_m_mm_and_in(name, unit):
    factory, dims_m, expected = CASES[name]
    dims = {k: v / LENGTH_TO_M[unit] for k, v in dims_m.items()}
    section = factory(name, STEEL, **dims, length_unit=unit)
    assert _curves(section) == expected
    assert section.curve_length_unit == unit


def _mm_model(section):
    model = FERS()
    model.settings.unit_settings = UnitSettings(length_unit="mm", pressure_unit="MPa")
    base, tip = Node(0, 0, 0, nodal_support=NodalSupport()), Node(3000, 0, 0)
    model.add_member_set(MemberSet(members=[Member(start_node=base, end_node=tip, section=section)]))
    return model


STEEL_MPA = Material("S355", e_mod=210e3, g_mod=81e3, density=7850.0, yield_stress=355.0, pressure_unit="MPa")
IPE300_MM = dict(h=300.0, b=150.0, t_f=10.7, t_w=7.1, r=15.0)


def test_a_mm_model_takes_an_i_section_made_in_mm():
    model = _mm_model(Section.create_ipe_section("IPE300", STEEL_MPA, **IPE300_MM, length_unit="mm"))
    ec3 = model.to_dict()["model"]["sections"][0]["ec3"]
    assert (ec3["buckling_curve_y"], ec3["buckling_curve_z"]) == ("B", "A")


def test_a_mm_model_refuses_an_i_section_given_its_curves_in_m():
    model = _mm_model(Section.create_ipe_section("IPE300", STEEL_MPA, **IPE300_MM))
    with pytest.raises(ValueError, match="curves for dimensions in m; this model's lengthUnit is 'mm'"):
        model.to_dict()


def test_an_unknown_length_unit_is_refused():
    with pytest.raises(ValueError, match="Unknown length_unit 'inch'"):
        Section.create_ipe_section("IPE300", STEEL_MPA, **IPE300_MM, length_unit="inch")
