from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple, Union

import numpy as np

from ..members.material import Material
from .faces import SolidFace, face_numbers, faces_of
from .outline import drawn_out
from .solidsupport import SolidSupport


@dataclass
class SolidFaceSize:
    """Smaller elements at some faces, where a stress has to be right."""

    faces: List[int]
    size: float

    def to_dict(self) -> Dict[str, Any]:
        return {"faces": [int(face) for face in self.faces], "size": float(self.size)}

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "SolidFaceSize":
        return cls(faces=list(data["faces"]), size=data["size"])


class SolidBody:
    """A part that is as thick as it is wide, such as a lug, a bracket or a base plate.

    It is its closed outside, in numbered faces that supports, loads, sizes and checks name.
    :meth:`from_outline` draws one from an outline and a thickness; the constructor takes any
    closed surface in triangles. :attr:`faces` lists what each face is, and :meth:`face_at`
    gives the number of the one at a point.

    The solver divides it into tetrahedra of ten nodes. ``mesh_size`` is the length of their
    edges, chosen from the shape when left out, and :attr:`face_sizes` asks for smaller ones at
    some faces. A model with solid bodies has no members or plates, and is solved to first order.
    """

    _solid_body_counter = 1

    def __init__(
        self,
        points: Iterable[Sequence[float]],
        triangles: Iterable[Sequence[int]],
        triangle_faces: Iterable[int],
        material: Material,
        *,
        supports: Optional[Iterable[SolidSupport]] = None,
        mesh_size: Optional[float] = None,
        face_sizes: Optional[Iterable[SolidFaceSize]] = None,
        name: Optional[str] = None,
        id: Optional[int] = None,
    ) -> None:
        """``triangles`` are three places in ``points`` each, counted from 0 and counterclockwise
        seen from outside; where all go clockwise, all are turned. ``triangle_faces`` is the number
        of the face each is of. A bend goes in pieces of at most 5 degrees."""
        if not isinstance(material, Material):
            raise TypeError(f"material is a Material, such as MaterialLibrary.S355(), not {material!r}.")
        self.points = np.asarray(points, dtype=float).reshape(-1, 3)
        self.triangles = np.asarray(triangles, dtype=int).reshape(-1, 3)
        self.triangle_faces = np.asarray(triangle_faces, dtype=int).reshape(-1)
        if len(self.triangles) != len(self.triangle_faces):
            raise ValueError(
                f"SolidBody has {len(self.triangles)} triangles and {len(self.triangle_faces)} face numbers."
            )
        if len(self.triangles) and not 0 <= self.triangles.min() <= self.triangles.max() < len(self.points):
            raise ValueError("SolidBody has a triangle with a point that is not there: they count from 0.")
        if len(self.triangles) and self.volume < 0.0:
            self.triangles = self.triangles[:, ::-1]
        self.id = id or SolidBody._solid_body_counter
        if id is None:
            SolidBody._solid_body_counter += 1
        self.material = material
        self.supports: List[SolidSupport] = list(supports) if supports is not None else []
        self.mesh_size = mesh_size
        self.face_sizes: List[SolidFaceSize] = list(face_sizes) if face_sizes is not None else []
        self.name = name

    @classmethod
    def reset_counter(cls) -> None:
        cls._solid_body_counter = 1

    @classmethod
    def from_outline(
        cls,
        outline: Iterable[Sequence[float]],
        thickness: float,
        material: Material,
        *,
        holes: Iterable[Sequence[Any]] = (),
        origin: Sequence[float] = (0.0, 0.0, 0.0),
        x_axis: Sequence[float] = (1.0, 0.0, 0.0),
        y_axis: Sequence[float] = (0.0, 1.0, 0.0),
        **options: Any,
    ) -> "SolidBody":
        """A flat part: an outline with holes, and a thickness.

        A corner of ``outline`` is ``(x, y)``, or ``(x, y, radius)`` to round it. A hole is an
        outline of its own. Both can be a circle instead: ``(x, y, diameter)``. They lie in the
        plane through ``origin`` along ``x_axis`` and ``y_axis``, and the part is thick on the
        side of their cross product.

        Face 1 is that plane and face 2 the other side. From 3 the faces go around the outline
        from its first corner, one per side and per rounded corner, and then around each hole;
        a circle is one face. The other options are those of :class:`SolidBody`.
        """
        flat, triangles, faces = drawn_out(outline, thickness, holes)
        x = np.asarray(x_axis, dtype=float)
        x = x / np.linalg.norm(x)
        y = np.asarray(y_axis, dtype=float)
        y = y - (y @ x) * x
        if not np.linalg.norm(y) > 1e-9 * np.linalg.norm(y_axis):
            raise ValueError("x_axis and y_axis point the same way.")
        y = y / np.linalg.norm(y)
        axes = np.array([x, y, np.cross(x, y)])
        return cls(np.asarray(origin, dtype=float) + flat @ axes, triangles, faces, material, **options)

    @property
    def faces(self) -> List[SolidFace]:
        """What each face is, by number."""
        return faces_of(self.points, self.triangles, self.triangle_faces)

    @property
    def volume(self) -> float:
        a, b, c = (self.points[self.triangles[:, k]] - self.points.mean(axis=0) for k in range(3))
        return float(np.einsum("ij,ij->", a, np.cross(b, c)) / 6.0)

    def face_at(self, point: Sequence[float]) -> int:
        """The number of the face that lies nearest to ``point``."""
        a, b, c = (self.points[self.triangles[:, k]] for k in range(3))
        return int(self.triangle_faces[np.argmin(_distances(np.asarray(point, dtype=float), a, b, c))])

    def add_support(self, *supports: SolidSupport) -> None:
        self.supports.extend(supports)

    def refine(self, faces: Union[int, Iterable[int]], size: float) -> None:
        """Elements of ``size`` at these faces."""
        self.face_sizes.append(SolidFaceSize(face_numbers(faces), size))

    def to_dict(self) -> Dict[str, Any]:
        data: Dict[str, Any] = {
            "id": self.id,
            "material": self.material.id,
            "points": self.points.tolist(),
            "triangles": self.triangles.tolist(),
            "triangle_faces": self.triangle_faces.tolist(),
            "supports": [support.to_dict() for support in self.supports],
        }
        if self.name is not None:
            data["name"] = self.name
        mesh: Dict[str, Any] = {}
        if self.mesh_size is not None:
            mesh["size"] = self.mesh_size
        if self.face_sizes:
            mesh["face_sizes"] = [at.to_dict() for at in self.face_sizes]
        if mesh:
            data["mesh"] = mesh
        return data

    @classmethod
    def from_dict(cls, data: Dict[str, Any], *, materials_by_id: Dict[int, Material]) -> "SolidBody":
        mesh = data.get("mesh") or {}
        if data["material"] not in materials_by_id:
            raise ValueError(f"Solid body {data['id']} has no material {data['material']} in the model.")
        return cls(
            data["points"],
            data["triangles"],
            data["triangle_faces"],
            materials_by_id[data["material"]],
            supports=[SolidSupport.from_dict(support) for support in data.get("supports") or []],
            mesh_size=mesh.get("size"),
            face_sizes=[SolidFaceSize.from_dict(at) for at in mesh.get("face_sizes") or []],
            name=data.get("name"),
            id=data["id"],
        )


def _distances(p: np.ndarray, a: np.ndarray, b: np.ndarray, c: np.ndarray) -> np.ndarray:
    """From a point to each of many triangles."""

    def dot(q, r):
        return np.einsum("ij,ij->i", q, r)

    def to_side(q: np.ndarray, r: np.ndarray) -> np.ndarray:
        along = r - q
        share = np.clip(dot(p - q, along) / np.maximum(dot(along, along), 1e-300), 0.0, 1.0)
        return np.linalg.norm(p - q - share[:, None] * along, axis=1)

    normal = np.cross(b - a, c - a)
    long = np.maximum(np.linalg.norm(normal, axis=1), 1e-300)
    above = dot(p - a, normal) / long
    sides: Tuple[Tuple[np.ndarray, np.ndarray], ...] = ((a, b), (b, c), (c, a))
    inside = np.all([dot(np.cross(r - q, p - q), normal) >= 0.0 for q, r in sides], axis=0)
    return np.where(inside, np.abs(above), np.min([to_side(q, r) for q, r in sides], axis=0))
