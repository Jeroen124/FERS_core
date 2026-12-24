from math import pi
from typing import Any, Dict, Optional, Tuple

Layer = Tuple[float, float, float]

LAYERS = ("z_negative_x", "z_negative_y", "z_positive_x", "z_positive_y")
SPANS = {"x": "AlongX", "y": "AlongY"}


class PlateReinforcement:
    """The bars of a concrete slab, which the EN 1992-1-1 and ACI 318-19 checks read.

    One layer per face and direction: ``z_negative_x``, ``z_negative_y``,
    ``z_positive_x`` and ``z_positive_y``, each ``(diameter, spacing,
    axis_distance)`` in the model's length unit. The bars of a layer run along
    the plate's local x or y (``local_x_direction``). −z and +z are the plate's
    faces: local z is the normal of its node order, so −z is the underside of a
    slab whose nodes run counter-clockwise seen from above. ``axis_distance`` is
    from the layer's own face to the centre of its bars. ``f_yk`` (f_y of ACI
    318) is in the model's pressure unit; omitted, the EN check takes 500 MPa
    (B500) and the ACI check 60,000 psi (Grade 60).

    ``one_way_span`` is ``"x"`` or ``"y"`` for a slab that spans one way along
    that local axis: the bars along the other axis are then its secondary
    reinforcement, a fifth of the principal bars at least (EN 1992-1-1
    §9.3.1.1(2)), or its shrinkage and temperature bars (ACI 318 §24.4).
    Omitted, the bars of both directions are principal ones; the check does not
    guess a span from the moments.

    The analysis does not read it: the solve runs on the plain concrete plate.
    """

    def __init__(
        self,
        *,
        z_negative_x: Optional[Layer] = None,
        z_negative_y: Optional[Layer] = None,
        z_positive_x: Optional[Layer] = None,
        z_positive_y: Optional[Layer] = None,
        f_yk: Optional[float] = None,
        one_way_span: Optional[str] = None,
    ):
        if one_way_span is not None and one_way_span not in SPANS:
            raise ValueError("one_way_span is 'x' or 'y'.")
        given = (z_negative_x, z_negative_y, z_positive_x, z_positive_y)
        self.layers: Dict[str, Layer] = {}
        for name, layer in zip(LAYERS, given):
            if layer is None:
                continue
            diameter, spacing, axis_distance = (float(v) for v in layer)
            if not (diameter > 0 and spacing > 0 and axis_distance > 0):
                raise ValueError(f"{name} needs a positive diameter, spacing and axis distance.")
            self.layers[name] = (diameter, spacing, axis_distance)
        self.f_yk = f_yk
        self.one_way_span = one_way_span

    @classmethod
    def from_cover(
        cls,
        cover: float,
        *,
        z_negative: Optional[Dict[str, Tuple[float, float]]] = None,
        z_positive: Optional[Dict[str, Tuple[float, float]]] = None,
        outer: str = "x",
        f_yk: Optional[float] = None,
        one_way_span: Optional[str] = None,
    ) -> "PlateReinforcement":
        """Layers from the cover to the bars nearest each face.

        ``z_negative`` and ``z_positive`` are ``{"x": (diameter, spacing), "y":
        (diameter, spacing)}`` for a face, either direction optional. The bars
        along ``outer`` lie nearest the face and the other direction's bars lie
        on them.
        """
        if outer not in ("x", "y"):
            raise ValueError("outer is 'x' or 'y'.")
        inner = "y" if outer == "x" else "x"
        layers: Dict[str, Layer] = {}
        for face, bars in (("z_negative", z_negative), ("z_positive", z_positive)):
            if not bars:
                continue
            unknown = set(bars) - {"x", "y"}
            if unknown:
                raise ValueError(f"Unknown direction(s): {', '.join(sorted(unknown))}.")
            below = 0.0
            for direction in (outer, inner):
                if direction not in bars:
                    continue
                diameter, spacing = bars[direction]
                layers[f"{face}_{direction}"] = (diameter, spacing, cover + below + diameter / 2.0)
                below += diameter
        return cls(f_yk=f_yk, one_way_span=one_way_span, **layers)

    def area(self, layer: str) -> float:
        """Steel area per unit width of a layer; 0 where there is none."""
        if layer not in LAYERS:
            raise ValueError(f"Unknown layer '{layer}'. Known: {', '.join(LAYERS)}.")
        if layer not in self.layers:
            return 0.0
        diameter, spacing, _ = self.layers[layer]
        return pi * diameter**2 / 4.0 / spacing

    def to_dict(self) -> Dict[str, Any]:
        data: Dict[str, Any] = {
            name: {"diameter": d, "spacing": s, "axis_distance": a} for name, (d, s, a) in self.layers.items()
        }
        if self.f_yk is not None:
            data["f_yk"] = self.f_yk
        if self.one_way_span is not None:
            data["one_way_span"] = SPANS[self.one_way_span]
        return data

    @classmethod
    def from_dict(cls, data: Optional[Dict[str, Any]]) -> Optional["PlateReinforcement"]:
        if data is None:
            return None
        layers = {
            name: (data[name]["diameter"], data[name]["spacing"], data[name]["axis_distance"])
            for name in LAYERS
            if data.get(name) is not None
        }
        span = next((key for key, value in SPANS.items() if value == data.get("one_way_span")), None)
        return cls(f_yk=data.get("f_yk"), one_way_span=span, **layers)
