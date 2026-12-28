"""A solid circle and a concrete T: their properties, outlines and bars."""

from math import cos, hypot, pi, radians

import pytest

from fers_core import MaterialLibrary, Section, SectionReinforcement, create_beam
from fers_core.unity_checks import ec2_concrete_check

H, B, H_F, B_W = 0.5, 1.2, 0.15, 0.3


def area_and_centroid(section):
    """Shoelace over the outline: area, and its centroid (y, z)."""
    points = [(c.y, c.z) for c in section.shape_path.shape_commands if c.command in ("moveTo", "lineTo")]
    area = y = z = 0.0
    for (y0, z0), (y1, z1) in zip(points, points[1:] + points[:1]):
        cross = y0 * z1 - y1 * z0
        area += cross / 2.0
        y += (y0 + y1) * cross / 6.0
        z += (z0 + z1) * cross / 6.0
    return abs(area), y / area, z / area


def test_a_circle_has_its_closed_form_properties():
    s = Section.create_circular_section("D400", MaterialLibrary.concrete_C30_37(), 0.4)
    assert s.area == pytest.approx(pi * 0.4**2 / 4)
    assert s.i_y == s.i_z == pytest.approx(pi * 0.4**4 / 64)
    assert s.j == pytest.approx(pi * 0.4**4 / 32)
    assert s.wel_y == pytest.approx(pi * 0.4**3 / 32)
    assert s.wpl_z == pytest.approx(0.4**3 / 6)
    assert (s.ec3, s.profile) == (None, None)
    steel = Section.create_circular_section("Bar 40", MaterialLibrary.S355(), 0.04)
    assert steel.profile == {"kind": "SolidRound"}
    assert steel.ec3 is not None


def test_a_t_is_drawn_and_meshed_about_its_centroid():
    s = Section.create_t_section("T", MaterialLibrary.concrete_C30_37(), H, B, H_F, B_W)
    web = H - H_F
    area = B * H_F + B_W * web
    foot = (B_W * web**2 / 2 + B * H_F * (H - H_F / 2)) / area
    i_z = (
        B * H_F**3 / 12
        + B * H_F * (H - H_F / 2 - foot) ** 2
        + B_W * web**3 / 12
        + B_W * web * (web / 2 - foot) ** 2
    )
    assert s.area == pytest.approx(area)
    assert s.i_z == pytest.approx(i_z)
    assert s.i_y == pytest.approx((H_F * B**3 + web * B_W**3) / 12)
    drawn, y, z = area_and_centroid(s)
    assert drawn == pytest.approx(area)
    assert (y, z) == (pytest.approx(0, abs=1e-12), pytest.approx(0, abs=1e-12))
    assert (s.centroid_y, s.centroid_z, s.z_s) == (0.0, 0.0, 0.0)
    # The shear centre lies in the flange, above the centroid.
    assert H - H_F - foot < s.y_s < H - foot
    with pytest.raises(ValueError):
        Section.create_t_section("T", MaterialLibrary.concrete_C30_37(), 0.15, B, 0.15, B_W)


def test_a_ring_of_bars():
    r = SectionReinforcement.circular(0.4, cover=0.03, bars=(8, 0.016), link_diameter=0.008, link_spacing=0.2)
    assert len(r.bars) == 8
    # 200 − 30 − 8 − 8 mm.
    assert [hypot(y, z) for y, z, _ in r.bars] == pytest.approx([0.154] * 8)
    assert r.bars[0][:2] == (pytest.approx(0.154), pytest.approx(0.0))
    assert r.bars[1][0] == pytest.approx(0.154 * cos(radians(45)))
    assert r.links == {"diameter": 0.008, "spacing": 0.2, "legs_y": 2, "legs_z": 2}
    with pytest.raises(ValueError):
        SectionReinforcement.circular(0.1, cover=0.05, bars=(6, 0.016))
    with pytest.raises(ValueError):
        SectionReinforcement.circular(0.4, cover=0.03, bars=(8, 0.016), link_diameter=0.008)


