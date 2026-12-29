"""The EN 1992-1-1 slab check from Python: the plate's layers, punching, a slab on four supports."""

from math import pi, sqrt

import pytest

from fers_core import (
    FERS,
    AnalysisOrder,
    MaterialLibrary,
    NodalLoad,
    NodalSupport,
    Node,
    PlateElement,
    PlateMeshDivisions,
    PlateMeshSettings,
    PlatePressure,
    PlateReinforcement,
    PlateSurface,
)
from fers_core.unity_checks import all_plates, ec2_concrete_check, plate_elements, plate_surfaces

BOTTOM = {"x": (0.016, 0.15), "y": (0.016, 0.15)}
TOP = {"x": (0.012, 0.15), "y": (0.012, 0.15)}


def test_layers_from_the_cover():
    r = PlateReinforcement.from_cover(0.03, z_negative=BOTTOM, z_positive={"y": (0.012, 0.15)})
    # The y bars at the −z face lie on the x bars; alone at the +z face they lie at the cover.
    assert r.layers["z_negative_x"] == (0.016, 0.15, pytest.approx(0.038))
    assert r.layers["z_negative_y"] == (0.016, 0.15, pytest.approx(0.054))
    assert r.layers["z_positive_y"] == (0.012, 0.15, pytest.approx(0.036))
    assert "z_positive_x" not in r.layers
    assert r.area("z_negative_x") == pytest.approx(pi * 0.016**2 / 4 / 0.15)
    assert r.area("z_positive_x") == 0.0

    turned = PlateReinforcement.from_cover(0.03, z_negative=BOTTOM, outer="y")
    assert turned.layers["z_negative_y"][2] == pytest.approx(0.038)
    assert turned.layers["z_negative_x"][2] == pytest.approx(0.054)

    with pytest.raises(ValueError):
        PlateReinforcement.from_cover(0.03, z_negative=BOTTOM, outer="z")
    with pytest.raises(ValueError):
        PlateReinforcement.from_cover(0.03, z_negative={"z": (0.012, 0.15)})
    with pytest.raises(ValueError):
        PlateReinforcement(z_negative_x=(0.012, 0.0, 0.04))


def test_reinforcement_round_trips_on_a_surface_and_an_element():
    c30 = MaterialLibrary.concrete_C30_37()
    bars = PlateReinforcement.from_cover(0.03, z_negative=BOTTOM, z_positive=TOP, f_yk=450e6)
    corners = [Node(0, 0, 0), Node(2, 0, 0), Node(2, 2, 0), Node(0, 2, 0)]
    saved = PlateSurface(corners, c30, 0.25, reinforcement=bars).to_dict()["reinforcement"]
    assert saved["z_positive_y"] == {
        "diameter": 0.012,
        "spacing": 0.15,
        "axis_distance": pytest.approx(0.048),
    }
    assert saved["f_yk"] == 450e6
    assert PlateReinforcement.from_dict(saved).to_dict() == saved

    one = PlateReinforcement(z_negative_x=(0.012, 0.2, 0.04))
    element = PlateElement(corners, c30, 0.25, reinforcement=one)
    assert element.to_dict()["reinforcement"] == {
        "z_negative_x": {"diameter": 0.012, "spacing": 0.2, "axis_distance": 0.04}
    }
    assert "reinforcement" not in PlateElement(corners, c30, 0.25).to_dict()

    one_way = PlateReinforcement.from_cover(0.03, z_negative=BOTTOM, one_way_span="x").to_dict()
    assert one_way["one_way_span"] == "AlongX"
    assert PlateReinforcement.from_dict(one_way).one_way_span == "x"
    assert "one_way_span" not in saved
    with pytest.raises(ValueError):
        PlateReinforcement(one_way_span="z")


def test_builder_writes_the_punching_inputs():
    check = ec2_concrete_check(
        "ec2", "EN 1992-1-1", applies_to=plate_surfaces([3]), punching_beta=1.25, punching_support_width=0.4
    )
    spec = check["spec"]["Ec2Concrete"]
    assert (spec["punching_beta"], spec["punching_support_width"]) == (1.25, 0.4)
    assert check["applies_to"] == {"type": "PlateSurfaces", "ids": [3]}
    assert plate_elements([1, 2]) == {"type": "PlateElements", "ids": [1, 2]}
    plain = ec2_concrete_check("ec2", "EN 1992-1-1")["spec"]["Ec2Concrete"]
    assert "punching_beta" not in plain and "punching_support_width" not in plain


