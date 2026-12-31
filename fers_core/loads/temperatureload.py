from __future__ import annotations

from typing import TYPE_CHECKING, Any, Dict, Optional, Union

from fers_core.loads.loadcase import LoadCase
from fers_core.members.member import Member
from fers_core.members.memberset import MemberSet

if TYPE_CHECKING:
    from fers_core.solids.solidbody import SolidBody


class TemperatureLoad:
    """A change of temperature from the one the structure was built at.

    What is free to expand or bend takes no force from it; what is held back does. It
    acts on one of ``member``, ``member_set``, ``surface_id``, ``plate_element_id`` and
    ``solid_body``, or on everything with ``whole_model=True``. Loads on the same member
    add up.

    ``delta_t`` is the change over the whole section; negative is cooling. ``delta_t_y``
    and ``delta_t_z`` are the temperature of the face at local +y (+z) minus that of the
    face at -y (-z), over the section's outer size (``h`` or ``b``). A plate takes
    ``delta_t_z``, over its thickness. All are in the degrees of
    ``UnitSettings.temperature_unit``, and every material a load reaches needs its
    ``thermal_expansion``: the ``MaterialLibrary`` presets have one.

    ``delta_t_formula`` is for solid bodies: the change from place to place, of ``X``, ``Y``
    and ``Z`` in the model's length unit, such as ``"40 * Z / 0.2"``. It adds to ``delta_t``.
    """

    _temperature_load_counter = 1

    @classmethod
    def reset_counter(cls) -> None:
        cls._temperature_load_counter = 1

    def __init__(
        self,
        load_case: LoadCase,
        delta_t: float = 0.0,
        delta_t_y: float = 0.0,
        delta_t_z: float = 0.0,
        member: Optional[Member] = None,
        member_set: Optional[MemberSet] = None,
        surface_id: Optional[int] = None,
        plate_element_id: Optional[int] = None,
        whole_model: bool = False,
        id: Optional[int] = None,
        solid_body: Union[SolidBody, int, None] = None,
        delta_t_formula: Optional[str] = None,
    ) -> None:
        given = [t for t in (member, member_set, surface_id, plate_element_id, solid_body) if t is not None]
        if len(given) + bool(whole_model) != 1:
            raise ValueError(
                "TemperatureLoad takes one of member, member_set, surface_id, plate_element_id and "
                "solid_body, or whole_model=True."
            )
        self.id = id or TemperatureLoad._temperature_load_counter
        if id is None:
            TemperatureLoad._temperature_load_counter += 1

        self.load_case = load_case
        self.delta_t = delta_t
        self.delta_t_y = delta_t_y
        self.delta_t_z = delta_t_z
        self.member = member
        self.member_set = member_set
        self.surface_id = surface_id
        self.plate_element_id = plate_element_id
        self.solid_body_id = getattr(solid_body, "id", solid_body)
        self.delta_t_formula = delta_t_formula

        self.load_case.add_temperature_load(self)

    def label(self, factor: float = 1.0, degree: str = "°C") -> str:
        changes = (("ΔT", self.delta_t), ("ΔTy", self.delta_t_y), ("ΔTz", self.delta_t_z))
        return ", ".join(f"{name} {factor * value:+.3g} {degree}" for name, value in changes if value)

    def _target(self) -> Dict[str, Any]:
        if self.member is not None:
            return {"kind": "Member", "member_id": self.member.id}
        if self.member_set is not None:
            return {"kind": "MemberSet", "member_set_id": self.member_set.id}
        if self.surface_id is not None:
            return {"kind": "Surface", "surface_id": self.surface_id}
        if self.plate_element_id is not None:
            return {"kind": "Element", "plate_element_id": self.plate_element_id}
        if self.solid_body_id is not None:
            return {"kind": "SolidBody", "solid_body_id": self.solid_body_id}
        return {"kind": "Model"}

    def to_dict(self) -> Dict[str, Any]:
        data = {
            "id": self.id,
            "target": self._target(),
            "delta_t": self.delta_t,
            "delta_t_y": self.delta_t_y,
            "delta_t_z": self.delta_t_z,
        }
        if self.delta_t_formula is not None:
            data["delta_t_formula"] = self.delta_t_formula
        return data

    @classmethod
    def from_dict(
        cls,
        data: Dict[str, Any],
        *,
        members: Dict[int, Member],
        member_sets: Dict[int, MemberSet],
        load_case: LoadCase,
    ) -> "TemperatureLoad":
        target = data["target"]
        kind = target["kind"]
        on: Dict[str, Any]
        if kind == "Member":
            on = {"member": members[target["member_id"]]}
        elif kind == "MemberSet":
            on = {"member_set": member_sets[target["member_set_id"]]}
        elif kind == "Surface":
            on = {"surface_id": target["surface_id"]}
        elif kind == "Element":
            on = {"plate_element_id": target["plate_element_id"]}
        elif kind == "SolidBody":
            on = {"solid_body": target["solid_body_id"]}
        elif kind == "Model":
            on = {"whole_model": True}
        else:
            raise ValueError(f"TemperatureLoad.from_dict: unknown target kind {kind!r}.")
        load_id = data.get("id")
        load = cls(
            load_case,
            delta_t=data.get("delta_t", 0.0),
            delta_t_y=data.get("delta_t_y", 0.0),
            delta_t_z=data.get("delta_t_z", 0.0),
            delta_t_formula=data.get("delta_t_formula"),
            id=load_id,
            **on,
        )
        if load_id is not None and load_id >= cls._temperature_load_counter:
            cls._temperature_load_counter = load_id + 1
        return load
