"""Convenience builders - a ready-to-solve model from a few keyword arguments.

These compose the core objects (``Node`` / ``Member`` / ``Section`` / ``LoadCase`` …)
into a solvable :class:`FERS` model, so you can go from an idea to results without
wiring nodes and supports by hand::

    from fers_core import create_beam

    beam = create_beam(6.0, "IPE180", support="simply_supported", udl=10_000)
    beam.run_analysis()
    dy = beam.resultsbundle.loadcases["Load"].displacement_nodes["5"].dy

Units are SI throughout: metres, newtons, newtons/metre.
"""

from __future__ import annotations

from typing import Optional, Union

from .fers.fers import FERS
from .nodes.node import Node
from .members.member import Member
from .members.memberset import MemberSet
from .members.material import Material, is_steel_like
from .members.material_library import MaterialLibrary
from .members.section import Section
from .supports.nodalsupport import NodalSupport
from .loads.nodalload import NodalLoad
from .loads.distributedload import DistributedLoad
from .loads.memberpointload import MemberPointLoad
from .loads.loadcombination import LoadCombination
from .loads.enums import LimitState
from .settings.enums import AnalysisOrder, Dimensionality
from .unity_checks import aisc360_steel_check, ec3_steel_check, all_members

# Nominal EN steel grades (SI). E/G/ρ/α are common to all; only f_y differs.
_STEEL_GRADES = {
    "S235": dict(e_mod=210e9, g_mod=81e9, density=7850, yield_stress=235e6, thermal_expansion=12e-6),
    "S275": dict(e_mod=210e9, g_mod=81e9, density=7850, yield_stress=275e6, thermal_expansion=12e-6),
    "S355": dict(e_mod=210e9, g_mod=81e9, density=7850, yield_stress=355e6, thermal_expansion=12e-6),
    "S460": dict(e_mod=210e9, g_mod=81e9, density=7850, yield_stress=460e6, thermal_expansion=12e-6),
}

_SUPPORTS = ("simply_supported", "cantilever", "fixed")


def _resolve_material(material: Union[str, Material]) -> Material:
    if isinstance(material, Material):
        return material
    grade = str(material).upper().removeprefix("STEEL_")
    if grade in _STEEL_GRADES:
        return Material(name=grade, family="Steel", **_STEEL_GRADES[grade])._mark_preset()
    # A library name, or its class alone: "Timber C24" or "C24", "GL24h".
    wanted = str(material).lower()
    for name in MaterialLibrary.list_available():
        if name.lower() == wanted or name.lower().endswith(" " + wanted):
            return MaterialLibrary.get(name)
    raise ValueError(
        f"Unknown material '{material}'. Steel grades: {', '.join(_STEEL_GRADES)}; or a "
        "MaterialLibrary name such as 'C24' or 'GL24h'; or pass a Material object."
    )


def _require_steel(material: Material, builder: str) -> None:
    if is_steel_like(material):
        return
    what = (material.family or "not steel").lower()
    if what == "timber":
        advice = (
            "build the model with create_beam and add unity_checks.ec5_timber_check, the EN 1995-1-1 check."
        )
    elif what == "concrete":
        advice = (
            "build the model with create_beam, give its section a SectionReinforcement and add "
            "unity_checks.ec2_concrete_check (EN 1992-1-1) or aci318_concrete_check (ACI 318-19)."
        )
    else:
        advice = "FERS has no check for it yet: build the model with create_beam and read its forces."
    raise ValueError(f"{builder} checks steel members, and {material.name} is {what}: {advice}")


def _resolve_section(section: Union[str, Section], material: Material) -> Section:
    if isinstance(section, Section):
        return section
    # Named library section (IPE/HEA/UPE/RHS/CHS/…, UB/UC/PFC, W/HP). `Section.from_name`
    # needs the optional `sectionproperties` dependency to compute properties.
    return Section.from_name(str(section), material)