F_CD, F_YD = 30e6 / 1.5, 500e6 / 1.15


def _slab(reinforcement):
    """C30/37, 6 x 6 m and 250 mm thick on its four corners: 15.3 kN/m² at ULS, 137.7 kN a corner."""
    c30 = MaterialLibrary.concrete_C30_37()
    model = FERS()
    model.settings.analysis_options.order = AnalysisOrder.LINEAR
    pinned = NodalSupport(rotation_conditions={"X": "Free", "Y": "Free", "Z": "Free"})
    corners = [Node(x, y, 0.0, nodal_support=pinned) for x, y in ((0, 0), (6, 0), (6, 6), (0, 6))]
    slab = PlateSurface(
        corners,
        c30,
        0.25,
        theory="Mindlin",
        local_x_direction=(1.0, 0.0, 0.0),
        mesh=PlateMeshSettings(
            element_shape="Quad", method="Structured", divisions=PlateMeshDivisions(10, 10)
        ),
        reinforcement=reinforcement,
    )
    model.add_plate_surface(slab)
    g = model.create_load_case("G")
    q = model.create_load_case("Q", psi_2=0.3)
    PlatePressure(g, 8_000.0, surface_id=slab.id)
    PlatePressure(q, 3_000.0, surface_id=slab.id)
    model.create_load_combination("ULS", {g: 1.35, q: 1.5}, limit_state="ULS")
    model.create_load_combination("SLS", {g: 1.0, q: 1.0}, limit_state="SLS")
    model.add_unity_check(
        ec2_concrete_check(
            "ec2", "EN 1992-1-1", applies_to=plate_surfaces([slab.id]), punching_support_width=0.4
        )
    )
    model.run_analysis()
    (check,) = model.unity_check_results()
    return model, check


def _of(check, kind):
    return [e for e in check["per_entity"] if e["entity"]["type"].value == kind]


def _rows(entity):
    return {r["label"]: r for r in entity["trace"]}


