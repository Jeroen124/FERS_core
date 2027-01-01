"""The closed surface of a part that is drawn as an outline with a thickness."""

from __future__ import annotations

import math
from typing import Iterable, List, Sequence, Tuple

import numpy as np

Point2 = Tuple[float, float]

# Degrees that one flat piece of a bend turns: between larger ones small elements find an edge.
TURN = 5.0


def _corner(corner: Sequence[float]) -> Tuple[Point2, float]:
    values = [float(value) for value in corner]
    if len(values) not in (2, 3) or not all(math.isfinite(value) for value in values):
        raise ValueError(f"A corner is (x, y), or (x, y, radius) to round it; got {tuple(corner)}.")
    if len(values) == 3 and values[2] < 0.0:
        raise ValueError(f"A corner cannot have a radius below zero; got {tuple(corner)}.")
    return (values[0], values[1]), values[2] if len(values) == 3 else 0.0


def _pieces(turn: float) -> int:
    return max(1, math.ceil(math.degrees(turn) / TURN - 1e-9))


def _around(corners: Iterable[Sequence[float]], what: str) -> List[List[Point2]]:
    """The sides and the rounded corners of an outline, each as its points without the last."""
    given = [_corner(corner) for corner in corners]
    if len(given) > 1 and given[0][0] == given[-1][0]:
        given.pop()
    if len(given) < 3:
        raise ValueError(f"{what} needs at least three corners.")
    count = len(given)
    # Per corner where its rounding starts and ends, and how far that is along both sides.
    rounded = []
    for i, (at, radius) in enumerate(given):
        before, after = given[i - 1][0], given[(i + 1) % count][0]
        u = np.subtract(before, at)
        v = np.subtract(after, at)
        long_u, long_v = np.hypot(*u), np.hypot(*v)
        if min(long_u, long_v) == 0.0:
            raise ValueError(f"{what} has the corner {at} twice in a row.")
        u, v = u / long_u, v / long_v
        opening = math.atan2(abs(u[0] * v[1] - u[1] * v[0]), float(u @ v))
        if opening < 1e-9:
            raise ValueError(f"{what} turns back on itself at {at}.")
        if radius == 0.0 or opening > math.pi - 1e-9:
            rounded.append((at, [], 0.0))
            continue
        reach = radius / math.tan(opening / 2.0)
        middle = at + (u + v) / np.hypot(*(u + v)) * radius / math.sin(opening / 2.0)
        start, end = at + u * reach, at + v * reach
        first = math.atan2(start[1] - middle[1], start[0] - middle[0])
        turned = math.pi - opening
        if u[0] * v[1] - u[1] * v[0] > 0.0:
            turned = -turned
        many = _pieces(abs(turned))
        arc = [tuple(start)]
        arc += [
            (
                float(middle[0] + radius * math.cos(first + turned * k / many)),
                float(middle[1] + radius * math.sin(first + turned * k / many)),
            )
            for k in range(1, many)
        ]
        arc.append(tuple(end))
        rounded.append((at, [(float(x), float(y)) for x, y in arc], reach))
    parts: List[List[Point2]] = []
    for i, (at, arc, reach) in enumerate(rounded):
        nearby, _, next_reach = rounded[(i + 1) % count]
        side = math.dist(at, nearby)
        left = side - reach - next_reach
        if left < -1e-9 * side:
            raise ValueError(
                f"{what}: the radii at {at} and {nearby} take {reach + next_reach:.6g} of the side "
                f"between them, which is {side:.6g} long."
            )
        if arc:
            parts.append(arc[:-1])
        if left > 1e-9 * side:
            parts.append([arc[-1] if arc else at])
    return parts


def _circle(circle: Sequence[float]) -> List[List[Point2]]:
    x, y, diameter = (float(value) for value in circle)
    if not diameter > 0.0:
        raise ValueError(f"A circle is (x, y, diameter); got {tuple(circle)}.")
    many = _pieces(2.0 * math.pi)
    turns = [2.0 * math.pi * k / many for k in range(many)]
    radius = diameter / 2.0
    return [[(x + radius * math.cos(turn), y + radius * math.sin(turn)) for turn in turns]]


def _parts(given: Iterable, what: str) -> List[List[Point2]]:
    if isinstance(given, (int, float, np.number)):
        raise ValueError(f"{what} is a number: holes is a list of holes, such as [(x, y, diameter)].")
    given = list(given)
    is_circle = len(given) == 3 and all(isinstance(value, (int, float, np.number)) for value in given)
    return _circle(given) if is_circle else _around(given, what)


