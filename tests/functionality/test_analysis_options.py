"""AnalysisOptions P-delta / nonlinear-method modelling (feedback item 05).

The Rust solver honours `nonlinear_method`, `pdelta_mode`, `pdelta_formulation`
and `pdelta_suppress_axes` on the wire, but the Python AnalysisOptions could not
express them. They are now optional constructor args, emitted only when set, and
parsed back by from_dict(). `solver` is not emitted: the engine has no such option.
"""

import math

import pytest

from fers_core import FERS, Material, Member, MemberSet, NodalLoad, NodalSupport, Node, Section
from fers_core.members.enums import MemberType
from fers_core.settings.anlysis_options import AnalysisOptions
from fers_core.settings.enums import (
    AnalysisOrder,
    NonlinearMethod,
    PdeltaFormulation,
    PdeltaMode,
)


def test_defaults_omit_pdelta_fields():
    """Unset P-delta controls are not emitted, so the solver keeps its defaults."""
    d = AnalysisOptions().to_dict()
    assert "nonlinear_method" not in d
    assert "pdelta_mode" not in d
    assert "pdelta_formulation" not in d
    assert "pdelta_suppress_axes" not in d
    # The engine's AnalysisOptions has no `solver`; it ignored the key that 0.1.x wrote.
    assert "solver" not in d
    assert AnalysisOptions.from_dict({**d, "solver": "newton_raphson"}).to_dict() == d


def test_emits_pdelta_fields_when_set():
    opts = AnalysisOptions(
        order=AnalysisOrder.NONLINEAR,
        nonlinear_method=NonlinearMethod.P_DELTA,
        pdelta_mode=PdeltaMode.IN_PLANE_ONLY,
        pdelta_formulation=PdeltaFormulation.SIMPLIFIED,
        pdelta_suppress_axes=["Z"],
    )
    d = opts.to_dict()
    # Wire strings must match the Rust serde spellings exactly.
    assert d["nonlinear_method"] == "P_DELTA"
    assert d["pdelta_mode"] == "IN_PLANE_ONLY"
    assert d["pdelta_formulation"] == "SIMPLIFIED"
    assert d["pdelta_suppress_axes"] == ["Z"]


def test_round_trip_pdelta_fields():
    opts = AnalysisOptions(
        nonlinear_method=NonlinearMethod.P_DELTA,
        pdelta_mode=PdeltaMode.IN_PLANE_ONLY,
        pdelta_formulation=PdeltaFormulation.CONSISTENT,
        pdelta_suppress_axes=["X", "Z"],
    )
    restored = AnalysisOptions.from_dict(opts.to_dict())
    assert restored.nonlinear_method == NonlinearMethod.P_DELTA
    assert restored.pdelta_mode == PdeltaMode.IN_PLANE_ONLY
    assert restored.pdelta_formulation == PdeltaFormulation.CONSISTENT
    assert restored.pdelta_suppress_axes == ["X", "Z"]


def test_from_dict_absent_pdelta_is_none():
    restored = AnalysisOptions.from_dict({"order": "NONLINEAR"})
    assert restored.nonlinear_method is None
    assert restored.pdelta_mode is None
    assert restored.pdelta_formulation is None
    assert restored.pdelta_suppress_axes is None


def test_from_dict_accepts_enum_names_and_values():
    # by value
    a = AnalysisOptions.from_dict({"pdelta_mode": "IN_PLANE_ONLY"})
    assert a.pdelta_mode == PdeltaMode.IN_PLANE_ONLY
    # by name
    b = AnalysisOptions.from_dict({"pdelta_mode": "FULL"})
    assert b.pdelta_mode == PdeltaMode.FULL


def test_rigid_stiffness_ratio_wire_and_range():
    assert "rigid_stiffness_ratio" not in AnalysisOptions().to_dict()
    options = AnalysisOptions(rigid_stiffness_ratio=1.0e4)
    assert options.to_dict()["rigid_stiffness_ratio"] == 1.0e4
    assert AnalysisOptions.from_dict(options.to_dict()).to_dict() == options.to_dict()
    for bad in (0.0, 0.5, -1.0e5, float("nan"), float("inf")):
        with pytest.raises(ValueError, match="rigid_stiffness_ratio"):
            AnalysisOptions(rigid_stiffness_ratio=bad)


