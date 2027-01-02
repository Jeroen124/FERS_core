"""Solid bodies: what an outline becomes, and the answers against those by hand."""

import json
import math
from pathlib import Path

import fers_calculations
import numpy as np
import pytest

from fers_core import (
    FERS,
    AnalysisOrder,
    LoadCombination,
    Material,
    ResultBlock,
    SolidBody,
    SolidLoad,
    SolidSupport,
    TemperatureLoad,
)
from fers_core.unity_checks import all_solids, constant, generic_check, solid_stress, var

E, NU, ALPHA = 210e9, 0.3, 1.2e-5


def _steel():
    return Material(
        name="S355",
        e_mod=E,
        g_mod=E / 2 / (1 + NU),
        density=7850,
        yield_stress=355e6,
        thermal_expansion=ALPHA,
    )


def _open_sides(body):
    """How many sides of triangles do not meet one other triangle that runs along them the other way."""
    along = {}
    for triangle in body.triangles.tolist():
        for k in range(3):
            side = (triangle[k], triangle[(k + 1) % 3])
            along[side] = along.get(side, 0) + 1
    return sum(1 for (a, b), n in along.items() if n != 1 or along.get((b, a)) != 1)


def _quarter(n=18):
    """The area of a quarter of a circle of radius 1, drawn in n flat pieces."""
    return n / 2 * math.sin(math.pi / 2 / n)


OUTLINES = {
    "angle bracket": (
        [(0, 0), (80, 0), (80, 10), (10, 10, 6), (10, 90), (0, 90)],
        [],
        1600 + 36 * (1 - _quarter()),
    ),
    "clockwise": ([(0, 0), (0, 50), (100, 50), (100, 0)], [(50, 25, 20)], 5000 - 400 * _quarter()),
    "closed by its first corner": ([(0, 0), (30, 0), (0, 40), (0, 0)], [], 600),
    "lug": (
        [(0, -30), (120, -30, 30), (120, 30, 30), (0, 30)],
        [(90, 0, 25)],
        7200 - 1800 + 1800 * _quarter() - 625 * _quarter(),
    ),
    "round": ((0, 0, 200), [(0, 0, 100)], 30000 * _quarter()),
    "quarter ring": (
        [(50, 0), (100, 0), (100, 100, 100), (0, 100), (0, 50), (50, 50, 50)],
        [],
        7500 * _quarter(),
    ),
    "slot": (
        [(0, 0), (100, 0), (100, 60), (0, 60)],
        [[(20, 20, 10), (80, 20, 10), (80, 40, 10), (20, 40, 10)]],
        6000 - 1200 + 400 - 400 * _quarter(),
    ),
}


@pytest.mark.parametrize("name", OUTLINES)
def test_an_outline_becomes_a_closed_body(name):
    outline, holes, area = OUTLINES[name]
    body = SolidBody.from_outline(outline, 12.0, _steel(), holes=holes)
    assert _open_sides(body) == 0
    assert body.volume == pytest.approx(12.0 * area, rel=1e-12)
    below, top = body.faces[:2]
    assert (below.normal, top.normal) == ((0, 0, -1), (0, 0, 1))
    assert below.area == top.area == pytest.approx(area, rel=1e-12)


def test_the_faces_go_around_the_outline_and_then_around_the_holes():
    bracket = SolidBody.from_outline(
        [(0, 0), (80, 0), (80, 10), (10, 10, 6), (10, 90), (0, 90)], 40.0, _steel(), holes=[(60, 5, 4)]
    )
    faces = {face.number: face for face in bracket.faces}
    assert [face.kind for face in faces.values()] == ["flat"] * 5 + ["round"] + ["flat"] * 3 + ["round"]
    normals = [faces[n].normal for n in (3, 4, 5, 7, 8, 9)]
    assert normals == [(0, -1, 0), (1, 0, 0), (0, 1, 0), (1, 0, 0), (0, 1, 0), (-1, 0, 0)]
    bend, hole = faces[6], faces[10]
    assert (bend.hole, hole.hole) == (False, True)
    assert (bend.radius, hole.radius) == (pytest.approx(6), pytest.approx(2))
    assert bend.centre == pytest.approx((16, 16, 20))
    assert hole.centre == pytest.approx((60, 5, 20))
    assert abs(hole.axis[2]) == pytest.approx(1)
    assert bracket.face_at((62, 5, 20)) == 10
    assert bracket.face_at((0, 50, 20)) == 9