def test_slab_on_four_supports():
    model, check = _slab(PlateReinforcement.from_cover(0.03, z_negative=BOTTOM, z_positive=TOP))
    plates, nodes = _of(check, "PlateElement"), _of(check, "Node")
    assert (len(plates), len(nodes)) == (100, 4)
    # The plates first, then the nodes that carry them.
    assert check["per_entity"][100:] == nodes

    # Punching at a corner. The support pushes up, so the +z layers resist:
    # d_eff = (214 + 202) / 2 mm.
    rows = _rows(nodes[0])
    assert rows["V_Ed"]["value"] == pytest.approx(15.3e3 * 36 / 4, rel=1e-6)
    d = 0.5 * ((0.25 - 0.036) + (0.25 - 0.048))
    assert rows["d_eff (6.32)"]["value"] == pytest.approx(d)
    # The support stands on the corner, so a quarter of its 0.4 m square carries
    # the slab, and the perimeter at 2·d is a quarter circle between the edges.
    u_1 = 0.2 + 0.2 + pi * d
    assert rows["u_1 (6.4.2)"]["value"] == pytest.approx(u_1)
    assert rows["β (6.4.3)"]["value"] == 1.5
    a_s = pi * 0.012**2 / 4 / 0.15
    rho = sqrt(a_s / 0.214 * a_s / 0.202)
    k = 1 + sqrt(0.2 / d)
    v_rd_c = max(0.12 * k * (100 * rho * 30) ** (1 / 3), 0.035 * k**1.5 * sqrt(30)) * 1e6
    punching = rows["Punching at the control perimeter (6.38, 6.47)"]
    assert punching["demand"] == pytest.approx(1.5 * 137.7e3 / (u_1 * d), rel=1e-6)
    assert punching["capacity"] == pytest.approx(v_rd_c, rel=1e-6)
    # (6.53): 0.4·ν·f_cd at the support's own perimeter, 3·d at most.
    at_support = rows["Punching at the loaded area (6.53)"]
    assert at_support["demand"] == pytest.approx(1.5 * 137.7e3 / (0.4 * d), rel=1e-6)
    assert at_support["capacity"] == pytest.approx(0.4 * 0.6 * (1 - 30 / 250) * F_CD, rel=1e-6)
    assert nodes[0]["utilization"] == pytest.approx(1.764, rel=1e-3)
    assert nodes[0]["status"].value == "Red"
    assert "punching shear reinforcement" in nodes[0]["message"]

    # Bending, at the element with the largest moment along x away from the supports.
    away = [e for e in plates if "carries the slab" not in (e["message"] or "")]
    assert len(away) == 96
    label = "Bending along x, −z face (6.1)"
    # On elements of 0.6 m four near the corners get no verdict: the moment is too steep for them.
    read = [e for e in away if label in _rows(e)]
    assert len(read) == 92
    assert all("give the slab elements no wider than" in e["message"] for e in away if e not in read)
    plate = max(read, key=lambda e: _rows(e)[label]["demand"])
    forces = (
        model.resultsbundle.loadcombinations["ULS"]
        .plate_results[str(plate["entity"]["plate_element_id"])]
        .resultants
    )
    bending = _rows(plate)[label]
    # Read by the element's nodes, which have more of the span's moment than its centre.
    in_span = _rows(plate)["Moment in the span along x"]["value"]
    assert 1.25 < in_span / forces.mx < 1.35
    # Wood and Armer: the twisting moment goes to both directions.
    m_ed = in_span + abs(forces.mxy)
    assert bending["demand"] == pytest.approx(m_ed, rel=1e-9)
    # 16 mm at 150 at d = 212 mm, each layer on its own.
    force = pi * 0.016**2 / 4 / 0.15 * F_YD
    m_rd = force * (0.212 - 0.5 * force / F_CD)
    assert m_rd == pytest.approx(115.1e3, rel=1e-3)
    assert bending["capacity"] == pytest.approx(m_rd, rel=1e-9)
    needed = {s["layer"].value: s["area_per_width"] for s in plate["required_reinforcement"]["layers"]}
    # Stated a millionth over what the moment asks for, so that given back it passes.
    alone = F_CD * 0.212 / F_YD * (1 - sqrt(1 - 2 * m_ed / (F_CD * 0.212**2)))
    assert needed["ZNegativeX"] == pytest.approx(alone * (1 + 1e-6), rel=1e-9)
    assert needed["ZNegativeX"] > alone


def test_bars_across_a_one_way_span_are_secondary():
    # Given as spanning along x: the bars along y take a fifth of those along x at least (9.3.1.1(2)).
    _, check = _slab(PlateReinforcement(one_way_span="x"))
    a_min = 0.26 * 2.9e6 / 500e6 * (0.25 - 0.045)
    asked = [
        {s["layer"].value: s["area_per_width"] for s in e["required_reinforcement"]["layers"]}
        for e in _of(check, "PlateElement")
    ]
    pairs = [(a["ZNegativeX"], a["ZNegativeY"]) for a in asked if {"ZNegativeX", "ZNegativeY"} <= set(a)]
    assert all(y >= 0.2 * x * (1 - 1e-9) for x, y in pairs)
    assert min(y for _, y in pairs) < a_min
    assert min(x for x, _ in pairs) >= a_min * (1 - 1e-9)


def test_a_slab_without_bars_reads_what_it_needs():
    _, check = _slab(None)
    plates = _of(check, "PlateElement")
    unchecked = [e for e in plates if e["status"].value == "NotChecked"]
    assert all("the plate has no reinforcement" in e["message"] for e in unchecked)
    # Near the supports the shear force is over v_Rd,c with the steel bending asks
    # for, and that is a verdict.
    failing = [e for e in plates if e["status"].value == "Red"]
    assert (len(unchecked), len(failing)) == (96, 4)
    assert all(_rows(e)["Governing"]["formula"] == "Shear (6.2.2)" for e in failing)
    assert all("a row fails with the steel this combination asks for" in e["message"] for e in failing)
    # Every stretched layer is sized, at the default 45 mm from its face, and never
    # under 0.26·f_ctm / f_yk·d (9.1N): the bars of both directions are principal
    # ones until the reinforcement says that the slab spans one way.
    a_min = 0.26 * 2.9e6 / 500e6 * (0.25 - 0.045)
    areas = [s["area_per_width"] for e in plates for s in e["required_reinforcement"]["layers"]]
    assert min(areas) == pytest.approx(a_min, rel=1e-6)
    assert max(areas) > 2 * a_min
    # Punching needs bars both ways over the support: the force is stated, without a verdict.
    nodes = _of(check, "Node")
    assert [n["status"].value for n in nodes] == ["NotChecked"] * 4
    assert all("has no bars either way" in n["message"] for n in nodes)
    assert all(_rows(n)["V_Ed"]["value"] == pytest.approx(15.3e3 * 36 / 4, rel=1e-6) for n in nodes)


