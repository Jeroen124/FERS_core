from __future__ import annotations

from .._optional import lazy, require
import copy
import itertools
import logging
import re
import warnings
from typing import Any, Optional, Tuple, Union, TYPE_CHECKING
import fers_calculations

if TYPE_CHECKING:
    from fers_core.cloud import FersCloudClient
    from fers_core.visualization.model_renderer import ModelRenderer
    from fers_core.visualization.result_renderer import ResultRenderer
import ujson

import numpy as np

from fers_core.fers.deformation_utils import (
    centerline_path_points,
    extrude_along_path,
)
from fers_core.results._json_stream import JsonStream
from fers_core.results._loader import bundle_from_mapping, read_document, results_from_engine_output
from fers_core.results.member import MemberResult
from fers_core.supports.support_utils import (
    format_support_label,
    get_condition_type,
    color_for_condition_type,
    translational_summary,
)
from fers_core.types.list_utils import as_list

from ..imperfections.imperfectioncase import ImperfectionCase
from ..imperfections.swayimperfection import SwayImperfection
from ..loads.distributedload import DistributedLoad
from ..loads.loadcase import LoadCase
from ..loads.loadcombination import LoadCombination
from ..loads.nodalload import NodalLoad
from ..loads.nodalmoment import NodalMoment
from ..loads.surfaceload import SurfaceLoad, SurfaceLoadVertex
from ..loads.memberpointload import MemberPointLoad
from ..loads.memberpointmoment import MemberPointMoment
from ..loads.platepressure import PlatePressure
from ..loads.solidload import SolidLoad
from ..loads.temperatureload import TemperatureLoad
from ..plates.plate import PlateElement
from ..plates.platesurface import PlateSurface
from ..plates.components import PlateOpening
from ..geometry.workaxis import WorkAxis
from ..geometry.workplane import WorkPlane
from ..entities.entitygroup import EntityGroup
from ..members.material import Material
from ..members.member import Member
from ..members.older_curves import older_curves
from ..members.section import Section
from ..members.memberhinge import MemberHinge
from ..members.memberset import MemberSet
from ..members.scissorhinge import ScissorHinge
from ..members.shapepath import ShapePath
from ..nodes.node import Node
from ..nodes.nodalmass import NodalMass
from ..solids.solidbody import SolidBody
from ..solids.solidsupport import SolidSupport
from ..supports.nodalsupport import NodalSupport
from ..supports.supportcondition import SupportCondition, SupportConditionType
from ..settings.self_weight import self_weight_outside_combinations
from ..settings.enums import AnalysisOrder
from ..settings.settings import Settings
from ..settings.units_settings import PRESSURE_TO_PA, pressure_symbol
from ..settings.eigen_analysis import (
    BucklingAnalysisSettings,
    ModalAnalysisSettings,
    SeismicAnalysisSettings,
)
from ..settings.time_history import TimeHistoryAnalysisSettings
from pydantic import ValidationError as _PydValidationError

from ..types.pydantic_models import FERS as FERSInputSchema

plt = lazy("matplotlib.pyplot", "plot")

# Progress goes to logging, not stdout: a script's or the CLI's stdout is its output.
logger = logging.getLogger(__name__)

# Engine >= 0.2.53 raises a distinct, catchable error when the licence handshake
# stalls. Resolved once, tolerantly: an older wheel simply has nothing to catch,
# and `except ()` never matches, so the surrounding code stays identical.
_ENGINE_TIMEOUT_ERROR = getattr(fers_calculations, "FersTimeoutError", ())

# Global plane -> the axis normal to it.
_PLANES = {"XY": "Z", "XZ": "Y", "YZ": "X"}


class SolveWarning(UserWarning):
    """``run_analysis`` returned results that must not be used: a result set
    carries solver errors, did not converge, or failed."""


class _WorkspaceView:
    """Nested-API view of the calculation-agnostic workspace
    (``calc.model.workspace.*``). A thin facade over the :class:`FERS` storage."""

    def __init__(self, fers: "FERS"):
        self._f = fers

    @property
    def work_axes(self):
        return self._f.work_axes

    @property
    def work_planes(self):
        return self._f.work_planes

    @property
    def entity_groups(self):
        return self._f.entity_groups

    def add_work_axis(self, *work_axes):
        return self._f.add_work_axis(*work_axes)

    def add_work_plane(self, *work_planes):
        return self._f.add_work_plane(*work_planes)

    def add_entity_group(self, *entity_groups):
        return self._f.add_entity_group(*entity_groups)


class _ModelView:
    """Nested-API view of the structural model (``calc.model.*``). A thin facade
    over the flat :class:`FERS` storage so the in-memory API mirrors the nested
    ``{settings, model, analysis, results}`` document shape."""

    def __init__(self, fers: "FERS"):
        self._f = fers
        self.workspace = _WorkspaceView(fers)

    @property
    def nodes(self):
        return self._f.get_all_nodes()

    @property
    def members(self):
        return self._f.members

    @property
    def member_sets(self):
        return self._f.member_sets

    @property
    def materials(self):
        return self._f.get_unique_materials_from_all_member_sets()

    @property
    def sections(self):
        return self._f.get_unique_sections_from_all_member_sets()

    @property
    def nodal_supports(self):
        return self._f.get_unique_nodal_support_from_all_member_sets()

    @property
    def member_hinges(self):
        return self._f.get_unique_member_hinges_from_all_member_sets()

    @property
    def scissor_hinges(self):
        return self._f.get_unique_scissor_hinges_from_all_member_sets()

    @property
    def shape_paths(self):
        return self._f.get_unique_shape_paths_from_all_member_sets()

    @property
    def plate_surfaces(self):
        return self._f.plate_surfaces

    @property
    def plate_elements(self):
        return self._f.plates

    @property
    def plates(self):
        return self._f.plates

    @property
    def solid_bodies(self):
        return self._f.solid_bodies

    def add_member(self, *members):
        return self._f.add_member(*members)

    def add_member_set(self, *member_sets):
        return self._f.add_member_set(*member_sets)

    def add_plate_surface(self, *plate_surfaces):
        return self._f.add_plate_surface(*plate_surfaces)

    def add_plate(self, *plates):
        return self._f.add_plate(*plates)

    def add_solid_body(self, *solid_bodies):
        return self._f.add_solid_body(*solid_bodies)

    def get_all_members(self):
        return self._f.get_all_members()

    def get_all_nodes(self):
        return self._f.get_all_nodes()

    def get_all_plates(self):
        return self._f.get_all_plates()


class _AnalysisView:
    """Nested-API view of the analysis definition (``calc.analysis.*``)."""

    def __init__(self, fers: "FERS"):
        self._f = fers

    @property
    def options(self):
        return self._f.settings.analysis_options

    @options.setter
    def options(self, value):
        self._f.settings.analysis_options = value

    @property
    def modal(self):
        """Modal analysis request (``ModalAnalysisSettings``), or ``None``."""
        return self._f.modal_analysis

    @modal.setter
    def modal(self, value):
        self._f.modal_analysis = value

    @property
    def buckling(self):
        """Buckling analysis request (``BucklingAnalysisSettings``), or ``None``."""
        return self._f.buckling_analysis

    @buckling.setter
    def buckling(self, value):
        self._f.buckling_analysis = value

    @property
    def seismic(self):
        """Seismic analysis request (``SeismicAnalysisSettings``), or ``None``."""
        return self._f.seismic_analysis

    @seismic.setter
    def seismic(self, value):
        self._f.seismic_analysis = value

    @property
    def time_history(self):
        """Time-history analysis request (``TimeHistoryAnalysisSettings``), or ``None``."""
        return self._f.time_history_analysis

    @time_history.setter
    def time_history(self, value):
        self._f.time_history_analysis = value

    def add_buckling_analysis(self, reference=None, num_modes: int = 1, **kwargs):
        """Delegate to :meth:`FERS.add_buckling_analysis`."""
        return self._f.add_buckling_analysis(reference=reference, num_modes=num_modes, **kwargs)

    def add_modal_analysis(self, num_modes: int = 1, **kwargs):
        """Delegate to :meth:`FERS.add_modal_analysis`."""
        return self._f.add_modal_analysis(num_modes=num_modes, **kwargs)

    def add_seismic_analysis(self, spectrum_x, **kwargs):
        """Delegate to :meth:`FERS.add_seismic_analysis`."""
        return self._f.add_seismic_analysis(spectrum_x, **kwargs)

    def add_time_history_analysis(self, ground_motions, **kwargs):
        """Delegate to :meth:`FERS.add_time_history_analysis`."""
        return self._f.add_time_history_analysis(ground_motions, **kwargs)

    @property
    def load_cases(self):
        return self._f.load_cases

    @property
    def load_combinations(self):
        return self._f.load_combinations

    @property
    def imperfection_cases(self):
        return self._f.imperfection_cases

    @property
    def unity_checks(self):
        return self._f.unity_checks

    def add_unity_check(self, *checks):
        return self._f.add_unity_check(*checks)

    def add_load_case(self, load_case):
        return self._f.add_load_case(load_case)

    def add_load_combination(self, load_combination):
        return self._f.add_load_combination(load_combination)

    def add_imperfection_case(self, imperfection_case):
        return self._f.add_imperfection_case(imperfection_case)

    def create_load_case(self, name, self_weight=False, load_duration=None, psi_2=None, action=None):
        return self._f.create_load_case(
            name, self_weight=self_weight, load_duration=load_duration, psi_2=psi_2, action=action
        )

    def create_load_combination(
        self, name, load_cases_factors, situation=None, check="ALL", limit_state=None, design_basis=None
    ):
        return self._f.create_load_combination(
            name, load_cases_factors, situation, check, limit_state, design_basis=design_basis
        )

    def generate_asce7_combinations(self, **options):
        return self._f.generate_asce7_combinations(**options, _stacklevel=3)

    def create_imperfection_case(self, load_combinations):
        return self._f.create_imperfection_case(load_combinations)


