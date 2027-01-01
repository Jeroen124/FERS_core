"""Coverage for the ``fers`` command line (fers_core.cli)."""

import json
import shutil
import subprocess
import sys

import pytest

from fers_core import (
    FERS,
    AnalysisOrder,
    Material,
    Member,
    MemberSet,
    NodalLoad,
    NodalSupport,
    Node,
    Section,
    SolidBody,
    SolidLoad,
    SolidSupport,
    cli,
)
from fers_core.builders import check_beam, create_beam
from fers_core.unity_checks import all_solids, constant, generic_check, solid_stress, var


@pytest.fixture
def beam_file(tmp_path):
    path = tmp_path / "beam.json"
    create_beam(5.0, "IPE180", udl=5000.0).save_to_json(str(path), indent=2)
    return path


@pytest.fixture
def broken_file(beam_file, tmp_path):
    document = json.loads(beam_file.read_text(encoding="utf-8"))
    document["analysis"]["options"]["order"] = "QUADRATIC"
    path = tmp_path / "broken.json"
    path.write_text(json.dumps(document), encoding="utf-8")
    return path


def _run(capsys, argv):
    code = cli.main(argv)
    out, err = capsys.readouterr()
    return code, out, err


def test_version_names_both_packages(capsys):
    code, out, _ = _run(capsys, ["version"])
    assert code == cli.EXIT_OK
    assert out.startswith("FERS ") and "fers_calculations" in out


def test_solve_streams_the_results_to_a_file_and_prints_one_line(beam_file, tmp_path, capsys):
    out_path = tmp_path / "results.json"
    code, out, _ = _run(capsys, ["solve", str(beam_file), "--out", str(out_path)])
    assert code == cli.EXIT_OK
    assert out.count("\n") == 1
    assert out.startswith("solved: 1 load case, 0 combinations")
    document = json.loads(out_path.read_text(encoding="utf-8"))
    assert document["results"]["loadcases"]


def test_solve_defaults_to_a_results_file_beside_the_model(beam_file, capsys):
    code, out, _ = _run(capsys, ["solve", str(beam_file)])
    assert code == cli.EXIT_OK
    assert (beam_file.parent / "beam_results.json").is_file()


def test_solve_json_summary_is_pure_json(beam_file, tmp_path, capsys):
    code, out, _ = _run(capsys, ["solve", str(beam_file), "--out", str(tmp_path / "r.json"), "--json"])
    assert code == cli.EXIT_OK
    summary = json.loads(out)
    assert summary["ok"] is True
    assert summary["load_cases"] == 1
    assert summary["solve_failures"] == 0 and summary["load_case_failures"] == 0


def test_solve_refuses_a_missing_file_and_invalid_json(tmp_path, capsys):
    code, _, err = _run(capsys, ["solve", str(tmp_path / "missing.json")])
    assert code == cli.EXIT_INPUT and "no such file" in err
    not_json = tmp_path / "not.json"
    not_json.write_text("{", encoding="utf-8")
    code, _, _ = _run(capsys, ["solve", str(not_json)])
    assert code == cli.EXIT_INPUT


def test_solve_reports_an_engine_refusal_with_its_message(broken_file, capsys):
    code, _, err = _run(capsys, ["solve", str(broken_file)])
    assert code == cli.EXIT_ENGINE
    assert "QUADRATIC" in err


def test_solve_over_the_free_cap_without_a_key_is_a_licence_exit(tmp_path, capsys, monkeypatch):
    monkeypatch.delenv("FERS_API_KEY", raising=False)
    model = FERS()
    model.settings.analysis_options.order = AnalysisOrder.LINEAR
    steel = Material(name="Steel", e_mod=210e9, g_mod=80.769e9, density=7850, yield_stress=235e6)
    section = Section(name="IPE180", material=steel, i_y=1.01e-6, i_z=13.21e-6, j=0.027e-6, area=0.00196)
    nodes = [Node(i * 0.1, 0, 0) for i in range(102)]
    nodes[0].nodal_support = NodalSupport()
    members = [Member(start_node=nodes[i], end_node=nodes[i + 1], section=section) for i in range(101)]
    model.add_member_set(MemberSet(members=members))
    case = model.create_load_case(name="Tip")
    NodalLoad(node=nodes[-1], load_case=case, magnitude=-1000, direction=(0, 1, 0))
    path = tmp_path / "over_cap.json"
    model.save_to_json(str(path))
    code, _, err = _run(capsys, ["solve", str(path)])
    assert code == cli.EXIT_LICENCE
    assert "101" in err


def test_validate_accepts_a_model_and_names_the_failing_field(beam_file, broken_file, capsys):
    code, out, _ = _run(capsys, ["validate", str(beam_file)])
    assert code == cli.EXIT_OK
    assert out.startswith("valid: 9 nodes, 8 members")
    code, _, err = _run(capsys, ["validate", str(broken_file)])
    assert code == cli.EXIT_INPUT
    assert "analysis.options.order" in err


def _with_options(beam_file, tmp_path, name, **options):
    document = json.loads(beam_file.read_text(encoding="utf-8"))
    document["analysis"]["options"].update(options)
    path = tmp_path / name
    path.write_text(json.dumps(document), encoding="utf-8")
    return path