def test_an_outline_lies_in_any_plane():
    lug = SolidBody.from_outline(
        [(0, 0), (3, 0), (3, 2), (0, 2)], 0.5, _steel(), origin=(1, 2, 3), x_axis=(0, 2, 0), y_axis=(0, 1, 5)
    )
    assert lug.points.min(axis=0) == pytest.approx((1, 2, 3))
    assert lug.points.max(axis=0) == pytest.approx((1.5, 5, 5))
    assert lug.volume == pytest.approx(3)


@pytest.mark.parametrize(
    "outline,holes,says",
    [
        ([(0, 0), (1, 0)], [], "at least three corners"),
        ([(0, 0), (10, 0), (10, 10, 8), (0, 10, 8)], [], "the radii at .* take 16 of the side"),
        ([(0, 0), (10, 0), (10, 10), (0, 10)], [(20, 5, 2)], "outside the outline"),
        ([(0, 0), (10, 0), (10, 10), (0, 10)], [(5, 5, 4), (5, 5, 2)], "in another one"),
        ([(0, 0), (10, 0), (10, 10), (0, 10)], [(5, 5, 4), (7, 5, 2)], "itself or a hole near"),
        ([(0, 0), (10, 0), (10, 10), (0, 10)], [(9, 5, 2)], "itself or a hole near"),
        ([(0, 0), (10, 10), (10, 0), (0, 10)], [], "touches itself"),
        ([(0, 10), (6, -8), (-9.5, 3), (9.5, 3), (-6, -8)], [], "touches itself"),
        ([(0, 0), (10, 0), (5, 0), (5, 5)], [], "turns back on itself at"),
        ([(0, 0), (10, 0), (10, 10), (0, 10)], [(5, 5, 0)], "x, y, diameter"),
        ([(0, 0), (10, 0), (10, 10), (0, 10)], (5, 5, 2), "holes is a list of holes"),
    ],
)
def test_an_outline_that_is_no_part_is_refused(outline, holes, says):
    with pytest.raises(ValueError, match=says):
        SolidBody.from_outline(outline, 1.0, _steel(), holes=holes)


# FERS Cloud draws its outlines against the same file, so that a face has one number in both.
IN_THE_CLOUD = json.loads(
    (Path(__file__).resolve().parents[1] / "fixtures" / "solid_outlines.json").read_text(encoding="utf-8")
)


def _drawn(given):
    options = {key: given[key] for key in ("holes", "origin", "x_axis", "y_axis") if key in given}
    return SolidBody.from_outline(given["outline"], given["thickness"], _steel(), **options)


@pytest.mark.parametrize("given", IN_THE_CLOUD["right"], ids=lambda given: given["name"])
def test_an_outline_has_the_faces_that_the_cloud_shows(given):
    body = _drawn(given)
    assert (len(body.points), len(body.triangles)) == (given["points"], given["triangles"])
    assert body.volume == pytest.approx(given["volume"])
    for face, same in zip(body.faces, given["faces"], strict=True):
        assert (face.number, face.kind, face.hole) == (same["face"], same["kind"], same.get("hole", False))
        assert (face.area, *face.centre) == pytest.approx((same["area"], *same["centre"]), abs=1e-7)
        assert (face.normal or ()) == pytest.approx(same.get("normal", ()), abs=1e-7)
        assert (face.axis or ()) == pytest.approx(same.get("axis", ()), abs=1e-7)
        assert face.radius == pytest.approx(same.get("radius"))


