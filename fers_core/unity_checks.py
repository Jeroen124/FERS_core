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
    calc.add_unity_check(ec2_concrete_check("ec2", "EC2 concrete member"))
    calc.add_unity_check(aci318_concrete_check("aci", "ACI 318-19 concrete"))
    calc.add_unity_check(ec3_joint_check("fin", "Fin plate", "ShearPlate", ends=[(2, "start")], ...))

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

from typing import Any, Dict, Iterable, List, Optional, Union

from pydantic import ValidationError as _ValidationError

from .solids.faces import face_numbers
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


SOLID_MEASURES = ("VonMises", "PrincipalMax", "PrincipalMin")


def solid_stress(
    measure: str = "VonMises", faces: Union[int, Iterable[int]] = (), exclude_singularities: bool = False
) -> Dict[str, Any]:
    """The greatest stress of a solid body, or of its ``faces`` alone: ``"VonMises"``,
    ``"PrincipalMax"``, or ``"PrincipalMin"``, the most compression, below zero.

    ``exclude_singularities`` reads past the places where a finer mesh only makes a stress
    higher: at a sharp inner edge and where a support ends. Check those by hand."""
    if measure not in SOLID_MEASURES:
        raise ValueError(f"Unknown measure {measure!r}. Known: {', '.join(SOLID_MEASURES)}.")
    inner: Dict[str, Any] = {"measure": measure}
    if numbers := face_numbers(faces):
        inner["faces"] = numbers
    if exclude_singularities:
        inner["exclude_singularities"] = True
    return {"Quantity": {"SolidStress": inner}}


def constant(value: float) -> Dict[str, Any]:
    """A number beside quantities that the check reads in SI, whatever the units of the model:
    ``355e6`` for a yield strength of 355 N/mm²."""
    return {"Quantity": {"Constant": float(value)}}


def expr(expression: str) -> Dict[str, Any]:
    """A variable bound to a sub-expression over earlier variables."""
    return {"Expression": expression}


def var(name: str, source: Dict[str, Any]) -> Dict[str, Any]:
    return {"name": name, "source": source}


# entity selectors

MEMBER_ENDS = ("start", "end")


def all_members() -> Dict[str, Any]:
    return {"type": "AllMembers"}


def members(ids: List[int]) -> Dict[str, Any]:
    return {"type": "Members", "ids": list(ids)}


def member_sets(ids: List[int]) -> Dict[str, Any]:
    return {"type": "MemberSets", "ids": list(ids)}


def classification(value: str) -> Dict[str, Any]:
    return {"type": "MemberClassification", "value": value}


def member_ends(*ends: Any) -> Dict[str, Any]:
    """The ends a joint check looks at: ``member_ends((2, "start"), (3, "end", 1))``.

    The third value is the member that carries the end. The check finds it by itself where
    one line of members crosses the end at its node, and asks for it where there are more.
    """
    out = []
    for member_id, end, *supporting in ends:
        name = str(end).lower()
        if name not in MEMBER_ENDS:
            raise ValueError(f"A member end is one of {MEMBER_ENDS}; got {end!r}")
        ref: Dict[str, Any] = {"member_id": member_id, "end": name}
        if supporting:
            ref["supporting_member"] = supporting[0]
        out.append(ref)
    return {"type": "MemberEnds", "ends": out}


def all_plates() -> Dict[str, Any]:
    return {"type": "AllPlates"}


def plate_surfaces(ids: List[int]) -> Dict[str, Any]:
    return {"type": "PlateSurfaces", "ids": list(ids)}


def plate_elements(ids: List[int]) -> Dict[str, Any]:
    return {"type": "PlateElements", "ids": list(ids)}


def all_solids() -> Dict[str, Any]:
    return {"type": "AllSolids"}