def test_validate_passes_older_spellings_the_engine_reads(beam_file, tmp_path, capsys):
    # FERS Cloud's own templates and older integrations write these.
    path = _with_options(beam_file, tmp_path, "older.json", order="Linear", rigid_strategy="Rigid_Member")
    code, out, _ = _run(capsys, ["validate", str(path)])
    assert code == cli.EXIT_OK
    assert out.startswith("valid: 9 nodes")
    assert '$.analysis.options.order "Linear" (schema: "LINEAR")' in out
    assert '$.analysis.options.rigid_strategy "Rigid_Member" (schema: "RigidMember")' in out
    code, out, _ = _run(capsys, ["validate", str(path), "--strict", "--json"])
    payload = json.loads(out)
    assert code == cli.EXIT_OK and payload["unknown_keys"] == []
    assert {"path": "$.analysis.options.order", "value": "Linear", "schema_value": "LINEAR"} in payload[
        "older_spellings"
    ]
    code, out, _ = _run(capsys, ["validate", str(beam_file), "--json"])
    assert json.loads(out)["older_spellings"] == []


def test_validate_finds_older_spellings_inside_unions_and_lists(beam_file, tmp_path, capsys):
    document = json.loads(beam_file.read_text(encoding="utf-8"))
    document["model"]["nodal_supports"][0]["X"]["condition_type"] = "Positive-only"
    document["analysis"]["seismic"] = {
        "method": "mrsa",
        "num_modes": 3,
        "mass_formulation": "Lumped",
        "mass_sources": [],
        "spectrum_x": {
            "EurocodeParametric": {"ag": 1.0, "ground_type": "B", "q": 1.5, "spectrum_type": "Type1"}
        },
        "directions": ["X"],
        "modal_combination": "Cqc",
        "damping": 0.05,
        "directional_combination": "100_30",
    }
    path = tmp_path / "seismic.json"
    path.write_text(json.dumps(document), encoding="utf-8")
    code, out, _ = _run(capsys, ["validate", str(path), "--json"])
    assert code == cli.EXIT_OK
    found = {o["path"]: o["schema_value"] for o in json.loads(out)["older_spellings"]}
    assert found == {
        "$.model.nodal_supports[0].X.condition_type": "PositiveOnly",
        "$.analysis.seismic.method": "MODAL_RESPONSE_SPECTRUM",
        "$.analysis.seismic.mass_formulation": "LUMPED",
        "$.analysis.seismic.spectrum_x.EurocodeParametric.spectrum_type": "TYPE1",
        "$.analysis.seismic.modal_combination": "CQC",
        "$.analysis.seismic.directional_combination": "PERCENT30",
    }


def test_validate_still_refuses_a_spelling_the_engine_refuses(beam_file, tmp_path, capsys):
    path = _with_options(beam_file, tmp_path, "refused.json", order="Linear", rigid_strategy="RIGID_MEMBER")
    code, _, err = _run(capsys, ["validate", str(path)])
    assert code == cli.EXIT_INPUT
    assert "$.analysis.options.rigid_strategy" in err
    assert "$.analysis.options.order" not in err


def test_schema_lists_definitions_and_prints_one(capsys):
    code, out, _ = _run(capsys, ["schema", "--list"])
    assert code == cli.EXIT_OK
    names = [line.split()[0] for line in out.splitlines() if line.strip()]
    assert names[0] == "FERS" and "Analysis" in names and "Member" in names
    code, out, _ = _run(capsys, ["schema", "Analysis"])
    assert code == cli.EXIT_OK
    assert "options" in json.loads(out)["properties"]
    code, _, err = _run(capsys, ["schema", "NoSuchRoot"])
    assert code == cli.EXIT_INPUT and "NoSuchRoot" in err


def test_schema_writes_the_whole_schema_to_a_file(tmp_path, capsys):
    out_path = tmp_path / "schema.json"
    code, _, _ = _run(capsys, ["schema", "--out", str(out_path)])
    assert code == cli.EXIT_OK
    assert "$defs" in json.loads(out_path.read_text(encoding="utf-8"))


def test_sections_and_materials(capsys):
    code, out, _ = _run(capsys, ["sections", "list", "--series", "IPE"])
    assert code == cli.EXIT_OK and "IPE200" in out.split()
    code, out, _ = _run(capsys, ["sections", "get", "IPE200", "--json"])
    assert code == cli.EXIT_OK
    section = json.loads(out)
    assert section["h"] == pytest.approx(0.2) and section["catalogue"] == "en"
    code, _, _ = _run(capsys, ["sections", "get", "IPE9999"])
    assert code == cli.EXIT_INPUT
    code, out, _ = _run(capsys, ["materials", "list"])
    assert code == cli.EXIT_OK and "S235" in out.splitlines()
    code, out, _ = _run(capsys, ["materials", "get", "S355", "--json"])
    assert code == cli.EXIT_OK and json.loads(out)["yield_stress"] == pytest.approx(355e6)


