import math
from typing import Any, Dict, List, Optional, Union
from ..result_requests import ResultRequest
from ..settings.enums import (
    AnalysisOrder,
    Dimensionality,
    NonlinearMethod,
    PdeltaFormulation,
    PdeltaMode,
    ResultBlock,
    RigidStrategy,
)


class AnalysisOptions:
    """Solver analysis options; None-valued fields defer to engine defaults.

    P-Delta migration hint: the engine's default ``pdelta_mode`` is ``FULL``
    (P-Delta amplification in all directions). Most commercial solvers use an
    in-plane-only sway approach - for parity, set it explicitly::

        AnalysisOptions(pdelta_mode=PdeltaMode.IN_PLANE_ONLY)

    The two modes diverge most on braced structures with
    tension-only diagonals. NOTE: ``pdelta_mode`` (with ``nonlinear_method``,
    ``pdelta_formulation``, ``pdelta_suppress_axes``) is expressible here since
    fers_core 0.1.70 - wires built with ≤ 0.1.69 builder objects always ran
    the engine default ``FULL``, even when the author intended
    ``IN_PLANE_ONLY``.

    Result filtering (engine >= 0.2.48): ``result_filter`` is a whitelist of
    result blocks to emit - ``None`` (default) returns the full output. The
    smallest set that still feeds a full unity-check pipeline is::

        AnalysisOptions(result_filter=[
            ResultBlock.LOCAL_ENVELOPES,
            ResultBlock.LOCAL_END_FORCES,
            ResultBlock.LOCAL_DISPLACEMENTS,
            ResultBlock.NODE_DISPLACEMENTS,
            ResultBlock.REACTIONS,
        ])

    which shrinks large responses ~60%. A token names the block it *keeps*,
    not the check it serves - dropping ``LOCAL_END_FORCES`` or
    ``LOCAL_DISPLACEMENTS`` silently zeroes start-node-force / chord-deflection
    checks (no crash), while dropping ``NODE_DISPLACEMENTS`` is a hard
    ``KeyError`` on node-displacement checks. An empty list is a maximal strip;
    the sampled deflected shape stays governed solely by
    ``include_member_deflected_shape``, and unity checks always evaluate on
    the full results regardless of the filter. Older engines ignore the field.

    Result requests (engine >= 0.2.68): ``result_requests`` narrows a block to
    chosen members or nodes, combinations, components and member end, and
    returns only that - see ``fers_core.result_requests``. Not combinable with
    ``result_filter``.

    Unity-check reports: ``include_report_html=True`` makes the solver embed one
    consolidated HTML report of every unity check, read back with
    :meth:`FERS.unity_report_html`. ``render_unity_reports=True`` fills each
    checked entity's ``rendered_report`` from its check's ``report_template``,
    and puts those narratives in the HTML report as well. Both are off by
    default, which keeps the result small.

    Self-weight: ``enable_self_weight=True`` makes the solver load every member
    with its own weight, in the load case ``self_weight_load_case_id`` names. A
    combination carries the self-weight only if it includes that case, so name
    the permanent-load case, G: ``FERS.create_load_case("G", self_weight=True)``
    sets both options. Without an id the solver creates a "Self-weight" case of
    its own (the highest load-case id + 1), which combinations built from your
    load cases do not include. ``run_analysis`` refuses a model whose
    combinations all leave the self-weight out.

    Rigid members (engine >= 0.2.117): under ``RigidStrategy.RIGID_MEMBER`` a
    rigid member is solved as a very stiff beam. ``rigid_stiffness_ratio`` is
    how many times stiffer in bending than the stiffest real member it joins
    that beam is made; ``None`` (default) leaves the engine's 1e5. A lower
    ratio makes the links softer, in torsion too, so leave it unset unless a
    result's ``solver_diagnostics.rounding_bound`` points at the rigid members.

    Dimensionality (engine >= 0.2.140): ``Dimensionality.TWO_DIMENSIONAL`` holds
    every node out of the model's plane, so a frame need not be held out of plane
    by hand. The plane is read off the nodes: all at one Z is the XY plane (Z, RX
    and RY held), one Y the XZ plane, one X the YZ plane; nodes on one line along
    X or Y count as XY. Nodes in no such plane are solved in 3D with a warning, and
    so is a load out of the plane, which the holds take. An older engine holds
    nothing: hold Z, RX and RY at every node yourself.

    Loading a document whose options name a value this version does not know,
    such as a newer solver's ``nonlinear_method``, keeps that value as a string,
    so saving the model again does not swap it for a default. Validation
    (``FERS.validate_schema()``, and ``run_analysis`` by default) still reports
    it, because this version's solver cannot read it.
    """

    _analysis_options_counter = 1

    def __init__(
        self,
        id: Optional[int] = None,
        solve_loadcases: Optional[bool] = True,
        solver: Optional[str] = "newton_raphson",
        # The engine's floor. At 0.01 a second-order solve stopped short and still reported converged:
        # a cantilever at 0.63 of its critical load swayed 3.6 % too little.
        tolerance: Optional[float] = 1e-6,
        max_iterations: Optional[int] = 30,
        dimensionality: Optional[Dimensionality] = Dimensionality.THREE_DIMENSIONAL,
        order: Optional[AnalysisOrder] = AnalysisOrder.NONLINEAR,
        rigid_strategy: Optional[RigidStrategy] = RigidStrategy.RIGID_MEMBER,
        # None leaves it to the engine (1e-3 N), so a file solves the same through `fers check` and
        # `fers solve`. The old 500 N cut geometric stiffness off members under 250 N: α_cr came out high.
        axial_slack: Optional[float] = None,
        include_shear_deformation: Optional[bool] = True,
        include_warping: Optional[bool] = True,
        include_shear_center_coupling: Optional[bool] = True,
        nonlinear_method: Optional[NonlinearMethod] = None,
        pdelta_formulation: Optional[PdeltaFormulation] = None,
        pdelta_mode: Optional[PdeltaMode] = None,
        pdelta_suppress_axes: Optional[List[str]] = None,
        enable_self_weight: Optional[bool] = None,
        gravity_direction: Optional[tuple] = None,
        gravity_factor: Optional[float] = None,
        self_weight_load_case_id: Optional[int] = None,
        include_member_deflected_shape: Optional[bool] = None,
        result_filter: Optional[List[Union[ResultBlock, str]]] = None,
        result_requests: Optional[List[Union[ResultRequest, Dict[str, Any]]]] = None,
        include_report_html: Optional[bool] = None,
        render_unity_reports: Optional[bool] = None,
        rigid_stiffness_ratio: Optional[float] = None,
        # None leaves it to the engine (10). Each halving of a failing second-order step doubles what the
        # solve costs; a lower number gives up sooner. Read by engine 0.2.148 and later.
        max_step_halvings: Optional[int] = None,
        # AISC 360 §C2.3: the load cases and combinations solve with E and G of the steel × 0.8.
        # Read by engine 0.2.150 and later.
        direct_analysis: Optional[bool] = None,
    ):
        self.analysis_options_id = id or AnalysisOptions._analysis_options_counter
        if id is None:
            AnalysisOptions._analysis_options_counter += 1
        self.solve_loadcases = solve_loadcases
        # Accepted for older callers only: the engine has no solver option, so it is not written.
        self.solver = solver
        self.tolerance = tolerance
        self.max_iterations = max_iterations
        if max_step_halvings is not None and not (
            isinstance(max_step_halvings, int)
            and not isinstance(max_step_halvings, bool)
            and 0 <= max_step_halvings <= 20
        ):
            raise ValueError(
                f"max_step_halvings is {max_step_halvings}; it must be a whole number from 0 to 20"
            )
        self.max_step_halvings = max_step_halvings
        self.direct_analysis = direct_analysis
        self.dimensionality = dimensionality
        self.order = order
        self.rigid_strategy = rigid_strategy
        self.axial_slack = axial_slack
        self.include_shear_deformation = include_shear_deformation
        self.include_warping = include_warping
        self.include_shear_center_coupling = include_shear_center_coupling
        # Second-order / P-delta controls. Left as None by default so the solver
        # applies its own defaults (nonlinear_method=COROTATIONAL, pdelta_mode=FULL,
        # pdelta_formulation=CONSISTENT); only emitted when explicitly set.
        self.nonlinear_method = nonlinear_method
        self.pdelta_formulation = pdelta_formulation
        self.pdelta_mode = pdelta_mode
        self.pdelta_suppress_axes = list(pdelta_suppress_axes) if pdelta_suppress_axes is not None else None
        self.enable_self_weight = enable_self_weight
        self.gravity_direction = tuple(gravity_direction) if gravity_direction is not None else None
        self.gravity_factor = float(gravity_factor) if gravity_factor is not None else None
        self.self_weight_load_case_id = self_weight_load_case_id
        # When set, the solver returns each member result's sampled deflected shape
        # (`member_displacements`) for load-exact deformation plots. Off by default.
        self.include_member_deflected_shape = include_member_deflected_shape
        # Whitelist of result blocks to emit (None = full output). Items may be
        # ResultBlock members or their raw wire strings.
        self.result_filter = list(result_filter) if result_filter is not None else None
        self.result_requests = (
            [r if isinstance(r, ResultRequest) else ResultRequest.from_dict(r) for r in result_requests]
            if result_requests is not None
            else None
        )
        self.include_report_html = include_report_html
        self.render_unity_reports = render_unity_reports
        # The engine refuses a ratio below 1; so does this, at author time.
        if rigid_stiffness_ratio is not None and not (
            math.isfinite(rigid_stiffness_ratio) and rigid_stiffness_ratio >= 1.0
        ):
            raise ValueError(
                f"rigid_stiffness_ratio is {rigid_stiffness_ratio}; it must be a finite number of at least 1"
            )
        self.rigid_stiffness_ratio = rigid_stiffness_ratio

    def to_dict(self):
        data = {
            "solve_loadcases": self.solve_loadcases,
            "tolerance": self.tolerance,
            "max_iterations": self.max_iterations,
            "dimensionality": _wire(self.dimensionality),
            "order": _wire(self.order),
            "rigid_strategy": _wire(self.rigid_strategy),
            "include_shear_deformation": self.include_shear_deformation,
            "include_warping": self.include_warping,
            "include_shear_center_coupling": self.include_shear_center_coupling,
        }
        # Second-order / P-delta controls are only emitted when explicitly set so
        # the solver falls back to its own defaults (each Rust field is
        # `#[serde(default)]` and would reject an explicit null).
        if self.axial_slack is not None:
            data["axial_slack"] = self.axial_slack
        if self.nonlinear_method is not None:
            data["nonlinear_method"] = _wire(self.nonlinear_method)
        if self.pdelta_formulation is not None:
            data["pdelta_formulation"] = _wire(self.pdelta_formulation)
        if self.pdelta_mode is not None:
            data["pdelta_mode"] = _wire(self.pdelta_mode)
        if self.pdelta_suppress_axes is not None:
            data["pdelta_suppress_axes"] = list(self.pdelta_suppress_axes)
        # Self-weight options are only emitted when explicitly set, so the solver
        # falls back to its own defaults (its `enable_self_weight` is a plain bool
        # that rejects an explicit null).
        if self.enable_self_weight is not None:
            data["enable_self_weight"] = self.enable_self_weight
        if self.gravity_direction is not None:
            data["gravity_direction"] = list(self.gravity_direction)
        if self.gravity_factor is not None:
            data["gravity_factor"] = self.gravity_factor
        if self.self_weight_load_case_id is not None:
            data["self_weight_load_case_id"] = self.self_weight_load_case_id
        if self.include_member_deflected_shape is not None:
            data["include_member_deflected_shape"] = self.include_member_deflected_shape
        # Only emitted when set: the engine treats an absent filter as "emit
        # everything" (and its `Option<Vec<..>>` accepts null, but omitting keeps
        # wires clean and backward compatible with older engines).
        if self.result_filter is not None:
            data["result_filter"] = [
                block.value if isinstance(block, ResultBlock) else str(block) for block in self.result_filter
            ]
        if self.result_requests is not None:
            data["result_requests"] = [request.to_dict() for request in self.result_requests]
        if self.include_report_html is not None:
            data["include_report_html"] = self.include_report_html
        if self.render_unity_reports is not None:
            data["render_unity_reports"] = self.render_unity_reports
        if self.rigid_stiffness_ratio is not None:
            data["rigid_stiffness_ratio"] = self.rigid_stiffness_ratio
        if self.max_step_halvings is not None:
            data["max_step_halvings"] = self.max_step_halvings
        if self.direct_analysis is not None:
            data["direct_analysis"] = bool(self.direct_analysis)
        return data

    @classmethod
    def from_dict(cls, data: dict) -> "AnalysisOptions":
        """
        Accepts:
        - dimensionality/order/rigid_strategy as either:
          - their enum value (as written by to_dict),
          - their enum name,
          - or already as enum instances.

        A value matching neither is kept as the string it is, not replaced by a
        default (see the class docstring).
        """

        def parse_enum(enum_type, raw_value, default):
            if raw_value is None:
                return default
            if isinstance(raw_value, enum_type):
                return raw_value

            # Try by value
            for member in enum_type:
                if member.value == raw_value:
                    return member

            # Try by name (case-insensitive)
            raw_str = str(raw_value).upper()
            for member in enum_type:
                if member.name.upper() == raw_str:
                    return member

            return raw_value

        dimensionality = parse_enum(
            Dimensionality,
            data.get("dimensionality"),
            Dimensionality.THREE_DIMENSIONAL,
        )

        order = parse_enum(
            AnalysisOrder,
            data.get("order"),
            AnalysisOrder.NONLINEAR,
        )

        rigid_strategy = parse_enum(
            RigidStrategy,
            data.get("rigid_strategy"),
            RigidStrategy.RIGID_MEMBER,
        )

        # Second-order / P-delta controls: absent → None (solver default applies).
        nonlinear_method = parse_enum(NonlinearMethod, data.get("nonlinear_method"), None)
        pdelta_formulation = parse_enum(PdeltaFormulation, data.get("pdelta_formulation"), None)
        pdelta_mode = parse_enum(PdeltaMode, data.get("pdelta_mode"), None)

        # Result filter: absent → None (full output). Unknown tokens are kept
        # as raw strings so newer-engine wires round-trip through older SDKs.
        raw_filter = data.get("result_filter")
        result_filter = (
            [parse_enum(ResultBlock, item, item) for item in raw_filter] if raw_filter is not None else None
        )

        return cls(
            id=data.get("id"),
            solve_loadcases=data.get("solve_loadcases", True),
            solver=data.get("solver", "newton_raphson"),
            tolerance=data.get("tolerance", 1e-6),
            max_iterations=data.get("max_iterations", 30),
            max_step_halvings=data.get("max_step_halvings"),
            direct_analysis=data.get("direct_analysis"),
            dimensionality=dimensionality,
            order=order,
            rigid_strategy=rigid_strategy,
            axial_slack=data.get("axial_slack"),
            include_shear_deformation=data.get("include_shear_deformation", True),
            include_warping=data.get("include_warping", True),
            include_shear_center_coupling=data.get("include_shear_center_coupling", True),
            nonlinear_method=nonlinear_method,
            pdelta_formulation=pdelta_formulation,
            pdelta_mode=pdelta_mode,
            pdelta_suppress_axes=data.get("pdelta_suppress_axes"),
            enable_self_weight=data.get("enable_self_weight"),
            gravity_direction=data.get("gravity_direction"),
            gravity_factor=data.get("gravity_factor"),
            self_weight_load_case_id=data.get("self_weight_load_case_id"),
            include_member_deflected_shape=data.get("include_member_deflected_shape"),
            result_filter=result_filter,
            result_requests=data.get("result_requests"),
            include_report_html=data.get("include_report_html"),
            render_unity_reports=data.get("render_unity_reports"),
            rigid_stiffness_ratio=data.get("rigid_stiffness_ratio"),
        )


def _wire(value):
    """An option's wire value: the enum's value, or a string kept from a document."""
    return getattr(value, "value", value)
