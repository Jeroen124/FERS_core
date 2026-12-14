from typing import Dict, Any, Optional, Tuple

from fers_core.loads.loadcase import LoadCase
from fers_core.loads.distributedload import load_offset
from fers_core.members.member import Member


class MemberPointLoad:
    """
    Represents a concentrated point force applied along a member at a fractional position.

    Attributes:
        id (int): Unique identifier for the load.
        member (Member): The member on which the load is applied.
        load_case (LoadCase): The load case to which this load belongs.
        magnitude (float): The magnitude of the force.
        direction (Tuple[float, float, float]): Load direction unit vector.
        position (float): Fractional position along the member (0.0 = start, 1.0 = end).
        axes (str): Coordinate axes for the direction: "global" or "local".
        offset (Tuple[float, float] | None): ``(y, z)`` from the member's axis along its local axes, as on a
            ``DistributedLoad``.
    """

    _member_point_load_counter = 1

    @classmethod
    def reset_counter(cls) -> None:
        cls._member_point_load_counter = 1

    def __init__(
        self,
        member: Member,
        load_case: LoadCase,
        magnitude: float = 0.0,
        direction: Tuple[float, float, float] = (0, -1, 0),
        position: float = 0.5,
        axes: str = "global",
        id: Optional[int] = None,
        offset: Optional[Tuple[float, float]] = None,
    ) -> None:
        if not (0.0 <= position <= 1.0):
            raise ValueError(f"position must be between 0 and 1: got {position}")

        self.id = id or MemberPointLoad._member_point_load_counter
        if id is None:
            MemberPointLoad._member_point_load_counter += 1

        self.member = member
        self.load_case = load_case
        self.magnitude = magnitude
        self.direction = direction
        self.position = position
        self.axes = axes
        self.offset = load_offset(offset)

        self.load_case.add_member_point_load(self)

    def to_dict(self) -> Dict[str, Any]:
        data = {
            "id": self.id,
            "member": self.member.id,
            "magnitude": self.magnitude,
            "direction": self.direction,
            "position": self.position,
            "axes": self.axes,
        }
        if self.offset is not None:
            data["offset"] = list(self.offset)
        return data

    @classmethod
    def from_dict(
        cls,
        data: Dict[str, Any],
        *,
        members: Dict[int, "Member"],
        load_case: "LoadCase",
    ) -> "MemberPointLoad":
        member_id = data.get("member") or data.get("member_id")
        if member_id is None:
            raise ValueError("MemberPointLoad.from_dict: 'member' (id) is required.")
        member = members.get(member_id)
        if member is None:
            raise KeyError(f"MemberPointLoad.from_dict: Member with id={member_id} not found.")

        magnitude = data.get("magnitude", 0.0)
        direction = tuple(data.get("direction", (0.0, -1.0, 0.0)))
        position = data.get("position", 0.5)
        axes = data.get("axes", "global")
        load_id = data.get("id")

        obj = cls(
            member=member,
            load_case=load_case,
            magnitude=magnitude,
            direction=direction,
            position=position,
            axes=axes,
            id=load_id,
            offset=data.get("offset"),
        )

        if load_id is not None and load_id >= cls._member_point_load_counter:
            cls._member_point_load_counter = load_id + 1

        return obj