def test_examples_list_and_show(capsys):
    code, out, _ = _run(capsys, ["examples", "list"])
    assert code == cli.EXIT_OK
    names = out.split()
    assert any(n.startswith("001_") for n in names)
    # The 1xx unity-check examples were hidden with the visual ones until 0.2.0.
    assert any(n.startswith("100_Unity_Check") for n in names)
    numbers = [n[:3] for n in names]
    assert len(numbers) == len(set(numbers)), "every example has its own number, so `run NNN` is unambiguous"
    code, out, _ = _run(capsys, ["examples", "show", "001"])
    assert code == cli.EXIT_OK and "run_analysis" in out
    code, _, _ = _run(capsys, ["examples", "show", "999999"])
    assert code == cli.EXIT_INPUT


def test_check_prints_the_utilization_and_its_json_is_pure(tmp_path, capsys):
    path = tmp_path / "check.json"
    check_beam(6.0, "IPE300", material="S235", support="simply_supported", udl=10000.0).save_to_json(
        str(path)
    )
    solved = tmp_path / "solved.json"
    code, out, _ = _run(capsys, ["check", str(path), "--out", str(solved)])
    assert code == cli.EXIT_OK
    assert out.startswith("ec3: ") and "utilization 0." in out
    assert solved.is_file()
    code, out, _ = _run(capsys, ["check", str(path), "--json"])
    assert code == cli.EXIT_OK
    checks = json.loads(out)["checks"]
    assert checks[0]["check"] == "ec3" and 0 < checks[0]["utilization"] < 1


def test_check_exit_codes_say_why_a_design_does_not_pass(tmp_path, capsys):
    failing = tmp_path / "failing.json"
    check_beam(6.0, "IPE200", udl=30000.0).save_to_json(str(failing))
    code, out, _ = _run(capsys, ["check", str(failing)])
    assert code == cli.EXIT_FAILS and "fail: ec3 utilization" in out
    code, out, _ = _run(capsys, ["check", str(failing), "--json"])
    report = json.loads(out)
    assert report["verdict"] == "fail" and report["exit_code"] == cli.EXIT_FAILS and not report["ok"]

    unchecked = tmp_path / "unchecked.json"
    create_beam(5.0, "IPE180", udl=5000.0).save_to_json(str(unchecked))
    code, out, _ = _run(capsys, ["check", str(unchecked)])
    assert code == cli.EXIT_UNDECIDED and "nothing was checked" in out


def test_check_does_not_pass_a_check_that_read_nothing(tmp_path, capsys):
    path = tmp_path / "loose.json"
    check_beam(6.0, "IPE300", udl=10000.0).save_to_json(str(path))
    document = json.loads(path.read_text(encoding="utf-8"))
    for combination in document["analysis"]["load_combinations"]:
        combination["limit_state"] = None
    path.write_text(json.dumps(document), encoding="utf-8")
    # The engine says why: the ULS check found no ULS combination.
    code, out, _ = _run(capsys, ["check", str(path)])
    assert code == cli.EXIT_UNDECIDED
    assert "ec3 evaluated no rule: no load combination has limit_state ULS" in out


def test_check_does_not_pass_members_a_steel_check_left_out(tmp_path, capsys):
    model = check_beam(4.2, "IPE200", udl=2400.0)
    for member_set in model.member_sets:
        for member in member_set.members:
            m = member.section.material
            m.name, m.e_mod, m.g_mod, m.density, m.yield_stress = "Timber C24", 11.0e9, 0.69e9, 420, 24e6
            m.family = "Timber"
    path = tmp_path / "timber.json"
    model.save_to_json(str(path))
    code, out, _ = _run(capsys, ["check", str(path)])
    assert code == cli.EXIT_UNDECIDED
    assert "did not check 1 entity" in out and "Timber C24 is timber" in out


def _planar_truss_loaded_out_of_plane(path):
    """A pinned triangle in XY under a load with a Z part: it swings about its base."""
    model = FERS()
    steel = Material(name="S235", e_mod=210e9, g_mod=81e9, density=7850, yield_stress=235e6)
    bar = Section(name="Bar", material=steel, i_y=1e-6, i_z=1e-6, j=1e-7, area=1e-3)
    free = {"X": "Free", "Y": "Free", "Z": "Free"}
    pin = NodalSupport(rotation_conditions=free)
    roller = NodalSupport(displacement_conditions={"X": "Free"}, rotation_conditions=free)
    n1, n2, n3 = Node(0, 0, 0, nodal_support=pin), Node(4, 0, 0, nodal_support=roller), Node(2, 2, 0)
    pairs = ((n1, n2), (n2, n3), (n1, n3))
    members = [Member(start_node=p, end_node=q, section=bar, member_type="Truss") for p, q in pairs]
    model.add_member_set(MemberSet(members=members))
    case = model.create_load_case(name="Apex")
    NodalLoad(node=n3, load_case=case, magnitude=10_000.0, direction=(0, -1, 0.1))
    model.settings.analysis_options.order = AnalysisOrder.LINEAR
    model.save_to_json(str(path))