class FERS:
    """A structural model, its analysis requests and, once solved, its results.

    Create the ``FERS`` object before the nodes, members, sections and loads of
    its model. Creating one restarts every id counter (unless
    ``reset_counters=False``), so objects made before it would share ids with
    the ones made after it, and the solver refuses node ids that do not run
    from 1 without gaps.
    """

    def __init__(self, settings=None, reset_counters=True):
        if reset_counters:
            self.reset_counters()
        # Backing list for top-level members (the `members` property returns the
        # deduplicated union of these and any members referenced by member sets).
        self._members = []
        # What a loaded document defines, in its order, used or not. Saving writes
        # these first, so a library section nothing uses yet, a support on a plate
        # surface's edge, or an opening's nodes are not dropped.
        self._nodes = []
        self._materials = []
        self._sections = []
        self._shape_paths = []
        self._nodal_supports = []
        self._member_hinges = []
        self.member_sets = []
        self.plate_surfaces = []
        self.plates = []
        self.solid_bodies = []
        self.nodal_masses = []
        self.work_axes = []
        self.work_planes = []
        self.entity_groups = []
        self.load_cases = []
        self.load_combinations = []
        self.imperfection_cases = []
        # Unity-check definitions (plain dicts in the solver's schema shape; use
        # the builders in `fers_core.unity_checks` to construct them).
        self.unity_checks = []
        # Eigenvalue analysis requests (wire: `analysis.modal` / `analysis.buckling`).
        # None means "not requested" and the key is omitted from the document.
        self.modal_analysis: Optional[ModalAnalysisSettings] = None
        self.buckling_analysis: Optional[BucklingAnalysisSettings] = None
        self.seismic_analysis: Optional[SeismicAnalysisSettings] = None
        self.time_history_analysis: Optional[TimeHistoryAnalysisSettings] = None
        self.settings = (
            settings if settings is not None else Settings()
        )  # Use provided settings or create default
        self.validation_checks = []
        self.report = None
        self.resultsbundle = None
        # Nested-API facades mirroring the wire shape: calc.model.* / calc.analysis.*
        self.model = _ModelView(self)
        self.analysis = _AnalysisView(self)

    def run_analysis_from_file(self, file_path: str):
        """
        Run the Rust-based FERS calculation from a file, validate the results using Pydantic,
        and update the FERS instance's results.

        Args:
            file_path (str): Path to the JSON input file.

        Raises:
            ValueError: If the validation of the results fails.
        """
        # Run the calculation
        try:
            logger.info("Running analysis using %s", file_path)
            result_string = fers_calculations.calculate_from_file(file_path)
        except Exception as e:
            raise RuntimeError(f"Failed to run calculation: {e}")

        # Parse and validate the results; the model before them is the file's.
        try:
            note, bundle = read_document(JsonStream(result_string), older_curves)
            if bundle is None:
                raise ValueError("No 'results' field found in the calculation output")
            self.resultsbundle = bundle
        except Exception as e:
            raise ValueError(f"Failed to parse or validate results: {e}")
        if note:
            warnings.warn(f"{file_path}: {note}", stacklevel=2)
        self._warn_if_untrustworthy()

    def run_analysis(
        self,
        validate: bool = True,
        api_key: Optional[str] = None,
        license_timeout: Optional[float] = None,
        solve_token: Optional[str] = None,
    ):
        """
        Run the Rust-based FERS calculation without saving the input to a file.
        The input JSON is generated directly from the current FERS instance.

        The results replace ``self.resultsbundle``: ``loadcases`` and
        ``loadcombinations`` by name, and within each, nodes and members by id
        as a string. ``member_results`` and ``displacement_nodes`` are read-only
        tables; ``.copy()`` gives editable dicts. See "Reading results" in the
        README.

        Args:
            validate: When True (default), the assembled input is validated
                against the generated pydantic ``FERS`` schema before solving, so
                any drift between a hand-written ``to_dict()`` and the solver
                contract fails fast with a clear error. Pass ``validate=False``
                to skip (e.g. for intentionally partial models).
            api_key: Premium API key (engine >= 0.2.53). Omitted (``None``) keeps
                the historical Free-tier behaviour, which never contacts the
                network. Create a key at https://ferscloud.com/profile.
            license_timeout: Seconds to wait for the licence handshake before
                giving up (engine >= 0.2.53). Omitted (``None``) uses the engine
                default of 30 s, or ``FERS_LICENSE_TIMEOUT``. Only meaningful
                together with ``api_key``, since without one no network call is
                made. It bounds the handshake, **not** the solve - for a hard
                ceiling on the whole call, run it in a killable subprocess.
            solve_token: A short-lived Premium token from FERS Cloud, checked
                offline (engine >= 0.2.72): Premium limits with no network call,
                for a sandbox that cannot reach ferscloud.com. It takes
                precedence over ``api_key``; a refused token raises RuntimeError.

        Raises:
            ValueError: If input schema validation or results validation fails.
            fers_calculations.FersTimeoutError: If the licence handshake does not
                complete within ``license_timeout``. The solve has not started at
                that point, so retrying is safe.
        """

        # Generate the input JSON. Previous results are not input: sending them made
        # every re-solve carry the last answer to the solver and back.
        input_dict = self.to_dict(include_results=False)
        if validate:
            self._validate_input_dict(input_dict)
        input_json = ujson.dumps(input_dict)

        # Only forward what the caller asked for, so a wheel older than 0.2.53
        # keeps working on the default path instead of raising TypeError.
        engine_kwargs = {}
        if api_key is not None:
            engine_kwargs["api_key"] = api_key
        if license_timeout is not None:
            engine_kwargs["license_timeout"] = license_timeout
        if solve_token is not None:
            engine_kwargs["solve_token"] = solve_token

        # Run the calculation
        try:
            logger.info("Running analysis with generated input JSON")
            result_string = fers_calculations.calculate_from_json(input_json, **engine_kwargs)
        except _ENGINE_TIMEOUT_ERROR:
            # Re-raise unchanged: the whole point of the typed error is that a
            # batch caller can tell a retryable stall from a bad model. Wrapping
            # it in RuntimeError would put that back behind string matching.
            raise
        except Exception as e:
            raise RuntimeError(f"Failed to run calculation: {e}")

        try:
            self.resultsbundle = results_from_engine_output(result_string)
        except Exception as e:
            raise ValueError(f"Failed to parse or validate results: {e}")
        self._warn_if_untrustworthy()

    def _warn_if_untrustworthy(self) -> None:
        """One :class:`SolveWarning` when the solve says not to use its numbers.

        The solver returns results beside its errors, so a script that never reads
        ``errors_and_warnings`` would report them. The words are the CLI's.
        """
        from ..cli import _assess, _do_not_use_detail, _not_to_use, _untrustworthy

        found = _assess(self.resultsbundle)
        reasons = _untrustworthy(found)
        if not reasons:
            return
        message = f"Do not use {_not_to_use(found)} ({'; '.join(reasons)}){_do_not_use_detail(found)}"
        plane = self._plane()
        if plane and {"singular_model", "second_order_instability"} & set(found["error_codes"]):
            loose = self._free_out_of_plane(plane)
            if loose and self._flagged_out_of_plane(plane):
                message += (
                    f" This model lies in the {plane} plane and {len(loose)} of its nodes can leave it."
                    " Where a deck or bracing keeps them in it, call hold_out_of_plane() on the model"
                    " before run_analysis(); where nothing does, it gives way sideways."
                )
        warnings.warn(message, SolveWarning, stacklevel=3)

    def _plane(self) -> Optional[str]:
        """The global plane every node lies in ("XY", "XZ" or "YZ"), else None."""
        nodes = self.get_all_nodes()
        if not nodes:
            return None
        size = max(abs(getattr(node, axis)) for node in nodes for axis in "XYZ") or 1.0
        for plane, normal in _PLANES.items():
            values = [getattr(node, normal) for node in nodes]
            if max(values) - min(values) <= 1e-9 * size:
                return plane
        return None

    def _flagged_out_of_plane(self, plane: str) -> bool:
        """Whether what the solver flags can be out of ``plane``: an instability, whose mode
        may leave a plane the load stays in, or a mechanism whose result moves out of it,
        along the normal or turning about an axis in the plane (a pinned beam end can).

        A 7 m cantilever whose linear deflection outgrew it moved in its plane alone, and the
        hint sent the user to hold a frame its own members held.
        """
        from ..cli import _field

        out_of_plane = ["d" + _PLANES[plane].lower(), *("r" + axis.lower() for axis in plane)]
        nodes = self.get_all_nodes()
        size = (
            max(
                (
                    max(getattr(n, axis) for n in nodes) - min(getattr(n, axis) for n in nodes)
                    for axis in "XYZ"
                ),
                default=0.0,
            )
            if nodes
            else 0.0
        ) or 1.0

        def reach(moves: list, axes) -> float:
            # A rotation counts as the movement it gives across the model.
            return max(
                (
                    abs(_field(d, axis) or 0.0) * (size if axis[0] == "r" else 1.0)
                    for d in moves
                    for axis in axes
                ),
                default=0.0,
            )

        for result_set in [
            *(_field(self.resultsbundle, "loadcases") or {}).values(),
            *(_field(self.resultsbundle, "loadcombinations") or {}).values(),
        ]:
            messages = _field(result_set, "errors_and_warnings") or {}
            codes = {_field(m, "code") for m in _field(messages, "errors") or []}
            if "second_order_instability" in codes:
                return True
            if "singular_model" not in codes:
                continue
            moves = list((_field(result_set, "displacement_nodes") or {}).values())
            largest = reach(moves, ("dx", "dy", "dz", "rx", "ry", "rz"))
            if largest > 0.0 and reach(moves, out_of_plane) > 1e-6 * largest:
                return True
        return False

    def _free_out_of_plane(self, plane: str) -> list:
        """The nodes of a model in ``plane`` that can move or rotate out of it."""
        normal = _PLANES[plane]
        free = SupportConditionType.FREE

        def held(support) -> bool:
            return support.displacement_conditions[normal].condition_type is not free and all(
                support.rotation_conditions[axis].condition_type is not free for axis in plane
            )

        return [
            node
            for node in self.get_all_nodes()
            if node.nodal_support is None or not held(node.nodal_support)
        ]

    def hold_out_of_plane(self, plane: Optional[str] = None) -> None:
        """Hold every node of a planar model in its plane.

        At every node this fixes the translation normal to the plane and the
        rotations about the two in-plane axes; what a support does in the plane
        stays as it is. A plane frame built from 3D members can otherwise buckle
        sideways, which a second-order solve reports as ``second_order_instability``.

        Args:
            plane: "XY", "XZ" or "YZ". Omitted: the global plane the nodes lie in.

        Raises:
            ValueError: no plane was given and the nodes do not lie in one.
        """
        plane = str(plane or self._plane() or "").upper()
        if plane not in _PLANES:
            raise ValueError('The nodes do not lie in one global plane: pass plane="XY", "XZ" or "YZ".')
        normal = _PLANES[plane]
        free = SupportConditionType.FREE
        in_plane_free = None
        seen = set()
        for node in self.get_all_nodes():
            support = node.nodal_support
            if support is None:
                if in_plane_free is None:
                    in_plane_free = NodalSupport(
                        displacement_conditions={axis: "Free" for axis in plane},
                        rotation_conditions={normal: "Free"},
                    )
                node.nodal_support = in_plane_free
            elif id(support) not in seen:
                seen.add(id(support))
                if support.displacement_conditions[normal].condition_type is free:
                    support.displacement_conditions[normal] = SupportCondition.fixed()
                for axis in plane:
                    if support.rotation_conditions[axis].condition_type is free:
                        support.rotation_conditions[axis] = SupportCondition.fixed()

    def run_analysis_to_file(
        self,
        output_path: str,
        validate: bool = True,
        api_key: Optional[str] = None,
        license_timeout: Optional[float] = None,
        solve_token: Optional[str] = None,
    ) -> None:
        """
        Solve and stream the result JSON straight to ``output_path`` (engine >= 0.2.53).

        Unlike :meth:`run_analysis`, the result never passes through the Python
        heap, so this is the entry point for models whose output runs to hundreds
        of megabytes. Nothing is parsed and ``self.resultsbundle`` is left
        untouched; ``FERS.from_json(output_path)`` loads the solved model with
        its results.

        A solve failure raises and leaves any existing file at ``output_path``
        unchanged.

        Args:
            output_path: Where to write the solved model JSON.
            validate: As :meth:`run_analysis`.
            api_key: As :meth:`run_analysis`.
            license_timeout: As :meth:`run_analysis`.
            solve_token: As :meth:`run_analysis`.

        Raises:
            ValueError: If input schema validation fails.
            fers_calculations.FersTimeoutError: If the licence handshake does not
                complete within ``license_timeout``. The solve has not started at
                that point, so retrying is safe.
        """
        input_dict = self.to_dict(include_results=False)
        if validate:
            self._validate_input_dict(input_dict)
        input_json = ujson.dumps(input_dict)

        engine_kwargs = {}
        if api_key is not None:
            engine_kwargs["api_key"] = api_key
        if license_timeout is not None:
            engine_kwargs["license_timeout"] = license_timeout
        if solve_token is not None:
            engine_kwargs["solve_token"] = solve_token

        try:
            logger.info("Running analysis, writing results to %s", output_path)
            fers_calculations.calculate_to_file(input_json, output_path, **engine_kwargs)
        except _ENGINE_TIMEOUT_ERROR:
            raise
        except Exception as e:
            raise RuntimeError(f"Failed to run calculation: {e}")

    def to_dict(self, include_results: bool = True) -> dict[str, Any]:
        # Settings now carries only general_info + unit_settings on the wire;
        # the analysis options move under `analysis.options`.
        settings_dict = self.settings.to_dict()
        analysis_options_dict = settings_dict.pop("analysis_options", None)
        materials = self.get_unique_materials_from_all_member_sets()
        sections = self.get_unique_sections_from_all_member_sets()
        self.settings.unit_settings.refuse_unit_mismatches(sections, materials)
        data: dict[str, Any] = {
            "schema_version": getattr(self, "schema_version", 1),
            "settings": settings_dict,
            "model": {
                "nodes": [node.to_dict() for node in self.get_all_nodes()],
                "members": [member.to_dict() for member in self.get_all_members()],
                "member_sets": [member_set.to_dict() for member_set in self.member_sets],
                "materials": [
                    material.to_dict(settings_dict["unit_settings"].get("temperatureUnit"))
                    for material in materials
                ],
                "sections": [section.to_dict() for section in sections],
                "nodal_supports": [
                    ns.to_dict() for ns in self.get_unique_nodal_support_from_all_member_sets()
                ],
                "nodal_masses": [nm.to_dict() for nm in self.nodal_masses],
                "member_hinges": [
                    hinge.to_dict() for hinge in self.get_unique_member_hinges_from_all_member_sets()
                ],
                "shape_paths": [sp.to_dict() for sp in self.get_unique_shape_paths_from_all_member_sets()],
                "plate_surfaces": [plate_surface.to_dict() for plate_surface in self.plate_surfaces],
                "plate_elements": [plate.to_dict() for plate in self.plates],
                "workspace": {
                    "work_axes": [wa.to_dict() for wa in self.work_axes],
                    "work_planes": [wp.to_dict() for wp in self.work_planes],
                    "entity_groups": [eg.to_dict() for eg in self.entity_groups],
                },
            },
            "analysis": {
                "options": analysis_options_dict,
                "load_cases": [load_case.to_dict() for load_case in self.load_cases],
                "load_combinations": [load_comb.to_dict() for load_comb in self.load_combinations],
                "imperfection_cases": [imp_case.to_dict() for imp_case in self.imperfection_cases],
                "unity_checks": [c.to_dict() if hasattr(c, "to_dict") else c for c in self.unity_checks],
            },
        }
        if self.solid_bodies:
            data["model"]["solid_bodies"] = [body.to_dict() for body in self.solid_bodies]
        # Only a model that uses scissor hinges carries them, and it says so in its
        # schema version: a solver older than 0.2.68 ignores unknown keys, so it would
        # otherwise solve every such connection as rigid without a word.
        scissor_hinges = self.get_unique_scissor_hinges_from_all_member_sets()
        if scissor_hinges:
            data["model"]["scissor_hinges"] = [hinge.to_dict() for hinge in scissor_hinges]
            data["schema_version"] = max(data["schema_version"] or 1, 3)
        # The same for a member hinge that releases in other axes than its member's.
        if any("rotation_axes" in hinge for hinge in data["model"].get("member_hinges", [])):
            data["schema_version"] = max(data["schema_version"] or 1, 3)
        # Eigenvalue analysis requests are only emitted when set, so plain
        # static models keep their exact wire shape (`modal`/`buckling` absent).
        if self.modal_analysis is not None:
            modal = self.modal_analysis
            data["analysis"]["modal"] = modal.to_dict() if hasattr(modal, "to_dict") else modal
        if self.buckling_analysis is not None:
            buckling = self.buckling_analysis
            data["analysis"]["buckling"] = buckling.to_dict() if hasattr(buckling, "to_dict") else buckling
        if self.seismic_analysis is not None:
            seismic = self.seismic_analysis
            data["analysis"]["seismic"] = seismic.to_dict() if hasattr(seismic, "to_dict") else seismic
        if self.time_history_analysis is not None:
            history = self.time_history_analysis
            data["analysis"]["time_history"] = history.to_dict() if hasattr(history, "to_dict") else history
        if include_results and self.resultsbundle is not None:
            data["results"] = self.resultsbundle.to_dict()
        else:
            data["results"] = None
        return data

    def validate_schema(self) -> None:
        """Validate this model's serialized input against the GENERATED pydantic
        ``FERS`` schema - the single source of truth generated (via datamodel-
        codegen) from the solver's OpenAPI. Raises ``ValueError`` on any drift
        between a hand-written ``to_dict()`` and the schema (missing/renamed
        fields, wrong enum value, wrong nesting, …). Mirrors how solver *output*
        is already validated via ``ResultsBundleSchema``."""
        self._validate_input_dict(self.to_dict(include_results=False))

    def _validate_input_dict(self, data: dict[str, Any]) -> None:
        """Validate an assembled input dict against the generated ``FERS`` schema
        (results are checked separately via ``ResultsBundleSchema``), and refuse a
        model whose self-weight reaches none of its load combinations."""
        try:
            FERSInputSchema(**{**data, "results": None})
        except _PydValidationError as e:
            raise ValueError(f"FERS model does not conform to the solver input schema:\n{e}") from e
        problem = self_weight_outside_combinations(data)
        if problem:
            raise ValueError(problem)

    def settings_to_dict(self):
        """Convert settings to a dictionary representation with additional information."""
        return {
            **self.settings.to_dict(),
            "total_elements": self.number_of_elements(),
            "total_nodes": self.number_of_nodes(),
        }

    def save_to_json(self, file_path, indent=None):
        """Save the model, with its results if it has any, to a JSON file that
        :meth:`from_json` reads back. ``indent`` pretty-prints it."""
        with open(file_path, "w") as json_file:
            # ujson refuses indent=None: it takes an int or no argument at all.
            ujson.dump(self.to_dict(), json_file, **({} if indent is None else {"indent": indent}))

    @classmethod
    def from_json(cls, file_path: str) -> "FERS":
        """
        Load a FERS model (including optional results) from a JSON file written by
        ``calculate_to_file``, ``run_analysis_to_file`` or ``save_to_json``.

        The file is read value by value and the results are stored compactly, so
        loading usually needs less memory than the file's size, and at most about
        twice it, rather than 15 to 20 times. ``member_results`` and
        ``displacement_nodes`` come back as read-only tables; ``.copy()`` gives
        editable dicts.

        The model keeps its ids and everything the file defines, used or not, so
        saving it writes the same model back. Objects created afterwards get ids
        it does not use.
        """
        try:
            return cls._from_json_file(file_path, "utf-8-sig")
        except UnicodeDecodeError:
            # Not UTF-8: read it in the platform codec, which is what this method
            # always did before (it opened files without an encoding).
            return cls._from_json_file(file_path, "locale")

    @classmethod
    def _from_json_file(cls, file_path: str, encoding: str) -> "FERS":
        with open(file_path, "r", encoding=encoding, newline="") as json_file:
            # The note first: it makes library sections, and the model starts the id counters again.
            (note, fers), bundle = read_document(
                JsonStream(json_file), lambda data: (older_curves(data), cls._from_model_dict(data))
            )
        if note:
            warnings.warn(f"{file_path}: {note}", stacklevel=3)
        if bundle is not None:
            fers.resultsbundle = bundle
        return fers

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "FERS":
        """Build a model, with its results if present, from a dict shaped like
        :meth:`to_dict`'s output; ids and unused entries are kept as
        :meth:`from_json` keeps them. :meth:`from_json` reads a file in less
        memory."""
        note = older_curves(data)
        fers = cls._from_model_dict(data)
        if note:
            warnings.warn(note, stacklevel=2)
        res_data = data.get("results") or data.get("resultsbundle")
        if res_data:
            fers.resultsbundle = bundle_from_mapping(res_data)
        return fers

    @classmethod
    def _from_model_dict(cls, data: dict[str, Any]) -> "FERS":
        # Unwrap the nested {settings, model{…, workspace}, analysis, results}
        # document into the flat lookup this builder consumes. `analysis.options`
        # is folded back under settings (in-memory Settings still owns it).
        schema_version = data.get("schema_version", 1)
        model = data.get("model") or {}
        analysis = data.get("analysis") or {}
        workspace = model.get("workspace") or {}
        settings_data = dict(data.get("settings") or {})
        if "options" in analysis and "analysis_options" not in settings_data:
            settings_data["analysis_options"] = analysis["options"]
        data = {
            **{k: v for k, v in model.items() if k != "workspace"},
            **workspace,
            "load_cases": analysis.get("load_cases", []),
            "load_combinations": analysis.get("load_combinations", []),
            "imperfection_cases": analysis.get("imperfection_cases", []),
            "unity_checks": analysis.get("unity_checks", []),
            "settings": settings_data,
        }

        settings = Settings.from_dict(data["settings"])
        fers = cls(settings=settings, reset_counters=True)
        fers.schema_version = schema_version
        # Unity-check definitions are carried through as plain dicts.
        fers.unity_checks = list(data.get("unity_checks") or [])
        # Eigenvalue analysis requests (absent -> None, key omitted on re-serialize).
        if analysis.get("modal") is not None:
            fers.modal_analysis = ModalAnalysisSettings.from_dict(analysis["modal"])
        if analysis.get("buckling") is not None:
            fers.buckling_analysis = BucklingAnalysisSettings.from_dict(analysis["buckling"])
        if analysis.get("seismic") is not None:
            fers.seismic_analysis = SeismicAnalysisSettings.from_dict(analysis["seismic"])
        if analysis.get("time_history") is not None:
            fers.time_history_analysis = TimeHistoryAnalysisSettings.from_dict(analysis["time_history"])

        # lookup tables as you already have...
        id_to_shape_path = {
            sp_data["id"]: ShapePath.from_dict(sp_data)
            for sp_data in as_list(data.get("shape_paths"), "shape_paths")
        }

        id_to_material = {
            m_data["id"]: Material.from_dict(m_data) for m_data in as_list(data.get("materials"), "materials")
        }
        # The file's materials are in its pressureUnit: a section classified from one after
        # loading then reads f_y right. A Pa file leaves them unset (read as Pa), so giving
        # its model other units afterwards writes as it did before.
        pressure = pressure_symbol(settings.unit_settings.pressure_unit)
        if pressure != "Pa" and pressure in PRESSURE_TO_PA:
            for material in id_to_material.values():
                material.pressure_unit = pressure

        id_to_section = {}
        for s_data in as_list(data.get("sections"), "sections"):
            sec = Section.from_dict(s_data, materials_by_id=id_to_material, shapepaths_by_id=id_to_shape_path)
            id_to_section[sec.id] = sec

        id_to_support = {
            sup_data["id"]: NodalSupport.from_dict(sup_data)
            for sup_data in as_list(data.get("nodal_supports"), "nodal_supports")
        }

        id_to_hinge = {
            h_data["id"]: MemberHinge.from_dict(h_data)
            for h_data in as_list(data.get("member_hinges"), "member_hinges")
        }
        id_to_scissor_hinge = {
            h_data["id"]: ScissorHinge.from_dict(h_data)
            for h_data in as_list(data.get("scissor_hinges"), "scissor_hinges")
        }

        id_to_node: dict[int, Node] = {}
        id_to_member: dict[int, Member] = {}
        id_to_plate_surface: dict[int, PlateSurface] = {}

        # Top-level nodes - members and plates reference these by id, so load
        # them first.
        for node_data in as_list(data.get("nodes"), "nodes"):
            Node.get_or_create_from_dict(
                node_data,
                nodes_by_id=id_to_node,
                nodal_supports_by_id=id_to_support,
            )

        # Top-level members - the single source of truth. Member sets reference
        # these by id, so build them first.
        loaded_members = []
        for m_data in as_list(data.get("members"), "members"):
            member = Member.from_dict(
                m_data,
                nodes_by_id=id_to_node,
                nodal_supports_by_id=id_to_support,
                sections_by_id=id_to_section,
                hinges_by_id=id_to_hinge,
                members_by_id=id_to_member,
            )
            fers.add_member(member)
            loaded_members.append((member, m_data))
        # A reference_member may be listed after the member that names it.
        for member, m_data in loaded_members:
            reference_id = m_data.get("reference_member")
            if member.reference_member is None and reference_id is not None:
                member.reference_member = id_to_member.get(reference_id)

        for mass_data in as_list(data.get("nodal_masses"), "nodal_masses"):
            fers.add_nodal_mass(NodalMass.from_dict(mass_data, nodes_by_id=id_to_node))

        # member sets reference members by id
        for ms_data in data.get("member_sets", []):
            member_set = MemberSet.from_dict(
                ms_data,
                members_by_id=id_to_member,
                scissor_hinges_by_id=id_to_scissor_hinge,
            )
            fers.add_member_set(member_set)

        for plate_surface_data in as_list(data.get("plate_surfaces"), "plate_surfaces"):
            plate_surface = PlateSurface.from_dict(
                plate_surface_data,
                materials_by_id=id_to_material,
                nodes_by_id=id_to_node,
            )
            id_to_plate_surface[plate_surface.id] = plate_surface
            fers.add_plate_surface(plate_surface)

        # Plate elements
        for plate_data in as_list(data.get("plate_elements"), "plate_elements"):
            plate = PlateElement.from_dict(
                plate_data,
                nodes_by_id=id_to_node,
                materials_by_id=id_to_material,
                nodal_supports_by_id=id_to_support,
                source_surfaces_by_id=id_to_plate_surface,
            )
            fers.add_plate(plate)

        fers.solid_bodies = [
            SolidBody.from_dict(body_data, materials_by_id=id_to_material)
            for body_data in as_list(data.get("solid_bodies"), "solid_bodies")
        ]

        # Work geometry + entity groups (calculation-agnostic).
        for wa_data in as_list(data.get("work_axes"), "work_axes"):
            fers.add_work_axis(WorkAxis.from_dict(wa_data))
        for wp_data in as_list(data.get("work_planes"), "work_planes"):
            fers.add_work_plane(WorkPlane.from_dict(wp_data))
        for eg_data in as_list(data.get("entity_groups"), "entity_groups"):
            fers.add_entity_group(EntityGroup.from_dict(eg_data))

        membersets_by_id = {ms.id: ms for ms in fers.member_sets}

        # load cases
        for lc_data in as_list(data.get("load_cases"), "load_cases"):
            lc = LoadCase.from_dict(
                lc_data, nodes=id_to_node, members=id_to_member, member_sets=membersets_by_id
            )
            fers.add_load_case(lc)

        # load combinations
        for comb_data in as_list(data.get("load_combinations"), "load_combinations"):
            comb = LoadCombination.from_dict(comb_data, load_cases=fers.load_cases)
            fers.add_load_combination(comb)

        # imperfection cases
        for imp_data in data.get("imperfection_cases", []):
            ic = ImperfectionCase.from_dict(
                imp_data, load_combinations=fers.load_combinations, membersets_by_id=membersets_by_id
            )
            fers.add_imperfection_case(ic)

        fers._nodes = list(id_to_node.values())
        fers._materials = list(id_to_material.values())
        fers._sections = list(id_to_section.values())
        fers._shape_paths = list(id_to_shape_path.values())
        fers._nodal_supports = list(id_to_support.values())
        fers._member_hinges = list(id_to_hinge.values())
        fers._advance_id_counters()
        return fers

    def create_load_case(self, name, self_weight=False, load_duration=None, psi_2=None, action=None):
        """Add a load case and return it.

        ``self_weight=True`` puts the members' and plates' self-weight into this case: it
        switches ``analysis_options.enable_self_weight`` on and points
        ``self_weight_load_case_id`` at the new case, so each combination that
        factors the case factors the self-weight with it. Use it for the
        permanent-load case, G. Only one case can take the self-weight.

        ``load_duration`` and ``psi_2`` are for an EN 1995 timber check, ``psi_2``
        for the EN 1992 and ACI 318 concrete checks too: see :class:`LoadCase`. ``action`` ("Dead",
        "Live", "RoofLive", "Snow", "Rain", "Wind", "Seismic", "Temperature") is what
        :meth:`generate_asce7_combinations` reads.
        """
        options = self.settings.analysis_options
        if self_weight and options.self_weight_load_case_id is not None:
            raise ValueError(
                f"load case {options.self_weight_load_case_id} already takes the self-weight "
                "(analysis_options.self_weight_load_case_id); only one case can"
            )
        load_case = LoadCase(name=name, load_duration=load_duration, psi_2=psi_2, action=action)
        self.add_load_case(load_case)
        if self_weight:
            options.enable_self_weight = True
            options.self_weight_load_case_id = load_case.id
        return load_case

    def create_load_combination(
        self, name, load_cases_factors, situation=None, check="ALL", limit_state=None, design_basis=None
    ):
        """Add a combination of load cases, each scaled by its factor.

        ``limit_state`` ("ULS", "SLS", ... or a ``LimitState``) is what a unity check
        scoped to a limit state selects on: a combination without one is in no
        limit state's scope. ``situation`` is a free label the engine does not read.
        ``design_basis`` "AllowableStress" marks an ASCE 7 §2.4 (ASD) combination,
        which only an AISC 360 check in ASD reads.
        """
        load_combination = LoadCombination(
            name=name,
            load_cases_factors=load_cases_factors,
            situation=situation,
            check=check,
            limit_state=LoadCombination._parse_limit_state(limit_state),
            design_basis=design_basis,
        )
        self.add_load_combination(load_combination)
        return load_combination

    def generate_asce7_combinations(
        self,
        *,
        strength=True,
        allowable=True,
        live_half=False,
        sds=0.0,
        rho=1.0,
        _stacklevel=2,
    ):
        """Add the ASCE 7-22 combinations of this model's load cases and return them.

        Each load case's ``action`` decides where it goes; a case without one is
        left out, with a warning if it carries load. So is a Temperature case: ASCE 7
        leaves its factor to the engineer. ``strength`` adds the §2.3 (LRFD)
        combinations as ULS, ``allowable`` the §2.4 (ASD) ones as ULS with design basis
        AllowableStress.
        ``live_half`` takes the 0.5·L exception of §2.3.1, ``sds`` (S_DS) gives
        E_v = 0.2·S_DS·D and ``rho`` is the redundancy factor on Q_E.
        """
        from fers_core.loads import asce7

        options = self.settings.analysis_options
        self_weight_id = options.self_weight_load_case_id if options.enable_self_weight else None
        left_out = [
            f"'{lc.name}' (id {lc.id})"
            for lc in self.load_cases
            if lc.action is None and (lc.has_loads() or lc.id == self_weight_id)
        ]
        by_id = {lc.id: lc for lc in self.load_cases}
        made = []
        for combo in asce7.generate(
            [(lc.id, lc.action) for lc in self.load_cases],
            strength=strength,
            allowable=allowable,
            live_half=live_half,
            sds=sds,
            rho=rho,
        ):
            made.append(
                self.create_load_combination(
                    combo.name,
                    {by_id[i]: f for i, f in combo.factors.items()},
                    limit_state="ULS",
                    design_basis=combo.design_basis,
                )
            )
        if left_out:
            warnings.warn(
                f"No ASCE 7 combination has load case {', '.join(left_out)}: it has no action. "
                f"Set LoadCase.action to one of {', '.join(asce7.ACTION_TYPES)}.",
                stacklevel=_stacklevel,
            )
        heated = [f"'{lc.name}' (id {lc.id})" for lc in self.load_cases if lc.action == "Temperature"]
        if heated:
            warnings.warn(
                f"No ASCE 7 combination has load case {', '.join(heated)}: the factor on a "
                "temperature load is yours to set, at least 1.0 in strength design (§2.3.4) and 0.75 "
                "beside other loads in ASD (§2.4.4). Add it with create_load_combination.",
                stacklevel=_stacklevel,
            )
        return made

    def create_imperfection_case(self, load_combinations):
        imperfection_case = ImperfectionCase(loadcombinations=load_combinations)
        self.add_imperfection_case(imperfection_case)
        return imperfection_case

    def add_load_case(self, load_case):
        self.load_cases.append(load_case)

    def add_plate_surface(self, *plate_surfaces):
        for plate_surface in plate_surfaces:
            self.plate_surfaces.append(plate_surface)

    def add_plate(self, *plates):
        for plate in plates:
            self.plates.append(plate)

    def add_solid_body(self, *solid_bodies):
        """Add one or more :class:`SolidBody`. A model with solid bodies has no members or
        plates and is solved to first order, so this sets ``analysis_options.order`` to that."""
        self.solid_bodies.extend(solid_bodies)
        self.settings.analysis_options.order = AnalysisOrder.LINEAR

    def add_nodal_mass(self, *nodal_masses):
        """Attach one or more concentrated nodal masses (see `NodalMass`) for
        modal / seismic analysis."""
        for nodal_mass in nodal_masses:
            self.nodal_masses.append(nodal_mass)

    def add_work_axis(self, *work_axes):
        for work_axis in work_axes:
            self.work_axes.append(work_axis)

    def add_work_plane(self, *work_planes):
        for work_plane in work_planes:
            self.work_planes.append(work_plane)

    def add_entity_group(self, *entity_groups):
        for entity_group in entity_groups:
            self.entity_groups.append(entity_group)

    def add_load_combination(self, load_combination):
        self.load_combinations.append(load_combination)

    def add_member(self, *members):
        """Register members on the model's top-level member list (deduped by id)."""
        existing_ids = {m.id for m in self._members}
        for member in members:
            if member.id not in existing_ids:
                self._members.append(member)
                existing_ids.add(member.id)

    def add_member_set(self, *member_sets):
        for member_set in member_sets:
            self.member_sets.append(member_set)

    def add_imperfection_case(self, imperfection_case):
        self.imperfection_cases.append(imperfection_case)

    def add_buckling_analysis(self, reference=None, num_modes: int = 1, **kwargs):
        """Request a linear buckling analysis, and return its settings object.

        The settings classes already accept a ``LoadCase``/``LoadCombination``
        directly, so the wire's externally-tagged reference dict never has to be
        written by hand. What was still missing was the last step: you had to
        know that the request lives on ``model.analysis.buckling`` (or the
        equivalent ``model.buckling_analysis``) and assign it yourself. This
        follows the ``add_load_case`` / ``add_member_set`` convention instead::

            model.add_buckling_analysis(reference=load_combination, num_modes=5)

        Accepts every :class:`BucklingAnalysisSettings` keyword -- ``references``,
        ``all_combinations``, ``member_effective_lengths``,
        ``participation_threshold``, ``elements_per_member``, ``tolerance``,
        ``max_iterations`` -- and
        raises the same author-time errors, so a bad reference fails here rather
        than in the solver.
        """
        settings = BucklingAnalysisSettings(reference=reference, num_modes=num_modes, **kwargs)
        self.buckling_analysis = settings
        return settings

    def add_modal_analysis(self, num_modes: int = 1, **kwargs):
        """Request a modal (natural-frequency) analysis, and return its settings.

        Companion to :meth:`add_buckling_analysis`. Accepts every
        :class:`ModalAnalysisSettings` keyword, including ``stiffness_reference``
        and ``include_geometric_stiffness`` for a preloaded modal analysis::

            model.add_modal_analysis(num_modes=10, stiffness_reference=combo,
                                     include_geometric_stiffness=True)
        """
        settings = ModalAnalysisSettings(num_modes=num_modes, **kwargs)
        self.modal_analysis = settings
        return settings

    def add_seismic_analysis(self, spectrum_x, **kwargs):
        """Request a seismic analysis, and return its settings.

        Accepts every :class:`SeismicAnalysisSettings` keyword. The spectrum
        helpers build the design spectra::

            spectrum = SeismicAnalysisSettings.eurocode_spectrum(
                ag=2.0, ground_type="C", spectrum_type="TYPE1", q=2.0
            )
            model.add_seismic_analysis(spectrum, num_modes=12,
                                       mass_sources=[(live_load, 0.3)])

        The results arrive in ``model.resultsbundle.seismic``.
        """
        settings = SeismicAnalysisSettings(spectrum_x, **kwargs)
        self.seismic_analysis = settings
        return settings

    def add_time_history_analysis(self, ground_motions, **kwargs):
        """Request a time-history analysis, and return its settings.

        Accepts every :class:`TimeHistoryAnalysisSettings` keyword. The ground motions
        are records of your own or artificial ones that follow a spectrum::

            spectrum = SeismicAnalysisSettings.eurocode_spectrum(ag=2.0, ground_type="C", q=1.0)
            model.add_time_history_analysis(
                GroundMotion.from_spectrum(spectrum, count=3), static_load=gravity
            )

        The results arrive in ``model.resultsbundle.time_history``.
        """
        settings = TimeHistoryAnalysisSettings(ground_motions, **kwargs)
        self.time_history_analysis = settings
        return settings

    def add_unity_check(self, *checks):
        """Register one or more unity-check definitions (plain dicts in the
        solver schema - build them with `fers_core.unity_checks`)."""
        for c in checks:
            self.unity_checks.append(c.to_dict() if hasattr(c, "to_dict") else c)

    def unity_check_results(self):
        """Unity-check results from the last analysis (list of dicts), or []."""
        if self.resultsbundle is None:
            return []
        return getattr(self.resultsbundle, "unity_check_results", []) or []

    def compression_capacity(self, check_id: str = "ec3"):
        """Allowable axial compression of the governing member, in newtons.

        For a member carrying no moment every EN 1993-1-1 sub-check - §6.2.4
        axial, §6.3.1 flexural buckling, §6.3.1.4 torsional-flexural, §6.3.3
        interaction - is linear in the axial force, so the utilization scales
        with the load and the allowable follows from a single solve:

            N_allow = N_Ed / UC

        Returns `None` when the check did not run or the member carries no
        compression. Raises if the model was solved with a moment present, where
        that proportionality does not hold and the answer would be quietly wrong.
        """
        results = self.unity_check_results()
        entry = next((u for u in results if _uc_get(u, "check_id") == check_id), None)
        if entry is None:
            entry = results[0] if results else None
        if entry is None:
            return None
        gov = _uc_get(entry, "governing")
        if gov is None:
            return None

        trace = _uc_get(gov, "trace") or []
        rows = {_uc_get(st, "label"): st for st in trace}
        for label in rows:
            if label.startswith(("Bending", "LTB")):
                raise ValueError(
                    "compression_capacity() assumes pure axial load: this model's "
                    f"trace contains a {label!r} row, so the utilization is not "
                    "proportional to the axial force. Read the trace directly."
                )

        util = _uc_get(entry, "max_utilization")
        if util is None:
            util = _uc_get(gov, "utilization")
        if not util or util <= 0.0:
            return None

        # The engine publishes the demand behind the governing row (>= 0.2.64);
        # fall back to the axial row for an older one.
        demand = _uc_get(rows.get("Governing"), "demand")
        if demand is None:
            demand = _uc_get(rows.get("Axial (6.2.3/4)"), "demand")
        if demand is None:
            return None
        return demand / util

    def unity_report_html(self):
        """The consolidated unity-check HTML report from the last analysis, if the
        solver was asked to embed it (`settings.analysis_options.include_report_html`)."""
        if self.resultsbundle is None:
            return None
        return getattr(self.resultsbundle, "report_html", None)

    def number_of_elements(self):
        """Returns the total number of unique members and plates in the model."""
        return len(self.get_all_members()) + len(self.get_all_plates())

    def number_of_nodes(self):
        """Returns the total number of unique nodes in the model."""
        return len(self.get_all_nodes())

    def reset_counters(self):
        ImperfectionCase.reset_counter()
        LoadCase.reset_counter()
        LoadCombination.reset_counter()
        Member.reset_counter()
        MemberHinge.reset_counter()
        MemberSet.reset_counter()
        ScissorHinge.reset_counter()
        Node.reset_counter()
        NodalSupport.reset_counter()
        NodalLoad.reset_counter()
        NodalMoment.reset_counter()
        DistributedLoad.reset_counter()
        SurfaceLoad.reset_counter()
        MemberPointLoad.reset_counter()
        MemberPointMoment.reset_counter()
        PlatePressure.reset_counter()
        TemperatureLoad.reset_counter()
        PlateSurface.reset_counter()
        PlateElement.reset_counter()
        PlateOpening.reset_counter()
        SolidBody.reset_counter()
        SolidSupport.reset_counter()
        SolidLoad.reset_counter()
        WorkAxis.reset_counter()
        WorkPlane.reset_counter()
        EntityGroup.reset_counter()
        Section.reset_counter()
        Material.reset_counter()
        ShapePath.reset_counter()

    def _advance_id_counters(self) -> None:
        """Move every id counter past the ids this model uses, so that an object
        created after loading the model never takes the id of a loaded one."""

        def advance(cls, counter, ids):
            top = max((i for i in ids if isinstance(i, int)), default=0)
            if getattr(cls, counter) <= top:
                setattr(cls, counter, top + 1)

        advance(Node, "_node_counter", (node.id for node in self.get_all_nodes()))
        advance(Member, "_member_counter", (member.id for member in self.get_all_members()))
        advance(MemberSet, "_member_set_counter", (member_set.id for member_set in self.member_sets))
        advance(Section, "_section_counter", self.get_unique_sections_from_all_member_sets(ids_only=True))
        advance(Material, "_material_counter", self.get_unique_materials_from_all_member_sets(ids_only=True))
        advance(ShapePath, "_shape_counter", self.get_unique_shape_paths_from_all_member_sets(ids_only=True))
        advance(
            MemberHinge, "_hinge_counter", self.get_unique_member_hinges_from_all_member_sets(ids_only=True)
        )
        # NodalSupport keeps its counter in the class attribute `id`.
        advance(NodalSupport, "id", self.get_unique_nodal_support_from_all_member_sets(ids_only=True))
        advance(PlateSurface, "_plate_surface_counter", (surface.id for surface in self.plate_surfaces))
        advance(PlateElement, "_plate_counter", (plate.id for plate in self.plates))
        advance(
            PlateOpening,
            "_plate_opening_counter",
            (opening.id for surface in self.plate_surfaces for opening in surface.openings or []),
        )
        advance(SolidBody, "_solid_body_counter", (body.id for body in self.solid_bodies))
        advance(
            SolidSupport,
            "_solid_support_counter",
            (support.id for body in self.solid_bodies for support in body.supports),
        )
        advance(WorkAxis, "_work_axis_counter", (axis.id for axis in self.work_axes))
        advance(WorkPlane, "_work_plane_counter", (plane.id for plane in self.work_planes))
        advance(EntityGroup, "_entity_group_counter", (group.id for group in self.entity_groups))
        advance(LoadCase, "_load_case_counter", (case.id for case in self.load_cases))
        advance(
            LoadCombination,
            "_load_combination_counter",
            (combination.id for combination in self.load_combinations),
        )
        advance(
            ImperfectionCase,
            "_imperfection_case_counter",
            (case.imperfection_case_id for case in self.imperfection_cases),
        )
        for cls, counter, loads in (
            (NodalLoad, "_nodal_load_counter", "nodal_loads"),
            (NodalMoment, "_nodal_moment_counter", "nodal_moments"),
            (DistributedLoad, "_distributed_load_counter", "distributed_loads"),
            (SurfaceLoad, "_surface_load_counter", "surface_loads"),
            (MemberPointLoad, "_member_point_load_counter", "member_point_loads"),
            (MemberPointMoment, "_member_point_moment_counter", "member_point_moments"),
            (PlatePressure, "_plate_pressure_counter", "plate_pressures"),
            (TemperatureLoad, "_temperature_load_counter", "temperature_loads"),
            (SolidLoad, "_solid_load_counter", "solid_loads"),
        ):
            advance(cls, counter, (load.id for case in self.load_cases for load in getattr(case, loads)))

    @staticmethod
    def _moved_member_sets(member_sets, translation_vector, node_ids, member_ids, set_ids):
        """Copies of ``member_sets``, moved, with members and nodes of their own that
        take their ids from the three iterators. Sections, hinges and supports are
        shared with the originals.

        ``copy.copy`` carries every property, so only what must differ is named here.
        """
        dx, dy, dz = translation_vector
        nodes, members = {}, {}

        def moved_node(node):
            if node is None:
                return None
            if node.id not in nodes:
                new_node = copy.copy(node)
                new_node.id = next(node_ids)
                new_node.X, new_node.Y, new_node.Z = node.X + dx, node.Y + dy, node.Z + dz
                nodes[node.id] = new_node
            return nodes[node.id]

        for member_set in member_sets:
            for member in member_set.members:
                if member.id in members:
                    continue
                new_member = copy.copy(member)
                new_member.id = next(member_ids)
                new_member.start_node = moved_node(member.start_node)
                new_member.end_node = moved_node(member.end_node)
                new_member.reference_node = moved_node(member.reference_node)
                new_member.start_offset = copy.copy(member.start_offset)
                new_member.end_offset = copy.copy(member.end_offset)
                members[member.id] = new_member
                Member._all_members.append(new_member)
        for new_member in members.values():
            reference = new_member.reference_member
            if reference is not None:
                new_member.reference_member = members.get(reference.id, reference)

        new_sets = []
        for member_set in member_sets:
            new_set = copy.copy(member_set)
            new_set.id = next(set_ids)
            new_set.members = [members[member.id] for member in member_set.members]
            new_set.members_id = [member.id for member in new_set.members]
            new_set.buckling_restraints = [copy.copy(r) for r in member_set.buckling_restraints]
            for restraint in new_set.buckling_restraints:
                if restraint.node_id in nodes:
                    restraint.node_id = nodes[restraint.node_id].id
            if member_set.scissor_hinge_nodes is not None:
                new_set.scissor_hinge_nodes = [
                    nodes.get(getattr(node, "id", node), node) for node in member_set.scissor_hinge_nodes
                ]
            new_sets.append(new_set)
        return new_sets

    @staticmethod
    def translate_member_set(member_set, translation_vector):
        """
        Returns a copy of the member set, moved by ``translation_vector`` (dx, dy, dz).

        The copy has its own members and nodes, joined as in the original, with new
        ids, so both sets fit in one model. It keeps every property of the set and
        its members, and shares their sections, hinges and supports. A reference
        member outside the set is not copied: the copy refers to the same one.
        Loads are not copied, since they belong to a model's load cases. Two sets that
        share a node no longer do when each is moved by its own call.
        """
        model = FERS(reset_counters=False)
        model.add_member_set(member_set)
        # Ids given by hand do not move the counters on.
        model._advance_id_counters()
        (moved,) = FERS._moved_member_sets(
            [member_set],
            translation_vector,
            itertools.count(Node._node_counter),
            itertools.count(Member._member_counter),
            itertools.count(MemberSet._member_set_counter),
        )
        model.add_member_set(moved)
        model._advance_id_counters()
        return moved

    def create_combined_model_pattern(original_model, count, spacing_vector):
        """
        Creates a single model instance that contains the original model's member sets
        and ``count - 1`` copies of them, each one ``spacing_vector`` further along.

        The copies get ids above the original's, so none replaces an original node
        or member, and node ids stay consecutive, as the solver requires. Each copy
        keeps every property of its member sets and their members, and its reference
        members within the same copy. The combined model takes a copy of the
        original's settings. Only member sets are combined: load cases, plates and
        nodal masses are not.

        Args:
            original_model (FERS): The original model to replicate.
            count (int): The number of instances, the original included.
            spacing_vector (tuple): (dx, dy, dz) from one instance to the next.

        Returns:
            FERS: A model with the original member sets and their translated copies.
        """
        settings = copy.deepcopy(original_model.settings)
        # Load cases are not copied, so self-weight goes to a load case of its own.
        settings.analysis_options.self_weight_load_case_id = None
        # Not FERS(): it restarts the id counters, and the copies then took the
        # original's ids and replaced its members and nodes.
        combined_model = FERS(settings=settings, reset_counters=False)
        member_sets = list(original_model.get_all_member_sets())
        combined_model.add_member_set(*member_sets)

        def ids_after(items):
            return itertools.count(max((item.id for item in items), default=0) + 1)

        node_ids = ids_after(combined_model.get_all_nodes())
        member_ids = ids_after(original_model.get_all_members())
        set_ids = ids_after(member_sets)
        for i in range(1, count):
            shift = [component * i for component in spacing_vector]
            combined_model.add_member_set(
                *FERS._moved_member_sets(member_sets, shift, node_ids, member_ids, set_ids)
            )

        combined_model._advance_id_counters()
        return combined_model

    def translate_model(model, translation_vector):
        """
        Returns a copy of the model, moved by ``translation_vector`` (dx, dy, dz).

        The copy holds everything the model does, under the same ids and sharing
        nothing with it: members, plates, supports, masses, loads, combinations,
        checks, analysis requests and settings. What has a place moves along: nodes,
        surface load polygons, work axes and planes, and the reference point of a
        sway imperfection. Results are left out; solve the copy for its own.
        """
        dx, dy, dz = translation_vector
        # deepcopy takes what the memo holds for an object instead of copying it, and
        # adds each copy it makes, so a shared node or corner is in there once.
        memo = {id(model.resultsbundle): None}
        moved = copy.deepcopy(model, memo)
        for item in memo.values():
            if isinstance(item, Node):
                item.X, item.Y, item.Z = item.X + dx, item.Y + dy, item.Z + dz
            elif isinstance(item, SurfaceLoadVertex):
                item.x, item.y, item.z = item.x + dx, item.y + dy, item.z + dz
            elif isinstance(item, (WorkAxis, WorkPlane)):
                item.origin_x += dx
                item.origin_y += dy
                item.origin_z += dz
            elif isinstance(item, SwayImperfection):
                x, y, z = item.reference_point
                item.reference_point = (x + dx, y + dy, z + dz)
            elif isinstance(item, Member):
                Member._all_members.append(item)
        moved._advance_id_counters()
        return moved

    def _pick_result_set(self, loadcase=None, loadcombination=None):
        """Returns (results, key, is_loadcase); an int picks by 1-based position."""
        bundle = self.resultsbundle
        if bundle is None:
            raise ValueError("No analysis results available. Run an analysis first.")
        if loadcase is not None and loadcombination is not None:
            raise ValueError("Specify either loadcase or loadcombination, not both.")

        def names(group):
            return ", ".join(f"'{getattr(v, 'name', None) or k}'" for k, v in group.items()) or "none"

        if loadcase is None and loadcombination is None:
            if len(bundle.loadcases) == 1 and not bundle.loadcombinations:
                key = next(iter(bundle.loadcases))
                return bundle.loadcases[key], key, True
            raise ValueError(
                "Multiple results available: specify loadcase= or loadcombination=. "
                f"Available loadcases: {names(bundle.loadcases)}. "
                f"Available loadcombinations: {names(bundle.loadcombinations)}."
            )

        is_loadcase = loadcase is not None
        wanted = loadcase if is_loadcase else loadcombination
        group = bundle.loadcases if is_loadcase else bundle.loadcombinations
        label = "Loadcase" if is_loadcase else "Loadcombination"
        if isinstance(wanted, int):
            keys = list(group)
            if not 1 <= wanted <= len(keys):
                raise IndexError(f"{label} index {wanted} is out of range.")
            key = keys[wanted - 1]
        else:
            key = str(wanted)
            if key not in group:
                raise KeyError(f"{label} '{key}' not found. Available {label.lower()}s: {names(group)}")
        return group[key], key, is_loadcase

    @staticmethod
    def _member_diagram(
        results, member: Member, component: str, num_points: int
    ) -> Optional[Tuple[np.ndarray, np.ndarray]]:
        """``(x_frac, value)`` of one member's force diagram: the stations ``MemberResult.plot_diagram``
        draws, filled up with ``num_points`` even fractions."""
        member_result = (getattr(results, "member_results", None) or {}).get(str(member.id))
        if member_result is None:
            return None
        key = component.replace("_", "")
        stations, values = member_result._diagram_values(key)
        stations, values = np.asarray(stations, dtype=float), np.asarray(values, dtype=float)
        # Keep every station: a point load leaves two at one x_frac (the jump), and a peak between
        # even fractions would otherwise be cut off.
        grid = np.linspace(0.0, 1.0, max(2, num_points))
        grid = grid[~np.isin(grid, stations)]
        filled = np.interp(grid, stations, values)
        # The engine sends five stations; between them a moment follows its shear (dMz/dx = -Vy,
        # dMy/dx = Vz), which makes the curve exact under a uniform or linearly varying load. Only on
        # the engine's own series, which puts a station on each side of a point load.
        shear = {"mz": ("Vy", -1.0), "my": ("Vz", 1.0)}.get(key.lower())
        if shear is not None and member_result.internal_force_series and len(grid) and len(stations) > 1:
            _, shear_values = member_result._diagram_values(shear[0])
            if len(shear_values) == len(stations):
                slopes = shear[1] * member.length() * np.asarray(shear_values, dtype=float)
                filled = _hermite_between(stations, values, slopes, grid)
        x_frac = np.concatenate([stations, grid])
        order = np.argsort(x_frac, kind="stable")
        return x_frac[order], np.concatenate([values, filled])[order]

    def _diagram_plane_normal(self) -> Optional[np.ndarray]:
        """The global axis normal to a planar structure; None for a 3D structure or a single line."""
        min_coords, max_coords = self.get_structure_bounds()
        if min_coords is None or max_coords is None:
            return None
        spans = np.array(max_coords, dtype=float) - np.array(min_coords, dtype=float)
        thin = spans < 0.01 * float(np.linalg.norm(spans))
        if int(thin.sum()) != 1:
            return None
        normal = np.zeros(3)
        normal[int(np.argmax(thin))] = 1.0
        return normal

    def _view_normal(self) -> Optional[np.ndarray]:
        """The axis to look along for a planar structure or a line (Z, or X for a line along Z);
        None for a 3D structure."""
        normal = self._diagram_plane_normal()
        if normal is not None:
            return normal
        min_coords, max_coords = self.get_structure_bounds()
        if min_coords is None or max_coords is None:
            return None
        spans = np.array(max_coords, dtype=float) - np.array(min_coords, dtype=float)
        thin = spans < 0.01 * float(np.linalg.norm(spans))
        if int(thin.sum()) < 2:
            return None
        return np.array([1.0, 0.0, 0.0]) if not thin[2] else np.array([0.0, 0.0, 1.0])

    def _auto_plane_2d(self) -> str:
        """The global plane a 2D plot shows: the one the structure spans most, keeping Y (up) in view
        for a single line."""
        normal = self._view_normal()
        if normal is None:
            min_coords, max_coords = self.get_structure_bounds()
            if min_coords is None or max_coords is None:
                return "xy"
            spans = np.array(max_coords, dtype=float) - np.array(min_coords, dtype=float)
            normal = np.eye(3)[int(np.argmin(spans))]
        return {0: "yz", 1: "xz", 2: "xy"}[int(np.argmax(np.abs(normal)))]

    def get_structure_bounds(self):
        """
        Calculate the minimum and maximum coordinates of all nodes in the structure.

        Returns:
            tuple: A tuple ((min_x, min_y, min_z), (max_x, max_y, max_z)) representing
                the minimum and maximum coordinates of all nodes.
        """
        all_nodes = self.get_all_nodes()
        if not all_nodes:
            return None, None

        x_coords = [node.X for node in all_nodes]
        y_coords = [node.Y for node in all_nodes]
        z_coords = [node.Z for node in all_nodes]

        min_coords = (min(x_coords), min(y_coords), min(z_coords))
        max_coords = (max(x_coords), max(y_coords), max(z_coords))

        return min_coords, max_coords

    def get_all_load_cases(self):
        """Return all load cases in the model."""
        return self.load_cases

    def get_all_nodal_loads(self):
        """Return all nodal loads in the model."""
        nodal_loads = []
        for load_case in self.get_all_load_cases():
            nodal_loads.extend(load_case.nodal_loads)
        return nodal_loads

    def get_all_nodal_moments(self):
        """Return all nodal moments in the model."""
        nodal_moments = []
        for load_case in self.get_all_load_cases():
            nodal_moments.extend(load_case.nodal_moments)
        return nodal_moments

    def get_all_distributed_loads(self):
        """Return all line loads in the model."""
        distributed_loads = []
        for load_case in self.get_all_load_cases():
            distributed_loads.extend(load_case.distributed_loads)
        return distributed_loads

    def get_all_imperfection_cases(self):
        """Return all imperfection cases in the model."""
        return self.imperfection_cases

    def get_all_load_combinations(self):
        """Return all load combinations in the model."""
        return self.load_combinations

    def get_all_load_combinations_situations(self):
        return [load_combination.situation for load_combination in self.load_combinations]

    def get_all_member_sets(self):
        """Return all member sets in the model."""
        return self.member_sets

    @property
    def members(self) -> list:
        """All unique members in the model (property shorthand for get_all_members)."""
        return self.get_all_members()

    @property
    def nodes(self) -> list:
        """All unique nodes in the model (property shorthand for get_all_nodes)."""
        return self.get_all_nodes()

    def get_all_members(self):
        """Returns a list of all unique members in the model (top-level list plus
        any members referenced by member sets), deduplicated by id."""
        members = []
        member_ids = set()

        for member in self._members:
            if member.id not in member_ids:
                members.append(member)
                member_ids.add(member.id)

        for member_set in self.member_sets:
            for member in member_set.members:
                if member.id not in member_ids:
                    members.append(member)
                    member_ids.add(member.id)

        return members

    def get_all_plates(self):
        plates = []
        plate_ids = set()
        for plate in self.plates:
            if plate.id not in plate_ids:
                plates.append(plate)
                plate_ids.add(plate.id)
        return plates

    def find_members_by_first_node(self, node):
        """
        Finds all members whose start node matches the given node.

        Args:
            node (Node): The node to search for at the start of members.

        Returns:
            List[Member]: A list of members starting with the given node.
        """
        matching_members = []
        for member in self.get_all_members():
            if member.start_node == node:
                matching_members.append(member)
        return matching_members

    def get_all_nodes(self):
        """Returns a list of all unique nodes in the model: those of a loaded
        document, in its order, then any the members, plates and nodal masses
        reach."""
        used = []
        for member in self.get_all_members():
            used.append(member.start_node)
            used.append(member.end_node)
            if member.reference_node is not None:
                used.append(member.reference_node)
        for plate in self.plates:
            used.extend(plate.nodes)
        for plate_surface in self.plate_surfaces:
            used.extend(plate_surface.boundary_nodes)
            for opening in plate_surface.openings or []:
                used.extend(opening.boundary_nodes or [])
        used.extend(mass.node for mass in self.nodal_masses if isinstance(mass.node, Node))
        return _defined_then_used(self._nodes, used)

    def get_node_by_pk(self, pk):
        """Returns a node by its PK."""
        for node in self.get_all_nodes():
            if node.id == pk:
                return node
        return None

    def get_unique_materials_from_all_member_sets(self, ids_only: bool = False):
        """
        Collect unique materials used across all member sets. Ignores members without a section.
        Deduplicates by material.id.
        """
        by_id = {}
        for member in self.get_all_members():
            section = getattr(member, "section", None)
            if section is None:
                continue
            material = getattr(section, "material", None)
            if material is None:
                continue
            by_id[material.id] = material
        for plate_surface in self.plate_surfaces:
            by_id[plate_surface.material.id] = plate_surface.material
        for plate in self.plates:
            by_id[plate.material.id] = plate.material
        for body in self.solid_bodies:
            by_id[body.material.id] = body.material
        materials = _defined_then_used(self._materials, by_id.values())
        return [material.id for material in materials] if ids_only else materials

    def get_unique_shape_paths_from_all_member_sets(self, ids_only: bool = False):
        """
        Collect unique ShapePath instances used across all member sets.
        Ignores members without a section or without a shape_path.
        """
        unique_shape_paths = {}
        for member in self.get_all_members():
            section = getattr(member, "section", None)
            if section is None or getattr(section, "shape_path", None) is None:
                continue
            sp = section.shape_path
            if sp.id not in unique_shape_paths:
                unique_shape_paths[sp.id] = sp
        shape_paths = _defined_then_used(self._shape_paths, unique_shape_paths.values())
        return [path.id for path in shape_paths] if ids_only else shape_paths

    def get_unique_nodal_support_from_all_member_sets(self, ids_only=False):
        """
        Collects and returns unique NodalSupport instances used across all member sets in the model.

        Args:
            ids_only (bool): If True, return only the unique NodalSupport IDs.
                            Otherwise, return NodalSupport objects.

        Returns:
            list: List of unique NodalSupport instances or their IDs.
        """
        unique_nodal_supports = {}

        # Every node, not only the members' end nodes: a support on a reference
        # node or on a plate surface's edge is written too.
        for node in self.get_all_nodes():
            if node.nodal_support and node.nodal_support.id not in unique_nodal_supports:
                unique_nodal_supports[node.nodal_support.id] = node.nodal_support

        supports = _defined_then_used(self._nodal_supports, unique_nodal_supports.values())
        return [support.id for support in supports] if ids_only else supports

    def get_unique_sections_from_all_member_sets(self, ids_only: bool = False):
        """
        Collect unique sections used across all member sets. Ignores members without a section.
        Deduplicates by section.id.
        """
        by_id = {}
        for member in self.get_all_members():
            section = getattr(member, "section", None)
            if section is None:
                continue
            by_id[section.id] = section
        sections = _defined_then_used(self._sections, by_id.values())
        return [section.id for section in sections] if ids_only else sections

    def get_unique_member_hinges_from_all_member_sets(self, ids_only: bool = False):
        """
        Collect unique member hinges used across all member sets.
        Deduplicates by hinge.id.
        """
        by_id = {}
        for member in self.get_all_members():
            if member.start_hinge:
                by_id[member.start_hinge.id] = member.start_hinge
            if member.end_hinge:
                by_id[member.end_hinge.id] = member.end_hinge
        hinges = _defined_then_used(self._member_hinges, by_id.values())
        return [hinge.id for hinge in hinges] if ids_only else hinges

    def get_unique_scissor_hinges_from_all_member_sets(self, ids_only: bool = False):
        """Collect the scissor hinges the member sets use, deduplicated by id."""
        by_id = {}
        for member_set in self.member_sets:
            hinge = getattr(member_set, "scissor_hinge", None)
            if hinge is not None:
                by_id[hinge.id] = hinge
        return list(by_id.keys()) if ids_only else list(by_id.values())

    def generate_plate_meshes(self) -> list[PlateElement]:
        """Client-side meshing: triangulate every plate surface into plate elements.

        As the engine meshes: a point at a node's coordinates is that node, for every
        surface, and surfaces that share a ``mesh_group_id`` take each other's edge
        points, so their meshes join along the whole edge. Surfaces outside one group
        whose edge points do not match warn (hanging nodes).
        """
        from ..plates.mesh import points_inside_edges

        retained_plates = [plate for plate in self.plates if plate.source_surface_id is None]
        next_element_id = max([plate.id for plate in retained_plates], default=0) + 1
        next_node_id = max([node.id for node in self.get_all_nodes()], default=0) + 1
        node_cache = {(round(n.X, 9), round(n.Y, 9), round(n.Z, 9)): n for n in self.get_all_nodes()}

        surfaces = list(self.plate_surfaces)
        rings = {s.id: s.boundary_points() for s in surfaces}

        def grouped(a, b) -> bool:
            return a is not b and a.mesh_group_id is not None and a.mesh_group_id == b.mesh_group_id

        hanging = []
        for s in surfaces:
            for t in surfaces:
                if t is not s and not grouped(s, t):
                    count = len(points_inside_edges(rings[s.id], rings[t.id]))
                    if count:
                        hanging.append(f"{count} of surface {t.id} on an edge of surface {s.id}")
        if hanging:
            warnings.warn(
                "Plate surfaces meet along an edge where mesh points of one have no partner in the "
                f"other ({'; '.join(hanging)}): they are joined at the shared points only, which "
                "makes the plates too soft there. Give them the same mesh_group_id.",
                stacklevel=2,
            )

        generated_plates: list[PlateElement] = []
        for plate_surface in surfaces:
            mates = [p for t in surfaces if grouped(plate_surface, t) for p in rings[t.id]]
            elements, next_element_id, next_node_id = plate_surface.generate_plate_elements(
                next_element_id=next_element_id,
                next_node_id=next_node_id,
                edge_points=mates,
                node_cache=node_cache,
            )
            generated_plates.extend(elements)

        self.plates = retained_plates + generated_plates
        return generated_plates

    def get_unique_situations(self):
        """
        Returns a set of unique conditions used in the model, identified by their names.
        """
        unique_situations = set()
        for load_combination in self.load_combinations:
            if load_combination.situation:
                unique_situations.add(load_combination.situation)
        return unique_situations

    def get_unique_material_names(self):
        """Returns a set of unique material names used in the model (skips members without a section)."""
        unique_materials = set()
        for member_set in self.member_sets:
            for member in member_set.members:
                section = getattr(member, "section", None)
                if section is None or getattr(section, "material", None) is None:
                    continue
                unique_materials.add(section.material.name)
        return unique_materials

    def get_unique_section_names(self):
        """Returns a set of unique section names used in the model (skips members without a section)."""
        unique_sections = set()
        for member_set in self.member_sets:
            for member in member_set.members:
                section = getattr(member, "section", None)
                if section is None:
                    continue
                unique_sections.add(section.name)
        return unique_sections

    def get_all_unique_member_hinges(self):
        """Return all unique member hinge instances in the model."""
        unique_hinges = set()

        for member_set in self.member_sets:
            for member in member_set.members:
                # Check if the member has a start hinge and add it to the set if it does
                if member.start_hinge is not None:
                    unique_hinges.add(member.start_hinge)

                # Check if the member has an end hinge and add it to the set if it does
                if member.end_hinge is not None:
                    unique_hinges.add(member.end_hinge)

        return unique_hinges

    def get_load_case_by_name(self, name):
        """Retrieve a load case by its name."""
        for load_case in self.load_cases:
            if load_case.name == name:
                return load_case
        return None

    def get_membersets_by_classification(self, classification_pattern):
        if re.match(r"^\w+$", classification_pattern):
            matching_member_sets = [
                member_set
                for member_set in self.member_sets
                if classification_pattern in member_set.classification
            ]
        else:
            compiled_pattern = re.compile(classification_pattern)
            matching_member_sets = [
                member_set
                for member_set in self.member_sets
                if compiled_pattern.search(member_set.classification)
            ]
        return matching_member_sets

    def get_load_combination_by_name(self, name):
        """Retrieve the first load case by its name."""
        for load_combination in self.load_combinations:
            if load_combination.name == name:
                return load_combination
        return None

    def get_load_combination_by_pk(self, pk):
        """Retrieve a load case by its pk."""
        for load_combination in self.load_combinations:
            if load_combination.id == pk:
                return load_combination
        return None

    def _heated_points(self, load: TemperatureLoad) -> list:
        """Points of what a temperature load acts on; its label goes in their middle."""
        if load.surface_id is not None:
            surfaces = [s for s in self.plate_surfaces if s.id == load.surface_id]
            return [point for surface in surfaces for point in surface.boundary_points()]
        if load.plate_element_id is not None:
            nodes = [n for plate in self.plates if plate.id == load.plate_element_id for n in plate.nodes]
        elif load.member is not None or load.member_set is not None:
            members = [load.member] if load.member is not None else load.member_set.members
            nodes = [node for m in members for node in (m.start_node, m.end_node)]
        else:
            nodes = self.get_all_nodes()
        return [(node.X, node.Y, node.Z) for node in nodes]

    def plot_model_3d(
        self,
        show_nodes: bool = True,
        show_sections: bool = True,
        show_local_axes: bool = False,
        local_axes_at_midspan: bool = False,
        display_Local_axes_scale: float = 1.0,
        loadcase: Optional[str] = None,
        loadcombination: Optional[str] = None,
        display_load_scale: float = 1.0,
        show_load_labels: bool = True,
        show_supports: bool = True,
        show_support_labels: bool = True,
        support_size_fraction: float = 0.05,
        show_support_base_for_fixed: bool = True,
    ):
        """
        Creates an interactive 3D PyVista plot of the entire model, aligning
        sections to each member's axis.

        Parameters:
        - show_nodes: Whether to show node spheres.
        - show_sections: Whether to extrude sections along members' axes.
        - show_local_axes: Whether to plot local axes at each member.
        - local_axes_at_midspan: Draw local axes at midspan instead of start node.
        - display_Local_axes_scale: Scale for local axes arrows.
        - loadcase: Name of a single load case to display loads for.
        - loadcombination: Name of a load combination to display loads for.
          All contributing load cases are shown with their factors applied.
        - display_load_scale: Scale factor for point loads.
        - show_load_labels: Show load magnitudes next to arrows.
        - show_supports: Draw nodal supports visualization.
        - show_support_labels: Add compact text label per support (U[...] R[...]).
        - support_size_fraction: Size of support arrows vs model bounding size.
        - show_support_base_for_fixed: If True, draw a flat square (plate) for
        all-fixed translational supports.
        """
        pv = require("pyvista", "plot")

        # Build plot
        plotter = pv.Plotter()

        all_points = []
        all_lines = []
        offset = 0

        members = self.get_all_members()

        min_coords, max_coords = self.get_structure_bounds()
        if min_coords and max_coords:
            structure_size = np.linalg.norm(np.array(max_coords) - np.array(min_coords))
        else:
            structure_size = 1.0

        arrow_scale_for_loads = structure_size * 0.5
        support_arrow_scale = max(1e-6, structure_size * support_size_fraction)

        for m in members:
            s = m.start_node
            e = m.end_node
            all_points.append((s.X, s.Y, s.Z))
            all_points.append((e.X, e.Y, e.Z))
            all_lines.extend([2, offset, offset + 1])
            offset += 2

        all_points = np.array(all_points, dtype=np.float32)
        poly = pv.PolyData(all_points)
        poly.lines = np.array(all_lines, dtype=np.int32)
        plotter.add_mesh(poly, color="blue", line_width=2, label="Members")

        if show_sections:
            for m in members:
                s = m.start_node
                e = m.end_node
                sec = getattr(m, "section", None)
                if sec is None or getattr(sec, "shape_path", None) is None:
                    continue
                coords_2d, edges = sec.shape_path.get_shape_geometry()
                coords_local = np.array([[0.0, y, z] for y, z in coords_2d], dtype=np.float32)
                lx, ly, lz = m.local_coordinate_system()
                T = np.column_stack((lx, ly, lz))
                coords_g = coords_local @ T.T + np.array([s.X, s.Y, s.Z])
                pd = pv.PolyData(coords_g)
                line_arr = []
                for a, b in edges:
                    line_arr.extend((2, a, b))
                pd.lines = np.array(line_arr, dtype=np.int32)
                dx, dy, dz = e.X - s.X, e.Y - s.Y, e.Z - s.Z
                extr = pd.extrude([dx, dy, dz], capping=True)
                plotter.add_mesh(extr, color="steelblue", label=f"Section {sec.name}")

        if show_local_axes:
            for idx, m in enumerate(members):
                s = m.start_node
                e = m.end_node
                lx, ly, lz = m.local_coordinate_system()
                p0 = np.array([s.X, s.Y, s.Z], dtype=float)
                origin = 0.5 * (p0 + np.array([e.X, e.Y, e.Z], dtype=float)) if local_axes_at_midspan else p0
                sc = display_Local_axes_scale
                if idx == 0:
                    plotter.add_arrows(origin, lx * sc, color="red", label="Local X")
                    plotter.add_arrows(origin, ly * sc, color="green", label="Local Y")
                    plotter.add_arrows(origin, lz * sc, color="blue", label="Local Z")
                else:
                    plotter.add_arrows(origin, lx * sc, color="red")
                    plotter.add_arrows(origin, ly * sc, color="green")
                    plotter.add_arrows(origin, lz * sc, color="blue")

        # Collect load cases to render (with factors)
        load_cases_to_render: list[tuple] = []  # [(LoadCase, factor), ...]
        if loadcombination:
            combo = self.get_load_combination_by_name(loadcombination)
            if combo:
                for lc_obj, factor in combo.load_cases_factors.items():
                    load_cases_to_render.append((lc_obj, factor))
            else:
                print(f"Warning: load combination '{loadcombination}' not found.")
        elif loadcase:
            lc = self.get_load_case_by_name(loadcase)
            if lc:
                load_cases_to_render.append((lc, 1.0))
            else:
                print(f"Warning: load case '{loadcase}' not found.")

        # Resolve units for load labels
        _us = self.settings.unit_settings if self.settings else None
        _force_unit = getattr(_us, "force_unit", "N") if _us else "N"
        _length_unit = getattr(_us, "length_unit", "m") if _us else "m"
        _distributed_unit = f"{_force_unit}/{_length_unit}"
        _degree = {"fahrenheit": "°F", "kelvin": "K"}.get(getattr(_us, "temperature_unit", None), "°C")

        # ── Helper: build meshes for one load case at a given scale ──
        def _build_load_meshes(lc, factor, scale, color):
            """Return list of (mesh_or_points, add_kwargs) tuples for one load case."""
            items = []  # [(pv_object, dict_of_add_mesh_kwargs), ...]

            # Nodal loads
            for nl in lc.nodal_loads:
                node = nl.node
                factored_mag = nl.magnitude * factor
                vec = np.array(nl.direction) * factored_mag * scale
                mag = np.linalg.norm(vec)
                if mag > 0:
                    direction = vec / mag
                    pos = np.array([node.X, node.Y, node.Z])
                    arrow_mesh = pv.Arrow(start=pos, direction=direction, scale=arrow_scale_for_loads)
                    items.append(("mesh", arrow_mesh, {"color": color, "line_width": 2}))
                    # Label at arrow midpoint
                    mid = pos + direction * (arrow_scale_for_loads / 2.0)
                    if show_load_labels:
                        items.append(("label", mid, f"{factored_mag:.2f} {_force_unit}", color))

            # Distributed loads
            for dl in lc.distributed_loads:
                member = dl.member
                start_node = member.start_node
                end_node = member.end_node
                member_vec = np.array(
                    [
                        end_node.X - start_node.X,
                        end_node.Y - start_node.Y,
                        end_node.Z - start_node.Z,
                    ]
                )
                member_length = np.linalg.norm(member_vec)
                if member_length < 1e-6:
                    continue

                factored_start_mag = dl.magnitude * factor
                factored_end_mag = dl.end_magnitude * factor
                start_pos = np.array([start_node.X, start_node.Y, start_node.Z]) + member_vec * dl.start_frac
                end_pos = np.array([start_node.X, start_node.Y, start_node.Z]) + member_vec * dl.end_frac
                num_arrows = max(3, int((dl.end_frac - dl.start_frac) * member_length / structure_size * 10))

                envelope_pts = []
                base_pts = []
                for i in range(num_arrows):
                    t = i / (num_arrows - 1) if num_arrows > 1 else 0.5
                    pos = start_pos + t * (end_pos - start_pos)
                    mag_at_pos = factored_start_mag + t * (factored_end_mag - factored_start_mag)
                    load_vec = np.array(dl.direction) * mag_at_pos * scale
                    load_mag = np.linalg.norm(load_vec)
                    if load_mag > 1e-6:
                        direction = load_vec / load_mag
                        al = arrow_scale_for_loads * 0.4
                        arrow = pv.Arrow(start=pos, direction=direction, scale=al)
                        items.append(("mesh", arrow, {"color": color}))
                        tip = pos + direction * al
                        envelope_pts.append(tip)
                        base_pts.append(pos)
                        # vertical connector
                        items.append(
                            ("mesh", pv.Line(pos, tip), {"color": color, "line_width": 1, "opacity": 0.6})
                        )

                if len(envelope_pts) > 1:
                    env_line = pv.lines_from_points(np.array(envelope_pts))
                    items.append(("mesh", env_line, {"color": color, "line_width": 3}))

                # label at midpoint
                if show_load_labels and num_arrows > 0:
                    mid_pos = (start_pos + end_pos) / 2.0
                    if abs(factored_start_mag - factored_end_mag) < 1e-6:
                        txt = f"{factored_start_mag:.2f} {_distributed_unit}"
                    else:
                        txt = f"{factored_start_mag:.2f} → {factored_end_mag:.2f} {_distributed_unit}"
                    items.append(("label", mid_pos, txt, color))

            if show_load_labels:
                for tl in lc.temperature_loads:
                    points = self._heated_points(tl)
                    if points:
                        items.append(("label", np.mean(points, axis=0), tl.label(factor, _degree), color))

            return items

        # Add load case actors to the scene
        _lc_colors = [
            "#FFA500",
            "#FF6B6B",
            "#4CAF50",
            "#2196F3",
            "#9C27B0",
            "#00BCD4",
            "#FF9800",
            "#E91E63",
            "#8BC34A",
            "#3F51B5",
            "#FFEB3B",
            "#795548",
            "#607D8B",
            "#FF5722",
            "#009688",
        ]

        # Track actors per load case for checkbox toggling
        lc_actor_groups: list[tuple[str, str, list]] = []  # [(name, color, [actors])]

        for lc_idx, (lc, factor) in enumerate(load_cases_to_render):
            color = _lc_colors[lc_idx % len(_lc_colors)]
            lc_name = f"{lc.name} (×{factor:.2g})" if len(load_cases_to_render) > 1 else lc.name
            items = _build_load_meshes(lc, factor, display_load_scale, color)
            actors = []
            for item in items:
                if item[0] == "mesh":
                    _, mesh_obj, kwargs = item
                    actor = plotter.add_mesh(mesh_obj, **kwargs)
                    actors.append(actor)
                elif item[0] == "label":
                    _, pos, txt, clr = item
                    actor = plotter.add_point_labels(
                        pos,
                        [txt],
                        font_size=12,
                        text_color=clr,
                        always_visible=show_load_labels,
                    )
                    actors.append(actor)
            lc_actor_groups.append((lc_name, color, actors))

        # Checkbox widgets to toggle each load case (top-left)
        if len(lc_actor_groups) > 1:
            _win_w, _win_h = plotter.window_size
            for cb_idx, (lc_name, color, actors) in enumerate(lc_actor_groups):

                def _make_toggle(actor_list):
                    def toggle(flag):
                        for a in actor_list:
                            if hasattr(a, "SetVisibility"):
                                a.SetVisibility(flag)
                            # For label actors (vtkActor2D)
                            elif hasattr(a, "GetVisibility"):
                                a.SetVisibility(flag)
                        plotter.render()

                    return toggle

                _y = _win_h - 40 - cb_idx * 40
                plotter.add_checkbox_button_widget(
                    _make_toggle(actors),
                    value=True,
                    position=(10, _y),
                    size=30,
                    color_on=color,
                    color_off="grey",
                )
                # Label next to checkbox
                plotter.add_text(
                    lc_name,
                    position=(50, _y + 4),
                    font_size=9,
                    color=color,
                )

        if show_nodes:
            nodes = self.get_all_nodes()
            pts = np.array([(n.X, n.Y, n.Z) for n in nodes], dtype=np.float32)
            cloud = pv.PolyData(pts)
            glyph = cloud.glyph(
                geom=pv.Sphere(radius=max(1e-6, structure_size * 0.01)), scale=False, orient=False
            )
            plotter.add_mesh(glyph, color="red", label="Nodes")

        # Supports: arrows + optional square plate for all-fixed translations
        if show_supports:
            legend_types: set[str] = set()
            plate_legend_added = False
            axis_dirs = {
                "X": np.array([1.0, 0.0, 0.0]),
                "Y": np.array([0.0, 1.0, 0.0]),
                "Z": np.array([0.0, 0.0, 1.0]),
            }

            for node in self.get_all_nodes():
                sup = getattr(node, "nodal_support", None)
                if not sup:
                    continue

                pos = np.array([node.X, node.Y, node.Z], dtype=float)

                # Colored arrows by translational condition per axis
                for axis_name, axis_vec in axis_dirs.items():
                    ctype = get_condition_type(sup.displacement_conditions.get(axis_name))
                    color_val = color_for_condition_type(ctype)
                    label = None
                    # One legend item per condition type
                    if ctype not in legend_types:
                        label = f"Support: {ctype}"
                        legend_types.add(ctype)
                    plotter.add_arrows(pos, axis_vec * support_arrow_scale, color=color_val, label=label)

                # Flat square plate if all three translations are fixed
                if show_support_base_for_fixed and translational_summary(sup) == "all_fixed":
                    plate_size = support_arrow_scale * 1.2  # edge length in X and Y
                    plate_thickness = support_arrow_scale * 0.15  # thin in Z to read as a square "plate"
                    # Square in the global XY plane (thin along Z)
                    plate = pv.Cube(
                        center=pos, x_length=plate_size, y_length=plate_size, z_length=plate_thickness
                    )
                    plotter.add_mesh(
                        plate,
                        color="black",
                        opacity=0.8,
                        label=None if plate_legend_added else "Fixed support (plate)",
                    )
                    plate_legend_added = True

                if show_support_labels:
                    text = format_support_label(sup)
                    label_pos = pos + np.array([1.0, 1.0, 1.0]) * (support_arrow_scale * 0.6)
                    plotter.add_point_labels(
                        label_pos, [text], font_size=12, text_color="black", always_visible=True
                    )

        plotter.add_legend(loc="lower right")

        min_coords, max_coords = self.get_structure_bounds()
        if min_coords and max_coords:
            margin = 0.5
            x_min, y_min, z_min = (c - margin for c in min_coords)
            x_max, y_max, z_max = (c + margin for c in max_coords)
            plotter.show_grid(bounds=[x_min, x_max, y_min, y_max, z_min, z_max], color="gray")
        else:
            plotter.show_grid(color="gray")

        plotter.show(title="FERS 3D Model")

    def plot_results_2d(
        self,
        *,
        plane: str = "auto",
        loadcase: Optional[Union[int, str]] = None,
        loadcombination: Optional[Union[int, str]] = None,
        # Deformation options (default: shown unless a diagram is asked for)
        show_deformations: Optional[bool] = None,
        deformation_scale: float = 100.0,
        deformation_num_points: int = 41,
        show_original_shape: bool = True,
        original_line_width: float = 1.5,
        deformed_line_width: float = 2.0,
        original_color: str = "#4b5563",
        deformed_color: str = "#dc2626",
        show_nodes: bool = True,
        node_point_size: int = 12,
        node_color: str = "black",
        show_supports: bool = False,  # keep False by default to keep the plot clean
        annotate_supports: bool = False,
        support_marker_size: int = 60,
        support_marker_edgecolor: str = "white",
        support_annotation_fontsize: int = 8,
        support_annotation_offset_xy: tuple[int, int] = (6, 6),
        # Local bending moment options (off by default)
        plot_local_bending_moment: Optional[str] = None,  # one of: None, "M_x", "M_y", "M_z"
        moment_num_points: int = 41,
        moment_scale: Optional[float] = None,  # None = auto scale based on structure size and maxima
        moment_diagram_style: str = "filled",  # "filled" or "line"
        moment_face_alpha: float = 0.35,
        # Axes and layout
        equal_aspect: bool = True,
        title: Optional[str] = None,
    ):
        """
        Show 2D results in a global projection plane ("xy", "xz" or "yz"; "auto" picks the
        structure's own plane).

        Default behavior:
            - Plots the deformed shape, or with 'plot_local_bending_moment' set, that diagram
            on the undeformed structure.

        Notes:
            - Deformed centerlines are computed using 'centerline_path_points' in 3D,
            then projected to the chosen plane.
            - Local bending moments (M_x, M_y, M_z) are read from the results, with the
            same values as ``MemberResult.plot_diagram``. A moment is drawn on the tension
            side; other components along local y (V_z along local z). Labels give the end
            values and the extremes.
        """
        import numpy as np

        plt = require("matplotlib.pyplot", "plot")

        chosen_results, selected_key, _ = self._pick_result_set(loadcase, loadcombination)
        chosen_title = getattr(chosen_results, "name", None) or str(selected_key)
        if plane.lower() == "auto":
            plane = self._auto_plane_2d()
        if show_deformations is None:
            show_deformations = plot_local_bending_moment is None

        # Plane helpers
        def project_xyz_to_plane(
            x_value: float, y_value: float, z_value: float, plane_name: str
        ) -> tuple[float, float]:
            lower = plane_name.lower()
            if lower == "xy":
                return x_value, y_value
            if lower == "xz":
                return x_value, z_value
            if lower == "yz":
                return y_value, z_value
            raise ValueError("plane must be one of 'xy', 'xz', or 'yz'")

        def axis_labels_for_plane(plane_name: str) -> tuple[str, str]:
            lower = plane_name.lower()
            if lower == "xy":
                return "X", "Y"
            if lower == "xz":
                return "X", "Z"
            if lower == "yz":
                return "Y", "Z"
            raise ValueError("plane must be one of 'xy', 'xz', or 'yz'")

        # Gather node displacements (for deformed centerlines)
        need_displacements = show_deformations or (plot_local_bending_moment is not None)
        node_displacements: dict[int, Tuple[np.ndarray, np.ndarray]] = {}
        if need_displacements:
            displacement_nodes = getattr(chosen_results, "displacement_nodes", {}) or {}
            for node_id_string, disp in displacement_nodes.items():
                node_id = int(node_id_string)
                node_object = self.get_node_by_pk(node_id)
                if node_object is None:
                    continue
                if disp:
                    displacement_global = np.array([disp.dx, disp.dy, disp.dz], dtype=float)
                    rotation_global = np.array([disp.rx, disp.ry, disp.rz], dtype=float)
                else:
                    displacement_global = np.zeros(3, dtype=float)
                    rotation_global = np.zeros(3, dtype=float)
                node_displacements[node_id] = (displacement_global, rotation_global)

        # Prepare plotting

        unit_settings = self.settings.unit_settings if self.settings else None
        length_unit = getattr(unit_settings, "length_unit", None) or "m"
        force_unit = getattr(unit_settings, "force_unit", None) or "N"

        figure, axes = plt.subplots()
        x_label, y_label = axis_labels_for_plane(plane)
        axes.set_xlabel(f"{x_label} [{length_unit}]")
        axes.set_ylabel(f"{y_label} [{length_unit}]")
        drawn_points: list[np.ndarray] = []

        # Compute structure span in the plotted plane for auto scaling
        min_coords, max_coords = self.get_structure_bounds()
        if min_coords is not None and max_coords is not None:
            if plane.lower() == "xy":
                span_x = max(1e-9, max_coords[0] - min_coords[0])
                span_y = max(1e-9, max_coords[1] - min_coords[1])
            elif plane.lower() == "xz":
                span_x = max(1e-9, max_coords[0] - min_coords[0])
                span_y = max(1e-9, max_coords[2] - min_coords[2])
            else:  # "yz"
                span_x = max(1e-9, max_coords[1] - min_coords[1])
                span_y = max(1e-9, max_coords[2] - min_coords[2])
            structure_span_in_plane = float(np.hypot(span_x, span_y))
        else:
            structure_span_in_plane = 1.0

        # Draw original and deformed centerlines
        if show_original_shape or show_deformations:
            for member in self.get_all_members():
                start_displacement, start_rotation = node_displacements.get(
                    member.start_node.id, (np.zeros(3), np.zeros(3))
                )
                end_displacement, end_rotation = node_displacements.get(
                    member.end_node.id, (np.zeros(3), np.zeros(3))
                )

                # Compute original and deformed 3D polylines along the centerline
                original_curve_3d, deformed_curve_3d = centerline_path_points(
                    member,
                    start_displacement,
                    start_rotation,
                    end_displacement,
                    end_rotation,
                    max(2, deformation_num_points),
                    deformation_scale,
                )

                # Project to the selected plane
                original_xy = np.array(
                    [project_xyz_to_plane(p[0], p[1], p[2], plane) for p in original_curve_3d], dtype=float
                )
                deformed_xy = np.array(
                    [project_xyz_to_plane(p[0], p[1], p[2], plane) for p in deformed_curve_3d], dtype=float
                )

                if show_original_shape:
                    drawn_points.append(original_xy)
                    axes.plot(
                        original_xy[:, 0],
                        original_xy[:, 1],
                        color=original_color,
                        linewidth=original_line_width,
                        zorder=1,
                        label="Original Shape" if member == self.get_all_members()[0] else None,
                    )

                if show_deformations:
                    drawn_points.append(deformed_xy)
                    axes.plot(
                        deformed_xy[:, 0],
                        deformed_xy[:, 1],
                        color=deformed_color,
                        linewidth=deformed_line_width,
                        zorder=2,
                        label="Deformed Shape" if member == self.get_all_members()[0] else None,
                    )

        # Optional: draw nodes
        if show_nodes:
            node_points_projected = [project_xyz_to_plane(n.X, n.Y, n.Z, plane) for n in self.get_all_nodes()]
            if node_points_projected:
                axes.scatter(
                    [p[0] for p in node_points_projected],
                    [p[1] for p in node_points_projected],
                    s=node_point_size,
                    c=node_color,
                    zorder=6,
                    edgecolors="none",
                )

        # Optional: draw supports in 2D (very compact, plane-aware)
        if show_supports:
            from fers_core.supports.support_utils import (
                get_condition_type,
                color_for_condition_type,
                format_support_short,
            )

            def in_plane_axes(plane_name: str) -> tuple[str, str]:
                lower = plane_name.lower()
                if lower == "xy":
                    return "X", "Y"
                if lower == "xz":
                    return "X", "Z"
                if lower == "yz":
                    return "Y", "Z"
                raise ValueError("plane must be one of 'xy', 'xz', 'yz'")

            def marker_for_support_on_plane(nodal_support, plane_name: str) -> str:
                axis_one, axis_two = in_plane_axes(plane_name)
                cond_one = get_condition_type((nodal_support.displacement_conditions or {}).get(axis_one))
                cond_two = get_condition_type((nodal_support.displacement_conditions or {}).get(axis_two))
                if cond_one == "fixed" and cond_two == "fixed":
                    return "s"
                if cond_one == "fixed" and cond_two != "fixed":
                    return "|"
                if cond_two == "fixed" and cond_one != "fixed":
                    return "_"
                if cond_one == "spring" or cond_two == "spring":
                    return "D"
                return "o"

            plotted_legend = False
            for node in self.get_all_nodes():
                support = getattr(node, "nodal_support", None)
                if not support:
                    continue
                px, py = project_xyz_to_plane(node.X, node.Y, node.Z, plane)
                face_color = color_for_condition_type(
                    "fixed" if marker_for_support_on_plane(support, plane) in ("s", "|", "_") else "mixed"
                )
                axes.scatter(
                    [px],
                    [py],
                    s=support_marker_size,
                    marker=marker_for_support_on_plane(support, plane),
                    c=face_color,
                    edgecolors=support_marker_edgecolor,
                    linewidths=0.5,
                    zorder=6,
                    label="Supports" if not plotted_legend else None,
                )
                plotted_legend = True
                if annotate_supports:
                    axes.annotate(
                        format_support_short(support),
                        (px, py),
                        textcoords="offset points",
                        xytext=support_annotation_offset_xy,
                        fontsize=support_annotation_fontsize,
                        color="black",
                        zorder=7,
                    )

        # Optional: a member force diagram in the 2D plane
        diagram_unit = None
        if plot_local_bending_moment is not None:
            component = str(plot_local_bending_moment)
            per_member: list[tuple[np.ndarray, np.ndarray, np.ndarray]] = []
            for member in self.get_all_members():
                curve = self._member_diagram(chosen_results, member, component, moment_num_points)
                if curve is None:
                    continue
                x_frac, values = curve
                start_point = np.array(
                    project_xyz_to_plane(member.start_node.X, member.start_node.Y, member.start_node.Z, plane)
                )
                end_point = np.array(
                    project_xyz_to_plane(member.end_node.X, member.end_node.Y, member.end_node.Z, plane)
                )
                baseline = (
                    start_point[None, :] * (1.0 - x_frac[:, None]) + end_point[None, :] * x_frac[:, None]
                )
                side = np.array(project_xyz_to_plane(*MemberResult._offset_axis(member, component), plane))
                if np.hypot(*side) < 1e-9:
                    # The axis points out of the plane: draw beside the member instead.
                    along = end_point - start_point
                    side = np.array([-along[1], along[0]])
                side = side / (np.hypot(*side) or 1.0)
                per_member.append((baseline, side, values))

            if per_member:
                peak = max(float(np.max(np.abs(values))) for _, _, values in per_member) or 1.0
                effective_moment_scale = (
                    moment_scale
                    if (moment_scale is not None and moment_scale > 0.0)
                    else (0.08 * structure_span_in_plane / peak)
                )
                factor, diagram_unit = _display_unit(component, peak, force_unit, length_unit)
                collections = require("matplotlib.collections", "plot")
                labelled: set = set()
                for baseline, side, values in per_member:
                    drawn = baseline + effective_moment_scale * values[:, None] * side[None, :]
                    drawn_points.extend([baseline, drawn])
                    if moment_diagram_style.lower() == "filled":
                        positive, negative = _signed_pieces(baseline, drawn, values)
                        for pieces, colour in ((positive, "#dc2626"), (negative, "#2563eb")):
                            if pieces:
                                axes.add_collection(
                                    collections.PolyCollection(
                                        pieces,
                                        facecolors=colour,
                                        edgecolors="none",
                                        alpha=moment_face_alpha,
                                        zorder=3,
                                    )
                                )
                    axes.add_collection(
                        collections.LineCollection(
                            [[baseline[0], drawn[0]], [baseline[-1], drawn[-1]]],
                            colors="#374151",
                            linewidths=0.8,
                            zorder=4,
                        )
                    )
                    axes.plot(drawn[:, 0], drawn[:, 1], linewidth=1.2, color="#111827", zorder=5)
                    for i in _labelled_indices(values, peak):
                        key = (round(float(drawn[i, 0]), 6), round(float(drawn[i, 1]), 6))
                        if key in labelled:
                            continue
                        labelled.add(key)
                        away = side * (1.0 if values[i] >= 0 else -1.0)
                        axes.annotate(
                            _format_value(values[i] * factor),
                            xy=(drawn[i, 0], drawn[i, 1]),
                            xytext=(9 * away[0], 9 * away[1]),
                            textcoords="offset points",
                            ha="center",
                            va="center",
                            fontsize=8,
                            color="#111827",
                            zorder=7,
                            bbox={"boxstyle": "round,pad=0.15", "fc": "white", "ec": "none", "alpha": 0.8},
                        )

        # Final formatting
        if show_nodes:
            drawn_points.append(
                np.array([project_xyz_to_plane(n.X, n.Y, n.Z, plane) for n in self.get_all_nodes()])
            )
        drawn_points = [points for points in drawn_points if len(points)]
        if drawn_points:
            every_point = np.vstack(drawn_points)
            low, high = every_point.min(axis=0), every_point.max(axis=0)
            margin = 0.08 * max(float(np.max(high - low)), 1e-9)
            axes.set_xlim(low[0] - margin, high[0] + margin)
            axes.set_ylim(low[1] - margin, high[1] + margin)
            width, height = high - low + 2 * margin
            figure.set_size_inches(10.0, float(np.clip(10.0 * height / max(width, 1e-9), 3.5, 8.0)))

        if equal_aspect:
            axes.set_aspect("equal", adjustable="box")
        axes.grid(True, color="#e5e7eb", linewidth=0.6)
        axes.set_axisbelow(True)
        for spine in axes.spines.values():
            spine.set_color("#9ca3af")
        axes.tick_params(colors="#4b5563", labelsize=8)

        if (show_original_shape and show_deformations) or show_supports:
            axes.legend(loc="best", fontsize=8, frameon=False)

        if title is not None:
            final_title = title
        elif plot_local_bending_moment is not None:
            final_title = f"{plot_local_bending_moment} [{diagram_unit or force_unit}] · {chosen_title}"
        else:
            final_title = f"Deformed shape ×{deformation_scale:g} · {chosen_title}"
        axes.set_title(final_title, fontsize=11)
        figure.tight_layout()
        plt.show()

    def plot_results_3d(
        self,
        *,
        loadcase: Optional[Union[int, str]] = None,
        loadcombination: Optional[Union[int, str]] = None,
        show_nodes: bool = True,
        show_sections: bool = True,
        displacement: bool = True,
        displacement_scale: float = 100.0,
        num_points: int = 20,
        show_supports: bool = True,
        show_support_labels: bool = True,
        support_size_fraction: float = 0.05,
        plot_bending_moment: Optional[str] = None,
        moment_scale: Optional[float] = None,
        moment_num_points: int = 41,
        color_members_by_peak_moment: bool = False,
        show_moment_colorbar: bool = True,
        diagram_line_width_pixels: int = 6,
        diagram_on_deformed_centerline: bool = False,
        moment_style: str = "tube",
        show_reactions: bool = True,
        reaction_scale_fraction: float = 0.03,
        show_reaction_labels: bool = True,
        show_node_values: bool = False,
        length_unit: Optional[str] = None,
        force_unit: Optional[str] = None,
        interactive_diagrams: bool = False,
        diagram_plane: str = "auto",
    ):
        """
        Visualize a load case or combination in 3D using PyVista.

        When ``interactive_diagrams=True`` the viewer shows checkboxes for
        every available result layer (Displacement, N, Vy, Vz, Mx, My, Mz)
        so you can toggle them on/off interactively.

        When ``interactive_diagrams=False`` (default) the original two-branch
        behaviour is preserved:
        * ``plot_bending_moment=None``  → deformed shape
        * ``plot_bending_moment="M_y"`` → single moment diagram

        Args:
            diagram_plane: Controls which plane diagrams are drawn in.
                ``"auto"`` (default) draws them in a planar structure's own
                plane; ``"XY"``, ``"XZ"``, ``"YZ"`` force a plane; ``"local"``
                uses the member's local axes. A moment is drawn on its tension
                side in every mode. A planar structure is shown face on.
            interactive_diagrams: If True, show all diagram layers with toggle
                checkboxes.  ``plot_bending_moment`` is ignored in this mode.
            show_node_values: If True, display displacement values at nodes.
        """
        chosen, _, _ = self._pick_result_set(loadcase, loadcombination)

        # Plotter + global scales
        pv = require("pyvista", "plot")

        plotter = pv.Plotter()
        plotter.add_axes()

        min_coordinates, max_coordinates = self.get_structure_bounds()
        if min_coordinates and max_coordinates:
            structure_size = np.linalg.norm(np.array(max_coordinates) - np.array(min_coordinates))
        else:
            structure_size = 1.0
        support_arrow_scale = max(1e-6, structure_size * support_size_fraction)

        # Diagram plane detection
        _plane_normal: Optional[np.ndarray] = None
        _plane_map = {
            "xy": np.array([0.0, 0.0, 1.0]),
            "xz": np.array([0.0, 1.0, 0.0]),
            "yz": np.array([1.0, 0.0, 0.0]),
        }
        dp_lower = diagram_plane.lower().strip()
        if dp_lower in _plane_map:
            _plane_normal = _plane_map[dp_lower]
        elif dp_lower == "auto":
            _plane_normal = self._diagram_plane_normal()
        # dp_lower == "local" or auto didn't detect a plane → _plane_normal stays None

        # Unit labels
        _us = self.settings.unit_settings if self.settings else None
        if length_unit is None:
            length_unit = getattr(_us, "length_unit", "m") if _us else "m"
        if force_unit is None:
            force_unit = getattr(_us, "force_unit", "N") if _us else "N"
        moment_unit = f"{force_unit}·{length_unit}"

        # Helpers
        def _offset_axis(member: Member, component_name: str) -> np.ndarray:
            """The direction a positive value is drawn in: ``MemberResult._offset_axis`` (a moment on
            its tension side), turned into the diagram plane when one is active."""
            side = np.asarray(MemberResult._offset_axis(member, component_name), dtype=float)
            if _plane_normal is not None:
                in_plane = side - float(np.dot(side, _plane_normal)) * _plane_normal
                if np.linalg.norm(in_plane) > 1e-9:
                    return in_plane / np.linalg.norm(in_plane)
                # Bending out of the plane: draw beside the member, in the plane.
                along = np.array(
                    [
                        member.end_node.X - member.start_node.X,
                        member.end_node.Y - member.start_node.Y,
                        member.end_node.Z - member.start_node.Z,
                    ],
                    dtype=float,
                )
                beside = np.cross(along, _plane_normal)
                if np.linalg.norm(beside) > 1e-12:
                    return beside / np.linalg.norm(beside)
            return side / (np.linalg.norm(side) or 1.0)

        def _set_view() -> None:
            normal = _plane_normal if _plane_normal is not None else self._view_normal()
            if normal is None:
                plotter.view_isometric()
                plotter.set_viewup((0.0, 1.0, 0.0))
                return
            {0: plotter.view_yz, 1: plotter.view_xz, 2: plotter.view_xy}[int(np.argmax(np.abs(normal)))]()
            plotter.enable_parallel_projection()
            plotter.zoom_camera(1.3)

        def _diagram_path(member: Member, comp: str) -> Optional[Tuple[np.ndarray, np.ndarray]]:
            """Points along the member (or its deformed centerline) and the diagram value at each."""
            curve = self._member_diagram(chosen, member, comp, moment_num_points)
            if curve is None:
                return None
            x_frac, values = curve
            if diagram_on_deformed_centerline:
                d0, r0 = node_displacements.get(member.start_node.id, (np.zeros(3), np.zeros(3)))
                d1, r1 = node_displacements.get(member.end_node.id, (np.zeros(3), np.zeros(3)))
                _, deformed = centerline_path_points(
                    member, d0, r0, d1, r1, moment_num_points, displacement_scale
                )
                spline = np.asarray(pv.Spline(deformed, moment_num_points).points, dtype=float)
                spline[0] = deformed[0]
                spline[-1] = deformed[-1]
                along = np.linspace(0.0, 1.0, len(spline))
                path = np.column_stack([np.interp(x_frac, along, spline[:, k]) for k in range(3)])
            else:
                p0 = np.array([member.start_node.X, member.start_node.Y, member.start_node.Z], dtype=float)
                p1 = np.array([member.end_node.X, member.end_node.Y, member.end_node.Z], dtype=float)
                path = p0[None, :] * (1.0 - x_frac[:, None]) + p1[None, :] * x_frac[:, None]
            return path, values

        def _plot_reactions():
            if not show_reactions:
                return

            reaction_nodes = getattr(chosen, "reaction_nodes", {}) or {}
            if not reaction_nodes:
                return

            diag_length = float(structure_size) if structure_size > 0.0 else 1.0
            base_arrow_length = max(1e-6, diag_length * float(reaction_scale_fraction))
            min_len = 0.1 * base_arrow_length
            max_len = 1.5 * base_arrow_length

            max_force_magnitude = 0.0
            for node_id_string, reaction in reaction_nodes.items():
                forces = reaction.nodal_forces
                fv = np.array([forces.fx, forces.fy, forces.fz], dtype=float)
                mag = float(np.linalg.norm(fv))
                if mag > max_force_magnitude:
                    max_force_magnitude = mag

            if max_force_magnitude <= 0.0:
                return

            added_legend = False
            for node_id_string, reaction in reaction_nodes.items():
                forces = reaction.nodal_forces
                fv = np.array([forces.fx, forces.fy, forces.fz], dtype=float)
                mag = float(np.linalg.norm(fv))
                if mag <= 1e-6 * max_force_magnitude:
                    continue

                try:
                    node_obj = self.get_node_by_pk(int(node_id_string))
                except Exception:
                    node_obj = None

                if node_obj is not None:
                    pos = np.array([node_obj.X, node_obj.Y, node_obj.Z], dtype=float)
                else:
                    loc = reaction.location
                    pos = np.array([loc.X, loc.Y, loc.Z], dtype=float)

                direction = fv / mag
                arrow_length = np.clip(base_arrow_length * (mag / max_force_magnitude), min_len, max_len)
                arrow_vec = direction * arrow_length

                plotter.add_arrows(
                    pos,
                    arrow_vec,
                    color="magenta",
                    label="Reaction forces" if not added_legend else None,
                )
                if show_reaction_labels:
                    factor, unit = _display_unit("F", max_force_magnitude, force_unit, length_unit)
                    parts = [
                        f"{name} {_format_value(value * factor)}"
                        for name, value in (("Rx", forces.fx), ("Ry", forces.fy), ("Rz", forces.fz))
                        if abs(value) > 1e-6 * max_force_magnitude
                    ]
                    plotter.add_point_labels(
                        pos + arrow_vec * 0.6,
                        [f"{'  '.join(parts)} {unit}"],
                        font_size=11,
                        bold=False,
                        text_color="#86198f",
                        shape_color="white",
                        shape_opacity=0.7,
                        show_points=False,
                        always_visible=True,
                    )
                added_legend = True

        # Compute displacements (always – needed for deformed centerlines)
        node_displacements: dict[int, Tuple[np.ndarray, np.ndarray]] = {}
        displacement_nodes = getattr(chosen, "displacement_nodes", {})
        for node_id_string, disp in displacement_nodes.items():
            node_id = int(node_id_string)
            node = self.get_node_by_pk(node_id)
            if node is None:
                continue
            if disp:
                d_global = np.array([disp.dx, disp.dy, disp.dz], dtype=float)
                r_global = np.array([disp.rx, disp.ry, disp.rz], dtype=float)
            else:
                d_global = np.zeros(3, dtype=float)
                r_global = np.zeros(3, dtype=float)
            node_displacements[node_id] = (d_global, r_global)

        # NON-INTERACTIVE MODE  (original behaviour, backward compatible)
        if not interactive_diagrams:
            if plot_bending_moment is None:
                # ── BRANCH A: Displacement only ──
                centerline_samples = num_points
                extrusion_samples = max(num_points * 2, 2 * num_points + 1)

                labeled_lines = False
                labeled_def_section = False
                labeled_org_section = False

                for member in self.get_all_members():
                    d0_gl, r0_gl = node_displacements.get(member.start_node.id, (np.zeros(3), np.zeros(3)))
                    d1_gl, r1_gl = node_displacements.get(member.end_node.id, (np.zeros(3), np.zeros(3)))

                    original_curve, deformed_curve = centerline_path_points(
                        member,
                        d0_gl,
                        r0_gl,
                        d1_gl,
                        r1_gl,
                        centerline_samples,
                        displacement_scale,
                    )
                    deformed_path_points = np.ascontiguousarray(
                        pv.Spline(deformed_curve, extrusion_samples).points,
                        dtype=float,
                    )
                    deformed_path_points[0] = deformed_curve[0]
                    deformed_path_points[-1] = deformed_curve[-1]

                    plotter.add_mesh(
                        pv.lines_from_points(original_curve),
                        color="blue",
                        line_width=2,
                        label=None if labeled_lines else "Original Shape",
                    )
                    plotter.add_mesh(
                        pv.lines_from_points(deformed_path_points),
                        color="red",
                        line_width=2,
                        label=None if labeled_lines else "Deformed Shape",
                    )
                    labeled_lines = True

                    if show_sections:
                        section = getattr(member, "section", None)
                        if section is not None and getattr(section, "shape_path", None) is not None:
                            if displacement:
                                deformed_mesh = extrude_along_path(section.shape_path, deformed_path_points)
                                plotter.add_mesh(
                                    deformed_mesh,
                                    color="red",
                                    label=None if labeled_def_section else "Deformed Section",
                                )
                                labeled_def_section = True

                            s_node = member.start_node
                            e_node = member.end_node
                            coords_2d, edges = section.shape_path.get_shape_geometry()
                            coords_local = np.array([[0.0, y, z] for y, z in coords_2d], dtype=np.float32)
                            rotation_matrix = np.column_stack(member.local_coordinate_system())
                            origin = np.array([s_node.X, s_node.Y, s_node.Z], dtype=float)
                            coords_global = (coords_local @ rotation_matrix.T + origin).astype(np.float32)

                            polydata = pv.PolyData(coords_global)
                            line_array = []
                            for a_index, b_index in edges:
                                line_array.extend((2, a_index, b_index))
                            polydata.lines = np.array(line_array, dtype=np.int32)

                            direction = np.array([e_node.X, e_node.Y, e_node.Z], dtype=float) - origin
                            original_mesh = polydata.extrude(direction, capping=True)
                            plotter.add_mesh(
                                original_mesh,
                                color="steelblue",
                                label=None if labeled_org_section else "Original Section",
                            )
                            labeled_org_section = True

                if show_nodes:
                    originals = []
                    deformed_pts = []
                    for node in self.get_all_nodes():
                        o = np.array([node.X, node.Y, node.Z], dtype=float)
                        dgl, _ = node_displacements.get(node.id, (np.zeros(3), np.zeros(3)))
                        originals.append(o)
                        deformed_pts.append(o + dgl * displacement_scale)
                    originals = np.array(originals, dtype=float)
                    deformed_pts = np.array(deformed_pts, dtype=float)
                    plotter.add_mesh(
                        pv.PolyData(originals).glyph(scale=False, geom=pv.Sphere(radius=0.05)),
                        color="blue",
                        label="Original Nodes",
                    )
                    plotter.add_mesh(
                        pv.PolyData(deformed_pts).glyph(scale=False, geom=pv.Sphere(radius=0.05)),
                        color="red",
                        label="Deformed Nodes",
                    )

                    if show_node_values:
                        displacement_nodes_map = getattr(chosen, "displacement_nodes", {}) or {}
                        for node in self.get_all_nodes():
                            disp = displacement_nodes_map.get(str(node.id))
                            if disp is None:
                                continue
                            dgl, _ = node_displacements.get(node.id, (np.zeros(3), np.zeros(3)))
                            label_pos = (
                                np.array([node.X, node.Y, node.Z], dtype=float) + dgl * displacement_scale
                            )
                            label_text = (
                                f"N{node.id}\n"
                                f"dx={disp.dx:.2f} {length_unit}\n"
                                f"dy={disp.dy:.2f} {length_unit}\n"
                                f"dz={disp.dz:.2f} {length_unit}"
                            )
                            plotter.add_point_labels(
                                label_pos,
                                [label_text],
                                font_size=10,
                                text_color="darkred",
                                always_visible=True,
                            )

                if show_supports:
                    legend_added_for_type: set[str] = set()
                    axis_unit_vectors = {
                        "X": np.array([1.0, 0.0, 0.0]),
                        "Y": np.array([0.0, 1.0, 0.0]),
                        "Z": np.array([0.0, 0.0, 1.0]),
                    }
                    for node in self.get_all_nodes():
                        nodal_support = getattr(node, "nodal_support", None)
                        if not nodal_support:
                            continue
                        node_position = np.array([node.X, node.Y, node.Z], dtype=float)
                        for axis_name, axis_vector in axis_unit_vectors.items():
                            condition_type = get_condition_type(
                                nodal_support.displacement_conditions.get(axis_name)
                            )
                            color_value = color_for_condition_type(condition_type)
                            label = None
                            if condition_type not in legend_added_for_type:
                                label = f"Support: {condition_type}"
                                legend_added_for_type.add(condition_type)
                            plotter.add_arrows(
                                node_position,
                                axis_vector * support_arrow_scale,
                                color=color_value,
                                label=label,
                            )
                        if show_support_labels:
                            label_text = format_support_label(nodal_support)
                            label_position = node_position + np.array([1, 1, 1], dtype=float) * (
                                support_arrow_scale * 0.6
                            )
                            plotter.add_point_labels(
                                label_position,
                                [label_text],
                                font_size=12,
                                text_color="black",
                                always_visible=True,
                            )

                _plot_reactions()
                plotter.add_legend(bcolor="white", size=(0.16, 0.2), face=None)
                plotter.enable_anti_aliasing("fxaa")
                plotter.show_grid(
                    color="gray",
                    font_size=10,
                    xtitle=f"X [{length_unit}]",
                    ytitle=f"Y [{length_unit}]",
                    ztitle=f"Z [{length_unit}]",
                )
                _set_view()
                plotter.show(
                    title=f'3D Results: "{chosen.name}"  (displacement scale: {displacement_scale}×)'
                )
                return

            # ── BRANCH B: Single moment diagram (backward compatible) ──
            diagram_polys: list[pv.PolyData] = []
            diagram_vals: list[np.ndarray] = []
            offset_axes_list: list[np.ndarray] = []
            peak_abs_by_member: dict[int, float] = {}

            for member in self.get_all_members():
                diagram = _diagram_path(member, plot_bending_moment)
                if diagram is None:
                    continue
                path_points, m_resampled = diagram

                axis = _offset_axis(member, plot_bending_moment)

                poly = pv.PolyData(path_points.copy())
                poly.lines = np.hstack(
                    [
                        np.array([len(path_points)], dtype=np.int32),
                        np.arange(len(path_points), dtype=np.int32),
                    ]
                )
                diagram_polys.append(poly)
                diagram_vals.append(m_resampled)
                offset_axes_list.append(axis)
                peak_abs_by_member[member.id] = float(np.max(np.abs(m_resampled)))

            if not diagram_polys:
                pts = []
                lines = []
                idx = 0
                for m in self.get_all_members():
                    s = m.start_node
                    e = m.end_node
                    pts.extend([(s.X, s.Y, s.Z), (e.X, e.Y, e.Z)])
                    lines.extend([2, idx, idx + 1])
                    idx += 2
                if pts:
                    pts = np.array(pts, dtype=np.float32)
                    poly = pv.PolyData(pts)
                    poly.lines = np.array(lines, dtype=np.int32)
                    plotter.add_mesh(poly, color="gray", line_width=2.0, label="Members")
            else:
                global_abs_max = float(np.max([np.max(np.abs(v)) for v in diagram_vals])) or 1.0
                effective_moment_scale = (
                    moment_scale
                    if (moment_scale is not None and moment_scale > 0.0)
                    else (0.06 * structure_size / global_abs_max)
                )
                factor, shown_unit = _display_unit(
                    plot_bending_moment, global_abs_max, force_unit, length_unit
                )
                colour_range = [-factor * global_abs_max, factor * global_abs_max]
                coloured_actor = None
                if moment_style.lower() == "tube":
                    for polydata, values, off_axis in zip(diagram_polys, diagram_vals, offset_axes_list):
                        centerline_pts = polydata.points.copy()
                        diagram_pts = (
                            centerline_pts + (effective_moment_scale * values[:, None]) * off_axis[None, :]
                        )
                        n = len(centerline_pts)
                        ribbon_pts = np.vstack([centerline_pts, diagram_pts])
                        faces = []
                        for i in range(n - 1):
                            faces.extend([3, i, i + 1, n + i])
                            faces.extend([3, i + 1, n + i + 1, n + i])
                        ribbon = pv.PolyData(ribbon_pts, np.array(faces, dtype=np.int32))
                        ribbon.point_data["moment"] = np.concatenate([values, values]).astype(float)
                        ribbon.point_data["shown"] = factor * ribbon.point_data["moment"]
                        coloured_actor = plotter.add_mesh(
                            ribbon,
                            scalars="shown",
                            cmap="coolwarm",
                            clim=colour_range,
                            opacity=0.6,
                            show_edges=False,
                            show_scalar_bar=False,
                        )
                        # Outline
                        outline_pts = np.vstack([centerline_pts[0:1], diagram_pts, centerline_pts[-1:]])
                        n_out = len(outline_pts)
                        outline_line = np.hstack(
                            [
                                np.array([n_out], dtype=np.int32),
                                np.arange(n_out, dtype=np.int32),
                            ]
                        )
                        outline_poly = pv.PolyData(outline_pts)
                        outline_poly.lines = outline_line
                        outline_poly.point_data["moment"] = np.concatenate(
                            [values[0:1], values, values[-1:]]
                        ).astype(float)
                        plotter.add_mesh(
                            outline_poly, color="#111827", line_width=3, render_lines_as_tubes=True
                        )
                elif moment_style.lower() == "line":
                    for polydata, values in zip(diagram_polys, diagram_vals):
                        polydata["moment"] = values.astype(float)
                        polydata["shown"] = factor * polydata["moment"]
                        coloured_actor = plotter.add_mesh(
                            polydata,
                            scalars="shown",
                            cmap="coolwarm",
                            clim=colour_range,
                            line_width=diagram_line_width_pixels,
                            show_scalar_bar=False,
                        )
                else:
                    raise ValueError("moment_style must be 'tube' or 'line'")
                mapper = getattr(coloured_actor, "mapper", None)
                if show_moment_colorbar and mapper is not None:
                    plotter.add_scalar_bar(
                        title=f"{plot_bending_moment} [{shown_unit}]",
                        mapper=mapper,
                        fmt="%.1f",
                        n_labels=5,
                        color="#111827",
                    )
                label_points, label_texts = [], []
                for polydata, values, off_axis in zip(diagram_polys, diagram_vals, offset_axes_list):
                    drawn = (
                        np.asarray(polydata.points) + (effective_moment_scale * values[:, None]) * off_axis
                    )
                    for i in _labelled_indices(values, global_abs_max):
                        label_points.append(drawn[i])
                        label_texts.append(_format_value(values[i] * factor))
                if label_points:
                    plotter.add_point_labels(
                        np.array(label_points, dtype=float),
                        label_texts,
                        font_size=13,
                        bold=False,
                        text_color="#111827",
                        shape_color="white",
                        shape_opacity=0.7,
                        show_points=False,
                        always_visible=True,
                    )

                # Member centerlines
                all_points = []
                all_lines = []
                member_scalar_values = []
                point_offset = 0
                for member in self.get_all_members():
                    s = member.start_node
                    e = member.end_node
                    all_points.append((s.X, s.Y, s.Z))
                    all_points.append((e.X, e.Y, e.Z))
                    all_lines.extend([2, point_offset, point_offset + 1])
                    point_offset += 2
                    if color_members_by_peak_moment:
                        member_scalar_values.extend([peak_abs_by_member.get(member.id, 0.0)] * 2)
                if all_points:
                    all_points = np.array(all_points, dtype=np.float32)
                    lines_poly = pv.PolyData(all_points)
                    lines_poly.lines = np.array(all_lines, dtype=np.int32)
                    if color_members_by_peak_moment and member_scalar_values:
                        lines_poly["peak_abs_moment"] = np.array(member_scalar_values, dtype=float)
                        plotter.add_mesh(lines_poly, scalars="peak_abs_moment", line_width=3.0)
                        if show_moment_colorbar:
                            plotter.add_scalar_bar(
                                title=f"Peak |{plot_bending_moment}| [{moment_unit}] per member"
                            )
                    else:
                        plotter.add_mesh(lines_poly, color="#374151", line_width=2.5, label="Members")

            if show_nodes:
                node_positions = np.array([(n.X, n.Y, n.Z) for n in self.get_all_nodes()], dtype=np.float32)
                cloud = pv.PolyData(node_positions)
                glyph = cloud.glyph(
                    geom=pv.Sphere(radius=max(1e-6, structure_size * 0.01)), scale=False, orient=False
                )
                plotter.add_mesh(glyph, color="black", label="Nodes")

            if show_supports:
                legend_added_for_type: set[str] = set()
                axis_unit_vectors = {
                    "X": np.array([1.0, 0.0, 0.0]),
                    "Y": np.array([0.0, 1.0, 0.0]),
                    "Z": np.array([0.0, 0.0, 1.0]),
                }
                for node in self.get_all_nodes():
                    nodal_support = getattr(node, "nodal_support", None)
                    if not nodal_support:
                        continue
                    node_position = np.array([node.X, node.Y, node.Z], dtype=float)
                    for axis_name, axis_vector in axis_unit_vectors.items():
                        condition_type = get_condition_type(
                            nodal_support.displacement_conditions.get(axis_name)
                        )
                        color_value = color_for_condition_type(condition_type)
                        label = None
                        if condition_type not in legend_added_for_type:
                            label = f"Support: {condition_type}"
                            legend_added_for_type.add(condition_type)
                        plotter.add_arrows(
                            node_position,
                            axis_vector * support_arrow_scale,
                            color=color_value,
                            label=label,
                        )
                    if show_support_labels:
                        text = format_support_label(nodal_support)
                        label_pos = node_position + np.array([1, 1, 1], dtype=float) * (
                            support_arrow_scale * 0.6
                        )
                        plotter.add_point_labels(
                            label_pos,
                            [text],
                            font_size=12,
                            text_color="black",
                            always_visible=True,
                        )

            _plot_reactions()
            plotter.add_legend(bcolor="white", size=(0.14, 0.1), face=None)
            plotter.enable_anti_aliasing("ssaa")
            plotter.show_grid(
                color="gray",
                font_size=10,
                xtitle=f"X [{length_unit}]",
                ytitle=f"Y [{length_unit}]",
                ztitle=f"Z [{length_unit}]",
            )
            plotter.add_text(f'{plot_bending_moment} · "{chosen.name}"', font_size=11, color="#111827")
            _set_view()
            plotter.show(title=f'Bending Moment Diagram: {plot_bending_moment} – "{chosen.name}"')
            return

        # INTERACTIVE MODE  (interactive_diagrams=True)

        # Build member centerlines (always visible as base)
        all_pts = []
        all_lines = []
        pt_off = 0
        for member in self.get_all_members():
            s = member.start_node
            e = member.end_node
            all_pts.append((s.X, s.Y, s.Z))
            all_pts.append((e.X, e.Y, e.Z))
            all_lines.extend([2, pt_off, pt_off + 1])
            pt_off += 2
        if all_pts:
            all_pts_arr = np.array(all_pts, dtype=np.float32)
            base_poly = pv.PolyData(all_pts_arr)
            base_poly.lines = np.array(all_lines, dtype=np.int32)
            plotter.add_mesh(base_poly, color="steelblue", line_width=2.0, label="Members")

        if show_nodes:
            node_positions = np.array([(n.X, n.Y, n.Z) for n in self.get_all_nodes()], dtype=np.float32)
            cloud = pv.PolyData(node_positions)
            glyph = cloud.glyph(
                geom=pv.Sphere(radius=max(1e-6, structure_size * 0.01)),
                scale=False,
                orient=False,
            )
            _node_actor = plotter.add_mesh(glyph, color="black", label="Nodes")
        else:
            _node_actor = None

        if show_supports:
            legend_added_for_type: set[str] = set()
            axis_unit_vectors = {
                "X": np.array([1.0, 0.0, 0.0]),
                "Y": np.array([0.0, 1.0, 0.0]),
                "Z": np.array([0.0, 0.0, 1.0]),
            }
            for node in self.get_all_nodes():
                nodal_support = getattr(node, "nodal_support", None)
                if not nodal_support:
                    continue
                node_position = np.array([node.X, node.Y, node.Z], dtype=float)
                for axis_name, axis_vector in axis_unit_vectors.items():
                    condition_type = get_condition_type(nodal_support.displacement_conditions.get(axis_name))
                    color_value = color_for_condition_type(condition_type)
                    label = None
                    if condition_type not in legend_added_for_type:
                        label = f"Support: {condition_type}"
                        legend_added_for_type.add(condition_type)
                    plotter.add_arrows(
                        node_position,
                        axis_vector * support_arrow_scale,
                        color=color_value,
                        label=label,
                    )
                if show_support_labels:
                    text = format_support_label(nodal_support)
                    label_pos = node_position + np.array([1, 1, 1], dtype=float) * (support_arrow_scale * 0.6)
                    plotter.add_point_labels(
                        label_pos,
                        [text],
                        font_size=12,
                        text_color="black",
                        always_visible=True,
                    )

        _plot_reactions()

        # Helper: build displacement actors
        def _build_displacement_actors():
            actors = []
            centerline_samples = num_points
            extrusion_samples = max(num_points * 2, 2 * num_points + 1)

            for member in self.get_all_members():
                d0_gl, r0_gl = node_displacements.get(member.start_node.id, (np.zeros(3), np.zeros(3)))
                d1_gl, r1_gl = node_displacements.get(member.end_node.id, (np.zeros(3), np.zeros(3)))
                _, deformed_curve = centerline_path_points(
                    member,
                    d0_gl,
                    r0_gl,
                    d1_gl,
                    r1_gl,
                    centerline_samples,
                    displacement_scale,
                )
                deformed_path = np.ascontiguousarray(
                    pv.Spline(deformed_curve, extrusion_samples).points,
                    dtype=float,
                )
                deformed_path[0] = deformed_curve[0]
                deformed_path[-1] = deformed_curve[-1]
                a = plotter.add_mesh(pv.lines_from_points(deformed_path), color="red", line_width=2)
                actors.append(a)

                if show_sections:
                    section = getattr(member, "section", None)
                    if section is not None and getattr(section, "shape_path", None) is not None:
                        deformed_mesh = extrude_along_path(section.shape_path, deformed_path)
                        a = plotter.add_mesh(deformed_mesh, color="red", opacity=0.4)
                        actors.append(a)

            # Deformed node spheres
            for node in self.get_all_nodes():
                dgl, _ = node_displacements.get(node.id, (np.zeros(3), np.zeros(3)))
                dp = np.array([node.X, node.Y, node.Z], dtype=float) + dgl * displacement_scale
                sphere = pv.Sphere(
                    radius=max(1e-6, structure_size * 0.008),
                    center=dp,
                )
                a = plotter.add_mesh(sphere, color="red")
                actors.append(a)

            return actors

        # Helper: build node displacement value label actors
        def _build_node_value_actors():
            """Build displacement-value text label actors for each node."""
            value_actors = []
            displacement_nodes_map = getattr(chosen, "displacement_nodes", {}) or {}
            for node in self.get_all_nodes():
                disp = displacement_nodes_map.get(str(node.id))
                if disp is None:
                    continue
                dgl, _ = node_displacements.get(node.id, (np.zeros(3), np.zeros(3)))
                lp = np.array([node.X, node.Y, node.Z], dtype=float) + dgl * displacement_scale
                txt = (
                    f"N{node.id}\n"
                    f"dx={disp.dx:.2f} {length_unit}\n"
                    f"dy={disp.dy:.2f} {length_unit}\n"
                    f"dz={disp.dz:.2f} {length_unit}"
                )
                a = plotter.add_point_labels(
                    lp,
                    [txt],
                    font_size=10,
                    text_color="darkred",
                    always_visible=True,
                )
                value_actors.append(a)
            return value_actors

        # Helper: build diagram actors for one component
        def _build_diagram_actors(comp: str, color: str):
            """Build filled-ribbon diagram actors for a single internal-force component."""
            actors = []
            polys = []
            vals_list = []
            off_axes = []

            for member in self.get_all_members():
                diagram = _diagram_path(member, comp)
                if diagram is None:
                    continue
                pp, m_resampled = diagram

                axis = _offset_axis(member, comp)
                poly = pv.PolyData(pp.copy())
                poly.lines = np.hstack(
                    [
                        np.array([len(pp)], dtype=np.int32),
                        np.arange(len(pp), dtype=np.int32),
                    ]
                )
                polys.append(poly)
                vals_list.append(m_resampled)
                off_axes.append(axis)

            if not polys:
                return actors

            global_max = float(np.max([np.max(np.abs(v)) for v in vals_list])) or 1.0
            eff_scale = (
                moment_scale
                if (moment_scale is not None and moment_scale > 0.0)
                else (0.06 * structure_size / global_max)
            )

            for poly, values, off_ax in zip(polys, vals_list, off_axes):
                centerline_pts = poly.points.copy()
                diagram_pts = centerline_pts + (eff_scale * values[:, None]) * off_ax[None, :]

                # Build a filled ribbon surface between centerline and diagram
                n = len(centerline_pts)
                ribbon_pts = np.vstack([centerline_pts, diagram_pts])  # 2n points
                faces = []
                for i in range(n - 1):
                    # Two triangles per quad: (cl_i, cl_i+1, diag_i) and (cl_i+1, diag_i+1, diag_i)
                    faces.extend([3, i, i + 1, n + i])
                    faces.extend([3, i + 1, n + i + 1, n + i])
                ribbon = pv.PolyData(ribbon_pts, np.array(faces, dtype=np.int32))
                a_fill = plotter.add_mesh(ribbon, color=color, opacity=0.35, show_edges=False)
                actors.append(a_fill)

                # Outline: diagram curve + closing lines at start/end
                outline_pts = np.vstack(
                    [
                        centerline_pts[0:1],  # start on centerline
                        diagram_pts,  # diagram curve
                        centerline_pts[-1:],  # end on centerline
                    ]
                )
                n_out = len(outline_pts)
                outline_line = np.hstack(
                    [
                        np.array([n_out], dtype=np.int32),
                        np.arange(n_out, dtype=np.int32),
                    ]
                )
                outline_poly = pv.PolyData(outline_pts)
                outline_poly.lines = outline_line
                a_line = plotter.add_mesh(outline_poly, color=color, line_width=2.5, opacity=0.9)
                actors.append(a_line)

            return actors

        # Build all toggle-able layers
        # Each entry: (label, color, actors, initially_visible)
        _layers: list[tuple[str, str, list, bool]] = []

        # Displacement layer
        disp_actors = _build_displacement_actors()
        _layers.append(("Displacement", "#FF0000", disp_actors, True))

        # Internal-force diagram layers
        _diagram_defs = [
            ("N (Axial)", "N", "#E65100"),
            ("Vy (Shear)", "fy", "#1B5E20"),
            ("Vz (Shear)", "fz", "#0D47A1"),
            ("Mx (Torsion)", "mx", "#FF6F00"),
            ("My (Moment)", "my", "#4A148C"),
            ("Mz (Moment)", "mz", "#006064"),
        ]

        for label, comp, color in _diagram_defs:
            acts = _build_diagram_actors(comp, color)
            if acts:
                # Start with diagrams hidden; displacement visible
                for a in acts:
                    if hasattr(a, "SetVisibility"):
                        a.SetVisibility(False)
                _layers.append((label, color, acts, False))

        # Node value label actors (built always; visibility set below)
        _node_value_actors = _build_node_value_actors()
        for a in _node_value_actors:
            if hasattr(a, "SetVisibility"):
                a.SetVisibility(show_node_values)

        # Top-left: diagram-layer checkbox widgets
        _win_w, _win_h = plotter.window_size

        def _make_layer_toggle(actor_list):
            def toggle(flag):
                for a in actor_list:
                    if hasattr(a, "SetVisibility"):
                        a.SetVisibility(flag)
                plotter.render()

            return toggle

        for cb_idx, (label, color, actors, visible) in enumerate(_layers):
            _y = _win_h - 40 - cb_idx * 40
            plotter.add_checkbox_button_widget(
                _make_layer_toggle(actors),
                value=visible,
                position=(10, _y),
                size=30,
                color_on=color,
                color_off="grey",
            )
            plotter.add_text(
                label,
                position=(50, _y + 4),
                font_size=9,
                color=color,
            )

        # ── Top-right: node values / node visibility / member results toggles ──
        # "Member Results" toggles only the first layer (Displacement); the
        # individual diagram-layer checkboxes on the left control the rest.
        _first_layer_actors = _layers[0][2] if _layers else []

        _right_toggles = [
            ("Node Values", "darkred", _node_value_actors, show_node_values),
            ("Nodes", "black", [_node_actor] if _node_actor else [], show_nodes),
            ("Member Results", "#FF0000", _first_layer_actors, True),
        ]

        def _make_right_toggle(actor_list):
            def toggle(flag):
                for a in actor_list:
                    if hasattr(a, "SetVisibility"):
                        a.SetVisibility(flag)
                plotter.render()

            return toggle

        for btn_idx, (label, color, actors, initial) in enumerate(_right_toggles):
            _y = _win_h - 40 - btn_idx * 40
            _x_cb = _win_w - 200
            plotter.add_checkbox_button_widget(
                _make_right_toggle(actors),
                value=initial,
                position=(_x_cb, _y),
                size=30,
                color_on=color,
                color_off="grey",
            )
            plotter.add_text(
                label,
                position=(_x_cb + 40, _y + 4),
                font_size=9,
                color=color,
            )

        plotter.add_legend(loc="lower right", bcolor="white", size=(0.16, 0.14), face=None)
        plotter.enable_anti_aliasing("fxaa")
        plotter.show_grid(
            color="gray",
            font_size=10,
            xtitle=f"X [{length_unit}]",
            ytitle=f"Y [{length_unit}]",
            ztitle=f"Z [{length_unit}]",
        )
        _set_view()
        plotter.show(
            title=(f'Interactive 3D Results: "{chosen.name}"  (displacement scale: {displacement_scale}×)')
        )

    def plot_model(
        self,
        plane: str = "yz",
        show_supports: bool = True,
        annotate_supports: bool = True,
        support_marker_size: int = 60,
        support_marker_facecolor: str = "black",
        support_marker_edgecolor: str = "white",
        support_annotation_fontsize: int = 8,
        support_annotation_offset_xy: tuple[int, int] = (6, 6),
        show_nodes_points: bool = True,
        node_point_size: int = 10,
        member_line_width: float = 1.5,
        member_color: str = "tab:blue",
        node_color: str = "tab:red",
        equal_aspect: bool = False,
    ):
        """
        Plot the model in 2D using GLOBAL coordinates (no normalization or shifts).
        Members, nodes, and supports are all projected from their raw XYZ positions
        into the chosen plane.
        """

        from collections import defaultdict

        # bring in your helpers
        from fers_core.supports.support_utils import (
            get_condition_type,
            color_for_condition_type,
            format_support_short,
        )

        def project_xyz_to_plane(
            X_value: float, Y_value: float, Z_value: float, plane_name: str
        ) -> tuple[float, float]:
            plane_lower = plane_name.lower()
            if plane_lower == "xy":
                return X_value, Y_value
            if plane_lower == "xz":
                return X_value, Z_value
            if plane_lower == "yz":
                return Y_value, Z_value
            raise ValueError("plane must be one of 'xy', 'xz', 'yz'")

        def axis_labels_for_plane(plane_name: str) -> tuple[str, str]:
            plane_lower = plane_name.lower()
            if plane_lower == "xy":
                return "X", "Y"
            if plane_lower == "xz":
                return "X", "Z"
            if plane_lower == "yz":
                return "Y", "Z"
            raise ValueError("plane must be one of 'xy', 'xz', 'yz'")

        def in_plane_axes(plane_name: str) -> tuple[str, str]:
            return axis_labels_for_plane(plane_name)

        def marker_for_support_on_plane(support, plane_name: str) -> str:
            """
            Plane-aware marker describing in-plane translational restraint.
            Mapping:
            - both in-plane fixed            -> 's'
            - only first plotted axis fixed  -> '|'
            - only second plotted axis fixed -> '_'
            - any spring in-plane            -> 'D'
            - otherwise                      -> 'o'
            """
            axis_one, axis_two = in_plane_axes(plane_name)
            condition_one = get_condition_type((support.displacement_conditions or {}).get(axis_one))
            condition_two = get_condition_type((support.displacement_conditions or {}).get(axis_two))

            is_fixed_one = condition_one == "fixed"
            is_fixed_two = condition_two == "fixed"
            is_spring_one = condition_one == "spring"
            is_spring_two = condition_two == "spring"

            if is_fixed_one and is_fixed_two:
                return "s"
            if is_fixed_one and not is_fixed_two:
                return "|"
            if is_fixed_two and not is_fixed_one:
                return "_"
            if is_spring_one or is_spring_two:
                return "D"
            return "o"

        def in_plane_condition_summary(support, plane_name: str) -> str:
            """
            Summarize in-plane displacement to select a color:
            - 'fixed'  if both plotted axes fixed
            - 'free'   if both plotted axes free
            - 'spring' if any plotted axis spring
            - 'mixed'  otherwise
            """
            axis_one, axis_two = in_plane_axes(plane_name)
            condition_one = get_condition_type((support.displacement_conditions or {}).get(axis_one))
            condition_two = get_condition_type((support.displacement_conditions or {}).get(axis_two))
            if condition_one == "fixed" and condition_two == "fixed":
                return "fixed"
            if condition_one == "free" and condition_two == "free":
                return "free"
            if condition_one == "spring" or condition_two == "spring":
                return "spring"
            return "mixed"

        # Collect global-projected geometry
        member_lines_projected: list[tuple[tuple[float, float], tuple[float, float]]] = []
        node_points_projected: list[tuple[float, float]] = []
        nodes_with_support: list[tuple[float, float, object]] = []

        for member_set in self.member_sets:
            for member in member_set.members:
                start_x, start_y = project_xyz_to_plane(
                    member.start_node.X, member.start_node.Y, member.start_node.Z, plane
                )
                end_x, end_y = project_xyz_to_plane(
                    member.end_node.X, member.end_node.Y, member.end_node.Z, plane
                )
                member_lines_projected.append(((start_x, start_y), (end_x, end_y)))

                node_points_projected.append((start_x, start_y))
                node_points_projected.append((end_x, end_y))

                if getattr(member.start_node, "nodal_support", None):
                    nodes_with_support.append((start_x, start_y, member.start_node))
                if getattr(member.end_node, "nodal_support", None):
                    nodes_with_support.append((end_x, end_y, member.end_node))

        # Deduplicate nodes
        node_points_projected = list(dict.fromkeys(node_points_projected))

        # Include any standalone nodes
        for node in self.get_all_nodes():
            px, py = project_xyz_to_plane(node.X, node.Y, node.Z, plane)
            if (px, py) not in node_points_projected:
                node_points_projected.append((px, py))
            if getattr(node, "nodal_support", None):
                nodes_with_support.append((px, py, node))

        # Deduplicate supports by projected point and node identity
        unique_supports: dict[tuple[float, float, int], tuple[float, float, object]] = {}
        for px, py, node in nodes_with_support:
            unique_supports[(px, py, id(node))] = (px, py, node)
        nodes_with_support = list(unique_supports.values())

        # Plot (global coordinates)
        figure, axes = plt.subplots()

        # Members
        for (x0, y0), (x1, y1) in member_lines_projected:
            axes.plot([x0, x1], [y0, y1], color=member_color, linewidth=member_line_width, zorder=2)

        # Nodes (optional)
        if show_nodes_points and node_points_projected:
            node_x_values = [p[0] for p in node_points_projected]
            node_y_values = [p[1] for p in node_points_projected]
            axes.scatter(
                node_x_values,
                node_y_values,
                s=node_point_size,
                c=node_color,
                marker="o",
                zorder=3,
                label="Nodes",
                edgecolors="none",
            )

        # Supports (global coordinates, plane-aware)
        if show_supports and nodes_with_support:
            grouped_points_by_marker: dict[str, list[tuple[float, float, object]]] = defaultdict(list)
            for px, py, node in nodes_with_support:
                marker_symbol = marker_for_support_on_plane(node.nodal_support, plane)
                grouped_points_by_marker[marker_symbol].append((px, py, node))

            legend_added = False
            for marker_symbol, items in grouped_points_by_marker.items():
                xs = [item[0] for item in items]
                ys = [item[1] for item in items]
                face_colors = [
                    color_for_condition_type(in_plane_condition_summary(node.nodal_support, plane))
                    for _, _, node in items
                ]
                axes.scatter(
                    xs,
                    ys,
                    s=support_marker_size,
                    marker=marker_symbol,
                    c=face_colors,
                    edgecolors=support_marker_edgecolor,
                    linewidths=0.5,
                    zorder=5,
                    label="Nodal Supports (in-plane)" if not legend_added else None,
                )
                legend_added = True

                if annotate_supports:
                    for px, py, node in items:
                        # Use YOUR short-name formatter (Fx, Fr, k, +, -)
                        label_text = format_support_short(node.nodal_support)
                        axes.annotate(
                            label_text,
                            (px, py),
                            textcoords="offset points",
                            xytext=support_annotation_offset_xy,
                            fontsize=support_annotation_fontsize,
                            color="black",
                            zorder=6,
                        )

        # Axes labels and limits (global)
        label_x, label_y = axis_labels_for_plane(plane)
        axes.set_xlabel(label_x)
        axes.set_ylabel(label_y)

        min_coords, max_coords = self.get_structure_bounds()
        if min_coords is not None and max_coords is not None:
            if plane.lower() == "xy":
                min_x, max_x = min_coords[0], max_coords[0]
                min_y, max_y = min_coords[1], max_coords[1]
            elif plane.lower() == "xz":
                min_x, max_x = min_coords[0], max_coords[0]
                min_y, max_y = min_coords[2], max_coords[2]
            elif plane.lower() == "yz":
                min_x, max_x = min_coords[1], max_coords[1]
                min_y, max_y = min_coords[2], max_coords[2]
            else:
                raise ValueError("plane must be one of 'xy', 'xz', 'yz'")

            span_x = max(1e-9, max_x - min_x)
            span_y = max(1e-9, max_y - min_y)
            margin_x = 0.02 * span_x
            margin_y = 0.02 * span_y
            axes.set_xlim(min_x - margin_x, max_x + margin_x)
            axes.set_ylim(min_y - margin_y, max_y + margin_y)

        if equal_aspect:
            axes.set_aspect("equal", adjustable="box")

        axes.legend(loc="best")
        axes.set_title(f"Model Plot in Global Coordinates ({plane.upper()} view)")
        figure.tight_layout()
        plt.show()

    def get_model_summary(self):
        """Returns a summary of the model's components: MemberSets, LoadCases, and LoadCombinations."""
        summary = {
            "MemberSets": [member_set.id for member_set in self.member_sets],  # fixed
            "LoadCases": [load_case.name for load_case in self.load_cases],
            "LoadCombinations": [load_combination.name for load_combination in self.load_combinations],
        }
        return summary

    @staticmethod
    def create_member_set(
        start_point: Node,
        end_point: Node,
        section: Section,
        intermediate_points: list[Node] = None,
        classification: str = "",
        rotation_angle=None,
        chi=None,
        reference_member=None,
        buckling_restraints=None,
    ):
        members = []
        node_list = [start_point] + (intermediate_points or []) + [end_point]

        for i, node in enumerate(node_list[:-1]):
            start_node = node
            end_node = node_list[i + 1]
            member = Member(
                start_node=start_node,
                end_node=end_node,
                section=section,
                classification=classification,
                rotation_angle=rotation_angle,
                chi=chi,
                reference_member=reference_member,
            )
            members.append(member)

        member_set = MemberSet(
            members=members, classification=classification, buckling_restraints=buckling_restraints
        )
        return member_set

    @staticmethod
    def combine_member_sets(*member_sets):
        combined_members = []
        for member_set in member_sets:
            # Assuming .members is a list of Member objects in each MemberSet
            combined_members.extend(member_set.members)

        combined_member_set = MemberSet(members=combined_members)
        return combined_member_set

    def get_model_renderer(self) -> ModelRenderer:
        """Create and return a ModelRenderer instance for this model.

        This provides access to the modular visualization system where each
        element (Node, Member, etc.) defines its own rendering.

        Returns:
            ModelRenderer: Configured renderer for the model structure

        Example:
            >>> renderer = model.get_model_renderer()
            >>> renderer.render_nodes = True
            >>> renderer.render_supports = True
            >>> renderer.show()
        """
        from fers_core.visualization.model_renderer import ModelRenderer

        return ModelRenderer(self)

    def get_result_renderer(self) -> ResultRenderer:
        """Create and return a ResultRenderer instance for this model.

        This provides access to the modular result visualization system for
        displaying deformed shapes, diagrams, and contours.

        Returns:
            ResultRenderer: Configured renderer for analysis results

        Example:
            >>> renderer = model.get_result_renderer()
            >>> renderer.deformed_shape = True
            >>> renderer.deformed_scale = 50.0
            >>> renderer.member_diagrams = 'My'
            >>> renderer.show()
        """
        from fers_core.visualization.result_renderer import ResultRenderer

        return ResultRenderer(self)

    # FersCloud integration

    _cloud_client: Optional["FersCloudClient"] = None

    def cloud_login(
        self,
        email: str,
        password: str,
        base_url: str = "https://ferscloud.com",
    ) -> dict:
        """Authenticate with FersCloud and obtain a 1-hour SDK token.

        After a successful login the token is cached on the FERS instance
        so that subsequent ``cloud_save`` / ``cloud_load`` calls work
        without re-authenticating.

        Parameters
        ----------
        email : str
            Your FersCloud account email.
        password : str
            Your FersCloud account password.
        base_url : str
            Override the FersCloud URL (use ``http://localhost:3000``
            for local development).

        Returns
        -------
        dict
            Token info including ``is_premium`` and ``expires_at``.

        Example
        -------
        >>> model = FERS()
        >>> model.cloud_login("you@example.com", "s3cret")
        """
        from fers_core.cloud import FersCloudClient

        self._cloud_client = FersCloudClient(base_url=base_url)
        return self._cloud_client.login(email, password)

    def cloud_connect(
        self,
        api_key: str,
        base_url: str = "https://ferscloud.com",
    ) -> dict:
        """Authenticate with FersCloud using a persistent API key.

        API keys are created in your FersCloud profile or via the
        SDK API.  They persist until revoked and do not expire
        after 1 hour like email/password tokens.

        Parameters
        ----------
        api_key : str
            A FersCloud API key in ``{keyId}.{secret}`` format.
        base_url : str
            Override the FersCloud URL (use ``http://localhost:3000``
            for local development).

        Returns
        -------
        dict
            User information: ``user_id``, ``email``, ``is_premium``.

        Example
        -------
        >>> model = FERS()
        >>> model.cloud_connect("clxyz123.AbCdEfGhIjKlMnOpQrStUvWx")
        """
        from fers_core.cloud import FersCloudClient

        self._cloud_client = FersCloudClient(base_url=base_url)
        return self._cloud_client.connect(api_key)

    def _ensure_cloud(self) -> FersCloudClient:
        if self._cloud_client is None or not self._cloud_client.is_authenticated:
            raise RuntimeError(
                "Not authenticated with FersCloud. "
                "Call cloud_connect(api_key) or cloud_login(email, password) first."
            )
        return self._cloud_client

    def cloud_save(
        self,
        name: str,
        description: str | None = None,
        include_results: bool = False,
    ) -> dict:
        """Save this FERS model to FersCloud.

        Only the model inputs (geometry, loads, analysis setup) are uploaded.
        Analysis **results are never stored in the cloud**: the FersCloud web
        viewer recomputes them in-browser when a model is opened or shared.

        Parameters
        ----------
        name : str
            A display name for the saved model.
        description : str, optional
            An optional description.
        include_results : bool
            Deprecated and ignored. Results are never uploaded regardless of
            this value (the server also strips them defensively). Kept only for
            backward compatibility with existing callers. To persist results
            locally, use :meth:`save_to_json` instead.

        Returns
        -------
        dict
            Created model metadata (``id``, ``name``, etc.).

        Example
        -------
        >>> model.cloud_login("you@example.com", "s3cret")
        >>> info = model.cloud_save("My Bridge")
        >>> print(info["id"])
        """
        client = self._ensure_cloud()
        # Always upload inputs only - results are recomputed in the web viewer
        # and are never persisted in the cloud. `include_results` is ignored.
        return client.save_model(
            name,
            self.to_dict(include_results=False),
            description=description,
        )

    def cloud_load(
        self,
        model_id: str,
        cloud_client: "FersCloudClient | None" = None,
    ) -> "FERS":
        """Load a FERS model from FersCloud by its ID.

        Parameters
        ----------
        model_id : str
            The cloud model ID returned by ``cloud_save`` or ``cloud_list``.
        cloud_client : FersCloudClient, optional
            An authenticated client.  Defaults to the client stored on this
            instance (set by ``cloud_connect`` / ``cloud_login``).

        Returns
        -------
        FERS
            A fully reconstructed FERS instance with the cloud client attached.

        Example
        -------
        >>> model.cloud_connect(api_key)
        >>> reloaded = model.cloud_load("clx123abc")
        """
        if cloud_client is None:
            cloud_client = self._ensure_cloud()
        data = cloud_client.load_model(model_id)
        instance = type(self).from_dict(data["model"])
        instance._cloud_client = cloud_client
        return instance

    def cloud_list(self) -> list[dict]:
        """List all cloud models for the authenticated user.

        Returns
        -------
        list[dict]
            Each dict has ``id``, ``name``, ``description``,
            ``createdAt``, ``updatedAt``.
        """
        client = self._ensure_cloud()
        return client.list_models()

    def cloud_delete(self, model_id: str) -> None:
        """Delete a cloud model by its ID.

        Parameters
        ----------
        model_id : str
            The cloud model ID to delete.
        """
        client = self._ensure_cloud()
        client.delete_model(model_id)

    def cloud_update(
        self,
        model_id: str,
        *,
        name: str | None = None,
        description: str | None = None,
        include_results: bool = False,
    ) -> dict:
        """Update an existing cloud model with the current state.

        Parameters
        ----------
        model_id : str
            The cloud model ID to update.
        name : str, optional
            New display name.
        description : str, optional
            New description.
        include_results : bool
            Whether to include analysis results.

        Returns
        -------
        dict
            Updated model metadata.
        """
        client = self._ensure_cloud()
        return client.update_model(
            model_id,
            name=name,
            description=description,
            model_dict=self.to_dict(include_results=include_results),
        )


