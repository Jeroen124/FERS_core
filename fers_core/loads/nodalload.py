from typing import Dict, Any

from fers_core.loads.loadcase import LoadCase
from fers_core.loads.nodalmoment import NodalMoment
from fers_core.nodes.node import Node


def _load_kind(load_type) -> str:
    kind = getattr(load_type, "value", load_type)
    if kind not in ("force", "moment"):
        raise ValueError(f"NodalLoad: load_type must be 'force' or 'moment', not {load_type!r}.")
    return kind


class NodalLoad:
    _nodal_load_counter = 1

    # Defaults, because copy and pickle call __new__ without arguments.
    def __new__(cls, node=None, load_case=None, magnitude=0.0, direction=None, load_type="force"):
        # Older engines apply every nodal_loads entry as a force, whatever its load_type.
        if _load_kind(load_type) == "moment":
            return NodalMoment(node=node, load_case=load_case, magnitude=magnitude, direction=direction)
        return super().__new__(cls)

    def __init__(self, node, load_case, magnitude: float, direction: tuple, load_type: str = "force"):
        """
        Initialize a nodal load.

        Args:
            node (Node): The node the load is applied to.
            load_case (LoadCase): The load case this load belongs to.
            magnitude (float): The magnitude of the load.
            direction (tuple): The direction of the load in global reference frame as a tuple (X, Y, Z).
            load_type (str, optional): 'force' (the default), or 'moment', which returns a NodalMoment.
        """
        self.id = NodalLoad._nodal_load_counter
        NodalLoad._nodal_load_counter += 1
        self.node = node
        self.load_case = load_case
        self.magnitude = magnitude
        self.direction = direction
        self.load_type = _load_kind(load_type)

        # Automatically add this nodal load to the load case upon creation
        self.load_case.add_nodal_load(self)

    @classmethod
    def reset_counter(cls):
        cls._nodal_load_counter = 1

    def to_dict(self):
        return {
            "id": self.id,
            "node": self.node.id,
            "magnitude": self.magnitude,
            "direction": self.direction,
            "load_type": self.load_type,
        }

    @classmethod
    def from_dict(
        cls,
        data: Dict[str, Any],
        *,
        nodes: Dict[int, "Node"],
        load_case: "LoadCase",
    ) -> "NodalLoad":
        node_id = data.get("node") or data.get("node_id")
        if node_id is None:
            raise ValueError("NodalLoad.from_dict: 'node' (id) is required.")
        node = nodes.get(node_id)
        if node is None:
            raise KeyError(f"NodalLoad.from_dict: Node with id={node_id} not found.")

        magnitude = data.get("magnitude", 0.0)
        direction = tuple(data.get("direction", (0.0, 0.0, 0.0)))
        load_type = data.get("load_type", "force")
        if _load_kind(load_type) == "moment":
            return NodalMoment.from_dict(data, nodes=nodes, load_case=load_case)

        obj = cls(
            node=node, load_case=load_case, magnitude=magnitude, direction=direction, load_type=load_type
        )

        load_id = data.get("id")
        if load_id is not None:
            obj.id = load_id
            if load_id >= cls._nodal_load_counter:
                cls._nodal_load_counter = load_id + 1

        return obj
