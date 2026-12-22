"""The ACI 318-19 slab check from Python: a slab in US units on four point supports."""

from math import pi, sqrt

import pytest

from fers_core import (
    FERS,
    AnalysisOrder,
    MaterialLibrary,
    NodalSupport,
    Node,
    PlateMeshDivisions,
    PlateMeshSettings,
    PlatePressure,
    PlateReinforcement,
    PlateSurface,
    us_bar,
)
from fers_core.settings.units_settings import UnitSettings
from fers_core.unity_checks import aci318_concrete_check, plate_surfaces

SPAN, H = 192.0, 8.0
FIVE = us_bar("#5")
BARS = {"x": (FIVE, 10.0), "y": (FIVE, 10.0)}


def _slab(reinforcement, psf=100.0, **check):
    """f'c = 4 ksi, 16 x 16 ft and 8 in thick on its four corners, in kip, in and ksi."""
    model = FERS()
    model.settings.unit_settings = UnitSettings(
        system="imperial", length_unit="in", force_unit="kip", pressure_unit="ksi", density_unit="lb/ft3"
    )
    model.settings.analysis_options.order = AnalysisOrder.LINEAR
    concrete = MaterialLibrary.concrete_4000psi().in_units("ksi", "lb/ft3")
    pinned = NodalSupport(rotation_conditions={"X": "Free", "Y": "Free", "Z": "Free"})
    corners = [Node(x, y, 0.0, nodal_support=pinned) for x, y in ((0, 0), (SPAN, 0), (SPAN, SPAN), (0, SPAN))]
    slab = PlateSurface(
        corners,
        concrete,
        H,
        theory="Mindlin",
        local_x_direction=(1.0, 0.0, 0.0),
        mesh=PlateMeshSettings(
            element_shape="Quad", method="Structured", divisions=PlateMeshDivisions(12, 12)
        ),
        reinforcement=reinforcement,
    )
    model.add_plate_surface(slab)
    d = model.create_load_case("D", action="Dead")
    PlatePressure(d, psf / 144_000.0, surface_id=slab.id)
    model.create_load_combination("U", {d: 1.4}, limit_state="ULS")
    model.add_unity_check(
        aci318_concrete_check("aci", "ACI 318-19", applies_to=plate_surfaces([slab.id]), **check)
    )
    model.run_analysis()
    (result,) = model.unity_check_results()
    return model, result


def _of(check, kind):
    return [e for e in check["per_entity"] if e["entity"]["type"].value == kind]


def _rows(entity):
    return {r["label"]: r for r in entity["trace"]}


def test_slab_on_four_supports():
    bars = PlateReinforcement.from_cover(0.75, z_negative=BARS, z_positive=BARS)
    model, check = _slab(bars, punching_support_width=16.0)
    plates, nodes = _of(check, "PlateElement"), _of(check, "Node")
    assert (len(plates), len(nodes)) == (144, 4)

    # Two-way shear at a corner: the support's 16 in square stands on the slab's corner, so a
    # quarter of it carries the slab and the critical section is two sides of 8 + d/2. The load
    # inside the section does not cross it.
    rows = _rows(nodes[0])
    d = 0.5 * ((H - 0.75 - 0.5 * FIVE) + (H - 0.75 - 1.5 * FIVE))
    assert rows["d (22.6.2.1)"]["value"] == pytest.approx(d)
    side = 8.0 + d / 2.0
    v_u = 1.4 * 0.1 * (16.0 * 16.0 / 4.0 - (side / 12.0) ** 2)
    assert rows["V_u"]["value"] == pytest.approx(v_u, rel=1e-6)
    b_o = 2.0 * side
    assert rows["b_o (22.6.4.1)"]["value"] == pytest.approx(b_o)
    shear = rows["Two-way shear (22.6.5, 8.4.4.2)"]
    assert shear["capacity"] == pytest.approx(0.75 * 4.0 * sqrt(4000.0) / 1000.0, rel=1e-6)
    assert shear["demand"] >= v_u / (b_o * d)

    # Flexure along x between two supports: the moment at the side that the element shares with the
    # next one, which is the mean of their centres plus w·a² with 2a the element's length, and the
    # twisting moment added (Wood and Armer).
    label = "Bending along x, −z face (22.3)"
    away = [e for e in plates if "carries the slab" not in (e["message"] or "")]
    plate = max(away, key=lambda e: _rows(e)[label]["demand"] if label in _rows(e) else 0.0)
    results = model.resultsbundle.loadcombinations["U"].plate_results
    number, a = plate["entity"]["plate_element_id"], SPAN / 12.0 / 2.0
    here = results[str(number)].resultants
    beside = max(results[str(k)].resultants.mx for k in (number - 1, number + 1))
    m_u = 0.5 * (here.mx + beside) + 1.4 * 100.0 / 144_000.0 * a**2 + abs(here.mxy)
    flexure = _rows(plate)[label]
    assert flexure["demand"] == pytest.approx(m_u, rel=1e-9)
    a_s, d_x = pi * FIVE**2 / 4.0 / 10.0, H - 0.75 - 0.5 * FIVE
    a = a_s * 60.0 / (0.85 * 4.0)
    assert flexure["capacity"] == pytest.approx(0.9 * a_s * 60.0 * (d_x - a / 2.0), rel=1e-6)


def test_a_slab_without_bars_reads_what_it_needs():
    _, check = _slab(None)
    layers = [s for e in _of(check, "PlateElement") for s in e["required_reinforcement"]["layers"]]
    # 0.0018·A_g at least (8.6.1.1).
    assert min(s["area_per_width"] for s in layers) == pytest.approx(0.0018 * H, rel=1e-5)
    # A point support without a width: its force is stated, without a verdict.
    nodes = _of(check, "Node")
    assert [n["status"].value for n in nodes] == ["NotChecked"] * 4
    assert all("punching_support_width" in n["message"] for n in nodes)