def test_solve_refuses_to_bless_a_mechanism(tmp_path, capsys):
    # Engine 0.2.71 solves this, flags singular_model and returns numbers; before
    # 0.2.0 `fers solve` exited 0 on them.
    path = tmp_path / "mechanism.json"
    _planar_truss_loaded_out_of_plane(path)
    code, out, _ = _run(capsys, ["solve", str(path), "--out", str(tmp_path / "r.json")])
    assert code == cli.EXIT_UNTRUSTWORTHY
    assert "DO NOT USE these results" in out and "mechanism" in out
    code, out, _ = _run(capsys, ["solve", str(path), "--out", str(tmp_path / "r.json"), "--json"])
    summary = json.loads(out)
    assert summary["verdict"] == "untrustworthy" and "singular_model" in summary["error_codes"]


def _slider(path, order):
    """A bar on two supports that leave X free, pushed along X: a mechanism."""
    model = FERS()
    steel = Material(name="S235", e_mod=210e9, g_mod=81e9, density=7850, yield_stress=235e6)
    bar = Section(name="Bar", material=steel, i_y=1e-6, i_z=1e-5, j=1e-7, area=1e-3)
    slider = NodalSupport(displacement_conditions={"X": "Free"})
    a, b = Node(0, 0, 0, nodal_support=slider), Node(4, 0, 0, nodal_support=slider)
    model.add_member_set(MemberSet(members=[Member(start_node=a, end_node=b, section=bar)]))
    case = model.create_load_case(name="Push")
    NodalLoad(node=b, load_case=case, magnitude=1000.0, direction=(1, 0, 0))
    model.settings.analysis_options.order = order
    model.save_to_json(str(path))


def test_solve_says_why_a_second_order_solve_failed(tmp_path, capfd):
    # The failed load case has no result set to carry its error: the reason is
    # in load_case_failures. capfd, not capsys: a panic inside the engine writes
    # to the process's stderr, which engines before 0.2.75 did here.
    path = tmp_path / "slider.json"
    _slider(path, AnalysisOrder.NONLINEAR)
    code = cli.main(["solve", str(path), "--out", str(tmp_path / "r.json")])
    out, err = capfd.readouterr()
    assert code == cli.EXIT_UNTRUSTWORTHY
    assert "1 recorded failure" in out
    assert "DO NOT USE these results: LC 1 second-order error: Singular stiffness operator" in out
    assert err == ""


def test_the_reason_falls_back_to_a_recorded_failure():
    failure = {"load_case_id": 1, "name": "Push", "error": "Singular stiffness operator"}
    summary = cli._assess({"loadcases": {}, "load_case_failures": [failure]})
    assert summary["first_error"] == "Singular stiffness operator"
    assert cli._untrustworthy(summary) == ["1 recorded failure"]
    assert cli._do_not_use_detail(summary) == ": Singular stiffness operator"


def test_a_count_of_one_is_singular(tmp_path, capsys):
    path = tmp_path / "check.json"
    check_beam(6.0, "IPE300", material="S235", support="simply_supported", udl=10000.0).save_to_json(
        str(path)
    )
    code, out, _ = _run(capsys, ["solve", str(path), "--out", str(tmp_path / "r.json")])
    assert code == cli.EXIT_OK
    assert out.startswith("solved: 1 load case, 1 combination, 1 unity check in ")


def test_check_names_the_governing_member_and_combination(tmp_path, capsys):
    path = tmp_path / "check.json"
    check_beam(6.0, "IPE300", material="S235", support="simply_supported", udl=10000.0).save_to_json(
        str(path)
    )
    code, out, _ = _run(capsys, ["check", str(path)])
    assert code == cli.EXIT_OK
    assert ", governing member " in out
    assert '(Beam, IPE300) in "ULS" (combination ' in out
    code, out, _ = _run(capsys, ["check", str(path), "--json"])
    row = json.loads(out)["checks"][0]
    assert row["governing_entity_type"] == "Member"
    assert isinstance(row["governing_entity"], int)
    assert row["governing_entity_label"] == "Beam, IPE300"
    assert row["governing_combination_name"] == "ULS"


def test_validate_and_check_name_a_solid_part(tmp_path, capsys):
    steel = Material(name="S355", e_mod=210e9, g_mod=210e9 / 2.6, density=7850, yield_stress=355e6)
    model = FERS()
    bar = SolidBody.from_outline([(0, 0), (0.1, 0), (0.1, 0.02), (0, 0.02)], 0.01, steel, name="tie")
    bar.add_support(SolidSupport.fixed([6]))
    model.add_solid_body(bar)
    pull = model.create_load_case("Pull")
    SolidLoad.pressure(pull, bar, [4], -100e6)
    model.create_load_combination("ULS", {pull: 1.5}, limit_state="ULS")
    variables = [var("s", solid_stress(exclude_singularities=True)), var("limit", constant(355e6))]
    model.add_unity_check(
        generic_check(
            "stress", "Von Mises", variables=variables, demand="s", capacity="limit", applies_to=all_solids()
        )
    )
    path = tmp_path / "tie.json"
    model.save_to_json(str(path))
    code, out, _ = _run(capsys, ["validate", str(path)])
    assert code == cli.EXIT_OK
    assert out.startswith("valid: 0 nodes, 0 members, 0 plates, 1 solid, 1 load case, 1 combination")
    code, out, _ = _run(capsys, ["check", str(path)])
    assert code == cli.EXIT_OK
    assert ', governing solid body 1 (tie) in "ULS" (combination 1)' in out


