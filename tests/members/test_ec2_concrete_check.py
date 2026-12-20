"""The EN 1992-1-1 concrete check from Python: the builder, the new input fields, and a beam."""

from math import pi

import pytest

from fers_core import (
    ConcreteProperties,
    Material,
    MaterialLibrary,
    Section,
    SectionReinforcement,
    check_beam,
    create_beam,
)
from fers_core.unity_checks import ec2_concrete_check, member_sets


def test_builder_writes_the_engines_spec():
    check = ec2_concrete_check("ec2", "EN 1992-1-1", alpha_cc=0.85, member_role="Column", braced=True)
    spec = check["spec"]["Ec2Concrete"]
    assert (spec["alpha_cc"], spec["member_role"], spec["braced"]) == (0.85, "Column", True)
    assert spec["deflection_limit"] == 250.0
    # Left to the engine: γ_C 1.5, γ_S 1.15, Annex B creep, w_max 0.3 mm.
    for omitted in ("gamma_c", "gamma_s", "creep_coefficient", "w_max", "cot_theta"):
        assert omitted not in spec
    # No limit state: one check reads ULS and SLS combinations.
    assert "limit_state" not in check


def test_builder_refuses_what_the_engine_would():
    with pytest.raises(ValueError):
        ec2_concrete_check("ec2", "EN 1992-1-1", member_role="Slab")
    with pytest.raises(ValueError):
        ec2_concrete_check("ec2", "EN 1992-1-1", gamma_c=0.0)


def test_concrete_properties_round_trip():
    m = Material("C40/50", 35e9, 14.6e9, 2400, 40e6, family="Concrete", concrete=ConcreteProperties("C40/50"))
    d = m.to_dict()
    assert d["concrete"] == {"strength_class": "C40/50"}
    assert Material.from_dict(d).concrete.strength_class == "C40/50"
    given = ConcreteProperties(f_ck=32e6, f_ctm=3.0e6, e_cm=33.5e9, cement_class="R")
    assert ConcreteProperties.from_dict(given.to_dict()).to_dict() == given.to_dict()
    with pytest.raises(ValueError):
        ConcreteProperties("C30/37", cement_class="X")


def test_presets_name_their_class():
    assert MaterialLibrary.concrete_C30_37().concrete.strength_class == "C30/37"
    assert MaterialLibrary.get("Concrete C45/55").concrete.strength_class == "C45/55"
    assert "concrete" not in MaterialLibrary.S355().to_dict()


def test_bars_placed_in_a_rectangle():
    r = SectionReinforcement.rectangular(
        0.5,
        0.3,
        cover=0.032,
        bottom=(4, 0.020),
        top=(2, 0.012),
        sides=(1, 0.012),
        link_diameter=0.008,
        link_spacing=0.2,
    )
    bottom = [bar for bar in r.bars if bar[2] == 0.020]
    # 32 mm cover + 8 mm link + half a bar: the bottom layer is at d = 450 mm.
    assert [y for y, _, _ in bottom] == pytest.approx([-0.2] * 4)
    assert [z for _, z, _ in bottom] == pytest.approx([-0.1, -0.1 / 3, 0.1 / 3, 0.1])
    top = [bar for bar in r.bars if bar[0] > 0.2]
    assert [(y, z) for y, z, _ in top] == [pytest.approx((0.204, -0.104)), pytest.approx((0.204, 0.104))]
    sides = [bar for bar in r.bars if abs(bar[0]) < 0.1]
    assert [(y, z) for y, z, _ in sides] == [pytest.approx((0.002, -0.104)), pytest.approx((0.002, 0.104))]
    assert r.area == pytest.approx(pi / 4 * (4 * 0.020**2 + 4 * 0.012**2))
    assert r.links == {"diameter": 0.008, "spacing": 0.2, "legs_y": 2, "legs_z": 2}
    with pytest.raises(ValueError):
        SectionReinforcement.rectangular(0.5, 0.3, cover=0.03, bottom=(4, 0.02), link_diameter=0.008)
    with pytest.raises(ValueError):
        SectionReinforcement.rectangular(0.2, 0.1, cover=0.05, bottom=(2, 0.02))


def test_reinforcement_round_trips_on_its_section():
    c30 = MaterialLibrary.concrete_C30_37()
    bars = SectionReinforcement([(-0.2, -0.1, 0.02), (-0.2, 0.1, 0.02)], f_yk=450e6)
    section = Section.create_rectangular_section("300x500", c30, h=0.5, b=0.3, reinforcement=bars)
    d = section.to_dict()
    assert d["reinforcement"] == {
        "bars": [{"y": -0.2, "z": -0.1, "diameter": 0.02}, {"y": -0.2, "z": 0.1, "diameter": 0.02}],
        "f_yk": 450e6,
    }
    # A concrete rectangle carries no EN 1993 block.
    assert "ec3" not in d
    back = Section.from_dict(d, {c30.id: c30}, {})
    assert back.reinforcement.to_dict() == d["reinforcement"]
    assert "reinforcement" not in Section.create_rectangular_section("plain", c30, h=0.5, b=0.3).to_dict()


