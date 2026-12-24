"""The ACI 318-19 concrete check from Python: the builder, the new input fields, and a beam in US units."""

from math import pi, sqrt

import pytest

from fers_core import (
    FERS,
    AnalysisOrder,
    ConcreteProperties,
    DistributedLoad,
    MaterialLibrary,
    Member,
    MemberSet,
    NodalSupport,
    Node,
    Section,
    SectionReinforcement,
    create_beam,
    us_bar,
)
from fers_core.settings.units_settings import UnitSettings
from fers_core.unity_checks import aci318_concrete_check, ec2_concrete_check, member_sets

PSI = 6894.757293168361


def test_builder_writes_the_engines_spec():
    check = aci318_concrete_check(
        "aci", "ACI 318-19", member_role="Column", transverse="Spiral", braced=True, beta_dns=0.4
    )
    spec = check["spec"]["Aci318Concrete"]
    assert (spec["member_role"], spec["transverse"], spec["braced"]) == ("Column", "Spiral", True)
    assert aci318_concrete_check("aci", "ACI 318-19")["spec"]["Aci318Concrete"]["braced"] is False
    assert (spec["deflection_limit"], spec["live_deflection_limit"], spec["beta_dns"]) == (240.0, 360.0, 0.4)
    # Left to the engine: 2.5 in, five years, no width of a point support.
    for omitted in ("axis_distance", "sustained_months", "punching_support_width"):
        assert omitted not in spec
    assert "limit_state" not in check


def test_builder_refuses_what_the_engine_would():
    with pytest.raises(ValueError, match="member_role"):
        aci318_concrete_check("aci", "ACI 318-19", member_role="Slab")
    with pytest.raises(ValueError, match="transverse"):
        aci318_concrete_check("aci", "ACI 318-19", transverse="Hoops")
    with pytest.raises(ValueError):
        aci318_concrete_check("aci", "ACI 318-19", beta_dns=1.5)


def test_concrete_properties_round_trip():
    given = ConcreteProperties(fc_prime=30e6, lightweight_factor=0.75)
    assert given.to_dict() == {"fc_prime": 30e6, "lightweight_factor": 0.75}
    assert ConcreteProperties.from_dict(given.to_dict()).to_dict() == given.to_dict()
    with pytest.raises(ValueError):
        ConcreteProperties(fc_prime=30e6, lightweight_factor=1.2)


@pytest.mark.parametrize("fc", [3000, 4000, 5000, 6000, 8000])
def test_presets_by_their_strength(fc):
    c = MaterialLibrary.get(f"Concrete {fc} psi")
    assert c.concrete.to_dict() == {"fc_prime": pytest.approx(fc * PSI)}
    assert c.family == "Concrete" and c.si_library
    us = c.in_units("ksi", "lb/ft3")
    assert us.concrete.fc_prime == pytest.approx(fc / 1000.0)
    assert us.e_mod == pytest.approx(57.0 * sqrt(fc))
    assert us.density == pytest.approx(150.0)


def test_us_bars():
    assert us_bar("#8") == 1.0
    assert us_bar("#3", "ft") == pytest.approx(0.375 / 12.0)
    assert us_bar("#11", "m") == pytest.approx(0.035814)
    with pytest.raises(ValueError, match="Unknown bar"):
        us_bar("#12")
    with pytest.raises(ValueError, match="length_unit"):
        us_bar("#8", "yd")


B, H, SPAN = 12.0, 20.0, 240.0