def _self_weight_in_no_combination(path):
    """Self-weight on, no case for it, and a combination of the beam's load alone."""
    model = create_beam(5.0, "IPE180", udl=5000.0)
    model.settings.analysis_options.enable_self_weight = True
    model.create_load_combination("ULS", {model.load_cases[0]: 1.5}, limit_state="ULS")
    model.save_to_json(str(path))


def test_solve_flags_self_weight_that_reaches_no_combination(tmp_path, capsys):
    # The engine solves the file as it is and warns on the combination; the
    # numbers leave the self-weight out, so `fers solve` will not bless them.
    path = tmp_path / "bare.json"
    _self_weight_in_no_combination(path)
    code, out, _ = _run(capsys, ["solve", str(path), "--out", str(tmp_path / "r.json")])
    assert code == cli.EXIT_UNTRUSTWORTHY
    assert "1 warning (self_weight_not_in_combinations)" in out
    assert "DO NOT USE these results: Self-weight is enabled" in out
    code, out, _ = _run(capsys, ["solve", str(path), "--out", str(tmp_path / "r.json"), "--json"])
    summary = json.loads(out)
    assert summary["verdict"] == "untrustworthy"
    assert summary["warning_codes"] == ["self_weight_not_in_combinations"]


def test_solve_counts_the_warnings_of_the_seismic_analysis(tmp_path, capsys):
    # Two masses on a cantilever: its first mode takes too little of them.
    model = FERS()
    steel = Material(name="S235", e_mod=210e9, g_mod=81e9, density=7850, yield_stress=235e6)
    bar = Section(name="Bar", material=steel, i_y=1e-5, i_z=1e-5, j=1e-7, area=1e-3)
    nodes = [Node(0, 0, 0, nodal_support=NodalSupport()), Node(0, 4, 0), Node(0, 8, 0)]
    members = [Member(start_node=a, end_node=b, section=bar) for a, b in zip(nodes, nodes[1:])]
    model.add_member_set(MemberSet(members=members))
    masses = model.create_load_case(name="G")
    for node in nodes[1:]:
        NodalLoad(node=node, load_case=masses, magnitude=50_000.0, direction=(0, -1, 0))
    path = tmp_path / "shaken.json"
    model.save_to_json(str(path))
    document = json.loads(path.read_text(encoding="utf-8"))
    document["analysis"]["seismic"] = {
        "method": "MODAL_RESPONSE_SPECTRUM",
        "num_modes": 1,
        "directions": ["X"],
        "mass_sources": [{"load_case_id": masses.id, "psi": 1.0}],
        "spectrum_x": {"CustomPoints": {"points": [[0.0, 1.0], [10.0, 1.0]]}},
    }
    path.write_text(json.dumps(document), encoding="utf-8")
    code, out, _ = _run(capsys, ["solve", str(path), "--out", str(tmp_path / "r.json")])
    assert code == cli.EXIT_OK
    assert "1 warning (seismic_too_few_modes)" in out


def test_a_seismic_warning_that_a_result_set_carries_too_counts_once():
    both = {"code": "seismic_load_dropped", "message": "A load has no mass."}
    few = {"code": "seismic_too_few_modes", "message": "Raise num_modes."}
    summary = cli._assess(
        {
            "loadcases": {"G": {"errors_and_warnings": {"warnings": [both]}}},
            "seismic": {"warnings": [both, few]},
        }
    )
    assert summary["warnings"] == 2
    assert summary["warning_codes"] == ["seismic_load_dropped", "seismic_too_few_modes"]
    assert cli._untrustworthy(summary) == []


def _braced_column_in_an_earthquake(path, brace_ends_above_its_foot):
    model = FERS()
    steel = Material(name="S235", e_mod=210e9, g_mod=81e9, density=7850, yield_stress=235e6)
    column = Section(name="Column", material=steel, i_y=3.9e-6, i_z=3.9e-6, j=8e-8, area=3.1e-3)
    brace = Section(name="Brace", material=steel, i_y=1e-6, i_z=1e-6, j=5e-8, area=2.4e-3)
    ball = NodalSupport(rotation_conditions={"X": "Free", "Y": "Free", "Z": "Free"})
    foot, top = Node(0, 0, 0, nodal_support=NodalSupport()), Node(0, 4, 0)
    beside = Node(3, 0, 0, nodal_support=ball)
    offset = (0, brace_ends_above_its_foot, 0)
    members = [
        Member(start_node=foot, end_node=top, section=column),
        Member(start_node=beside, end_node=top, section=brace, member_type="TRUSS", start_offset=offset),
    ]
    model.add_member_set(MemberSet(members=members))
    weight = model.create_load_case(name="G")
    NodalLoad(node=top, load_case=weight, magnitude=11_000.0, direction=(0, -1, 0))
    model.save_to_json(str(path))
    document = json.loads(path.read_text(encoding="utf-8"))
    document["analysis"]["seismic"] = {
        "method": "LATERAL_FORCE",
        "directions": ["X"],
        "num_modes": 3,
        "mass_sources": [{"load_case_id": weight.id, "psi": 1.0}],
        "spectrum_x": {"CustomPoints": {"points": [[0.0, 1.0], [10.0, 1.0]]}},
    }
    path.write_text(json.dumps(document), encoding="utf-8")


