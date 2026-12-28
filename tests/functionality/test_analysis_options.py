"""AnalysisOptions P-delta / nonlinear-method modelling (feedback item 05).

The Rust solver honours `nonlinear_method`, `pdelta_mode`, `pdelta_formulation`
and `pdelta_suppress_axes` on the wire, but the Python AnalysisOptions could not
express them. They are now optional constructor args, emitted only when set, and
parsed back by from_dict(). `solver` is not emitted: the engine has no such option.
"""

import pytest

from fers_core import FERS, Material, Member, MemberSet, NodalLoad, NodalSupport, Node, Section
from fers_core.members.enums import MemberType
from fers_core.settings.analysis_options import AnalysisOptions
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


def test_max_step_halvings_wire_and_range():
    assert "max_step_halvings" not in AnalysisOptions().to_dict()
    options = AnalysisOptions(max_step_halvings=3)
    assert options.to_dict()["max_step_halvings"] == 3
    assert AnalysisOptions.from_dict(options.to_dict()).to_dict() == options.to_dict()
    assert AnalysisOptions(max_step_halvings=0).to_dict()["max_step_halvings"] == 0
    for bad in (-1, 21, 2.5, True):
        with pytest.raises(ValueError, match="max_step_halvings"):
            AnalysisOptions(max_step_halvings=bad)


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


def test_tolerance_defaults_to_the_engine_floor():
    # The solve at this default: test_solve_warning.py, held against the beam-column formula.
    assert AnalysisOptions().tolerance == AnalysisOptions.from_dict({}).tolerance == 1e-6


def test_the_misspelled_module_still_gives_the_same_class():
    import fers_core
    from fers_core.settings import analysis_options, anlysis_options

    assert fers_core.AnalysisOptions is AnalysisOptions is analysis_options.AnalysisOptions
    for name in anlysis_options.__all__:
        assert getattr(anlysis_options, name) is getattr(analysis_options, name)
