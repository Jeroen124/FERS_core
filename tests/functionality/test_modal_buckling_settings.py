"""First-class modal/buckling analysis settings: exact wire shapes, reference
normalization, round-trips, and schema conformance of a full model.

The wire contract (verified against the solver source):
- ``analysis.modal``    = ``{"num_modes", "mass_formulation", "tolerance"?, "max_iterations"?}``
  with ``mass_formulation`` emitted UPPERCASE (``"CONSISTENT"``/``"LUMPED"`` -
  the solver also takes titlecase via serde aliases, but the generated pydantic
  input schema only accepts the uppercase tokens).
- ``analysis.buckling`` = ``{"num_modes", "reference", "tolerance"?, "max_iterations"?}``
  where ``reference`` is externally tagged: ``{"LoadCase": id}`` or
  ``{"LoadCombination": id}``.
- Optionals are OMITTED when unset (Rust ``skip_serializing_if``).
"""

import math

import pytest

from fers_core import (
    FERS,
    BucklingAnalysisSettings,
    LoadCombination,
    MassFormulation,
    Member,
    MemberSet,
    ModalAnalysisSettings,
    NodalLoad,
    NodalSupport,
    Node,
    SupportCondition,
)
from tests.common_functions import build_steel_s235, build_ipe180


def _beam() -> FERS:
    steel = build_steel_s235()
    sec = build_ipe180(steel)
    m = FERS()
    n1 = Node(0.0, 0.0, 0.0)
    n2 = Node(5.0, 0.0, 0.0)
    n1.nodal_support = NodalSupport()
    mem = Member(start_node=n1, end_node=n2, section=sec)
    m.add_member_set(MemberSet(members=[mem]))
    lc = m.create_load_case(name="LC")
    NodalLoad(node=n2, load_case=lc, magnitude=1000.0, direction=(0.0, -1.0, 0.0))
    return m


# exact wire shapes


def test_modal_default_wire_shape():
    settings = ModalAnalysisSettings(num_modes=6)
    assert settings.to_dict() == {"num_modes": 6, "mass_formulation": "CONSISTENT"}


def test_modal_full_wire_shape():
    settings = ModalAnalysisSettings(
        num_modes=12,
        mass_formulation=MassFormulation.LUMPED,
        tolerance=1e-8,
        max_iterations=200,
    )
    assert settings.to_dict() == {
        "num_modes": 12,
        "mass_formulation": "LUMPED",
        "tolerance": 1e-8,
        "max_iterations": 200,
    }


def test_modal_mass_formulation_accepts_strings_and_normalizes_uppercase():
    # Titlecase passes the Rust solver via a serde alias but FAILS the generated
    # pydantic input schema - the builder must normalize to the uppercase token.
    for raw in ("Consistent", "CONSISTENT", "consistent", MassFormulation.CONSISTENT):
        assert ModalAnalysisSettings(6, mass_formulation=raw).to_dict()["mass_formulation"] == ("CONSISTENT")
    assert ModalAnalysisSettings(6, mass_formulation="Lumped").to_dict()["mass_formulation"] == "LUMPED"
    with pytest.raises(ValueError, match="mass_formulation"):
        ModalAnalysisSettings(6, mass_formulation="Diagonal")


def test_modal_mass_formulation_none_is_omitted():
    settings = ModalAnalysisSettings(num_modes=3, mass_formulation=None)
    assert settings.to_dict() == {"num_modes": 3}


def test_modal_num_modes_must_be_positive():
    with pytest.raises(ValueError, match="num_modes"):
        ModalAnalysisSettings(num_modes=0)


def test_buckling_wire_shape_optionals_absent():
    settings = BucklingAnalysisSettings(reference=("LoadCase", 3), num_modes=4)
    assert settings.to_dict() == {"num_modes": 4, "reference": {"LoadCase": 3}}


def test_buckling_wire_shape_full():
    settings = BucklingAnalysisSettings(
        reference={"LoadCombination": 2},
        num_modes=2,
        tolerance=1e-7,
        max_iterations=50,
    )
    assert settings.to_dict() == {
        "num_modes": 2,
        "reference": {"LoadCombination": 2},
        "tolerance": 1e-7,
        "max_iterations": 50,
    }


# buckling reference normalization


def test_buckling_reference_accepts_load_case_object():
    m = _beam()
    lc = m.load_cases[0]
    settings = BucklingAnalysisSettings(reference=lc)
    assert settings.to_dict()["reference"] == {"LoadCase": lc.id}