def test_an_error_on_a_seismic_result_alone_stops_the_solve_from_being_used(tmp_path, capsys):
    """The ball foot of the brace turns, so its force along X is none, however sound the load case is."""
    path, out_path = tmp_path / "braced.json", str(tmp_path / "r.json")
    _braced_column_in_an_earthquake(path, 0.3)
    code, out, _ = _run(capsys, ["solve", str(path), "--out", out_path])
    assert code == cli.EXIT_UNTRUSTWORTHY
    assert "1 error" in out and "warning" not in out
    assert "DO NOT USE the seismic results: The reactions do not carry the load" in out
    assert "'Seismic lateral X'" in out
    code, out, _ = _run(capsys, ["solve", str(path), "--out", out_path, "--json"])
    summary = json.loads(out)
    assert summary["reasons"] == ["1 solver error (reactions_miss_load)"]

    _braced_column_in_an_earthquake(path, 0.0)
    code, out, _ = _run(capsys, ["solve", str(path), "--out", out_path])
    assert code == cli.EXIT_OK and "DO NOT USE" not in out


def test_errors_on_load_cases_and_on_seismic_results_condemn_them_all():
    lost = {"code": "reactions_miss_load", "message": "Nothing takes the moment along X."}
    loose = {"code": "singular_model", "message": "Node 3 moves."}
    along_x = {"errors_and_warnings": {"errors": [lost]}}
    results = {
        "loadcases": {"G": {"errors_and_warnings": {"errors": [loose]}}},
        "seismic": {
            "lateral_force": {"per_direction": [{"combined": along_x}], "combined": along_x},
            "warnings": [lost],
        },
    }
    summary = cli._assess(results)
    assert (summary["errors"], summary["seismic_errors"], summary["warnings"]) == (2, 1, 0)
    assert cli._not_to_use(summary) == "these results"
    del results["loadcases"]
    assert cli._not_to_use(cli._assess(results)) == "the seismic results"


def test_validate_and_check_refuse_self_weight_that_reaches_no_combination(tmp_path, capsys):
    path = tmp_path / "bare.json"
    _self_weight_in_no_combination(path)
    for command in ("validate", "check"):
        code, _, err = _run(capsys, [command, str(path)])
        assert code == cli.EXIT_INPUT, command
        assert "no load combination includes" in err, command


def test_a_refused_solve_token_is_a_licence_error(beam_file, tmp_path, capsys, monkeypatch):
    # A valid token needs FERS Cloud's private key; the engine's own tests sign
    # with a test key. Here: a refusal reaches the caller as a licence failure.
    monkeypatch.delenv("FERS_API_KEY", raising=False)
    out = str(tmp_path / "r.json")
    code, _, err = _run(capsys, ["solve", str(beam_file), "--out", out, "--solve-token", "not.a.token"])
    assert code == cli.EXIT_LICENCE and "solve token" in err
    monkeypatch.setenv("FERS_SOLVE_TOKEN", "not.a.token")
    code, _, err = _run(capsys, ["check", str(beam_file)])
    assert code == cli.EXIT_LICENCE and "solve token" in err


def test_validate_names_keys_the_engine_would_ignore(beam_file, tmp_path, capsys):
    document = json.loads(beam_file.read_text(encoding="utf-8"))
    document["analysis"]["options"]["ordr"] = "LINEAR"
    document["model"]["members"][0]["rotation_angel"] = 90
    path = tmp_path / "typos.json"
    path.write_text(json.dumps(document), encoding="utf-8")
    code, out, _ = _run(capsys, ["validate", str(path)])
    assert code == cli.EXIT_OK
    assert "$.analysis.options.ordr" in out and "$.model.members[0].rotation_angel" in out
    code, out, _ = _run(capsys, ["validate", str(path), "--strict", "--json"])
    assert code == cli.EXIT_INPUT and len(json.loads(out)["unknown_keys"]) == 2
    code, out, _ = _run(capsys, ["validate", str(beam_file), "--strict"])
    assert code == cli.EXIT_OK and "unknown" not in out


