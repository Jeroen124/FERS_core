"""Which sections of a saved model are named for buckling curves of FERS before 0.2.119."""

import warnings

import pytest

from fers_core import FERS, Material, MaterialLibrary, Section
from fers_core.members.older_curves import older_curves
from fers_core.unity_checks import aisc360_steel_check, ec3_steel_check


def _model(section, grade, units="m", checks=(), **material):
    steel = {"id": 1, "name": "steel", "e_mod": 210e3, "g_mod": 81e3, "density": 7850, "yield_stress": grade}
    factor = 1.0e6 if units == "m" else 1.0
    for key in ("e_mod", "g_mod", "yield_stress"):
        steel[key] *= factor
    return {
        "settings": {"unit_settings": {"lengthUnit": units, "pressureUnit": "Pa" if units == "m" else "MPa"}},
        "model": {"materials": [{**steel, **material}], "sections": [{"id": 1, "material": 1, **section}]},
        "analysis": {"unity_checks": list(checks)},
    }


def _ec3(*curves):
    return {f"buckling_curve_{axis}": curve for axis, curve in zip(("y", "z", "lt"), curves)}


OWN = [
    # What FERS 0.2.118 gave a section of these sizes, and whether it is outdated.
    ("RectHollow", 0.4, 0.2, 355.0, "AAA", True),
    ("RectHollow", 0.3, 0.2, 235.0, "CCC", True),
    ("RectHollow", 0.2, 0.2, 235.0, "AAA", False),
    ("RectHollow", 0.2, 0.2, 420.0, ("A0", "A0", "A0"), True),
    ("RectHollow", 0.3, 0.2, 460.0, ("A0", "A0", "A0"), True),
    ("RoundHollow", 0.2, 0.2, 355.0, "AAA", False),
    ("IShape", 0.19, 0.2, 420.0, "AAA", True),
    ("IShape", 0.19, 0.2, 460.0, "AAA", False),
    ("IShape", 0.19, 0.2, 355.0, "CBA", False),
    (None, 0.1, 0.075, 235.0, "BBB", True),  # an angle
    # A curve somebody chose, and today's.
    ("RectHollow", 0.4, 0.2, 355.0, "AAB", False),
    ("RectHollow", 0.4, 0.2, 355.0, "AAD", False),
]


@pytest.mark.parametrize("kind, h, b, grade, curves, outdated", OWN)
@pytest.mark.parametrize("units", ["m", "mm"])
def test_an_own_section_is_known_by_its_shape(kind, h, b, grade, curves, outdated, units):
    k = 1.0 if units == "m" else 1000.0
    section = {"name": "own", "h": h * k, "b": b * k, "ec3": _ec3(*curves)}
    if kind:
        section["profile"] = {"kind": kind, "t_f": 0.01 * k}
    else:
        section.update(i_yz=-6.6e-7 * k**4, y_s=-0.026 * k, z_s=-0.015 * k)
    note = older_curves(_model(section, grade, units))
    assert (note is not None) is outdated
    assert note is None or "before 0.2.119: own." in note


@pytest.mark.parametrize(
    "name, grade, curves",
    [
        ("HEA200", 420.0, "AAA"),
        ("IPE300", 420.0, ("A0", "A0", "B")),
        # Cold-formed since 0.2.77.
        ("SHS 100x100x6", 355.0, "AAA"),
        ("RHS 100x50x3", 355.0, "AAA"),
        ("L 100x75x10", 235.0, "BBB"),
        ("HSS8X4X1/2", 345.0, "CCC"),
        # What the connector gave a cold-formed tube for two days.
        ("RHS 100x50x3", 355.0, "CCA"),
    ],
)
def test_a_library_section_is_known_by_its_name(name, grade, curves):
    # Before 0.2.89 a file had no `profile`.
    assert name in older_curves(_model({"name": name, "ec3": _ec3(*curves)}, grade))


def test_a_section_the_eurocode_check_does_not_read_is_not_named():
    tube = {"name": "HSS8X4X1/2", "ec3": _ec3(*"CCC")}
    assert older_curves(_model(tube, 345.0, checks=[ec3_steel_check("a", "EC3")]))
    assert older_curves(_model(tube, 345.0, checks=[aisc360_steel_check("a", "AISC")])) is None
    assert older_curves(_model(tube, 345.0, family="Aluminium")) is None


def test_a_zed_with_curves_of_its_own_is_not_an_angle():
    zed = {"name": "Z200", "h": 0.2, "b": 0.075, "i_yz": 1.5e-6, "y_s": -5.7e-11, "z_s": 0.0}
    assert older_curves(_model({**zed, "ec3": _ec3(*"BBB")}, 355.0)) is None


def test_a_model_of_this_version_has_none():
    for grade in ("S355", "S420", "S460"):
        steel = MaterialLibrary.get(grade)
        names = ("RHS 400x200x10", "RHS 100x50x3", "L 100x75x10", "HEA200", "W14X730", "UPE200")
        made = [Section.from_name(name, steel) for name in names]
        made += [
            Section.create_rhs("box", steel, 0.3, 0.2, 0.01, fabrication=make)
            for make in ("hot_finished", "welded", "cold_formed")
        ]
        for section in made:
            assert older_curves(_model(section.to_dict() | {"material": 1}, steel.yield_stress / 1e6)) is None


def test_ten_names_are_enough():
    document = _model({}, 235.0)
    document["model"]["sections"] = [
        {"id": i, "name": f"L 100x75x10 no {i}", "material": 1, "h": 0.1, "i_yz": 1e-7, "y_s": 0.02}
        | {"ec3": _ec3(*"BBB")}
        for i in range(12)
    ]
    assert "no 9 and 2 more. " in older_curves(document)


def test_a_file_that_loads_goes_on_loading():
    steel = Material("S420", 210e9, 81e9, 7850, 420e6, id=1)
    document = _model(Section.from_name("HEA200", steel).to_dict() | {"material": 1}, 420.0)
    document["model"]["materials"][0]["yield_stress"] = "420e6"
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        FERS.from_dict(document)
    for broken in ({}, [], {"model": {"sections": [None]}}, {"model": {"sections": 3, "materials": {}}}):
        assert older_curves(broken) is None
