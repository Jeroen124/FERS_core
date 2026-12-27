"""
Default Material Library
========================
Ready-to-use factory methods for common structural engineering materials.

Each method returns a **new** :class:`~fers_core.members.material.Material`
instance so that multiple models can each own their own copy without
sharing IDs or state. The values are SI (Pa, kg/m3), so the model must be
stored in Pa and kg/m3. Thermal expansion is per degree Celsius, which a model
in Fahrenheit converts.

Usage::

    from fers_core import MaterialLibrary

    steel  = MaterialLibrary.S355()
    alu    = MaterialLibrary.aluminum_6061_T6()
    titan  = MaterialLibrary.titanium_grade5()

    print(MaterialLibrary.list_available())
    mat = MaterialLibrary.get("S355")

Sources
-------
* Steel (EN 10025 / EN 1993-1-1): E = 210 GPa, G = 81 GPa
* Stainless steel (EN 10088 / EN 1993-1-4): E = 200 GPa, G = 77 GPa
* Aluminium (EN 1999-1-1 / Matweb): various alloys
* Titanium (AMS / ASTM): Grade 2 and Grade 5 (Ti-6Al-4V)
* Copper / Brass (ISO 1336 / Matweb)
* Concrete (EN 1992-1-1 / EN 206): Ecm secant modulus, G = Ecm / 2.4
* Concrete (ACI 318-19): Ec = 57,000·√f'c psi, G = Ec / 2.4
* Cast iron (EN 1563 / EN 1561)
* Timber (EN 338 / EN 14080): mean stiffness and density, family Timber
* Thermal expansion, per °C: EN 1991-1-5 Table C.1 (timber: along the grain); 6.5e-6 per °F
  for the ASTM steels (AISC); makers' data for titanium, copper, brass and bronze
"""

from __future__ import annotations

import functools
from typing import Callable, Dict, List

from .material import ConcreteProperties, Material, TimberProperties


