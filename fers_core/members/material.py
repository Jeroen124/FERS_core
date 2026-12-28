from typing import Optional

from ..settings.units_settings import PRESSURE_TO_PA, pressure_symbol

# The engine's `Material.family`. An EN 1993 steel check reports a member of
# any other family as NotChecked.
MATERIAL_FAMILIES = ("Steel", "Aluminium", "Concrete", "Timber", "Other")

# Without a family the engine reads this E/G band as timber (C24: 16, steel 2.6).
# Narrow on purpose: a steel whose G was cut to free its torsion stays steel.
TIMBER_E_OVER_G = (8.0, 40.0)


def is_steel_like(material: "Material") -> bool:
    """The engine's `Material::is_steel_like`: whether its EN 1993 check reads this material."""
    if material.family is not None:
        return material.family == "Steel"
    if material.timber is not None or material.concrete is not None:
        return False
    low, high = TIMBER_E_OVER_G
    return not (low <= material.e_mod / material.g_mod < high)


def is_concrete_like(material: "Material") -> bool:
    """The engine's `Material::is_concrete_like`: whether its concrete checks read this material."""
    if material.family is not None:
        return material.family == "Concrete"
    return material.concrete is not None


class OrthotropicPlateMaterial:
    """Optional orthotropic plate properties in the plate's local axes."""

    def __init__(
        self,
        e_x: float,
        e_y: float,
        g_xy: float,
        nu_xy: float,
        g_xz: Optional[float] = None,
        g_yz: Optional[float] = None,
    ):
        self.e_x = e_x
        self.e_y = e_y
        self.g_xy = g_xy
        self.nu_xy = nu_xy
        self.g_xz = g_xz
        self.g_yz = g_yz

    def to_dict(self) -> dict:
        data = {
            "e_x": self.e_x,
            "e_y": self.e_y,
            "g_xy": self.g_xy,
            "nu_xy": self.nu_xy,
        }
        if self.g_xz is not None:
            data["g_xz"] = self.g_xz
        if self.g_yz is not None:
            data["g_yz"] = self.g_yz
        return data

    @classmethod
    def from_dict(cls, data: Optional[dict]) -> Optional["OrthotropicPlateMaterial"]:
        if data is None:
            return None
        return cls(
            e_x=data["e_x"],
            e_y=data["e_y"],
            g_xy=data["g_xy"],
            nu_xy=data["nu_xy"],
            g_xz=data.get("g_xz"),
            g_yz=data.get("g_yz"),
        )


TIMBER_PRODUCTS = ("SolidSoftwood", "SolidHardwood", "Glulam")
_TIMBER_VALUES = ("f_m_k", "f_t_0_k", "f_c_0_k", "f_v_k", "e_0_05", "g_0_05", "rho_k")


class TimberProperties:
    """What the engine's EN 1995-1-1 check reads of a timber material.

    A strength class ("C24", "D30", "GL24h", "GL30c") gives every value from
    EN 338:2016 or EN 14080:2013; a value given here replaces the table's. Values
    are characteristic, in Pa (``rho_k`` in kg/m3). ``product`` follows from the
    class when omitted.
    """

    def __init__(
        self,
        strength_class: Optional[str] = None,
        product: Optional[str] = None,
        f_m_k: Optional[float] = None,
        f_t_0_k: Optional[float] = None,
        f_c_0_k: Optional[float] = None,
        f_v_k: Optional[float] = None,
        e_0_05: Optional[float] = None,
        g_0_05: Optional[float] = None,
        rho_k: Optional[float] = None,
    ):
        if product is not None and product not in TIMBER_PRODUCTS:
            raise ValueError(f"Unknown timber product '{product}'. Known: {', '.join(TIMBER_PRODUCTS)}.")
        self.strength_class = strength_class
        self.product = product
        self.f_m_k = f_m_k
        self.f_t_0_k = f_t_0_k
        self.f_c_0_k = f_c_0_k
        self.f_v_k = f_v_k
        self.e_0_05 = e_0_05
        self.g_0_05 = g_0_05
        self.rho_k = rho_k

    def to_dict(self) -> dict:
        data = {}
        for key in ("strength_class", "product") + _TIMBER_VALUES:
            value = getattr(self, key)
            if value is not None:
                data[key] = value
        return data

    @classmethod
    def from_dict(cls, data: Optional[dict]) -> Optional["TimberProperties"]:
        if data is None:
            return None
        return cls(**{k: data.get(k) for k in ("strength_class", "product") + _TIMBER_VALUES})


