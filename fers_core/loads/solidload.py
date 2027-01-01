from __future__ import annotations

from typing import TYPE_CHECKING, Any, Dict, Iterable, List, Optional, Sequence, Tuple, Union

from fers_core.loads.loadcase import LoadCase
from fers_core.solids.faces import face_numbers

if TYPE_CHECKING:
    from fers_core.solids.solidbody import SolidBody

Vector = Tuple[float, float, float]


class SolidLoad:
    """A load on faces of a solid body: :meth:`pressure`, :meth:`force`, :meth:`moment` or
    :meth:`pin`. ``direction`` gives a direction only: its length does not count."""

    _solid_load_counter = 1

    def __init__(
        self,
        load_case: LoadCase,
        body: "SolidBody",
        faces: Union[int, Iterable[int]],
        kind: str,
        magnitude: float,
        *,
        direction: Optional[Sequence[float]] = None,
        at: Optional[Sequence[float]] = None,
        id: Optional[int] = None,
    ) -> None:
        if kind not in ("Pressure", "Force", "Moment", "Pin"):
            raise ValueError(f"Unknown solid load {kind!r}. Known: Pressure, Force, Moment, Pin.")
        if (direction is None) != (kind == "Pressure"):
            raise ValueError(
                "A Pressure acts square to the face; a Force, a Moment and a Pin need a direction."
            )
        if at is not None and kind != "Force":
            raise ValueError(f"Only a Force has a point where it acts (at), not a {kind}.")
        self.id = id or SolidLoad._solid_load_counter
        if id is None:
            SolidLoad._solid_load_counter += 1
        self.load_case = load_case
        self.solid_body_id = body if isinstance(body, int) else body.id
        self.faces: List[int] = face_numbers(faces)
        self.kind = kind
        self.magnitude = magnitude
        self.direction: Optional[Vector] = None if direction is None else tuple(float(d) for d in direction)
        self.at: Optional[Vector] = None if at is None else tuple(float(x) for x in at)
        load_case.add_solid_load(self)

    @classmethod
    def reset_counter(cls) -> None:
        cls._solid_load_counter = 1

    @classmethod
    def pressure(
        cls, load_case: LoadCase, body: "SolidBody", faces: Union[int, Iterable[int]], magnitude: float
    ) -> "SolidLoad":
        """Square to the faces everywhere, into the body where it is above zero. Force per area, in
        the model's force and length units."""
        return cls(load_case, body, faces, "Pressure", magnitude)

    @classmethod
    def force(
        cls,
        load_case: LoadCase,
        body: "SolidBody",
        faces: Union[int, Iterable[int]],
        magnitude: float,
        direction: Sequence[float],
        at: Optional[Sequence[float]] = None,
    ) -> "SolidLoad":
        """One force over the faces together, in the middle of their area or at the point ``at``."""
        return cls(load_case, body, faces, "Force", magnitude, direction=direction, at=at)

    @classmethod
    def moment(
        cls,
        load_case: LoadCase,
        body: "SolidBody",
        faces: Union[int, Iterable[int]],
        magnitude: float,
        direction: Sequence[float],
    ) -> "SolidLoad":
        """One moment about ``direction``, spread as over a stiff plate on the faces."""
        return cls(load_case, body, faces, "Moment", magnitude, direction=direction)

    @classmethod
    def pin(
        cls,
        load_case: LoadCase,
        body: "SolidBody",
        faces: Union[int, Iterable[int]],
        magnitude: float,
        direction: Sequence[float],
    ) -> "SolidLoad":
        """The force of a pin or a bolt on the wall of its hole: it presses on the half that it is
        pushed against, most in the middle."""
        return cls(load_case, body, faces, "Pin", magnitude, direction=direction)

    def to_dict(self) -> Dict[str, Any]:
        load: Dict[str, Any] = {"kind": self.kind, "magnitude": self.magnitude}
        if self.direction is not None:
            load["direction"] = self.direction
        if self.at is not None:
            load["at"] = self.at
        return {"id": self.id, "solid_body_id": self.solid_body_id, "faces": self.faces, "load": load}

    @classmethod
    def from_dict(cls, data: Dict[str, Any], *, load_case: LoadCase) -> "SolidLoad":
        load = data["load"]
        return cls(
            load_case,
            data["solid_body_id"],
            data["faces"],
            load["kind"],
            load["magnitude"],
            direction=load.get("direction"),
            at=load.get("at"),
            id=data["id"],
        )
