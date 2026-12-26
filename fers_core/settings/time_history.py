"""``TimeHistoryAnalysisSettings`` maps to the wire ``analysis.time_history`` object,
and :class:`GroundMotion` to one of its ``ground_motions``. Unset optionals are left
out of ``to_dict()``, and the solver's default applies."""

from typing import Any, Iterable, List, Optional, Sequence, Union

from ..settings.enums import MassFormulation
from .eigen_analysis import (
    _normalize_eigen_reference,
    _parse_mass_formulation,
    _seismic_mass_source,
    _seismic_spectrum,
    _seismic_token,
)

_AXES = ("X", "Y", "Z")
_COMBINATIONS = ("ENVELOPE", "MEAN")
_ACCELERATION_KINDS = ("Record", "Artificial")
_PLAIN_FIELDS = (
    "combination",
    "damping",
    "damping_periods",
    "time_step",
    "free_vibration",
    "include_structural_mass",
    "include_geometric_stiffness",
    "history_nodes",
    "history_interval",
)


def _ground_acceleration(value: Any, label: str) -> dict:
    if not (isinstance(value, dict) and len(value) == 1 and isinstance(next(iter(value.values())), dict)):
        raise ValueError(
            f"{label} must come from GroundMotion.record() or GroundMotion.artificial(), or be a dict with "
            f"exactly one of {', '.join(_ACCELERATION_KINDS)}; got {str(value)[:200]}"
        )
    ((kind, params),) = value.items()
    copied = dict(params)
    if "accelerations" in copied:
        copied["accelerations"] = list(copied["accelerations"])
    if "spectrum" in copied:
        copied["spectrum"] = _seismic_spectrum(copied["spectrum"], f"{label}: spectrum")
    return {kind: copied}


class GroundMotion:
    """One shake of the ground: what acts along each global axis at the same time.

    Give at least one of ``x``, ``y`` and ``z``, each from :meth:`record` or
    :meth:`artificial`. In a model with Y up the horizontal axes are X and Z.
    :meth:`from_spectrum` makes a set of them. ``name`` is that of its run in the
    results.
    """

    def __init__(
        self,
        x: Optional[dict] = None,
        y: Optional[dict] = None,
        z: Optional[dict] = None,
        name: Optional[str] = None,
    ):
        if x is None and y is None and z is None:
            raise ValueError("A ground motion needs an acceleration along at least one of x, y and z.")
        self.x = _ground_acceleration(x, "x") if x is not None else None
        self.y = _ground_acceleration(y, "y") if y is not None else None
        self.z = _ground_acceleration(z, "z") if z is not None else None
        self.name = name

    @staticmethod
    def record(accelerations: Sequence[float], time_step: float, scale: Optional[float] = None) -> dict:
        """An accelerogram of your own, along one axis: the acceleration of the ground
        at 0, ``time_step``, 2·``time_step``, …, in m/s² whatever the model's units.
        It is straight between two values and zero after the last.

        Args:
            scale: Multiplies every value: 9.81 for a record in g. ``None``: 1.
        """
        params: dict = {"time_step": float(time_step), "accelerations": [float(a) for a in accelerations]}
        if scale is not None:
            params["scale"] = float(scale)
        return {"Record": params}

    @staticmethod
    def artificial(
        spectrum: dict,
        seed: Optional[int] = None,
        time_step: Optional[float] = None,
        stationary_duration: Optional[float] = None,
    ) -> dict:
        """An accelerogram along one axis that follows an elastic spectrum at 5 %
        damping (EN 1998-1 §3.2.3.1.2) for periods of 0.02 to 4 s: from 0.005 s on for a
        structure that sways with a period under 0.08 s, up to 8 s for one over 2.5 s.

        Args:
            spectrum: From ``SeismicAnalysisSettings.eurocode_spectrum()``,
                ``direct_spectrum()`` or ``custom_spectrum()``. Its ``q`` is not
                read: give ``q=1.0``.
            seed: The same seed gives the same record. ``None``: one that differs for
                every ground motion and axis.
            time_step: Time between two values in s. ``None``: 0.005, or 0.002 for a
                structure that sways with a period under 0.08 s.
            stationary_duration: Length of the part at full strength in s, between
                2 s of build-up and 6 s of decay. ``None``: 10.
        """
        params: dict = {"spectrum": _seismic_spectrum(spectrum, "spectrum")}
        if seed is not None:
            params["seed"] = int(seed)
        if time_step is not None:
            params["time_step"] = float(time_step)
        if stationary_duration is not None:
            params["stationary_duration"] = float(stationary_duration)
        return {"Artificial": params}

    @classmethod
    def from_spectrum(
        cls,
        spectrum: dict,
        count: int = 3,
        directions: Sequence[str] = ("X", "Z"),
        time_step: Optional[float] = None,
        stationary_duration: Optional[float] = None,
    ) -> List["GroundMotion"]:
        """``count`` ground motions with an :meth:`artificial` record of its own along
        each of ``directions``, by default the horizontal axes of a model with Y up.
        EN 1998-1 asks for at least 3, and lets the results be the mean of their peaks
        from 7 on (``combination="MEAN"``)."""
        if int(count) < 1:
            raise ValueError(f"count must be >= 1, got {count}")
        record = cls.artificial(spectrum, time_step=time_step, stationary_duration=stationary_duration)
        axes = [str(_seismic_token(d, _AXES)).lower() for d in directions]
        return [cls(**{axis: record for axis in axes}) for _ in range(int(count))]

    def to_dict(self) -> dict:
        data: dict = {}
        if self.name is not None:
            data["name"] = self.name
        for axis in ("x", "y", "z"):
            value = getattr(self, axis)
            if value is not None:
                data[axis] = _ground_acceleration(value, axis)
        return data

    @classmethod
    def from_dict(cls, data: dict) -> "GroundMotion":
        return cls(x=data.get("x"), y=data.get("y"), z=data.get("z"), name=data.get("name"))


