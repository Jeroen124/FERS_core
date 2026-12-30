"""
Steel Sections Library
======================

European sections (EN 10365 / EN 10219 / EN 10210), whose properties are computed
from the dimensions below, and two tabulated sources that carry their published
values: British Steel's UB / UC / PFC and ASTM W / HP (``british_steel.py``), and
the AISC shapes British Steel does not roll (``aisc.py``).

All dimensions are in **metres** to match the FERS coordinate convention.
"""

from __future__ import annotations

import re
from typing import Optional

from ..members.ec3_section import code_shear_areas
from ..members.section import Section
from ..members.material import Material
from . import aisc, british_steel

# Tabulated sources, highest priority first. Each module exposes FAMILIES,
# published_si(), dimensions() and catalogue_of(); a name may appear in only one.
_TABULATED = (british_steel, aisc)

# Dimension tables – dict of  name → (params-dict)
# Keys vary per family; the resolve_section() dispatcher knows which factory
# to call and how to unpack.
#
# Source: EN 10365:2017 (hot-rolled IPE/HE/UPE), EN 10210-2 (hot-finished CHS/RHS/SHS),
# EN 10219-2 (the cold-formed CHS/RHS/SHS rows)
# Values converted from mm → m.

_EN10210 = "EN 10210-2"
_EN10219 = "EN 10219-2"
_FABRICATION = {_EN10210: "hot_finished", _EN10219: "cold_formed"}


def _corner_radii(standard: str, t: float) -> tuple[float, float]:
    """(r_out, r_in) a tube's properties are worked out with, wall ``t`` in m.

    EN 10210-2: 1.5t outside, 1.0t inside. EN 10219-2: 2t, 2.5t or 3t outside for a
    wall up to 6 mm, up to 10 mm or thicker, and 1.0t less inside.
    """
    if standard == _EN10210:
        return 1.5 * t, t
    k = 2.0 if t <= 0.006 else 2.5 if t <= 0.010 else 3.0
    return k * t, (k - 1.0) * t


# IPE series
# fmt: off
_IPE: dict[str, dict] = {
    "IPE80":  {"h": 0.080, "b": 0.046, "t_w": 0.0038, "t_f": 0.0052, "r": 0.005},
    "IPE100": {"h": 0.100, "b": 0.055, "t_w": 0.0041, "t_f": 0.0057, "r": 0.007},
    "IPE120": {"h": 0.120, "b": 0.064, "t_w": 0.0044, "t_f": 0.0063, "r": 0.007},
    "IPE140": {"h": 0.140, "b": 0.073, "t_w": 0.0047, "t_f": 0.0069, "r": 0.007},
    "IPE160": {"h": 0.160, "b": 0.082, "t_w": 0.0050, "t_f": 0.0074, "r": 0.009},
    "IPE180": {"h": 0.180, "b": 0.091, "t_w": 0.0053, "t_f": 0.0080, "r": 0.009},
    "IPE200": {"h": 0.200, "b": 0.100, "t_w": 0.0056, "t_f": 0.0085, "r": 0.012},
    "IPE220": {"h": 0.220, "b": 0.110, "t_w": 0.0059, "t_f": 0.0092, "r": 0.012},
    "IPE240": {"h": 0.240, "b": 0.120, "t_w": 0.0062, "t_f": 0.0098, "r": 0.015},
    "IPE270": {"h": 0.270, "b": 0.135, "t_w": 0.0066, "t_f": 0.0102, "r": 0.015},
    "IPE300": {"h": 0.300, "b": 0.150, "t_w": 0.0071, "t_f": 0.0107, "r": 0.015},
    "IPE330": {"h": 0.330, "b": 0.160, "t_w": 0.0075, "t_f": 0.0115, "r": 0.018},
    "IPE360": {"h": 0.360, "b": 0.170, "t_w": 0.0080, "t_f": 0.0127, "r": 0.018},
    "IPE400": {"h": 0.400, "b": 0.180, "t_w": 0.0086, "t_f": 0.0135, "r": 0.021},
    "IPE450": {"h": 0.450, "b": 0.190, "t_w": 0.0094, "t_f": 0.0146, "r": 0.021},
    "IPE500": {"h": 0.500, "b": 0.200, "t_w": 0.0102, "t_f": 0.0160, "r": 0.021},
    "IPE550": {"h": 0.550, "b": 0.210, "t_w": 0.0111, "t_f": 0.0172, "r": 0.024},
    "IPE600": {"h": 0.600, "b": 0.220, "t_w": 0.0120, "t_f": 0.0190, "r": 0.024},
}
# fmt: on

# HEA series
# fmt: off
_HEA: dict[str, dict] = {
    "HEA100": {"h": 0.096,  "b": 0.100, "t_w": 0.005,  "t_f": 0.008,  "r": 0.012},
    "HEA120": {"h": 0.114,  "b": 0.120, "t_w": 0.005,  "t_f": 0.008,  "r": 0.012},
    "HEA140": {"h": 0.133,  "b": 0.140, "t_w": 0.0055, "t_f": 0.0085, "r": 0.012},
    "HEA160": {"h": 0.152,  "b": 0.160, "t_w": 0.006,  "t_f": 0.009,  "r": 0.015},
    "HEA180": {"h": 0.171,  "b": 0.180, "t_w": 0.006,  "t_f": 0.0095, "r": 0.015},
    "HEA200": {"h": 0.190,  "b": 0.200, "t_w": 0.0065, "t_f": 0.010,  "r": 0.018},
    "HEA220": {"h": 0.210,  "b": 0.220, "t_w": 0.007,  "t_f": 0.011,  "r": 0.018},
    "HEA240": {"h": 0.230,  "b": 0.240, "t_w": 0.0075, "t_f": 0.012,  "r": 0.021},
    "HEA260": {"h": 0.250,  "b": 0.260, "t_w": 0.0075, "t_f": 0.0125, "r": 0.024},
    "HEA280": {"h": 0.270,  "b": 0.280, "t_w": 0.008,  "t_f": 0.013,  "r": 0.024},
    "HEA300": {"h": 0.290,  "b": 0.300, "t_w": 0.0085, "t_f": 0.014,  "r": 0.027},
    "HEA320": {"h": 0.310,  "b": 0.300, "t_w": 0.009,  "t_f": 0.0155, "r": 0.027},
    "HEA340": {"h": 0.330,  "b": 0.300, "t_w": 0.0095, "t_f": 0.0165, "r": 0.027},
    "HEA360": {"h": 0.350,  "b": 0.300, "t_w": 0.010,  "t_f": 0.0175, "r": 0.027},
    "HEA400": {"h": 0.390,  "b": 0.300, "t_w": 0.011,  "t_f": 0.019,  "r": 0.027},
    "HEA450": {"h": 0.440,  "b": 0.300, "t_w": 0.0115, "t_f": 0.021,  "r": 0.027},
    "HEA500": {"h": 0.490,  "b": 0.300, "t_w": 0.012,  "t_f": 0.023,  "r": 0.027},
    "HEA550": {"h": 0.540,  "b": 0.300, "t_w": 0.0125, "t_f": 0.024,  "r": 0.027},
    "HEA600": {"h": 0.590,  "b": 0.300, "t_w": 0.013,  "t_f": 0.025,  "r": 0.027},
    "HEA650": {"h": 0.640,  "b": 0.300, "t_w": 0.0135, "t_f": 0.026,  "r": 0.027},
    "HEA700": {"h": 0.690,  "b": 0.300, "t_w": 0.0145, "t_f": 0.027,  "r": 0.027},
    "HEA800": {"h": 0.790,  "b": 0.300, "t_w": 0.015,  "t_f": 0.028,  "r": 0.030},
    "HEA900": {"h": 0.890,  "b": 0.300, "t_w": 0.016,  "t_f": 0.030,  "r": 0.030},
    "HEA1000":{"h": 0.990,  "b": 0.300, "t_w": 0.0165, "t_f": 0.031,  "r": 0.030},
}
# fmt: on

