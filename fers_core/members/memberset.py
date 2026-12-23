from .._optional import lazy
import numpy as np

from ..members.member import Member
from ..members.bucklingrestraint import BucklingRestraint
from ..members.scissorhinge import ScissorHinge
from typing import Optional

plt = lazy("matplotlib.pyplot", "plot")


class MemberSet:
    """One physical beam: the ordered chain of collinear members that together
    form a single continuous structural member.

    The member objects are kept in-memory (``self.members``) so the helper
    methods can operate on them, but the set is serialized as a list of member
    ids (``member_ids``) referencing the top-level ``FERS.members`` list.

    ``scissor_hinge`` says how the beam connects to the members it crosses: it
    stays continuous and moves relative to them along and about the released
    axes (see :class:`ScissorHinge`). A member can belong to only one set that
    carries one. ``scissor_hinge_nodes`` limits it to some of the nodes where the
    beam meets another member, for a beam that turns on some of them and is
    joined to the rest; each must be such a node (``fers_calculations >=
    0.2.68``).
    """

    _member_set_counter = 1

    def __init__(
        self,
        members: Optional[list[Member]] = None,
        classification: Optional[str] = None,
        buckling_restraints: Optional[list[BucklingRestraint]] = None,
        id: Optional[int] = None,
        buckling_length_y: Optional[float] = None,
        buckling_length_z: Optional[float] = None,
        ltb_length: Optional[float] = None,
        buckling_length_t: Optional[float] = None,
        effective_length_factor_y: Optional[float] = None,
        effective_length_factor_z: Optional[float] = None,
        scissor_hinge: Optional[ScissorHinge] = None,
        scissor_hinge_nodes: Optional[list] = None,
    ):
        self.id = id or MemberSet._member_set_counter
        if id is None:
            MemberSet._member_set_counter += 1

        self.members_id = [member.id for member in members] if members else []
        self.members = members if members is not None else []
        self.buckling_restraints = buckling_restraints if buckling_restraints is not None else []
        self.classification = classification
        # Buckling-length control for the EN 1993-1-1 §6.3 checks. Precedence per
        # axis, as the solver applies it: an explicit length wins, then an
        # effective-length factor, then `buckling_restraints` spacing, then the
        # length of the set or, where the set is not one line, of the straight
        # run through each member. Note the factor multiplies the individual FE
        # member's length, so on a split chain prefer an explicit length or restraints.
        self.buckling_length_y = buckling_length_y
        self.buckling_length_z = buckling_length_z
        self.ltb_length = ltb_length
        self.buckling_length_t = buckling_length_t
        self.effective_length_factor_y = effective_length_factor_y
        self.effective_length_factor_z = effective_length_factor_z
        self.scissor_hinge = scissor_hinge
        # Nodes or node ids; written as ids.
        self.scissor_hinge_nodes = list(scissor_hinge_nodes) if scissor_hinge_nodes is not None else None

    @classmethod
    def reset_counter(cls):
        cls._member_set_counter = 1

    def to_dict(self):
        d = {
            "id": self.id,
            "classification": self.classification,
            "member_ids": self.members_id,
            "buckling_restraints": [br.to_dict() for br in self.buckling_restraints],
        }
        for key in (
            "buckling_length_y",
            "buckling_length_z",
            "ltb_length",
            "buckling_length_t",
            "effective_length_factor_y",
            "effective_length_factor_z",
        ):
            value = getattr(self, key)
            if value is not None:
                d[key] = value
        if self.scissor_hinge is not None:
            d["scissor_hinge"] = self.scissor_hinge.id
        if self.scissor_hinge_nodes is not None:
            d["scissor_hinge_nodes"] = [getattr(node, "id", node) for node in self.scissor_hinge_nodes]
        return d

    @classmethod
    def from_dict(
        cls,
        data: dict,
        *,
        members_by_id: dict[int, Member],
        scissor_hinges_by_id: Optional[dict[int, ScissorHinge]] = None,
    ) -> "MemberSet":
        members: list[Member] = []
        for mid in data.get("member_ids", []):
            mid = int(mid)
            try:
                members.append(members_by_id[mid])
            except KeyError:
                raise KeyError(f"Member with id={mid} not found when building MemberSet.")

        buckling_restraints = [BucklingRestraint.from_dict(br) for br in data.get("buckling_restraints", [])]

        scissor_hinge = None
        if data.get("scissor_hinge") is not None:
            hinge_id = int(data["scissor_hinge"])
            try:
                scissor_hinge = (scissor_hinges_by_id or {})[hinge_id]
            except KeyError:
                raise KeyError(f"ScissorHinge with id={hinge_id} not found when building MemberSet.")

        return cls(
            members=members,
            classification=data.get("classification"),
            buckling_restraints=buckling_restraints,
            id=data.get("id"),
            buckling_length_y=data.get("buckling_length_y"),
            buckling_length_z=data.get("buckling_length_z"),
            ltb_length=data.get("ltb_length"),
            buckling_length_t=data.get("buckling_length_t"),
            effective_length_factor_y=data.get("effective_length_factor_y"),
            effective_length_factor_z=data.get("effective_length_factor_z"),
            scissor_hinge=scissor_hinge,
            scissor_hinge_nodes=cls._nodes_of(members, data.get("scissor_hinge_nodes")),
        )

    @staticmethod
    def _nodes_of(members: list[Member], ids: Optional[list]) -> Optional[list]:
        """The set's own nodes for ``ids``, an id kept as is where none matches."""
        if ids is None:
            return None
        by_id = {}
        for member in members:
            for node in (member.start_node, member.end_node):
                by_id[node.id] = node
        return [by_id.get(int(node_id), int(node_id)) for node_id in ids]

    @staticmethod
    def find_member_sets_containing_member(id, all_member_sets):
        return [member_set for member_set in all_member_sets if id in member_set.members_id]

    @staticmethod
    def aggregate_properties(member_set, all_members):
        # Assuming all_members is a dictionary with member numbers as keys
        total_length = 0
        for id in member_set.members_id:
            member = all_members[id]
            total_length += Member.calculate_length(member)
        return {"total_length": total_length}

    def add_member(self, member: Member):
        """Add a single member to the MemberSet."""
        self.members.append(member)
        self.members_id.append(member.id)

    def plot(self, plane="yz", fig=None, ax=None, set_aspect=True, show_title=True, show_legend=True):
        """
        Plot the members in the MemberSet on the specified plane ('xy' or 'xz' or 'yz'),
        including nodes plotted as dots.
        """
        if fig is None or ax is None:
            fig, ax = plt.subplots()

        for member in self.members:
            start_node = member.start_node
            end_node = member.end_node

            if plane == "xy":
                primary_values = [start_node.X, end_node.X]
                secondary_values = [start_node.Y, end_node.Y]
                ax.set_xlabel("X Coordinate")
                ax.set_ylabel("Y Coordinate")
                ax.plot(start_node.X, start_node.Y, "o", color="red")
                ax.plot(end_node.X, end_node.Y, "o", color="red")

            elif plane == "xz":
                primary_values = [start_node.X, end_node.X]
                secondary_values = [start_node.Z, end_node.Z]
                ax.set_xlabel("X Coordinate")
                ax.set_ylabel("Z Coordinate")
                ax.plot(start_node.X, start_node.Z, "o", color="red")
                ax.plot(end_node.X, end_node.Z, "o", color="red")

            elif plane == "yz":
                primary_values = [start_node.Z, end_node.Z]
                secondary_values = [start_node.Y, end_node.Y]
                ax.set_xlabel("Z Coordinate")
                ax.set_ylabel("Y Coordinate")
                ax.plot(start_node.Z, start_node.Y, "o", color="red")
                ax.plot(end_node.Z, end_node.Y, "o", color="red")

            else:
                raise ValueError("Invalid plane specified. Use 'xy', 'xz' or 'yz'.")

            ax.plot(primary_values, secondary_values, label=f"Member {member.id}")

        if set_aspect:
            ax.set_aspect("equal", adjustable="box")
        if show_title:
            ax.set_title(f"Member Set: {self.id}")  # fixed
        if not show_legend:
            ax.legend_ = None
        else:
            ax.legend(loc="upper left", bbox_to_anchor=(1, 1))

        plt.tight_layout()

    def plot_nodes(self, plane="yz"):
        """
        Plot the members in the MemberSet on the specified plane ('xy', 'xz', or 'yz'),
        including nodes plotted as dots and displaying node numbers as floating text.
        """
        fig, ax = plt.subplots()

        for member in self.members:
            start_node = member.start_node
            end_node = member.end_node

            if plane == "xy":
                start_coords = (start_node.X, start_node.Y)
                end_coords = (end_node.X, end_node.Y)
                label_axis = ("X Coordinate", "Y Coordinate")
            elif plane == "xz":
                start_coords = (start_node.X, start_node.Z)
                end_coords = (end_node.X, end_node.Z)
                label_axis = ("X Coordinate", "Z Coordinate")
            elif plane == "yz":
                start_coords = (start_node.Y, start_node.Z)
                end_coords = (end_node.Y, end_node.Z)
                label_axis = ("Y Coordinate", "Z Coordinate")
            else:
                raise ValueError("Invalid plane specified. Use 'xy', 'xz' or 'yz'.")

            ax.plot(*start_coords, "o", color="red")
            ax.plot(*end_coords, "o", color="red")

            ax.plot(
                [start_coords[0], end_coords[0]],
                [start_coords[1], end_coords[1]],
                label=f"Member {member.id}",
            )

            ax.text(start_coords[0], start_coords[1], f"{start_node.id}", verticalalignment="bottom")
            ax.text(end_coords[0], end_coords[1], f"{end_node.id}", verticalalignment="bottom")

        ax.set_xlabel(label_axis[0])
        ax.set_ylabel(label_axis[1])
        ax.set_title(f"Member Set: {self.id}")  # fixed

        ax.legend(loc="upper left", bbox_to_anchor=(1, 1))
        plt.tight_layout()
        plt.show()

    def get_unique_sections(self, ids_only: bool = False):
        """
        Returns a list of unique sections used in the MemberSet, based on section id.
        Members without a section (e.g., rigid links) are ignored.
        """
        unique_sections = {}
        for member in self.members:
            section = getattr(member, "section", None)
            if section is None:
                continue
            unique_sections[section.id] = section

        if ids_only:
            return list(unique_sections.keys())
        return list(unique_sections.values())

    def get_unique_materials(self, ids_only: bool = False):
        """
        Returns a list of unique materials used in the MemberSet, based on material id.
        Members without a section (e.g., rigid links) are ignored.
        """
        unique_materials = {}
        for member in self.members:
            section = getattr(member, "section", None)
            if section is None:
                continue
            material = getattr(section, "material", None)
            if material is None:
                continue
            unique_materials[material.id] = material

        if ids_only:
            return list(unique_materials.keys())
        return list(unique_materials.values())

    def get_unique_memberhinges(self, ids_only=False):
        """
        Returns a list of unique hinges used in the MemberSet, based on hinge id.

        Parameters:
            ids_only (bool): If True, returns only the unique hinge IDs. If False, returns the hinge objects.
                           Defaults to False.

        Returns:
            list: List of unique hinge objects or hinge IDs.
        """
        unique_hinges = {}
        for member in self.members:
            if member.start_hinge:
                unique_hinges[member.start_hinge.id] = member.start_hinge
            if member.end_hinge:
                unique_hinges[member.end_hinge.id] = member.end_hinge

        if ids_only:
            return list(unique_hinges.keys())
        return list(unique_hinges.values())

    def get_longest_member(self):
        """
        Returns the longest member in the MemberSet.

        Returns:
            Member: The member with the longest length. Returns None if the MemberSet is empty.
        """
        if not self.members:
            return None

        longest_member = max(self.members, key=lambda member: member.length())
        return longest_member

    def get_minimal_Wy_el(self):
        """
        Returns the smallest elastic section modulus about local y (W_y).
        Ignores members without a section. Returns None if none available.
        """
        if not self.members:
            return None
        unique_sections = self.get_unique_sections()
        if not unique_sections:
            return None
        smallest_Wy_section = min(unique_sections, key=lambda section: section.W_y_el)
        return smallest_Wy_section.W_y_el

    def get_minimal_Wz_el(self):
        """
        Returns the smallest elastic section modulus about local z (W_z).
        Ignores members without a section. Returns None if none available.
        """
        if not self.members:
            return None
        unique_sections = self.get_unique_sections()
        if not unique_sections:
            return None
        smallest_Wz_section = min(unique_sections, key=lambda section: section.W_z_el)
        return smallest_Wz_section.W_z_el

    def get_minimal_Iy(self):
        """
        Returns the smallest second moment of area about local y (i_y).
        Ignores members without a section. Returns None if none available.
        """
        if not self.members:
            return None
        unique_sections = self.get_unique_sections()
        if not unique_sections:
            return None
        smallest_Iy_section = min(unique_sections, key=lambda section: section.i_y)
        return smallest_Iy_section.i_y

    def get_minimal_Iz(self):
        """
        Returns the smallest second moment of area about local z (i_z).
        Ignores members without a section. Returns None if none available.
        """
        if not self.members:
            return None
        unique_sections = self.get_unique_sections()
        if not unique_sections:
            return None
        smallest_Iz_section = min(unique_sections, key=lambda section: section.i_z)
        return smallest_Iz_section.i_z

    def get_minimal_yield_stress(self):
        """
        Returns the lowest yield stress among the materials used by members with a section.
        Returns None if no such materials exist.
        """
        if not self.members:
            return None
        unique_materials = self.get_unique_materials()
        if not unique_materials:
            return None
        lowest = min(unique_materials, key=lambda material: material.yield_stress)
        return lowest.yield_stress

    def get_first_member(self):
        """
        Returns the start node of the first member in the MemberSet.

        Returns:
            Node: The start node of the first member.
        """
        if self.members:
            return self.members[0]
        else:
            return None

    def get_last_member(self):
        """
        Returns the last member in the MemberSet.

        Returns:
            member: The last member in the MemberSet.
        """
        if self.members:
            return self.members[-1]
        else:
            return None

    def get_start_node_of_first_member(self):
        """
        Returns the start node of the first member in the MemberSet.

        Returns:
            Node: The start node of the first member.
        """
        if self.members:
            return self.members[0].start_node
        else:
            return None

    def get_end_node_of_last_member(self):
        """
        Returns the end node of the last member in the MemberSet.

        Returns:
            Node: The end node of the last member.
        """
        if self.members:
            return self.members[-1].end_node
        else:
            return None

    def find_members_by_first_node(self, node):
        """
        Finds all members whose start node matches the given node.

        Args:
            node (Node): The node to search for at the start of members.

        Returns:
            List[Member]: A list of members starting with the given node.
        """
        matching_members = []
        for member in self.members:
            if member.start_node == node:
                matching_members.append(member)
        return matching_members

    def length(self):
        start_node = self.get_start_node_of_first_member()
        end_node = self.get_end_node_of_last_member()

        dx = end_node.X - start_node.X
        dy = end_node.Y - start_node.Y
        dz = end_node.Z - start_node.Z
        return (dx**2 + dy**2 + dz**2) ** 0.5

    def get_all_nodes(self):
        """
        Returns a list of all unique nodes that are part of the MemberSet.

        Returns:
            list[Node]: A list of unique Node instances in the MemberSet.
        """
        unique_nodes = {}
        for member in self.members:
            unique_nodes[member.start_node.id] = member.start_node
            unique_nodes[member.end_node.id] = member.end_node

        return list(unique_nodes.values())

    def find_node_with_classification(self, classification):
        """
        Find the first node with the given classification.

        Args:
            classification (str): The classification to search for.

        Returns:
            Node: The first node with the specified classification, or None if no such node is found.
        """
        for node in self.get_all_nodes():
            if node.classification == classification:
                return node
        return None

    def get_highest_node(self):
        """
        Finds and returns the node with the highest y-coordinate.

        Returns:
            Node: Returns node with the highest y-coordinate.
        """
        highest_node = None

        for node in self.get_all_nodes():
            if highest_node is None or node.Y > highest_node.Y:
                highest_node = node

        return highest_node

    def rotate_nodes(self, axis, point, angle):
        """
        Rotate all nodes in the MemberSet around a specified axis and point.

        Args:
            axis (tuple): The axis of rotation as a 3-tuple (x, y, z).
            point (tuple): The point around which to rotate as a 3-tuple (x, y, z).
            angle (float): The rotation angle in degrees.
        """
        axis_sum = sum(axis)
        direction_multiplier = -1 if axis_sum < 0 else 1
        angle_rad = np.radians(angle) * direction_multiplier

        for node in self.get_all_nodes():
            rel_x, rel_y, rel_z = node.X - point[0], node.Y - point[1], node.Z - point[2]
            if abs(axis[0]) == 1:  # Rotation about the X-axis
                new_y = rel_y * np.cos(angle_rad) - rel_z * np.sin(angle_rad)
                new_z = rel_y * np.sin(angle_rad) + rel_z * np.cos(angle_rad)
                node.Y, node.Z = new_y + point[1], new_z + point[2]
            elif abs(axis[1]) == 1:  # Rotation about the Y-axis
                new_x = rel_z * np.sin(angle_rad) + rel_x * np.cos(angle_rad)
                new_z = rel_z * np.cos(angle_rad) - rel_x * np.sin(angle_rad)
                node.X, node.Z = new_x + point[0], new_z + point[2]
            elif abs(axis[2]) == 1:  # Rotation about the Z-axis
                new_x = rel_x * np.cos(angle_rad) - rel_y * np.sin(angle_rad)
                new_y = rel_x * np.sin(angle_rad) + rel_y * np.cos(angle_rad)
                node.X, node.Y = new_x + point[0], new_y + point[1]
            else:
                raise ValueError("Invalid axis specified. Axis must be along X, Y, or Z.")