def _floor(n, size, thickness, q, bar, cover=0.025, forces=()):
    """A square slab of n x n elements on four held edges, with forces on some of its nodes."""
    c30 = MaterialLibrary.concrete_C30_37()
    model = FERS()
    model.settings.analysis_options.order = AnalysisOrder.LINEAR
    held = NodalSupport(rotation_conditions={"X": "Free", "Y": "Free", "Z": "Free"})
    grid = [
        [
            Node(size * i / n, size * j / n, 0.0, nodal_support=held if {i, j} & {0, n} else None)
            for i in range(n + 1)
        ]
        for j in range(n + 1)
    ]
    face = {"x": bar, "y": bar}
    bars = PlateReinforcement.from_cover(cover, z_negative=face, z_positive=face)
    case = model.create_load_case("q")
    for j in range(n):
        for i in range(n):
            corners = [grid[j][i], grid[j][i + 1], grid[j + 1][i + 1], grid[j + 1][i]]
            plate = PlateElement(
                corners, c30, thickness, local_x_direction=(1.0, 0.0, 0.0), reinforcement=bars
            )
            model.add_plate(plate)
            PlatePressure(case, q, plate_element_id=plate.id)
    for i, j, force in forces:
        NodalLoad(grid[j][i], case, force, (0, 0, -1))
    model.create_load_combination("ULS", {case: 1.0}, limit_state="ULS")
    model.add_unity_check(ec2_concrete_check("ec2", "EN 1992-1-1", applies_to=all_plates()))
    model.run_analysis()
    (check,) = model.unity_check_results()
    rows = [_rows(e)["Shear (6.2.2)"] for e in check["per_entity"] if "Shear (6.2.2)" in _rows(e)]
    return check, max(row["demand"] for row in rows)


def test_an_ordinary_floor_passes_in_shear():
    # 6 x 6 m and 200 mm thick on four held edges: 0.338·q·a by thin-plate theory, 0.29 of v_Rd,c.
    n, q, bar = 10, 12_600.0, (0.010, 0.15)
    check, shear = _floor(n, 6.0, 0.2, q, bar)
    assert check["status"].value == "Green"
    assert 0.75 < shear / (0.338 * q * 6.0) < 1.0

    # A partition of 3 kN/m at 1.2 m from a side adds the shear it brings and no more.
    partition = [(i, 2, 1800.0) for i in range(1, n)]
    check, with_it = _floor(n, 6.0, 0.2, q, bar, forces=partition)
    assert check["status"].value == "Green"
    assert with_it / shear < 1.15


def test_wide_elements_leave_the_shear_of_a_thick_cover_open():
    # 3 x 3 m and 400 mm thick under 350 kN/m²: 1.12 of v_Rd,c at d from the edges. Elements of
    # 1.0 m read it 0.5 m from them, and those of 0.375 m nearer than d.
    bar = (0.020, 0.10)
    coarse, _ = _floor(3, 3.0, 0.4, 350e3, bar)
    assert coarse["status"].value == "NotChecked"
    messages = [e["message"] or "" for e in coarse["per_entity"]]
    assert any("give the slab elements no wider than" in m for m in messages)
    fine, _ = _floor(8, 3.0, 0.4, 350e3, bar)
    assert fine["status"].value == "Red"