# HEB series
# fmt: off
_HEB: dict[str, dict] = {
    "HEB100": {"h": 0.100, "b": 0.100, "t_w": 0.006,  "t_f": 0.010,  "r": 0.012},
    "HEB120": {"h": 0.120, "b": 0.120, "t_w": 0.0065, "t_f": 0.011,  "r": 0.012},
    "HEB140": {"h": 0.140, "b": 0.140, "t_w": 0.007,  "t_f": 0.012,  "r": 0.012},
    "HEB160": {"h": 0.160, "b": 0.160, "t_w": 0.008,  "t_f": 0.013,  "r": 0.015},
    "HEB180": {"h": 0.180, "b": 0.180, "t_w": 0.0085, "t_f": 0.014,  "r": 0.015},
    "HEB200": {"h": 0.200, "b": 0.200, "t_w": 0.009,  "t_f": 0.015,  "r": 0.018},
    "HEB220": {"h": 0.220, "b": 0.220, "t_w": 0.0095, "t_f": 0.016,  "r": 0.018},
    "HEB240": {"h": 0.240, "b": 0.240, "t_w": 0.010,  "t_f": 0.017,  "r": 0.021},
    "HEB260": {"h": 0.260, "b": 0.260, "t_w": 0.010,  "t_f": 0.0175, "r": 0.024},
    "HEB280": {"h": 0.280, "b": 0.280, "t_w": 0.0105, "t_f": 0.018,  "r": 0.024},
    "HEB300": {"h": 0.300, "b": 0.300, "t_w": 0.011,  "t_f": 0.019,  "r": 0.027},
    "HEB320": {"h": 0.320, "b": 0.300, "t_w": 0.0115, "t_f": 0.0205, "r": 0.027},
    "HEB340": {"h": 0.340, "b": 0.300, "t_w": 0.012,  "t_f": 0.0215, "r": 0.027},
    "HEB360": {"h": 0.360, "b": 0.300, "t_w": 0.0125, "t_f": 0.0225, "r": 0.027},
    "HEB400": {"h": 0.400, "b": 0.300, "t_w": 0.0135, "t_f": 0.024,  "r": 0.027},
    "HEB450": {"h": 0.450, "b": 0.300, "t_w": 0.014,  "t_f": 0.026,  "r": 0.027},
    "HEB500": {"h": 0.500, "b": 0.300, "t_w": 0.0145, "t_f": 0.028,  "r": 0.027},
    "HEB550": {"h": 0.550, "b": 0.300, "t_w": 0.015,  "t_f": 0.029,  "r": 0.027},
    "HEB600": {"h": 0.600, "b": 0.300, "t_w": 0.0155, "t_f": 0.030,  "r": 0.027},
    "HEB650": {"h": 0.650, "b": 0.300, "t_w": 0.016,  "t_f": 0.031,  "r": 0.027},
    "HEB700": {"h": 0.700, "b": 0.300, "t_w": 0.017,  "t_f": 0.032,  "r": 0.027},
    "HEB800": {"h": 0.800, "b": 0.300, "t_w": 0.0175, "t_f": 0.033,  "r": 0.030},
    "HEB900": {"h": 0.900, "b": 0.300, "t_w": 0.0185, "t_f": 0.035,  "r": 0.030},
    "HEB1000":{"h": 1.000, "b": 0.300, "t_w": 0.019,  "t_f": 0.036,  "r": 0.030},
}
# fmt: on

# HEM series
# fmt: off
_HEM: dict[str, dict] = {
    "HEM100": {"h": 0.120, "b": 0.106, "t_w": 0.012, "t_f": 0.020, "r": 0.012},
    "HEM120": {"h": 0.140, "b": 0.126, "t_w": 0.0125,"t_f": 0.021, "r": 0.012},
    "HEM140": {"h": 0.160, "b": 0.146, "t_w": 0.013, "t_f": 0.022, "r": 0.012},
    "HEM160": {"h": 0.180, "b": 0.166, "t_w": 0.014, "t_f": 0.023, "r": 0.015},
    "HEM180": {"h": 0.200, "b": 0.186, "t_w": 0.0145,"t_f": 0.024, "r": 0.015},
    "HEM200": {"h": 0.220, "b": 0.206, "t_w": 0.015, "t_f": 0.025, "r": 0.018},
    "HEM220": {"h": 0.240, "b": 0.226, "t_w": 0.0155,"t_f": 0.026, "r": 0.018},
    "HEM240": {"h": 0.270, "b": 0.248, "t_w": 0.018, "t_f": 0.032, "r": 0.021},
    "HEM260": {"h": 0.290, "b": 0.268, "t_w": 0.018, "t_f": 0.0325,"r": 0.024},
    "HEM280": {"h": 0.310, "b": 0.288, "t_w": 0.0185,"t_f": 0.033, "r": 0.024},
    "HEM300": {"h": 0.340, "b": 0.310, "t_w": 0.021, "t_f": 0.039, "r": 0.027},
    "HEM320": {"h": 0.359, "b": 0.309, "t_w": 0.021, "t_f": 0.040, "r": 0.027},
    "HEM340": {"h": 0.377, "b": 0.309, "t_w": 0.021, "t_f": 0.040, "r": 0.027},
    "HEM360": {"h": 0.395, "b": 0.308, "t_w": 0.021, "t_f": 0.040, "r": 0.027},
    "HEM400": {"h": 0.432, "b": 0.307, "t_w": 0.021, "t_f": 0.040, "r": 0.027},
    "HEM450": {"h": 0.478, "b": 0.307, "t_w": 0.021, "t_f": 0.040, "r": 0.027},
    "HEM500": {"h": 0.524, "b": 0.306, "t_w": 0.021, "t_f": 0.040, "r": 0.027},
    "HEM550": {"h": 0.572, "b": 0.306, "t_w": 0.021, "t_f": 0.040, "r": 0.027},
    "HEM600": {"h": 0.620, "b": 0.305, "t_w": 0.021, "t_f": 0.040, "r": 0.027},
    "HEM650": {"h": 0.668, "b": 0.305, "t_w": 0.021, "t_f": 0.040, "r": 0.027},
    "HEM700": {"h": 0.716, "b": 0.304, "t_w": 0.021, "t_f": 0.040, "r": 0.027},
    "HEM800": {"h": 0.814, "b": 0.303, "t_w": 0.021, "t_f": 0.040, "r": 0.030},
    "HEM900": {"h": 0.910, "b": 0.302, "t_w": 0.021, "t_f": 0.040, "r": 0.030},
    "HEM1000":{"h": 1.008, "b": 0.302, "t_w": 0.021, "t_f": 0.040, "r": 0.030},
}
# fmt: on