def _uc_get(obj, key):
    """Unity-check results arrive as dicts or as pydantic models; read either."""
    if obj is None:
        return None
    if isinstance(obj, dict):
        return obj.get(key)
    return getattr(obj, key, None)


def _defined_then_used(defined, used):
    """``defined`` (a loaded document's entries, in its order) followed by the
    entries of ``used`` it lacks, each id once. Where both hold an id, the
    object in use wins, so a replaced node or section is the one written."""
    used = list(used)
    in_use = {}
    for item in used:
        in_use.setdefault(item.id, item)
    merged, seen = [], set()
    for item in list(defined) + used:
        if item.id not in seen:
            seen.add(item.id)
            merged.append(in_use.get(item.id, item))
    return merged


def _hermite_between(stations, values, slopes, grid):
    """Cubic Hermite values at ``grid`` from the values and slopes (per unit ``x_frac``) at the
    stations, interval by interval; every grid point lies strictly between two stations."""
    t, m, dm = (np.asarray(a, dtype=float) for a in (stations, values, slopes))
    i = np.clip(np.searchsorted(t, grid, side="right") - 1, 0, len(t) - 2)
    h = t[i + 1] - t[i]
    u = (grid - t[i]) / np.where(h > 0, h, 1.0)
    return (
        (2 * u**3 - 3 * u**2 + 1) * m[i]
        + (u**3 - 2 * u**2 + u) * h * dm[i]
        + (-2 * u**3 + 3 * u**2) * m[i + 1]
        + (u**3 - u**2) * h * dm[i + 1]
    )


