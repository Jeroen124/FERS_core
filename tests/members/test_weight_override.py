import json

import pytest

from fers_core import FERS, MaterialLibrary, Member, MemberSet, NodalMass, NodalSupport, Node, Section
from fers_core.builders import create_beam

RHO_A_G = 7850.0 * 9.81


def _self_weight_reaction(override):
    model = create_beam(5.0, "IPE180")
    model.settings.analysis_options.enable_self_weight = True
    for member in model.members:
        member.weight_override = override
    model.run_analysis()
    reactions = model.resultsbundle.loadcases["Self-weight"].reaction_nodes.values()
    return sum(reaction.nodal_forces.fy for reaction in reactions), model


def _arm(**member_options):
    """A 3 m cantilever, 100 kg at its tip."""
    model = FERS()
    section = Section.from_name("HEB200", MaterialLibrary.S235())
    nodes = [Node(0.5 * i, 0.0, 0.0) for i in range(7)]
    nodes[0].nodal_support = NodalSupport()
    members = [Member(a, b, section=section, **member_options) for a, b in zip(nodes, nodes[1:])]
    model.add_member_set(MemberSet(members))
    model.add_nodal_mass(NodalMass(nodes[-1], 100.0))
    model.add_modal_analysis(num_modes=1)
    return model


def _reloaded(model):
    return FERS.from_dict(json.loads(json.dumps(model.to_dict())))


def test_zero_takes_the_self_weight_away():
    reaction, _ = _self_weight_reaction(0.0)
    assert reaction == pytest.approx(0.0, abs=1e-9)


def test_none_leaves_the_self_weight_to_the_section():
    reaction, model = _self_weight_reaction(None)
    area = model.members[0].section.area
    assert reaction == pytest.approx(RHO_A_G * area * 5.0, rel=1e-6)


def test_zero_takes_the_modal_mass_away():
    model = _arm(weight_override=0.0)
    model.run_analysis()
    mode = model.resultsbundle.modal["modes"][0]
    # Only the 100 kg is left. 3EI/L³ alone gives 10.88 Hz; shear takes 0.2 % off.
    assert mode["natural_frequency"] == pytest.approx(10.864, abs=0.005)
    assert mode["modal_mass"] == pytest.approx(100.0, rel=1e-6)


@pytest.mark.parametrize("override", [None, 0.0, 1e-6, 1500.0])
def test_a_saved_override_loads_as_it_was(override):
    reloaded = _reloaded(_arm(weight_override=override))
    assert {member.weight_override for member in reloaded.get_all_members()} == {override}


def test_a_file_with_weight_zero_still_means_the_section():
    saved = _arm().to_dict()
    assert {member["weight"] for member in saved["model"]["members"]} == {0.0}
    assert {member.weight_override for member in FERS.from_dict(saved).get_all_members()} == {None}


def _bar(member_type, **options):
    section = None if member_type == "Rigid" else Section.from_name("IPE80", MaterialLibrary.S235())
    return Member(
        Node(0.0, 0.0, 0.0), Node(5.0, 0.0, 0.0), section=section, member_type=member_type, **options
    )


@pytest.mark.parametrize("member_type", ["Cable", "Rigid"])
def test_an_override_the_solver_would_ignore_is_refused(member_type):
    with pytest.raises(ValueError, match=f"weight_override.*{member_type}"):
        _bar(member_type, weight_override=1500.0)

    bar = _bar(member_type)
    with pytest.raises(ValueError, match=f"weight_override.*{member_type}"):
        bar.weight_override = 1500.0
    assert bar.weight_override is None


def test_an_override_is_refused_when_the_member_became_a_cable_later():
    bar = _bar("Normal", weight_override=1500.0)
    bar.member_type = type(bar.member_type).CABLE
    with pytest.raises(ValueError, match="weight_override.*Cable"):
        bar.to_dict()


def test_a_cable_cannot_be_made_weightless_but_a_rigid_member_already_is():
    with pytest.raises(ValueError, match="weight_override.*Cable"):
        _bar("Cable", weight_override=0.0)
    assert _bar("Rigid", weight_override=0.0).weight_override == 0.0


@pytest.mark.parametrize("member_type", ["Cable", "Rigid"])
def test_a_file_with_an_ignored_weight_still_loads(member_type):
    """Old files carry the member's mass in `weight` on every member."""
    saved = _arm().to_dict()
    for member in saved["model"]["members"]:
        member.update(weight=73.9, member_type=member_type)
    reloaded = FERS.from_dict(saved)
    assert {member.weight_override for member in reloaded.get_all_members()} == {None}


def test_a_moved_copy_keeps_the_override():
    model = _arm(weight_override=0.0)
    moved = FERS.translate_model(model, (0.0, 5.0, 0.0))
    assert {member.weight_override for member in moved.get_all_members()} == {0.0}
    moved_set = FERS.translate_member_set(model.get_all_member_sets()[0], (0.0, 5.0, 0.0))
    assert {member.weight_override for member in moved_set.members} == {0.0}


def test_a_material_without_density_makes_its_members_weightless():
    model = create_beam(5.0, "IPE180")
    model.settings.analysis_options.enable_self_weight = True
    for member in model.members:
        member.section.material.density = 0
    model.run_analysis()
    reactions = model.resultsbundle.loadcases["Self-weight"].reaction_nodes.values()
    assert sum(reaction.nodal_forces.fy for reaction in reactions) == pytest.approx(0.0, abs=1e-9)