def test_buckling_reference_accepts_load_combination_object():
    m = _beam()
    comb = LoadCombination(name="ULS", load_cases_factors={m.load_cases[0]: 1.5})
    m.add_load_combination(comb)
    settings = BucklingAnalysisSettings(reference=comb)
    assert settings.to_dict()["reference"] == {"LoadCombination": comb.id}


def test_buckling_reference_accepts_tagged_dict_and_tuples():
    assert BucklingAnalysisSettings({"LoadCase": 7}).to_dict()["reference"] == {"LoadCase": 7}
    assert BucklingAnalysisSettings(("load_case", 7)).to_dict()["reference"] == {"LoadCase": 7}
    assert BucklingAnalysisSettings(("LoadCombination", 9)).to_dict()["reference"] == {"LoadCombination": 9}
    assert BucklingAnalysisSettings(("load_combination", 9)).to_dict()["reference"] == {"LoadCombination": 9}


def test_buckling_reference_rejects_invalid_forms():
    with pytest.raises(ValueError, match="externally tagged"):
        BucklingAnalysisSettings({"load_case": 1})
    with pytest.raises(ValueError, match="reference kind"):
        BucklingAnalysisSettings(("Node", 1))
    with pytest.raises(TypeError, match="reference"):
        BucklingAnalysisSettings(3.14)


# settings round-trips


def test_modal_settings_from_dict_round_trip():
    original = {"num_modes": 8, "mass_formulation": "LUMPED", "tolerance": 1e-9}
    assert ModalAnalysisSettings.from_dict(original).to_dict() == original
    minimal = {"num_modes": 2}
    assert ModalAnalysisSettings.from_dict(minimal).to_dict() == minimal


def test_buckling_settings_from_dict_round_trip():
    original = {"num_modes": 3, "reference": {"LoadCombination": 4}, "max_iterations": 40}
    assert BucklingAnalysisSettings.from_dict(original).to_dict() == original


# FERS document integration


def test_plain_model_omits_modal_and_buckling_keys():
    d = _beam().to_dict(include_results=False)
    assert "modal" not in d["analysis"]
    assert "buckling" not in d["analysis"]


def test_model_emits_modal_and_buckling_and_conforms_to_schema():
    m = _beam()
    m.analysis.modal = ModalAnalysisSettings(num_modes=6)
    m.analysis.buckling = BucklingAnalysisSettings(reference=m.load_cases[0], num_modes=2)

    d = m.to_dict(include_results=False)
    assert d["analysis"]["modal"] == {"num_modes": 6, "mass_formulation": "CONSISTENT"}
    assert d["analysis"]["buckling"] == {
        "num_modes": 2,
        "reference": {"LoadCase": m.load_cases[0].id},
    }
    # The full document must pass the repo's schema gate (generated pydantic
    # FERS input model - single source of truth from the solver's OpenAPI).
    m.validate_schema()


def test_fers_document_round_trip_preserves_modal_and_buckling():
    m = _beam()
    m.analysis.modal = ModalAnalysisSettings(num_modes=5, tolerance=1e-7)
    m.analysis.buckling = BucklingAnalysisSettings(
        reference=("LoadCase", m.load_cases[0].id), num_modes=3, max_iterations=80
    )
    d = m.to_dict(include_results=False)

    rebuilt = FERS.from_dict(d)
    assert isinstance(rebuilt.analysis.modal, ModalAnalysisSettings)
    assert isinstance(rebuilt.analysis.buckling, BucklingAnalysisSettings)
    d2 = rebuilt.to_dict(include_results=False)
    assert d2["analysis"]["modal"] == d["analysis"]["modal"]
    assert d2["analysis"]["buckling"] == d["analysis"]["buckling"]
    rebuilt.validate_schema()


# end-to-end modal solve


def test_end_to_end_modal_solve_on_cantilever():
    """Solve a tiny cantilever through the installed fers_calculations wheel and
    assert a positive fundamental frequency lands in the results bundle."""
    try:
        import fers_calculations  # noqa: F401
    except ImportError:
        pytest.skip("fers_calculations wheel is not installed")

    m = _beam()  # cantilever: fixed at n1, free at n2
    m.analysis.modal = ModalAnalysisSettings(num_modes=3)
    m.run_analysis()  # validate=True: exercises the schema gate on the real path

    modal = m.resultsbundle.modal
    if modal is None:
        pytest.skip("installed fers_calculations wheel does not return modal results")
    modes = modal["modes"]
    assert len(modes) == 3
    fundamental = modes[0]["natural_frequency"]
    assert fundamental > 0.0
    # Modes come back sorted lowest-frequency first.
    freqs = [mode["natural_frequency"] for mode in modes]
    assert freqs == sorted(freqs)


