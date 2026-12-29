import math

from .._optional import lazy
from typing import Any, Dict, Optional
from ..members.material import Material, is_steel_like
from ..members.reinforcement import SectionReinforcement, tee_centroid
from ..members.shapepath import ShapePath
from . import _mesh_table
from .ec3_section import section_ec3

plt = lazy("matplotlib.pyplot", "plot")

# The section generators below mesh with sectionproperties, which brings scipy
# and shapely with it. A catalogue geometry is read from _mesh_table instead, so
# only a custom one loads it, from the "sections" extra.
_sp_library = lazy("sectionproperties.pre.library.steel_sections", "sections")
_sp_analysis = lazy("sectionproperties.analysis.section", "sections")
_sp_utils = lazy("sectionproperties.pre.library.utils", "sections")
_sp_geometry = lazy("sectionproperties.pre.geometry", "sections")
_shapely = lazy("shapely", "sections")


def _rhs_two_radii(d: float, b: float, t: float, r_out: float, r_in: float, n_r: int):
    """sectionproperties' rectangular_hollow_section with an inner radius of its own.

    Its generator takes r_in = r_out - t. A hot-finished tube (EN 10210-2) is rounded
    1.5t outside and 1.0t inside, so its corners are not concentric.
    """
    c = t + r_in
    outer = [
        *_sp_utils.draw_radius((r_out, r_out), r_out, math.pi, n_r),
        *_sp_utils.draw_radius((b - r_out, r_out), r_out, 1.5 * math.pi, n_r),
        *_sp_utils.draw_radius((b - r_out, d - r_out), r_out, 0.0, n_r),
        *_sp_utils.draw_radius((r_out, d - r_out), r_out, 0.5 * math.pi, n_r),
    ]
    inner = [
        *_sp_utils.draw_radius((c, c), r_in, math.pi, n_r),
        *_sp_utils.draw_radius((b - c, c), r_in, 1.5 * math.pi, n_r),
        *_sp_utils.draw_radius((b - c, d - c), r_in, 0.0, n_r),
        *_sp_utils.draw_radius((c, d - c), r_in, 0.5 * math.pi, n_r),
    ]
    return _sp_geometry.Geometry(geom=_shapely.Polygon(outer) - _shapely.Polygon(inner))


def _zed_as_drawn(d: float, b_top: float, b_bot: float, lip: float, t: float, r_out: float, n_r: int):
    """sectionproperties' zed_section turned the way ShapePath.create_cfs_z_profile draws it.

    The library's zed points its top flange (b_l) to -x. Mirrored, the top flange points
    to +x (local +z), and the web lies on -t <= x <= 0.
    """
    zed = _sp_library.zed_section(d=d, b_l=b_top, b_r=b_bot, l=lip, t=t, r_out=r_out, n_r=n_r)
    return zed.mirror_section(axis="y", mirror_point=(0.0, 0.0))


# Generators of our own, looked up before sectionproperties' steel_sections.
_GENERATORS = {"rhs_two_radii": _rhs_two_radii, "zed_as_drawn": _zed_as_drawn}

# Offsets that a generator's symmetry makes exactly zero. The mesh leaves them
# anywhere up to 14 µm out, which no threshold can tell from a real offset, so
# the generator decides. A channel or cee is symmetric about local z only, so its
# centroid and shear centre lie on y = 0.
_ALL_OFFSETS = ("y_s", "z_s", "centroid_y", "centroid_z")
_SYMMETRY_ZEROS = {
    "i_section": _ALL_OFFSETS,
    "rectangular_hollow_section": _ALL_OFFSETS,
    "rhs_two_radii": _ALL_OFFSETS,
    "circular_hollow_section": _ALL_OFFSETS,
    "channel_section": ("y_s", "centroid_y"),
    "cee_section": ("y_s", "centroid_y"),
    # create_t_section shifts its centroid to the origin.
    "tee_section": ("z_s", "centroid_y", "centroid_z"),
}

# sectionproperties reads a mesh size as the largest element AREA, so b/1000 in model
# units meshed a section in mm a thousand times finer than in m. A generator is meshed
# scaled to its reference length 1 instead: one mesh in every length unit.
_MESH_SIZE = 1e-3
# Generator arguments that count points rather than measure a length.
_POINT_COUNTS = ("n", "n_r")
# The power of length each meshed property carries.
_LENGTH_POWER = {
    "area": 2,
    "i_y": 4,
    "i_z": 4,
    "j": 4,
    "i_w": 6,
    "y_s": 1,
    "z_s": 1,
    "wagner_coeff": 2,
    "a_sy": 2,
    "a_sz": 2,
    "i_yz": 4,
    "principal_axis_angle": 0,
    "centroid_y": 1,
    "centroid_z": 1,
    "wel_y": 3,
    "wel_z": 3,
    "wpl_y": 3,
    "wpl_z": 3,
}


def _scaled(props: dict, length: float) -> dict:
    out = {}
    for k, v in props.items():
        if isinstance(v, dict):
            out[k] = _scaled(v, length)
        else:
            out[k] = None if v is None else v * length ** _LENGTH_POWER[k]
    return out


def _profile(kind: str, **dims: Any) -> Dict[str, Any]:
    """`Section.profile` for the EN 1993-1-1 and AISC 360 checks: the kind and the
    plate sizes given, in the model's length unit."""
    out: Dict[str, Any] = {"kind": kind}
    for key, value in dims.items():
        if value is not None and value is not False:
            out[key] = float(value) if key != "welded" else bool(value)
    return out


