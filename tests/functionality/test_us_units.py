"""A model stored in US units solves, and SI library sections and material
presets are refused in a model stored in other units."""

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
from fers_core.builders import create_beam
from fers_core.settings.units_settings import UnitSettings

# A 12 ft cantilever, a 5 kip tip load, E = 29,000 ksi, I = 204 in^4.
SPAN_FT = 12.0
LOAD_KIP = 5.0
E_KSI = 29_000.0
I_IN4 = 204.0


def _us_model(length_unit="ft"):
    model = FERS()
    model.settings.unit_settings = UnitSettings(
        system="imperial",
        length_unit=length_unit,
        force_unit="kip",
        pressure_unit="ksi",
        density_unit="lb/ft3",
    )
    model.settings.analysis_options.order = AnalysisOrder.LINEAR
    return model


def _cantilever(model, section):
    base = Node(0, 0, 0, nodal_support=NodalSupport())
    tip = Node(SPAN_FT, 0, 0)
    model.add_member_set(MemberSet(members=[Member(start_node=base, end_node=tip, section=section)]))
    case = model.create_load_case(name="P")
    NodalLoad(node=tip, load_case=case, magnitude=LOAD_KIP, direction=(0, -1, 0))
    return base, tip


def _a992():
    return Material("A992", e_mod=E_KSI, g_mod=11_200.0, density=490.0, yield_stress=50.0, family="Steel")


def _w12x26_in_ft(material):
    """Strong axis about local z, which a load along Y bends; inches to feet."""
    ft = 12.0
    return Section(
        "W12X26", material, i_y=17.3 / ft**4, i_z=I_IN4 / ft**4, j=0.300 / ft**4, area=7.65 / ft**2
    )


def test_cantilever_in_ft_and_kip_matches_the_closed_form():
    model = _us_model()
    base, tip = _cantilever(model, _w12x26_in_ft(_a992()))
    units = model.to_dict()["settings"]["unit_settings"]
    assert (units["lengthUnit"], units["forceUnit"], units["pressureUnit"], units["densityUnit"]) == (
        "ft",
        "kip",
        "ksi",
        "lb/ft3",
    )

    model.run_analysis()
    result = model.resultsbundle.loadcases["P"]
    span_in = SPAN_FT * 12.0
    sag_in = LOAD_KIP * span_in**3 / (3.0 * E_KSI * I_IN4)
    assert result.displacement_nodes[str(tip.id)].dy * 12.0 == pytest.approx(-sag_in, rel=1e-9)
    reaction = result.reaction_nodes[str(base.id)].nodal_forces
    assert reaction.fy == pytest.approx(LOAD_KIP, rel=1e-9)
    assert abs(reaction.mz) == pytest.approx(LOAD_KIP * SPAN_FT, rel=1e-9)


@pytest.mark.parametrize("length_unit", ["ft", "mm"])
def test_a_library_section_needs_a_model_in_m(length_unit):
    model = _us_model(length_unit)
    _cantilever(model, Section.from_name("W12X26", _a992()))
    with pytest.raises(ValueError, match=f"Section 'W12X26'.*lengthUnit is '{length_unit}'"):
        model.to_dict()


def test_a_material_preset_needs_a_model_in_pa_and_kg_per_m3():
    model = _us_model()
    _cantilever(model, _w12x26_in_ft(MaterialLibrary.S355()))
    with pytest.raises(ValueError, match="Material 'S355'.*pressureUnit is 'ksi'"):
        model.run_analysis()


def test_library_items_are_marked_and_write_in_an_si_model():
    model = create_beam(6.0, "IPE300", material="S355", udl=5_000.0)
    section = model.members[0].section
    assert section.si_library and section.material.si_library
    assert MaterialLibrary.get("Timber C24").si_library
    assert not _a992().si_library
    assert model.to_dict()["model"]["sections"][0]["name"] == "IPE300"