def _area(ring: Sequence[Point2]) -> float:
    pairs = zip(ring, [*ring[1:], ring[0]])
    return sum(a[0] * b[1] - b[0] * a[1] for a, b in pairs) / 2.0


def _refuse_crossings(points: np.ndarray, rings: List[List[int]]) -> None:
    start = np.concatenate(rings)
    end = np.concatenate([np.roll(ring, -1) for ring in rings])
    a, b = points[start], points[end]
    low, high = np.minimum(a, b), np.maximum(a, b)

    def left(p, q, r):
        return np.sign((q[..., 0] - p[..., 0]) * (r[..., 1] - p[..., 1])
                       - (q[..., 1] - p[..., 1]) * (r[..., 0] - p[..., 0]))  # fmt: skip

    for i in range(len(a) - 1):
        others = np.arange(i + 1, len(a))
        meets = ((low[others] <= high[i]) & (high[others] >= low[i])).all(axis=1)
        others = others[meets & (start[others] != end[i]) & (end[others] != start[i])]
        c, d = a[others], b[others]
        crosses = (left(a[i], b[i], c) * left(a[i], b[i], d) <= 0) & (
            left(c, d, a[i]) * left(c, d, b[i]) <= 0
        )
        if crosses.any():
            x, y = (a[i] + b[i]) / 2.0
            raise ValueError(f"The outline crosses or touches itself or a hole near ({x:.6g}, {y:.6g}).")


def _refuse_misplaced(points: np.ndarray, rings: List[List[int]]) -> None:
    """A hole lies in the outline and in no other hole. No two of the rings meet."""
    a = points[np.concatenate(rings)]
    b = points[np.concatenate([np.roll(ring, -1) for ring in rings])]
    of = np.repeat(np.arange(len(rings)), [len(ring) for ring in rings])
    for i in range(1, len(rings)):
        x, y = points[rings[i][0]]
        sides = np.flatnonzero((a[:, 1] > y) != (b[:, 1] > y))
        share = (y - a[sides, 1]) / (b[sides, 1] - a[sides, 1])
        right = sides[a[sides, 0] + share * (b[sides, 0] - a[sides, 0]) > x]
        around = np.bincount(of[right], minlength=len(rings)) % 2 == 1
        if not around[0]:
            raise ValueError("A hole lies outside the outline.")
        if np.delete(around, [0, i]).any():
            raise ValueError("A hole lies in another one.")


def _joined(points: np.ndarray, outer: List[int], holes: List[List[int]]) -> List[int]:
    """One ring, counterclockwise, that runs in and out of every hole."""
    ring = list(outer)
    for hole in sorted(holes, key=lambda h: -points[h, 0].max()):
        at = int(np.argmax(points[hole, 0]))
        hole = hole[at:] + hole[:at]
        m = points[hole[0]]
        a, b = points[ring], points[np.roll(ring, -1)]
        # What a ray from the hole to the right meets first of the ring.
        with np.errstate(divide="ignore", invalid="ignore"):
            share = (m[1] - a[:, 1]) / (b[:, 1] - a[:, 1])
            x = a[:, 0] + share * (b[:, 0] - a[:, 0])
        # The inside is on the left of a side: only one that goes up looks at the hole.
        meets = (a[:, 1] <= m[1]) & (b[:, 1] >= m[1]) & (a[:, 1] < b[:, 1]) & (x >= m[0])
        side = int(np.argmin(np.where(meets, x, np.inf)))
        hit = np.array([x[side], m[1]])
        far = side if a[side, 0] > b[side, 0] else (side + 1) % len(ring)
        if np.array_equal(points[ring[far]], hit):
            best = far
        else:
            # The end of that side is seen from the hole, but for corners in between.
            triangle = np.array([m, hit, points[ring[far]]])
            if _area([tuple(p) for p in triangle]) < 0.0:
                triangle = triangle[::-1]
            inside = _within(points[ring], triangle)
            inside[far] = True
            away = points[ring] - m
            slope = np.where(inside, np.abs(away[:, 1]) / np.maximum(away[:, 0], 1e-300), np.inf)
            nearest = np.flatnonzero(slope <= slope.min() * (1.0 + 1e-12))
            best = int(nearest[np.argmin(np.hypot(*away[nearest].T))])
            best = _open_copy(points, ring, best, m)
        ring = ring[: best + 1] + hole + [hole[0]] + ring[best:]
    return ring


