"""Inputs the engine read as labels until 0.2.140: each now does what its name says, warns or is refused,
in the SDK as in the engine."""

import warnings

import pytest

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
