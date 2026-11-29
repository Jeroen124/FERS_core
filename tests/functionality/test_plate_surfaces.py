from fers_core import (
    FERS,
    Node,
    PlateSurface,
    PlateMeshSettings,
    PlateStiffnessModifiers,
    PlateBehavior,
)

from tests.common_functions import build_steel_s235


def build_plate_surface_model() -> FERS:
    steel = build_steel_s235()
    model = FERS()
    corners = [
        Node(0.0, 0.0, 0.0),
        Node(2.0, 0.0, 0.0),
        Node(2.0, 1.0, 0.0),
        Node(0.0, 1.0, 0.0),
    ]
    model.add_plate_surface(
        PlateSurface(
            name="Deck",
            material=steel,
            thickness=0.012,
            boundary_nodes=corners,
            behavior=PlateBehavior.SHELL,
            mesh=PlateMeshSettings(target_size=10.0),
            stiffness_modifiers=PlateStiffnessModifiers(bending=0.9),
        )
    )
    return model


def test_plate_surface_serializes_boundary_node_ids():
    model = build_plate_surface_model()

    data = model.to_dict(include_results=False)

    assert len(data["model"]["plate_surfaces"]) == 1
    surface = data["model"]["plate_surfaces"][0]
    assert surface["boundary_node_ids"] == [1, 2, 3, 4]
    assert surface["behavior"] == "Shell"
    assert surface["mesh"]["target_size"] == 10.0
    assert surface["stiffness_modifiers"]["bending"] == 0.9
    # Boundary nodes must appear in the top-level nodes array.
    node_ids = {n["id"] for n in data["model"]["nodes"]}
    assert {1, 2, 3, 4}.issubset(node_ids)


def test_plate_surface_round_trips():
    model = build_plate_surface_model()

    rebuilt = FERS.from_dict(model.to_dict(include_results=False))

    assert len(rebuilt.plate_surfaces) == 1
    surface = rebuilt.plate_surfaces[0]
    assert [n.id for n in surface.boundary_nodes] == [1, 2, 3, 4]
    assert surface.behavior == PlateBehavior.SHELL
    assert surface.material.name == "Steel"


def test_plate_surface_local_mesh_generates_plate_elements():
    model = build_plate_surface_model()

    generated = model.generate_plate_meshes()

    # A quad surface ear-clips into two triangles.
    assert len(generated) == 2
    assert len(model.plates) == 2
    assert all(element.source_surface_id == model.plate_surfaces[0].id for element in generated)
    assert model.plate_surfaces[0].generated_plate_element_ids == [element.id for element in generated]

    data = model.to_dict(include_results=False)
    assert len(data["model"]["plate_elements"]) == 2
    assert data["model"]["plate_elements"][0]["source_surface_id"] == data["model"]["plate_surfaces"][0]["id"]


def test_solved_surface_returns_its_mesh():
    """The engine meshes a surface on its own copy, so the plate results name
    elements and nodes in no input; ``results.plate_mesh`` says where they are."""
    from fers_core import AnalysisOrder, LoadCase, NodalLoad, NodalSupport

    steel = build_steel_s235()
    model = FERS()
    model.settings.analysis_options.order = AnalysisOrder.LINEAR
    corners = [Node(0.0, 0.0, 0.0), Node(2.0, 0.0, 0.0), Node(2.0, 1.0, 0.0), Node(0.0, 1.0, 0.0)]
    corners[0].nodal_support = NodalSupport()
    corners[3].nodal_support = NodalSupport()
    model.add_plate_surface(
        PlateSurface(
            name="Deck",
            material=steel,
            thickness=0.012,
            boundary_nodes=corners,
            behavior=PlateBehavior.SHELL,
            mesh=PlateMeshSettings(target_size=0.25),
        )
    )
    case = LoadCase(name="Pull")
    model.add_load_case(case)
    NodalLoad(node=corners[1], load_case=case, magnitude=5000.0, direction=(1, 0, 0))
    NodalLoad(node=corners[2], load_case=case, magnitude=5000.0, direction=(1, 0, 0))

    model.run_analysis()

    mesh = model.resultsbundle.plate_mesh
    assert mesh is not None
    plate_ids = {int(k) for k in model.resultsbundle.loadcases["Pull"].plate_results}
    assert {el["id"] for el in mesh["elements"]} == plate_ids
    assert all(el["source_surface_id"] == 1 for el in mesh["elements"])
    nodes = {int(k): v for k, v in mesh["nodes"].items()}
    assert all(i in nodes for el in mesh["elements"] for i in el["node_ids"])
    assert nodes[3] == {"X": 2.0, "Y": 1.0, "Z": 0.0}
    assert model.resultsbundle.to_dict()["plate_mesh"]["elements"] == mesh["elements"]


def test_plate_mesh_survives_from_raw_dict():
    from fers_core.results.resultsbundle import ResultsBundle

    raw_mesh = {"nodes": {"5": {"X": 0.5, "Y": 0.0, "Z": 0.0}}, "elements": []}
    bundle = ResultsBundle.from_raw_dict({"plate_mesh": raw_mesh})
    assert bundle.plate_mesh == raw_mesh
    assert bundle.to_dict()["plate_mesh"] == raw_mesh
    assert "plate_mesh" not in ResultsBundle().to_dict()