def _ground_motion(value: Any) -> GroundMotion:
    return value if isinstance(value, GroundMotion) else GroundMotion.from_dict(value)


class TimeHistoryAnalysisSettings:
    """Time-history analysis request (wire: ``analysis.time_history``).

    The ground shakes the model with each of the ground motions on its own, and the
    solver follows the response in time. The response is linear: ties, struts, one-way
    supports and stiffness curves keep the state they start in, and the results warn
    where that is not so. The results arrive in ``resultsbundle.time_history``.
    Accelerations are in m/s² and times in s, whatever the model's units.

    Args:
        ground_motions: The :class:`GroundMotion` objects.
        combination: ``"ENVELOPE"`` (solver default), the most unfavourable of the
            ground motions, or ``"MEAN"``, the mean of each one's own peak, which
            EN 1998-1 §4.3.3.4.3(3) allows from seven on.
        damping: Damping ratio at both ``damping_periods``. ``None``: 0.05.
        damping_periods: Two periods in s. Rayleigh damping has the given ratio at
            both, a little less in between and more beyond. ``None``: from the longest
            sway period to a fifth of it, or to the shortest one if that is shorter.
        time_step: Step of the integration in s. ``None``: at most a twentieth of the
            second of those default periods, and a whole part of the record's step.
        free_vibration: Time in s the analysis goes on after the ground has come to
            rest. ``None``: the longest sway period.
        mass_formulation: ``"CONSISTENT"`` (solver default) or ``"LUMPED"``.
        include_structural_mass: Count the model's own mass, as in
            :class:`~fers_core.SeismicAnalysisSettings`. ``None``: true.
        mass_sources: Gravity load cases that become mass, as ``(load_case, psi)``
            pairs; see :class:`~fers_core.SeismicAnalysisSettings`.
        static_load: Load case or combination that rests on the structure while the
            ground shakes, gravity as a rule. Its displacements, forces and reactions
            are in every result. ``None``: the results are what the ground motion adds.
        stiffness_reference: Load case or combination at which ties, struts, one-way
            supports and stiffness curves are read. ``None``: ``static_load``.
        include_geometric_stiffness: Add the geometric stiffness of that load: P-Δ
            under gravity. Requires ``stiffness_reference`` or ``static_load``.
        history_nodes: Nodes, or their ids, whose displacement and acceleration are
            returned over time.
        history_interval: Time in s between two values of a returned series. ``None``:
            0.02. The peaks are over every step.
    """

    def __init__(
        self,
        ground_motions: Iterable[Union[GroundMotion, dict]],
        combination: Optional[str] = None,
        damping: Optional[float] = None,
        damping_periods: Optional[Sequence[float]] = None,
        time_step: Optional[float] = None,
        free_vibration: Optional[float] = None,
        mass_formulation: Union[MassFormulation, str, None] = None,
        include_structural_mass: Optional[bool] = None,
        mass_sources: Optional[Iterable[Any]] = None,
        static_load: Any = None,
        stiffness_reference: Any = None,
        include_geometric_stiffness: Optional[bool] = None,
        history_nodes: Optional[Iterable[Any]] = None,
        history_interval: Optional[float] = None,
    ):
        if isinstance(ground_motions, (GroundMotion, dict)):
            ground_motions = [ground_motions]
        self.ground_motions = [_ground_motion(motion) for motion in ground_motions]
        if not self.ground_motions:
            raise ValueError("ground_motions is empty: there is nothing to shake the model with.")
        self.combination = _seismic_token(combination, _COMBINATIONS) if combination is not None else None
        self.damping = float(damping) if damping is not None else None
        self.damping_periods = [float(t) for t in damping_periods] if damping_periods is not None else None
        if self.damping_periods is not None and len(self.damping_periods) != 2:
            raise ValueError(f"damping_periods must be two periods, got {self.damping_periods}")
        self.time_step = float(time_step) if time_step is not None else None
        self.free_vibration = float(free_vibration) if free_vibration is not None else None
        self.mass_formulation = _parse_mass_formulation(mass_formulation)
        self.include_structural_mass = (
            bool(include_structural_mass) if include_structural_mass is not None else None
        )
        self.mass_sources = (
            [_seismic_mass_source(entry) for entry in mass_sources] if mass_sources is not None else None
        )
        self.static_load = (
            _normalize_eigen_reference(static_load, label="static_load") if static_load is not None else None
        )
        self.stiffness_reference = (
            _normalize_eigen_reference(stiffness_reference, label="stiffness_reference")
            if stiffness_reference is not None
            else None
        )
        self.include_geometric_stiffness = (
            bool(include_geometric_stiffness) if include_geometric_stiffness is not None else None
        )
        if self.include_geometric_stiffness and self.stiffness_reference is None and self.static_load is None:
            raise ValueError(
                "include_geometric_stiffness requires a stiffness_reference or a static_load: the "
                "geometric stiffness is that of the forces under a load."
            )
        self.history_nodes = (
            [int(getattr(node, "id", node)) for node in history_nodes] if history_nodes is not None else None
        )
        self.history_interval = float(history_interval) if history_interval is not None else None

    def to_dict(self) -> dict:
        data: dict = {"ground_motions": [_ground_motion(motion).to_dict() for motion in self.ground_motions]}
        for name in _PLAIN_FIELDS:
            value = getattr(self, name)
            if value is not None:
                data[name] = value
        if self.mass_formulation is not None:
            data["mass_formulation"] = self.mass_formulation.value
        if self.mass_sources is not None:
            data["mass_sources"] = [_seismic_mass_source(entry) for entry in self.mass_sources]
        for name in ("static_load", "stiffness_reference"):
            if getattr(self, name) is not None:
                data[name] = _normalize_eigen_reference(getattr(self, name), label=name)
        return data

    @classmethod
    def from_dict(cls, data: dict) -> "TimeHistoryAnalysisSettings":
        converted = ("mass_formulation", "mass_sources", "static_load", "stiffness_reference")
        return cls(data["ground_motions"], **{name: data.get(name) for name in (*_PLAIN_FIELDS, *converted)})