def create_beam(
    span: float,
    section: Union[str, Section],
    *,
    material: Union[str, Material] = "S235",
    support: str = "simply_supported",
    udl: Optional[float] = None,
    point_load: Optional[float] = None,
    point_position: Optional[float] = None,
    n_elements: int = 8,
    load_case_name: str = "Load",
) -> FERS:
    """Build a ready-to-solve single-span beam.

    Args:
        span: Beam length in metres.
        section: A :class:`Section`, or a European section name such as ``"IPE180"``.
        material: A :class:`Material`, or a steel grade - ``"S235"``, ``"S275"``,
            ``"S355"`` or ``"S460"`` - or a :class:`MaterialLibrary` name such as
            ``"C24"`` or ``"GL24h"`` (timber: mean stiffness; ``ec5_timber_check`` adds creep).
        support: ``"simply_supported"`` (pin + roller, both held against twist),
            ``"cantilever"`` (fixed at the start), or ``"fixed"`` (fixed–fixed).
        udl: Uniformly distributed load in N/m, downward (−Y), over the whole span.
        point_load: Point load in N, downward (−Y).
        point_position: Fraction along the span (0..1) for the point load; snapped
            to the nearest node. Defaults to the tip (1.0) for a cantilever, else
            mid-span (0.5).
        n_elements: Number of finite elements along the span (default 8).
        load_case_name: Name of the created load case.

    Returns:
        A :class:`FERS` model - call ``.run_analysis()`` and read ``.resultsbundle``.

    Note:
        Nothing holds the beam sideways between its supports, so the lowest buckling and
        vibration modes are often sideways ones. For a beam that a deck holds in its plane, set
        ``settings.analysis_options.dimensionality = Dimensionality.TWO_DIMENSIONAL``.
        The loads pass through the shear centre: they do not twist a channel or an angle, unless
        ``include_shear_center_coupling`` is set to True. A fixed end leaves the section free to
        warp, the safe side for buckling.
    """
    if span <= 0:
        raise ValueError("span must be a positive length in metres.")
    support = str(support).lower()
    if support not in _SUPPORTS:
        raise ValueError(f"support must be one of {_SUPPORTS}; got {support!r}.")
    n = max(2, int(n_elements))

    mat = _resolve_material(material)
    sec = _resolve_section(section, mat)

    calc = FERS()
    # First order and no twist, as a textbook has it, but not in 2D: a beam on two
    # supports buckles and vibrates sideways first, and an angle sags sideways too.
    calc.settings.analysis_options.order = AnalysisOrder.LINEAR
    calc.settings.analysis_options.include_shear_center_coupling = False

    nodes = [Node(span * i / n, 0.0, 0.0) for i in range(n + 1)]

    # NodalSupport() holds all six directions, not warping; free only what each support type needs.
    if support in ("cantilever", "fixed"):
        nodes[0].nodal_support = NodalSupport()
        if support == "fixed":
            nodes[-1].nodal_support = NodalSupport()
    else:  # simply_supported: pin + roller (free axial X), both held against twist (RX)
        nodes[0].nodal_support = NodalSupport(rotation_conditions={"Y": "Free", "Z": "Free"})
        nodes[-1].nodal_support = NodalSupport(
            displacement_conditions={"X": "Free"},
            rotation_conditions={"Y": "Free", "Z": "Free"},
        )

    members = [
        Member(
            start_node=nodes[i],
            end_node=nodes[i + 1],
            section=sec,
            classification="Beam",
        )
        for i in range(n)
    ]
    calc.add_member_set(MemberSet(members=members, classification="Beam"))

    lc = calc.create_load_case(name=load_case_name)
    if udl is not None:
        for m in members:
            DistributedLoad(member=m, load_case=lc, magnitude=udl, direction=(0.0, -1.0, 0.0))
    if point_load is not None:
        pos = point_position
        if pos is None:
            pos = 1.0 if support == "cantilever" else 0.5
        idx = min(max(round(pos * n), 0), n)
        NodalLoad(node=nodes[idx], load_case=lc, magnitude=point_load, direction=(0.0, -1.0, 0.0))

    return calc


