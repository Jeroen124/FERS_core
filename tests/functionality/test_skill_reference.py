"""The skill's API reference runs as written: agents copy these blocks verbatim."""

import re
from pathlib import Path

import pytest

import fers_core

SKILL = Path(fers_core.__file__).parent / "skills" / "fers"
REFERENCE = SKILL / "reference" / "api.md"


def test_every_python_block_in_the_reference_runs(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    blocks = re.findall(r"```python\n(.*?)```", REFERENCE.read_text(encoding="utf-8"), re.S)
    assert len(blocks) >= 4
    namespace: dict = {}
    for block in blocks:
        # A block without imports continues the one before it.
        if block.lstrip().startswith(("from ", "import ")):
            namespace = {}
        exec(compile(block, str(REFERENCE), "exec"), namespace)
    out = capsys.readouterr().out
    assert out.count("EC3 ") == 3 and "sway" in out
    assert (tmp_path / "model.json").is_file()
    before, after = map(float, re.search(r"over b: (\S+) and (\S+) kNm", out).groups())
    three_moment = float(re.search(r"three-moment equation: (\S+) kNm", out).group(1))
    assert before == -three_moment and after == three_moment
    lengths = [float(x) for x in re.findall(r"L_cr member 1 about_[yz]: (\S+) m", out)]
    assert len(lengths) == 4 and all(abs(x / 4.0 - 1) < 0.005 for x in lengths)
    # The buckling and slab blocks print their closed forms beside FERS's number.
    alphas = re.findall(r"alpha_cr .+: ([\d.]+), Euler ([\d.]+)", out)
    assert len(alphas) == 2
    for got, euler in alphas:
        assert abs(float(got) / float(euler) - 1) < 0.005
    ((slab, navier),) = re.findall(r"slab centre ([\d.]+) mm, Navier ([\d.]+) mm", out)
    assert abs(float(slab) / float(navier) - 1) < 0.015


def test_the_joint_page_runs_and_its_stiffness_eases_the_corner(capsys):
    (block,) = re.findall(r"```python\n(.*?)```", (REFERENCE.parent / "joints.md").read_text("utf-8"), re.S)
    exec(compile(block, "joints.md", "exec"), {})
    out = capsys.readouterr().out
    rigid = float(re.search(r"^Green (\S+)", out).group(1))
    assert float(re.search(r"with its stiffness: (\S+)", out).group(1)) < rigid < 1


def test_the_solids_page_runs_within_the_free_cap(capsys):
    (block,) = re.findall(r"```python\n(.*?)```", (REFERENCE.parent / "solids.md").read_text("utf-8"), re.S)
    exec(compile(block, "solids.md", "exec"), {})
    out = capsys.readouterr().out
    assert int(re.search(r"(\d+) elements", out).group(1)) < 1_000
    # Three times what the section beside the hole gives, as the page says.
    peak = float(re.search(r"in the hole (\d+) MPa", out).group(1))
    assert 2.9 < peak / (60e3 / (34 * 20)) < 3.4
    assert "brought by the foot: -60000 N" in out
    assert float(re.search(r"utilization (\S+)", out).group(1)) == pytest.approx(peak / 355, abs=0.006)


def test_the_reference_fits_one_command_output():
    # Agents read it with one `cat`, which their shell cuts at 30,000 characters.
    assert len(REFERENCE.read_text(encoding="utf-8")) < 28_000


def test_the_skill_names_only_member_forces_that_exist():
    text = (SKILL / "SKILL.md").read_text(encoding="utf-8")
    names = set(re.findall(r"`(local_\w+)`", text))
    assert {"local_start_forces", "local_end_forces"} <= names
    assert all(hasattr(fers_core.MemberResult(), name) for name in names)


def test_the_skill_points_only_at_files_it_ships():
    text = (SKILL / "SKILL.md").read_text(encoding="utf-8")
    for path in re.findall(r"`(reference/[\w./-]+)`", text):
        assert (SKILL / path).is_file(), path


def test_a_plate_in_one_piece_loads_the_members_as_the_routine_says():
    """0.375, 1.25, 0.375 bay; a SurfaceLoad gives that with `continuous`, else half a bay a side."""
    from fers_core import Material, Member, Node, NodalSupport, Plate, Section, SurfaceLoad

    def pin():
        return NodalSupport(rotation_conditions={"X": "Free", "Y": "Free", "Z": "Free"})

    def shares(with_plate, continuous=False):
        model = fers_core.FERS()
        model.settings.analysis_options.order = fers_core.AnalysisOrder.LINEAR
        stiff = Material("stiff", e_mod=2.1e14, g_mod=8.1e13, density=7850, yield_stress=235e6)
        deck = Material("deck", e_mod=1.1e10, g_mod=5.5e9, density=500, yield_stress=2e7)
        section = Section.from_name("IPE200", stiff)
        nodes = {
            (i, k): Node(i / 6, 0, k / 4, nodal_support=pin() if i % 6 == 0 and k in (0, 8) else None)
            for i in range(13)
            for k in range(9)
            if with_plate or i % 6 == 0
        }
        for i in (0, 6, 12):
            members = [
                Member(start_node=nodes[i, k], end_node=nodes[i, k + 1], section=section) for k in range(8)
            ]
            model.add_member_set(fers_core.MemberSet(members=members))
        if with_plate:
            for i in range(12):
                for k in range(8):
                    ring = [nodes[i, k], nodes[i + 1, k], nodes[i + 1, k + 1], nodes[i, k + 1]]
                    model.add_plate(Plate(ring, deck, 0.03, theory="Kirchhoff", local_x_direction=(1, 0, 0)))
        case = model.create_load_case(name="q")
        corners = [(0, 0, 0), (2, 0, 0), (2, 0, 2), (0, 0, 2)]
        along = None if with_plate else (0, 0, 1)
        SurfaceLoad(case, corners, 1000.0, distribution_direction=along, continuous=continuous)
        model.run_analysis()
        reactions = model.resultsbundle.loadcases["q"].reaction_nodes
        return [
            sum(reactions[str(nodes[i, k].id)].nodal_forces.fy for k in (0, 8)) / 2000.0 for i in (0, 6, 12)
        ]

    assert shares(True) == pytest.approx([0.375, 1.25, 0.375], abs=0.01)
    assert shares(False) == pytest.approx([0.5, 1.0, 0.5], abs=0.01)
    assert shares(False, continuous=True) == pytest.approx([0.375, 1.25, 0.375], abs=0.01)


REPO = Path(__file__).resolve().parents[2]
PLUGIN = REPO / "plugins" / "fers"


def _files(folder: Path) -> dict[str, bytes]:
    return {
        p.relative_to(folder).as_posix(): p.read_bytes()
        for p in folder.rglob("*")
        if p.is_file() and "__pycache__" not in p.parts
    }


def test_the_plugin_ships_the_packaged_skill():
    # An installer fetches the plugin folder alone, so it carries a copy.
    assert _files(PLUGIN / "skills" / "fers") == _files(SKILL), (
        "plugins/fers/skills/fers differs from fers_core/skills/fers: copy the package's skill over it"
    )


def test_the_plugin_is_versioned_with_the_sdk():
    import json
    import tomllib

    plugin = json.loads((PLUGIN / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
    project = tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    assert plugin["version"] == project["version"]
    # The directory takes an MCP server that runs on the user's computer only from a
    # Verified organization, so the plugin carries the hosted connector, not npx.
    mcp = json.loads((PLUGIN / ".mcp.json").read_text(encoding="utf-8"))
    assert mcp["mcpServers"] == {"fers": {"type": "http", "url": "https://ferscloud.com/api/mcp"}}


def test_the_checker_agent_can_only_read():
    # The plugin's README says it runs no code; with other tools it could also
    # ask FERS for the number it is there to check.
    text = (PLUGIN / "agents" / "checker.md").read_text(encoding="utf-8")
    front = text.split("---")[1]
    assert "name: checker" in front
    assert re.search(r"^tools: Read$", front, re.M)


def test_the_portal_frame_is_held_in_its_plane(tmp_path, monkeypatch):
    # Agents copy it and switch to second order, which refuses a frame that can buckle sideways.
    monkeypatch.chdir(tmp_path)
    blocks = re.findall(r"```python\n(.*?)```", REFERENCE.read_text(encoding="utf-8"), re.S)
    (portal,) = [block for block in blocks if "portal" not in block and "girder" in block]
    namespace: dict = {}
    exec(compile(portal, str(REFERENCE), "exec"), namespace)
    model = namespace["model"]
    assert model._free_out_of_plane("XY") == []

    model.settings.analysis_options.order = fers_core.AnalysisOrder.NONLINEAR
    model.run_analysis()
    for result in model.resultsbundle.loadcombinations.values():
        assert result.errors_and_warnings.errors == []


def test_the_result_check_the_skill_names_runs_as_written():
    text = (SKILL / "SKILL.md").read_text(encoding="utf-8")
    assert "`errors_and_warnings.errors`" in text and "`solver_diagnostics.converged`" in text
    model = fers_core.check_beam(6.0, "IPE300", udl=10_000.0)
    model.run_analysis()
    result = model.resultsbundle.loadcombinations["ULS"]
    assert result.errors_and_warnings.errors == []
    assert result.solver_diagnostics.converged is True
