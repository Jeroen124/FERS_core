from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Mapping, Optional, Sequence

import numpy as np

from fers_core.results.nodes import NodeLocation, ReactionNodeResult


@dataclass
class SolidPeak:
    """The greatest of something in a solid body, and where.

    ``singular``: it is at or right beside a sharp inner edge or the end of a support, where smaller
    elements only make it higher. ``mesh_error``: about how far ``value`` may be off because the
    elements there are too large, in the unit of ``value``. ``faces`` is empty inside the body.
    """

    value: float = 0.0
    location: NodeLocation = field(default_factory=NodeLocation)
    faces: List[int] = field(default_factory=list)
    singular: bool = False
    mesh_error: Optional[float] = None

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "SolidPeak":
        return cls(
            value=data["value"],
            location=NodeLocation.from_dict(data.get("location")),
            faces=list(data.get("faces") or []),
            singular=bool(data.get("singular")),
            mesh_error=data.get("mesh_error"),
        )

    def to_dict(self) -> Dict[str, Any]:
        data = {"value": self.value, "location": self.location.to_dict(), "faces": self.faces}
        if self.singular:
            data["singular"] = True
        if self.mesh_error is not None:
            data["mesh_error"] = self.mesh_error
        return data


@dataclass
class SolidStressPeaks:
    """The greatest stresses, tension above zero: ``principal_min`` is the most compression."""

    von_mises: SolidPeak = field(default_factory=SolidPeak)
    principal_max: SolidPeak = field(default_factory=SolidPeak)
    principal_min: SolidPeak = field(default_factory=SolidPeak)

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "SolidStressPeaks":
        names = ("von_mises", "principal_max", "principal_min")
        return cls(**{name: SolidPeak.from_dict(data[name]) for name in names})

    def to_dict(self) -> Dict[str, Any]:
        return {
            name: getattr(self, name).to_dict() for name in ("von_mises", "principal_max", "principal_min")
        }


def _peaks(data: Optional[Mapping[str, Any]]) -> Optional[SolidStressPeaks]:
    return None if data is None else SolidStressPeaks.from_dict(data)


@dataclass
class SolidFacePeaks:
    """The greatest stresses at one face, and with ``peaks_elsewhere`` those away from the
    singular places, when one of the first is at one."""

    face: int = 0
    peaks: SolidStressPeaks = field(default_factory=SolidStressPeaks)
    peaks_elsewhere: Optional[SolidStressPeaks] = None

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "SolidFacePeaks":
        return cls(
            face=data["face"],
            peaks=SolidStressPeaks.from_dict(data["peaks"]),
            peaks_elsewhere=_peaks(data.get("peaks_elsewhere")),
        )

    def to_dict(self) -> Dict[str, Any]:
        data = {"face": self.face, "peaks": self.peaks.to_dict()}
        if self.peaks_elsewhere is not None:
            data["peaks_elsewhere"] = self.peaks_elsewhere.to_dict()
        return data


