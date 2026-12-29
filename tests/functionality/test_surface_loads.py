import pytest

from fers_core import FERS, LoadCase, Member, MemberSet, Node, NodalSupport, SurfaceLoad, SurfaceLoadVertex

from tests.common_functions import build_ipe180, build_steel_s235


def build_surface_model() -> FERS:
    steel = build_steel_s235()
    section = build_ipe180(steel)

    model = FERS()
    node_1 = Node(0.0, 0.0, 0.0)
    node_2 = Node(4.0, 0.0, 0.0)
    node_3 = Node(0.0, 0.0, 1.0)
    node_4 = Node(4.0, 0.0, 1.0)

    node_1.nodal_support = NodalSupport()

    member_1 = Member(start_node=node_1, end_node=node_2, section=section)
    member_2 = Member(start_node=node_3, end_node=node_4, section=section)
    model.add_member_set(MemberSet(members=[member_1, member_2]))

    load_case = LoadCase(name="Surface")
    SurfaceLoad(
        load_case=load_case,
        polygon=[
            SurfaceLoadVertex(0.0, 0.0, 0.0),
            SurfaceLoadVertex(4.0, 0.0, 0.0),
            SurfaceLoadVertex(4.0, 0.0, 1.0),
            SurfaceLoadVertex(0.0, 0.0, 1.0),
        ],
        magnitude=5.0,
        direction=(0.0, -1.0, 0.0),
        distribution_direction=(1.0, 0.0, 0.0),
    )
    model.add_load_case(load_case)
    return model


def test_surface_load_to_dict_is_embedded_in_load_case():
    model = build_surface_model()

    data = model.to_dict(include_results=False)
    load_case = data["analysis"]["load_cases"][0]

    assert "surface_loads" in load_case
    assert len(load_case["surface_loads"]) == 1
    assert load_case["surface_loads"][0]["polygon"][2] == {"X": 4.0, "Y": 0.0, "Z": 1.0}
    assert tuple(load_case["surface_loads"][0]["distribution_direction"]) == (1.0, 0.0, 0.0)


def test_surface_load_round_trips_through_fers_dict():
    model = build_surface_model()

    rebuilt = FERS.from_dict(model.to_dict(include_results=False))

    assert len(rebuilt.load_cases) == 1
    assert len(rebuilt.load_cases[0].surface_loads) == 1

    surface_load = rebuilt.load_cases[0].surface_loads[0]
    assert surface_load.id == 1
    assert surface_load.magnitude == 5.0
    assert surface_load.direction == (0.0, -1.0, 0.0)
    assert surface_load.distribution_direction == (1.0, 0.0, 0.0)
    assert [(vertex.x, vertex.y, vertex.z) for vertex in surface_load.polygon] == [
        (0.0, 0.0, 0.0),
        (4.0, 0.0, 0.0),
        (4.0, 0.0, 1.0),
        (0.0, 0.0, 1.0),
    ]


def test_continuous_is_written_only_when_set_and_read_back():
    model = build_surface_model()
    load = model.load_cases[0].surface_loads[0]
    assert "continuous" not in load.to_dict()

    load.continuous = True
    assert load.to_dict()["continuous"] is True
    rebuilt = FERS.from_dict(model.to_dict(include_results=False))
    assert rebuilt.load_cases[0].surface_loads[0].continuous is True


def test_a_surface_load_keeps_its_load_on_members_cut_into_pieces():
    """Two cantilevers of 4 m, 1 m apart, the second in four pieces: 5 N/m² on 4 m² is 20 N."""
    section = build_ipe180(build_steel_s235())
    model = FERS()
    fixed = NodalSupport()
    rows = [[Node(x, 0.0, z) for x in xs] for z, xs in ((0.0, (0.0, 4.0)), (1.0, (0.0, 1.0, 2.0, 3.0, 4.0)))]
    for row in rows:
        row[0].nodal_support = fixed
        model.add_member_set(
            MemberSet(
                members=[Member(start_node=a, end_node=b, section=section) for a, b in zip(row, row[1:])]
            )
        )
    load_case = model.create_load_case("Surface")
    SurfaceLoad(
        load_case, [(0, 0, 0), (4, 0, 0), (4, 0, 1), (0, 0, 1)], 5.0, distribution_direction=(1, 0, 0)
    )
    model.run_analysis()

    supports = model.resultsbundle.loadcases["Surface"].reaction_nodes
    assert [supports[str(row[0].id)].nodal_forces.fy for row in rows] == pytest.approx([10.0, 10.0])


def test_a_surface_load_keeps_its_load_beside_a_line_that_stops_short():
    """Cantilevers of 4, 2 and 4 m, 1 m apart: past the short one the outer two share its strip."""
    section = build_ipe180(build_steel_s235())
    model = FERS()
    fixed = NodalSupport()
    rows = [(Node(0.0, 0.0, z), Node(length, 0.0, z)) for z, length in ((0.0, 4.0), (1.0, 2.0), (2.0, 4.0))]
    for start, end in rows:
        start.nodal_support = fixed
        model.add_member_set(MemberSet(members=[Member(start_node=start, end_node=end, section=section)]))
    load_case = model.create_load_case("Surface")
    SurfaceLoad(
        load_case, [(0, 0, 0), (4, 0, 0), (4, 0, 2), (0, 0, 2)], 5.0, distribution_direction=(1, 0, 0)
    )
    model.run_analysis()

    supports = model.resultsbundle.loadcases["Surface"].reaction_nodes
    carried = [supports[str(start.id)].nodal_forces.fy for start, _ in rows]
    assert carried == pytest.approx([15.0, 10.0, 15.0])


def test_a_solved_file_solves_again_without_its_old_results(tmp_path):
    model = build_surface_model()
    for node in model.get_all_nodes():
        if node.X == 0.0:
            node.nodal_support = NodalSupport()
    model.run_analysis()
    before = sum(r.nodal_forces.fy for r in model.resultsbundle.loadcases["Surface"].reaction_nodes.values())

    path = tmp_path / "solved.json"
    model.load_cases[0].surface_loads[0].magnitude *= 2
    model.save_to_json(path)
    again = FERS()
    again.run_analysis_from_file(str(path))

    assert list(again.resultsbundle.loadcases) == ["Surface"]
    after = sum(r.nodal_forces.fy for r in again.resultsbundle.loadcases["Surface"].reaction_nodes.values())
    assert after == pytest.approx(2 * before)