#  Engine 0.2.52 surface: multi-reference buckling, effective lengths,
#  modal stiffness_reference / preloaded modal.


def test_buckling_multi_reference_list_serializes():
    s = BucklingAnalysisSettings(references=[("LoadCase", 1), ("LoadCombination", 2)], num_modes=3)
    data = s.to_dict()
    assert data["references"] == [{"LoadCase": 1}, {"LoadCombination": 2}]
    assert "reference" not in data, "single reference must not be emitted alongside the list"
    assert data["num_modes"] == 3


def test_buckling_all_combinations_and_effective_lengths():
    s = BucklingAnalysisSettings(
        all_combinations=True,
        member_effective_lengths=True,
        participation_threshold=0.1,
    )
    data = s.to_dict()
    assert data["all_combinations"] is True
    assert data["member_effective_lengths"] is True
    assert data["participation_threshold"] == 0.1
    assert "reference" not in data and "references" not in data


def test_buckling_requires_exactly_one_reference_form():
    with pytest.raises(ValueError):
        BucklingAnalysisSettings()  # none given
    with pytest.raises(ValueError):
        BucklingAnalysisSettings(reference=("LoadCase", 1), all_combinations=True)
    with pytest.raises(ValueError):
        BucklingAnalysisSettings(references=[("LoadCase", 1)], reference=("LoadCase", 2))
    with pytest.raises(ValueError):
        BucklingAnalysisSettings(references=[])  # empty list


def test_buckling_optional_fields_omitted_when_unset():
    # The Rust side uses skip_serializing_if and rejects explicit nulls.
    data = BucklingAnalysisSettings(reference=("LoadCase", 1)).to_dict()
    for absent in (
        "references",
        "all_combinations",
        "member_effective_lengths",
        "participation_threshold",
        "tolerance",
        "max_iterations",
        "elements_per_member",
    ):
        assert absent not in data, f"{absent} must be omitted when unset"


def test_buckling_multi_reference_round_trip():
    original = BucklingAnalysisSettings(
        references=[("LoadCase", 1), ("LoadCombination", 7)],
        num_modes=2,
        member_effective_lengths=True,
    )
    assert BucklingAnalysisSettings.from_dict(original.to_dict()).to_dict() == original.to_dict()


def test_buckling_from_dict_resolves_precedence_like_the_solver():
    # A stored doc may carry several forms; the solver's precedence is
    # all_combinations > references > reference. from_dict must resolve it
    # rather than trip the stricter constructor check.
    resolved = BucklingAnalysisSettings.from_dict(
        {"num_modes": 1, "reference": {"LoadCase": 1}, "all_combinations": True}
    ).to_dict()
    assert resolved["all_combinations"] is True
    assert "reference" not in resolved

    resolved2 = BucklingAnalysisSettings.from_dict(
        {"num_modes": 1, "reference": {"LoadCase": 1}, "references": [{"LoadCase": 5}]}
    ).to_dict()
    assert resolved2["references"] == [{"LoadCase": 5}]
    assert "reference" not in resolved2


def test_buckling_elements_per_member_wire_and_range():
    s = BucklingAnalysisSettings(reference=("LoadCase", 1), elements_per_member=4)
    assert s.to_dict()["elements_per_member"] == 4
    assert BucklingAnalysisSettings.from_dict(s.to_dict()).to_dict() == s.to_dict()
    for bad in (0, 17):
        with pytest.raises(ValueError, match="elements_per_member"):
            BucklingAnalysisSettings(reference=("LoadCase", 1), elements_per_member=bad)