def solid_bodies(ids: List[int]) -> Dict[str, Any]:
    return {"type": "SolidBodies", "ids": list(ids)}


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
    """A built-in EN 1993-1-1 steel member check (§6.2 + §6.3).

    The cross-section class is the one in `Section.ec3`, else it is worked out from
    `Section.profile` for the forces of each combination. With neither, class 1 is assumed.
    The result's `message` names the class and which of the three it is.

    A slender web of an I or wall of a rectangular tube is checked for shear buckling
    (EN 1993-1-5 §5, §7.1) from `Section.profile`, also when `include_buckling` is False:
    with stiffeners at the supports and none between them. The `message` says so, or that it
    is not checked.
    """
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
    deflection limits are span divisors: w ≤ L/300 and L/250. The deflection of a
    cantilever reads NotChecked, unless it is over the limit already.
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


JOINTS = ("ShearPlate", "AngleCleats", "Gusset", "EndPlate", "BasePlate")


def ec3_joint_check(
    id: str,
    name: str,
    joint: str,
    *,
    ends: Any,
    gamma_m0: float = 1.0,
    gamma_m1: float = 1.0,
    gamma_m2: float = 1.25,
    limit_state: Optional[str] = "ULS",
    load_combination_ids: Optional[List[int]] = None,
    thresholds: Optional[List[float]] = None,
    description: Optional[str] = None,
    **design: Any,
) -> Dict[str, Any]:
    """A built-in EN 1993-1-8 check of a bolted steel joint at member ends (engine >= 0.2.184).

    ``joint`` is "EndPlate" (a moment joint on a column flange, or a splice), "ShearPlate"
    (a fin plate), "AngleCleats", "Gusset" (a brace) or "BasePlate". ``ends`` is what
    `member_ends` gives, or a list of ``(member_id, "start" | "end")``. The other arguments are
    the joint's sizes, by the names in ``types.pydantic_models`` (``EndPlateJoint`` and so on),
    in the model's own units::

        ec3_joint_check("corner", "Corner", "EndPlate", ends=[(2, "start")],
                        bolts={"diameter": 0.020, "grade": "8.8"}, gauge=0.10,
                        row_levels=[-0.045, 0.065, 0.235], plate_width=0.17, plate_thickness=0.02,
                        extension_top=0.09, extension_bottom=0.015,
                        flange_weld_throat=0.006, web_weld_throat=0.004)

    The result has a row for each bolt row, plate and weld. An end plate and a base plate also
    give S_j,ini, for a `MemberHinge` or a support: the solve does not read the joint. A force the
    joint is not made for (bending about the weak axis, torsion) reads NotChecked, and so does how
    anchors in tension hold in the concrete (EN 1992-4).
    """
    if joint not in JOINTS:
        raise ValueError(f"Unknown joint '{joint}'. Known: {', '.join(JOINTS)}.")
    spec = {
        "gamma_m0": gamma_m0,
        "gamma_m1": gamma_m1,
        "gamma_m2": gamma_m2,
        "joint": {joint: {key: value for key, value in design.items() if value is not None}},
    }
    return _check(
        id,
        name,
        {"Ec3Joint": spec},
        ends if isinstance(ends, dict) else member_ends(*ends),
        limit_state,
        load_combination_ids,
        thresholds,
        description,
    )


MEMBER_ROLES = ("Beam", "Column")