def _display_unit(component: str, peak: float, force_unit: str, length_unit: str):
    """``(factor, unit)`` to label a diagram with: kN rather than N once values reach a thousand."""
    factor, force = (1e-3, "kN") if force_unit == "N" and peak >= 1e3 else (1.0, force_unit)
    is_moment = component.lower().replace("_", "") in ("mx", "my", "mz", "t")
    return factor, f"{force}·{length_unit}" if is_moment else force


def _format_value(value: float) -> str:
    size = abs(value)
    return f"{value:.0f}" if size >= 100 else f"{value:.1f}" if size >= 10 else f"{value:.2f}"


def _labelled_indices(values, peak: float) -> list:
    """The ends and the largest and smallest value inside, skipping values that read as zero."""
    values = np.asarray(values, dtype=float)
    picks = {0, len(values) - 1, int(np.argmax(values)), int(np.argmin(values))}
    return sorted(i for i in picks if abs(values[i]) > 0.02 * peak)


def _signed_pieces(base, drawn, values):
    """Fill polygons between the member line and its diagram, split where the value changes sign:
    ``(positive, negative)`` lists of point arrays."""
    positive, negative = [], []
    for i in range(len(values) - 1):
        v0, v1 = values[i], values[i + 1]
        if v0 * v1 < 0:
            cut = base[i] + v0 / (v0 - v1) * (base[i + 1] - base[i])
            (positive if v0 > 0 else negative).append(np.array([base[i], cut, drawn[i]]))
            (positive if v1 > 0 else negative).append(np.array([cut, base[i + 1], drawn[i + 1]]))
        elif v0 or v1:
            piece = np.array([base[i], base[i + 1], drawn[i + 1], drawn[i]])
            (positive if v0 + v1 > 0 else negative).append(piece)
    return positive, negative
