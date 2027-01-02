# A solid part: a lug, a bracket, a base plate

For a part that is about as thick as it is wide, where a beam or a plate says too little. Runs as
written after `pip install FERS`. A model with solid bodies has no members or plates: take the
forces on the part from the model of the frame.

```python
from fers_core import FERS, MaterialLibrary, SolidBody, SolidLoad, SolidSupport
from fers_core.unity_checks import all_solids, constant, generic_check, solid_stress, var

# A lug in S355, 20 mm thick and 60 mm wide, with a round end and a hole of 26 mm. SI units.
model = FERS()
lug = SolidBody.from_outline(
    [(0, -0.03), (0.12, -0.03, 0.03), (0.12, 0.03, 0.03), (0, 0.03)],  # (x, y) or (x, y, radius)
    0.02, MaterialLibrary.S355(), holes=[(0.09, 0, 0.026)],  # (x, y, diameter)
    mesh_size=0.018,
)
model.add_solid_body(lug)
for face in lug.faces:
    print(f"face {face.number} is {face.kind}, its middle at {face.centre}")
foot, hole = lug.face_at((0, 0, 0.01)), lug.face_at((0.103, 0, 0.01))

lug.add_support(SolidSupport.fixed([foot]))
pull = model.create_load_case("Pull")
SolidLoad.pin(pull, lug, [hole], 40_000.0, direction=(1, 0, 0))
model.create_load_combination("ULS", {pull: 1.5}, limit_state="ULS")
# Elastic: the greatest von Mises stress against f_y, but for where theory gives no limit.
model.add_unity_check(generic_check(
    "stress", "Von Mises", demand="s", capacity="f_y", applies_to=all_solids(), limit_state="ULS",
    variables=[var("s", solid_stress(exclude_singularities=True)), var("f_y", constant(355e6))],
))
model.run_analysis()

uls = model.resultsbundle.loadcombinations["ULS"]
for warning in uls.errors_and_warnings["warnings"]:
    print(f"{warning['code']}: {warning['message']}")
result = uls.solid_results[str(lug.id)]
peak = result.face_peaks[hole].peaks.von_mises
print(f"{model.resultsbundle.solid_meshes[str(lug.id)].element_count} elements")
print(f"in the hole {peak.value / 1e6:.0f} MPa, about {peak.mesh_error / 1e6:.0f} off with these elements")
print(f"brought by the foot: {result.reactions[lug.supports[0].id].nodal_forces.fx:.0f} N")
print(f"utilization {model.unity_check_results()[0]['max_utilization']:.2f}")
```

By hand: 60 kN over what is left beside the hole, (60 - 26) x 20 mm, is 88 MPa, and a pin gives about three times that
in the wall of its hole.

## Faces, supports and loads

- Supports, loads, sizes and checks name faces by number, one or a list. Look them up: `lug.faces` says what each is (flat, round or
  bent, its size, normal, radius) and `lug.face_at(point)` which one is at a point.
- `from_outline` draws a flat part: a corner takes a radius, a hole is a circle `(x, y, diameter)` or an outline of its
  own, and `origin`, `x_axis` and `y_axis` put it in space. Any other shape is
  `SolidBody(points, triangles, triangle_faces, material)`: its closed outside in triangles, a face number for each, a
  bend in pieces of at most 5 degrees.
- `SolidSupport`: `fixed` (welded to something far stiffer), `sliding` (square to the face alone, as on a smooth plate
  or a pin), `symmetry` (a part drawn by half), `axes(faces, "XZ")` and `springs(faces, normal, tangential)` in N/m³.
  They push and pull; `solid_support_pulls` warns where a `sliding` face or one on `springs` would lift off.
- `SolidLoad`: `pressure`, `force` (over the faces, or acting at a point `at`), `moment` and `pin` (on the half of a
  hole that it is pushed against). Own weight goes as in any model, and `TemperatureLoad(case, delta_t=60, solid_body=lug)`
  heats a part.

## Which stress to report

- `singular` is true at or right beside the end of a support, or an inner edge without rounding where the surface turns
  by more than 30 degrees. There the theory gives a stress without a limit and smaller elements only raise it: do not
  report it as the stress of the part, and say that the place needs a check by hand. `peaks_elsewhere` has the greatest
  away from such places, `face_peaks` those of each face.
- Where the surface turns by less the stress rises too, but slowly. It counts, and `solid_peak_at_edge` says how fast it
  rises: pass that on with the stress.
- `mesh_error` says about how far a value may be off. Where it is large, or `solid_mesh_coarse` warns, take smaller
  elements at that face, `lug.refine([hole], 0.004)`, and solve again. A stress that you report has settled when it
  hardly moves then.
- Without `mesh_size` FERS chooses the size of the elements (`default_size` in `solid_meshes`), for a first look: known
  stresses were up to 5 to 18 % off around that size, and up to 2 to 6 % around half of it.
- Without a Pro plan a model has at most 1,000 solid elements. The error over it names a size that fits, or says that
  none does. The smaller elements above may need more: then say how large `mesh_error` is.
- In a check, `constant` is in Pa whatever the units of the model. Take the yield strength for the thickness of the part:
  S355 has 355 N/mm² up to 40 mm and 335 up to 80 mm in EN 1993-1-1. `NotChecked` means that the elements are too large
  to tell if the part passes; the message names the faces.

## What it does not cover

It is elastic and to first order. Yielding, contact, bolts, welds, buckling, vibration and fatigue are not in it, and
bodies that touch are refused: they would pass no force. A solid part does not replace the check of a joint
(`reference/joints.md`).
