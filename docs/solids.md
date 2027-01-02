# Solid parts

A lug, a bracket or a base plate is about as thick as it is wide, so a beam or a
plate says too little about it. A `SolidBody` is such a part. The solver divides
it into tetrahedra of ten nodes and gives the stresses over its whole outside.

A model with solid bodies has no members or plates. Calculate the frame first
and put the forces from it on the part.

```python
from fers_core import FERS, MaterialLibrary, SolidBody, SolidLoad, SolidSupport

model = FERS()                                            # SI units: m, N, Pa
plate = SolidBody.from_outline(                           # 200 x 200 x 30 mm with a hole of 60 mm
    [(0, 0, 0.02), (0.2, 0, 0.02), (0.2, 0.2, 0.02), (0, 0.2, 0.02)],   # corners rounded to 20 mm
    0.03, MaterialLibrary.S355(), holes=[(0.1, 0.1, 0.06)],
    mesh_size=0.04,                                       # under the 1,000 elements of the Free tier
)
model.add_solid_body(plate)
hole = next(face.number for face in plate.faces if face.hole)

plate.add_support(SolidSupport.fixed([hole]))             # welded around a stiff tube
soil = model.create_load_case("Soil")
SolidLoad.pressure(soil, plate, [1], 2e6)                 # face 1 is the plane of the outline
model.run_analysis()

result = model.resultsbundle.loadcases["Soil"].solid_results[str(plate.id)]
print(f"sag {result.displacement.value * 1e3:.3f} mm")
stress = (result.peaks_elsewhere or result.peaks).von_mises
print(f"{stress.value / 1e6:.0f} MPa, about {stress.mesh_error / 1e6:.0f} off with these elements")
```

## Drawing a part

- **From an outline and a thickness**, as above. A corner is `(x, y)`, or
  `(x, y, radius)` to round it; a hole is a circle `(x, y, diameter)` or an outline
  of its own. `origin`, `x_axis` and `y_axis` put the outline in space.
- **From triangles**: `SolidBody(points, triangles, triangle_faces, material)`
  takes the closed outside of any shape, with a face number for each triangle.
  The corners of a triangle go counterclockwise seen from outside, and a bend goes
  in pieces of at most 5 degrees.

Supports, loads and sizes name faces by number, one or a list. `plate.faces` says what each one
is (flat, round or bent, with its area, centre, normal, radius and axis) and
`plate.face_at(point)` which one lies at a point. `from_outline` calls the plane
of the outline 1 and the other side 2, and goes on around the outline from 3.

## Holding and loading it

| | |
|---|---|
| `SolidSupport.fixed(faces)` | held in every direction |
| `SolidSupport.sliding(faces)` | held square to the face: a smooth plate, a pin in a hole |
| `SolidSupport.symmetry(faces)` | the plane of symmetry of a part that is drawn by half |
| `SolidSupport.axes(faces, "XZ")` | held along global axes |
| `SolidSupport.springs(faces, normal, tangential)` | on springs, in N/m³ |
| `SolidLoad.pressure(case, body, faces, p)` | square to the face, into the body where `p` is above zero |
| `SolidLoad.force(case, body, faces, f, direction, at=None)` | one force over the faces, or acting at a point |
| `SolidLoad.moment(case, body, faces, m, direction)` | one moment |
| `SolidLoad.pin(case, body, faces, f, direction)` | a pin or a bolt on the wall of its hole |

A support pushes and pulls. Where a sliding face or a bed of springs would have to
pull, the warning `solid_support_pulls` says so: the real part lifts off there.
Self-weight and combinations work as in any model. `TemperatureLoad` takes
`solid_body=`, and with `delta_t_formula="40 * Z / 0.2"` a temperature that differs
from place to place.

## Which stress to trust

- **At an inner edge without rounding where the surface turns by more than 30
  degrees, and where a support ends,** the theory gives a stress without a limit:
  smaller elements only raise it. A peak at such a place, or right beside it, has
  `singular=True`. `peaks_elsewhere` holds the greatest stresses away from these
  places, and is `None` when no peak is at one. Check the places themselves by hand.
- **Where the surface turns by less** the stress rises too, but slowly: it counts,
  and the warning `solid_peak_at_edge` says how fast it rises.
- **Elsewhere `mesh_error` says** about how far a value may be off. Ask for
  smaller elements where it is large, `plate.refine([hole], 0.005)`, and solve
  again; here that takes more than the 1,000 elements of the Free tier.
- **`mesh_size=` sets the size** for the whole part. Without it the solver takes one
  from the shape, for a first look: on four parts with a known stress it was at most
  5 to 18 % off around that size, and at most 2 to 6 % around half of it. The mesh
  below has that size in `default_size`.
- **By face:** `result.face_peaks[number]` has the same peaks for one face.
- **At a point:** `mesh.nearest(point)` gives the row to read.

```python
mesh = model.resultsbundle.solid_meshes[str(plate.id)]
row = mesh.nearest((0.2, 0.1, 0.0))
print(result.displacements[row], result.stresses[row])    # dx dy dz, and xx yy zz xy yz zx
```

The `Generic` unity check takes a stress of a solid with
`solid_stress(measure, faces, exclude_singularities)` and `applies_to=all_solids()`.
Its limit is `constant(355e6)`, in Pa in a model in other units too. Take the yield
strength for the thickness of the part: in EN 1993-1-1 that of S355 is 355 N/mm² up to
40 mm and 335 N/mm² up to 80 mm. Where the elements are too large to tell if the part
passes, the check is `NotChecked` and its message names the faces.

With `pip install "FERS[plot]"` a picture takes four lines:

```python
import numpy as np
import pyvista as pv

cells = np.insert(mesh.triangles, 0, 6, axis=1)
kinds = np.full(len(cells), pv.CellType.QUADRATIC_TRIANGLE)
pv.UnstructuredGrid(cells, kinds, mesh.points).plot(scalars=result.von_mises / 1e6, cmap="turbo")
```

## What it does not cover

It is elastic and to first order: no yielding, contact, bolts, welds, buckling,
vibration or fatigue. Bodies that touch are refused, because they would pass no
force to each other. Without a Pro key a model has at most 1,000 solid elements;
the error over it names a size that fits, or says that none does.

`fers_core/examples/161_Solid_Thick_Ring.py` compares a ring under pressure with
Lamé's formulas.
