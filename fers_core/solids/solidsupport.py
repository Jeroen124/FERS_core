from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional, Union

from .faces import face_numbers

_HOLDS = ("Fixed", "Sliding", "Symmetry", "Axes", "Springs")


class SolidSupport:
    """Holds a solid body at some of its faces.

    Make one with :meth:`fixed`, :meth:`sliding`, :meth:`symmetry`, :meth:`axes` or
    :meth:`springs`, for one face number or a list of them, and give it to the body with
    :meth:`SolidBody.add_support`. Every kind
    pushes and pulls: nothing lifts off, and the result warns where a sliding face or a bed of
    springs would have to pull.
    """

    _solid_support_counter = 1

    def __init__(
        self,
        faces: Union[int, Iterable[int]],
        hold: str = "Fixed",
        *,
        X: bool = False,
        Y: bool = False,
        Z: bool = False,
        normal: Optional[float] = None,
        tangential: float = 0.0,
        shared_edge: bool = False,
        id: Optional[int] = None,
    ) -> None:
        if hold not in _HOLDS:
            raise ValueError(f"Unknown hold {hold!r}. Known: {', '.join(_HOLDS)}.")
        if hold == "Axes" and not (X or Y or Z):
            raise ValueError("A support along axes needs at least one of X, Y and Z.")
        if hold == "Springs" and normal is None:
            raise ValueError("A support on springs needs normal, in force per area and per length.")
        self.id = id or SolidSupport._solid_support_counter
        if id is None:
            SolidSupport._solid_support_counter += 1
        self.faces: List[int] = face_numbers(faces)
        self.hold = hold
        self.X, self.Y, self.Z = bool(X), bool(Y), bool(Z)
        self.normal = normal
        self.tangential = tangential
        self.shared_edge = shared_edge

    @classmethod
    def reset_counter(cls) -> None:
        cls._solid_support_counter = 1

    @classmethod
    def fixed(cls, faces: Union[int, Iterable[int]], **options: Any) -> "SolidSupport":
        """In every direction, as where the part is welded to something far stiffer."""
        return cls(faces, "Fixed", **options)

    @classmethod
    def sliding(cls, faces: Union[int, Iterable[int]], **options: Any) -> "SolidSupport":
        """Square to the face alone: it slides along itself, as on a smooth plate or a pin."""
        return cls(faces, "Sliding", **options)

    @classmethod
    def symmetry(cls, faces: Union[int, Iterable[int]], **options: Any) -> "SolidSupport":
        """A flat face in the plane of symmetry of a part that is drawn by half."""
        return cls(faces, "Symmetry", **options)

    @classmethod
    def axes(cls, faces: Union[int, Iterable[int]], axes: str, **options: Any) -> "SolidSupport":
        """Along global axes: ``"X"``, ``"XZ"``. With ``shared_edge=True`` it holds only the edge
        that ``faces`` share."""
        letters = axes.upper()
        if not letters or set(letters) - set("XYZ"):
            raise ValueError(f"axes takes letters of X, Y and Z; got {axes!r}.")
        return cls(faces, "Axes", **{axis: axis in letters for axis in "XYZ"}, **options)

    @classmethod
    def springs(
        cls, faces: Union[int, Iterable[int]], normal: float, tangential: float = 0.0, **options: Any
    ) -> "SolidSupport":
        """On springs, in force per area and per length: ``normal`` square to the face,
        ``tangential`` along it."""
        return cls(faces, "Springs", normal=normal, tangential=tangential, **options)

    def to_dict(self) -> Dict[str, Any]:
        hold: Dict[str, Any] = {"kind": self.hold}
        if self.hold == "Axes":
            hold.update(X=self.X, Y=self.Y, Z=self.Z)
        elif self.hold == "Springs":
            hold.update(normal=self.normal, tangential=self.tangential)
        return {"id": self.id, "faces": self.faces, "shared_edge": self.shared_edge, "hold": hold}

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "SolidSupport":
        hold = dict(data["hold"])
        return cls(
            data["faces"],
            hold.pop("kind"),
            shared_edge=data.get("shared_edge", False),
            id=data["id"],
            **hold,
        )