def check_beam(
    span: float,
    section: Union[str, Section],
    *,
    material: Union[str, Material] = "S235",
    support: str = "simply_supported",
    udl: Optional[float] = None,
    point_load: Optional[float] = None,
    point_position: Optional[float] = None,
    load_kN_per_m: Optional[float] = None,
    point_load_kN: Optional[float] = None,
    restrained: bool = False,
    c1: Optional[float] = None,
    uls_factor: Optional[float] = None,
    check_id: Optional[str] = None,
    check_name: Optional[str] = None,
    code: str = "EC3",
    design_method: str = "LRFD",
) -> FERS:
    """Build a beam with a full steel member check: EN 1993-1-1 (``code="EC3"``) or
    AISC 360-22 (``code="AISC 360-22"``, in ``design_method`` "LRFD" or "ASD").

    A single-member span, so buckling lengths default to the full span. Adds a ULS
    load combination (``uls_factor`` × the load) and the code's unity check over
    the member. After ``.run_analysis()``, read ``.unity_check_results()`` for the
    governing utilization and the per-rule trace.

    Args:
        span: Beam length in metres.
        section: A :class:`Section` or a European section name (e.g. ``"IPE300"``).
            Named sections carry the elastic/plastic moduli and warping constant
            the EC3 check needs.
        material: A :class:`Material` or a steel grade (``"S235"`` … ``"S460"``; ``"steel_S355"``
            as FERS Cloud's tools spell it is read too).
        support: ``"simply_supported"``, ``"cantilever"`` or ``"fixed"``.
        udl: Characteristic uniformly distributed load in N/m, downward (−Y). FERS Cloud's
            hosted ``check_beam`` takes its ``udl`` in kN/m: use ``load_kN_per_m`` for that.
        point_load: Characteristic point load in N, downward (−Y).
        point_position: Fraction along the span (0..1) for the point load; defaults
            to the tip (1.0) for a cantilever, else mid-span (0.5).
        load_kN_per_m: ``udl`` in kN/m. Give one of the two.
        point_load_kN: ``point_load`` in kN. Give one of the two.
        restrained: ``True`` when the compression flange is continuously restrained
            laterally (decking, a slab): the lateral-torsional buckling check (6.3.2) is
            left out, and the model is solved in 2D, in the plane of the beam.
        c1: Moment-gradient factor C1 for the critical moment of 6.3.2 (1.0 for a
            uniform moment, 1.13 for a uniform load on a simple span). Omitted, the
            solver takes the critical moment from the beam's own moment diagram. Under
            AISC 360 it is C_b (F1-1), omitted taken from the moment diagram.
        uls_factor: Load factor applied in the load combination. Default 1.5, the
            imposed-load factor of EN 1990 (pass 1.35 for a permanent load); under AISC 360
            1.6, ASCE 7's on a live load in LRFD, and 1.0 in ASD.
        check_id: Identifier for the unity check ("ec3" or "aisc360" when omitted).
        check_name: Display title for the unity check.
        code: "EC3" or "AISC 360-22" ("AISC" and "AISC 360" are read too). An AISC
            check needs the section's ``profile``, which named sections carry.
        design_method: "LRFD" or "ASD", for AISC 360.

    Returns:
        A :class:`FERS` model - call ``.run_analysis()`` then ``.unity_check_results()``.

    Note:
        Covers cross-section resistance (bending, shear, N+M), shear buckling of a slender
        web (EN 1993-1-5) and lateral-torsional buckling (6.3.2), on the actual strong
        (major) axis - verified against hand calculations. The loads act on the beam's axis,
        beside the shear centre of a channel or an angle: they twist it, which adds to its sag,
        and the check's message says that this torsion is not checked. Requires
        ``fers_calculations >= 0.2.42`` (the major-axis LTB fix); an older solver reports
        the LTB row as 0.
    """
    if span <= 0:
        raise ValueError("span must be a positive length in metres.")
    if c1 is not None and c1 <= 0:
        raise ValueError("c1 must be a positive number (1.0 is a uniform moment).")
    if load_kN_per_m is not None:
        if udl is not None:
            raise ValueError("give udl (N/m) or load_kN_per_m, not both.")
        udl = load_kN_per_m * 1e3
    if point_load_kN is not None:
        if point_load is not None:
            raise ValueError("give point_load (N) or point_load_kN, not both.")
        point_load = point_load_kN * 1e3
    support = str(support).lower()
    if support not in _SUPPORTS:
        raise ValueError(f"support must be one of {_SUPPORTS}; got {support!r}.")

    aisc = str(code).replace(" ", "").upper() in ("AISC", "AISC360", "AISC360-22")
    if not aisc and str(code).upper() not in ("EC3", "EN1993-1-1", "EN 1993-1-1"):
        raise ValueError(f"code must be 'EC3' or 'AISC 360-22'; got {code!r}.")
    asd = str(design_method).upper() == "ASD"
    if str(design_method).upper() not in ("LRFD", "ASD"):
        raise ValueError(f"design_method must be 'LRFD' or 'ASD'; got {design_method!r}.")
    if uls_factor is None:
        uls_factor = (1.0 if asd else 1.6) if aisc else 1.5

    mat = _resolve_material(material)
    _require_steel(mat, "check_beam")
    sec = _resolve_section(section, mat)

    calc = FERS()
    if restrained:
        # What holds the flange along its length keeps the beam in its plane.
        calc.settings.analysis_options.dimensionality = Dimensionality.TWO_DIMENSIONAL
    calc.settings.analysis_options.order = AnalysisOrder.LINEAR

    n1 = Node(0.0, 0.0, 0.0)
    n2 = Node(span, 0.0, 0.0)
    if support in ("cantilever", "fixed"):
        n1.nodal_support = NodalSupport()
        if support == "fixed":
            n2.nodal_support = NodalSupport()
    else:
        n1.nodal_support = NodalSupport(rotation_conditions={"Y": "Free", "Z": "Free"})
        n2.nodal_support = NodalSupport(
            displacement_conditions={"X": "Free"},
            rotation_conditions={"Y": "Free", "Z": "Free"},
        )

    member = Member(start_node=n1, end_node=n2, section=sec, classification="Beam")
    calc.add_member_set(MemberSet(members=[member], classification="Beam"))

    lc = calc.create_load_case(name="Q")
    if udl is not None:
        DistributedLoad(member=member, load_case=lc, magnitude=udl, direction=(0.0, -1.0, 0.0))
    if point_load is not None:
        pos = point_position
        if pos is None:
            pos = 1.0 if support == "cantilever" else 0.5
        MemberPointLoad(
            member=member,
            load_case=lc,
            magnitude=point_load,
            direction=(0.0, -1.0, 0.0),
            position=pos,
        )

    calc.add_load_combination(
        LoadCombination(
            name="ASD" if aisc and asd else "ULS",
            load_cases_factors={lc: uls_factor},
            check="ULS",
            limit_state=LimitState.ULS,
            design_basis="AllowableStress" if aisc and asd else None,
        )
    )
    if aisc:
        method = "ASD" if asd else "LRFD"
        calc.add_unity_check(
            aisc360_steel_check(
                check_id or "aisc360",
                check_name or f"AISC 360-22 member check ({method})",
                design_method="Asd" if asd else "Lrfd",
                # One span on its supports: nothing sways.
                braced_frame=True,
                cb=c1,
                include_ltb=not restrained,
                applies_to=all_members(),
            )
        )
        return calc
    calc.add_unity_check(
        ec3_steel_check(
            check_id or "ec3",
            check_name or "EN 1993-1-1 member check",
            applies_to=all_members(),
            limit_state="ULS",
            include_ltb=not restrained,
            c1=c1,
        )
    )
    return calc