CEMENT_CLASSES = ("S", "N", "R")
_CONCRETE_STRESSES = ("f_ck", "f_ctm", "e_cm", "fc_prime")
_CONCRETE_FIELDS = ("strength_class",) + _CONCRETE_STRESSES + ("cement_class", "lightweight_factor")


class ConcreteProperties:
    """What the engine's EN 1992-1-1 and ACI 318-19 checks read of a concrete.

    EN 1992: a strength class ("C30/37": Table 3.1, C12/15 to C90/105) gives every
    value; ``f_ck``, ``f_ctm`` and ``e_cm`` given here replace the table's.
    ``cement_class`` ("S", "N" or "R"; omitted: N) sets how fast the concrete
    creeps and shrinks (Annex B). ACI 318: ``fc_prime`` is f'c (omitted: f_ck) and
    ``lightweight_factor`` λ (omitted: 1, normal weight). Stresses are in the
    model's pressure unit.
    """

    def __init__(
        self,
        strength_class: Optional[str] = None,
        f_ck: Optional[float] = None,
        f_ctm: Optional[float] = None,
        e_cm: Optional[float] = None,
        cement_class: Optional[str] = None,
        fc_prime: Optional[float] = None,
        lightweight_factor: Optional[float] = None,
    ):
        if cement_class is not None and cement_class not in CEMENT_CLASSES:
            raise ValueError(f"Unknown cement class '{cement_class}'. Known: {', '.join(CEMENT_CLASSES)}.")
        if lightweight_factor is not None and not 0.0 < lightweight_factor <= 1.0:
            raise ValueError("lightweight_factor is λ of ACI 318: over 0, 1 for normal-weight concrete.")
        self.strength_class = strength_class
        self.f_ck = f_ck
        self.f_ctm = f_ctm
        self.e_cm = e_cm
        self.cement_class = cement_class
        self.fc_prime = fc_prime
        self.lightweight_factor = lightweight_factor

    def _scaled(self, stress: float) -> "ConcreteProperties":
        """A copy with every stress multiplied by ``stress``."""
        data = {k: v * stress if k in _CONCRETE_STRESSES else v for k, v in self.to_dict().items()}
        return ConcreteProperties(**data)

    def to_dict(self) -> dict:
        data = {}
        for key in _CONCRETE_FIELDS:
            value = getattr(self, key)
            if value is not None:
                data[key] = value
        return data

    @classmethod
    def from_dict(cls, data: Optional[dict]) -> Optional["ConcreteProperties"]:
        if data is None:
            return None
        return cls(**{k: data.get(k) for k in _CONCRETE_FIELDS})