def _beam(reinforcement, dead, live, **check):
    """f'c = 4 ksi, 12 x 20 in over 20 ft in kip, in and ksi: ``dead`` and ``live`` in kip/ft."""
    model = FERS()
    model.settings.unit_settings = UnitSettings(
        system="imperial", length_unit="in", force_unit="kip", pressure_unit="ksi", density_unit="lb/ft3"
    )
    model.settings.analysis_options.order = AnalysisOrder.LINEAR
    # As in the closed form of the deflection.
    model.settings.analysis_options.include_shear_deformation = False
    concrete = MaterialLibrary.concrete_4000psi().in_units("ksi", "lb/ft3")
    section = Section.create_rectangular_section("12x20", concrete, h=H, b=B, reinforcement=reinforcement)
    free = {"X": "Free", "Y": "Free", "Z": "Free"}
    pin = NodalSupport(rotation_conditions={**free, "X": "Fixed"})
    roller = NodalSupport(
        displacement_conditions={"X": "Free", "Y": "Fixed", "Z": "Fixed"}, rotation_conditions=free
    )
    ends = Node(0, 0, 0, nodal_support=pin), Node(SPAN, 0, 0, nodal_support=roller)
    beam = Member(start_node=ends[0], end_node=ends[1], section=section)
    model.add_member_set(MemberSet(members=[beam]))
    d = model.create_load_case("D", action="Dead")
    q = model.create_load_case("L", action="Live", psi_2=0.25)
    for case, w in ((d, dead), (q, live)):
        DistributedLoad(member=beam, load_case=case, magnitude=w / 12.0, direction=(0.0, -1.0, 0.0))
    model.generate_asce7_combinations(allowable=False)
    model.create_load_combination("D + L", {d: 1.0, q: 1.0}, limit_state="SLS")
    model.add_unity_check(
        aci318_concrete_check("aci", "ACI 318-19", applies_to=member_sets([model.member_sets[0].id]), **check)
    )
    model.run_analysis()
    (result,) = model.unity_check_results()
    return result


def _rows(check):
    return {r["label"]: r for r in check["governing"]["trace"]}


def test_beam_against_closed_form():
    # 1.2·0.7 + 1.6·0.6 = 1.8 kip/ft: M_u = 90 kip·ft, V_u = 18 kip.
    bars = SectionReinforcement.rectangular(
        H, B, cover=1.625, bottom=(3, us_bar("#8")), link_diameter=us_bar("#3"), link_spacing=8.0
    )
    check = _beam(bars, 0.7, 0.6, limit_state="ULS")
    rows = _rows(check)
    d, a_s = 17.5, 3 * pi / 4
    a = a_s * 60.0 / (0.85 * 4.0 * B)
    flexure = rows["Flexure about z (22.4)"]
    assert flexure["demand"] == pytest.approx(90.0 * 12.0, rel=1e-6)
    assert flexure["capacity"] == pytest.approx(0.9 * a_s * 60.0 * (d - a / 2.0), rel=1e-6)

    # V_c = 2·√f'c·b_w·d with the least stirrups, V_s = A_v·f_yt·d/s (22.5.5.1, 22.5.8.5.3).
    a_v = 2 * pi / 4 * 0.375**2
    v_n = 2.0 * sqrt(4000.0) / 1000.0 * B * d + a_v * 60.0 * d / 8.0
    shear = rows["Shear V_y (22.5)"]
    assert shear["demand"] == pytest.approx(18.0, rel=1e-6)
    assert shear["capacity"] == pytest.approx(0.75 * v_n, rel=1e-6)

    # The steel that brings φM_n to M_u, a millionth over; A_s,min = 200/f_y·b_w·d is less.
    (steel,) = check["governing"]["required_reinforcement"]["longitudinal"]
    x = 1.0 - sqrt(1.0 - 2.0 * 1080.0 / (0.9 * 0.85 * 4.0 * B * d**2))
    assert steel["location"].value == "YNegative"
    assert steel["area"] == pytest.approx(0.85 * 4.0 * B * d * x / 60.0, rel=1e-5)
    assert steel["area"] > 200.0 / 60_000.0 * B * d


