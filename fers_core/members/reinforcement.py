from math import pi
from typing import List, Optional, Sequence, Tuple

from ..settings.units_settings import LENGTH_TO_M

# Nominal diameters of ASTM A615/A706 bars, in inches.
US_BAR_DIAMETERS = {
    "#3": 0.375,
    "#4": 0.500,
    "#5": 0.625,
    "#6": 0.750,
    "#7": 0.875,
    "#8": 1.000,
    "#9": 1.128,
    "#10": 1.270,
    "#11": 1.410,
    "#14": 1.693,
    "#18": 2.257,
}


def us_bar(size: str, length_unit: str = "in") -> float:
    """Nominal diameter of a US reinforcing bar, "#3" to "#18", in the model's length unit."""
    if size not in US_BAR_DIAMETERS:
        raise ValueError(f"Unknown bar '{size}'. Known: {', '.join(US_BAR_DIAMETERS)}.")
    if length_unit not in LENGTH_TO_M:
        raise ValueError(f"Unknown length_unit '{length_unit}'. Known: {', '.join(LENGTH_TO_M)}.")
    return US_BAR_DIAMETERS[size] * LENGTH_TO_M["in"] / LENGTH_TO_M[length_unit]


class SectionReinforcement:
    """The reinforcement of a concrete section, which the EN 1992-1-1 and ACI 318-19 checks read.

    ``bars`` are ``(y, z, diameter)`` per longitudinal bar: its centre from the
    section's centroid in the section's local axes, in the model's length unit
    (``us_bar("#8")`` gives a US size's). ``links`` is ``{"diameter", "spacing",
    "legs_y", "legs_z"}``: legs along local y carry V_y, legs along local z carry
    V_z. ``f_yk`` (f_y of ACI 318) is in the model's pressure unit; omitted, the
    EN check takes 500 MPa (B500) and the ACI check 60,000 psi (Grade 60).

    The analysis does not read it: the solve runs on the gross concrete section.
    """

    def __init__(
        self,
        bars: Sequence[Tuple[float, float, float]],
        links: Optional[dict] = None,
        f_yk: Optional[float] = None,
    ):
        self.bars: List[Tuple[float, float, float]] = [(float(y), float(z), float(d)) for y, z, d in bars]
        if any(d <= 0 for _, _, d in self.bars):
            raise ValueError("a reinforcing bar needs a positive diameter.")
        if links is not None:
            unknown = set(links) - {"diameter", "spacing", "legs_y", "legs_z"}
            if unknown:
                raise ValueError(f"Unknown links field(s): {', '.join(sorted(unknown))}.")
            if not (links.get("diameter", 0) > 0 and links.get("spacing", 0) > 0):
                raise ValueError("links need a positive diameter and spacing.")
        self.links = dict(links) if links is not None else None
        self.f_yk = f_yk

    @classmethod
    def rectangular(
        cls,
        h: float,
        b: float,
        *,
        cover: float,
        bottom: Optional[Tuple[int, float]] = None,
        top: Optional[Tuple[int, float]] = None,
        sides: Optional[Tuple[int, float]] = None,
        link_diameter: Optional[float] = None,
        link_spacing: Optional[float] = None,
        link_legs_y: int = 2,
        link_legs_z: int = 2,
        f_yk: Optional[float] = None,
    ) -> "SectionReinforcement":
        """Bars in a solid rectangle of depth ``h`` (local y) and width ``b`` (local z).

        ``bottom`` and ``top`` are ``(number, diameter)`` in one layer at the −y and
        the +y face, spread evenly over the width. ``sides`` is ``(number, diameter)``
        per side face, spread evenly between the two layers. ``cover`` is to the
        links, or to the bars where there are none. For a member along global X
        with no roll, −y is the underside.
        """
        if (link_diameter is None) != (link_spacing is None):
            raise ValueError("links need both link_diameter and link_spacing.")
        inset = cover + (link_diameter or 0.0)
        bars: List[Tuple[float, float, float]] = []

        def layer(count: int, diameter: float, y: float) -> None:
            reach = b / 2.0 - inset - diameter / 2.0
            if reach < 0:
                raise ValueError("the cover leaves no width for the bars.")
            for i in range(count):
                z = 0.0 if count == 1 else -reach + 2.0 * reach * i / (count - 1)
                bars.append((y, z, diameter))

        def depth_of(diameter: float) -> float:
            y = h / 2.0 - inset - diameter / 2.0
            if y < 0:
                raise ValueError("the cover leaves no depth for the bars.")
            return y

        if bottom:
            layer(bottom[0], bottom[1], -depth_of(bottom[1]))
        if top:
            layer(top[0], top[1], depth_of(top[1]))
        if sides:
            count, diameter = sides
            low = -depth_of(bottom[1] if bottom else diameter)
            high = depth_of(top[1] if top else diameter)
            z = b / 2.0 - inset - diameter / 2.0
            for i in range(1, count + 1):
                y = low + (high - low) * i / (count + 1)
                bars.extend([(y, -z, diameter), (y, z, diameter)])
        links = None
        if link_diameter is not None:
            links = {
                "diameter": link_diameter,
                "spacing": link_spacing,
                "legs_y": link_legs_y,
                "legs_z": link_legs_z,
            }
        return cls(bars, links=links, f_yk=f_yk)

    @property
    def area(self) -> float:
        """Area of all longitudinal bars."""
        return sum(pi * d * d / 4.0 for _, _, d in self.bars)

    def to_dict(self) -> dict:
        data: dict = {"bars": [{"y": y, "z": z, "diameter": d} for y, z, d in self.bars]}
        if self.links is not None:
            data["links"] = dict(self.links)
        if self.f_yk is not None:
            data["f_yk"] = self.f_yk
        return data

    @classmethod
    def from_dict(cls, data: Optional[dict]) -> Optional["SectionReinforcement"]:
        if data is None:
            return None
        return cls(
            [(bar["y"], bar["z"], bar["diameter"]) for bar in data.get("bars", [])],
            links=data.get("links"),
            f_yk=data.get("f_yk"),
        )
