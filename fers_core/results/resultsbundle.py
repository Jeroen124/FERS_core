from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, Any, List, Mapping, Optional

from fers_core.results.compact import KeyIndexCache, normalize_selection, selected_results, selection_to_dict
from fers_core.results.singleresults import SingleResults, jsonable
from fers_core.results.solid import SolidMesh


def _to_plain(value: Any) -> Any:
    """Convert a pydantic model (or list/dict of them) to plain dicts."""
    if hasattr(value, "model_dump"):
        return value.model_dump()
    if hasattr(value, "dict"):
        return value.dict()
    if isinstance(value, list):
        return [_to_plain(v) for v in value]
    if isinstance(value, dict):
        return {k: _to_plain(v) for k, v in value.items()}
    return value


# A real dataclass, for the same reason as SingleResults: these annotations
# carried `field(default_factory=...)` on an undecorated class, so every default
# read back as a `dataclasses.Field` object instead of a dict or a list. That
# matters here because `if bundle.solve_failures:` is the documented way to check
# for a partial result, and a Field object is truthy.
@dataclass
class ResultsBundle:
    """Everything one solve returned: ``loadcases`` and ``loadcombinations`` by
    name, each a :class:`SingleResults`, plus unity-check, eigenvalue, seismic and
    time-history results and how the solve went (``solve_failures``,
    ``load_case_failures``, ``engine_version``). See "Reading results" in the
    README."""

    loadcases: Dict[str, SingleResults] = field(default_factory=dict)
    loadcombinations: Dict[str, SingleResults] = field(default_factory=dict)
    # Unity-check results: one entry per check definition (see the solver's
    # `UnityCheckResult` - utilization, status colour, per-entity + governing).
    unity_check_results: List[Dict[str, Any]] = field(default_factory=list)
    # Eigenvalue results, carried as plain dicts mirroring the solver schema
    # (`ModalResults` / `BucklingResults`: {"modes": [...]}), or None when the
    # analysis was not requested.
    modal: Optional[Dict[str, Any]] = None
    buckling: Optional[Dict[str, Any]] = None
    # Single consolidated HTML report, when the solver was asked to embed it.
    report_html: Optional[str] = None
    # Free-tier provenance stamp, as a plain dict mirroring the solver's
    # `Attribution` schema (generated_by / url / engine_version / tier / text /
    # html). None on Premium, where the solver omits it entirely - so a plain
    # `if bundle.attribution:` is a reliable tier check.
    attribution: Optional[Dict[str, Any]] = None
    # Load combinations that failed to solve and are therefore MISSING from
    # `loadcombinations`. A combination with no equilibrium is an ordinary solver
    # outcome, not a defect -- the engine keeps solving the rest and records what
    # failed here -- but that makes a partial result look exactly like a complete
    # one. Always inspect before trusting an envelope, a utilization maximum or a
    # pass/fail computed over the surviving combinations:
    #
    #     if bundle.solve_failures:
    #         ...  # len(bundle.loadcombinations) is NOT what you asked for
    #
    solve_failures: List[Dict[str, Any]] = field(default_factory=list)
    # The same for load cases (engine >= 0.2.70; before, a failed second-order
    # load case raised out of `calculate_to_file` and aborted the run). They are
    # MISSING from `loadcases`, and the combinations were still solved, cold-
    # started where a failed case would have warm-started them.
    load_case_failures: List[Dict[str, Any]] = field(default_factory=list)
    # Which engine produced these results. The input's `schema_version` says which
    # contract the caller wrote to; this says which engine answered -- the thing
    # you want in a bug report, and previously unreachable from the result object.
    engine_version: Optional[str] = None
    # Seismic (`SeismicResults`) and per-reference buckling runs (`BucklingRun`),
    # as plain dicts mirroring the solver schema. None when not requested.
    seismic: Optional[Dict[str, Any]] = None
    # The same for a time-history analysis (`TimeHistoryResults`; engine >= 0.2.173).
    time_history: Optional[Dict[str, Any]] = None
    buckling_runs: Optional[List[Dict[str, Any]]] = None
    # What `analysis.options.result_requests` asked for (engine >= 0.2.68): one
    # dict per request and group, its `values` a read-only numpy array shaped
    # (result_sets, ids, fields, components). The same values are also loaded
    # into each load case's or combination's member_results, displacement_nodes
    # and reaction_nodes. None when nothing was requested.
    selections: Optional[List[Dict[str, Any]]] = None
    # The mesh the engine made of `model.plate_surfaces` (engine >= 0.2.111), as a
    # plain dict: {"nodes": {id: {"X", "Y", "Z"}}, "elements": [PlateElement]}, in
    # the model's units. The plate_results of a meshed surface name these elements
    # and nodes, which are in no input. None when no surface was meshed.
    plate_mesh: Optional[Dict[str, Any]] = None
    # The mesh of each solid body by its id as a string (engine >= 0.2.187): the points
    # that the rows of its `solid_results` are at.
    solid_meshes: Dict[str, SolidMesh] = field(default_factory=dict)

    # Factory from the generated Pydantic ResultsBundle
    @classmethod
    def from_pydantic(cls, pyd_bundle: Any) -> "ResultsBundle":
        keys = KeyIndexCache()
        instance = cls._from_shell(pyd_bundle)
        instance.loadcases = {
            str(key): SingleResults.from_pydantic(pyd_res, keys)
            for key, pyd_res in (getattr(pyd_bundle, "loadcases", {}) or {}).items()
        }
        instance.loadcombinations = {
            str(key): SingleResults.from_pydantic(pyd_res, keys)
            for key, pyd_res in (getattr(pyd_bundle, "loadcombinations", {}) or {}).items()
        }
        selections = getattr(pyd_bundle, "selections", None)
        if selections is not None:
            instance.apply_selections([normalize_selection(s) for s in selections])
        return instance

    def apply_selections(self, selections: List[Dict[str, Any]]) -> None:
        """Load normalized ``results.selections`` into the per-set result maps."""
        self.selections = selections
        keys: Dict[bytes, Any] = {}
        for (group, name), selected in selected_results(selections).items():
            single = getattr(self, group).get(name)
            if single is None:
                continue
            single.member_results = selected.member_table(keys)
            single.displacement_nodes = selected.node_table(keys)
            single.reaction_nodes = selected.reactions()
            single._from_selections = True

    @classmethod
    def _from_shell(cls, pyd_bundle: Any) -> "ResultsBundle":
        """Everything except the load cases and combinations."""
        instance = cls()
        instance.unity_check_results = _to_plain(getattr(pyd_bundle, "unity_check_results", []) or [])
        # Eigenvalue result groups (None when the analysis was not requested).
        instance.modal = _to_plain(getattr(pyd_bundle, "modal", None))
        instance.buckling = _to_plain(getattr(pyd_bundle, "buckling", None))
        instance.report_html = getattr(pyd_bundle, "report_html", None)
        instance.attribution = _to_plain(getattr(pyd_bundle, "attribution", None))
        instance.solve_failures = _to_plain(getattr(pyd_bundle, "solve_failures", []) or [])
        instance.load_case_failures = _to_plain(getattr(pyd_bundle, "load_case_failures", []) or [])
        instance.engine_version = getattr(pyd_bundle, "engine_version", None)
        instance.seismic = _to_plain(getattr(pyd_bundle, "seismic", None))
        instance.buckling_runs = _to_plain(getattr(pyd_bundle, "buckling_runs", None))
        # JSON mode: plain strings for the enums, as from_raw_dict reads them.
        mesh = getattr(pyd_bundle, "plate_mesh", None)
        instance.plate_mesh = mesh.model_dump(mode="json") if mesh is not None else None
        history = getattr(pyd_bundle, "time_history", None)
        instance.time_history = history.model_dump(mode="json") if history is not None else None
        solids = getattr(pyd_bundle, "solid_meshes", None) or []
        instance.solid_meshes = {
            str(mesh.solid_body_id): SolidMesh.from_dict(mesh.model_dump()) for mesh in solids
        }
        return instance

    # Optional factory from already-parsed dicts (e.g., raw JSON). Not validated:
    # anything absent reads as empty or zero.
    @classmethod
    def from_raw_dict(cls, raw: Mapping[str, Any]) -> "ResultsBundle":
        keys = KeyIndexCache()
        instance = cls()
        instance.loadcases = {
            str(key): SingleResults.from_raw_dict(value, keys)
            for key, value in (raw.get("loadcases") or {}).items()
        }
        instance.loadcombinations = {
            str(key): SingleResults.from_raw_dict(value, keys)
            for key, value in (raw.get("loadcombinations") or {}).items()
        }
        instance.unity_check_results = list(raw.get("unity_check_results") or [])
        instance.modal = raw.get("modal")
        instance.buckling = raw.get("buckling")
        instance.report_html = raw.get("report_html")
        instance.attribution = raw.get("attribution")
        instance.solve_failures = list(raw.get("solve_failures") or [])
        instance.load_case_failures = list(raw.get("load_case_failures") or [])
        instance.engine_version = raw.get("engine_version")
        instance.seismic = raw.get("seismic")
        instance.time_history = raw.get("time_history")
        instance.buckling_runs = raw.get("buckling_runs")
        instance.plate_mesh = raw.get("plate_mesh")
        instance.solid_meshes = {
            str(mesh["solid_body_id"]): SolidMesh.from_dict(mesh) for mesh in raw.get("solid_meshes") or []
        }
        if raw.get("selections") is not None:
            instance.apply_selections([normalize_selection(s) for s in raw["selections"]])
        return instance

    def to_dict(self) -> Dict[str, Any]:
        data = {
            "loadcases": {k: v.to_dict() for k, v in self.loadcases.items()},
            "loadcombinations": {k: v.to_dict() for k, v in self.loadcombinations.items()},
            "unity_check_results": jsonable(self.unity_check_results),
            "modal": jsonable(self.modal),
            "buckling": jsonable(self.buckling),
            "report_html": self.report_html,
            "attribution": jsonable(self.attribution),
            "solve_failures": jsonable(self.solve_failures),
            "load_case_failures": jsonable(self.load_case_failures),
            "engine_version": self.engine_version,
            "seismic": jsonable(self.seismic),
            "buckling_runs": jsonable(self.buckling_runs),
        }
        # Only when present, so a result without requests writes what it always did.
        if self.selections is not None:
            data["selections"] = [selection_to_dict(s) for s in self.selections]
        if self.plate_mesh is not None:
            data["plate_mesh"] = jsonable(self.plate_mesh)
        if self.time_history is not None:
            data["time_history"] = jsonable(self.time_history)
        if self.solid_meshes:
            data["solid_meshes"] = [mesh.to_dict() for mesh in self.solid_meshes.values()]
        return data