def ec2_concrete_check(
    id: str,
    name: str,
    *,
    applies_to: Optional[Dict[str, Any]] = None,
    limit_state: Optional[str] = None,
    gamma_c: Optional[float] = None,
    gamma_s: Optional[float] = None,
    alpha_cc: float = 1.0,
    alpha_ct: float = 1.0,
    member_role: Optional[str] = None,
    braced: bool = False,
    include_second_order: bool = True,
    cot_theta: Optional[float] = None,
    axis_distance: Optional[float] = None,
    creep_coefficient: Optional[float] = None,
    shrinkage_strain: Optional[float] = None,
    relative_humidity: float = 50.0,
    age_at_loading: float = 28.0,
    w_max: Optional[float] = None,
    deflection_limit: float = 250.0,
    limit_concrete_stress: bool = False,
    interaction_surface: bool = False,
    punching_beta: Optional[float] = None,
    punching_support_width: Optional[float] = None,
    load_combination_ids: Optional[List[int]] = None,
    thresholds: Optional[List[float]] = None,
    description: Optional[str] = None,
) -> Dict[str, Any]:
    """A built-in EN 1992-1-1 check of reinforced concrete: members and slabs.

    The bars and links are the section's (``Section.reinforcement``), the concrete
    the material's (``Material.concrete``). A section other than a solid rectangle
    or circle is read from its outline (``Section.shape_path``), needs its bars and
    counts a flange as wide as it is drawn. An L or a Z reads NotChecked.

    ULS and accidental combinations get bending with axial force, shear and, in a
    first-order solve, the imperfection and the nominal curvature of a slender
    member (``braced`` chooses C and M_0e); SLS combinations get stresses, the crack
    width against ``w_max`` and the deflection against L / ``deflection_limit``, both
    under the loads that stay (each case's ``psi_2``). The deflection of a cantilever reads NotChecked, unless
    it is over the limit already. Every result states the reinforcement the forces
    ask for; a section without bars reads NotChecked with that.

    A column's l_0 is the length of its member set, as if both ends were held
    sideways. One that holds the frame against sway buckles over more: give its
    set ``buckling_length_y``/``_z``. In a first-order solve the result's message
    says when none is given, unless ``braced`` is True. In a second-order solve,
    the default of ``AnalysisOptions``, the check adds neither an imperfection nor
    a second-order moment: the model must carry the imperfections.

    The partial factors and ``alpha_cc``, ``alpha_ct`` default to the recommended
    values: set them for a National Annex (the UK takes ``alpha_cc=0.85``).
    ``member_role`` is ``"Beam"`` or ``"Column"`` for the limits of section 9;
    omitted, the axial force decides. ``creep_coefficient`` and
    ``shrinkage_strain`` omitted: Annex B from ``relative_humidity`` (%) and
    ``age_at_loading`` (days). ``axis_distance`` and ``w_max`` are in the model's
    length unit (omitted: 45 mm and 0.3 mm). ``interaction_surface`` checks a
    rectangle bent both ways as every other shape, against the resistance in the
    direction of its moment, instead of by the simplified (5.39).

    On plates (``applies_to=all_plates()``, ``plate_surfaces([...])`` or
    ``plate_elements([...])``, engine >= 0.2.149) the bars are the plate's
    (``PlateReinforcement``): each layer meets its design moment with the twisting
    moment in it, and the result holds bending, shear without links and the
    detailing of section 9, at SLS stresses and crack width, and the steel per
    width each layer needs. Moments are read in the span by the elements' nodes,
    along walls, beams and fixed edges, and beside a column or past the end of a
    wall as the mean over a strip, a quarter of the shorter span to each side: give
    a slab eight elements or more from support to support, twelve from column to
    column. An element too coarse to tell reads NotChecked, with the width
    that settles it. After the plates comes one result per node where a
    column or a point support carries the slab: punching (6.4), with
    ``punching_beta`` for the moment the column takes (omitted: 1.15 inside, 1.4
    at an edge, 1.5 at a corner) and ``punching_support_width``, the side of the
    area a point support carries the slab on (a column has its section's).
    """
    if member_role is not None and member_role not in MEMBER_ROLES:
        raise ValueError(f"Unknown member_role '{member_role}'. Known: {', '.join(MEMBER_ROLES)}.")
    spec: Dict[str, Any] = {
        "alpha_cc": alpha_cc,
        "alpha_ct": alpha_ct,
        "braced": braced,
        "include_second_order": include_second_order,
        "relative_humidity": relative_humidity,
        "age_at_loading": age_at_loading,
        "deflection_limit": deflection_limit,
        "limit_concrete_stress": limit_concrete_stress,
    }
    optional = {
        "gamma_c": gamma_c,
        "gamma_s": gamma_s,
        "member_role": member_role,
        "cot_theta": cot_theta,
        "axis_distance": axis_distance,
        "creep_coefficient": creep_coefficient,
        "shrinkage_strain": shrinkage_strain,
        "w_max": w_max,
        "interaction_surface": interaction_surface or None,
        "punching_beta": punching_beta,
        "punching_support_width": punching_support_width,
    }
    spec.update({key: value for key, value in optional.items() if value is not None})
    return _check(
        id,
        name,
        {"Ec2Concrete": spec},
        applies_to,
        limit_state,
        load_combination_ids,
        thresholds,
        description,
    )


