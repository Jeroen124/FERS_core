from .._optional import require
from typing import Optional, Union, List, Tuple, TYPE_CHECKING
import numpy as np

from fers_core.supports.nodalsupport import NodalSupport

from ..nodes.node import Node
from ..members.memberhinge import MemberHinge
from ..members.enums import MemberType, normalize_member_type
from ..members.section import Section

if TYPE_CHECKING:
    import pyvista as pv

# The solver reads a member `weight` of 0 as "work it out from the section", and
# every saved file relies on that, so no weight at all goes out as this instead.
_WEIGHTLESS = 1e-12


class Member:
    """A line element between two nodes.

    ``weight`` is the member's mass on the SDK side, density·area·length, read
    by :meth:`LoadCase.apply_deadload_to_members`; pass it to replace the
    computed value. It is never sent to the solver, which works out self-weight
    and mass from the section.

    ``weight_override`` is what the solver uses instead: a self-weight per unit
    length in the model's force/length units, gravity included (N/m in an SI
    model). The solver applies it in place of density·area·g, and divided by g
    as the member's mass per length in modal and seismic analysis. Use it for a
    member that carries more than its section, such as cladding or a services
    run, or ``0.0`` for one that weighs nothing, such as a dummy link. ``None``,
    the default, leaves both to the section. Inertia about the member's own axis
    always comes from the section.

    A ``Cable`` always hangs under its section's weight and a ``Rigid`` member
    has none, whatever the override, so setting one there raises ``ValueError``
    (``0.0`` on a ``Rigid`` is accepted).

    ``pretension`` is the axial force, tension positive, that a ``Cable``,
    ``Tension`` or ``Compression`` member has before any load. A ``Tension``
    rod still goes slack where a load uses it up.
    """

    _member_counter = 1
    _all_members: List["Member"] = []

    def __init__(
        self,
        start_node: Node,
        end_node: Node,
        section: Optional[Section] = None,
        id: Optional[int] = None,
        start_hinge: Optional[MemberHinge] = None,
        end_hinge: Optional[MemberHinge] = None,
        classification: str = "",
        rotation_angle: float = 0.0,
        mirror: bool = False,
        weight: Optional[float] = None,
        chi: Optional[float] = None,
        reference_member: Optional["Member"] = None,
        reference_node: Optional["Node"] = None,
        member_type: Union[MemberType, str] = MemberType.NORMAL,
        start_offset: Optional[dict] = None,
        end_offset: Optional[dict] = None,
        pretension: Optional[float] = None,
        unstretched_length: Optional[float] = None,
        weight_override: Optional[float] = None,
    ):
        self.id = id or Member._member_counter
        if id is None:
            Member._member_counter += 1

        self.member_type: MemberType = normalize_member_type(member_type)

        # Enforce section rule: section may be None ONLY for Rigid
        if section is None and self.member_type is not MemberType.RIGID:
            raise ValueError(
                f"Section is required for member_type '{self.member_type.value}'. "
                f"It may be omitted only for 'Rigid' members."
            )

        self.start_node = start_node
        self.end_node = end_node
        self.section = section
        self.rotation_angle = float(rotation_angle)
        self.mirror = bool(mirror)
        self.start_hinge = start_hinge
        self.end_hinge = end_hinge
        self.classification = classification
        self.chi = chi
        self.reference_member = reference_member
        self.reference_node = reference_node
        self.start_offset = self._normalize_offset(start_offset)
        self.end_offset = self._normalize_offset(end_offset)
        self.pretension = float(pretension) if pretension is not None else None
        self.unstretched_length = float(unstretched_length) if unstretched_length is not None else None

        self.weight = float(weight) if weight is not None else self.weight()
        self.weight_override = weight_override

        # Keep registry if you use it elsewhere
        Member._all_members.append(self)

    @property
    def weight_override(self) -> Optional[float]:
        return self._weight_override

    @weight_override.setter
    def weight_override(self, value: Optional[float]):
        value = float(value) if value is not None else None
        self._refuse_ignored_override(value)
        self._weight_override = value

    def _refuse_ignored_override(self, value: Optional[float]):
        if value is None or (value == 0.0 and self.member_type is MemberType.RIGID):
            return
        if self.member_type is MemberType.CABLE:
            instead = "put the extra weight on its nodes, or change its material's density"
        elif self.member_type is MemberType.RIGID:
            instead = "put the weight on its nodes"
        else:
            return
        raise ValueError(
            f"weight_override is ignored by the solver on a {self.member_type.value} member "
            f"(member {self.id}): {instead}."
        )

    @staticmethod
    def _normalize_offset(offset):
        """Coerce an end-offset into a {X, Y, Z} dict (or None when absent/all-zero)."""
        if offset is None:
            return None
        if isinstance(offset, (tuple, list)):
            x, y, z = (list(offset) + [0.0, 0.0, 0.0])[:3]
        elif isinstance(offset, dict):
            # Accept the wire form (X/Y/Z) and lower-case for ergonomics.
            x = offset.get("X", offset.get("x"))
            y = offset.get("Y", offset.get("y"))
            z = offset.get("Z", offset.get("z"))
        else:
            raise TypeError(f"Member offset must be dict, tuple or None, got {type(offset).__name__}")

        # A missing axis is zero. Writing it as null made the solver refuse the
        # whole model: it reads each axis as a plain number.
        x, y, z = (float(v) if v is not None else 0.0 for v in (x, y, z))
        if x == y == z == 0.0:
            return None
        return {"X": x, "Y": y, "Z": z}

    @classmethod
    def reset_counter(cls):
        cls._member_counter = 1

    @staticmethod
    def find_members_with_node(node: Node):
        return [m for m in Member._all_members if m.start_node == node or m.end_node == node]

    @staticmethod
    def get_all_members():
        return Member._all_members

    @classmethod
    def get_member_by_id(cls, id: int):
        """
        Find a member by its ID.
        """
        for member in cls._all_members:
            if member.id == id:
                return member
        return None

    def EA(self) -> float:
        """
        Axial rigidity. Requires a section. Rigid members have no EA in the solver;
        calling this for a member without section is an error.
        """
        if self.section is None:
            raise ValueError("Cannot compute EA: section is None.")
        E = self.section.material.e_mod
        A = self.section.area
        return E * A

    def Ei_y(self) -> float:
        if self.section is None:
            raise ValueError("Cannot compute E*Iy: section is None.")
        E = self.section.material.e_mod
        I = self.section.i_y
        return E * I

    def Ei_z(self) -> float:
        if self.section is None:
            raise ValueError("Cannot compute E*Iz: section is None.")
        E = self.section.material.e_mod
        I = self.section.i_z
        return E * I

    def length(self) -> float:
        dx = self.end_node.X - self.start_node.X
        dy = self.end_node.Y - self.start_node.Y
        dz = self.end_node.Z - self.start_node.Z
        return float((dx**2 + dy**2 + dz**2) ** 0.5)

    def length_x(self) -> float:
        return float(abs(self.end_node.X - self.start_node.X))

    def weight(self) -> float:
        """
        Returns member self-weight based on density * area * length when a section exists.
        For rigid members without a section, returns 0.0.
        """
        if self.section is None:
            return 0.0
        length = self.length()
        if length and self.section.material.density and self.section.area:
            return float(self.section.material.density * self.section.area * length)
        return 0.0

    def weight_per_mm(self) -> float:
        if self.section is None:
            return 0.0
        return float(self.section.material.density * self.section.area)

    def to_dict(self):
        # Again here: member_type can change after the override was set.
        self._refuse_ignored_override(self.weight_override)
        return {
            "id": self.id,
            "start_node_id": self.start_node.id,
            "end_node_id": self.end_node.id,
            "start_offset": self.start_offset,
            "end_offset": self.end_offset,
            "section": self.section.id if self.section is not None else None,
            "rotation_angle": self.rotation_angle,
            "mirror": self.mirror,
            "start_hinge": self.start_hinge.id if self.start_hinge else None,
            "end_hinge": self.end_hinge.id if self.end_hinge else None,
            "classification": self.classification,
            # The solver reads `weight` as a force/length self-weight OVERRIDE and,
            # when it is 0, derives BOTH self-weight (density·area·g) and modal/seismic
            # mass (density·area) itself. `self.weight` here is the member MASS
            # (density·area·length) - used by the Python-side self-weight helper
            # (loadcase.py) - so emitting it on the wire would mis-scale modal mass
            # (by ~g/L_elem) and self-weight. Only `weight_override` goes there.
            "weight": 0.0 if self.weight_override is None else self.weight_override or _WEIGHTLESS,
            "chi": self.chi,
            "reference_member": self.reference_member.id if self.reference_member else None,
            "reference_node": self.reference_node.id if self.reference_node else None,
            "member_type": self.member_type.value,
            "pretension": self.pretension,
            "unstretched_length": self.unstretched_length,
        }

    @classmethod
    def from_dict(
        cls,
        data: dict,
        *,
        nodes_by_id: dict[int, Node],
        nodal_supports_by_id: dict[int, "NodalSupport"] | None = None,
        sections_by_id: dict[int, Section] | None = None,
        hinges_by_id: dict[int, MemberHinge] | None = None,
        members_by_id: dict[int, "Member"] | None = None,
    ) -> "Member":
        """
        Construct a Member from its dict representation.

        Handles:
        - start_node_id / end_node_id (resolved against nodes_by_id)
        - section as dict or id
        - start_hinge / end_hinge by id
        - member_type as enum or string
        - reference_member / reference_node by id
        Registers itself into members_by_id if provided.
        """

        members_by_id = members_by_id if members_by_id is not None else {}
        sections_by_id = sections_by_id if sections_by_id is not None else {}
        hinges_by_id = hinges_by_id if hinges_by_id is not None else {}

        member_id = data.get("id")

        # nodes (referenced by id)
        start_node = nodes_by_id[data["start_node_id"]]
        end_node = nodes_by_id[data["end_node_id"]]

        # section
        section = None
        section_data = data.get("section")
        if isinstance(section_data, dict):
            existing = sections_by_id.get(section_data.get("id"))
            if existing is None:
                section = Section.from_dict(section_data)
                sections_by_id[section.id] = section
            else:
                section = existing
        else:
            section_id = data.get("section_id") or section_data
            if section_id is not None:
                section = sections_by_id.get(section_id)

        # hinges
        start_hinge = None
        end_hinge = None

        start_hinge_id = data.get("start_hinge_id")
        if start_hinge_id is None and isinstance(data.get("start_hinge"), int):
            start_hinge_id = data["start_hinge"]
        if start_hinge_id is not None:
            start_hinge = hinges_by_id.get(start_hinge_id)

        end_hinge_id = data.get("end_hinge_id")
        if end_hinge_id is None and isinstance(data.get("end_hinge"), int):
            end_hinge_id = data["end_hinge"]
        if end_hinge_id is not None:
            end_hinge = hinges_by_id.get(end_hinge_id)

        # reference member
        reference_member = None
        ref_member_id = data.get("reference_member")
        if ref_member_id is not None and members_by_id is not None:
            reference_member = members_by_id.get(ref_member_id)

        # reference node
        reference_node = None
        ref_node = data.get("reference_node")
        if isinstance(ref_node, dict):
            reference_node = Node.get_or_create_from_dict(
                ref_node,
                nodes_by_id=nodes_by_id,
                nodal_supports_by_id=nodal_supports_by_id,
            )
        elif ref_node is not None:
            reference_node = nodes_by_id.get(ref_node)

        # build
        # The wire `weight` is the solver's per-length override, 0 meaning none;
        # `weight` on the SDK side is the member's mass and is computed again.
        member_type = normalize_member_type(data.get("member_type", MemberType.NORMAL))
        weight_override = float(data.get("weight") or 0.0) or None
        if weight_override == _WEIGHTLESS:
            weight_override = 0.0
        # Old files carry a weight on every member; the solver ignores it on these.
        if member_type is MemberType.CABLE or (member_type is MemberType.RIGID and weight_override):
            weight_override = None
        member = cls(
            start_node=start_node,
            end_node=end_node,
            section=section,
            id=member_id,
            start_hinge=start_hinge,
            end_hinge=end_hinge,
            classification=data.get("classification", ""),
            rotation_angle=float(data.get("rotation_angle", 0.0) or 0.0),
            mirror=bool(data.get("mirror", False)),
            weight_override=weight_override,
            chi=data.get("chi"),
            reference_member=reference_member,
            reference_node=reference_node,
            member_type=member_type,
            start_offset=data.get("start_offset"),
            end_offset=data.get("end_offset"),
            pretension=data.get("pretension"),
            unstretched_length=data.get("unstretched_length"),
        )

        if member_id is not None:
            members_by_id.setdefault(member_id, member)

        return member

    def local_coordinate_system(self):
        """
        Returns unit vectors (local_x, local_y, local_z) forming a right-handed local frame.
        local_x is along the member (start -> end).
        local_y and local_z are orthonormal and derived from a global reference direction.
        Applies rotation_angle (in degrees) as a roll about local_x (if non-zero).
        """
        dx = self.end_node.X - self.start_node.X
        dy = self.end_node.Y - self.start_node.Y
        dz = self.end_node.Z - self.start_node.Z
        length = float(np.sqrt(dx * dx + dy * dy + dz * dz))
        if length < 1e-12:
            raise ValueError("Start and end nodes are the same or too close to define a direction.")

        local_x = np.array([dx, dy, dz], dtype=float) / length

        reference_vector = np.array([0.0, 1.0, 0.0], dtype=float)
        cos_theta = float(np.dot(local_x, reference_vector))
        # Within ~0.81 deg of Y counts as vertical, as in the engine (member.rs): a near-vertical
        # chain with small imperfections must land on one branch, or its axes turn 90 deg apart.
        if abs(cos_theta) > 1.0 - 1e-4:
            reference_vector = np.array([0.0, 0.0, 1.0], dtype=float)

        local_z = np.cross(local_x, reference_vector)
        norm_z = float(np.linalg.norm(local_z))
        if norm_z < 1e-12:
            reference_vector = np.array([1.0, 0.0, 0.0], dtype=float)
            local_z = np.cross(local_x, reference_vector)
            norm_z = float(np.linalg.norm(local_z))
            if norm_z < 1e-12:
                raise ValueError("Cannot define a valid local_z axis.")
        local_z /= norm_z

        local_y = np.cross(local_z, local_x)
        norm_y = float(np.linalg.norm(local_y))
        if norm_y < 1e-12:
            raise ValueError("Cannot define a valid local_y axis.")
        local_y /= norm_y

        phi = np.radians(float(self.rotation_angle or 0.0))
        if abs(phi) > 0.0:
            c = np.cos(phi)
            s = np.sin(phi)
            y_rot = c * local_y + s * local_z
            z_rot = -s * local_y + c * local_z
            local_y, local_z = y_rot, z_rot

        return local_x, local_y, local_z

    def render(self, theme: str = "default") -> List[Tuple["pv.PolyData", str, int]]:
        """Render the member as PyVista meshes.

        This method returns a list of (mesh, color, line_width) tuples that
        represent the visual representation of this member.

        Args:
            theme: Color theme ('default', 'dark', etc.)

        Returns:
            List of (mesh, color, line_width) tuples for rendering
        """
        pv = require("pyvista", "plot")

        meshes = []

        # Determine member color based on type and theme
        if self.member_type == MemberType.RIGID:
            member_color = "red" if theme == "default" else "orange"
            line_width = 3
        elif self.member_type == MemberType.TENSION:
            member_color = "green" if theme == "default" else "lightgreen"
            line_width = 2
        elif self.member_type == MemberType.COMPRESSION:
            member_color = "purple" if theme == "default" else "violet"
            line_width = 2
        else:
            member_color = "black" if theme == "default" else "white"
            line_width = 2

        # Create a line for the member
        line = pv.Line(
            (self.start_node.X, self.start_node.Y, self.start_node.Z),
            (self.end_node.X, self.end_node.Y, self.end_node.Z),
        )
        meshes.append((line, member_color, line_width))

        # Add hinge indicators if present
        hinge_color = "blue" if theme == "default" else "cyan"
        hinge_size = self.length() * 0.05  # 5% of member length

        if self.start_hinge is not None:
            # Small circle at start to indicate hinge
            circle = pv.Circle(radius=hinge_size, resolution=16)
            # Position at start node
            circle.points[:, 0] += self.start_node.X
            circle.points[:, 1] += self.start_node.Y
            circle.points[:, 2] += self.start_node.Z
            meshes.append((circle, hinge_color, 2))

        if self.end_hinge is not None:
            # Small circle at end to indicate hinge
            circle = pv.Circle(radius=hinge_size, resolution=16)
            # Position at end node
            circle.points[:, 0] += self.end_node.X
            circle.points[:, 1] += self.end_node.Y
            circle.points[:, 2] += self.end_node.Z
            meshes.append((circle, hinge_color, 2))

        return meshes