# UPE series (European parallel-flange channels)
# fmt: off
_UPE: dict[str, dict] = {
    "UPE80":  {"h": 0.080, "b": 0.050, "t_w": 0.004,  "t_f": 0.007,  "r": 0.008},
    "UPE100": {"h": 0.100, "b": 0.055, "t_w": 0.0045, "t_f": 0.0075, "r": 0.009},
    "UPE120": {"h": 0.120, "b": 0.060, "t_w": 0.005,  "t_f": 0.008,  "r": 0.009},
    "UPE140": {"h": 0.140, "b": 0.065, "t_w": 0.005,  "t_f": 0.009,  "r": 0.009},
    "UPE160": {"h": 0.160, "b": 0.070, "t_w": 0.0055, "t_f": 0.0095, "r": 0.011},
    "UPE180": {"h": 0.180, "b": 0.075, "t_w": 0.0055, "t_f": 0.0105, "r": 0.011},
    "UPE200": {"h": 0.200, "b": 0.080, "t_w": 0.006,  "t_f": 0.011,  "r": 0.013},
    "UPE220": {"h": 0.220, "b": 0.085, "t_w": 0.006,  "t_f": 0.012,  "r": 0.013},
    "UPE240": {"h": 0.240, "b": 0.090, "t_w": 0.0065, "t_f": 0.0125, "r": 0.015},
    "UPE270": {"h": 0.270, "b": 0.095, "t_w": 0.0065, "t_f": 0.0135, "r": 0.015},
    "UPE300": {"h": 0.300, "b": 0.100, "t_w": 0.007,  "t_f": 0.014,  "r": 0.015},
    "UPE330": {"h": 0.330, "b": 0.105, "t_w": 0.0075, "t_f": 0.0145, "r": 0.018},
    "UPE360": {"h": 0.360, "b": 0.110, "t_w": 0.008,  "t_f": 0.015,  "r": 0.018},
    "UPE400": {"h": 0.400, "b": 0.115, "t_w": 0.0085, "t_f": 0.018,  "r": 0.018},
}
# fmt: on

# CHS series (Circular Hollow Sections, EN 10210-2; the cold-formed ones below)
# name → (outer_diameter, thickness) in metres
# fmt: off
_CHS: dict[str, dict] = {
    "CHS 48.3x3.2":   {"d": 0.0483,  "t": 0.0032},
    "CHS 48.3x4":     {"d": 0.0483,  "t": 0.004},
    "CHS 48.3x5":     {"d": 0.0483,  "t": 0.005},
    "CHS 60.3x3.2":   {"d": 0.0603,  "t": 0.0032},
    "CHS 60.3x4":     {"d": 0.0603,  "t": 0.004},
    "CHS 60.3x5":     {"d": 0.0603,  "t": 0.005},
    "CHS 76.1x3.2":   {"d": 0.0761,  "t": 0.0032},
    "CHS 76.1x4":     {"d": 0.0761,  "t": 0.004},
    "CHS 76.1x5":     {"d": 0.0761,  "t": 0.005},
    "CHS 88.9x3.2":   {"d": 0.0889,  "t": 0.0032},
    "CHS 88.9x4":     {"d": 0.0889,  "t": 0.004},
    "CHS 88.9x5":     {"d": 0.0889,  "t": 0.005},
    "CHS 114.3x3.6":  {"d": 0.1143,  "t": 0.0036},
    "CHS 114.3x5":    {"d": 0.1143,  "t": 0.005},
    "CHS 114.3x6.3":  {"d": 0.1143,  "t": 0.0063},
    "CHS 139.7x5":    {"d": 0.1397,  "t": 0.005},
    "CHS 139.7x6.3":  {"d": 0.1397,  "t": 0.0063},
    "CHS 139.7x8":    {"d": 0.1397,  "t": 0.008},
    "CHS 168.3x5":    {"d": 0.1683,  "t": 0.005},
    "CHS 168.3x6.3":  {"d": 0.1683,  "t": 0.0063},
    "CHS 168.3x8":    {"d": 0.1683,  "t": 0.008},
    "CHS 168.3x10":   {"d": 0.1683,  "t": 0.010},
    "CHS 193.7x5":    {"d": 0.1937,  "t": 0.005},
    "CHS 193.7x6.3":  {"d": 0.1937,  "t": 0.0063},
    "CHS 193.7x8":    {"d": 0.1937,  "t": 0.008},
    "CHS 193.7x10":   {"d": 0.1937,  "t": 0.010},
    "CHS 219.1x6.3":  {"d": 0.2191,  "t": 0.0063},
    "CHS 219.1x8":    {"d": 0.2191,  "t": 0.008},
    "CHS 219.1x10":   {"d": 0.2191,  "t": 0.010},
    "CHS 219.1x12.5": {"d": 0.2191,  "t": 0.0125},
    "CHS 244.5x6.3":  {"d": 0.2445,  "t": 0.0063},
    "CHS 244.5x8":    {"d": 0.2445,  "t": 0.008},
    "CHS 244.5x10":   {"d": 0.2445,  "t": 0.010},
    "CHS 244.5x12.5": {"d": 0.2445,  "t": 0.0125},
    "CHS 273x6.3":    {"d": 0.273,   "t": 0.0063},
    "CHS 273x8":      {"d": 0.273,   "t": 0.008},
    "CHS 273x10":     {"d": 0.273,   "t": 0.010},
    "CHS 273x12.5":   {"d": 0.273,   "t": 0.0125},
    "CHS 323.9x6.3":  {"d": 0.3239,  "t": 0.0063},
    "CHS 323.9x8":    {"d": 0.3239,  "t": 0.008},
    "CHS 323.9x10":   {"d": 0.3239,  "t": 0.010},
    "CHS 323.9x12.5": {"d": 0.3239,  "t": 0.0125},
    "CHS 355.6x8":    {"d": 0.3556,  "t": 0.008},
    "CHS 355.6x10":   {"d": 0.3556,  "t": 0.010},
    "CHS 355.6x12.5": {"d": 0.3556,  "t": 0.0125},
    "CHS 406.4x10":   {"d": 0.4064,  "t": 0.010},
    "CHS 406.4x12.5": {"d": 0.4064,  "t": 0.0125},
    "CHS 406.4x16":   {"d": 0.4064,  "t": 0.016},
    "CHS 457x10":     {"d": 0.457,   "t": 0.010},
    "CHS 457x12.5":   {"d": 0.457,   "t": 0.0125},
    "CHS 457x16":     {"d": 0.457,   "t": 0.016},
    "CHS 508x10":     {"d": 0.508,   "t": 0.010},
    "CHS 508x12.5":   {"d": 0.508,   "t": 0.0125},
    "CHS 508x16":     {"d": 0.508,   "t": 0.016},
}
# fmt: on