class MaterialLibrary:
    """
    Collection of pre-defined engineering materials.

    Every class method creates and returns a fresh :class:`.Material` object.
    Call :meth:`list_available` to see all registered names, and
    :meth:`get` to look one up by name string.
    """

    # Structural steel - EN 10025 / EN 1993-1-1
    # E = 210 GPa, G = 81 GPa, rho = 7850 kg/m³

    @staticmethod
    def S235() -> Material:
        """Structural steel S235 (EN 10025-2)."""
        return Material(
            "S235",
            e_mod=210e9,
            g_mod=81e9,
            density=7850,
            yield_stress=235e6,
            thermal_expansion=12e-6,
            family="Steel",
        )

    @staticmethod
    def S275() -> Material:
        """Structural steel S275 (EN 10025-2)."""
        return Material(
            "S275",
            e_mod=210e9,
            g_mod=81e9,
            density=7850,
            yield_stress=275e6,
            thermal_expansion=12e-6,
            family="Steel",
        )

    @staticmethod
    def S355() -> Material:
        """Structural steel S355 (EN 10025-2)."""
        return Material(
            "S355",
            e_mod=210e9,
            g_mod=81e9,
            density=7850,
            yield_stress=355e6,
            thermal_expansion=12e-6,
            family="Steel",
        )

    @staticmethod
    def S420() -> Material:
        """High-strength structural steel S420 (EN 10025-3/4)."""
        return Material(
            "S420",
            e_mod=210e9,
            g_mod=81e9,
            density=7850,
            yield_stress=420e6,
            thermal_expansion=12e-6,
            family="Steel",
        )

    @staticmethod
    def S460() -> Material:
        """High-strength structural steel S460 (EN 10025-3/4)."""
        return Material(
            "S460",
            e_mod=210e9,
            g_mod=81e9,
            density=7850,
            yield_stress=460e6,
            thermal_expansion=12e-6,
            family="Steel",
        )

    # Structural steel - ASTM, as AISC 360 takes it: E = 29,000 ksi, G = 11,200 ksi,
    # 490 lb/ft3. In SI like every preset; ``.in_units("ksi", "lb/ft3")`` for a
    # model in US units.

    @staticmethod
    def A992() -> Material:
        """ASTM A992 wide-flange steel: F_y = 50 ksi, F_u = 65 ksi."""
        return _astm("A992", 50.0, 65.0)

    @staticmethod
    def A572_Gr50() -> Material:
        """ASTM A572 Grade 50: F_y = 50 ksi, F_u = 65 ksi."""
        return _astm("A572 Gr 50", 50.0, 65.0)

    @staticmethod
    def A36() -> Material:
        """ASTM A36: F_y = 36 ksi, F_u = 58 ksi."""
        return _astm("A36", 36.0, 58.0)

    @staticmethod
    def A500_GrC_rect() -> Material:
        """ASTM A500 Grade C, rectangular HSS: F_y = 50 ksi, F_u = 62 ksi."""
        return _astm("A500 Gr C rect", 50.0, 62.0)

    @staticmethod
    def A500_GrC_round() -> Material:
        """ASTM A500 Grade C, round HSS: F_y = 50 ksi (46 ksi before A500-21), F_u = 62 ksi."""
        return _astm("A500 Gr C round", 50.0, 62.0)

    @staticmethod
    def A53_GrB() -> Material:
        """ASTM A53 Grade B pipe: F_y = 35 ksi, F_u = 60 ksi."""
        return _astm("A53 Gr B", 35.0, 60.0)

    # Stainless steel - EN 10088 / EN 1993-1-4
    # E = 200 GPa, G = 77 GPa

    @staticmethod
    def stainless_304() -> Material:
        """Austenitic stainless steel 1.4301 / AISI 304 (EN 10088-1).
        0.2% proof stress (Rp0.2) used as yield_stress."""
        return Material(
            "Stainless 1.4301 (304)",
            e_mod=200e9,
            g_mod=77e9,
            density=7900,
            yield_stress=210e6,
            thermal_expansion=16e-6,
            family="Steel",
        )

    @staticmethod
    def stainless_316() -> Material:
        """Austenitic stainless steel 1.4401 / AISI 316 (EN 10088-1).
        0.2% proof stress (Rp0.2) used as yield_stress."""
        return Material(
            "Stainless 1.4401 (316)",
            e_mod=200e9,
            g_mod=77e9,
            density=8000,
            yield_stress=220e6,
            thermal_expansion=16e-6,
            family="Steel",
        )

    # Aluminium alloys - EN 1999-1-1

    @staticmethod
    def aluminum_6061_T6() -> Material:
        """Aluminium alloy 6061-T6 (EN AW-6061 / AA 6061).
        General-purpose structural alloy, good weldability."""
        return Material(
            "Aluminium 6061-T6",
            e_mod=68.9e9,
            g_mod=26.0e9,
            density=2700,
            yield_stress=276e6,
            thermal_expansion=24e-6,
            family="Aluminium",
        )

    @staticmethod
    def aluminum_7075_T6() -> Material:
        """Aluminium alloy 7075-T6 (EN AW-7075 / AA 7075).
        High-strength aerospace alloy."""
        return Material(
            "Aluminium 7075-T6",
            e_mod=71.7e9,
            g_mod=26.9e9,
            density=2810,
            yield_stress=503e6,
            thermal_expansion=24e-6,
            family="Aluminium",
        )

    @staticmethod
    def aluminum_2024_T3() -> Material:
        """Aluminium alloy 2024-T3 (EN AW-2024 / AA 2024).
        Excellent fatigue resistance, aerospace applications."""
        return Material(
            "Aluminium 2024-T3",
            e_mod=73.1e9,
            g_mod=28.0e9,
            density=2780,
            yield_stress=345e6,
            thermal_expansion=24e-6,
            family="Aluminium",
        )

    @staticmethod
    def aluminum_5083() -> Material:
        """Aluminium alloy 5083-H111 (EN AW-5083).
        Marine / cryogenic applications, excellent corrosion resistance."""
        return Material(
            "Aluminium 5083-H111",
            e_mod=70.3e9,
            g_mod=26.4e9,
            density=2660,
            yield_stress=145e6,
            thermal_expansion=24e-6,
            family="Aluminium",
        )

    # Titanium - ASTM / AMS

    @staticmethod
    def titanium_grade2() -> Material:
        """Titanium Grade 2 – commercially pure (ASTM B265).
        Excellent corrosion resistance, moderate strength."""
        return Material(
            "Titanium Grade 2 (CP)",
            e_mod=105e9,
            g_mod=40e9,
            density=4510,
            yield_stress=275e6,
            thermal_expansion=8.6e-6,
            family="Other",
        )

    @staticmethod
    def titanium_grade5() -> Material:
        """Titanium Grade 5 – Ti-6Al-4V (ASTM B265 / AMS 4928).
        Highest strength-to-weight ratio; aerospace standard."""
        return Material(
            "Titanium Grade 5 (Ti-6Al-4V)",
            e_mod=114e9,
            g_mod=44e9,
            density=4430,
            yield_stress=880e6,
            thermal_expansion=8.6e-6,
            family="Other",
        )

    # Copper and copper alloys

    @staticmethod
    def copper() -> Material:
        """Pure copper C11000 (electrolytic tough pitch), annealed.
        High electrical / thermal conductivity."""
        return Material(
            "Copper C11000 (annealed)",
            e_mod=117e9,
            g_mod=44e9,
            density=8960,
            yield_stress=70e6,
            thermal_expansion=17e-6,
            family="Other",
        )

    @staticmethod
    def brass() -> Material:
        """Brass CuZn37 / C27200 (cartridge brass, 63/37).
        Good machinability and moderate strength."""
        return Material(
            "Brass CuZn37",
            e_mod=100e9,
            g_mod=37e9,
            density=8440,
            yield_stress=180e6,
            thermal_expansion=20e-6,
            family="Other",
        )

    @staticmethod
    def bronze() -> Material:
        """Tin bronze CuSn8 / C52100.
        Good wear resistance and bearing properties."""
        return Material(
            "Bronze CuSn8",
            e_mod=105e9,
            g_mod=40e9,
            density=8800,
            yield_stress=320e6,
            thermal_expansion=18.2e-6,
            family="Other",
        )

    # Concrete - EN 1992-1-1 / EN 206
    # Ecm (secant modulus) computed from Ecm = 22000·(fcm/10)^0.3 [MPa]
    # Poisson's ratio ν ≈ 0.20  →  G = Ecm / 2.4
    # yield_stress = fck (characteristic cylinder compressive strength), for display;
    # the strength class is what the EN 1992 check reads (unity_checks.ec2_concrete_check).

    @staticmethod
    def concrete_C20_25() -> Material:
        """Normal-weight concrete C20/25 (EN 206).
        Ecm = 30 GPa, fck = 20 MPa (cylinder)."""
        return Material(
            "Concrete C20/25",
            e_mod=30.0e9,
            g_mod=12.5e9,
            density=2400,
            yield_stress=20e6,
            thermal_expansion=10e-6,
            family="Concrete",
            concrete=ConcreteProperties("C20/25"),
        )

    @staticmethod
    def concrete_C25_30() -> Material:
        """Normal-weight concrete C25/30 (EN 206).
        Ecm = 31 GPa, fck = 25 MPa (cylinder)."""
        return Material(
            "Concrete C25/30",
            e_mod=31.0e9,
            g_mod=12.9e9,
            density=2400,
            yield_stress=25e6,
            thermal_expansion=10e-6,
            family="Concrete",
            concrete=ConcreteProperties("C25/30"),
        )

    @staticmethod
    def concrete_C30_37() -> Material:
        """Normal-weight concrete C30/37 (EN 206).
        Ecm = 33 GPa, fck = 30 MPa (cylinder)."""
        return Material(
            "Concrete C30/37",
            e_mod=33.0e9,
            g_mod=13.8e9,
            density=2400,
            yield_stress=30e6,
            thermal_expansion=10e-6,
            family="Concrete",
            concrete=ConcreteProperties("C30/37"),
        )

    @staticmethod
    def concrete_C35_45() -> Material:
        """Normal-weight concrete C35/45 (EN 206).
        Ecm = 34 GPa, fck = 35 MPa (cylinder)."""
        return Material(
            "Concrete C35/45",
            e_mod=34.0e9,
            g_mod=14.2e9,
            density=2400,
            yield_stress=35e6,
            thermal_expansion=10e-6,
            family="Concrete",
            concrete=ConcreteProperties("C35/45"),
        )

    @staticmethod
    def concrete_C40_50() -> Material:
        """Normal-weight concrete C40/50 (EN 206).
        Ecm = 35 GPa, fck = 40 MPa (cylinder)."""
        return Material(
            "Concrete C40/50",
            e_mod=35.0e9,
            g_mod=14.6e9,
            density=2400,
            yield_stress=40e6,
            thermal_expansion=10e-6,
            family="Concrete",
            concrete=ConcreteProperties("C40/50"),
        )

    @staticmethod
    def concrete_C45_55() -> Material:
        """Normal-weight concrete C45/55 (EN 206).
        Ecm = 36 GPa, fck = 45 MPa (cylinder)."""
        return Material(
            "Concrete C45/55",
            e_mod=36.0e9,
            g_mod=15.0e9,
            density=2400,
            yield_stress=45e6,
            thermal_expansion=10e-6,
            family="Concrete",
            concrete=ConcreteProperties("C45/55"),
        )

    # Concrete - ACI 318-19, by its specified strength f'c, which
    # unity_checks.aci318_concrete_check reads: E_c = 57,000·√f'c in psi (§19.2.2.1),
    # 150 lb/ft3 with its bars. In SI like every preset; ``.in_units("ksi", "lb/ft3")``
    # for a model in US units.

    @staticmethod
    def concrete_3000psi() -> Material:
        """Normal-weight concrete with f'c = 3,000 psi (20.7 MPa)."""
        return _aci_concrete(3000)

    @staticmethod
    def concrete_4000psi() -> Material:
        """Normal-weight concrete with f'c = 4,000 psi (27.6 MPa)."""
        return _aci_concrete(4000)

    @staticmethod
    def concrete_5000psi() -> Material:
        """Normal-weight concrete with f'c = 5,000 psi (34.5 MPa)."""
        return _aci_concrete(5000)

    @staticmethod
    def concrete_6000psi() -> Material:
        """Normal-weight concrete with f'c = 6,000 psi (41.4 MPa)."""
        return _aci_concrete(6000)

    @staticmethod
    def concrete_8000psi() -> Material:
        """Normal-weight concrete with f'c = 8,000 psi (55.2 MPa)."""
        return _aci_concrete(8000)

    # Timber - EN 338 (solid softwood) / EN 14080 (glulam)
    # Mean stiffness E0,mean and G_mean, and mean density: what a frame analysis
    # and self-weight use. The strength class is what the EN 1995 check reads
    # (unity_checks.ec5_timber_check); yield_stress = f_m,k is for display only,
    # and an EN 1993 steel check reports a timber member as NotChecked.

    @staticmethod
    def timber_C16() -> Material:
        """Softwood C16 (EN 338). E0,mean = 8.0 GPa, G = 0.50 GPa, f_m,k = 16 MPa."""
        return Material(
            "Timber C16",
            e_mod=8.0e9,
            g_mod=0.50e9,
            density=370,
            yield_stress=16e6,
            thermal_expansion=5e-6,
            family="Timber",
            timber=TimberProperties("C16"),
        )

    @staticmethod
    def timber_C24() -> Material:
        """Softwood C24 (EN 338). E0,mean = 11.0 GPa, G = 0.69 GPa, f_m,k = 24 MPa."""
        return Material(
            "Timber C24",
            e_mod=11.0e9,
            g_mod=0.69e9,
            density=420,
            yield_stress=24e6,
            thermal_expansion=5e-6,
            family="Timber",
            timber=TimberProperties("C24"),
        )

    @staticmethod
    def glulam_GL24h() -> Material:
        """Homogeneous glulam GL24h (EN 14080). E0,mean = 11.5 GPa, G = 0.65 GPa, f_m,k = 24 MPa."""
        return Material(
            "Glulam GL24h",
            e_mod=11.5e9,
            g_mod=0.65e9,
            density=420,
            yield_stress=24e6,
            thermal_expansion=5e-6,
            family="Timber",
            timber=TimberProperties("GL24h"),
        )

    @staticmethod
    def glulam_GL28h() -> Material:
        """Homogeneous glulam GL28h (EN 14080). E0,mean = 12.6 GPa, G = 0.65 GPa, f_m,k = 28 MPa."""
        return Material(
            "Glulam GL28h",
            e_mod=12.6e9,
            g_mod=0.65e9,
            density=460,
            yield_stress=28e6,
            thermal_expansion=5e-6,
            family="Timber",
            timber=TimberProperties("GL28h"),
        )

    # Cast iron - EN 1561 / EN 1563

    @staticmethod
    def cast_iron_grey() -> Material:
        """Grey cast iron GJL-250 (EN 1561 / ISO 185).
        Brittle; yield_stress represents minimum tensile strength."""
        return Material(
            "Grey Cast Iron GJL-250",
            e_mod=120e9,
            g_mod=46e9,
            density=7200,
            yield_stress=250e6,
            thermal_expansion=12e-6,
            family="Other",
        )

    @staticmethod
    def cast_iron_ductile() -> Material:
        """Ductile (nodular) cast iron GJS-400-18 (EN 1563 / ISO 1083).
        yield_stress = 0.2% proof stress (Rp0.2)."""
        return Material(
            "Ductile Cast Iron GJS-400-18",
            e_mod=169e9,
            g_mod=65e9,
            density=7100,
            yield_stress=250e6,
            thermal_expansion=12e-6,
            family="Other",
        )

    # Registry helpers

    #: Internal map: display name → factory callable.
    #: Populated at class-definition time; order reflects grouping above.
    _REGISTRY: Dict[str, Callable[[], Material]] = {}

    @classmethod
    def list_available(cls) -> List[str]:
        """Return a sorted list of all registered material names."""
        return sorted(cls._REGISTRY.keys())

    @classmethod
    def get(cls, name: str) -> Material:
        """
        Return a new :class:`.Material` instance by display name.

        Parameters
        ----------
        name : str
            Case-sensitive display name as shown by :meth:`list_available`.

        Raises
        ------
        KeyError
            If *name* is not found in the registry.
        """
        # FERS Cloud's tools spell a grade "steel_S355".
        if name not in cls._REGISTRY and name.lower().startswith("steel_"):
            name = name[len("steel_") :]
        try:
            return cls._REGISTRY[name]()
        except KeyError:
            available = ", ".join(cls.list_available())
            raise KeyError(f"Unknown material '{name}'. Available: {available}") from None