def test_a_rigid_arm_is_rigid_and_a_lower_ratio_softens_it():
    try:
        import fers_calculations  # noqa: F401
    except ImportError:
        pytest.skip("fers_calculations wheel is not installed")

    load, arm, height = 1000.0, 0.2, 3.0
    e_mod, inertia, area = 210e9, 1.0e-5, 2.6e-3

    def tip_drop(ratio):
        steel = Material(name="Steel", e_mod=e_mod, g_mod=81e9, density=7850.0, yield_stress=235e6)
        tube = Section(name="Tube", material=steel, i_y=inertia, i_z=inertia, j=1.5e-5, area=area)
        model = FERS()
        base, top, tip = Node(0.0, 0.0, 0.0), Node(0.0, height, 0.0), Node(arm, height, 0.0)
        base.nodal_support = NodalSupport()
        model.add_member_set(
            MemberSet(
                members=[
                    Member(start_node=base, end_node=top, section=tube),
                    Member(start_node=top, end_node=tip, member_type=MemberType.RIGID),
                ]
            )
        )
        case = model.create_load_case(name="P")
        NodalLoad(node=tip, load_case=case, magnitude=load, direction=(0.0, -1.0, 0.0))
        model.settings.analysis_options = AnalysisOptions(
            order=AnalysisOrder.LINEAR, rigid_stiffness_ratio=ratio
        )
        model.run_analysis()
        return -model.resultsbundle.loadcases["P"].displacement_nodes[str(tip.id)].dy

    # The column's top turns by P a H / EI and the column shortens by P H / EA.
    exact = load * (arm**2 * height / (e_mod * inertia) + height / (e_mod * area))
    default, softer = tip_drop(None), tip_drop(1.0e3)
    assert default == pytest.approx(exact, rel=1e-4)
    assert softer > default
    assert softer == pytest.approx(exact, rel=5e-3)


def test_default_settings_solve_a_column_to_the_beam_column_formula():
    pytest.importorskip("fers_calculations")
    assert AnalysisOptions().tolerance == AnalysisOptions.from_dict({}).tolerance == 1e-6

    # A 10 m cantilever held in the XY plane; 120 kN is 0.63 of its Euler load, pi^2 EI / (2L)^2.
    e_mod, inertia, height, axial, push = 210e9, 3692e-8, 10.0, 120_000.0, 100.0
    steel = Material(name="S235", e_mod=e_mod, g_mod=81e9, density=7850.0, yield_stress=235e6)
    section = Section(name="HEA200", material=steel, i_y=1336e-8, i_z=inertia, j=21e-8, area=53.8e-4)
    model = FERS()
    nodes = [Node(0.0, height * i / 4, 0.0) for i in range(5)]
    nodes[0].nodal_support = NodalSupport()
    in_plane = NodalSupport(
        displacement_conditions={"X": "Free", "Y": "Free", "Z": "Fixed"},
        rotation_conditions={"X": "Fixed", "Y": "Fixed", "Z": "Free"},
    )
    for node in nodes[1:]:
        node.nodal_support = in_plane
    members = [
        Member(start_node=a, end_node=b, section=section, rotation_angle=90) for a, b in zip(nodes, nodes[1:])
    ]
    model.add_member_set(MemberSet(members=members))
    case = model.create_load_case(name="P")
    NodalLoad(node=nodes[-1], load_case=case, magnitude=axial, direction=(0, -1, 0))
    NodalLoad(node=nodes[-1], load_case=case, magnitude=push, direction=(1, 0, 0))
    model.run_analysis()
    result = model.resultsbundle.loadcases["P"]

    # Tip sway under P and H: H L^3 / (3EI) * 3 (tan u - u) / u^3, u = L sqrt(P / EI).
    u = height * math.sqrt(axial / (e_mod * inertia))
    exact = push * height**3 / (3 * e_mod * inertia) * 3 * (math.tan(u) - u) / u**3
    assert result.displacement_nodes[str(nodes[-1].id)].dx == pytest.approx(exact, rel=0.001)
    # At a tolerance of 0.01 the sway was 3.6 % short and the base held 99.19 N of the 100 N pushed.
    assert result.reaction_nodes[str(nodes[0].id)].nodal_forces.fx == pytest.approx(-push, abs=0.1)