# RHS series (Rectangular Hollow Sections). EN 10210-2 makes no 3.0 or 6.0 mm wall (it has
# 3.2 and 6.3), so those rows are cold-formed, EN 10219-2.
# fmt: off
_RHS: dict[str, dict] = {
    "RHS 50x30x3":     {"h": 0.050, "b": 0.030, "t": 0.003, "standard": _EN10219},
    "RHS 60x40x3":     {"h": 0.060, "b": 0.040, "t": 0.003, "standard": _EN10219},
    "RHS 60x40x4":     {"h": 0.060, "b": 0.040, "t": 0.004, "standard": _EN10210},
    "RHS 80x40x3":     {"h": 0.080, "b": 0.040, "t": 0.003, "standard": _EN10219},
    "RHS 80x40x4":     {"h": 0.080, "b": 0.040, "t": 0.004, "standard": _EN10210},
    "RHS 80x40x5":     {"h": 0.080, "b": 0.040, "t": 0.005, "standard": _EN10210},
    "RHS 100x50x3":    {"h": 0.100, "b": 0.050, "t": 0.003, "standard": _EN10219},
    "RHS 100x50x4":    {"h": 0.100, "b": 0.050, "t": 0.004, "standard": _EN10210},
    "RHS 100x50x5":    {"h": 0.100, "b": 0.050, "t": 0.005, "standard": _EN10210},
    "RHS 100x50x6":    {"h": 0.100, "b": 0.050, "t": 0.006, "standard": _EN10219},
    "RHS 100x60x3":    {"h": 0.100, "b": 0.060, "t": 0.003, "standard": _EN10219},
    "RHS 100x60x4":    {"h": 0.100, "b": 0.060, "t": 0.004, "standard": _EN10210},
    "RHS 100x60x5":    {"h": 0.100, "b": 0.060, "t": 0.005, "standard": _EN10210},
    "RHS 100x60x6":    {"h": 0.100, "b": 0.060, "t": 0.006, "standard": _EN10219},
    "RHS 120x60x4":    {"h": 0.120, "b": 0.060, "t": 0.004, "standard": _EN10210},
    "RHS 120x60x5":    {"h": 0.120, "b": 0.060, "t": 0.005, "standard": _EN10210},
    "RHS 120x60x6":    {"h": 0.120, "b": 0.060, "t": 0.006, "standard": _EN10219},
    "RHS 120x60x6.3":  {"h": 0.120, "b": 0.060, "t": 0.0063, "standard": _EN10210},
    "RHS 120x80x5":    {"h": 0.120, "b": 0.080, "t": 0.005, "standard": _EN10210},
    "RHS 120x80x6":    {"h": 0.120, "b": 0.080, "t": 0.006, "standard": _EN10219},
    "RHS 120x80x6.3":  {"h": 0.120, "b": 0.080, "t": 0.0063, "standard": _EN10210},
    "RHS 120x80x8":    {"h": 0.120, "b": 0.080, "t": 0.008, "standard": _EN10210},
    "RHS 150x100x5":   {"h": 0.150, "b": 0.100, "t": 0.005, "standard": _EN10210},
    "RHS 150x100x6":   {"h": 0.150, "b": 0.100, "t": 0.006, "standard": _EN10219},
    "RHS 150x100x6.3": {"h": 0.150, "b": 0.100, "t": 0.0063, "standard": _EN10210},
    "RHS 150x100x8":   {"h": 0.150, "b": 0.100, "t": 0.008, "standard": _EN10210},
    "RHS 150x100x10":  {"h": 0.150, "b": 0.100, "t": 0.010, "standard": _EN10210},
    "RHS 160x80x5":    {"h": 0.160, "b": 0.080, "t": 0.005, "standard": _EN10210},
    "RHS 160x80x6":    {"h": 0.160, "b": 0.080, "t": 0.006, "standard": _EN10219},
    "RHS 160x80x6.3":  {"h": 0.160, "b": 0.080, "t": 0.0063, "standard": _EN10210},
    "RHS 160x80x8":    {"h": 0.160, "b": 0.080, "t": 0.008, "standard": _EN10210},
    "RHS 200x100x5":   {"h": 0.200, "b": 0.100, "t": 0.005, "standard": _EN10210},
    "RHS 200x100x6":   {"h": 0.200, "b": 0.100, "t": 0.006, "standard": _EN10219},
    "RHS 200x100x6.3": {"h": 0.200, "b": 0.100, "t": 0.0063, "standard": _EN10210},
    "RHS 200x100x8":   {"h": 0.200, "b": 0.100, "t": 0.008, "standard": _EN10210},
    "RHS 200x100x10":  {"h": 0.200, "b": 0.100, "t": 0.010, "standard": _EN10210},
    "RHS 200x120x6":   {"h": 0.200, "b": 0.120, "t": 0.006, "standard": _EN10219},
    "RHS 200x120x6.3": {"h": 0.200, "b": 0.120, "t": 0.0063, "standard": _EN10210},
    "RHS 200x120x8":   {"h": 0.200, "b": 0.120, "t": 0.008, "standard": _EN10210},
    "RHS 200x120x10":  {"h": 0.200, "b": 0.120, "t": 0.010, "standard": _EN10210},
    "RHS 250x150x6":   {"h": 0.250, "b": 0.150, "t": 0.006, "standard": _EN10219},
    "RHS 250x150x6.3": {"h": 0.250, "b": 0.150, "t": 0.0063, "standard": _EN10210},
    "RHS 250x150x8":   {"h": 0.250, "b": 0.150, "t": 0.008, "standard": _EN10210},
    "RHS 250x150x10":  {"h": 0.250, "b": 0.150, "t": 0.010, "standard": _EN10210},
    "RHS 250x150x12.5":{"h": 0.250, "b": 0.150, "t": 0.0125, "standard": _EN10210},
    "RHS 300x200x6":   {"h": 0.300, "b": 0.200, "t": 0.006, "standard": _EN10219},
    "RHS 300x200x6.3": {"h": 0.300, "b": 0.200, "t": 0.0063, "standard": _EN10210},
    "RHS 300x200x8":   {"h": 0.300, "b": 0.200, "t": 0.008, "standard": _EN10210},
    "RHS 300x200x10":  {"h": 0.300, "b": 0.200, "t": 0.010, "standard": _EN10210},
    "RHS 300x200x12.5":{"h": 0.300, "b": 0.200, "t": 0.0125, "standard": _EN10210},
    "RHS 400x200x8":   {"h": 0.400, "b": 0.200, "t": 0.008, "standard": _EN10210},
    "RHS 400x200x10":  {"h": 0.400, "b": 0.200, "t": 0.010, "standard": _EN10210},
    "RHS 400x200x12.5":{"h": 0.400, "b": 0.200, "t": 0.0125, "standard": _EN10210},
    "RHS 400x200x16":  {"h": 0.400, "b": 0.200, "t": 0.016, "standard": _EN10210},
    "RHS 500x300x10":  {"h": 0.500, "b": 0.300, "t": 0.010, "standard": _EN10210},
    "RHS 500x300x12.5":{"h": 0.500, "b": 0.300, "t": 0.0125, "standard": _EN10210},
    "RHS 500x300x16":  {"h": 0.500, "b": 0.300, "t": 0.016, "standard": _EN10210},
}
# fmt: on

