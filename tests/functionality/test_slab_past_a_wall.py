"""A slab past the end of a wall, as beside a door, in both concrete checks."""

from math import ceil

import pytest

from fers_core import (
    FERS,
    AnalysisOrder,
    MaterialLibrary,
    NodalSupport,
    Node,
    PlateElement,
    PlatePressure,
    PlateReinforcement,
)
from fers_core.unity_checks import aci318_concrete_check, all_plates, ec2_concrete_check


def _lines(size, *at):
    lines = [at[0]]
    for a, b in zip(at, at[1:]):
        n = ceil((b - a) / size)
        lines += [a + (b - a) * k / n for k in range(1, n + 1)]
    return lines


def _beside_a_door(size, along):
    """Rooms of 4.5 m and 6 m with a door of 3 m between them under a floor of 250 mm, 15 kN/m².

    Per check the moment along the wall just past its end, kN·m/m, and what the elements there read.
    """
    model = FERS()
    model.settings.analysis_options.order = AnalysisOrder.LINEAR
    held = NodalSupport(rotation_conditions={"X": "Free", "Y": "Free", "Z": "Free"})
    xs, ys = _lines(size, 0.0, 4.5, 10.5), _lines(size, 0.0, 2.0, 5.0, 7.0)
    grid = [
        [
            Node(x, y, 0.0, nodal_support=held)
            if x in (0.0, 10.5) or (x == 4.5 and not 2.0 < y < 5.0)
            else Node(x, y, 0.0)
            for x in xs
        ]
        for y in ys
    ]
    face = {"x": (0.016, 0.15), "y": along}
    bars = PlateReinforcement.from_cover(0.03, z_negative=face, z_positive=face)
    c30 = MaterialLibrary.concrete_C30_37()
    case = model.create_load_case("q")
    past = []
    for low, high in zip(grid, grid[1:]):
        for i in range(len(xs) - 1):
            corners = [low[i], low[i + 1], high[i + 1], high[i]]
            plate = PlateElement(corners, c30, 0.25, local_x_direction=(1.0, 0.0, 0.0), reinforcement=bars)
            model.add_plate(plate)
            PlatePressure(case, 15_000.0, plate_element_id=plate.id)
            if low[i].Y == 2.0 and 4.5 in (low[i].X, low[i + 1].X):
                past.append(plate.id)
    model.create_load_combination("ULS", {case: 1.0}, limit_state="ULS")
    model.add_unity_check(ec2_concrete_check("ec2", "EN 1992-1-1", applies_to=all_plates()))
    model.add_unity_check(aci318_concrete_check("aci", "ACI 318-19", applies_to=all_plates()))
    model.run_analysis()
    read = {}
    for check in model.unity_check_results():
        there = [e for e in check["per_entity"] if e["entity"].get("plate_element_id") in past]
        rows = [r for e in there for r in e["trace"] if r["label"].startswith("Bending along y, +z face")]
        read[check["check_id"]] = (max(r["demand"] for r in rows) / 1e3, there)
    return read


def test_the_moment_past_a_walls_end_hardly_changes_with_the_mesh(pro):
    # Before engine 0.2.177 elements of 1 m read 15 kN·m/m, and 8 in the ACI 318 check.
    strong = (0.016, 0.15)
    fine = _beside_a_door(0.25, strong)["ec2"][0]
    assert fine == pytest.approx(41.0, rel=0.02)
    for moment, _ in _beside_a_door(0.5, strong).values():
        assert moment == pytest.approx(fine, rel=0.05)
    # Elements of 1 m read 17 % less, and say that it can be 28 %.
    for moment, there in _beside_a_door(1.0, strong).values():
        assert moment == pytest.approx(0.83 * fine, rel=0.02)
        assert all("can read up to 28 % low" in e["message"] for e in there)


@pytest.mark.parametrize("spacing, status", [(0.15, "Red"), (0.12, "NotChecked")])
def test_long_elements_past_a_walls_end_do_not_pass(spacing, status):
    # Of 41 kN·m/m they read 34. Bars of 8 mm hold 29 at 150 mm and 36 at 120 mm.
    _, there = _beside_a_door(1.0, (0.008, spacing))["ec2"]
    assert [e["status"].value for e in there] == [status] * 2
    assert all("at the end of the wall" in e["message"] for e in there)