@pytest.mark.parametrize("given", IN_THE_CLOUD["wrong"], ids=lambda given: given["name"])
def test_an_outline_is_refused_in_the_words_of_the_cloud(given):
    with pytest.raises(ValueError) as why:
        _drawn(given)
    assert str(why.value) == given["error"]


def test_a_hole_lies_in_the_outline_wherever_it_is():
    for x in range(-15, 30, 5):
        for y in range(-15, 30, 5):
            if 0 < x < 10 and 0 < y < 10:
                continue
            with pytest.raises(ValueError, match="outside the outline|itself or a hole near"):
                SolidBody.from_outline([(0, 0), (10, 0), (10, 10), (0, 10)], 1.0, _steel(), holes=[(x, y, 2)])


def test_a_body_given_inside_out_is_turned():
    right = SolidBody.from_outline([(0, 0), (3, 0), (3, 2), (0, 2)], 0.5, _steel(), holes=[(1, 1, 0.5)])
    turned = SolidBody(right.points, right.triangles[:, ::-1], right.triangle_faces, _steel())
    assert turned.volume == pytest.approx(right.volume) and turned.volume > 0
    assert turned.faces == right.faces


def test_one_face_number_is_as_good_as_a_list():
    model, bar = _bar()
    case = model.create_load_case("Pull")
    assert SolidSupport.fixed(END).faces == SolidSupport.springs([END], 1e9).faces == [END]
    assert SolidLoad.pressure(case, bar, END, 1.0).faces == [END]
    assert solid_stress(faces=END) == solid_stress(faces=[END])
    bar.refine(np.int64(END), 0.002)
    assert bar.to_dict()["mesh"]["face_sizes"] == [{"faces": [END], "size": 0.002}]


def test_what_is_wrong_is_named():
    _, bar = _bar()
    with pytest.raises(TypeError, match="material is a Material"):
        SolidBody(bar.points, bar.triangles, bar.triangle_faces, "S355")
    with pytest.raises(ValueError, match="Solid body 1 has no material 7 in the model"):
        SolidBody.from_dict({**bar.to_dict(), "material": 7}, materials_by_id={1: _steel()})
    with pytest.raises(ValueError, match="Unknown measure 'vonMises'. Known: VonMises"):
        solid_stress("vonMises")


LENGTH, WIDTH, THICK = 0.1, 0.02, 0.01
BELOW, TOP, SIDE, END, _, FOOT = 1, 2, 3, 4, 5, 6


def _bar(**options):
    """A bar along X, free to become thinner."""
    model = FERS()
    corners = [(0, 0), (LENGTH, 0), (LENGTH, WIDTH), (0, WIDTH)]
    bar = SolidBody.from_outline(corners, THICK, _steel(), name="bar", **options)
    for face in (FOOT, SIDE, BELOW):
        bar.add_support(SolidSupport.symmetry([face]))
    model.add_solid_body(bar)
    return model, bar


def _solved(model, case=0):
    model.run_analysis()
    return list(model.resultsbundle.loadcases.values())[case].solid_results["1"]


def test_a_pulled_bar_has_force_over_area_and_grows_by_hand():
    model, bar = _bar()
    assert model.settings.analysis_options.order is AnalysisOrder.LINEAR
    SolidLoad.force(model.create_load_case("Pull"), bar, [END], 20e3, (1, 0, 0))
    pulled = _solved(model)
    stress = 20e3 / (WIDTH * THICK)
    assert pulled.stresses[:, 0] == pytest.approx(stress, rel=1e-5)
    assert np.abs(pulled.stresses[:, 1:]).max() < 1e-5 * stress
    assert pulled.von_mises == pytest.approx(stress, rel=1e-5)
    assert pulled.peaks.von_mises.value == pytest.approx(stress, rel=1e-5)
    assert pulled.peaks_elsewhere is None
    assert pulled.face_peaks[END].peaks.principal_max.value == pytest.approx(stress, rel=1e-5)
    assert pulled.reactions[1].nodal_forces.fx == pytest.approx(-20e3, rel=1e-9)

    mesh = model.resultsbundle.solid_meshes["1"]
    assert mesh.volume == pytest.approx(bar.volume, rel=1e-9)
    assert len(mesh.points) == len(pulled.displacements) == len(pulled.stresses)
    corner = mesh.nearest((LENGTH, WIDTH, THICK))
    by_hand = [stress / E * x for x in (LENGTH, -NU * WIDTH, -NU * THICK)]
    assert pulled.displacements[corner] == pytest.approx(by_hand, rel=1e-5)