class Section:
    _section_counter = 1
    # Set on a library section: its values are in m, whatever the model's lengthUnit.
    si_library = False
    # The pressure unit a factory read the material's yield stress in when it set the
    # EN 1993 class; the model must be in the same one.
    class_pressure_unit: Optional[str] = None
    # The length unit an I-section factory read the flange thickness in for the Table 6.2
    # buckling curves; the model must be in the same one.
    curve_length_unit: Optional[str] = None

    def __init__(
        self,
        name: str,
        material: Material,
        i_y: float,
        i_z: float,
        j: float,
        area: float,
        h: Optional[float] = None,
        b: Optional[float] = None,
        id: Optional[int] = None,
        shape_path: Optional[ShapePath] = None,
        i_w: Optional[float] = None,
        y_s: Optional[float] = None,
        z_s: Optional[float] = None,
        wagner_coeff: Optional[float] = None,
        a_sy: Optional[float] = None,
        a_sz: Optional[float] = None,
        wel_y: Optional[float] = None,
        wel_z: Optional[float] = None,
        wpl_y: Optional[float] = None,
        wpl_z: Optional[float] = None,
        principal_axis_angle: Optional[float] = None,
        i_yz: Optional[float] = None,
        centroid_y: Optional[float] = None,
        centroid_z: Optional[float] = None,
        ec3: Optional[Dict[str, Any]] = None,
        geometric: Optional[Dict[str, Optional[float]]] = None,
        reinforcement: Optional[SectionReinforcement] = None,
        profile: Optional[Dict[str, Any]] = None,
    ):
        """
        Initializes a Section object representing a structural element.
        Parameters:
        id (int, optional): Unique identifier for the section.
        name (str): Descriptive name of the section.
        material (Material): Material object representing the type of material used (e.g., steel).
        i_y (float): Second moment of area about the y-axis, indicating resistance to bending.
        i_z (float): Second moment of area about the z-axis, indicating resistance to bending.
        j (float): St Venant Torsional constant, indicating resistance to torsion.
        area (float): Cross-sectional area of the section, relevant for load calculations.
        h (float, optional): Height of the section, if applicable.
        b (float, optional): Width of the section, if applicable.
        i_w (float, optional): Warping constant (m^6), for thin-walled open sections.
        y_s (float, optional): Shear centre offset from the centroid along local y (m).
        z_s (float, optional): Shear centre offset from the centroid along local z (m).
        wagner_coeff (float, optional): Wagner coefficient for lateral-torsional buckling.
        a_sy (float, optional): Shear area (m^2) for the shear force along z, the one
            that goes with bending about y: the Timoshenko area the element uses for
            shear deformation. EC3 §6.2.6 uses it too unless `ec3` carries `a_v_z`.
        a_sz (float, optional): Shear area (m^2) for the shear force along y, the one
            that goes with bending about z (the web of a library I-section). EC3 §6.2.6
            uses `ec3["a_v_y"]` instead where the section has it: the parametric
            factories write the EN 1993-1-1 §6.2.6(3) values there.
        wel_y, wel_z, wpl_y, wpl_z (float, optional): Elastic and plastic section moduli
            about y and z (m^3).
        principal_axis_angle (float, optional): Angle (degrees) from local y to the
            principal axis y', positive turning y toward z. With i_yz it must name a
            principal axis of the centroidal values: theta = 0.5*atan2(-2*i_yz, i_y - i_z)
            for the major one or theta +/- 90 for the minor, each +/- 180 (engine 0.2.68;
            older engines accept theta only). Left out, the engine takes the principal
            axis nearest local y. Without i_yz, i_y/i_z are the principal values and the
            member is rotated by this angle.
        i_yz (float, optional): Product of inertia int(y*z dA) about the centroidal local
            axes (m^4). With it, i_y/i_z are the centroidal values, and the section is
            bent about its principal axes: its shear areas, section moduli and EC3
            buckling curves must then be principal-axis values, about y'/z' where the
            names say y/z (engine 0.2.68). The angle and Z factories send them so.
        centroid_y (float, optional): Centroid Y-coordinate in shape path coords (mm).
        centroid_z (float, optional): Centroid Z-coordinate in shape path coords (mm).
        geometric (dict, optional): For a turned section, its moduli and shear areas
            about the leg (member) axes, under the same keys. Not sent to the solver;
            for a consumer that bends the section in one plane about a member axis.
        """
        self.id = id or Section._section_counter
        if id is None:
            Section._section_counter += 1
        self.name = name
        self.material = material
        self.h = h
        self.b = b
        self.i_y = i_y
        self.i_z = i_z
        self.j = j
        self.area = area
        self.shape_path = shape_path
        self.i_w = i_w
        self.y_s = y_s
        self.z_s = z_s
        self.wagner_coeff = wagner_coeff
        self.a_sy = a_sy
        self.a_sz = a_sz
        self.wel_y = wel_y
        self.wel_z = wel_z
        self.wpl_y = wpl_y
        self.wpl_z = wpl_z
        self.principal_axis_angle = principal_axis_angle
        self.i_yz = i_yz
        # EN 1993-1-1 design parameters (section class, buckling curves,
        # effective properties), shaped like the solver's `Section.ec3` block.
        # The factories fill this from the profile's own dimensions via
        # `fers_core.members.ec3_section`; a hand-built Section can pass it
        # directly. Without it the solver takes curve b about both axes, wrong for a
        # channel (curve c). A class given here goes before the one the solver works
        # out from `profile`; with neither it assumes class 1 and says so.
        self.ec3 = ec3
        # Bars and links of a concrete section, for the concrete checks only.
        self.reinforcement = reinforcement
        # Plate thicknesses of a steel profile ({"kind", "t_f", "t_w", "r",
        # "k_des", "welded"}, lengths in the model's unit), which the EN 1993-1-1 and
        # AISC 360 checks classify the section from, and the first tells from whether its
        # web buckles in shear. The factories fill it.
        self.profile = profile
        self.centroid_y = centroid_y
        self.centroid_z = centroid_z
        self.geometric = geometric

    @classmethod
    def reset_counter(cls):
        cls._section_counter = 1

    def _classified(
        self, material: Material, classify_for: Optional[str], curve_length_unit: Optional[str] = None
    ) -> "Section":
        if classify_for is not None:
            self.class_pressure_unit = material.pressure_unit or "Pa"
        self.curve_length_unit = curve_length_unit
        return self

    @staticmethod
    def _meshed(shape: str, params: dict, shift: Optional[tuple], length: float) -> dict:
        """Area, i_y, i_z, j and the advanced props of a sectionproperties profile.

        `shape` names a generator in `_GENERATORS` or sectionproperties' steel_sections,
        and `params` its arguments; the geometry is moved by `shift` (x, y) before meshing.
        `length` is the profile's reference length, which the mesh is sized by.
        """
        k = _mesh_table.key(shape, params, shift, length**2 * _MESH_SIZE)
        hit = _mesh_table.lookup(k)
        if hit is not None:
            return hit
        unit_params = {n: v if n in _POINT_COUNTS else v / length for n, v in params.items()}
        generator = _GENERATORS.get(shape) or getattr(_sp_library, shape)
        geometry = generator(**unit_params)
        if shift is not None:
            geometry = geometry.shift_section(x_offset=shift[0] / length, y_offset=shift[1] / length)
        geometry.create_mesh(mesh_sizes=[_MESH_SIZE])
        analysis_section = _sp_analysis.Section(geometry, time_info=False)
        analysis_section.calculate_geometric_properties()
        analysis_section.calculate_warping_properties()
        adv = Section._extract_advanced_props(analysis_section)
        props = {
            "area": float(analysis_section.section_props.area),
            "i_y": float(analysis_section.section_props.iyy_c),
            "i_z": float(analysis_section.section_props.ixx_c),
            "j": float(analysis_section.get_j()),
            **adv,
        }
        zeros = _SYMMETRY_ZEROS.get(shape)
        if zeros:
            props.update(dict.fromkeys(zeros, 0.0))
        props = _scaled(props, length)
        if props["wagner_coeff"] is not None:
            props["wagner_coeff"] = Section._wagner_coeff(
                props["i_y"], props["i_z"], props["area"], props["y_s"], props["z_s"]
            )
        if _mesh_table.recording is not None:
            _mesh_table.recording[k] = props
        return props

    @staticmethod
    def _extract_advanced_props(analysis_section) -> dict:
        """Extract warping and shear properties from a sectionproperties analysis section.

        Returns a dict with keys: i_w, y_s, z_s, wagner_coeff, a_sy, a_sz.
        Any property that cannot be computed returns None.
        """
        props = {}
        sp = analysis_section.section_props
        try:
            props["i_w"] = float(sp.gamma)
        except (AttributeError, TypeError):
            props["i_w"] = None
        # Axis mapping. Every factory stores i_y = sp.iyy_c and i_z = sp.ixx_c.
        # i_y is the second moment ABOUT local y, i.e. int(z^2 dA); iyy_c is
        # int(x^2 dA). So FERS local z is the sectionproperties x direction and
        # FERS local y is the sectionproperties y direction, and the shear-centre
        # coordinates have to follow that same mapping.
        #
        # These were crossed. It is not cosmetic: the solver reads y_s/z_s for
        # the EN 1993-1-1 6.3.1.4 torsional-flexural cubic, where an offset along
        # one axis couples torsion with the flexural mode that deflects along the
        # OTHER one. Crossing them coupled torsion with the wrong mode for every
        # mono-symmetric section - channels, tees, angles. A plain 80x50x3
        # channel has its shear centre 32.3 mm out along local z with nothing on
        # local y, and was stored the other way round.
        try:
            props["y_s"] = float(sp.y_se)
            props["z_s"] = float(sp.x_se)
        except (AttributeError, TypeError):
            props["y_s"] = None
            props["z_s"] = None
        try:
            props["wagner_coeff"] = Section._wagner_coeff(
                sp.iyy_c, sp.ixx_c, sp.area, props["y_s"], props["z_s"]
            )
        except AttributeError:
            props["wagner_coeff"] = None
        try:
            as_tuple = analysis_section.get_as()
            props["a_sy"] = float(as_tuple[0])
            props["a_sz"] = float(as_tuple[1])
        except (AttributeError, TypeError, IndexError):
            props["a_sy"] = None
            props["a_sz"] = None
        # Product of inertia about the centroidal axes. Under the factories'
        # mapping (i_y = iyy_c, i_z = ixx_c, so FERS y is the sectionproperties y
        # direction and FERS z its x), I_yz = int(y*z dA) is exactly ixy_c.
        try:
            ixy_c = float(sp.ixy_c)
            props["i_yz"] = ixy_c if abs(ixy_c) > 1e-10 else None
        except (AttributeError, TypeError):
            ixy_c = None
            props["i_yz"] = None

        # Principal axis angle, in degrees.
        #
        # Derived here rather than read from sp.phi, for two reasons. sp.phi is
        # already in DEGREES (an angle section reports -135.0), so the old
        # math.degrees() call turned it into -7734.9. And it is measured in
        # sectionproperties' own axes, which the mapping above crosses: for an
        # unequal angle it names neither principal axis in FERS axes, which
        # engine 0.2.68 refuses. Engines before 0.2.68 also accepted the Mohr
        # angle theta = 0.5*atan2(-2*I_yz, I_y - I_z) and nothing else, not even
        # -135 for an equal angle (the same axis as +45): any other angle made
        # them use the CENTROIDAL pair as if it were principal - for an
        # L 100x100x10 that is 177 cm4 in place of 73 cm4, a factor 2.4 on N_cr
        # in the unconservative direction.
        #
        # theta is what every engine reads correctly; it makes y' the major axis.
        try:
            import math

            if ixy_c is None or props["i_yz"] is None:
                props["principal_axis_angle"] = None
            else:
                i_y = float(sp.iyy_c)
                i_z = float(sp.ixx_c)
                theta = 0.5 * math.atan2(-2.0 * ixy_c, i_y - i_z)
                props["principal_axis_angle"] = math.degrees(theta)
        except (AttributeError, TypeError):
            props["principal_axis_angle"] = None
        # The centroid in the ShapePath's own axes: by the mapping above, cy is its
        # local y and cx its local z. Every factory meshes its profile where its
        # ShapePath draws it, so a viewer that moves the outline by -centroid draws
        # the section around its member axis. The solver does not read them.
        try:
            props["centroid_y"] = float(sp.cy)
            props["centroid_z"] = float(sp.cx)
        except (AttributeError, TypeError):
            props["centroid_y"] = None
            props["centroid_z"] = None
        # Elastic + plastic section moduli. sectionproperties xx maps to FERS i_z
        # (i_z = ixx_c) and yy to FERS i_y, so wel_z/wpl_z are the strong-axis
        # (major) moduli for I-sections. Plastic moduli need an extra analysis pass.
        try:
            analysis_section.calculate_plastic_properties()
        except Exception:  # noqa: BLE001 - plastic props are optional
            pass
        try:
            z = analysis_section.get_z()  # (zxx+, zxx-, zyy+, zyy-)
            props["wel_z"] = min(abs(float(z[0])), abs(float(z[1])))
            props["wel_y"] = min(abs(float(z[2])), abs(float(z[3])))
        except (AttributeError, TypeError, IndexError, ValueError):
            props["wel_z"] = None
            props["wel_y"] = None
        try:
            s = analysis_section.get_s()  # (sxx, syy) plastic moduli
            props["wpl_z"] = float(s[0])
            props["wpl_y"] = float(s[1])
        except (AttributeError, TypeError, IndexError, ValueError):
            props["wpl_z"] = None
            props["wpl_y"] = None
        if props["i_yz"] is not None:
            props.update(Section._principal_props(analysis_section, props))
        return props

    @staticmethod
    def _wagner_coeff(i_y, i_z, area, y_s, z_s) -> Optional[float]:
        """Polar radius of gyration about the shear centre, squared: (Iy + Iz)/A + ys² + zs²."""
        try:
            return (float(i_y) + float(i_z)) / float(area) + (y_s or 0.0) ** 2 + (z_s or 0.0) ** 2
        except (TypeError, ZeroDivisionError):
            return None

    @staticmethod
    def _principal_props(analysis_section, props: dict) -> dict:
        """Moduli and shear areas of a turned section about its principal axes.

        The engine bends a section with a product of inertia about its principal
        axes and, since 0.2.68, reads its moduli and shear areas as principal-axis
        values. principal_axis_angle above makes y' the major axis, sectionproperties'
        11 axis. The leg-axis values move to `geometric`, for a consumer that bends
        the section in one plane about a member axis.
        """
        out = {"geometric": {k: props[k] for k in ("wel_y", "wel_z", "wpl_y", "wpl_z", "a_sy", "a_sz")}}
        try:
            z = analysis_section.get_zp()  # (z11+, z11-, z22+, z22-)
            out["wel_y"] = min(abs(float(z[0])), abs(float(z[1])))
            out["wel_z"] = min(abs(float(z[2])), abs(float(z[3])))
        except (AttributeError, TypeError, IndexError, ValueError):
            out["wel_y"] = out["wel_z"] = None
        try:
            s = analysis_section.get_sp()  # (s11, s22)
            out["wpl_y"], out["wpl_z"] = float(s[0]), float(s[1])
        except (AttributeError, TypeError, IndexError, ValueError):
            out["wpl_y"] = out["wpl_z"] = None
        try:
            # A_s11 is the shear area for shear along the 11 axis (= y'), which
            # the engine's a_sz carries; A_s22 goes to a_sy.
            a = analysis_section.get_as_p()  # (A_s11, A_s22)
            out["a_sz"], out["a_sy"] = float(a[0]), float(a[1])
        except (AttributeError, TypeError, IndexError, ValueError):
            out["a_sz"] = out["a_sy"] = None
        return out

    def to_dict(self):
        d = {
            "id": self.id,
            "name": self.name,
            "material": self.material.id,
            "h": self.h,
            "b": self.b,
            "i_y": self.i_y,
            "i_z": self.i_z,
            "j": self.j,
            "area": self.area,
            "shape_path": self.shape_path.id if self.shape_path else None,
        }
        if self.i_w is not None:
            d["i_w"] = self.i_w
        if self.y_s is not None:
            d["y_s"] = self.y_s
        if self.z_s is not None:
            d["z_s"] = self.z_s
        if self.wagner_coeff is not None:
            d["wagner_coeff"] = self.wagner_coeff
        if self.a_sy is not None:
            d["a_sy"] = self.a_sy
        if self.a_sz is not None:
            d["a_sz"] = self.a_sz
        if self.wel_y is not None:
            d["wel_y"] = self.wel_y
        if self.wel_z is not None:
            d["wel_z"] = self.wel_z
        if self.wpl_y is not None:
            d["wpl_y"] = self.wpl_y
        if self.wpl_z is not None:
            d["wpl_z"] = self.wpl_z
        if self.principal_axis_angle is not None:
            d["principal_axis_angle"] = self.principal_axis_angle
        if self.i_yz is not None:
            d["i_yz"] = self.i_yz
        if self.centroid_y is not None:
            d["centroid_y"] = self.centroid_y
        if self.centroid_z is not None:
            d["centroid_z"] = self.centroid_z
        if self.ec3:
            d["ec3"] = dict(self.ec3)
        if self.reinforcement is not None:
            d["reinforcement"] = self.reinforcement.to_dict()
        if self.profile:
            d["profile"] = dict(self.profile)
        return d

    @classmethod
    def from_dict(
        cls,
        data: dict,
        materials_by_id: dict[int, Material],
        shapepaths_by_id: dict[int, "ShapePath"],
        classify_for: Optional[str] = None,
    ) -> "Section":
        material_id = data.get("material")
        material = materials_by_id[material_id] if material_id is not None else None

        shape_path_id = data.get("shape_path")
        shape_path = shapepaths_by_id.get(shape_path_id) if shape_path_id is not None else None

        return cls(
            id=data.get("id"),
            name=data["name"],
            material=material,
            h=data.get("h"),
            b=data.get("b"),
            i_y=data["i_y"],
            i_z=data["i_z"],
            j=data["j"],
            area=data["area"],
            shape_path=shape_path,
            i_w=data.get("i_w"),
            y_s=data.get("y_s"),
            z_s=data.get("z_s"),
            wagner_coeff=data.get("wagner_coeff"),
            a_sy=data.get("a_sy"),
            a_sz=data.get("a_sz"),
            wel_y=data.get("wel_y"),
            wel_z=data.get("wel_z"),
            wpl_y=data.get("wpl_y"),
            wpl_z=data.get("wpl_z"),
            principal_axis_angle=data.get("principal_axis_angle"),
            i_yz=data.get("i_yz"),
            centroid_y=data.get("centroid_y"),
            centroid_z=data.get("centroid_z"),
            ec3=dict(data["ec3"]) if data.get("ec3") else None,
            reinforcement=SectionReinforcement.from_dict(data.get("reinforcement")),
            profile=dict(data["profile"]) if data.get("profile") else None,
        )

    @staticmethod
    def create_ipe_section(
        name: str,
        material: Material,
        h: float,
        b: float,
        t_f: float,
        t_w: float,
        r: float,
        classify_for: Optional[str] = None,
        length_unit: str = "m",
    ) -> "Section":
        """
        Static method to create an IPE section.
        Parameters:
        name (str): Name of the section.
        material (Material): Material used for the section.
        h (float): Total height of the IPE section.
        b (float): Flange width.
        t_f (float): Flange thickness.
        t_w (float): Web thickness.
        r (float): Fillet radius.
        length_unit (str): The unit the dimensions are in, the model's lengthUnit. The buckling
            curves depend on the flange thickness in mm (EN 1993-1-1 Table 6.2).
        Returns:
        Section: A Section object representing the IPE profile.
        """
        shape_commands = ShapePath.create_ipe_profile(h, b, t_f, t_w, r)
        shape_path = ShapePath(name=name, shape_commands=shape_commands)

        meshed = Section._meshed(
            "i_section",
            {"d": h, "b": b, "t_f": t_f, "t_w": t_w, "r": r, "n_r": 16},
            (-b / 2, -h / 2),
            b,
        )

        _ec3, _ = section_ec3(
            "i",
            material.yield_stress_pa,
            meshed["area"],
            fabrication="hot_rolled",
            h=h,
            b=b,
            t_f=t_f,
            t_w=t_w,
            r=r,
            classify_for=classify_for,
            length_unit=length_unit,
        )

        return Section(
            name=name,
            material=material,
            h=h,
            b=b,
            shape_path=shape_path,
            ec3=_ec3,
            profile=_profile("IShape", t_f=t_f, t_w=t_w, r=r),
            **meshed,
        )._classified(material, classify_for, length_unit)

    @staticmethod
    def create_u_section(
        name: str,
        material: Material,
        h: float,
        b: float,
        t_f: float,
        t_w: float,
        r: float,
        fabrication: str = "hot_rolled",
        classify_for: Optional[str] = None,
    ) -> "Section":
        """
        Static method to create a U (channel) section with uniform thickness t.
        Coordinates: z is horizontal, y is vertical. Centered on origin.
        The U is open on the right side to match ShapePath.create_u_profile.

        Parameters:
            name (str): Name of the section.
            material (Material): Material used for the section.
            h (float): Total height of the channel.
            b (float): Total width of the channel.
            t (float): Uniform thickness for web and flanges.
            r (float): Inner fillet radius at web↔flange corners.

        Returns:
            Section: A Section object representing the U profile.
        """
        shape_commands = ShapePath.create_u_profile(h=h, b=b, t_f=t_f, t_w=t_w, r=r)
        shape_path = ShapePath(name=name, shape_commands=shape_commands)

        meshed = Section._meshed(
            "channel_section",
            {"d": h, "b": b, "t_f": t_f, "t_w": t_w, "r": r, "n_r": 16},
            (-b / 2.0, -h / 2.0),
            b,
        )

        _ec3, _ = section_ec3(
            "channel",
            material.yield_stress_pa,
            meshed["area"],
            fabrication=fabrication,
            h=h,
            b=b,
            t_f=t_f,
            t_w=t_w,
            r=r,
            classify_for=classify_for,
        )

        return Section(
            name=name,
            material=material,
            h=h,
            b=b,
            shape_path=shape_path,
            ec3=_ec3,
            **meshed,
        )._classified(material, classify_for)

    @staticmethod
    def create_chs(
        name: str,
        material: Material,
        diameter: float,
        thickness: float,
        n: int = 64,
        fabrication: str = "hot_finished",
        classify_for: Optional[str] = None,
    ) -> "Section":
        """
        Static method to create a Circular Hollow Section (CHS).

        Parameters:
            name (str): Name of the section (e.g., "CHS 168/5/H").
            material (Material): Material used for the section.
            diameter (float): Outside diameter of the CHS (same units you use elsewhere).
            thickness (float): Wall thickness of the CHS (same units).
            n (int): Number of points used to discretize the circle (for drawing & meshing).
            fabrication (str): "hot_finished" (EN 10210, buckling curve a) or "cold_formed" (EN 10219,
                curve c). The sizes do not tell which.

        Returns:
            Section: A Section object representing the CHS profile.
        """
        # Optional shape path (if you have a matching helper; otherwise we fall back to None)
        shape_path = None
        try:
            shape_commands = ShapePath.create_chs_profile(d=diameter, t=thickness, n=n)
            shape_path = ShapePath(name=name, shape_commands=shape_commands)
        except AttributeError:
            shape_path = None

        meshed = Section._meshed(
            "circular_hollow_section",
            {"d": diameter, "t": thickness, "n": n},
            (-diameter / 2.0, -diameter / 2.0),
            diameter,
        )

        _ec3, _ = section_ec3(
            "chs",
            material.yield_stress_pa,
            meshed["area"],
            fabrication=fabrication,
            d=diameter,
            t=thickness,
            classify_for=classify_for,
        )

        return Section(
            name=name,
            material=material,
            h=float(diameter),
            b=float(diameter),
            shape_path=shape_path,
            ec3=_ec3,
            profile=_profile("RoundHollow", t_w=thickness),
            **meshed,
        )._classified(material, classify_for)

    @staticmethod
    def create_he(
        name: str,
        material: Material,
        h: float,
        b: float,
        t_f: float,
        t_w: float,
        r: float,
        classify_for: Optional[str] = None,
        length_unit: str = "m",
    ) -> "Section":
        """
        Static method to create an HE (wide-flange H) section.
        Geometry is an I/H shape with given dimensions. For series like HEA/HEB/HEM,
        pass the actual dimensions for height (h), flange width (b), flange thickness (t_f),
        web thickness (t_w) and root radius (r).

        Parameters:
            name (str): Name of the section (e.g., "HE 160 B").
            material (Material): Material used for the section.
            h (float): Total section height.
            b (float): Flange width.
            t_f (float): Flange thickness.
            t_w (float): Web thickness.
            r (float): Root fillet radius.
            length_unit (str): The unit the dimensions are in, the model's lengthUnit. The
                buckling curves depend on the flange thickness in mm (EN 1993-1-1 Table 6.2).

        Returns:
            Section: A Section object representing the HE profile.
        """
        # For drawing: an HE looks like your IPE path, so reuse if available; otherwise skip.
        shape_path = None
        try:
            shape_commands = ShapePath.create_he_profile(h=h, b=b, t_f=t_f, t_w=t_w, r=r)
        except AttributeError:
            try:
                # Fallback to IPE path generator (identical topology):
                shape_commands = ShapePath.create_ipe_profile(h=h, b=b, t_f=t_f, t_w=t_w, r=r)
            except AttributeError:
                shape_commands = None

        if shape_commands is not None:
            shape_path = ShapePath(name=name, shape_commands=shape_commands)

        meshed = Section._meshed(
            "i_section",
            {"d": h, "b": b, "t_f": t_f, "t_w": t_w, "r": r, "n_r": 16},
            (-b / 2.0, -h / 2.0),
            b,
        )

        _ec3, _ = section_ec3(
            "i",
            material.yield_stress_pa,
            meshed["area"],
            fabrication="hot_rolled",
            h=h,
            b=b,
            t_f=t_f,
            t_w=t_w,
            r=r,
            classify_for=classify_for,
            length_unit=length_unit,
        )

        return Section(
            name=name,
            material=material,
            h=h,
            b=b,
            shape_path=shape_path,
            ec3=_ec3,
            profile=_profile("IShape", t_f=t_f, t_w=t_w, r=r),
            **meshed,
        )._classified(material, classify_for, length_unit)

    def plot(self, show_nodes: bool = True):
        """
        Plots the cross-section of the section.
        - If `shape_path` is defined, it delegates the plot to `shape_path.plot`.
        - Otherwise, it plots a placeholder message.

        Parameters:
        show_nodes (bool): Whether to display node numbers if shape_path is used. Default is True.
        """
        if self.shape_path:
            self.shape_path.plot(show_nodes=show_nodes)
        else:
            print(f"No shape_path defined for Section: {self.name}. Plotting not available.")
            plt.figure()
            plt.text(0.5, 0.5, "No Shape Defined", fontsize=20, ha="center", va="center")
            plt.title(f"Section: {self.name}")
            plt.axis("off")
            plt.show()

    @staticmethod
    def create_rhs(
        name: str,
        material: Material,
        h: float,
        b: float,
        t: float,
        r_out: float = 0.0,
        fabrication: str = "hot_finished",
        classify_for: Optional[str] = None,
        r_in: Optional[float] = None,
    ) -> "Section":
        """
        Create a Rectangular Hollow Section (RHS). Also suitable for SHS when h == b.

        Parameters:
            name: Name of the section (e.g., "RHS 200x100x6").
            material: Material used for the section.
            h: Total height.
            b: Total width.
            t: Wall thickness.
            r_out: Outer corner radius (0 for sharp corners).
            fabrication: "hot_finished" (EN 10210, buckling curve a), "cold_formed" (EN 10219,
                curve c) or "welded" from plates (curve b). The sizes do not tell which.
            r_in: Inner corner radius. None gives r_out - t, the concentric corner of a
                cold-formed tube; a hot-finished one (EN 10210-2) is 1.5t outside, 1.0t inside.

        Returns:
            Section: A Section object representing the RHS profile.
        """
        shape_commands = ShapePath.create_rhs_profile(h=h, b=b, t=t, r_out=r_out, r_in=r_in)
        shape_path = ShapePath(name=name, shape_commands=shape_commands)

        if r_in is not None and (r_in < 0.0 or r_out - r_in >= (2.0 + math.sqrt(2.0)) * t):
            raise ValueError(
                f"r_in={r_in} with r_out={r_out} and t={t}: the hole's corner would cut through the "
                "outer corner. Keep r_in >= 0 and r_out - r_in below 3.414 t."
            )
        params = {"d": h, "b": b, "t": t, "r_out": r_out, "n_r": 16}
        concentric = max(r_out - t, 0.0)
        if r_in is None or math.isclose(r_in, concentric, rel_tol=1e-12, abs_tol=1e-15):
            meshed = Section._meshed("rectangular_hollow_section", params, (-b / 2.0, -h / 2.0), max(b, h))
        else:
            meshed = Section._meshed(
                "rhs_two_radii", {**params, "r_in": r_in}, (-b / 2.0, -h / 2.0), max(b, h)
            )

        _ec3, _ = section_ec3(
            "rhs",
            material.yield_stress_pa,
            meshed["area"],
            fabrication=fabrication,
            h=h,
            b=b,
            t=t,
            r=r_out,
            classify_for=classify_for,
        )

        return Section(
            name=name,
            material=material,
            h=h,
            b=b,
            shape_path=shape_path,
            ec3=_ec3,
            profile=_profile("RectHollow", t_w=t, r=r_out or None, welded=fabrication == "welded"),
            **meshed,
        )._classified(material, classify_for)

    @staticmethod
    def create_shs(
        name: str,
        material: Material,
        b: float,
        t: float,
        r_out: float = 0.0,
        fabrication: str = "hot_finished",
        classify_for: Optional[str] = None,
        r_in: Optional[float] = None,
    ) -> "Section":
        """
        Create a Square Hollow Section (SHS). Convenience wrapper around create_rhs.

        Parameters:
            name: Name of the section (e.g., "SHS 100x100x6").
            material: Material used for the section.
            b: Side length.
            t: Wall thickness.
            r_out: Outer corner radius.
            fabrication: As in :meth:`create_rhs`.
            r_in: Inner corner radius; None gives r_out - t.

        Returns:
            Section: A Section object representing the SHS profile.
        """
        return Section.create_rhs(
            name=name,
            material=material,
            h=b,
            b=b,
            t=t,
            r_out=r_out,
            fabrication=fabrication,
            classify_for=classify_for,
            r_in=r_in,
        )

    @staticmethod
    def create_rectangular_section(
        name: str,
        material: Material,
        h: float,
        b: float,
        reinforcement: Optional[SectionReinforcement] = None,
    ) -> "Section":
        """A solid rectangle: a timber joist, a glulam beam, a concrete beam or column, a steel flat bar.

        Closed-form properties, no mesh. h is the depth, along local y, so bending
        about local z is the strong axis (i_z = b·h³/12), as for the library I-sections.
        The EC3 block (buckling curves c/c/d, "solid") and the ``profile`` the AISC 360
        check needs are added only for a steel material: the solver's steel checks report
        any other member NotChecked.

        Parameters:
            name: Name of the section (e.g., "C24 75x225").
            material: Material used for the section.
            h: Depth (m).
            b: Width (m).
            reinforcement: Bars and links of a concrete section, which
                ``unity_checks.ec2_concrete_check`` and ``aci318_concrete_check`` read
                (``SectionReinforcement.rectangular(h, b, ...)`` places them).
        """
        if not (h > 0 and b > 0):
            raise ValueError("a rectangle needs a positive depth h and width b.")
        area = b * h
        ec3 = profile = None
        if is_steel_like(material):
            ec3, _ = section_ec3("solid", material.yield_stress_pa, area, h=h, b=b)
            profile = _profile("SolidRect")
        return Section(
            name=name,
            material=material,
            h=h,
            b=b,
            area=area,
            i_z=b * h**3 / 12.0,
            i_y=h * b**3 / 12.0,
            j=Section._rectangle_torsion_constant(h, b),
            wel_z=b * h**2 / 6.0,
            wel_y=h * b**2 / 6.0,
            wpl_z=b * h**2 / 4.0,
            wpl_y=h * b**2 / 4.0,
            # Timoshenko's 5/6 for a rectangle, either direction.
            a_sy=5.0 / 6.0 * area,
            a_sz=5.0 / 6.0 * area,
            y_s=0.0,
            z_s=0.0,
            centroid_y=0.0,
            centroid_z=0.0,
            shape_path=ShapePath(name=name, shape_commands=ShapePath.create_rectangle_profile(h=h, b=b)),
            ec3=ec3,
            profile=profile,
            reinforcement=reinforcement,
        )

    @staticmethod
    def create_circular_section(
        name: str,
        material: Material,
        d: float,
        reinforcement: Optional[SectionReinforcement] = None,
    ) -> "Section":
        """A solid circle: a round concrete column or pile, a timber pole, a steel bar.

        Closed-form properties, no mesh. The EC3 block (buckling curves c/c/d,
        "solid") and the ``profile`` the AISC 360 check needs are added only for a
        steel material.

        Parameters:
            name: Name of the section (e.g., "D400").
            material: Material used for the section.
            d: Diameter (m).
            reinforcement: Bars and hoops of a concrete section, which
                ``unity_checks.ec2_concrete_check`` reads
                (``SectionReinforcement.circular(d, ...)`` places them).
        """
        if not d > 0:
            raise ValueError("a circle needs a positive diameter d.")
        area = math.pi * d**2 / 4.0
        inertia = math.pi * d**4 / 64.0
        ec3 = profile = None
        if is_steel_like(material):
            ec3, _ = section_ec3("solid", material.yield_stress_pa, area, h=d, b=d)
            profile = _profile("SolidRound")
        return Section(
            name=name,
            material=material,
            h=d,
            b=d,
            area=area,
            i_z=inertia,
            i_y=inertia,
            j=2.0 * inertia,
            wel_z=2.0 * inertia / d,
            wel_y=2.0 * inertia / d,
            wpl_z=d**3 / 6.0,
            wpl_y=d**3 / 6.0,
            # Timoshenko's 0.9 for a circle.
            a_sy=0.9 * area,
            a_sz=0.9 * area,
            y_s=0.0,
            z_s=0.0,
            centroid_y=0.0,
            centroid_z=0.0,
            shape_path=ShapePath(name=name, shape_commands=ShapePath.create_circle_profile(d)),
            ec3=ec3,
            profile=profile,
            reinforcement=reinforcement,
        )

    @staticmethod
    def create_t_section(
        name: str,
        material: Material,
        h: float,
        b: float,
        h_f: float,
        b_w: float,
        reinforcement: Optional[SectionReinforcement] = None,
    ) -> "Section":
        """A concrete T: a floor beam with the strip of slab that works with it.

        The flange is at the +y side, the top of a member along global X with no
        roll. The checks count all of ``b``: give the effective width of EN 1992-1-1
        §5.3.2.1, which depends on the span.

        Parameters:
            name: Name of the section (e.g., "T 1200x500").
            material: Material used for the section.
            h: Depth over the flange and the web (m).
            b: Width of the flange (m).
            h_f: Thickness of the flange (m).
            b_w: Width of the web (m).
            reinforcement: Bars and links, which ``unity_checks.ec2_concrete_check``
                reads (``SectionReinforcement.tee(h, b, h_f, b_w, ...)`` places them).
        """
        if not (0 < h_f < h and 0 < b_w < b):
            raise ValueError("a T needs 0 < h_f < h and 0 < b_w < b.")
        meshed = Section._meshed(
            "tee_section",
            {"d": h, "b": b, "t_f": h_f, "t_w": b_w, "r": 0.0, "n_r": 1},
            (-b / 2.0, -tee_centroid(h, b, h_f, b_w)),
            max(h, b),
        )
        return Section(
            name=name,
            material=material,
            h=h,
            b=b,
            shape_path=ShapePath(name=name, shape_commands=ShapePath.create_t_profile(h, b, h_f, b_w)),
            reinforcement=reinforcement,
            **meshed,
        )

    @staticmethod
    def _rectangle_torsion_constant(h: float, b: float) -> float:
        """Saint-Venant J of a solid rectangle, from the exact series (Timoshenko & Goodier).

        J = a·c³/3 · [1 − (192/π⁵)(c/a) Σ tanh(nπa/2c)/n⁵], n odd, a ≥ c. The terms
        fall as 1/n⁵, so twenty of them leave an error far below 1e-12.
        """
        a, c = max(h, b), min(h, b)
        series = sum(math.tanh(n * math.pi * a / (2.0 * c)) / n**5 for n in range(1, 41, 2))
        return a * c**3 / 3.0 * (1.0 - 192.0 / math.pi**5 * (c / a) * series)

    @staticmethod
    def create_angle_section(
        name: str,
        material: Material,
        h: float,
        b: float,
        t: float,
        r_root: float = 0.0,
        r_toe: float = 0.0,
        classify_for: Optional[str] = None,
    ) -> "Section":
        """
        Create an angle (L) section.

        Parameters:
            name: Name of the section (e.g., "L 100x100x10").
            material: Material used for the section.
            h: Height of the vertical leg.
            b: Width of the horizontal leg.
            t: Uniform thickness.
            r_root: Root radius at the inner corner.
            r_toe: Toe radius at tips.

        Returns:
            Section: A Section object representing the angle profile.
        """
        shape_commands = ShapePath.create_angle_profile(
            h=h,
            b=b,
            t=t,
            r_root=r_root,
            r_toe=r_toe,
        )
        shape_path = ShapePath(name=name, shape_commands=shape_commands)

        meshed = Section._meshed(
            "angle_section",
            {"d": h, "b": b, "t": t, "r_r": r_root, "r_t": r_toe, "n_r": 16},
            tuple(-c for c in ShapePath.angle_heel_to_centroid(h, b, t)),
            max(h, b),
        )

        _ec3, _ = section_ec3(
            "angle",
            material.yield_stress_pa,
            meshed["area"],
            fabrication="hot_rolled",
            h=h,
            b=b,
            t=t,
            r=r_root,
            classify_for=classify_for,
        )

        return Section(
            name=name,
            material=material,
            h=h,
            b=b,
            shape_path=shape_path,
            ec3=_ec3,
            **meshed,
        )._classified(material, classify_for)

    @staticmethod
    def create_welded_i_section(
        name: str,
        material: Material,
        h: float,
        b: float,
        t_f: float,
        t_w: float,
        classify_for: Optional[str] = None,
        length_unit: str = "m",
    ) -> "Section":
        """
        Create a welded I-section (no root radius). Built from plates.

        Parameters:
            name: Name of the section (e.g., "Welded I 500x200x10x16").
            material: Material used for the section.
            h: Total height.
            b: Flange width.
            t_f: Flange thickness.
            t_w: Web thickness.
            length_unit: The unit the dimensions are in, the model's lengthUnit. The buckling
                curves depend on the flange thickness in mm (EN 1993-1-1 Table 6.2).

        Returns:
            Section: A Section object representing the welded I profile.
        """
        shape_commands = ShapePath.create_welded_i_profile(
            h=h,
            b=b,
            t_f=t_f,
            t_w=t_w,
        )
        shape_path = ShapePath(name=name, shape_commands=shape_commands)

        meshed = Section._meshed(
            "i_section",
            {"d": h, "b": b, "t_f": t_f, "t_w": t_w, "r": 0.0, "n_r": 1},
            (-b / 2.0, -h / 2.0),
            b,
        )

        _ec3, _ = section_ec3(
            "i",
            material.yield_stress_pa,
            meshed["area"],
            fabrication="welded",
            h=h,
            b=b,
            t_f=t_f,
            t_w=t_w,
            classify_for=classify_for,
            length_unit=length_unit,
        )

        return Section(
            name=name,
            material=material,
            h=h,
            b=b,
            shape_path=shape_path,
            ec3=_ec3,
            profile=_profile("IShape", t_f=t_f, t_w=t_w, welded=True),
            **meshed,
        )._classified(material, classify_for, length_unit)

    @staticmethod
    def create_cfs_c(
        name: str,
        material: Material,
        h: float,
        b: float,
        lip: float,
        t: float,
        r_out: float = 0.0,
        classify_for: Optional[str] = None,
    ) -> "Section":
        """
        Create a cold-formed steel C-section (lipped channel).

        Parameters:
            name: Name of the section (e.g., "C 200x75x20x2.0").
            material: Material used for the section.
            h: Total depth.
            b: Flange width.
            lip: Lip length (0 for unlipped).
            t: Wall thickness.
            r_out: Outer bend radius.

        Returns:
            Section: A Section object representing the cold-formed C profile.
        """
        shape_commands = ShapePath.create_cfs_c_profile(
            h=h,
            b=b,
            lip=lip,
            t=t,
            r_out=r_out,
        )
        shape_path = ShapePath(name=name, shape_commands=shape_commands)

        meshed = Section._meshed(
            "cee_section",
            {"d": h, "b": b, "l": lip, "t": t, "r_out": r_out, "n_r": 16},
            (0.0, -h / 2.0),
            max(h, b),
        )

        _ec3, _ = section_ec3(
            "channel",
            material.yield_stress_pa,
            meshed["area"],
            fabrication="cold_formed",
            h=h,
            b=b,
            t_f=t,
            t_w=t,
            r=r_out,
            classify_for=classify_for,
        )

        return Section(
            name=name,
            material=material,
            h=h,
            b=b,
            shape_path=shape_path,
            ec3=_ec3,
            **meshed,
        )._classified(material, classify_for)

    @staticmethod
    def create_cfs_z(
        name: str,
        material: Material,
        h: float,
        b_top: float,
        b_bot: float,
        lip: float,
        t: float,
        r_out: float = 0.0,
        classify_for: Optional[str] = None,
    ) -> "Section":
        """
        Create a cold-formed steel Z-section (lipped zed).

        Parameters:
            name: Name of the section (e.g., "Z 200x75x75x20x2.0").
            material: Material used for the section.
            h: Total depth.
            b_top: Top flange width.
            b_bot: Bottom flange width.
            lip: Lip length (0 for unlipped).
            t: Wall thickness.
            r_out: Outer bend radius.

        Returns:
            Section: A Section object representing the cold-formed Z profile.
        """
        shape_commands = ShapePath.create_cfs_z_profile(
            h=h,
            b_top=b_top,
            b_bot=b_bot,
            lip=lip,
            t=t,
            r_out=r_out,
        )
        shape_path = ShapePath(name=name, shape_commands=shape_commands)

        meshed = Section._meshed(
            "zed_as_drawn",
            {"d": h, "b_top": b_top, "b_bot": b_bot, "lip": lip, "t": t, "r_out": r_out, "n_r": 16},
            (t / 2.0, -h / 2.0),
            max(h, b_top, b_bot),
        )

        return Section(
            name=name,
            material=material,
            h=h,
            b=max(b_top, b_bot),
            shape_path=shape_path,
            **meshed,
        )

    @staticmethod
    def from_name(name: str, material: Material, length_unit: str = "m") -> "Section":
        """
        Create a standard section by name from the built-in library.

        Supports European steel profiles per EN 10365 and common hollow sections,
        and British Steel's UB / UC / PFC and ASTM W / HP sections (datasheet values).
        The values are in m; ``length_unit`` ("mm", "in", "ft", ...) gives them in the
        model's own length unit instead.

        Examples:
            Section.from_name("IPE200", steel)
            Section.from_name("HEA160", steel)
            Section.from_name("HEB300", steel)
            Section.from_name("RHS 200x100x6", steel)
            Section.from_name("SHS 100x100x6", steel)
            Section.from_name("L 100x100x10", steel)
            Section.from_name("CHS 168.3x5", steel)
            Section.from_name("UPE200", steel)
            Section.from_name("UB 457x191x67", steel)   # "UKB 457x191x67" also works
            Section.from_name("PFC 300x100x46", steel)
            Section.from_name("W10X22", steel)

        Parameters:
            name: Standard section designation.
            material: Material object.

        Returns:
            Section: Fully constructed section with geometry and properties.

        Raises:
            ValueError: If the profile name is not found in the library.
        """
        from ..sections.steel_sections_en import resolve_section

        section = resolve_section(name, material)
        if length_unit != "m":
            section._to_length_unit(length_unit)
        return section

    # The power of length of each value in an `ec3` block and a `profile`.
    _EC3_LENGTH_POWER = {"a_eff": 2, "wel_y_eff": 3, "wel_z_eff": 3, "z_j": 1, "a_v_y": 2, "a_v_z": 2}
    _PROFILE_LENGTHS = ("t_f", "t_w", "r", "k_des")

    def _to_length_unit(self, length_unit: str) -> None:
        """Rescale a library section, in m, into ``length_unit``."""
        from ..settings.units_settings import LENGTH_TO_M

        if length_unit not in LENGTH_TO_M:
            raise ValueError(f"Unknown length_unit '{length_unit}'. Known: {', '.join(LENGTH_TO_M)}.")
        k = 1.0 / LENGTH_TO_M[length_unit]
        for key, power in _LENGTH_POWER.items():
            value = getattr(self, key, None)
            if value is not None:
                setattr(self, key, value * k**power)
        for key in ("h", "b"):
            value = getattr(self, key, None)
            if value is not None:
                setattr(self, key, value * k)
        if self.ec3:
            self.ec3 = {
                key: (
                    value * k ** Section._EC3_LENGTH_POWER[key]
                    if key in Section._EC3_LENGTH_POWER and value is not None
                    else value
                )
                for key, value in self.ec3.items()
            }
        if self.profile:
            self.profile = {
                key: (value * k if key in Section._PROFILE_LENGTHS else value)
                for key, value in self.profile.items()
            }
        self.si_library = False
        # The curves were read off the dimensions in m; they hold for them in any unit.
        self.curve_length_unit = length_unit

    @staticmethod
    def list_available(series: Optional[str] = None) -> list:
        """
        List available section names in the built-in library.

        Parameters:
            series: Optional filter, e.g. "IPE", "HEA", "RHS", "SHS", "L", "CHS", "UPE",
                    "UB", "UC", "PFC", "W", "HP".
                    If None, returns all available sections.

        Returns:
            List of section name strings.
        """
        from ..sections.steel_sections_en import list_sections

        return list_sections(series)