_KSI = 6894757.293168361
_PCF = 16.018463373960138


def _astm(name: str, f_y_ksi: float, f_u_ksi: float) -> Material:
    return Material(
        name,
        e_mod=29_000.0 * _KSI,
        g_mod=11_200.0 * _KSI,
        density=490.0 * _PCF,
        yield_stress=f_y_ksi * _KSI,
        ultimate_stress=f_u_ksi * _KSI,
        family="Steel",
        thermal_expansion=6.5e-6 * 1.8,
    )


def _aci_concrete(fc_psi: int) -> Material:
    psi = _KSI / 1000.0
    e_c = 57_000.0 * fc_psi**0.5 * psi
    return Material(
        f"Concrete {fc_psi} psi",
        e_mod=e_c,
        g_mod=e_c / 2.4,
        density=150.0 * _PCF,
        yield_stress=fc_psi * psi,
        family="Concrete",
        concrete=ConcreteProperties(fc_prime=fc_psi * psi),
        thermal_expansion=10e-6,
    )


def _marked_si(factory: Callable[[], Material]) -> Callable[[], Material]:
    @functools.wraps(factory)
    def preset() -> Material:
        return factory()._mark_preset()

    return preset


# Build the registry automatically from all public static methods
# that return a Material (i.e. every factory defined above).
def _build_registry() -> None:
    for _attr_name in dir(MaterialLibrary):
        if _attr_name.startswith("_"):
            continue
        _obj = getattr(MaterialLibrary, _attr_name)
        if not callable(_obj):
            continue
        # Call it, check the return type
        try:
            _sample = _obj()
        except TypeError:
            continue
        if isinstance(_sample, Material):
            preset = _marked_si(_obj)
            setattr(MaterialLibrary, _attr_name, staticmethod(preset))
            MaterialLibrary._REGISTRY[_sample.name] = preset


_build_registry()
