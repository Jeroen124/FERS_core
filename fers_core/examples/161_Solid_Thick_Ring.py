"""
161 - A Solid Body: a Thick Ring under Pressure
===============================================

A steel ring of 100 mm inside, 200 mm outside and 40 mm high, with a pressure of
100 MPa in its hole. The solver divides it into tetrahedra of ten nodes.

Nothing pushes the ring anywhere, but a solve needs something that holds it: one flat
face slides on a smooth plate, and springs too soft to matter keep it from drifting.

Cross-check:  Lamé's solution, with a and b the radius inside and outside

                  hoop stress inside    p (b² + a²) / (b² − a²)
                  hoop stress outside   2 p a² / (b² − a²)
                  the hole grows by     p a / E · ((b² + a²) / (b² − a²) + ν)

The model has fewer than the 1,000 solid elements of the Free tier.
"""

import numpy as np

from fers_core import FERS, MaterialLibrary, SolidBody, SolidLoad, SolidSupport

# Parameters
A, B = 0.050, 0.100  # radius inside and outside [m]
HEIGHT = 0.040  # [m]
PRESSURE = 100e6  # [Pa]

steel = MaterialLibrary.S355()
model = FERS()
ring = SolidBody.from_outline((0, 0, 2 * B), HEIGHT, steel, holes=[(0, 0, 2 * A)], mesh_size=0.02)
model.add_solid_body(ring)

# What each face is: from_outline numbers the plane it draws in 1 and the other side 2.
print("=" * 72)
for face in ring.faces:
    size = f"radius {face.radius:.3f} m" if face.radius else f"normal {face.normal}"
    print(f"face {face.number}: {face.kind}, {size}, {face.area * 1e4:.1f} cm²")
hole = next(face.number for face in ring.faces if face.hole)
outside = next(face.number for face in ring.faces if face.kind == "round" and not face.hole)

ring.add_support(
    SolidSupport.sliding([1]),
    SolidSupport.springs([outside], normal=1e6, tangential=1e6),  # [N/m³]
)
case = model.create_load_case("Pressure")
SolidLoad.pressure(case, ring, [hole], PRESSURE)
model.run_analysis()

# Results
mesh = model.resultsbundle.solid_meshes[str(ring.id)]
result = model.resultsbundle.loadcases["Pressure"].solid_results[str(ring.id)]
peak = result.face_peaks[hole].peaks.principal_max


def at(point):
    """The displacement and the stresses xx, yy, zz, xy, yz, zx at the point of the mesh nearest to it."""
    row = mesh.nearest(point)
    return result.displacements[row], result.stresses[row]


def round_the_ring(radius):
    """The mean of a hoop stress and a radial displacement over points all around, at half height."""
    hoop, grows = [], []
    for angle in np.linspace(0, 2 * np.pi, 24, endpoint=False):
        x, y = np.cos(angle), np.sin(angle)
        (dx, dy, _), (xx, yy, _, xy, _, _) = at((radius * x, radius * y, HEIGHT / 2))
        hoop.append(xx * y * y + yy * x * x - 2 * xy * x * y)
        grows.append(dx * x + dy * y)
    return np.mean(hoop), np.mean(grows)


share = (B**2 + A**2) / (B**2 - A**2)
nu = steel.e_mod / (2 * steel.g_mod) - 1
inside, grows = round_the_ring(A)
outside_stress, _ = round_the_ring(B)
print("=" * 72)
print(f"{mesh.element_count} elements of {mesh.size * 1000:.0f} mm")
print(f"{'':32}{'FERS':>10}{'Lamé':>10}")
for name, found, right, digits in (
    ("hoop stress inside [MPa]", inside / 1e6, PRESSURE * share / 1e6, 1),
    ("hoop stress outside [MPa]", outside_stress / 1e6, PRESSURE * (share - 1) / 1e6, 1),
    ("the hole grows by [mm]", grows * 1e3, PRESSURE * A / steel.e_mod * (share + nu) * 1e3, 4),
):
    print(f"{name:32}{found:10.{digits}f}{right:10.{digits}f}")
print(f"greatest stress {peak.value / 1e6:.1f} MPa, may be off by {peak.mesh_error / 1e6:.0f}")
print("=" * 72)