@dataclass
class SolidResult:
    """What a solid body does under one load case or combination.

    ``peaks_elsewhere`` holds the greatest stresses away from the singular places, when one of
    ``peaks`` is at one. ``face_peaks`` is by face number. ``reactions`` is by the id of the
    support: a force on the body, and a moment about ``location``.

    ``displacements`` (dx, dy, dz) and ``stresses`` (xx, yy, zz, xy, yz, zx, in the global axes)
    have a row for each of the ``points`` of the body's mesh, ``resultsbundle.solid_meshes[id]``.
    Both are empty when ``result_filter`` leaves ``ResultBlock.SOLID_FIELDS`` out.
    """

    solid_body_id: int = 0
    peaks: SolidStressPeaks = field(default_factory=SolidStressPeaks)
    peaks_elsewhere: Optional[SolidStressPeaks] = None
    displacement: SolidPeak = field(default_factory=SolidPeak)
    face_peaks: Dict[int, SolidFacePeaks] = field(default_factory=dict)
    reactions: Dict[int, ReactionNodeResult] = field(default_factory=dict)
    displacements: np.ndarray = field(default_factory=lambda: np.zeros((0, 3)), repr=False)
    stresses: np.ndarray = field(default_factory=lambda: np.zeros((0, 6)), repr=False)

    @property
    def von_mises(self) -> np.ndarray:
        """The von Mises stress at each of the points of the mesh."""
        xx, yy, zz, xy, yz, zx = self.stresses.T
        square = ((xx - yy) ** 2 + (yy - zz) ** 2 + (zz - xx) ** 2) / 2.0
        return np.sqrt(square + 3.0 * (xy**2 + yz**2 + zx**2))

    @classmethod
    def from_pydantic(cls, pyd_object: Any) -> "SolidResult":
        return cls.from_dict(pyd_object.model_dump())

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "SolidResult":
        reactions = map(ReactionNodeResult.from_dict, data.get("reactions") or [])
        faces = map(SolidFacePeaks.from_dict, data.get("face_peaks") or [])
        return cls(
            solid_body_id=data["solid_body_id"],
            peaks=SolidStressPeaks.from_dict(data["peaks"]),
            peaks_elsewhere=_peaks(data.get("peaks_elsewhere")),
            displacement=SolidPeak.from_dict(data["displacement"]),
            face_peaks={at.face: at for at in faces},
            reactions={reaction.support_id: reaction for reaction in reactions},
            displacements=np.array(data.get("displacements") or [], dtype=float).reshape(-1, 3),
            stresses=np.array(data.get("stresses") or [], dtype=float).reshape(-1, 6),
        )

    def to_dict(self) -> Dict[str, Any]:
        data = {
            "solid_body_id": self.solid_body_id,
            "peaks": self.peaks.to_dict(),
            "displacement": self.displacement.to_dict(),
            "face_peaks": [at.to_dict() for at in self.face_peaks.values()],
            "reactions": [reaction.to_dict() for reaction in self.reactions.values()],
            "displacements": self.displacements.tolist(),
            "stresses": self.stresses.tolist(),
        }
        if self.peaks_elsewhere is not None:
            data["peaks_elsewhere"] = self.peaks_elsewhere.to_dict()
        return data


@dataclass
class SolidMesh:
    """The elements that the solver made of a solid body, in the model's units.

    ``points`` are the nodes on its outside, and ``triangles`` the outside in triangles of six of
    them: three corners counterclockwise seen from outside, then the middles of the sides after
    each corner. ``singular_points`` are the places in ``points`` where theory gives a stress
    without a limit. ``default_size`` is the size of element the solver takes by itself.
    """

    solid_body_id: int = 0
    size: float = 0.0
    default_size: float = 0.0
    element_count: int = 0
    node_count: int = 0
    volume: float = 0.0
    points: np.ndarray = field(default_factory=lambda: np.zeros((0, 3)), repr=False)
    triangles: np.ndarray = field(default_factory=lambda: np.zeros((0, 6), dtype=int), repr=False)
    triangle_faces: np.ndarray = field(default_factory=lambda: np.zeros(0, dtype=int), repr=False)
    singular_points: np.ndarray = field(default_factory=lambda: np.zeros(0, dtype=int), repr=False)

    def nearest(self, point: Sequence[float]) -> int:
        """The place in ``points`` that is nearest to ``point``: the row of a
        :class:`SolidResult`'s ``displacements`` and ``stresses`` to read there."""
        return int(np.argmin(np.linalg.norm(self.points - np.asarray(point, dtype=float), axis=1)))

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "SolidMesh":
        def numbers(name: str) -> np.ndarray:
            return np.array(data.get(name) or [], dtype=int)

        return cls(
            solid_body_id=data["solid_body_id"],
            size=data["size"],
            default_size=data["default_size"],
            element_count=data["element_count"],
            node_count=data["node_count"],
            volume=data["volume"],
            points=np.array(data["points"], dtype=float).reshape(-1, 3),
            triangles=numbers("triangles").reshape(-1, 6),
            triangle_faces=numbers("triangle_faces"),
            singular_points=numbers("singular_points"),
        )

    def to_dict(self) -> Dict[str, Any]:
        data = {
            "solid_body_id": self.solid_body_id,
            "size": self.size,
            "default_size": self.default_size,
            "element_count": self.element_count,
            "node_count": self.node_count,
            "volume": self.volume,
            "points": self.points.tolist(),
            "triangles": self.triangles.tolist(),
            "triangle_faces": self.triangle_faces.tolist(),
        }
        if len(self.singular_points):
            data["singular_points"] = self.singular_points.tolist()
        return data
