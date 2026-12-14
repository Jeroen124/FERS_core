from __future__ import annotations

import re
import warnings
from typing import Optional

from ..supports.stiffness_curve import StiffnessCurveConfig
from .moment_rotation import MomentRotationCurve
from .releaseaxes import ReleaseAxes


def _label_kind(label: str) -> str:
    """'pin' or 'rigid' where the label's first word says so, as the engine reads it."""
    words = re.findall(r"[A-Za-z0-9]+", label or "")
    first = words[0].lower() if words else ""
    if first in ("pinned", "pin", "hinged"):
        return "pin"
    if first in ("rigid", "fixed"):
        return "rigid"
    return ""


class MemberHinge:
    _hinge_counter = 1

    def __init__(
        self,
        id: int = None,
        hinge_type: str = "",
        translational_release_vx: float = None,
        translational_release_vy: float = None,
        translational_release_vz: float = None,
        rotational_release_mx: float = None,
        rotational_release_my: float = None,
        rotational_release_mz: float = None,
        rotational_release_warp: float = None,
        max_tension_vx: float = None,
        max_tension_vy: float = None,
        max_tension_vz: float = None,
        max_moment_mx: float = None,
        max_moment_my: float = None,
        max_moment_mz: float = None,
        max_bimoment_warp: float = None,
        stiffness_curve_vx: Optional[StiffnessCurveConfig] = None,
        stiffness_curve_vy: Optional[StiffnessCurveConfig] = None,
        stiffness_curve_vz: Optional[StiffnessCurveConfig] = None,
        stiffness_curve_mx: Optional[StiffnessCurveConfig] = None,
        stiffness_curve_my: Optional[StiffnessCurveConfig] = None,
        stiffness_curve_mz: Optional[StiffnessCurveConfig] = None,
        moment_rotation_mx: Optional[MomentRotationCurve] = None,
        moment_rotation_my: Optional[MomentRotationCurve] = None,
        moment_rotation_mz: Optional[MomentRotationCurve] = None,
        rotation_axes: ReleaseAxes = ReleaseAxes.LOCAL,
    ):
        """Initialize a new Member Hinge instance.

        Supports translational/rotational releases, maximal tension/moment
        capacities, and optional non-linear stiffness curves per DOF.

        Args:
            hinge_type: A label. Each DOF is set by its own release value: ``None`` is
                rigid, ``0`` free, above ``0`` a spring. A label whose first word is
                ``pinned``, ``pin`` or ``hinged``, given with no release value, curve
                or diagram, makes the pin it names: ``rotational_release_my`` and
                ``_mz`` 0, with a warning (the engine does the same from 0.2.140). A
                pin label that frees neither bending rotation, or a ``rigid``/``fixed``
                label with a release of 0, warns: the values decide.
            translational_release_vx: Translational Spring Constant X.
            translational_release_vy: Translational Spring Constant Y.
            translational_release_vz: Translational Spring Constant Z.
            rotational_release_mx: Rotational Spring Constant X.
            rotational_release_my: Rotational Spring Constant Y.
            rotational_release_mz: Rotational Spring Constant Z.
            rotational_release_warp: Warping Spring Constant.
            max_tension_vx: Maximum Tension Capacity X.
            max_tension_vy: Maximum Tension Capacity Y.
            max_tension_vz: Maximum Tension Capacity Z.
            max_moment_mx: Maximum Moment Capacity X.
            max_moment_my: Maximum Moment Capacity Y.
            max_moment_mz: Maximum Moment Capacity Z.
            max_bimoment_warp: Maximum Bimoment Capacity (warping).
            stiffness_curve_vx: Non-linear stiffness curve for translational X.
            stiffness_curve_vy: Non-linear stiffness curve for translational Y.
            stiffness_curve_vz: Non-linear stiffness curve for translational Z.
            stiffness_curve_mx: Non-linear stiffness curve for rotational X.
            stiffness_curve_my: Non-linear stiffness curve for rotational Y.
            stiffness_curve_mz: Non-linear stiffness curve for rotational Z.
            moment_rotation_mx: Moment-rotation diagram for rotational X.
            moment_rotation_my: Moment-rotation diagram for rotational Y.
            moment_rotation_mz: Moment-rotation diagram for rotational Z.
            rotation_axes: The axes the rotational releases, curves and diagrams
                name: ``ReleaseAxes.LOCAL``, the member's own (the default);
                ``ReleaseAxes.GLOBAL``, X, Y and Z; or ``ReleaseAxes.user(x, y)``.
                A beam at an angle in plan is freed about global Z this way
                without freeing part of its torsion. The end moments a curve
                reads are taken about the same axes; the member's results stay
                in its local axes. Translational releases stay member-local.
                Requires ``fers_calculations >= 0.2.68``, and a model that uses
                it is written with ``schema_version`` 3.

        A ``moment_rotation_m*`` diagram is the form a connector is specified and
        tested in, and is preferred over the matching ``stiffness_curve_m*`` where
        you have a test curve. They are mutually exclusive per DOF: the solver
        rejects a hinge that sets both rather than picking one. Requires
        ``fers_calculations >= 0.2.57``.
        """

        # Handle hinge numbering with an optional hinge_type
        if id is None:
            self.id = MemberHinge._hinge_counter
            MemberHinge._hinge_counter += 1
        else:
            self.id = id

        self.hinge_type = hinge_type
        self.translational_release_vx = translational_release_vx
        self.translational_release_vy = translational_release_vy
        self.translational_release_vz = translational_release_vz
        self.rotational_release_mx = rotational_release_mx
        self.rotational_release_my = rotational_release_my
        self.rotational_release_mz = rotational_release_mz
        self.rotational_release_warp = rotational_release_warp
        self.max_tension_vx = max_tension_vx
        self.max_tension_vy = max_tension_vy
        self.max_tension_vz = max_tension_vz
        self.max_moment_mx = max_moment_mx
        self.max_moment_my = max_moment_my
        self.max_moment_mz = max_moment_mz
        self.max_bimoment_warp = max_bimoment_warp
        self.stiffness_curve_vx = stiffness_curve_vx
        self.stiffness_curve_vy = stiffness_curve_vy
        self.stiffness_curve_vz = stiffness_curve_vz
        self.stiffness_curve_mx = stiffness_curve_mx
        self.stiffness_curve_my = stiffness_curve_my
        self.stiffness_curve_mz = stiffness_curve_mz
        self.moment_rotation_mx = moment_rotation_mx
        self.moment_rotation_my = moment_rotation_my
        self.moment_rotation_mz = moment_rotation_mz
        self.rotation_axes = rotation_axes
        self._apply_label()

    def _apply_label(self) -> None:
        kind = _label_kind(self.hinge_type)
        releases = [
            self.translational_release_vx,
            self.translational_release_vy,
            self.translational_release_vz,
            self.rotational_release_mx,
            self.rotational_release_my,
            self.rotational_release_mz,
            self.rotational_release_warp,
        ]
        curves = [
            self.stiffness_curve_vx,
            self.stiffness_curve_vy,
            self.stiffness_curve_vz,
            self.stiffness_curve_mx,
            self.stiffness_curve_my,
            self.stiffness_curve_mz,
            self.moment_rotation_mx,
            self.moment_rotation_my,
            self.moment_rotation_mz,
        ]
        if all(v is None for v in releases + curves):
            if kind == "pin":
                self.rotational_release_my = 0.0
                self.rotational_release_mz = 0.0
                warnings.warn(
                    f"MemberHinge {self.id} ({self.hinge_type!r}) gives no release value: it is "
                    "made the pin its label names, rotational_release_my and rotational_release_mz "
                    "0 (free). Give them to say so.",
                    stacklevel=3,
                )
            return
        bending_free = (
            self.rotational_release_my == 0.0
            or self.rotational_release_mz == 0.0
            or self.moment_rotation_my is not None
            or self.moment_rotation_mz is not None
        )
        if kind == "pin" and not bending_free:
            warnings.warn(
                f"MemberHinge {self.id} ({self.hinge_type!r}) frees neither rotational_release_my "
                "nor rotational_release_mz: it is solved by its values, not its label (None is "
                "rigid, 0 free, above 0 a spring).",
                stacklevel=3,
            )
        elif kind == "rigid" and any(v == 0.0 for v in releases):
            warnings.warn(
                f"MemberHinge {self.id} ({self.hinge_type!r}) frees a release of 0: it is solved by "
                "its values, not its label.",
                stacklevel=3,
            )

    @classmethod
    def reset_counter(cls):
        cls._hinge_counter = 1

    def to_dict(self):
        data = {
            "id": self.id,
            "hinge_type": self.hinge_type,
            "translational_release_vx": self.translational_release_vx,
            "translational_release_vy": self.translational_release_vy,
            "translational_release_vz": self.translational_release_vz,
            "rotational_release_mx": self.rotational_release_mx,
            "rotational_release_my": self.rotational_release_my,
            "rotational_release_mz": self.rotational_release_mz,
            "rotational_release_warp": self.rotational_release_warp,
            "max_tension_vx": self.max_tension_vx,
            "max_tension_vy": self.max_tension_vy,
            "max_tension_vz": self.max_tension_vz,
            "max_moment_mx": self.max_moment_mx,
            "max_moment_my": self.max_moment_my,
            "max_moment_mz": self.max_moment_mz,
            "max_bimoment_warp": self.max_bimoment_warp,
            "stiffness_curve_vx": self.stiffness_curve_vx.to_dict() if self.stiffness_curve_vx else None,
            "stiffness_curve_vy": self.stiffness_curve_vy.to_dict() if self.stiffness_curve_vy else None,
            "stiffness_curve_vz": self.stiffness_curve_vz.to_dict() if self.stiffness_curve_vz else None,
            "stiffness_curve_mx": self.stiffness_curve_mx.to_dict() if self.stiffness_curve_mx else None,
            "stiffness_curve_my": self.stiffness_curve_my.to_dict() if self.stiffness_curve_my else None,
            "stiffness_curve_mz": self.stiffness_curve_mz.to_dict() if self.stiffness_curve_mz else None,
            "moment_rotation_mx": self.moment_rotation_mx.to_dict() if self.moment_rotation_mx else None,
            "moment_rotation_my": self.moment_rotation_my.to_dict() if self.moment_rotation_my else None,
            "moment_rotation_mz": self.moment_rotation_mz.to_dict() if self.moment_rotation_mz else None,
        }
        # Only when it differs from the member's own axes, so a hinge that does not use
        # it is written exactly as before.
        if self.rotation_axes != ReleaseAxes.LOCAL:
            data["rotation_axes"] = self.rotation_axes.to_dict()
        return data

    @classmethod
    def from_dict(cls, data: dict) -> "MemberHinge":
        return cls(
            id=data.get("id"),
            hinge_type=data.get("hinge_type", ""),
            translational_release_vx=data.get("translational_release_vx"),
            translational_release_vy=data.get("translational_release_vy"),
            translational_release_vz=data.get("translational_release_vz"),
            rotational_release_mx=data.get("rotational_release_mx"),
            rotational_release_my=data.get("rotational_release_my"),
            rotational_release_mz=data.get("rotational_release_mz"),
            rotational_release_warp=data.get("rotational_release_warp"),
            max_tension_vx=data.get("max_tension_vx"),
            max_tension_vy=data.get("max_tension_vy"),
            max_tension_vz=data.get("max_tension_vz"),
            max_moment_mx=data.get("max_moment_mx"),
            max_moment_my=data.get("max_moment_my"),
            max_moment_mz=data.get("max_moment_mz"),
            max_bimoment_warp=data.get("max_bimoment_warp"),
            stiffness_curve_vx=StiffnessCurveConfig.from_dict(data.get("stiffness_curve_vx")),
            stiffness_curve_vy=StiffnessCurveConfig.from_dict(data.get("stiffness_curve_vy")),
            stiffness_curve_vz=StiffnessCurveConfig.from_dict(data.get("stiffness_curve_vz")),
            stiffness_curve_mx=StiffnessCurveConfig.from_dict(data.get("stiffness_curve_mx")),
            stiffness_curve_my=StiffnessCurveConfig.from_dict(data.get("stiffness_curve_my")),
            stiffness_curve_mz=StiffnessCurveConfig.from_dict(data.get("stiffness_curve_mz")),
            moment_rotation_mx=MomentRotationCurve.from_dict(data.get("moment_rotation_mx")),
            moment_rotation_my=MomentRotationCurve.from_dict(data.get("moment_rotation_my")),
            moment_rotation_mz=MomentRotationCurve.from_dict(data.get("moment_rotation_mz")),
            rotation_axes=ReleaseAxes.from_dict(data.get("rotation_axes"), ReleaseAxes.LOCAL),
        )
