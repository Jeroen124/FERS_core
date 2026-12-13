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


def pressure_symbol(token: str) -> str:
    """The engine's symbol for a pressureUnit token: it also reads pa, kpa, mpa and gpa."""
    return {"pa": "Pa", "kpa": "kPa", "mpa": "MPa", "gpa": "GPa"}.get(token, token)


class UnitSettings:
    """The units the model's numbers are written in. The solver converts them to SI.

    - ``length_unit``: ``"mm"``, ``"cm"``, ``"m"``, ``"in"``, ``"ft"``
    - ``force_unit``: ``"N"``, ``"kN"``, ``"lbf"``, ``"kip"``
    - ``pressure_unit`` (E, G, yield stress): ``"Pa"``, ``"kPa"``, ``"MPa"``, ``"GPa"``, ``"psi"``, ``"ksi"``
    - ``density_unit``: ``"kg/m3"``, ``"kg/mm3"``, ``"lb/ft3"`` (mass density)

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
        system: str = "metric",
        length_unit: str = "m",
        force_unit: str = "N",
        density_unit: str = "kg/m3",
        weight_unit: str = "kg",
        pressure_unit: str = "Pa",
        temperature_unit: str = "celsius",
    ):
        self.system = system
        self.length_unit = length_unit
        self.force_unit = force_unit
        self.density_unit = density_unit
        self.weight_unit = weight_unit
        self.pressure_unit = pressure_unit
        self.temperature_unit = temperature_unit

    def to_dict(self):
        # weight_unit and temperature_unit stay SDK-side: the solver has no such
        # settings, and `fers validate` reports a key it does not read.
        return {
            "system": self.system,
            "lengthUnit": self.length_unit,
            "forceUnit": self.force_unit,
            "densityUnit": self.density_unit,
            "pressureUnit": self.pressure_unit,
        }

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
            system=get("system", default="metric"),
            length_unit=get("lengthUnit", "length_unit", default="m"),
            force_unit=get("forceUnit", "force_unit", default="N"),
            density_unit=get("densityUnit", "density_unit", default="kg/m3"),
            weight_unit=get("weightUnit", "weight_unit", default="kg"),
            # The solver reads a missing pressureUnit as Pa; "MPa" here made such a
            # document's E and stresses 10^6 times larger once saved again.
            pressure_unit=get("pressureUnit", "pressure_unit", default="Pa"),
            temperature_unit=get("temperatureUnit", "temperature_unit", default="celsius"),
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
