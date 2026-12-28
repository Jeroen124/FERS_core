import warnings
from typing import Optional

# Pascals per unit, by the international definitions of the pound and the inch.
PRESSURE_TO_PA = {
    "Pa": 1.0,
    "kPa": 1.0e3,
    "MPa": 1.0e6,
    "GPa": 1.0e9,
    "psi": 4.4482216152605 / 0.0254**2,
    "ksi": 4448.2216152605 / 0.0254**2,
}

LENGTH_TO_M = {"mm": 1.0e-3, "cm": 1.0e-2, "m": 1.0, "in": 0.0254, "ft": 0.3048}

# kg/m3 per unit: a pound of mass per cubic foot.
DENSITY_TO_KG_M3 = {"kg/m3": 1.0, "kg/mm3": 1.0e9, "lb/ft3": 0.45359237 / 0.3048**3}

# The US customary token of each unit field, by its JSON name.
_US_UNITS = {
    "lengthUnit": {"ft", "in"},
    "forceUnit": {"lbf", "kip"},
    "pressureUnit": {"psi", "ksi"},
    "densityUnit": {"lb/ft3"},
}


_TEMPERATURE_UNITS = {
    "celsius": "celsius",
    "c": "celsius",
    "kelvin": "kelvin",
    "k": "kelvin",
    "fahrenheit": "fahrenheit",
    "f": "fahrenheit",
}


def temperature_symbol(token: str) -> str:
    """The engine's word for a temperatureUnit, from it or from its letter, with or without
    a degree sign."""
    try:
        return _TEMPERATURE_UNITS[str(token).strip().lstrip("°").lower()]
    except KeyError:
        raise ValueError(f"Unknown temperature_unit '{token}'. Known: celsius, kelvin, fahrenheit.") from None


def pressure_symbol(token: str) -> str:
    """The engine's symbol for a pressureUnit token: it also reads pa, kpa, mpa and gpa."""
    return {"pa": "Pa", "kpa": "kPa", "mpa": "MPa", "gpa": "GPa"}.get(token, token)


