# A steel joint to EN 1993-1-8

Runs as written after `pip install FERS`. An end plate at the corner of a portal,
checked, then put in the model with its stiffness.

```python
from fers_core import (
    FERS, AnalysisOrder, DistributedLoad, MaterialLibrary, Member, MemberHinge, MemberSet,
    NodalSupport, Node, Section,
)
from fers_core.unity_checks import ec3_joint_check

model = FERS()
model.settings.analysis_options.order = AnalysisOrder.LINEAR
steel = MaterialLibrary.get("S275")
column, girder = Section.from_name("HEB260", steel), Section.from_name("IPE360", steel)
a, b = Node(0, 0, 0, nodal_support=NodalSupport()), Node(8, 0, 0, nodal_support=NodalSupport())
c, d = Node(0, 4, 0), Node(8, 4, 0)
beam = Member(c, d, girder)
left, right = Member(a, c, column, rotation_angle=90), Member(b, d, column, rotation_angle=90)
model.add_member_set(MemberSet(members=[left, right, beam]))
load = model.create_load_case("G")
DistributedLoad(member=beam, load_case=load, magnitude=18_000.0, direction=(0, -1, 0))
model.create_load_combination("ULS", {load: 1.35}, limit_state="ULS")

# An end plate of 170 x 20 mm, 90 mm above the beam's top flange, with three rows of 2 M20.
model.add_unity_check(ec3_joint_check(
    "corner", "Corner", "EndPlate", ends=[(beam.id, "start"), (beam.id, "end")],
    bolts={"diameter": 0.020, "grade": "8.8"}, gauge=0.10,
    row_levels=[-0.045, 0.065, 0.300],  # from the top of the beam downwards; above it is negative
    plate_width=0.17, plate_thickness=0.020, extension_top=0.09, extension_bottom=0.015,
    flange_weld_throat=0.007, web_weld_throat=0.004,
))
model.hold_out_of_plane()
model.run_analysis()

check = model.unity_check_results()[0]
corner = check["per_entity"][0]
print(check["status"].value, f"{check['max_utilization']:.2f}")
for row in corner["trace"]:
    if row.get("demand") is not None or not row["unit"]:
        print(f"  {row['label']}: {row['value']:.2f}")

# The solve does not read the joint. Half of its S_j,ini in the member's hinge does that.
s_ini = next(row["value"] for row in corner["trace"] if row["label"].startswith("Initial stiffness"))
beam.start_hinge = beam.end_hinge = MemberHinge(rotational_release_mz=s_ini / 2)
model.run_analysis()
print(f"with its stiffness: {model.unity_check_results()[0]['max_utilization']:.2f}")
```

The other joints are `ShearPlate` (a fin plate), `AngleCleats`, `Gusset` (a brace) and `BasePlate`; their sizes are the
fields of `ShearPlateJoint` and so on in `fers_core/types/pydantic_models.py`. Hinge the beam's end for the two shear
joints. `NotChecked` says what the joint would need and does not have, such as a verdict on the concrete around anchors
in tension: report it as open.