def _open_copy(points: np.ndarray, ring: List[int], at: int, seen_from: np.ndarray) -> int:
    """Of the places in ``ring`` with the point at ``at``, the one whose corner looks at a point."""
    for place in (i for i, point in enumerate(ring) if point == ring[at]):
        here = points[ring[place]]
        before = points[ring[place - 1]] - here
        after = points[ring[(place + 1) % len(ring)]] - here
        turn = math.atan2(before[1], before[0]) - math.atan2(after[1], after[0])
        look = seen_from - here
        to = math.atan2(look[1], look[0]) - math.atan2(after[1], after[0])
        if to % (2.0 * math.pi) <= turn % (2.0 * math.pi):
            return place
    return at


def _within(p: np.ndarray, triangle: np.ndarray) -> np.ndarray:
    a, b, c = triangle

    def left(q, r):
        return (r[0] - q[0]) * (p[:, 1] - q[1]) - (r[1] - q[1]) * (p[:, 0] - q[0]) >= 0.0

    return left(a, b) & left(b, c) & left(c, a)


def _goes_in(around: np.ndarray, i: int) -> bool:
    """Whether the corner at ``i`` of a counterclockwise ring is no ear: straight on or inwards."""
    (ax, ay), (bx, by), (cx, cy) = around[i - 1], around[i], around[(i + 1) % len(around)]
    return (bx - ax) * (cy - ay) - (by - ay) * (cx - ax) <= 0.0


def _triangles(points: np.ndarray, ring: List[int]) -> List[Tuple[int, int, int]]:
    """Cuts a counterclockwise ring into triangles, ear by ear."""
    left = np.array(ring)
    around = points[left]
    inner = np.array([_goes_in(around, i) for i in range(len(left))])
    found: List[Tuple[int, int, int]] = []
    start = 0
    while len(left) > 3:
        count = len(left)
        for step in range(count):
            i = (start + step) % count
            if inner[i]:
                continue
            sides = [i - 1, i, (i + 1) % count]
            triangle = around[sides]
            corners = around[inner]
            hides = _within(corners, triangle)
            hides[hides] = [not (triangle == corner).all(axis=1).any() for corner in corners[hides]]
            if not hides.any():
                break
        else:
            raise ValueError("The outline has sides that lie too near to each other.")
        found.append(tuple(int(at) for at in left[sides]))
        left, around, inner = (np.delete(of, i, axis=0) for of in (left, around, inner))
        for at in (i - 1, i % (count - 1)):
            inner[at] = _goes_in(around, at)
        # On from the other side of the ear, which keeps the triangles from all meeting in one point.
        start = (i + 1) % (count - 1)
    found.append(tuple(int(at) for at in left))
    return found


def drawn_out(outline, thickness: float, holes=()) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Points, triangles and the face of each: 1 below at z = 0, 2 on top, then around the outline
    from its first corner a face per side and per rounded corner, then the same per hole."""
    thickness = float(thickness)
    if not (thickness > 0.0 and math.isfinite(thickness)):
        raise ValueError("The thickness has to be above zero.")
    rings = [_parts(outline, "The outline"), *(_parts(hole, f"Hole {i}") for i, hole in enumerate(holes, 1))]
    flat: List[Point2] = []
    numbers: List[List[int]] = []
    triangles: List[Tuple[int, int, int]] = []
    faces: List[int] = []
    face = 3
    for place, parts in enumerate(rings):
        ring = [point for part in parts for point in part]
        clockwise = _area(ring) < 0.0
        first = len(flat)
        flat += ring
        own = list(range(first, len(flat)))
        at = 0
        for part in parts:
            for k in range(at, at + len(part)):
                a, b = 2 * own[k], 2 * own[(k + 1) % len(own)]
                # The material is on the left of the outline, and on the right of a hole.
                if clockwise != (place > 0):
                    a, b = b, a
                triangles += [(a, b, b + 1), (a, b + 1, a + 1)]
                faces += [face, face]
            at += len(part)
            face += 1
        numbers.append(own[::-1] if clockwise != (place > 0) else own)
    points = np.array(flat, dtype=float)
    _refuse_crossings(points, numbers)
    _refuse_misplaced(points, numbers)
    # Holes go clockwise, the outline the other way.
    for a, b, c in _triangles(points, _joined(points, numbers[0], numbers[1:])):
        triangles += [(2 * a, 2 * c, 2 * b), (2 * a + 1, 2 * b + 1, 2 * c + 1)]
        faces += [1, 2]
    space = np.zeros((2 * len(points), 3))
    space[::2, :2] = space[1::2, :2] = points
    space[1::2, 2] = thickness
    return space, np.array(triangles, dtype=int), np.array(faces, dtype=int)