def test_every_kind_of_load_comes_back_in_the_supports():
    outline = [(0, 0), (LENGTH, 0), (LENGTH, 0.03), (0, 0.03)]
    model = FERS()
    lug = SolidBody.from_outline(outline, THICK, _steel(), holes=[(0.08, 0.015, 0.012)], mesh_size=0.013)
    lug.add_support(SolidSupport.fixed([6]))
    model.add_solid_body(lug)
    SolidLoad.pressure(model.create_load_case("Pressure"), lug, [2], 1e6)
    SolidLoad.force(model.create_load_case("Force"), lug, [4], 500, (0, 0, 1), at=(LENGTH, 0.03, 0))
    SolidLoad.moment(model.create_load_case("Moment"), lug, [4], 20, (1, 0, 0))
    SolidLoad.pin(model.create_load_case("Pin"), lug, [7], 3e3, (0, 2, 0))
    model.run_analysis()

    def reaction(case):
        (at,) = model.resultsbundle.loadcases[case].solid_results["1"].reactions.values()
        assert (at.location.X, at.location.Y, at.location.Z) == pytest.approx((0, 0.015, THICK / 2), abs=1e-9)
        force = at.nodal_forces
        return [force.fx, force.fy, force.fz, force.mx, force.my, force.mz]

    hole = 36 / math.pi * math.sin(math.pi / 36) * math.pi * 0.006**2
    area = LENGTH * 0.03 - hole
    middle = (LENGTH**2 / 2 * 0.03 - hole * 0.08) / area
    assert reaction("Pressure") == pytest.approx(
        [0, 0, 1e6 * area, 0, -1e6 * area * middle, 0], rel=2e-3, abs=0.5
    )
    assert reaction("Force") == pytest.approx([0, 0, -500, -7.5, 50, 0], rel=1e-6, abs=1e-3)
    assert reaction("Moment") == pytest.approx([0, 0, 0, -20, 0, 0], rel=1e-6, abs=1e-3)
    assert reaction("Pin") == pytest.approx([0, -3e3, 0, 0, 0, -240], rel=1e-3, abs=0.2)


def test_heat_grows_a_free_body_and_presses_a_held_one():
    model, bar = _bar()
    TemperatureLoad(model.create_load_case("Warm"), delta_t=50.0, whole_model=True)
    free = _solved(model)
    corner = model.resultsbundle.solid_meshes["1"].nearest((LENGTH, WIDTH, THICK))
    assert np.abs(free.stresses).max() < 1e-6 * E * ALPHA * 50
    assert free.displacements[corner] == pytest.approx(
        [ALPHA * 50 * s for s in (LENGTH, WIDTH, THICK)], rel=1e-6
    )

    bar.add_support(SolidSupport.sliding([END]))
    held = _solved(model)
    assert held.stresses[:, 0] == pytest.approx(-E * ALPHA * 50, rel=1e-5)