def check_strut(
    length: float,
    section: Union[str, Section],
    *,
    material: Union[str, Material] = "S235",
    axial_load: float = 1.0,
    k_y: float = 1.0,
    k_z: float = 1.0,
    k_t: float = 1.0,
    gamma_m0: float = 1.0,
    gamma_m1: float = 1.0,
    check_id: str = "ec3",
    check_name: str = "EN 1993-1-1 compression check",
) -> FERS:
    """Build a concentrically loaded strut with an EN 1993-1-1 compression check.

    The compression counterpart to :func:`check_beam`: a single pin-ended member
    carrying pure axial compression, so §6.3.1 flexural buckling and §6.3.1.4
    torsional-flexural buckling are the checks that decide it. Both ends are held
    against translation and against twist, and free to rotate about both bending
    axes - the fork-supported strut the buckling curves are written for.

    Because there is no moment, every sub-check is linear in the axial force, so
    the allowable load follows from one solve without iterating::

        strut = check_strut(2.5, my_section, material="S355", axial_load=1_000.0)
        strut.run_analysis()
        n_allow = strut.compression_capacity()

    Args:
        length: System length in metres. With no `buckling_restraints` on the set
            this is also the buckling length, scaled by `k_y`/`k_z`.
        section: A :class:`Section`, or a European section name (e.g. ``"IPE300"``).
            The ``Section.create_*`` factories fill in the buckling curves and, for an
            I, a rectangular or a round hollow section, the plate sizes the check
            classifies the section from for each load combination. A channel or an
            angle has none: give it ``classify_for="compression"`` for its class and
            effective area, or the check assumes class 1 and says so.
        material: A :class:`Material` or a grade name (``"S235"`` … ``"S460"``).
        axial_load: Compression in newtons. Any positive value works; the
            utilization scales linearly with it.
        k_y: Effective-length factor about local y (`L_cr,y = k_y * length`).
        k_z: Effective-length factor about local z.
        k_t: Effective-length factor for twist (`L_T = k_t * length`), which
            §6.3.1.4 forms `N_cr,T` from. It is deliberately separate from
            `k_y`/`k_z`: torsional restraint comes from what holds the section
            against twisting, not from what holds it against deflecting, and a
            member braced about one bending axis is routinely unbraced against
            twist. Left at 1.0 the torsional length is the member length, which
            is what the fork supports this builder applies actually provide.
        gamma_m0: Partial factor for cross-section resistance.
        gamma_m1: Partial factor for member buckling resistance.
        check_id: Identifier for the unity check.
        check_name: Display title for the unity check.

    Returns:
        A :class:`FERS` model - call ``.run_analysis()``, then
        ``.compression_capacity()`` or ``.unity_check_results()``.
    """
    if length <= 0:
        raise ValueError("length must be a positive length in metres.")
    if axial_load <= 0:
        raise ValueError("axial_load must be positive (a compression, in newtons).")

    mat = _resolve_material(material)
    _require_steel(mat, "check_strut")
    sec = _resolve_section(section, mat)

    calc = FERS()
    calc.settings.analysis_options.order = AnalysisOrder.LINEAR

    # Fork supports: translation and twist held, both bending rotations free.
    # Leaving RX free at either end would make the strut a torsional mechanism,
    # which is also the mode 6.3.1.4 is about - the model has to hold it while
    # the check accounts for it.
    n1 = Node(0.0, 0.0, 0.0)
    n1.nodal_support = NodalSupport(
        displacement_conditions={"X": "Fixed", "Y": "Fixed", "Z": "Fixed"},
        rotation_conditions={"X": "Fixed", "Y": "Free", "Z": "Free"},
    )
    n2 = Node(length, 0.0, 0.0)
    n2.nodal_support = NodalSupport(
        displacement_conditions={"X": "Free", "Y": "Fixed", "Z": "Fixed"},
        rotation_conditions={"X": "Fixed", "Y": "Free", "Z": "Free"},
    )

    member = Member(start_node=n1, end_node=n2, section=sec, classification="Column")
    member_set = MemberSet(members=[member], classification="Column")
    if k_y != 1.0:
        member_set.effective_length_factor_y = k_y
    if k_z != 1.0:
        member_set.effective_length_factor_z = k_z
    if k_t != 1.0:
        # The engine resolves the torsional length from buckling_length_t first,
        # then from torsional restraints, then from the member length - there is
        # no effective_length_factor_t, so this is set as a length.
        member_set.buckling_length_t = k_t * length
    calc.add_member_set(member_set)

    lc = calc.create_load_case(name="N")
    NodalLoad(node=n2, load_case=lc, magnitude=axial_load, direction=(-1.0, 0.0, 0.0))

    calc.add_load_combination(
        LoadCombination(
            name="ULS",
            load_cases_factors={lc: 1.0},
            check="ULS",
            limit_state=LimitState.ULS,
        )
    )
    calc.add_unity_check(
        ec3_steel_check(
            check_id,
            check_name,
            applies_to=all_members(),
            limit_state="ULS",
            gamma_m0=gamma_m0,
            gamma_m1=gamma_m1,
            include_buckling=True,
            # No moment anywhere, so there is nothing for §6.3.2 to check.
            include_ltb=False,
        )
    )
    return calc
