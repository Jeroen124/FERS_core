"""A steel column that holds the frame, without a buckling length: the result says so."""

import pytest

from fers_core import (
    FERS,
    AnalysisOrder,
    MaterialLibrary,
    Member,
    MemberSet,
    NodalLoad,
    NodalSupport,
    Node,
    Section,
)
from fers_core.unity_checks import ec3_steel_check

NOTE = "No buckling length is given about local "


def column(**lengths):
    """A portal on pinned feet, held across its plane; its left column's result."""
    model = FERS()
    model.settings.analysis_options.order = AnalysisOrder.LINEAR
    s235 = MaterialLibrary.S235()

    def support(fixed):
        return NodalSupport(
            displacement_conditions={k: "Fixed" if k in fixed else "Free" for k in "XYZ"},
            rotation_conditions={k: "Free" for k in "XYZ"},
        )

    feet = [Node(x, 0, 0, nodal_support=support("XYZ")) for x in (0, 6)]
    heads = [Node(x, 4, 0, nodal_support=support("Z")) for x in (0, 6)]
    posts = [Member(a, b, Section.from_name("HEB200", s235)) for a, b in zip(feet, heads)]
    beam = Member(*heads, Section.from_name("IPE300", s235))
    for post in posts:
        model.add_member_set(MemberSet([post], **lengths))
    model.add_member_set(MemberSet([beam]))
    case = model.create_load_case("G")
    for head in heads:
        NodalLoad(head, case, 300e3, (0, -1, 0))
    NodalLoad(heads[0], case, 4e3, (1, 0, 0))
    model.create_load_combination("ULS", {case: 1.0}, limit_state="ULS")
    model.add_unity_check(ec3_steel_check("ec3", "EN 1993-1-1"))
    model.run_analysis()
    (check,) = model.unity_check_results()
    return next(e for e in check["per_entity"] if e["entity"].get("member_id") == posts[0].id)


def test_a_column_without_a_buckling_length_says_so():
    plain = column()
    assert (plain["message"] or "").count(NOTE) == 1
    # The same lengths, given, are the same check without the note.
    given = column(buckling_length_y=4.0, buckling_length_z=4.0)
    assert NOTE not in (given["message"] or "")
    assert given["utilization"] == pytest.approx(plain["utilization"])