def test_a_temperature_by_formula():
    model, bar = _bar()
    # Soft enough to let the foot bulge, which a straight course of temperature makes it do.
    bar.supports[0] = SolidSupport.springs([FOOT], normal=1e6)
    TemperatureLoad(
        model.create_load_case("Warm at the end"), solid_body=bar, delta_t=10, delta_t_formula="500 * X"
    )
    warm = _solved(model)
    assert np.abs(warm.stresses).max() < 1e-4 * E * ALPHA * 60
    mesh = model.resultsbundle.solid_meshes["1"]
    start, end = (warm.displacements[mesh.nearest((x, 0, 0))][0] for x in (0, LENGTH))
    assert end - start == pytest.approx(ALPHA * (10 * LENGTH + 500 * LENGTH**2 / 2), rel=1e-5)


def test_a_check_on_the_greatest_stress():
    model, bar = _bar()
    pull = model.create_load_case("Pull")
    SolidLoad.pressure(pull, bar, [END], -100e6)
    model.add_load_combination(LoadCombination(name="ULS", load_cases_factors={pull: 1.5}))
    model.add_unity_check(
        generic_check(
            "stress",
            "Von Mises",
            variables=[var("s", solid_stress()), var("limit", constant(355e6))],
            demand="s",
            capacity="limit",
            applies_to=all_solids(),
        )
    )
    model.run_analysis()
    (check,) = model.resultsbundle.to_dict()["unity_check_results"]
    assert check["status"] == "Green"
    assert check["max_utilization"] == pytest.approx(150 / 355, rel=1e-4)


def test_results_come_back_from_a_file(tmp_path):
    model, bar = _bar(mesh_size=0.008)
    SolidLoad.pressure(model.create_load_case("Pull"), bar, [END], -100e6)
    before = _solved(model)
    path = tmp_path / "bar.json"
    model.save_to_json(str(path))
    again = FERS.from_json(str(path))
    after = again.resultsbundle.loadcases["Pull"].solid_results["1"]
    assert np.array_equal(before.stresses, after.stresses)
    assert after.to_dict() == before.to_dict()
    assert after.reactions[2].nodal_forces.fx == before.reactions[2].nodal_forces.fx
    mesh, mesh_again = (m.resultsbundle.solid_meshes["1"] for m in (model, again))
    assert mesh_again.to_dict() == mesh.to_dict()
    # The engine reads a file with results, and writes the same ones again.
    solved = json.loads(fers_calculations.calculate_from_json(path.read_text()))["results"]
    assert solved["solid_meshes"] == [mesh.to_dict()]
    assert solved["loadcases"]["Pull"]["solid_results"]["1"] == before.to_dict()
    assert again.solid_bodies[0].to_dict() == bar.to_dict()
    assert json.loads(path.read_text())["model"]["solid_bodies"][0]["mesh"] == {"size": 0.008}
    # What comes after a loaded model gets ids of its own.
    assert SolidBody.from_outline([(0, 0), (1, 0), (0, 1)], 1, _steel()).id > bar.id
    assert SolidSupport.fixed([1]).id > max(support.id for support in bar.supports)


def test_a_filter_leaves_the_fields_out_and_keeps_the_peaks():
    model, bar = _bar()
    model.settings.analysis_options.result_filter = [ResultBlock.REACTIONS]
    SolidLoad.pressure(model.create_load_case("Pull"), bar, [END], -100e6)
    filtered = _solved(model)
    assert filtered.displacements.shape == (0, 3) and filtered.stresses.shape == (0, 6)
    assert filtered.peaks.von_mises.value == pytest.approx(100e6, rel=1e-5)


def test_a_fixed_face_says_that_its_edge_has_no_answer():
    model, bar = _bar()
    bar.supports = [SolidSupport.fixed([FOOT])]
    SolidLoad.pressure(model.create_load_case("Pull"), bar, [END], -100e6)
    fixed = _solved(model)
    (warning,) = model.resultsbundle.loadcases["Pull"].errors_and_warnings["warnings"]
    assert warning["code"] == "solid_peak_singular"
    assert fixed.peaks.von_mises.singular and not fixed.peaks_elsewhere.von_mises.singular
    assert fixed.peaks_elsewhere.von_mises.value < fixed.peaks.von_mises.value
