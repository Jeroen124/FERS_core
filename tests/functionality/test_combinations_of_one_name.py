"""Two load combinations of one name: each keeps its results, and a check reads both."""

import pytest

from fers_core import LimitState, LoadCombination
from fers_core.builders import create_beam
from fers_core.unity_checks import ec3_steel_check


@pytest.mark.parametrize("factors", [(0.2, 1.5), (1.5, 0.2)])
def test_a_check_reads_both(factors):
    model = create_beam(6.0, "IPE300", udl=20e3)
    case = model.load_cases[0]
    for factor in factors:
        # Without a name, each is "Load Combination".
        combination = LoadCombination(load_cases_factors={case: factor}, limit_state=LimitState.ULS)
        model.add_load_combination(combination)
    model.add_unity_check(ec3_steel_check("steel", "Bending", include_ltb=False))
    model.run_analysis()

    bundle = model.resultsbundle
    assert list(bundle.loadcombinations) == ["Load Combination", "Load Combination (2)"]
    for factor, results in zip(factors, bundle.loadcombinations.values()):
        reaction = sum(r.nodal_forces.fy for r in results.reaction_nodes.values())
        assert reaction == pytest.approx(factor * 120e3)
        codes = [warning["code"] for warning in results.errors_and_warnings["warnings"]]
        assert codes == ["result_sets_renamed"]
    # 1.5 · 20 kN/m · (6 m)² / 8 = 135 kNm on W_pl,y · f_y = 628.4 cm³ · 235 MPa.
    assert bundle.unity_check_results[0]["max_utilization"] == pytest.approx(135e3 / 147.7e3, rel=1e-3)
