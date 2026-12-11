"""Ergonomic builders for unity-check definitions.

These return plain ``dict``s in exactly the shape the Rust solver expects on
``analysis.unity_checks`` - so you can author checks in Python and the result
flows straight through ``FERS.to_dict()`` / the solver.

Example::

    from fers_core.unity_checks import (
        generic_check, ec3_steel_check, var, member_force, section, material, expr,
    )

    calc.add_unity_check(
        generic_check(
            "bending_stress", "Bending stress σ = M·c/I",
            variables=[
                var("M", member_force("My", "MaxAbs")),
                var("c", expr("h / 2")),
                var("h", section("H")),
                var("I", section("Iy")),
                var("fy", material("Fy")),
            ],
            demand="M * c / I",
            capacity="fy",
            limit_state="ULS",
        )
    )
    calc.add_unity_check(ec3_steel_check("ec3", "EC3 steel member", limit_state="ULS"))
    calc.add_unity_check(ec5_timber_check("ec5", "EC5 timber member", service_class=1))

Cross-member / serviceability quantities (solver ≥ 0.2.39)::

    # Chord-relative beam sag (settlement removed) - the SLS deflection quantity:
    var("d", member_deflection("Magnitude"))            # demand: "abs(d)"

    # Compare a member to the one it points at via `reference_member` - e.g.
    # "has the rail sagged below the beam it hangs under?" (deflected clearance):
    var("y_self", node_position("Start", "Y"))
    var("y_ref",  node_position("ReferenceMemberStart", "Y"))
    # ... with capacity="y_ref - y_self".  Reference-aware properties/forces too:
    var("Lb", geometry("Length", of="ReferenceMember"))
    var("Fb", member_force("My", of="ReferenceMember"))

String enums (case-sensitive, matching the solver):
    component        N | Vy | Vz | Mx | My | Mz | Bimoment
    aggregation      MaxAbs | Max | Min | Start | End | AtFraction
    section property A·… → Area | Iy | Iz | J | Iw | WelY | WelZ | WplY | WplZ | H | B | Asy | Asz
    material         E | G | Fy | Density
    displacement     Dx | Dy | Dz | Rx | Ry | Rz | Magnitude
    deflection       LocalY | LocalZ | Magnitude          (relative to the chord)
    node ref (at)    Start | End | ReferenceMemberStart | ReferenceMemberEnd | ReferenceNode
    axis             X | Y | Z
    of (target)      SelfEntity | ReferenceMember          (omit for self)
    limit_state      SLS | ULS | FLS | ALS
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from pydantic import ValidationError as _ValidationError

from .types.pydantic_models import UnityCheckDefinition as _UnityCheckDefinition


# variable sources


def _with_of(inner: Dict[str, Any], of: Optional[str]) -> Dict[str, Any]:
    """Attach a reference target (``of="ReferenceMember"``) to a property/force
    quantity. Omitted (or ``"SelfEntity"``) keeps the default of the bound entity."""
    if of is not None and of != "SelfEntity":
        inner["of"] = of
    return inner


def member_force(
    component: str,
    aggregation: str = "MaxAbs",
    fraction: Optional[float] = None,
    of: Optional[str] = None,
) -> Dict[str, Any]:
    agg: Dict[str, Any] = {"type": aggregation}
    if aggregation == "AtFraction":
        agg["fraction"] = 0.5 if fraction is None else float(fraction)
    inner = _with_of({"component": component, "aggregation": agg}, of)
    return {"Quantity": {"MemberForce": inner}}


def section(prop: str, of: Optional[str] = None) -> Dict[str, Any]:
    return {"Quantity": {"Section": _with_of({"property": prop}, of)}}


def material(prop: str, of: Optional[str] = None) -> Dict[str, Any]:
    return {"Quantity": {"Material": _with_of({"property": prop}, of)}}


def geometry(prop: str = "Length", of: Optional[str] = None) -> Dict[str, Any]:
    return {"Quantity": {"Geometry": _with_of({"property": prop}, of)}}


def displacement(component: str) -> Dict[str, Any]:
    return {"Quantity": {"Displacement": {"component": component}}}


def member_deflection(
    component: str = "Magnitude", aggregation: str = "MaxAbs", fraction: Optional[float] = None
) -> Dict[str, Any]:
    """Chord-relative member deflection (support settlement + rigid chord rotation
    removed) - the quantity SLS deflection limits are written against.

    A member set must be one line of members, end to end; any other set is ``NotChecked``."""
    agg: Dict[str, Any] = {"type": aggregation}
    if aggregation == "AtFraction":
        agg["fraction"] = 0.5 if fraction is None else float(fraction)
    return {"Quantity": {"MemberDeflection": {"component": component, "aggregation": agg}}}


def node_displacement(at: str, component: str) -> Dict[str, Any]:
    """Displacement (or rotation) of a node named relative to the entity - its own
    ends, or the paired member/node via ``reference_member`` / ``reference_node``."""
    return {"Quantity": {"NodeDisplacement": {"at": at, "component": component}}}


def node_position(at: str, axis: str) -> Dict[str, Any]:
    """Deflected position (undeformed coordinate + displacement) of a node named
    relative to the entity, along a global axis - for clearance / "below a line"."""
    return {"Quantity": {"NodePosition": {"at": at, "axis": axis}}}


def plate_stress(measure: str = "VonMises") -> Dict[str, Any]:
    return {"Quantity": {"PlateStress": {"measure": measure}}}


def constant(value: float) -> Dict[str, Any]:
    return {"Quantity": {"Constant": float(value)}}


def expr(expression: str) -> Dict[str, Any]:
    """A variable bound to a sub-expression over earlier variables."""
    return {"Expression": expression}


def var(name: str, source: Dict[str, Any]) -> Dict[str, Any]:
    return {"name": name, "source": source}


# entity selectors


def all_members() -> Dict[str, Any]:
    return {"type": "AllMembers"}


def members(ids: List[int]) -> Dict[str, Any]:
    return {"type": "Members", "ids": list(ids)}


def member_sets(ids: List[int]) -> Dict[str, Any]:
    return {"type": "MemberSets", "ids": list(ids)}


def classification(value: str) -> Dict[str, Any]:
    return {"type": "MemberClassification", "value": value}


def all_plates() -> Dict[str, Any]:
    return {"type": "AllPlates"}


# check definitions


def generic_check(
    id: str,
    name: str,
    *,
    demand: str,
    capacity: str,
    variables: List[Dict[str, Any]],
    applies_to: Optional[Dict[str, Any]] = None,
    limit_state: Optional[str] = None,
    load_combination_ids: Optional[List[int]] = None,
    thresholds: Optional[List[float]] = None,
    report_template: Optional[str] = None,
    description: Optional[str] = None,
) -> Dict[str, Any]:
    """A user-authored templated-formula check (utilization = demand / capacity)."""
    # NOTE: `report_template` is a field of UnityCheckDefinition (top level), NOT
    # of GenericSpec (which the solver serialises with `deny_unknown_fields`).
    spec: Dict[str, Any] = {"variables": variables, "demand": demand, "capacity": capacity}
    return _check(
        id,
        name,
        {"Generic": spec},
        applies_to,
        limit_state,
        load_combination_ids,
        thresholds,
        description,
        report_template=report_template,
    )


def ec3_steel_check(
    id: str,
    name: str,
    *,
    applies_to: Optional[Dict[str, Any]] = None,
    limit_state: Optional[str] = "ULS",
    gamma_m0: float = 1.0,
    gamma_m1: float = 1.0,
    include_buckling: bool = True,
    include_ltb: bool = True,
    c1: Optional[float] = None,
    c2: Optional[float] = None,
    c3: Optional[float] = None,
    z_g: Optional[float] = None,
    interaction_method: str = "AnnexB",
    load_combination_ids: Optional[List[int]] = None,
    thresholds: Optional[List[float]] = None,
    description: Optional[str] = None,
) -> Dict[str, Any]:
    """A built-in EN 1993-1-1 steel member check (§6.2 + §6.3)."""
    spec: Dict[str, Any] = {
        "gamma_m0": gamma_m0,
        "gamma_m1": gamma_m1,
        "include_buckling": include_buckling,
        "include_ltb": include_ltb,
        "interaction_method": interaction_method,
    }
    if c1 is not None:
        spec["c1"] = c1
    if c2 is not None:
        spec["c2"] = c2
    if c3 is not None:
        spec["c3"] = c3
    if z_g is not None:
        spec["z_g"] = z_g
    return _check(
        id, name, {"Ec3Steel": spec}, applies_to, limit_state, load_combination_ids, thresholds, description
    )


def ec5_timber_check(
    id: str,
    name: str,
    *,
    service_class: int,
    applies_to: Optional[Dict[str, Any]] = None,
    limit_state: Optional[str] = None,
    gamma_m: Optional[float] = None,
    k_sys: float = 1.0,
    k_cr: float = 0.67,
    k_def: Optional[float] = None,
    include_buckling: bool = True,
    include_ltb: bool = True,
    ltb_effective_length_factor: float = 1.0,
    load_level: str = "Centroid",
    deflection_limit_inst: float = 300.0,
    deflection_limit_fin: float = 250.0,
    load_combination_ids: Optional[List[int]] = None,
    thresholds: Optional[List[float]] = None,
    description: Optional[str] = None,
) -> Dict[str, Any]:
    """A built-in EN 1995-1-1 timber member check of solid rectangles (solid timber, glulam).

    ULS combinations get §6.1–6.3 at the k_mod of their shortest load duration
    (``LoadCase.load_duration``); SLS combinations get w_inst and w_fin, whose creep
    reads each case's ``psi_2``. With ``limit_state=None`` one check covers both.
    ``gamma_m`` omitted: 1.3 solid timber, 1.25 glulam. ``ltb_effective_length_factor``
    is l_ef/l of Table 6.1 (0.9 uniform load, 0.8 point load at midspan);
    ``load_level`` is ``"Centroid"``, ``"CompressionEdge"`` or ``"TensionEdge"``. The
    deflection limits are span divisors: w ≤ L/300 and L/250.
    """
    spec: Dict[str, Any] = {
        "service_class": service_class,
        "k_sys": k_sys,
        "k_cr": k_cr,
        "include_buckling": include_buckling,
        "include_ltb": include_ltb,
        "ltb_effective_length_factor": ltb_effective_length_factor,
        "load_level": load_level,
        "deflection_limit_inst": deflection_limit_inst,
        "deflection_limit_fin": deflection_limit_fin,
    }
    if gamma_m is not None:
        spec["gamma_m"] = gamma_m
    if k_def is not None:
        spec["k_def"] = k_def
    return _check(
        id, name, {"Ec5Timber": spec}, applies_to, limit_state, load_combination_ids, thresholds, description
    )


def _check(
    id,
    name,
    spec,
    applies_to,
    limit_state,
    load_combination_ids,
    thresholds,
    description,
    report_template=None,
):
    d: Dict[str, Any] = {
        "id": id,
        "name": name,
        "applies_to": applies_to or all_members(),
        "spec": spec,
    }
    if limit_state is not None:
        d["limit_state"] = limit_state
    if load_combination_ids:
        d["load_combination_ids"] = list(load_combination_ids)
    if thresholds is not None:
        d["thresholds"] = list(thresholds)
    if description is not None:
        d["description"] = description
    if report_template is not None:
        d["report_template"] = report_template
    _validate_check(d)
    return d


def _validate_check(d: Dict[str, Any]) -> None:
    """Validate a unity-check dict against the GENERATED ``UnityCheckDefinition``
    (the single source of truth from the solver's OpenAPI). Raises ``ValueError``
    on any drift - e.g. an unknown field, or a ``report_template`` misplaced
    inside the ``extra='forbid'`` ``GenericSpec``."""
    try:
        _UnityCheckDefinition(**d)
    except _ValidationError as e:
        raise ValueError(f"Invalid unity check '{d.get('id')}': {e}") from e