# SHS series (Square Hollow Sections), standards as for RHS
# fmt: off
_SHS: dict[str, dict] = {
    "SHS 40x40x3":    {"b": 0.040, "t": 0.003, "standard": _EN10219},
    "SHS 40x40x4":    {"b": 0.040, "t": 0.004, "standard": _EN10210},
    "SHS 50x50x3":    {"b": 0.050, "t": 0.003, "standard": _EN10219},
    "SHS 50x50x4":    {"b": 0.050, "t": 0.004, "standard": _EN10210},
    "SHS 50x50x5":    {"b": 0.050, "t": 0.005, "standard": _EN10210},
    "SHS 60x60x3":    {"b": 0.060, "t": 0.003, "standard": _EN10219},
    "SHS 60x60x4":    {"b": 0.060, "t": 0.004, "standard": _EN10210},
    "SHS 60x60x5":    {"b": 0.060, "t": 0.005, "standard": _EN10210},
    "SHS 70x70x4":    {"b": 0.070, "t": 0.004, "standard": _EN10210},
    "SHS 70x70x5":    {"b": 0.070, "t": 0.005, "standard": _EN10210},
    "SHS 70x70x6":    {"b": 0.070, "t": 0.006, "standard": _EN10219},
    "SHS 80x80x4":    {"b": 0.080, "t": 0.004, "standard": _EN10210},
    "SHS 80x80x5":    {"b": 0.080, "t": 0.005, "standard": _EN10210},
    "SHS 80x80x6":    {"b": 0.080, "t": 0.006, "standard": _EN10219},
    "SHS 80x80x6.3":  {"b": 0.080, "t": 0.0063, "standard": _EN10210},
    "SHS 90x90x4":    {"b": 0.090, "t": 0.004, "standard": _EN10210},
    "SHS 90x90x5":    {"b": 0.090, "t": 0.005, "standard": _EN10210},
    "SHS 90x90x6":    {"b": 0.090, "t": 0.006, "standard": _EN10219},
    "SHS 90x90x6.3":  {"b": 0.090, "t": 0.0063, "standard": _EN10210},
    "SHS 100x100x4":  {"b": 0.100, "t": 0.004, "standard": _EN10210},
    "SHS 100x100x5":  {"b": 0.100, "t": 0.005, "standard": _EN10210},
    "SHS 100x100x6":  {"b": 0.100, "t": 0.006, "standard": _EN10219},
    "SHS 100x100x6.3":{"b": 0.100, "t": 0.0063, "standard": _EN10210},
    "SHS 100x100x8":  {"b": 0.100, "t": 0.008, "standard": _EN10210},
    "SHS 120x120x5":  {"b": 0.120, "t": 0.005, "standard": _EN10210},
    "SHS 120x120x6":  {"b": 0.120, "t": 0.006, "standard": _EN10219},
    "SHS 120x120x6.3":{"b": 0.120, "t": 0.0063, "standard": _EN10210},
    "SHS 120x120x8":  {"b": 0.120, "t": 0.008, "standard": _EN10210},
    "SHS 120x120x10": {"b": 0.120, "t": 0.010, "standard": _EN10210},
    "SHS 140x140x5":  {"b": 0.140, "t": 0.005, "standard": _EN10210},
    "SHS 140x140x6":  {"b": 0.140, "t": 0.006, "standard": _EN10219},
    "SHS 140x140x6.3":{"b": 0.140, "t": 0.0063, "standard": _EN10210},
    "SHS 140x140x8":  {"b": 0.140, "t": 0.008, "standard": _EN10210},
    "SHS 140x140x10": {"b": 0.140, "t": 0.010, "standard": _EN10210},
    "SHS 150x150x5":  {"b": 0.150, "t": 0.005, "standard": _EN10210},
    "SHS 150x150x6":  {"b": 0.150, "t": 0.006, "standard": _EN10219},
    "SHS 150x150x6.3":{"b": 0.150, "t": 0.0063, "standard": _EN10210},
    "SHS 150x150x8":  {"b": 0.150, "t": 0.008, "standard": _EN10210},
    "SHS 150x150x10": {"b": 0.150, "t": 0.010, "standard": _EN10210},
    "SHS 160x160x5":  {"b": 0.160, "t": 0.005, "standard": _EN10210},
    "SHS 160x160x6":  {"b": 0.160, "t": 0.006, "standard": _EN10219},
    "SHS 160x160x6.3":{"b": 0.160, "t": 0.0063, "standard": _EN10210},
    "SHS 160x160x8":  {"b": 0.160, "t": 0.008, "standard": _EN10210},
    "SHS 160x160x10": {"b": 0.160, "t": 0.010, "standard": _EN10210},
    "SHS 180x180x6":  {"b": 0.180, "t": 0.006, "standard": _EN10219},
    "SHS 180x180x6.3":{"b": 0.180, "t": 0.0063, "standard": _EN10210},
    "SHS 180x180x8":  {"b": 0.180, "t": 0.008, "standard": _EN10210},
    "SHS 180x180x10": {"b": 0.180, "t": 0.010, "standard": _EN10210},
    "SHS 200x200x6":  {"b": 0.200, "t": 0.006, "standard": _EN10219},
    "SHS 200x200x6.3":{"b": 0.200, "t": 0.0063, "standard": _EN10210},
    "SHS 200x200x8":  {"b": 0.200, "t": 0.008, "standard": _EN10210},
    "SHS 200x200x10": {"b": 0.200, "t": 0.010, "standard": _EN10210},
    "SHS 200x200x12.5":{"b": 0.200, "t": 0.0125, "standard": _EN10210},
    "SHS 250x250x6":  {"b": 0.250, "t": 0.006, "standard": _EN10219},
    "SHS 250x250x6.3":{"b": 0.250, "t": 0.0063, "standard": _EN10210},
    "SHS 250x250x8":  {"b": 0.250, "t": 0.008, "standard": _EN10210},
    "SHS 250x250x10": {"b": 0.250, "t": 0.010, "standard": _EN10210},
    "SHS 250x250x12.5":{"b": 0.250, "t": 0.0125, "standard": _EN10210},
    "SHS 300x300x8":  {"b": 0.300, "t": 0.008, "standard": _EN10210},
    "SHS 300x300x10": {"b": 0.300, "t": 0.010, "standard": _EN10210},
    "SHS 300x300x12.5":{"b": 0.300, "t": 0.0125, "standard": _EN10210},
    "SHS 300x300x16": {"b": 0.300, "t": 0.016, "standard": _EN10210},
    "SHS 400x400x10": {"b": 0.400, "t": 0.010, "standard": _EN10210},
    "SHS 400x400x12.5":{"b": 0.400, "t": 0.0125, "standard": _EN10210},
    "SHS 400x400x16": {"b": 0.400, "t": 0.016, "standard": _EN10210},
}
# fmt: on

# Cold-formed sizes (EN 10219-2) the tables above do not name, as the SCI/BCSA Blue Book lists
# them: steelforlifebluebook.co.uk, cold formed CHS, SHS and RHS to BS EN 10219-2:2006, read
# 2026-12-16. A size the tables above hold keeps its row. Some of these are made hot-finished
# too; their one name takes the cold-formed corners and curve c, the smaller section.
# fmt: off
_EN10219_CHS = """
33.7x3 42.4x3 48.3x3 60.3x3 76.1x3 88.9x3 88.9x3.5 88.9x6.3 114.3x3 114.3x3.5 114.3x4 114.3x6
139.7x3 139.7x4 139.7x6 139.7x10 168.3x4 168.3x4.5 168.3x6 168.3x12.5 193.7x4 193.7x4.5 193.7x6
193.7x12.5 219.1x4.5 219.1x5 219.1x6 219.1x12 219.1x16 244.5x5 244.5x6 244.5x12 244.5x16 273x4
273x4.5 273x5 273x6 273x12 273x16 323.9x5 323.9x6 323.9x12 323.9x16 355.6x5 355.6x6 355.6x6.3
355.6x12 355.6x16 406.4x6 406.4x6.3 406.4x8 406.4x12 457x6 457x6.3 457x8 457x12 508x6 508x6.3 508x8
508x12
"""
_EN10219_RHS = """
50x25x2 50x25x2.5 50x25x3 50x30x2 50x30x2.5 50x30x4 60x40x2.5 60x40x5 70x40x3 70x40x4 70x40x5
70x50x3 70x50x4 70x50x5 80x50x3 80x50x4 80x50x5 80x60x3 80x60x3.5 80x60x4 80x60x5 90x50x3 90x50x4
90x50x5 100x40x3 100x40x4 100x40x5 100x60x3.5 100x80x3 100x80x4 100x80x5 100x80x6 120x40x3 120x40x4
120x40x5 120x60x3 120x60x3.5 120x80x3 120x80x4 140x80x3 140x80x4 140x80x5 140x80x6 140x80x8
140x80x10 150x100x3 150x100x4 160x80x3 160x80x4 160x80x10 180x80x3 180x80x4 180x80x5 180x80x6
180x80x8 180x80x10 180x100x4 180x100x5 180x100x6 180x100x8 180x100x10 200x100x4 200x120x4 200x120x5
200x150x4 200x150x5 200x150x6 200x150x8 200x150x10 250x150x5 250x150x12 300x100x6 300x100x8
300x100x10 300x200x12 400x200x6 400x200x6.3 400x200x12 450x250x6 450x250x6.3 450x250x8 450x250x10
450x250x12 450x250x12.5 500x300x6 500x300x6.3 500x300x8 500x300x12
"""
_EN10219_SHS = """
25x25x2 25x25x2.5 30x30x2 30x30x2.5 30x30x3 40x40x2 40x40x2.5 50x50x2.5 60x60x6 70x70x3 70x70x3.5
80x80x3 80x80x3.5 90x90x3 90x90x3.5 100x100x3 120x120x3 120x120x4 140x140x4 150x150x4 160x160x4
180x180x5 180x180x12 180x180x12.5 200x200x5 200x200x12 250x250x12 300x300x6 300x300x6.3 300x300x12
350x350x6 350x350x6.3 350x350x8 350x350x10 350x350x12 350x350x12.5 400x400x6 400x400x6.3 400x400x8
400x400x12
"""
# fmt: on