def test_a_model_with_older_buckling_curves_says_so_once(tmp_path, capsys):
    # What FERS 0.2.118 saved: a tube on curve a in lateral-torsional buckling, not d.
    document = check_beam(4.0, "RHS 400x200x10", material="S355", udl=10000.0).to_dict()
    document["model"]["sections"][0]["ec3"]["buckling_curve_lt"] = "A"
    path, solved = tmp_path / "saved.json", tmp_path / "saved_results.json"
    path.write_text(json.dumps(document), encoding="utf-8")
    note = "buckling curves of FERS before 0.2.119: RHS 400x200x10."
    report = ["report", str(solved), "--out", str(tmp_path / "report.html")]
    for command in (["solve", str(path)], ["check", str(path)], ["validate", str(path)], report):
        code, out, err = _run(capsys, [*command, "--json"])
        assert code == cli.EXIT_OK and err.count(note) == 1
        assert [note in said for said in json.loads(out)["notes"]] == [True]
    # A second file with the same section says it too, and the warning is at the caller's line.
    for name in ("hall_a.json", "hall_b.json"):
        file = tmp_path / name
        file.write_text(json.dumps(document), encoding="utf-8")
        for load in (FERS.from_json, FERS().run_analysis_from_file):
            with pytest.warns(UserWarning, match=name) as said:
                load(str(file))
            assert [w.filename for w in said] == [__file__]


def test_check_refuses_a_key_the_engine_would_ignore(tmp_path, capsys):
    document = check_beam(6.0, "IPE300", material="S235", udl=10000.0).to_dict()
    document["analysis"]["options"]["ordre"] = "NONLINEAR"
    path = tmp_path / "typo.json"
    path.write_text(json.dumps(document), encoding="utf-8")
    code, _, err = _run(capsys, ["check", str(path)])
    assert code == cli.EXIT_INPUT and "$.analysis.options.ordre" in err
    code, out, _ = _run(capsys, ["check", str(path), "--json"])
    assert code == cli.EXIT_INPUT and json.loads(out)["ignored_keys"] == ["$.analysis.options.ordre"]


def test_keys_cloud_models_carry_are_not_reported_as_ignored(tmp_path, capsys):
    document = check_beam(6.0, "IPE300", material="S235", udl=10000.0).to_dict()
    for node in document["model"]["nodes"]:
        node["classification"] = ""
    document["settings"]["unit_settings"].update(weightUnit="kg", temperatureUnit="kelvin")
    path = tmp_path / "cloud.json"
    path.write_text(json.dumps(document), encoding="utf-8")
    code, out, _ = _run(capsys, ["validate", str(path), "--strict", "--json"])
    assert code == cli.EXIT_OK and json.loads(out)["unknown_keys"] == []
    code, _, _ = _run(capsys, ["check", str(path)])
    assert code == cli.EXIT_OK


def test_the_engine_s_ignored_fields_warning_means_do_not_use():
    summary = {
        "errors": 0,
        "error_codes": [],
        "not_converged": 0,
        "solve_failures": 0,
        "load_case_failures": 0,
    }
    assert cli._untrustworthy({**summary, "warning_codes": ["ignored_input_fields"]})
    assert not cli._untrustworthy({**summary, "warning_codes": []})


def test_schema_and_sections_list_start_from_an_index(capsys):
    code, out, _ = _run(capsys, ["schema"])
    assert code == cli.EXIT_OK and out.startswith("FERS ") and "`fers schema <name>`" in out
    code, out, _ = _run(capsys, ["sections", "list"])
    assert code == cli.EXIT_OK and "series:" in out.splitlines()[0]
    assert "IPE200" not in out
    code, out, _ = _run(capsys, ["sections", "list", "--json"])
    listing = json.loads(out)
    assert listing["series"]["IPE"] > 0 and listing["count"] == sum(listing["series"].values())
    code, out, _ = _run(capsys, ["sections", "list", "--all"])
    assert "IPE200" in out.split()


@pytest.mark.parametrize(
    "args",
    [["40x40"], ["40 x 40"], ["--contains", "40x40"], ["--json", "40x40"], ["40x40", "--json"]],
)
def test_sections_list_searches_by_size(args, capsys):
    code, out, _ = _run(capsys, ["sections", "list", *args])
    assert code == cli.EXIT_OK
    names = json.loads(out)["sections"] if "--json" in args else out.splitlines()
    assert "SHS 40x40x3" in names and all("40x40" in name for name in names)


def test_sections_list_filters(capsys):
    _, out, _ = _run(capsys, ["sections", "list", "SHS", "40x3"])
    assert out.splitlines() == ["SHS 40x40x3"]
    _, out, _ = _run(capsys, ["sections", "list", "--series", "SHS", "40x40"])
    assert out and all(name.startswith("SHS 40x40x") for name in out.splitlines())
    _, out, _ = _run(capsys, ["sections", "list", "SHS 40x40"])
    assert "SHS 40x40x2.5" in out.splitlines()
    _, out, _ = _run(capsys, ["sections", "list", "6x4"])
    assert "HSS6X4X1/4" in out.splitlines() and "HSS16X4" not in out
    code, out, err = _run(capsys, ["sections", "list", "41x41"])
    assert code == cli.EXIT_OK and out == "" and "no section name" in err


def test_sections_alone_lists_the_series(capsys):
    code, out, _ = _run(capsys, ["sections"])
    assert code == cli.EXIT_OK and "series:" in out.splitlines()[0]


