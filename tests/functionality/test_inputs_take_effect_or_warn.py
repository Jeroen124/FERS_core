"""Inputs the engine read as labels until 0.2.140: each now does what its name says, warns or is refused,
in the SDK as in the engine."""

import warnings

import pytest

from fers_core import FERS, Material, Node, PlateMeshSettings, PlateSurface
from fers_core.members.memberhinge import MemberHinge
from fers_core.settings.units_settings import UnitSettings


def test_imperial_with_every_unit_metric_is_refused():
    with pytest.raises(ValueError, match="lengthUnit m, forceUnit N"):
        UnitSettings(system="imperial")


def test_a_unit_system_its_fields_partly_contradict_warns():
    with pytest.warns(UserWarning, match="lengthUnit ft"):
        UnitSettings(system="metric", length_unit="ft")
    us = {"length_unit": "ft", "force_unit": "kip", "pressure_unit": "ksi", "density_unit": "lb/ft3"}
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        UnitSettings(system="imperial", **us)
        assert UnitSettings().system == "metric"
        # Left out, the label follows the units.
        assert UnitSettings(**us).to_dict()["system"] == "imperial"
        assert UnitSettings.from_dict({"lengthUnit": "in", "forceUnit": "kip"}).system == "imperial"


def test_a_hinge_labelled_pinned_and_nothing_else_is_a_pin():
    with pytest.warns(UserWarning, match="made the pin its label names"):
        hinge = MemberHinge(hinge_type="PINNED")
    assert (hinge.rotational_release_my, hinge.rotational_release_mz) == (0.0, 0.0)
    assert hinge.to_dict()["rotational_release_mz"] == 0.0


def test_a_hinge_label_its_values_contradict_warns():
    with pytest.warns(UserWarning, match="frees neither"):
        MemberHinge(hinge_type="Pinned", rotational_release_my=1e6, rotational_release_mz=1e6)
    with pytest.warns(UserWarning, match="frees a release of 0"):
        MemberHinge(hinge_type="Fixed", rotational_release_mz=0.0)
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        MemberHinge(hinge_type="SPRING_Z", rotational_release_mz=1e5)
        MemberHinge(hinge_type="Column base", rotational_release_my=0.0)


def _two_plates(group):
    model = FERS()
    concrete = Material(name="C30", e_mod=33e9, g_mod=13.75e9, density=2500, yield_stress=30e6)
    a, b, c, d, e, f = (Node(x, 0.0, z) for x, z in [(0, 0), (2, 0), (2, 2), (0, 2), (4, 0), (4, 2)])
    for nodes, size in (([a, b, c, d], 0.5), ([b, e, f, c], 0.3)):
        model.add_plate_surface(
            PlateSurface(
                boundary_nodes=nodes,
                material=concrete,
                thickness=0.2,
                mesh=PlateMeshSettings(target_size=size),
                mesh_group_id=group,
            )
        )
    return model


def _edge_nodes(model, surface):
    return sorted(
        {
            (round(n.Z, 9), n.id)
            for plate in model.plates
            if plate.source_surface is surface
            for n in plate.nodes
            if abs(n.X - 2.0) < 1e-9
        }
    )


def test_client_mesh_of_one_group_shares_its_edge_nodes():
    model = _two_plates(group=7)
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        model.generate_plate_meshes()
    left, right = model.plate_surfaces
    assert _edge_nodes(model, left) == _edge_nodes(model, right)
    assert len(_edge_nodes(model, left)) > 5


def test_client_mesh_with_hanging_nodes_warns():
    model = _two_plates(group=None)
    with pytest.warns(UserWarning, match="Give them the same mesh_group_id"):
        model.generate_plate_meshes()
    left, right = model.plate_surfaces
    assert _edge_nodes(model, left) != _edge_nodes(model, right)
