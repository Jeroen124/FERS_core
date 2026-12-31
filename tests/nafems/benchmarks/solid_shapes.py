"""Closed surfaces for the benchmarks on solid bodies."""

import numpy as np


def swept(lines, face):
    """What lies between two lines of points that are carried along a path.

    ``lines[k]`` is the inner and the outer line at step ``k``, as points in space.
    ``face(side, i, k)`` numbers a piece ``i`` of the lines at step ``k`` of the path, where
    ``side`` is ``inner``, ``outer``, ``first`` or ``last`` (where the lines begin and end), or
    ``below`` or ``above`` (where the path does). Returns points, triangles and their faces.
    """
    points = np.array(lines, dtype=float)
    steps, _, many, _ = points.shape
    at = np.arange(steps * 2 * many).reshape(steps, 2, many)
    triangles, faces = [], []

    def quad(a, b, c, d, number):
        triangles.extend([(a, b, c), (a, c, d)])
        faces.extend([number, number])

    for i in range(many - 1):
        for k in range(steps - 1):
            (a, d), (b, c) = at[k, 0, i : i + 2], at[k + 1, 0, i : i + 2]
            quad(a, b, c, d, face("inner", i, k))
            (a, d), (b, c) = at[k, 1, i : i + 2], at[k + 1, 1, i : i + 2]
            quad(d, c, b, a, face("outer", i, k))
        quad(at[0, 0, i], at[0, 0, i + 1], at[0, 1, i + 1], at[0, 1, i], face("below", i, 0))
        quad(at[-1, 1, i], at[-1, 1, i + 1], at[-1, 0, i + 1], at[-1, 0, i], face("above", i, steps - 2))
    for k in range(steps - 1):
        quad(at[k, 0, 0], at[k, 1, 0], at[k + 1, 1, 0], at[k + 1, 0, 0], face("first", 0, k))
        quad(at[k + 1, 0, -1], at[k + 1, 1, -1], at[k, 1, -1], at[k, 0, -1], face("last", many - 2, k))

    points, triangles = points.reshape(-1, 3), np.array(triangles)
    a, b, c = (points[triangles[:, j]] for j in range(3))
    if np.einsum("ij,ij->", a, np.cross(b, c)) < 0:
        triangles = triangles[:, ::-1]
    return points, triangles, faces
