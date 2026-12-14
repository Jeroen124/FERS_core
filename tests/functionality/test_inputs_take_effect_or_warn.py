"""Inputs the engine read as labels until 0.2.140: each now does what its name says, warns or is refused,
in the SDK as in the engine."""

import warnings

import pytest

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