def test_buckling_elements_per_member_brings_a_cantilever_column_to_euler():
    try:
        import fers_calculations  # noqa: F401
    except ImportError:
        pytest.skip("fers_calculations wheel is not installed")

    def alpha_cr(elements_per_member):
        steel = build_steel_s235()
        m = FERS()
        n1 = Node(0.0, 0.0, 0.0)
        n2 = Node(5.0, 0.0, 0.0)
        n1.nodal_support = NodalSupport()
        m.add_member_set(MemberSet(members=[Member(start_node=n1, end_node=n2, section=build_ipe180(steel))]))
        lc = m.create_load_case(name="Axial")
        NodalLoad(node=n2, load_case=lc, magnitude=1000.0, direction=(-1.0, 0.0, 0.0))
        m.analysis.buckling = BucklingAnalysisSettings(
            reference=lc, num_modes=1, elements_per_member=elements_per_member
        )
        m.run_analysis()
        return m.resultsbundle.buckling

    # Cantilever, weak axis: P_cr = pi^2 E I / (2 L)^2, against a 1000 N load.
    euler = math.pi**2 * 210e9 * 1.01e-6 / (2 * 5.0) ** 2 / 1000.0
    one = alpha_cr(None)
    four = alpha_cr(4)
    assert one["modes"][0]["critical_load_factor"] > four["modes"][0]["critical_load_factor"]
    assert four["modes"][0]["critical_load_factor"] == pytest.approx(euler, rel=1e-3)
    assert four["mesh_refinement"]["elements_per_member"] == 4
    assert four["mesh_refinement"]["members_refined"] == 1
    assert one.get("mesh_refinement") is None


def test_buckling_without_moment_terms_gives_the_axial_factor_back():
    try:
        import fers_calculations  # noqa: F401
    except ImportError:
        pytest.skip("fers_calculations wheel is not installed")

    def factors(include_moment_terms):
        steel = build_steel_s235()
        m = FERS()
        n1 = Node(0.0, 0.0, 0.0)
        n2 = Node(2.0, 0.0, 0.0)
        n1.nodal_support = NodalSupport()
        m.add_member_set(MemberSet(members=[Member(start_node=n1, end_node=n2, section=build_ipe180(steel))]))
        lc = m.create_load_case(name="Q")
        NodalLoad(node=n2, load_case=lc, magnitude=1000.0, direction=(-1.0, 0.0, 0.0))
        NodalLoad(node=n2, load_case=lc, magnitude=10_000.0, direction=(0.0, -1.0, 0.0))
        m.analysis.buckling = BucklingAnalysisSettings(
            reference=lc, num_modes=1, elements_per_member=8, include_moment_terms=include_moment_terms
        )
        assert m.to_dict()["analysis"]["buckling"].get("include_moment_terms") == include_moment_terms
        m.run_analysis()
        return m.resultsbundle.buckling["modes"][0]["critical_load_factor"]

    # Cantilever under 1 kN compression and a 10 kN tip load bending it about its strong axis.
    euler = math.pi**2 * 210e9 * 1.01e-6 / (2 * 2.0) ** 2 / 1000.0
    assert factors(False) == pytest.approx(euler, rel=1e-3)
    assert factors(None) < 0.1 * euler  # lateral torsional buckling comes first


def test_buckling_lifts_a_one_way_prop_under_its_own_reference():
    """Engines up to 0.2.123 kept the prop in the state the last load case solved
    had left it in: held here, so the column buckled at 8.2 times its load."""
    try:
        import fers_calculations  # noqa: F401
    except ImportError:
        pytest.skip("fers_calculations wheel is not installed")

    m = FERS()
    # The prop holds the top against -Z only, the column's weak direction.
    prop = NodalSupport(
        displacement_conditions={"X": "Free", "Y": "Free", "Z": SupportCondition.positive_only()},
        rotation_conditions={"X": "Free", "Y": "Free", "Z": "Free"},
    )
    base = Node(0.0, 0.0, 0.0, nodal_support=NodalSupport())
    top = Node(5.0, 0.0, 0.0, nodal_support=prop)
    m.add_member_set(
        MemberSet(members=[Member(start_node=base, end_node=top, section=build_ipe180(build_steel_s235()))])
    )
    lift = m.create_load_case(name="Lift")
    NodalLoad(node=top, load_case=lift, magnitude=1000.0, direction=(-1.0, 0.0, 0.0))
    NodalLoad(node=top, load_case=lift, magnitude=10.0, direction=(0.0, 0.0, 1.0))
    press = m.create_load_case(name="Press")
    NodalLoad(node=top, load_case=press, magnitude=1000.0, direction=(-1.0, 0.0, 0.0))
    NodalLoad(node=top, load_case=press, magnitude=10.0, direction=(0.0, 0.0, -1.0))
    lifted = m.create_load_combination("Lifted", {lift: 1.0}, situation="ULS1", check="ALL")
    m.analysis.buckling = BucklingAnalysisSettings(reference=lifted, num_modes=1, elements_per_member=4)
    m.run_analysis()

    # The cantilever's weak axis, as in the test above.
    euler = math.pi**2 * 210e9 * 1.01e-6 / (2 * 5.0) ** 2 / 1000.0
    buckling = m.resultsbundle.buckling
    assert buckling["modes"][0]["critical_load_factor"] == pytest.approx(euler, rel=1e-3)
    assert not buckling.get("warnings")