class Material:
    _material_counter = 1
    # Set on a MaterialLibrary preset: its values are in Pa and kg/m3.
    si_library = False
    # A preset's thermal_expansion is per degree Celsius, whatever the model's degree.
    _expansion_per_celsius = False

    def __init__(
        self,
        name: str,
        e_mod: float,
        g_mod: float,
        density: float,
        yield_stress: float,
        orthotropic_plate: Optional[OrthotropicPlateMaterial] = None,
        id: Optional[int] = None,
        family: Optional[str] = None,
        timber: Optional[TimberProperties] = None,
        pressure_unit: Optional[str] = None,
        concrete: Optional[ConcreteProperties] = None,
        ultimate_stress: Optional[float] = None,
        thermal_expansion: Optional[float] = None,
    ):
        # The unit e_mod, g_mod and yield_stress are in, when it is not Pa. Not sent to
        # the solver: the section factories read it to classify with f_y in Pa, and
        # FERS.to_dict checks it against the model's pressureUnit.
        if pressure_unit is not None:
            pressure_unit = pressure_symbol(pressure_unit)
            if pressure_unit not in PRESSURE_TO_PA:
                known = ", ".join(PRESSURE_TO_PA)
                raise ValueError(f"Unknown pressure_unit '{pressure_unit}'. Known: {known}.")
        if family is not None:
            match = next((f for f in MATERIAL_FAMILIES if f.lower() == str(family).lower()), None)
            if match is None:
                raise ValueError(
                    f"Unknown material family '{family}'. Known: {', '.join(MATERIAL_FAMILIES)}."
                )
            family = match
        self.id = id or Material._material_counter
        if id is None:
            Material._material_counter += 1
        self.name = name
        self.e_mod = e_mod
        self.g_mod = g_mod
        self.density = density
        self.yield_stress = yield_stress
        if ultimate_stress is not None and ultimate_stress < yield_stress:
            raise ValueError(
                f"ultimate_stress {ultimate_stress} is below yield_stress {yield_stress}: "
                "give both in the same stress unit"
            )
        # F_u, for the AISC 360 check's tension rupture (D2(b)).
        self.ultimate_stress = ultimate_stress
        self.orthotropic_plate = orthotropic_plate
        self.family = family
        self.timber = timber
        self.concrete = concrete
        self.pressure_unit = pressure_unit
        self.thermal_expansion = thermal_expansion

    @property
    def thermal_expansion(self) -> Optional[float]:
        """The coefficient of linear thermal expansion, which a ``TemperatureLoad`` needs, per
        degree of the model's ``temperature_unit``: steel 0.000012 per °C. A ``MaterialLibrary``
        preset has it per °C, and a model in Fahrenheit converts that."""
        return self._thermal_expansion

    @thermal_expansion.setter
    def thermal_expansion(self, value: Optional[float]) -> None:
        self._thermal_expansion = value
        self._expansion_per_celsius = False

    def _mark_preset(self) -> "Material":
        self.si_library = True
        self._expansion_per_celsius = True
        return self

    @property
    def yield_stress_pa(self) -> float:
        return self.yield_stress * PRESSURE_TO_PA[self.pressure_unit or "Pa"]

    def in_units(self, pressure_unit: str, density_unit: str = "kg/m3") -> "Material":
        """A copy of this material with its stresses in ``pressure_unit`` and its
        density in ``density_unit``, for a model stored in those units: a
        ``MaterialLibrary`` preset is in Pa and kg/m3, which such a model refuses."""
        from ..settings.units_settings import DENSITY_TO_KG_M3

        pressure_unit = pressure_symbol(pressure_unit)
        if pressure_unit not in PRESSURE_TO_PA:
            raise ValueError(f"Unknown pressure_unit '{pressure_unit}'. Known: {', '.join(PRESSURE_TO_PA)}.")
        if density_unit not in DENSITY_TO_KG_M3:
            raise ValueError(f"Unknown density_unit '{density_unit}'. Known: {', '.join(DENSITY_TO_KG_M3)}.")
        if self.timber is not None or self.orthotropic_plate is not None:
            raise ValueError(f"Material '{self.name}' has timber or plate values; build it in your own units")
        stress = PRESSURE_TO_PA[self.pressure_unit or "Pa"] / PRESSURE_TO_PA[pressure_unit]
        converted = Material(
            self.name,
            e_mod=self.e_mod * stress,
            g_mod=self.g_mod * stress,
            density=self.density / DENSITY_TO_KG_M3[density_unit],
            yield_stress=self.yield_stress * stress,
            ultimate_stress=None if self.ultimate_stress is None else self.ultimate_stress * stress,
            family=self.family,
            pressure_unit=pressure_unit,
            concrete=None if self.concrete is None else self.concrete._scaled(stress),
            thermal_expansion=self.thermal_expansion,
        )
        converted._expansion_per_celsius = self._expansion_per_celsius
        return converted

    def to_dict(self, temperature_unit: Optional[str] = None):
        """``temperature_unit`` is the model's, as ``UnitSettings.to_dict`` writes it."""
        data = {
            "id": self.id,
            "name": self.name,
            "e_mod": self.e_mod,
            "g_mod": self.g_mod,
            "density": self.density,
            "yield_stress": self.yield_stress,
        }
        if self.ultimate_stress is not None:
            data["ultimate_stress"] = self.ultimate_stress
        if self.orthotropic_plate is not None:
            data["orthotropic_plate"] = self.orthotropic_plate.to_dict()
        if self.family is not None:
            data["family"] = self.family
        if self.timber is not None:
            data["timber"] = self.timber.to_dict()
        if self.concrete is not None:
            data["concrete"] = self.concrete.to_dict()
        if self.thermal_expansion is not None:
            per_fahrenheit = self._expansion_per_celsius and temperature_unit == "fahrenheit"
            data["thermal_expansion"] = self.thermal_expansion / (1.8 if per_fahrenheit else 1.0)
        return data

    @classmethod
    def from_dict(cls, data: dict) -> "Material":
        return cls(
            id=data.get("id"),
            name=data["name"],
            e_mod=data["e_mod"],
            g_mod=data["g_mod"],
            density=data["density"],
            yield_stress=data["yield_stress"],
            orthotropic_plate=OrthotropicPlateMaterial.from_dict(data.get("orthotropic_plate")),
            family=data.get("family"),
            timber=TimberProperties.from_dict(data.get("timber")),
            concrete=ConcreteProperties.from_dict(data.get("concrete")),
            ultimate_stress=data.get("ultimate_stress"),
            thermal_expansion=data.get("thermal_expansion"),
        )

    @classmethod
    def reset_counter(cls):
        cls._material_counter = 1