AISC_DESIGN_METHODS = ("Lrfd", "Asd")
AISC_STABILITY_METHODS = ("DirectAnalysis", "EffectiveLength")


def aisc360_steel_check(
    id: str,
    name: str,
    *,
    design_method: str = "Lrfd",
    stability_method: str = "DirectAnalysis",
    braced_frame: bool = False,
    cb: Optional[float] = None,
    net_area_factor: Optional[float] = None,
    include_buckling: bool = True,
    include_ltb: bool = True,
    applies_to: Optional[Dict[str, Any]] = None,
    limit_state: Optional[str] = None,
    load_combination_ids: Optional[List[int]] = None,
    thresholds: Optional[List[float]] = None,
    description: Optional[str] = None,
) -> Dict[str, Any]:
    """A built-in AISC 360-22 steel member check: tension (D), compression (E),
    flexure (F), shear (G) and the H1.1 interaction.

    ``design_method`` "Lrfd" reads the ASCE 7 §2.3 combinations, "Asd" those
    with design basis "AllowableStress" (§2.4). The section needs a ``profile``
    (its plate thicknesses), which the check classifies (Table B4.1).
    ``stability_method`` "DirectAnalysis" takes K = 1 and wants a second-order
    solve with ``direct_analysis`` on; "EffectiveLength" reads the member
    set's buckling lengths and factors. ``braced_frame`` lets a first-order
    solve check members in compression with B1 alone. ``net_area_factor``
    (A_e/A_g) turns on tension rupture, with the material's ``ultimate_stress``.
    """
    method = next((m for m in AISC_DESIGN_METHODS if m.lower() == design_method.lower()), None)
    if method is None:
        raise ValueError(f"design_method must be one of {AISC_DESIGN_METHODS}; got {design_method!r}")
    stability = next((m for m in AISC_STABILITY_METHODS if m.lower() == stability_method.lower()), None)
    if stability is None:
        raise ValueError(
            f"stability_method must be one of {AISC_STABILITY_METHODS}; got {stability_method!r}"
        )
    spec: Dict[str, Any] = {
        "design_method": method,
        "stability_method": stability,
        "braced_frame": braced_frame,
        "include_buckling": include_buckling,
        "include_ltb": include_ltb,
    }
    if cb is not None:
        spec["cb"] = cb
    if net_area_factor is not None:
        spec["net_area_factor"] = net_area_factor
    return _check(
        id,
        name,
        {"Aisc360Steel": spec},
        applies_to,
        limit_state,
        load_combination_ids,
        thresholds,
        description,
    )


ACI_TRANSVERSE = ("Tied", "Spiral")


