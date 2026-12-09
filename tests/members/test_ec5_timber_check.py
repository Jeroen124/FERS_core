"""The EN 1995-1-1 timber check from Python: the builder, the new input fields, and a joist."""

import pytest

from fers_core import (
    DistributedLoad,
    LoadCase,
    Material,
    MaterialLibrary,
    Section,
    TimberProperties,
    create_beam,
)
from fers_core.unity_checks import ec5_timber_check


def test_builder_writes_the_engines_spec():
    check = ec5_timber_check(
        "ec5", "EN 1995-1-1", service_class=2, gamma_m=1.25, load_level="CompressionEdge"
    )
    spec = check["spec"]["Ec5Timber"]
    assert spec["service_class"] == 2
    assert spec["gamma_m"] == 1.25
    assert spec["load_level"] == "CompressionEdge"
    assert "k_def" not in spec
    # No limit state: one check reads ULS and SLS combinations.
    assert "limit_state" not in check


def test_builder_refuses_what_the_engine_would():
    with pytest.raises(ValueError):
        ec5_timber_check("ec5", "EN 1995-1-1", service_class=1, load_level="Top")


def test_timber_properties_round_trip():
    m = Material("Glulam GL30c", 13.0e9, 0.65e9, 430, 30e6, family="Timber", timber=TimberProperties("GL30c"))
    d = m.to_dict()
    assert d["timber"] == {"strength_class": "GL30c"}
    assert Material.from_dict(d).timber.strength_class == "GL30c"
    given = TimberProperties(product="SolidHardwood", f_m_k=30e6, rho_k=530.0)
    assert TimberProperties.from_dict(given.to_dict()).to_dict() == given.to_dict()
    with pytest.raises(ValueError):
        TimberProperties(product="Plywood")


def test_presets_name_their_class():
    assert MaterialLibrary.timber_C24().timber.strength_class == "C24"
    assert MaterialLibrary.glulam_GL28h().timber.strength_class == "GL28h"
    assert "timber" not in MaterialLibrary.S355().to_dict()


def test_load_case_duration_and_psi_2():
    lc = LoadCase("Q", load_duration="mediumterm", psi_2=0.3)
    assert lc.load_duration == "MediumTerm"
    d = lc.to_dict()
    assert (d["load_duration"], d["psi_2"]) == ("MediumTerm", 0.3)
    back = LoadCase.from_dict(d)
    assert (back.load_duration, back.psi_2) == ("MediumTerm", 0.3)
    assert "load_duration" not in LoadCase("G").to_dict()
    with pytest.raises(ValueError):
        LoadCase("W", load_duration="Weekly")
    with pytest.raises(ValueError):
        LoadCase("W", psi_2=1.5)


def test_c24_joist_against_closed_form():
    """C24 75x225 over 4.2 m, 0.9 kN/m permanent and 1.5 kN/m imposed, service class 1."""
    b, h, span, g_k, q_k = 0.075, 0.225, 4.2, 900.0, 1500.0
    c24 = MaterialLibrary.timber_C24()
    joist = Section.create_rectangular_section("C24 75x225", c24, h=h, b=b)
    model = create_beam(span, joist, material=c24, udl=g_k, load_case_name="G")
    g = model.load_cases[0]
    g.load_duration = "Permanent"
    q = model.create_load_case("Q", load_duration="MediumTerm", psi_2=0.3)
    for m in model.member_sets[0].members:
        DistributedLoad(member=m, load_case=q, magnitude=q_k, direction=(0.0, -1.0, 0.0))
    model.create_load_combination("ULS", {g: 1.35, q: 1.5}, limit_state="ULS")
    model.create_load_combination("ULS G", {g: 1.35}, limit_state="ULS")
    model.create_load_combination("SLS", {g: 1.0, q: 1.0}, limit_state="SLS")
    # One check over both limit states, and one per limit state to read each trace.
    for limit_state in (None, "ULS", "SLS"):
        model.add_unity_check(
            ec5_timber_check(
                f"ec5 {limit_state}",
                "EN 1995-1-1",
                service_class=1,
                include_ltb=False,
                limit_state=limit_state,
            )
        )
    model.run_analysis()
    check, uls, sls = model.unity_check_results()

    def rows(result, label):
        return [r for e in result["per_entity"] for r in e["trace"] if r["label"] == label]

    # ULS bending: M = q_d·L²/8 against k_mod·f_m,k/γ_M = 0.8·24/1.3 MPa (k_h = 1, h > 150 mm).
    q_d = 1.35 * g_k + 1.5 * q_k
    bending = q_d * span**2 / 8 / (b * h * h / 6) / (0.8 * 24e6 / 1.3)
    assert max(r["value"] for r in rows(uls, "Bending (6.1.6)")) == pytest.approx(bending, rel=1e-4)

    # SLS: Timoshenko sag 5qL⁴/384EI + qL²/(8·G·5/6·A); w_fin = w_inst + k_def·(w_G + ψ2·w_Q).
    ei = 11.0e9 * b * h**3 / 12
    ga = 0.69e9 * 5 / 6 * b * h
    w = lambda load: 5 * load * span**4 / (384 * ei) + load * span**2 / (8 * ga)  # noqa: E731
    w_fin = w(g_k + q_k) + 0.6 * (w(g_k) + 0.3 * w(q_k))
    final = rows(sls, "Final deflection (2.3.2.2, 7.2)")
    assert max(r["demand"] for r in final) == pytest.approx(w_fin, rel=1e-3)
    assert check["governing"]["trace"][-1]["formula"] == "Final deflection (2.3.2.2, 7.2)"
    assert check["max_utilization"] == pytest.approx(w_fin / (span / 250), rel=1e-3)
