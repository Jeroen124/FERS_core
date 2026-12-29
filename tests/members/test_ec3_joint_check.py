"""The EN 1993-1-8 joint check from Python: what the builder writes, and that the engine reads it."""

import pytest

from fers_core import (
    FERS,
    AnalysisOrder,
    MaterialLibrary,
    Member,
    MemberHinge,
    MemberSet,
    NodalLoad,
    NodalSupport,
    Node,
    Section,
)
from fers_core.types import pydantic_models
from fers_core.unity_checks import JOINTS, ec3_joint_check, member_ends

FIN = dict(
    bolts={"diameter": 0.020, "grade": "8.8"},
    rows=3,
    row_pitch=0.07,
    plate_height=0.23,
    plate_width=0.10,
    plate_thickness=0.010,
    plate_edge_distance=0.045,
    beam_end_distance=0.045,
    weld_throat=0.006,
)


def test_builder_writes_the_engines_spec():
    check = ec3_joint_check("fin", "Fin plate", "ShearPlate", ends=[(2, "Start"), (3, "end", 1)], **FIN)
    assert check["applies_to"] == {
        "type": "MemberEnds",
        "ends": [
            {"member_id": 2, "end": "start"},
            {"member_id": 3, "end": "end", "supporting_member": 1},
        ],
    }
    assert check["limit_state"] == "ULS"
    spec = check["spec"]["Ec3Joint"]
    assert (spec["gamma_m0"], spec["gamma_m2"]) == (1.0, 1.25)
    assert spec["joint"] == {"ShearPlate": FIN}


def test_every_joint_is_a_joint_of_the_engine():
    known = {name for name in dir(pydantic_models) if name.endswith("Joint")}
    assert {f"{name}Joint" for name in JOINTS} <= known


def test_builder_refuses_what_the_engine_does_not_know():
    with pytest.raises(ValueError, match="Unknown joint"):
        ec3_joint_check("x", "x", "Welded", ends=[(1, "start")])
    with pytest.raises(ValueError, match="member end"):
        member_ends((1, "top"))


def beam_on_a_column(shear, **changes):
    model = FERS()
    model.settings.analysis_options.order = AnalysisOrder.LINEAR
    steel = MaterialLibrary.get("S275")
    column, girder = Section.from_name("HEB200", steel), Section.from_name("IPE360", steel)
    roller = NodalSupport(
        displacement_conditions={"X": "Free"}, rotation_conditions={"X": "Free", "Y": "Free", "Z": "Free"}
    )
    foot, joint, top = Node(0, 0, 0, nodal_support=NodalSupport()), Node(0, 4, 0), Node(0, 8, 0)
    middle, far = Node(3, 4, 0), Node(6, 4, 0, nodal_support=roller)
    beam = Member(joint, middle, girder, start_hinge=MemberHinge(rotational_release_mz=0.0))
    columns = [Member(foot, joint, column, rotation_angle=90), Member(joint, top, column, rotation_angle=90)]
    model.add_member_set(MemberSet(members=[*columns, beam, Member(middle, far, girder)]))
    case = model.create_load_case("G")
    NodalLoad(node=middle, load_case=case, magnitude=2 * shear, direction=(0, -1, 0))
    model.create_load_combination("ULS", {case: 1.0}, limit_state="ULS")
    model.add_unity_check(
        ec3_joint_check("fin", "Fin plate", "ShearPlate", ends=[(beam.id, "start")], **{**FIN, **changes})
    )
    model.run_analysis()
    return model.unity_check_results()[0]


def test_a_fin_plate_by_hand():
    check = beam_on_a_column(80e3)
    rows = {row["label"]: row for row in check["per_entity"][0]["trace"]}
    # Three bolts, 55 mm from the weld: V/3 down and V·z/(2·p) along the beam.
    by_hand = ((80 / 3) ** 2 + (80 * 0.055 / 0.14) ** 2) ** 0.5
    bolts = rows["Bolt shear (Table 3.4)"]
    assert bolts["demand"] == pytest.approx(by_hand * 1e3, rel=1e-4)
    assert bolts["capacity"] == pytest.approx(0.6 * 800 * 245 / 1.25, rel=1e-6)
    assert check["per_entity"][0]["entity"]["end"].value == "start"


def test_a_joint_that_cannot_be_built_has_no_verdict():
    check = beam_on_a_column(20e3, beam_end_distance=0.08)
    assert check["status"].value == "NotChecked"
    assert "inside its support" in check["per_entity"][0]["message"]
