"""A member that is drawn in pieces is checked over the straight run it is part of."""

import math

import pytest

from fers_core import (
    FERS,
    AnalysisOrder,
    BucklingRestraint,
    MaterialLibrary,
    Member,
    MemberSet,
    NodalLoad,
    NodalSupport,
    Node,
    Section,
)
from fers_core.unity_checks import ec3_steel_check

HEIGHT = 6.0


def support(moves="", turns=""):
    return NodalSupport(
        displacement_conditions={k: "Free" if k in moves else "Fixed" for k in "XYZ"},
        rotation_conditions={k: "Free" if k in turns else "Fixed" for k in "XYZ"},
    )


def column(pieces, held_at=None):
    """A pinned HEA140 under 200 kN, in one member set with a beam beside it; its utilization."""
    model = FERS()
    model.settings.analysis_options.order = AnalysisOrder.LINEAR
    s355 = MaterialLibrary.S355()
    nodes = [Node(0, HEIGHT * i / pieces, 0) for i in range(pieces + 1)]
    nodes[0].nodal_support = support(turns="XZ")
    nodes[-1].nodal_support = support(moves="Y", turns="XZ")
    posts = [Member(a, b, Section.from_name("HEA140", s355)) for a, b in zip(nodes, nodes[1:])]
    beam = Member(
        Node(2, 0, 0, nodal_support=support(turns="YZ")),
        Node(7, 0, 0, nodal_support=support(moves="X", turns="YZ")),
        Section.from_name("IPE300", s355),
    )
    held = [] if held_at is None else [BucklingRestraint(nodes[held_at].id, True, True, True)]
    model.add_member_set(MemberSet([*posts, beam], buckling_restraints=held))
    case = model.create_load_case("G")
    NodalLoad(nodes[-1], case, 200e3, (0, -1, 0))
    model.create_load_combination("ULS", {case: 1.0}, limit_state="ULS")
    model.add_unity_check(ec3_steel_check("ec3", "EN 1993-1-1"))
    model.run_analysis()
    return model.unity_check_results()[0]["governing"]["utilization"]


def by_hand(length):
    """EN 1993-1-1 §6.3.1.2 about the weak axis, buckling curve c."""
    section = Section.from_name("HEA140", MaterialLibrary.S355())
    n_pl = section.area * 355e6
    n_cr = math.pi**2 * 210e9 * min(section.i_y, section.i_z) / length**2
    slenderness = math.sqrt(n_pl / n_cr)
    phi = 0.5 * (1 + 0.49 * (slenderness - 0.2) + slenderness**2)
    chi = 1 / (phi + math.sqrt(phi**2 - slenderness**2))
    return 200e3 / (chi * n_pl)


@pytest.mark.parametrize("pieces", [1, 2, 5])
def test_a_column_buckles_over_its_whole_length(pieces):
    assert by_hand(HEIGHT) == pytest.approx(1.105, abs=5e-4)
    assert column(pieces) == pytest.approx(by_hand(HEIGHT), rel=1e-4)


def test_a_buckling_restraint_counts_in_a_set_with_other_members():
    assert column(4, held_at=2) == pytest.approx(by_hand(HEIGHT / 2), rel=1e-4)