def aci318_concrete_check(
    id: str,
    name: str,
    *,
    member_role: Optional[str] = None,
    transverse: str = "Tied",
    axis_distance: Optional[float] = None,
    braced: bool = False,
    include_slenderness: bool = True,
    beta_dns: Optional[float] = None,
    deflection_limit: float = 240.0,
    live_deflection_limit: float = 360.0,
    sustained_months: Optional[float] = None,
    punching_support_width: Optional[float] = None,
    applies_to: Optional[Dict[str, Any]] = None,
    limit_state: Optional[str] = None,
    load_combination_ids: Optional[List[int]] = None,
    thresholds: Optional[List[float]] = None,
    description: Optional[str] = None,
) -> Dict[str, Any]:
    """A built-in ACI 318-19 check of reinforced concrete: members with a solid rectangle, and slabs.

    The bars and stirrups are the section's (``Section.reinforcement``; ``f_yk``
    is f_y, omitted Grade 60), f'c the material's
    (``ConcreteProperties(fc_prime=...)``). Strength combinations
    (``FERS.generate_asce7_combinations``) get axial force with flexure, shear and
    the limits on bars, stirrups and ties; SLS combinations get the bar spacing for
    crack control and the deflections of Table 24.2.2, split by each load case's
    ``action`` and ``psi_2`` (the sustained share). Every result states the
    reinforcement the forces ask for; a section without bars reads NotChecked with
    that.

    ``member_role`` is ``"Beam"`` or ``"Column"``; omitted, a member with P_u over
    0.10·f'c·A_g is a column, and so is one in compression that stands upright in a
    model with self-weight. ``transverse`` ("Tied" or "Spiral") sets φ and P_n,max
    of a column. The moments of a slender column are magnified (§6.6.4), in rows of
    their own: in a first-order solve along its buckling length, only in a frame
    ``braced`` against sway (else a slender one reads NotChecked); in a second-order
    solve between its own two nodes. ``beta_dns`` is the sustained share of its axial
    force (omitted: 0.6); ``include_slenderness=False`` leaves the magnifier out.
    ``deflection_limit`` and ``live_deflection_limit`` are the n of L/n on the
    deflection after the nonstructural elements are attached (the live load's and
    λ_Δ times the sustained loads') and on the immediate live-load deflection;
    ``sustained_months`` sets ξ (omitted: five years). The deflection of a cantilever
    reads NotChecked, unless it is over the limit already.
    ``axis_distance``, from a face to its bar centres where the face has no bars,
    is in the model's length unit (omitted: 2.5 in, in a slab 1.375 in).

    On plates (``applies_to=all_plates()``, ``plate_surfaces([...])`` or
    ``plate_elements([...])``) the bars are the plate's (``PlateReinforcement``):
    flexure with the twisting moment in it, one-way shear, the least steel and the
    bar spacing. The moments are followed over each element, so that a strip reads
    right on a coarse mesh. Beside a column the moment is the mean over the column
    strip (§8.4.1.5), and past the end of a wall over a strip as wide. What a mesh
    cannot show, one element between two supports that take a moment or three from
    column to column, reads NotChecked.
    ``one_way_span`` on the reinforcement asks no bars for a face that only the
    slab's twist stretches, nor for Poisson's share across the span. After the
    plates comes one result per node where a column or a point support carries the
    slab: two-way shear with the moment the column passes (§22.6, §8.4.4.2), the
    bars over it, and one-way shear across the slab. A point support needs
    ``punching_support_width``, the side of the area it carries the slab on. So does
    a column of steel or timber: there it is the side of its base or cap plate
    (§13.2.7).
    """
    if member_role is not None and member_role not in MEMBER_ROLES:
        raise ValueError(f"Unknown member_role '{member_role}'. Known: {', '.join(MEMBER_ROLES)}.")
    if transverse not in ACI_TRANSVERSE:
        raise ValueError(f"Unknown transverse '{transverse}'. Known: {', '.join(ACI_TRANSVERSE)}.")
    spec: Dict[str, Any] = {
        "transverse": transverse,
        "braced": braced,
        "include_slenderness": include_slenderness,
        "deflection_limit": deflection_limit,
        "live_deflection_limit": live_deflection_limit,
    }
    optional = {
        "member_role": member_role,
        "axis_distance": axis_distance,
        "beta_dns": beta_dns,
        "sustained_months": sustained_months,
        "punching_support_width": punching_support_width,
    }
    spec.update({key: value for key, value in optional.items() if value is not None})
    return _check(
        id,
        name,
        {"Aci318Concrete": spec},
        applies_to,
        limit_state,
        load_combination_ids,
        thresholds,
        description,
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