def _add_cold_formed() -> None:
    # "60.3" → 0.0603: the float a literal in metres gives.
    def m(mm: str) -> float:
        return float(f"{mm}e-3")

    for size in _EN10219_CHS.split():
        d, t = map(m, size.split("x"))
        _CHS.setdefault(f"CHS {size}", {"d": d, "t": t, "standard": _EN10219})
    for size in _EN10219_RHS.split():
        h, b, t = map(m, size.split("x"))
        _RHS.setdefault(f"RHS {size}", {"h": h, "b": b, "t": t, "standard": _EN10219})
    for size in _EN10219_SHS.split():
        b, _, t = map(m, size.split("x"))
        _SHS.setdefault(f"SHS {size}", {"b": b, "t": t, "standard": _EN10219})


_add_cold_formed()

# L-section (Equal / Unequal Angle)
# fmt: off
_L: dict[str, dict] = {
    "L 20x20x3":    {"h": 0.020, "b": 0.020, "t": 0.003, "r_root": 0.0035, "r_toe": 0.0},
    "L 25x25x3":    {"h": 0.025, "b": 0.025, "t": 0.003, "r_root": 0.0035, "r_toe": 0.0},
    "L 25x25x4":    {"h": 0.025, "b": 0.025, "t": 0.004, "r_root": 0.0035, "r_toe": 0.0},
    "L 30x30x3":    {"h": 0.030, "b": 0.030, "t": 0.003, "r_root": 0.005,  "r_toe": 0.0},
    "L 30x30x4":    {"h": 0.030, "b": 0.030, "t": 0.004, "r_root": 0.005,  "r_toe": 0.0},
    "L 35x35x4":    {"h": 0.035, "b": 0.035, "t": 0.004, "r_root": 0.005,  "r_toe": 0.0},
    "L 40x40x4":    {"h": 0.040, "b": 0.040, "t": 0.004, "r_root": 0.006,  "r_toe": 0.0},
    "L 40x40x5":    {"h": 0.040, "b": 0.040, "t": 0.005, "r_root": 0.006,  "r_toe": 0.0},
    "L 45x45x4.5":  {"h": 0.045, "b": 0.045, "t": 0.0045,"r_root": 0.007,  "r_toe": 0.0},
    "L 45x45x5":    {"h": 0.045, "b": 0.045, "t": 0.005, "r_root": 0.007,  "r_toe": 0.0},
    "L 50x50x5":    {"h": 0.050, "b": 0.050, "t": 0.005, "r_root": 0.007,  "r_toe": 0.0},
    "L 50x50x6":    {"h": 0.050, "b": 0.050, "t": 0.006, "r_root": 0.007,  "r_toe": 0.0},
    "L 60x60x5":    {"h": 0.060, "b": 0.060, "t": 0.005, "r_root": 0.008,  "r_toe": 0.0},
    "L 60x60x6":    {"h": 0.060, "b": 0.060, "t": 0.006, "r_root": 0.008,  "r_toe": 0.0},
    "L 60x60x8":    {"h": 0.060, "b": 0.060, "t": 0.008, "r_root": 0.008,  "r_toe": 0.0},
    "L 65x65x7":    {"h": 0.065, "b": 0.065, "t": 0.007, "r_root": 0.009,  "r_toe": 0.0},
    "L 70x70x6":    {"h": 0.070, "b": 0.070, "t": 0.006, "r_root": 0.009,  "r_toe": 0.0},
    "L 70x70x7":    {"h": 0.070, "b": 0.070, "t": 0.007, "r_root": 0.009,  "r_toe": 0.0},
    "L 75x75x6":    {"h": 0.075, "b": 0.075, "t": 0.006, "r_root": 0.009,  "r_toe": 0.0},
    "L 75x75x8":    {"h": 0.075, "b": 0.075, "t": 0.008, "r_root": 0.009,  "r_toe": 0.0},
    "L 80x80x6":    {"h": 0.080, "b": 0.080, "t": 0.006, "r_root": 0.010,  "r_toe": 0.0},
    "L 80x80x8":    {"h": 0.080, "b": 0.080, "t": 0.008, "r_root": 0.010,  "r_toe": 0.0},
    "L 80x80x10":   {"h": 0.080, "b": 0.080, "t": 0.010, "r_root": 0.010,  "r_toe": 0.0},
    "L 90x90x7":    {"h": 0.090, "b": 0.090, "t": 0.007, "r_root": 0.011,  "r_toe": 0.0},
    "L 90x90x8":    {"h": 0.090, "b": 0.090, "t": 0.008, "r_root": 0.011,  "r_toe": 0.0},
    "L 90x90x9":    {"h": 0.090, "b": 0.090, "t": 0.009, "r_root": 0.011,  "r_toe": 0.0},
    "L 90x90x10":   {"h": 0.090, "b": 0.090, "t": 0.010, "r_root": 0.011,  "r_toe": 0.0},
    "L 100x100x8":  {"h": 0.100, "b": 0.100, "t": 0.008, "r_root": 0.012,  "r_toe": 0.0},
    "L 100x100x10": {"h": 0.100, "b": 0.100, "t": 0.010, "r_root": 0.012,  "r_toe": 0.0},
    "L 100x100x12": {"h": 0.100, "b": 0.100, "t": 0.012, "r_root": 0.012,  "r_toe": 0.0},
    "L 110x110x10": {"h": 0.110, "b": 0.110, "t": 0.010, "r_root": 0.012,  "r_toe": 0.0},
    "L 110x110x12": {"h": 0.110, "b": 0.110, "t": 0.012, "r_root": 0.012,  "r_toe": 0.0},
    "L 120x120x10": {"h": 0.120, "b": 0.120, "t": 0.010, "r_root": 0.013,  "r_toe": 0.0},
    "L 120x120x12": {"h": 0.120, "b": 0.120, "t": 0.012, "r_root": 0.013,  "r_toe": 0.0},
    "L 120x120x15": {"h": 0.120, "b": 0.120, "t": 0.015, "r_root": 0.013,  "r_toe": 0.0},
    "L 130x130x12": {"h": 0.130, "b": 0.130, "t": 0.012, "r_root": 0.014,  "r_toe": 0.0},
    "L 140x140x10": {"h": 0.140, "b": 0.140, "t": 0.010, "r_root": 0.015,  "r_toe": 0.0},
    "L 140x140x13": {"h": 0.140, "b": 0.140, "t": 0.013, "r_root": 0.015,  "r_toe": 0.0},
    "L 150x150x10": {"h": 0.150, "b": 0.150, "t": 0.010, "r_root": 0.016,  "r_toe": 0.0},
    "L 150x150x12": {"h": 0.150, "b": 0.150, "t": 0.012, "r_root": 0.016,  "r_toe": 0.0},
    "L 150x150x15": {"h": 0.150, "b": 0.150, "t": 0.015, "r_root": 0.016,  "r_toe": 0.0},
    "L 160x160x15": {"h": 0.160, "b": 0.160, "t": 0.015, "r_root": 0.017,  "r_toe": 0.0},
    "L 180x180x15": {"h": 0.180, "b": 0.180, "t": 0.015, "r_root": 0.018,  "r_toe": 0.0},
    "L 180x180x18": {"h": 0.180, "b": 0.180, "t": 0.018, "r_root": 0.018,  "r_toe": 0.0},
    "L 200x200x16": {"h": 0.200, "b": 0.200, "t": 0.016, "r_root": 0.018,  "r_toe": 0.0},
    "L 200x200x20": {"h": 0.200, "b": 0.200, "t": 0.020, "r_root": 0.018,  "r_toe": 0.0},
    "L 200x200x24": {"h": 0.200, "b": 0.200, "t": 0.024, "r_root": 0.018,  "r_toe": 0.0},
    # Unequal angles
    "L 60x40x5":    {"h": 0.060, "b": 0.040, "t": 0.005, "r_root": 0.007,  "r_toe": 0.0},
    "L 60x40x6":    {"h": 0.060, "b": 0.040, "t": 0.006, "r_root": 0.007,  "r_toe": 0.0},
    "L 65x50x5":    {"h": 0.065, "b": 0.050, "t": 0.005, "r_root": 0.007,  "r_toe": 0.0},
    "L 75x50x6":    {"h": 0.075, "b": 0.050, "t": 0.006, "r_root": 0.008,  "r_toe": 0.0},
    "L 75x50x8":    {"h": 0.075, "b": 0.050, "t": 0.008, "r_root": 0.008,  "r_toe": 0.0},
    "L 80x60x7":    {"h": 0.080, "b": 0.060, "t": 0.007, "r_root": 0.009,  "r_toe": 0.0},
    "L 100x65x7":   {"h": 0.100, "b": 0.065, "t": 0.007, "r_root": 0.010,  "r_toe": 0.0},
    "L 100x65x8":   {"h": 0.100, "b": 0.065, "t": 0.008, "r_root": 0.010,  "r_toe": 0.0},
    "L 100x75x8":   {"h": 0.100, "b": 0.075, "t": 0.008, "r_root": 0.010,  "r_toe": 0.0},
    "L 100x75x10":  {"h": 0.100, "b": 0.075, "t": 0.010, "r_root": 0.010,  "r_toe": 0.0},
    "L 120x80x8":   {"h": 0.120, "b": 0.080, "t": 0.008, "r_root": 0.011,  "r_toe": 0.0},
    "L 120x80x10":  {"h": 0.120, "b": 0.080, "t": 0.010, "r_root": 0.011,  "r_toe": 0.0},
    "L 120x80x12":  {"h": 0.120, "b": 0.080, "t": 0.012, "r_root": 0.011,  "r_toe": 0.0},
    "L 130x90x10":  {"h": 0.130, "b": 0.090, "t": 0.010, "r_root": 0.012,  "r_toe": 0.0},
    "L 150x90x10":  {"h": 0.150, "b": 0.090, "t": 0.010, "r_root": 0.013,  "r_toe": 0.0},
    "L 150x90x12":  {"h": 0.150, "b": 0.090, "t": 0.012, "r_root": 0.013,  "r_toe": 0.0},
    "L 150x100x10": {"h": 0.150, "b": 0.100, "t": 0.010, "r_root": 0.013,  "r_toe": 0.0},
    "L 150x100x12": {"h": 0.150, "b": 0.100, "t": 0.012, "r_root": 0.013,  "r_toe": 0.0},
    "L 200x100x10": {"h": 0.200, "b": 0.100, "t": 0.010, "r_root": 0.015,  "r_toe": 0.0},
    "L 200x100x12": {"h": 0.200, "b": 0.100, "t": 0.012, "r_root": 0.015,  "r_toe": 0.0},
    "L 200x100x15": {"h": 0.200, "b": 0.100, "t": 0.015, "r_root": 0.015,  "r_toe": 0.0},
}
# fmt: on