def test_modal_stiffness_reference_and_preload():
    s = ModalAnalysisSettings(
        num_modes=4,
        stiffness_reference=("LoadCombination", 9),
        include_geometric_stiffness=True,
    )
    data = s.to_dict()
    assert data["stiffness_reference"] == {"LoadCombination": 9}
    assert data["include_geometric_stiffness"] is True
    assert ModalAnalysisSettings.from_dict(data).to_dict() == data


def test_modal_preload_requires_a_reference():
    with pytest.raises(ValueError):
        ModalAnalysisSettings(include_geometric_stiffness=True)


def test_modal_omits_new_fields_when_unset():
    data = ModalAnalysisSettings(num_modes=2).to_dict()
    assert "stiffness_reference" not in data
    assert "include_geometric_stiffness" not in data


# add_buckling_analysis / add_modal_analysis


class TestAnalysisRequestBuilders:
    """The settings classes always hid the wire shape; these hide the last step.

    Constructing `BucklingAnalysisSettings(...)` was never the hard part -- it
    already accepts a LoadCase or LoadCombination object directly. What was
    missing was knowing that the request has to be assigned to
    `model.analysis.buckling` (or the equivalent `model.buckling_analysis`).
    These follow the `add_load_case` / `add_member_set` convention the rest of
    the model uses.
    """

    def test_add_buckling_analysis_attaches_and_returns(self):
        m = _beam()
        combo = LoadCombination(name="ULS", load_cases_factors={m.load_cases[0]: 1.5})
        m.add_load_combination(combo)
        settings = m.add_buckling_analysis(reference=combo, num_modes=4)

        assert isinstance(settings, BucklingAnalysisSettings)
        assert m.buckling_analysis is settings
        assert m.analysis.buckling is settings
        assert m.to_dict()["analysis"]["buckling"]["num_modes"] == 4

    def test_add_buckling_analysis_forwards_every_keyword(self):
        m = _beam()
        lc = m.load_cases[0]
        m.add_buckling_analysis(
            reference=lc,
            num_modes=3,
            member_effective_lengths=True,
            participation_threshold=0.1,
        )
        wire = m.to_dict()["analysis"]["buckling"]
        assert wire["reference"] == {"LoadCase": lc.id}
        assert wire["member_effective_lengths"] is True
        assert wire["participation_threshold"] == 0.1

    def test_add_buckling_analysis_still_validates_at_author_time(self):
        """A bad request fails here, not three minutes into a solve."""
        m = _beam()
        with pytest.raises(ValueError, match="reference"):
            m.add_buckling_analysis(num_modes=2)

    def test_add_modal_analysis_attaches_and_returns(self):
        m = _beam()
        settings = m.add_modal_analysis(num_modes=6, mass_formulation=MassFormulation.CONSISTENT)

        assert isinstance(settings, ModalAnalysisSettings)
        assert m.modal_analysis is settings
        wire = m.to_dict()["analysis"]["modal"]
        assert wire["num_modes"] == 6
        assert wire["mass_formulation"] == "CONSISTENT"

    def test_add_modal_analysis_carries_a_stiffness_reference(self):
        m = _beam()
        lc = m.load_cases[0]
        m.add_modal_analysis(num_modes=2, stiffness_reference=lc, include_geometric_stiffness=True)
        wire = m.to_dict()["analysis"]["modal"]
        assert wire["stiffness_reference"] == {"LoadCase": lc.id}
        assert wire["include_geometric_stiffness"] is True

    def test_the_analysis_view_delegates(self):
        m = _beam()
        lc = m.load_cases[0]
        settings = m.analysis.add_buckling_analysis(reference=lc, num_modes=2)
        assert m.buckling_analysis is settings