def test_beam_deflection_and_crack_control_under_service_loads():
    bars = SectionReinforcement.rectangular(
        H, B, cover=1.625, bottom=(3, us_bar("#8")), link_diameter=us_bar("#3"), link_spacing=8.0
    )
    # The loads that govern in service: a limit of L/2000 on the live-load deflection.
    check = _beam(bars, 0.7, 0.6, live_deflection_limit=2000.0)
    label = "Immediate deflection, live loads (24.2.2)"
    assert check["governing"]["trace"][-1]["formula"] == label
    live = _rows(check)[label]
    assert live["capacity"] == pytest.approx(SPAN / 2000.0)

    # Table 24.2.3.5 at midspan, M_a = w·L²/8: the whole load less the dead load, each at its own I_e.
    e_c, n = 57.0 * sqrt(4000.0), 29_000.0 / (57.0 * sqrt(4000.0))
    a_s, d, i_g = 3 * pi / 4, 17.5, B * H**3 / 12.0
    k = (-n * a_s + sqrt((n * a_s) ** 2 + 2.0 * B * n * a_s * d)) / B
    i_cr = B * k**3 / 3.0 + n * a_s * (d - k) ** 2
    m_cr = 7.5 * sqrt(4000.0) / 1000.0 * i_g / (H / 2.0)

    def deflection(w):
        m_a = w / 12.0 * SPAN**2 / 8.0
        ratio = 2.0 / 3.0 * m_cr / m_a
        i_e = i_g if ratio >= 1.0 else i_cr / (1.0 - ratio**2 * (1.0 - i_cr / i_g))
        return 5.0 * w / 12.0 * SPAN**4 / (384.0 * e_c * i_e)

    assert live["demand"] == pytest.approx(deflection(1.3) - deflection(0.7), rel=1e-6)

    # After the attachment of the nonstructural elements: ξ = 2 on the sustained part, D + L/4, and all of L.
    after = _rows(check)["Deflection after attachment (24.2.2)"]
    sustained = deflection(0.7 + 0.25 * 0.6)
    assert after["demand"] == pytest.approx(2.0 * sustained + deflection(1.3) - deflection(0.7), rel=1e-6)
    assert after["capacity"] == pytest.approx(SPAN / 240.0)


def test_a_section_without_bars_reads_what_it_needs():
    check = _beam(None, 0.7, 0.6)
    (entity,) = check["per_entity"]
    assert entity["status"].value == "NotChecked"
    required = entity["required_reinforcement"]
    # At the default 2.5 in from the face, d = 17.5 in.
    x = 1.0 - sqrt(1.0 - 2.0 * 1080.0 / (0.9 * 0.85 * 4.0 * B * 17.5**2))
    assert required["longitudinal"][0]["area"] == pytest.approx(0.85 * 4.0 * B * 17.5 * x / 60.0, rel=1e-5)


def test_each_code_reads_its_own_strength():
    bars = SectionReinforcement.rectangular(
        0.5, 0.3, cover=0.04, bottom=(3, 0.025), link_diameter=0.010, link_spacing=0.2
    )

    def checked(concrete, check):
        section = Section.create_rectangular_section("300x500", concrete, h=0.5, b=0.3, reinforcement=bars)
        model = create_beam(6.0, section, material=concrete, udl=20e3, load_case_name="q")
        model.create_load_combination("U", {model.load_cases[0]: 1.5}, limit_state="ULS")
        model.add_unity_check(check)
        model.run_analysis()
        return model.unity_check_results()[0]["per_entity"][3]

    aci, ec2 = aci318_concrete_check("aci", "ACI 318-19"), ec2_concrete_check("ec2", "EN 1992-1-1")
    by_class = checked(MaterialLibrary.concrete_C30_37(), aci)
    assert by_class["status"].value == "Green" and "f_ck" in by_class["message"]
    # f'c is not f_ck, so a concrete given by f'c alone has no strength for EN 1992.
    by_fc = checked(MaterialLibrary.concrete_4000psi(), ec2)
    assert by_fc["status"].value == "NotChecked" and "f_ck" in by_fc["message"]
