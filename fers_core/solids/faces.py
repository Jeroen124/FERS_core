"""What the numbered faces of a solid body are: flat, round or bent, where and how large."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Iterable, List, Optional, Tuple, Union

import numpy as np

Point = Tuple[float, float, float]

# A flat face turns by less than half a degree, the wall of a hole stands square to its axis within
# as much, and it lies this near to a circle, over its radius.
_FLAT = np.cos(np.radians(0.5))
_ROUND = 0.01
# Many a STEP file has a hole as two halves; a wall that goes less far round is a rounded inner corner.
_HALF = np.radians(175.0)


@dataclass(frozen=True)
class SolidFace:
    """One face of a :class:`SolidBody`. ``normal`` points out of the body and is that of a flat
    face; ``radius``, ``axis`` and ``hole`` (the wall of a hole, or at least half of it) are those
    of a round one."""

    number: int
    kind: str
    area: float
    centre: Point
    normal: Optional[Point] = None
    radius: Optional[float] = None
    axis: Optional[Point] = None
    hole: bool = False


def face_numbers(faces: Union[int, Iterable[int]]) -> List[int]:
    return [int(face) for face in ([faces] if isinstance(faces, (int, np.integer)) else faces)]


def _point(values: np.ndarray) -> Point:
    x, y, z = (round(float(value), 12) + 0.0 for value in values)
    return x, y, z


def faces_of(points: np.ndarray, triangles: np.ndarray, numbers: np.ndarray) -> List[SolidFace]:
    found: Dict[int, SolidFace] = {}
    corners = points[triangles]
    across = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])
    doubled = np.linalg.norm(across, axis=1)
    for number in np.unique(numbers):
        own = numbers == number
        size = doubled[own] / 2.0
        area = float(size.sum())
        middles = corners[own].mean(axis=1)
        centre = size @ middles / area
        normals = across[own] / np.maximum(doubled[own], 1e-300)[:, None]
        mean = across[own].sum(axis=0)
        long = np.linalg.norm(mean)
        if long > 0.0 and (normals @ mean / long).min() > _FLAT:
            found[number] = SolidFace(int(number), "flat", area, _point(centre), normal=_point(mean / long))
            continue
        found[number] = _bent(int(number), area, centre, corners[own].reshape(-1, 3), middles, normals, size)
    return [found[number] for number in sorted(found)]


def _bent(number, area, centre, points, middles, normals, size) -> SolidFace:
    """A round wall has an axis that all its normals are square to, and lies on a circle about it."""
    ways, turned = np.linalg.eigh(normals.T @ (normals * size[:, None]))
    axis = turned[:, 0]
    if np.abs(normals @ axis).max() < 1.0 - _FLAT + 0.01:
        u, v = turned[:, 1], turned[:, 2]
        x, y = points @ u, points @ v
        (a, b, c), *_ = np.linalg.lstsq(
            np.column_stack([2.0 * x, 2.0 * y, np.ones(len(x))]), x * x + y * y, rcond=None
        )
        radius = float(np.sqrt(max(c + a * a + b * b, 0.0)))
        if radius > 0.0 and np.abs(np.hypot(x - a, y - b) - radius).max() < _ROUND * radius:
            on_axis = a * u + b * v + (centre @ axis) * axis
            outwards = np.sum(normals * (middles - on_axis), axis=1) @ size
            around = np.sort(np.arctan2(y - b, x - a))
            turn = 2.0 * np.pi - np.diff(np.append(around, around[0] + 2.0 * np.pi)).max()
            axis = axis * np.sign(axis[np.argmax(np.abs(axis))])
            return SolidFace(
                number,
                "round",
                area,
                _point(on_axis),
                radius=radius,
                axis=_point(axis),
                hole=bool(outwards < 0.0 and turn > _HALF),
            )
    return SolidFace(number, "bent", area, _point(centre))