def test_sections_get_takes_a_square_tube_by_one_side(capsys):
    for name in (["SHS 40x3"], ["SHS", "40x40x3"], ["shs40x3"]):
        code, out, _ = _run(capsys, ["sections", "get", *name, "--json"])
        assert code == cli.EXIT_OK and json.loads(out)["name"] == "SHS 40x40x3"
    code, _, err = _run(capsys, ["sections", "get", "40x40x3"])
    assert code == cli.EXIT_INPUT and "SHS 40x40x3" in err
    code, _, err = _run(capsys, ["sections", "get", "SHS 40x3.2"])
    assert code == cli.EXIT_INPUT and "SHS 40x40x3" in err
    _, _, err = _run(capsys, ["sections", "get", "HEA 201"])
    assert "Closest: HEA200." in err
    _, _, err = _run(capsys, ["sections", "get", "IPE9999"])
    assert "Series: IPE, HEA" in err


def test_report_renders_html_from_a_solved_document(tmp_path, capsys):
    path = tmp_path / "check.json"
    check_beam(6.0, "IPE300", material="S235", support="simply_supported", udl=10000.0).save_to_json(
        str(path)
    )
    solved = tmp_path / "solved.json"
    assert cli.main(["check", str(path), "--out", str(solved)]) == cli.EXIT_OK
    capsys.readouterr()
    html = tmp_path / "report.html"
    code, out, _ = _run(capsys, ["report", str(solved), "--out", str(html)])
    assert code == cli.EXIT_OK
    assert html.stat().st_size > 0 and "<" in html.read_text(encoding="utf-8")


def test_report_refuses_a_document_without_checks(beam_file, tmp_path, capsys):
    results = tmp_path / "results.json"
    assert cli.main(["solve", str(beam_file), "--out", str(results)]) == cli.EXIT_OK
    capsys.readouterr()
    code, _, err = _run(capsys, ["report", str(results), "--out", str(tmp_path / "r.html")])
    assert code == cli.EXIT_INPUT and "unity checks" in err


def test_skill_prints_and_installs_the_skill_file(tmp_path, capsys):
    code, out, _ = _run(capsys, ["skill"])
    assert code == cli.EXIT_OK and out.startswith("---\nname: fers")
    code, out, _ = _run(capsys, ["skill", "--path"])
    assert code == cli.EXIT_OK and out.strip().endswith("SKILL.md")
    code, out, _ = _run(capsys, ["skill", "--install", str(tmp_path)])
    assert code == cli.EXIT_OK
    installed = tmp_path / ".claude" / "skills" / "fers"
    assert (installed / "SKILL.md").read_text(encoding="utf-8").startswith("---\nname: fers")
    assert (installed / "reference" / "api.md").is_file(), "SKILL.md points at reference/api.md"


def test_skill_zips_the_folder_for_upload(tmp_path, capsys):
    import zipfile

    archive = tmp_path / "fers-skill.zip"
    code, _, _ = _run(capsys, ["skill", "--zip", str(archive)])
    assert code == cli.EXIT_OK
    names = zipfile.ZipFile(archive).namelist()
    assert "fers/SKILL.md" in names and "fers/reference/api.md" in names
    assert all(name.startswith("fers/") for name in names)


def test_doctor_offline_reports_versions(capsys, monkeypatch):
    monkeypatch.delenv("FERS_API_KEY", raising=False)
    code, out, _ = _run(capsys, ["doctor", "--offline", "--json"])
    assert code == cli.EXIT_OK
    report = json.loads(out)
    assert report["engine"] and report["api_key"].startswith("not set")
    assert "licence" not in report


@pytest.mark.parametrize(
    "reply, plan",
    [
        ({"is_premium": True, "plan": "enterprise"}, "enterprise"),
        ({"is_premium": True}, "premium"),
        ({"is_premium": False}, "free"),
    ],
)
def test_doctor_names_the_plan_or_falls_back_to_is_premium(reply, plan, capsys, monkeypatch):
    import io
    import urllib.request

    body = json.dumps(reply).encode()
    monkeypatch.setattr(urllib.request, "urlopen", lambda request, timeout: io.BytesIO(body))
    monkeypatch.setenv("FERS_API_KEY", "test-key")
    code, out, _ = _run(capsys, ["doctor"])
    assert code == cli.EXIT_OK
    assert f"({plan})" in out


def test_module_runs_as_a_subprocess():
    completed = subprocess.run(
        [sys.executable, "-m", "fers_core.cli", "version"], capture_output=True, text=True, encoding="utf-8"
    )
    assert completed.returncode == 0
    assert completed.stdout.startswith("FERS ")


def test_console_script_is_on_the_path():
    script = shutil.which("fers")
    if script is None:
        pytest.skip("the package is not installed with its entry point in this environment")
    completed = subprocess.run([script, "version"], capture_output=True, text=True, encoding="utf-8")
    assert completed.returncode == 0 and completed.stdout.startswith("FERS ")


def test_sections_show_is_get_and_reads_the_cloud_grade_spelling(capsys):
    code, out, _ = _run(capsys, ["sections", "get", "IPE300", "--material", "S355", "--json"])
    assert code == cli.EXIT_OK
    for args in (["sections", "show", "IPE300", "--json"], ["sections", "get", "IPE300", "--json"]):
        args += ["--material", "steel_S355"]
        code, shown, _ = _run(capsys, args)
        assert code == cli.EXIT_OK and json.loads(shown) == json.loads(out)
