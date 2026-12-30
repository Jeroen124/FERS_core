"""The note on a model whose steel sections have buckling curves of an older FERS."""

from __future__ import annotations

import functools
from typing import Any, Optional

from ..sections.steel_sections_en import in_library, resolve_section
from ..settings.units_settings import PRESSURE_TO_PA, UnitSettings, pressure_symbol
from ..types.list_utils import as_list
from .ec3_section import buckling_curves
from .material import Material, is_steel_like

_MILDEST_FIRST = ("a0", "a", "b", "c", "d")
_KINDS = {"IShape": "i", "RectHollow": "rhs", "RoundHollow": "chs", "Angle": "angle"}

Curves = tuple[str, str, str]  # about y, about z, lateral-torsional


def older_curves(document: dict[str, Any]) -> Optional[str]:
    """What to tell the owner of a model, None where all its curves are today's. It is not changed.

    Before 0.2.119 S420 and S450 went with S460, and a tube or an angle took its column curve in
    lateral-torsional buckling too. Before 0.2.77 a cold-formed tube passed for a hot-finished one.
    """
    try:
        names = _outdated(document)
    except Exception:
        return None  # a note stops no file from loading: its reader says what is broken
    if not names:
        return None
    shown = ", ".join(names[:10]) + (f" and {len(names) - 10} more" if len(names) > 10 else "")
    return (
        f"Sections with buckling curves of FERS before 0.2.119: {shown}. They can make an "
        "EN 1993-1-1 check too favourable: make them again, with Section.from_name or the create_ "
        "function they came from."
    )


def _outdated(document: dict[str, Any]) -> list[str]:
    checks = (document.get("analysis") or {}).get("unity_checks") or []
    if checks and not any("Ec3Steel" in check["spec"] for check in checks):
        return []
    model = document.get("model") or {}
    units = UnitSettings.from_dict((document.get("settings") or {}).get("unit_settings"))
    to_pa = PRESSURE_TO_PA[pressure_symbol(units.pressure_unit)]
    grades = {
        m["id"]: m["yield_stress"] * to_pa
        for m in as_list(model.get("materials"), "materials")
        if is_steel_like(Material.from_dict(m))
    }
    return [
        str(s.get("name") or f"section {s.get('id')}")
        for s in as_list(model.get("sections"), "sections")
        if s.get("material") in grades and _is_outdated(s, grades[s["material"]], units.length_unit)
    ]


def _is_outdated(section: dict[str, Any], f_y: float, length_unit: str) -> bool:
    saved = _curves(section.get("ec3") or {})
    if not set(saved) <= set(_MILDEST_FIRST):
        return False
    y, z, lt = saved
    if f_y <= 450.0e6 and "a0" in (y, z):
        return True  # Table 6.2 has a0 for S460 alone
    now = _today(section, f_y, length_unit)
    if now is None or not any(map(_milder, saved, now[1])):
        return False
    if now[0] == "IShape":
        return saved == _today(section, 460.0e6, length_unit)[1]
    # Other curves than these are somebody's own choice.
    return y == z and lt in (y, "a", "a0")


def _today(section: dict[str, Any], f_y: float, length_unit: str) -> Optional[tuple[Optional[str], Curves]]:
    """A section's kind and the curves this version gives it, None where its shape is not known."""
    name = str(section.get("name"))
    if in_library(name):
        return _of_library(name, f_y)
    profile = section.get("profile") or {}
    kind = profile.get("kind")
    # An angle has no profile. A Z, which has an i_yz too, has its shear centre at its centroid.
    if kind is None and section.get("i_yz"):
        if max(abs(section.get("y_s") or 0.0), abs(section.get("z_s") or 0.0)) > 0.01 * section["h"]:
            kind = "Angle"
    if kind not in _KINDS:
        return None
    make = "hot_rolled" if kind == "IShape" else "hot_finished"
    size = dict(h=section.get("h"), b=section.get("b"), t_f=profile.get("t_f"), length_unit=length_unit)
    return kind, buckling_curves(_KINDS[kind], "welded" if profile.get("welded") else make, f_y, **size)


@functools.lru_cache(maxsize=None)
def _of_library(name: str, f_y: float) -> tuple[Optional[str], Curves]:
    made = resolve_section(name, Material("steel", 210e9, 81e9, 7850, f_y, id=1))
    return (made.profile or {}).get("kind"), _curves(made.ec3)


def _curves(ec3: dict[str, Any]) -> Curves:
    y, z, lt = (str(ec3.get(f"buckling_curve_{axis}")).lower() for axis in ("y", "z", "lt"))
    return y, z, lt


def _milder(saved: str, now: str) -> bool:
    return _MILDEST_FIRST.index(saved) < _MILDEST_FIRST.index(now)
