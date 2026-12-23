"""The EN 1993-1-1 check looks at shear buckling of a slender web, to EN 1993-1-5 §5."""

import math

import pytest

from fers_core import MaterialLibrary, Section, check_beam


def checked(section, point_load, **kwargs):
    model = check_beam(
        4.0, section, material="S355", point_load=point_load, uls_factor=1.0, restrained=True, **kwargs
    )
    model.run_analysis()
    return model.unity_check_results()[0]["governing"]


def rows(governing):
    return {row["label"]: row["value"] for row in governing["trace"]}


def test_a_slender_girder_web_buckles_before_it_yields():
    girder = Section.create_welded_i_section(
        "girder", MaterialLibrary.S355(), h=1.5, b=0.3, t_f=0.015, t_w=0.008
    )
    # 1,000 kN at each support. §5.3: no stiffeners between them, k_tau = 5.34.
    h_w, t_w = 1.47, 0.008
    slenderness = h_w / t_w / (86.4 * math.sqrt(235 / 355))
    v_b_rd = 0.83 / slenderness * h_w * t_w * 355e6 / math.sqrt(3)

    got = checked(girder, 2000e3)
    assert got["utilization"] == pytest.approx(1000e3 / v_b_rd, rel=1e-6)
    assert got["utilization"] > 1.3
    assert "Shear buckling y (EN 1993-1-5 5.2)" in rows(got)
    assert "is checked with transverse stiffeners at the supports" in got["message"]


def test_a_stocky_web_keeps_its_rows():
    got = checked(Section.from_name("IPE300", MaterialLibrary.S355()), 100e3)
    assert not any("1993-1-5" in label for label in rows(got))
    assert "Shear buckling" not in got["message"]


def test_a_channel_says_that_its_web_is_not_checked():
    channel = Section.from_name("UPE200", MaterialLibrary.S355())
    assert channel.profile is None
    assert "Shear buckling of the web (EN 1993-1-5 §5) not checked" in checked(channel, 50e3)["message"]