class UnitSettings:
    """The units the model's numbers are written in. The solver converts them to SI.

    - ``length_unit``: ``"mm"``, ``"cm"``, ``"m"``, ``"in"``, ``"ft"``
    - ``force_unit``: ``"N"``, ``"kN"``, ``"lbf"``, ``"kip"``
    - ``pressure_unit`` (E, G, yield stress): ``"Pa"``, ``"kPa"``, ``"MPa"``, ``"GPa"``, ``"psi"``, ``"ksi"``
    - ``density_unit``: ``"kg/m3"``, ``"kg/mm3"``, ``"lb/ft3"`` (mass density)
    - ``temperature_unit`` (temperature loads, thermal expansion): ``"celsius"``, ``"kelvin"``,
      ``"fahrenheit"``; left out, the solver reads Celsius

    ``system`` (``"metric"`` or ``"imperial"``) is a label: each number is read in
    the unit its own field gives. Left out, it is ``"imperial"`` when any unit field
    is a US unit and ``"metric"`` otherwise. ``system="imperial"`` with every unit
    metric is refused, as the engine refuses it from 0.2.140: a model in feet and
    kips would be read in metres and newtons. A partial mismatch warns.

    The US units need engine 0.2.137. Whatever the units, ``gravity_factor`` is in
    m/s², nodal masses are in kg and rotation angles in degrees. Library sections
    and ``MaterialLibrary`` presets are SI: a model that uses them must be in m, Pa
    and kg/m3. A ``Material`` in other units than Pa takes ``pressure_unit``, so the
    section factories read its yield stress right when they classify a section. The
    I-section factories take ``length_unit``: their buckling curves depend on the
    flange thickness in mm.
    """

    def __init__(
        self,
        system: Optional[str] = None,
        length_unit: str = "m",
        force_unit: str = "N",
        density_unit: str = "kg/m3",
        weight_unit: str = "kg",
        pressure_unit: str = "Pa",
        temperature_unit: Optional[str] = None,
    ):
        self.length_unit = length_unit
        self.force_unit = force_unit
        self.density_unit = density_unit
        self.weight_unit = weight_unit
        self.pressure_unit = pressure_unit
        self.temperature_unit = None if temperature_unit is None else temperature_symbol(temperature_unit)
        fields = {
            "lengthUnit": length_unit,
            "forceUnit": force_unit,
            "pressureUnit": pressure_unit,
            "densityUnit": density_unit,
        }
        us = {name: token in _US_UNITS[name] for name, token in fields.items()}
        if system is None:
            self.system = "imperial" if any(us.values()) else "metric"
        else:
            self.system = system
            self._check_system(fields, us)

    def _check_system(self, fields: dict, us: dict) -> None:
        if self.system == "imperial":
            odd = [name for name in fields if not us[name]]
        elif self.system == "metric":
            odd = [name for name in fields if us[name]]
        else:
            return
        named = ", ".join(f"{name} {fields[name]}" for name in odd)
        if self.system == "imperial" and len(odd) == len(fields):
            raise ValueError(
                f"UnitSettings(system='imperial'), but {named} are all metric, so every number "
                "would be read in those units. Give the units the numbers are in (length_unit "
                "'ft' or 'in', force_unit 'lbf' or 'kip', pressure_unit 'psi' or 'ksi', "
                "density_unit 'lb/ft3'), or system='metric'."
            )
        if odd:
            warnings.warn(
                f"UnitSettings(system='{self.system}'), but {named}: each number is read in the "
                "unit its own field gives, and system is only a label.",
                stacklevel=3,
            )

    def to_dict(self):
        # weight_unit stays SDK-side: the solver has no such setting, and `fers validate`
        # reports a key it does not read.
        data = {
            "system": self.system,
            "lengthUnit": self.length_unit,
            "forceUnit": self.force_unit,
            "densityUnit": self.density_unit,
            "pressureUnit": self.pressure_unit,
        }
        if self.temperature_unit is not None:
            data["temperatureUnit"] = temperature_symbol(self.temperature_unit)
        return data

    @classmethod
    def from_dict(cls, data: dict) -> "UnitSettings":
        """
        Inverse of to_dict.

        Accepts both:
        - camelCase keys used in to_dict
        - or snake_case alternatives, to be forgiving.
        """
        if data is None:
            return cls()

        def get(*keys, default=None):
            for key in keys:
                if key in data:
                    return data[key]
            return default

        return cls(
            system=get("system"),
            length_unit=get("lengthUnit", "length_unit", default="m"),
            force_unit=get("forceUnit", "force_unit", default="N"),
            density_unit=get("densityUnit", "density_unit", default="kg/m3"),
            weight_unit=get("weightUnit", "weight_unit", default="kg"),
            # The solver reads a missing pressureUnit as Pa; "MPa" here made such a
            # document's E and stresses 10^6 times larger once saved again.
            pressure_unit=get("pressureUnit", "pressure_unit", default="Pa"),
            temperature_unit=get("temperatureUnit", "temperature_unit"),
        )

    def refuse_unit_mismatches(self, sections, materials) -> None:
        """Raise ValueError if a section or material is in other units than the model:
        a library section or ``MaterialLibrary`` preset (SI), a ``Material`` whose
        ``pressure_unit`` differs, or a section a factory classified with its
        material's yield stress read in another unit, or given its buckling curves for
        dimensions in another length unit."""
        pressure = pressure_symbol(self.pressure_unit)
        for section in sections:
            if section.si_library and self.length_unit != "m":
                raise ValueError(
                    f"Section '{section.name}' comes from the section library, in m; this model's "
                    f"lengthUnit is '{self.length_unit}'. Store the model in m, or build the section "
                    f"from your own values in {self.length_unit}."
                )
        for material in materials:
            if material.si_library and (pressure, self.density_unit) != ("Pa", "kg/m3"):
                raise ValueError(
                    f"Material '{material.name}' is a MaterialLibrary preset, in Pa and kg/m3; this "
                    f"model's pressureUnit is '{self.pressure_unit}' and its densityUnit "
                    f"'{self.density_unit}'. Store the model in Pa and kg/m3, or build a Material "
                    "from your own values."
                )
            if material.pressure_unit is not None and material.pressure_unit != pressure:
                raise ValueError(
                    f"Material '{material.name}' is in {material.pressure_unit}; this model's "
                    f"pressureUnit is '{self.pressure_unit}'."
                )
        for section in sections:
            read_in = section.class_pressure_unit
            if read_in is not None and read_in != pressure:
                raise ValueError(
                    f"Section '{section.name}' was classified with its material's yield stress read "
                    f"in {read_in}; this model's pressureUnit is '{self.pressure_unit}'. Create the "
                    f"Material with pressure_unit='{pressure}', then the section."
                )
            curves_in = section.curve_length_unit
            if curves_in is not None and curves_in != self.length_unit:
                raise ValueError(
                    f"Section '{section.name}' got its buckling curves for dimensions in {curves_in}; "
                    f"this model's lengthUnit is '{self.length_unit}'. Create the section with "
                    f"length_unit='{self.length_unit}'."
                )