def test_check_beam_points_concrete_at_its_check():
    with pytest.raises(ValueError, match="ec2_concrete_check"):
        check_beam(6.0, "IPE200", material=MaterialLibrary.concrete_C30_37(), udl=1000.0)


F_CD, F_YD = 30e6 / 1.5, 500e6 / 1.15


def _beam(reinforcement, per_set=False):
    """C30/37 300x500 over 6 m under 40 kN/m at ULS: M_Ed = 180 kNm, V_Ed = 120 kN."""
    c30 = MaterialLibrary.concrete_C30_37()
    section = Section.create_rectangular_section("300x500", c30, h=0.5, b=0.3, reinforcement=reinforcement)
    model = create_beam(6.0, section, material=c30, udl=40e3, load_case_name="q_d")
    model.create_load_combination("ULS", {model.load_cases[0]: 1.0}, limit_state="ULS")
    applies_to = member_sets([model.member_sets[0].id]) if per_set else None
    model.add_unity_check(ec2_concrete_check("ec2", "EN 1992-1-1", applies_to=applies_to))
    model.run_analysis()
    (check,) = model.unity_check_results()
    return check


def _largest(check, label):
    """The row with the largest demand over the beam's elements."""
    rows = [r for e in check["per_entity"] for r in e["trace"] if r["label"] == label]
    return max(rows, key=lambda r: r["demand"])


def test_beam_against_closed_form():
    b, d = 0.3, 0.45
    bars = SectionReinforcement.rectangular(
        0.5, b, cover=0.032, bottom=(4, 0.020), link_diameter=0.008, link_spacing=0.2
    )
    check = _beam(bars)

    # Tension steel only, yielding: M_Rd = A_s·f_yd·(d − A_s·f_yd / (2·f_cd·b)) = 221.0 kNm.
    force = bars.area * F_YD
    m_rd = force * (d - 0.5 * force / (F_CD * b))
    assert m_rd == pytest.approx(221.0e3, rel=1e-3)
    bending = _largest(check, "Bending with axial force about z (6.1)")
    assert bending["demand"] == pytest.approx(180e3, rel=1e-6)
    assert bending["capacity"] == pytest.approx(m_rd, rel=1e-6)

    # Links 8 mm at 200, two legs, cot θ = 2.5: V_Rd,s = A_sw/s·0.9·d·f_yd·2.5 = 221.3 kN.
    v_s = 2 * pi / 4 * 0.008**2 / 0.2 * 0.9 * d * F_YD * 2.5
    shear = _largest(check, "Shear V_y (6.2)")
    assert shear["demand"] == pytest.approx(120e3, rel=1e-6)
    assert shear["capacity"] == pytest.approx(v_s, rel=1e-6)

    assert check["max_utilization"] == pytest.approx(180e3 / m_rd, rel=1e-6)
    assert check["governing"]["trace"][-1]["formula"] == "Bending with axial force about z (6.1)"

    # What the forces ask for, at the −y face: 1000.6 mm² against the 1257 mm² given.
    a_s = F_CD * b * d / F_YD * (1 - (1 - 2 * 180e3 / (F_CD * b * d * d)) ** 0.5)
    (steel,) = check["governing"]["required_reinforcement"]["longitudinal"]
    assert steel["location"].value == "YNegative"
    assert steel["area"] == pytest.approx(a_s, rel=1e-5)
    assert steel["area"] == pytest.approx(1000.6e-6, rel=1e-3)


def test_a_section_without_bars_reads_what_it_needs():
    # As one member set, the result states what the whole beam needs.
    check = _beam(None, per_set=True)
    (entity,) = check["per_entity"]
    assert entity["status"].value == "NotChecked"
    assert "no reinforcement" in entity["message"]
    required = entity["required_reinforcement"]
    # At the default axis distance of 45 mm, d = 455 mm.
    a_s = F_CD * 0.3 * 0.455 / F_YD * (1 - (1 - 2 * 180e3 / (F_CD * 0.3 * 0.455**2)) ** 0.5)
    assert required["longitudinal"][0]["area"] == pytest.approx(a_s, rel=1e-5)
    assert required["links_y"] == pytest.approx(120e3 / (0.9 * 0.455 * F_YD * 2.5), rel=1e-5)