def _two_spans(n):
    """1 m out of a wide floor over two spans of 5 m, n elements each: C30/37, 200 mm, 10 mm at 150 mm."""
    c30 = MaterialLibrary.concrete_C30_37()
    model = FERS()
    model.settings.analysis_options.order = AnalysisOrder.LINEAR
    # The floor runs on beside it, so nothing turns about the span.
    turns = {"X": "Fixed", "Y": "Free", "Z": "Free"}
    held = NodalSupport(rotation_conditions=turns)
    free = {"X": "Free", "Y": "Free", "Z": "Free"}
    loose = NodalSupport(displacement_conditions=free, rotation_conditions=turns)
    rows = [
        [Node(5.0 * i / n, y, 0.0, nodal_support=held if i % n == 0 else loose) for i in range(2 * n + 1)]
        for y in (0.0, 0.5, 1.0)
    ]
    face = {"x": (0.010, 0.15), "y": (0.010, 0.15)}
    bars = PlateReinforcement.from_cover(0.025, z_negative=face, z_positive=face)
    case = model.create_load_case("q")
    for low, high in zip(rows, rows[1:]):
        for i in range(2 * n):
            plate = PlateElement(
                [low[i], low[i + 1], high[i + 1], high[i]],
                c30,
                0.2,
                local_x_direction=(1.0, 0.0, 0.0),
                reinforcement=bars,
            )
            model.add_plate(plate)
            PlatePressure(case, 12_600.0, plate_element_id=plate.id)
    model.create_load_combination("ULS", {case: 1.0}, limit_state="ULS")
    model.add_unity_check(ec2_concrete_check("ec2", "EN 1992-1-1", applies_to=all_plates()))
    model.run_analysis()
    (check,) = model.unity_check_results()
    return check


def test_the_moment_over_a_wall_counts():
    # By hand q·l²/8 = 39.4 kNm/m over the middle support, where the bars hold 37.4: 1.05. The
    # centres of the elements beside it read 0.55 on four elements a span.
    check = _two_spans(4)
    assert check["status"].value == "Red"
    worst = max(check["per_entity"], key=lambda e: e["utilization"] or 0.0)
    assert worst["utilization"] == pytest.approx(1.05, abs=0.01)
    assert "Moment at the line support" in _rows(worst)

    # Two elements a span are too few to tell, and the message says how wide they may be.
    coarse = _two_spans(2)
    assert coarse["status"].value == "NotChecked"
    messages = [e["message"] or "" for e in coarse["per_entity"]]
    assert any("give the slab elements no wider than" in m for m in messages)


def test_a_slab_and_its_walls_drawn_as_one_mesh_group(pro):
    # Engines before 0.2.159 put elements of a few millimetres along the edges, or stopped on them.
    c30 = MaterialLibrary.concrete_C30_37()
    model = FERS()
    model.settings.analysis_options.order = AnalysisOrder.LINEAR
    square = ((0, 0), (6, 0), (6, 6), (0, 6))
    top = [Node(x, y, 0.0) for x, y in square]
    foot = [Node(x, y, -3.0, nodal_support=NodalSupport()) for x, y in square]
    face = {"x": (0.010, 0.15), "y": (0.010, 0.15)}
    bars = PlateReinforcement.from_cover(0.025, z_negative=face, z_positive=face)
    rings = [top] + [[foot[k], foot[(k + 1) % 4], top[(k + 1) % 4], top[k]] for k in range(4)]
    slab, *_ = surfaces = [
        PlateSurface(
            ring, c30, 0.2, mesh=PlateMeshSettings(target_size=0.25), mesh_group_id=1, reinforcement=bars
        )
        for ring in rings
    ]
    for surface in surfaces:
        model.add_plate_surface(surface)
    case = model.create_load_case("q")
    PlatePressure(case, 12_600.0, surface_id=slab.id)
    model.create_load_combination("ULS", {case: 1.0}, limit_state="ULS")
    model.add_unity_check(ec2_concrete_check("ec2", "EN 1992-1-1", applies_to=plate_surfaces([slab.id])))
    model.run_analysis()
    (check,) = model.unity_check_results()
    shear = [r["Shear (6.2.2)"] for r in map(_rows, check["per_entity"]) if "Shear (6.2.2)" in r]
    # By hand 0.29. Triangles of 0.25 m a side: 1,330 at the least.
    assert 0.25 < max(r["demand"] / r["capacity"] for r in shear) < 0.4
    assert len(check["per_entity"]) < 2500