#  Unified lookup  –  maps canonical name → (family, params-dict)


_EN_TABLES: dict[str, dict] = {
    "IPE": _IPE,
    "HEA": _HEA,
    "HEB": _HEB,
    "HEM": _HEM,
    "UPE": _UPE,
    "CHS": _CHS,
    "RHS": _RHS,
    "SHS": _SHS,
    "L": _L,
}

_WHITESPACE = re.compile(r"[\s_]+")
_SERIAL_FIRST = re.compile(r"^(\d+X\d+X[\d.]+)(UKB|UKC|UKPFC|UB|UC|PFC)$")
_SQUARE_SHORT = re.compile(r"^SHS([\d.]+)X([\d.]+)$")
_UK_ALIAS = {"UKB": "UB", "UKC": "UC", "UKPFC": "PFC"}


def _norm(name: str) -> str:
    """Lookup key: case, spacing, "×", "*" and a decimal comma do not matter.

    Keep in step with ``normalizeSectionName`` in FERS_cloud. A trailing "*" (the
    datasheets' non-ASTM-weight marker) is dropped before "*" is read as "x".
    """
    s = name.strip().upper().rstrip("*")
    s = s.replace("×", "X").replace("*", "X").replace(",", ".")
    return _WHITESPACE.sub("", s)


def _alias(key: str) -> str:
    """Map UKB/UKC/UKPFC and serial-first spellings ("457x191x67 UB") to UB/UC/PFC keys,
    and a square tube by one side ("SHS 40x3") to its full name."""
    m = _SQUARE_SHORT.match(key)
    if m:
        return f"SHS{m.group(1)}X{m.group(1)}X{m.group(2)}"
    m = _SERIAL_FIRST.match(key)
    if m:
        key = m.group(2) + m.group(1)
    for alias, family in _UK_ALIAS.items():
        if key.startswith(alias) and key[len(alias) : len(alias) + 1].isdigit():
            return family + key[len(alias) :]
    return key


def _build_index() -> dict[str, tuple[str, str, dict]]:
    """normalised key -> (family, display name, params)."""
    idx: dict[str, tuple[str, str, dict]] = {}

    def add(key_name: str, entry: tuple[str, str, dict]) -> None:
        key = _norm(key_name)
        if key in idx:
            raise RuntimeError(f"section library: '{key_name}' collides with '{idx[key][1]}'")
        idx[key] = entry

    for family, table in _EN_TABLES.items():
        for name, p in table.items():
            add(name, (family, name, p))
    for source in _TABULATED:
        for family, (rows, _, _) in source.FAMILIES.items():
            for name in rows:
                add(name, (family, name, {"source": source}))
    return idx


_INDEX: dict[str, tuple[str, str, dict]] | None = None


def _get_index() -> dict[str, tuple[str, str, dict]]:
    global _INDEX
    if _INDEX is None:
        _INDEX = _build_index()
    return _INDEX


def _lookup(name: str) -> tuple[str, str, dict]:
    idx = _get_index()
    key = _norm(name)
    hit = idx.get(key) or idx.get(_alias(key))
    if hit is None:
        near = _closest(name)
        hint = f"Closest: {', '.join(near)}." if near else f"Series: {', '.join(section_series())}."
        raise ValueError(f"Section '{name}' not found in library. {hint}")
    return hit


def in_library(name: str) -> bool:
    idx, key = _get_index(), _norm(name)
    return key in idx or _alias(key) in idx


def _closest(name: str) -> list[str]:
    """Up to five names that contain ``name``, or that share the longest start with it."""
    names = list_sections()
    found = matching_sections(name, names)
    start = _alias(_norm(name))
    while not found and any(c.isdigit() for c in start):
        found = [n for n in names if _norm(n).startswith(start)]
        start = start[:-1]
    return sorted(found, key=len)[:5]


def matching_sections(text: str, names: list[str]) -> list[str]:
    """The names that contain ``text``, spelled as freely as :func:`resolve_section` takes them.

    A size starts where the text does: "40x40" does not find 140x40.
    """
    key = _norm(text)
    if not key:
        return []
    # "SHS 40x40" is a size without its wall here, not 40 thick: the alias comes second.
    for wanted in (key, _alias(key)):
        start = r"(?<![\d./])" if wanted[0].isdigit() else ""
        pattern = re.compile(start + re.escape(wanted))
        found = [n for n in names if pattern.search(_norm(n))]
        if found:
            return found
    return []


def section_catalogue(name: str) -> str:
    """``"en"``, ``"uk"`` (British Steel UB/UC/PFC) or ``"us"`` (W/HP/HSS/pipe)."""
    _, display, params = _lookup(name)
    source = params.get("source")
    return source.catalogue_of(display) if source else "en"


def section_source(name: str) -> str:
    """``"en"``, ``"british_steel"`` or ``"aisc"``: whose values a section carries."""
    _, _, params = _lookup(name)
    source = params.get("source")
    return source.__name__.rsplit(".", 1)[-1] if source else "en"