def test_bars_of_a_t_lie_from_its_centroid():
    r = SectionReinforcement.tee(
        H, B, H_F, B_W, cover=0.032, bottom=(4, 0.02), top=(6, 0.012), link_diameter=0.008, link_spacing=0.2
    )
    bottom, top = r.bars[:4], r.bars[4:]
    # The layers are h less 50 mm below and 46 mm above apart, whatever the centroid.
    assert top[0][0] - bottom[0][0] == pytest.approx(H - 0.050 - 0.046)
    s = Section.create_t_section("T", MaterialLibrary.concrete_C30_37(), H, B, H_F, B_W, reinforcement=r)
    foot = min(c.y for c in s.shape_path.shape_commands if c.y is not None)
    assert bottom[0][0] - foot == pytest.approx(0.050)
    assert [z for _, z, _ in bottom] == pytest.approx([-0.1, -0.1 / 3, 0.1 / 3, 0.1])
    assert top[-1][1] == pytest.approx(0.6 - 0.046)
    again = Section.from_dict(s.to_dict(), {s.material.id: s.material}, {s.shape_path.id: s.shape_path})
    assert again.reinforcement.to_dict() == r.to_dict()
    with pytest.raises(ValueError):
        SectionReinforcement.tee(H, B, H_F, B_W, cover=0.15, bottom=(2, 0.02))


def bending_of(section, udl, **check):
    """The bending row where the moment is largest, of a beam of 6 m under ``udl``."""
    model = create_beam(6.0, section, material=section.material, udl=udl)
    model.create_load_combination("ULS", {model.load_cases[0]: 1.0}, limit_state="ULS")
    model.add_unity_check(ec2_concrete_check("ec2", "EN 1992-1-1", **check))
    model.run_analysis()
    (result,) = model.unity_check_results()
    assert result["status"].value != "NotChecked"
    rows = [r for piece in result["per_entity"] for r in piece["trace"] if r["label"].startswith("Bending")]
    return max(rows, key=lambda r: r["demand"])


def test_a_t_beam_is_checked():
    links = {"link_diameter": 0.008, "link_spacing": 0.2}
    bars = SectionReinforcement.tee(H, B, H_F, B_W, cover=0.032, bottom=(4, 0.02), **links)
    c30 = MaterialLibrary.concrete_C30_37()
    row = bending_of(Section.create_t_section("T", c30, H, B, H_F, B_W, reinforcement=bars), 40e3)
    assert row["demand"] == pytest.approx(40e3 * 6**2 / 8)
    # The block of (3.19) in the flange: x = 34 mm, so the bars yield.
    force = bars.area * 500e6 / 1.15
    assert row["capacity"] == pytest.approx(force * (0.45 - force / (2 * B * 20e6)), rel=2e-3)


def test_a_round_beam_is_checked():
    c30 = MaterialLibrary.concrete_C30_37()
    ring = SectionReinforcement.circular(
        0.4, cover=0.032, bars=(8, 0.02), link_diameter=0.008, link_spacing=0.2
    )
    row = bending_of(Section.create_circular_section("D400", c30, 0.4, reinforcement=ring), 15e3)
    assert row["demand"] == pytest.approx(15e3 * 6**2 / 8)
    assert row["value"] < 1.0


def test_a_rectangle_may_be_checked_on_its_surface():
    assert "interaction_surface" not in ec2_concrete_check("ec2", "EC2")["spec"]["Ec2Concrete"]
    c30 = MaterialLibrary.concrete_C30_37()
    bars = SectionReinforcement.rectangular(
        0.5, 0.3, cover=0.032, bottom=(4, 0.02), link_diameter=0.008, link_spacing=0.2
    )
    section = Section.create_rectangular_section("300x500", c30, h=0.5, b=0.3, reinforcement=bars)
    block = bending_of(section, 30e3)
    surface = bending_of(section, 30e3, interaction_surface=True)
    assert surface["capacity"] == pytest.approx(block["capacity"], rel=0.01)
    assert surface["capacity"] != block["capacity"]
