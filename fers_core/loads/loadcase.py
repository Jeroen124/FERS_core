from typing import Optional, Dict, Any
from fers_core.nodes.node import Node
from fers_core.members.member import Member
from fers_core.loads.asce7 import ACTION_TYPES

# EN 1995-1-1 Table 2.1, longest first. The timber check takes k_mod from the
# shortest in a combination; a case without one counts as permanent there.
LOAD_DURATIONS = ("Permanent", "LongTerm", "MediumTerm", "ShortTerm", "Instantaneous")


class LoadCase:
    _load_case_counter = 1
    _all_load_cases = []

    def __init__(
        self,
        name: Optional[str] = None,
        id: Optional[int] = None,
        nodal_loads: Optional[list] = None,
        nodal_moments: Optional[list] = None,
        distributed_loads: Optional[list] = None,
        surface_loads: Optional[list] = None,
        member_point_loads: Optional[list] = None,
        member_point_moments: Optional[list] = None,
        plate_pressures: Optional[list] = None,
        load_duration: Optional[str] = None,
        psi_2: Optional[float] = None,
        action: Optional[str] = None,
        temperature_loads: Optional[list] = None,
        solid_loads: Optional[list] = None,
    ):
        """``load_duration`` (one of ``LOAD_DURATIONS``) and ``psi_2``, the EN 1990
        quasi-permanent factor, are what the EN 1995 timber check reads: k_mod and
        creep. Omitted, a case counts as permanent and creeps whole. The EN 1992 and
        ACI 318 concrete checks read ``psi_2`` too, for the loads that stay. ``action``
        (one of ``ACTION_TYPES``) is what a generator of combinations reads: ASCE 7's D,
        L, L_r, S, R, W, E and T; the ACI 318 check tells dead from live loads by it."""
        if load_duration is not None:
            match = next((d for d in LOAD_DURATIONS if d.lower() == str(load_duration).lower()), None)
            if match is None:
                raise ValueError(
                    f"Unknown load_duration '{load_duration}'. Known: {', '.join(LOAD_DURATIONS)}."
                )
            load_duration = match
        if psi_2 is not None and not 0.0 <= psi_2 <= 1.0:
            raise ValueError(f"psi_2 must be 0 to 1; got {psi_2}.")
        if action is not None:
            match = next((a for a in ACTION_TYPES if a.lower() == str(action).lower()), None)
            if match is None:
                raise ValueError(f"Unknown action '{action}'. Known: {', '.join(ACTION_TYPES)}.")
            action = match
        self.action = action
        self.load_duration = load_duration
        self.psi_2 = psi_2
        self.id = id or LoadCase._load_case_counter
        if id is None:
            LoadCase._load_case_counter += 1
        if name is None:
            self.name = f"Loadcase {self.id}"
        else:
            self.name = name

        self.nodal_loads = nodal_loads if nodal_loads is not None else []
        self.nodal_moments = nodal_moments if nodal_moments is not None else []
        self.distributed_loads = distributed_loads if distributed_loads is not None else []
        self.surface_loads = surface_loads if surface_loads is not None else []
        self.member_point_loads = member_point_loads if member_point_loads is not None else []
        self.member_point_moments = member_point_moments if member_point_moments is not None else []
        self.plate_pressures = plate_pressures if plate_pressures is not None else []
        self.temperature_loads = temperature_loads if temperature_loads is not None else []
        self.solid_loads = solid_loads if solid_loads is not None else []

        LoadCase._all_load_cases.append(self)

    def add_nodal_load(self, nodal_load):
        self.nodal_loads.append(nodal_load)

    def add_nodal_moment(self, nodal_load):
        self.nodal_moments.append(nodal_load)

    def add_distributed_load(self, distributed_loads):
        self.distributed_loads.append(distributed_loads)

    def add_surface_load(self, surface_load):
        self.surface_loads.append(surface_load)

    def add_member_point_load(self, member_point_load):
        self.member_point_loads.append(member_point_load)

    def add_member_point_moment(self, member_point_moment):
        self.member_point_moments.append(member_point_moment)

    def add_plate_pressure(self, plate_pressure):
        self.plate_pressures.append(plate_pressure)

    def add_temperature_load(self, temperature_load):
        self.temperature_loads.append(temperature_load)

    def add_solid_load(self, solid_load):
        self.solid_loads.append(solid_load)

    def has_loads(self) -> bool:
        return any(
            (
                self.nodal_loads,
                self.nodal_moments,
                self.distributed_loads,
                self.surface_loads,
                self.member_point_loads,
                self.member_point_moments,
                self.plate_pressures,
                self.temperature_loads,
                self.solid_loads,
            )
        )

    @classmethod
    def reset_counter(cls):
        cls._load_case_counter = 1

    @classmethod
    def names(cls):
        return [lc.name for lc in cls._all_load_cases]

    @classmethod
    def get_all_load_cases(cls):
        return cls._all_load_cases

    @classmethod
    def get_by_name(cls, name: str):
        for load_case in cls._all_load_cases:
            if load_case.name == name:
                return load_case
        return None

    def to_dict(self):
        data = {
            "id": self.id,
            "name": self.name,
            "nodal_loads": [nl.to_dict() for nl in self.nodal_loads],
            "nodal_moments": [nm.to_dict() for nm in self.nodal_moments],
            "distributed_loads": [dl.to_dict() for dl in self.distributed_loads],
            "surface_loads": [sl.to_dict() for sl in self.surface_loads],
            "member_point_loads": [mpl.to_dict() for mpl in self.member_point_loads],
            "member_point_moments": [mpm.to_dict() for mpm in self.member_point_moments],
            "plate_pressures": [pp.to_dict() for pp in self.plate_pressures],
        }
        if self.temperature_loads:
            data["temperature_loads"] = [tl.to_dict() for tl in self.temperature_loads]
        if self.solid_loads:
            data["solid_loads"] = [sl.to_dict() for sl in self.solid_loads]
        if self.load_duration is not None:
            data["load_duration"] = self.load_duration
        if self.psi_2 is not None:
            data["psi_2"] = self.psi_2
        if self.action is not None:
            data["action"] = self.action
        return data

    @classmethod
    def from_dict(
        cls,
        data: Dict[str, Any],
        *,
        nodes: Optional[Dict[int, "Node"]] = None,
        members: Optional[Dict[int, "Member"]] = None,
        member_sets: Optional[Dict[int, Any]] = None,
    ) -> "LoadCase":
        """
        Rebuild a LoadCase from its dict representation.

        Expected structure (from to_dict()):
        {
            "id": int,
            "name": str,
            "nodal_loads": [ ... ],
            "nodal_moments": [ ... ],
            "distributed_loads": [ ... ],
            "surface_loads": [ ... ],
            "sway_imperfections": [ids or dicts],
            "translation_imperfections": [ids or dicts],
        }

        'nodes', 'members' and 'member_sets' are lookup dicts (id -> instance) provided by
        FERS.from_dict.
        """
        from ..loads.nodalload import NodalLoad

        try:
            from ..loads.nodalmoment import NodalMoment
        except ImportError:  # if you don't have a separate class
            NodalMoment = NodalLoad  # type: ignore
        from ..loads.distributedload import DistributedLoad
        from ..loads.surfaceload import SurfaceLoad
        from ..loads.memberpointload import MemberPointLoad
        from ..loads.memberpointmoment import MemberPointMoment
        from ..loads.platepressure import PlatePressure
        from ..loads.solidload import SolidLoad
        from ..loads.temperatureload import TemperatureLoad

        nodes = nodes or {}
        members = members or {}

        lc_id = data.get("id")
        name = data.get("name")

        # Create the base LoadCase (this also registers it in _all_load_cases)
        load_case = cls(
            name=name,
            id=lc_id,
            nodal_loads=[],
            nodal_moments=[],
            distributed_loads=[],
            surface_loads=[],
            load_duration=data.get("load_duration"),
            psi_2=data.get("psi_2"),
            action=data.get("action"),
        )

        # Ensure counter stays ahead of any explicit id
        if lc_id is not None and lc_id >= cls._load_case_counter:
            cls._load_case_counter = lc_id + 1

        # Nodal loads
        for nl_data in data.get("nodal_loads", []):
            NodalLoad.from_dict(nl_data, nodes=nodes, load_case=load_case)

        # Nodal moments
        for nm_data in data.get("nodal_moments", []):
            if isinstance(nm_data, dict):
                NodalMoment.from_dict(nm_data, nodes=nodes, load_case=load_case)

        # Distributed loads
        for dl_data in data.get("distributed_loads", []):
            if isinstance(dl_data, dict):
                if hasattr(DistributedLoad, "from_dict"):
                    DistributedLoad.from_dict(dl_data, members=members, load_case=load_case)
                else:
                    member_id = dl_data.get("member_id") or dl_data.get("member")
                    member = members.get(member_id)
                    kwargs = {
                        k: v
                        for k, v in dl_data.items()
                        if k not in {"id", "member", "member_id", "load_case"}
                    }
                    DistributedLoad(member=member, load_case=load_case, **kwargs)

        # Surface loads
        for sl_data in data.get("surface_loads", []):
            if isinstance(sl_data, dict):
                SurfaceLoad.from_dict(sl_data, load_case=load_case)

        # Member point loads
        for mpl_data in data.get("member_point_loads") or []:
            if isinstance(mpl_data, dict):
                MemberPointLoad.from_dict(mpl_data, members=members, load_case=load_case)

        # Member point moments
        for mpm_data in data.get("member_point_moments") or []:
            if isinstance(mpm_data, dict):
                MemberPointMoment.from_dict(mpm_data, members=members, load_case=load_case)

        # Plate pressures
        for pp_data in data.get("plate_pressures") or []:
            if isinstance(pp_data, dict):
                PlatePressure.from_dict(pp_data, load_case=load_case)

        for tl_data in data.get("temperature_loads") or []:
            TemperatureLoad.from_dict(
                tl_data, members=members, member_sets=member_sets or {}, load_case=load_case
            )

        for sl_data in data.get("solid_loads") or []:
            SolidLoad.from_dict(sl_data, load_case=load_case)

        # Imperfections are modeled via ImperfectionCase (analysis.imperfection_cases),
        # not on the load case - see imperfections/imperfectioncase.py.

        return load_case

    @staticmethod
    def apply_deadload_to_members(members, load_case, direction):
        """
        Add each member's own weight to ``load_case``, as a uniform load along it.

        The load per unit length is g = 9.81 m/s² times the member's mass per
        unit length, ``member.weight / member.length()``: density·area·g when
        ``weight`` is the mass the SDK computed, or a total mass you gave the
        member, spread evenly over it.

        That is in the model's force per unit length when density is in
        kilograms per cubic length unit and forces are in newtons: kg/m³ in a
        metre model gives N/m, kg/mm³ in a millimetre model N/mm. It is not with
        density in kg/m³ in a millimetre model, or with forces in kN. There, let
        the solver add the self-weight (``AnalysisOptions(enable_self_weight=True)``),
        which converts the units itself.

        Args:
            members (list[Member]): The members to load.
            load_case (LoadCase): The load case the loads are added to.
            direction: The upward global axis, as a vector such as ``(0, 1, 0)``
                or the letter ``"X"``, ``"Y"`` or ``"Z"``. The load's magnitude is
                negative, so it acts the other way: ``"Y"`` loads along -Y.

        Returns:
            list[DistributedLoad]: The loads added, one per member.
        """
        from ..loads.distributedload import DistributedLoad

        if isinstance(direction, str):
            axes = {"X": (1.0, 0.0, 0.0), "Y": (0.0, 1.0, 0.0), "Z": (0.0, 0.0, 1.0)}
            try:
                direction = axes[direction.strip().upper()]
            except KeyError:
                raise ValueError(f"direction must be a vector or one of X, Y, Z; got {direction!r}") from None

        loads = []
        for member in members:
            # `weight` is the member's whole mass: spread it over the length.
            mass_per_length = member.weight / member.length() if member.weight else 0.0
            loads.append(
                DistributedLoad(
                    member=member,
                    load_case=load_case,
                    magnitude=-9.81 * mass_per_length,
                    direction=direction,
                    start_frac=0,
                    end_frac=1,
                )
            )
        return loads

    @staticmethod
    def apply_load_to_members_with_classification(
        members, classification, load_case, magnitude, direction, start_frac=0, end_frac=1
    ):
        """
        Apply a distributed load to members that match the given type.

        Args:
            members (list): The list of members to search through.
            type (str): The type to search for in member.
            load_case (LoadCase): The load case to which the load belongs.
            magnitude (float): The magnitude of the load per unit length.
            direction (str): The direction of the load ('Y' for vertical loads, etc.).
            start_frac (float): The relative start position of the load along the member (0 = start, 1 = end).
            end_frac (float): The relative end position of the load along the member (0 = start, 1 = end).
        """
        from ..loads.distributedload import DistributedLoad

        for member in members:
            if member.classification == classification:
                DistributedLoad(
                    member=member,
                    load_case=load_case,
                    magnitude=magnitude,
                    direction=direction,
                    start_frac=start_frac,
                    end_frac=end_frac,
                )