def hollow_standard(name: str) -> Optional[str]:
    """The product standard of an EN CHS, RHS or SHS: ``"EN 10210-2"`` (hot-finished) or
    ``"EN 10219-2"`` (cold-formed). None for any other section."""
    family, _, params = _lookup(name)
    if family == "CHS":
        return params.get("standard", _EN10210)
    return params.get("standard") if family in ("RHS", "SHS") else None


def _build_tabulated(source, family: str, name: str, material: Material) -> Section:
    d = source.dimensions(name)
    kind = source.kind_of(name) if source is aisc else "I"
    if kind == "RECT":
        # ASTM A500 is cold-formed (EC3 curve c), with the Manual's 2t corner radius.
        section = Section.create_rhs(
            name=name,
            material=material,
            h=d["h"],
            b=d["b"],
            t=d["t"],
            r_out=2 * d["t"],
            fabrication="cold_formed",
        )
        if section.profile is not None:
            # The Manual's b/t takes the flats as B - 3t, the corner radius not being known.
            section.profile.pop("r", None)
        return section
    if kind == "ROUND":
        return Section.create_chs(
            name=name, material=material, diameter=d["d"], thickness=d["t"], fabrication="cold_formed"
        )
    factory = Section.create_u_section if family == "PFC" else Section.create_ipe_section
    section = factory(name=name, material=material, h=d["h"], b=d["b"], t_w=d["t_w"], t_f=d["t_f"], r=d["r"])
    k_des = aisc.k_des(name)
    if k_des is not None:
        section.profile["k_des"] = k_des
    return section


def _published_shear_areas(source, family: str, name: str, area: float) -> dict:
    """§6.2.6(3) shear areas on the published area, which replaces the meshed one."""
    d = source.dimensions(name)
    kind = source.kind_of(name) if source is aisc else "I"
    if kind == "RECT":
        return code_shear_areas("rhs", "cold_formed", area, h=d["h"], b=d["b"], t=d["t"])
    if kind == "ROUND":
        return code_shear_areas("chs", "cold_formed", area)
    return code_shear_areas(
        "channel" if family == "PFC" else "i",
        "hot_rolled",
        area,
        h=d["h"],
        b=d["b"],
        t_f=d["t_f"],
        t_w=d["t_w"],
        r=d["r"],
    )


def _apply_published(section: Section, p: dict) -> Section:
    """Replace the meshed values with the tabulated ones; the mesh keeps the rest.

    Shear areas, shear centre, centroid, shape path and the EC3 block come from the
    geometry, which the tables do not give (the §6.2.6(3) shear areas are redone on
    the published area by the caller). So does the warping constant of a
    hollow section, which AISC does not tabulate.
    """
    section.area = p["A"]
    section.i_z = p["I_major"]
    section.i_y = p["I_minor"]
    section.j = p["J"]
    if p["H"] is not None:
        section.i_w = p["H"]
    section.wel_z = p["Wel_major"]
    section.wel_y = p["Wel_minor"]
    section.wpl_z = p["Wpl_major"]
    section.wpl_y = p["Wpl_minor"]
    ys = section.y_s or 0.0
    zs = section.z_s or 0.0
    section.wagner_coeff = (section.i_y + section.i_z) / section.area + ys**2 + zs**2
    return section


#  Public API


def resolve_section(name: str, material: Material) -> Section:
    """
    Look up a standard section by designation and return a fully-constructed
    :class:`Section`, named by its catalogue designation. Its values are in m, so
    the model it goes in must be stored in m.

    Parameters
    ----------
    name : str
        Profile designation, e.g. ``"IPE200"``, ``"HEB300"``,
        ``"RHS 200x100x8"``, ``"SHS 100x100x6"``,
        ``"L 100x100x10"``, ``"CHS 168.3x5"``, ``"UPE200"``,
        ``"UB 457x191x67"``, ``"UC 305x305x97"``, ``"PFC 300x100x46"``,
        ``"W10X22"``, ``"HP12X53"``, ``"HSS6X4X1/4"``, ``"HSS6.000X0.250"``,
        ``"Pipe6STD"``. Case and spacing do not matter, UKB / UKC / UKPFC
        are accepted for UB / UC / PFC, and ``"SHS 40x3"`` for ``"SHS 40x40x3"``.
    material : Material
        The material object to assign to the section.

    Raises
    ------
    ValueError
        If the name is not found in the built-in library.
    """
    section = _resolve(name, material)
    section.si_library = True
    return section


def _resolve(name: str, material: Material) -> Section:
    family, name, params = _lookup(name)

    source = params.get("source")
    if source is not None:
        section = _apply_published(
            _build_tabulated(source, family, name, material), source.published_si(name)
        )
        section.ec3 = {**(section.ec3 or {}), **_published_shear_areas(source, family, name, section.area)}
        return section

    if family in ("IPE",):
        return Section.create_ipe_section(
            name=name,
            material=material,
            h=params["h"],
            b=params["b"],
            t_w=params["t_w"],
            t_f=params["t_f"],
            r=params["r"],
        )

    if family in ("HEA", "HEB", "HEM"):
        return Section.create_he(
            name=name,
            material=material,
            h=params["h"],
            b=params["b"],
            t_w=params["t_w"],
            t_f=params["t_f"],
            r=params["r"],
        )

    if family == "UPE":
        return Section.create_u_section(
            name=name,
            material=material,
            h=params["h"],
            b=params["b"],
            t_w=params["t_w"],
            t_f=params["t_f"],
            r=params["r"],
        )

    if family == "CHS":
        return Section.create_chs(
            name=name,
            material=material,
            diameter=params["d"],
            thickness=params["t"],
            fabrication=_FABRICATION[params.get("standard", _EN10210)],
        )

    if family in ("RHS", "SHS"):
        standard = params["standard"]
        r_out, r_in = _corner_radii(standard, params["t"])
        return Section.create_rhs(
            name=name,
            material=material,
            h=params.get("h", params["b"]),
            b=params["b"],
            t=params["t"],
            r_out=r_out,
            r_in=r_in,
            fabrication=_FABRICATION[standard],
        )

    if family == "L":
        return Section.create_angle_section(
            name=name,
            material=material,
            h=params["h"],
            b=params["b"],
            t=params["t"],
            r_root=params.get("r_root", 0.0),
            r_toe=params.get("r_toe", 0.0),
        )

    raise ValueError(f"Unknown family '{family}' for section '{name}'.")


def _series_tables() -> dict[str, dict]:
    tables: dict[str, dict] = dict(_EN_TABLES)
    for source in _TABULATED:
        for family, (rows, _, _) in source.FAMILIES.items():
            tables[family] = {**tables.get(family, {}), **rows}
    return tables


def section_series() -> dict[str, int]:
    """Each series :func:`list_sections` accepts, with how many sections it holds."""
    return {series: len(rows) for series, rows in _series_tables().items()}


def list_sections(series: Optional[str] = None) -> list[str]:
    """
    Return all available section names, optionally filtered by series.

    Parameters
    ----------
    series : str, optional
        One of ``"IPE"``, ``"HEA"``, ``"HEB"``, ``"HEM"``, ``"UPE"``,
        ``"CHS"``, ``"RHS"``, ``"SHS"``, ``"L"``, ``"UB"``, ``"UC"``,
        ``"PFC"``, ``"W"``, ``"HP"``, ``"HSS"`` (rectangular), ``"HSSR"``
        (round), ``"PIPE"``.  If *None*, all names are returned.
    """
    tables = _series_tables()

    if series is not None:
        key = series.strip().upper()
        if key not in tables:
            raise ValueError(f"Unknown series '{series}'. Choose from: {', '.join(tables)}")
        return sorted(tables[key].keys())

    result: list[str] = []
    for tbl in tables.values():
        result.extend(tbl.keys())
    return sorted(result)
