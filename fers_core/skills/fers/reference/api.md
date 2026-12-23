# FERS Python API: models that run as written

Each model block runs on its own after `pip install FERS` and prints what it
computed; a test runs them all. SI units throughout: m, N, Pa.

## A steel beam, checked to EN 1993-1-1

```python
from fers_core import check_beam

# IPE200 in S235, simply supported over 6 m, 10 kN/m characteristic.
# check_beam adds a ULS combination of 1.5 x the load and an EC3 member check.
model = check_beam(6.0, "IPE200", udl=10_000.0)
model.settings.analysis_options.include_member_deflected_shape = True
model.run_analysis()

beam = model.resultsbundle.loadcases["Q"].member_results["1"]
x_frac, (_, dy, _) = beam.member_displacement_peak
ec3 = model.unity_check_results()[0]
print(f"M {beam.local_minimums.mz / 1e3:.1f} kNm, sag {dy * 1e3:.1f} mm, EC3 {ec3['max_utilization']:.2f}")
```

`support` is `"simply_supported"`, `"cantilever"` or `"fixed"`; `point_load` (N) and
`point_position` (fraction of the span) add a point load. `create_beam` takes the same
arguments without the check and splits the span into 8 elements, so nodal results
exist along it (its load case is `"Load"`).

The EN 1993-1-1 check works out the cross-section class from the section's plate sizes,
for each combination, and `ec3["governing"]["message"]` names it. From the same sizes it checks
a slender web for shear buckling (EN 1993-1-5), with no stiffeners between the supports.
Angles and channels carry no plate sizes: class 1 is assumed there and the web is not checked,
and the message says so. Pass that on.

## A steel beam, checked to AISC 360-22

```python
from fers_core import check_beam

# W18X50 in A992 over 9.144 m (30 ft), its top flange held by the deck, 15 kN/m live.
# code="AISC 360-22" takes LRFD: one ASCE 7 combination of 1.6 x the load.
model = check_beam(9.144, "W18X50", material="A992", udl=15_000.0, restrained=True, code="AISC 360-22")
model.run_analysis()
aisc = model.unity_check_results()[0]
print(f"AISC 360-22 (LRFD) {aisc['max_utilization']:.2f}")
```

`design_method="ASD"` takes the load at 1.0 against R_n/Ω. A model of your own gets the
check with `unity_checks.aisc360_steel_check(...)`, and its combinations from each load
case's `action` with `model.generate_asce7_combinations()`: the §2.3 (LRFD) set, and the
§2.4 (ASD) set with `design_basis` "AllowableStress", which only an ASD check reads. A case
that carries load without an `action` is in no combination: the call warns and names it.
Library sections carry the plate thicknesses (`profile`) the check classifies from;
`Section.from_name("W18X50", steel, length_unit="in")` and
`MaterialLibrary.A992().in_units("ksi", "lb/ft3")` give them in US units.

## A column in compression

```python
from fers_core import check_strut

# HEA200 in S235, 3 m, 400 kN; buckling length factors per axis (local z is strong).
model = check_strut(3.0, "HEA200", axial_load=400_000.0, k_y=1.0, k_z=1.0)
model.run_analysis()
print(f"EC3 {model.unity_check_results()[0]['max_utilization']:.2f}")
```

## A timber joist with the EN 1995-1-1 check

```python
from fers_core import DistributedLoad, MaterialLibrary, Section, create_beam
from fers_core.unity_checks import ec5_timber_check

# C24, 75 x 225 mm, simply supported over 4.2 m: 0.9 kN/m permanent, 1.5 kN/m imposed.
c24 = MaterialLibrary.timber_C24()
joist = Section.create_rectangular_section("C24 75x225", c24, h=0.225, b=0.075)
model = create_beam(4.2, joist, material=c24, udl=900.0, load_case_name="G")
g = model.load_cases[0]
g.load_duration = "Permanent"
q = model.create_load_case("Q", load_duration="MediumTerm", psi_2=0.3)
for m in model.member_sets[0].members:
    DistributedLoad(member=m, load_case=q, magnitude=1500.0, direction=(0.0, -1.0, 0.0))
model.create_load_combination("ULS", {g: 1.35, q: 1.5}, limit_state="ULS")
model.create_load_combination("ULS G", {g: 1.35}, limit_state="ULS")
model.create_load_combination("SLS", {g: 1.0, q: 1.0}, limit_state="SLS")
# The floor boards hold the joist against lateral-torsional buckling.
model.add_unity_check(ec5_timber_check("ec5", "EN 1995-1-1", service_class=1, include_ltb=False))
model.run_analysis()
check = model.unity_check_results()[0]
print(f"EC5 {check['max_utilization']:.2f}: {check['governing']['trace'][-1]['formula']}")
```

One check covers ULS combinations (k_mod of the shortest `load_duration` in each) and SLS ones
(w_fin with creep from each case's `psi_2`); its trace is the hand calculation. It covers solid
rectangles of solid timber and glulam. `check_beam` and `check_strut` are steel-only. Presets:
`timber_C16`, `timber_C24`, `glulam_GL24h`, `glulam_GL28h`; any EN 338 or EN 14080 class through
`Material(..., timber=TimberProperties("GL30c"))`.

## A concrete beam with the EN 1992-1-1 check

```python
from fers_core import DistributedLoad, MaterialLibrary, Section, SectionReinforcement, create_beam
from fers_core.unity_checks import ec2_concrete_check, member_sets

# C30/37, 300 x 500 mm, simply supported over 6 m: 15 kN/m permanent, 10 kN/m imposed.
c30 = MaterialLibrary.concrete_C30_37()
bars = SectionReinforcement.rectangular(
    0.5, 0.3, cover=0.032, bottom=(4, 0.020), top=(2, 0.012), link_diameter=0.008, link_spacing=0.2
)
beam = Section.create_rectangular_section("300x500", c30, h=0.5, b=0.3, reinforcement=bars)
model = create_beam(6.0, beam, material=c30, udl=15_000.0, load_case_name="G")
g = model.load_cases[0]
q = model.create_load_case("Q", psi_2=0.3)
for m in model.member_sets[0].members:
    DistributedLoad(member=m, load_case=q, magnitude=10_000.0, direction=(0.0, -1.0, 0.0))
model.create_load_combination("ULS", {g: 1.35, q: 1.5}, limit_state="ULS")
model.create_load_combination("SLS", {g: 1.0, q: 1.0}, limit_state="SLS")
# Checked as one member set, so the result states what the whole beam needs.
beam_set = model.member_sets[0]
model.add_unity_check(ec2_concrete_check("ec2", "EN 1992-1-1", applies_to=member_sets([beam_set.id])))
model.run_analysis()
check = model.unity_check_results()[0]
print(f"EC2 {check['max_utilization']:.2f}: {check['governing']['trace'][-1]['formula']}")
needed = check["governing"]["required_reinforcement"]
for steel in needed["longitudinal"]:
    print(f"A_s required, {steel['location'].value}: {steel['area'] * 1e6:.0f} mm2")
print(f"links required: {needed['links_y'] * 1e6:.0f} mm2/m")
```

One check covers ULS combinations (bending with axial force, shear, the slenderness of a
compressed member) and SLS ones (stresses, crack width and the cracked deflection with creep
under the loads that stay: each case's `psi_2`). It covers solid rectangles; the bars are the
section's, placed by `SectionReinforcement.rectangular` or given one by one as `(y, z, diameter)`.
A column's l_0 is the length of its member set (where that is not one line, of the straight run
through the column), as if both ends were held sideways. One that holds the frame against sway
buckles over more: give its set `buckling_length_y`/`_z`
(`effective_length_factor_y`/`_z` multiplies the length of each member in the set). In a first-order
solve the result's `message` says when neither is given, unless `braced=True`. In a second-order
solve, the default, the check adds no imperfection and no second-order moment: put the
imperfections in the model.
Every result states the reinforcement the forces ask for, and a section without bars reads
`NotChecked` with that. The analysis runs on the uncracked concrete section. National Annex
values are arguments (`alpha_cc`, `gamma_c`, `gamma_s`). Presets: `concrete_C20_25` to
`concrete_C45_55`; any class of Table 3.1 through `Material(..., concrete=ConcreteProperties("C50/60"))`.

## A concrete slab with the EN 1992-1-1 check

```python
from fers_core import (
    FERS, AnalysisOrder, MaterialLibrary, NodalSupport, Node, PlateMeshDivisions, PlateMeshSettings,
    PlatePressure, PlateReinforcement, PlateSurface,
)
from fers_core.unity_checks import ec2_concrete_check, plate_surfaces

# C30/37, 6 x 6 m and 250 mm thick on four corner supports: 8 kN/m2 permanent, 3 kN/m2 imposed.
c30 = MaterialLibrary.concrete_C30_37()
model = FERS()
model.settings.analysis_options.order = AnalysisOrder.LINEAR
pinned = NodalSupport(rotation_conditions={"X": "Free", "Y": "Free", "Z": "Free"})
corners = [Node(x, y, 0.0, nodal_support=pinned) for x, y in ((0, 0), (6, 0), (6, 6), (0, 6))]
# Bars along the plate's local x and y at each face: (diameter, spacing). The -z face is the underside here.
bars = PlateReinforcement.from_cover(
    0.03, z_negative={"x": (0.016, 0.15), "y": (0.016, 0.15)}, z_positive={"x": (0.012, 0.15), "y": (0.012, 0.15)}
)
slab = PlateSurface(
    corners, c30, 0.25, theory="Mindlin", local_x_direction=(1.0, 0.0, 0.0), reinforcement=bars,
    mesh=PlateMeshSettings(element_shape="Quad", method="Structured", divisions=PlateMeshDivisions(12, 12)),
)
model.add_plate_surface(slab)
g = model.create_load_case("G")
q = model.create_load_case("Q", psi_2=0.3)
PlatePressure(g, 8_000.0, surface_id=slab.id)
PlatePressure(q, 3_000.0, surface_id=slab.id)
model.create_load_combination("ULS", {g: 1.35, q: 1.5}, limit_state="ULS")
model.create_load_combination("SLS", {g: 1.0, q: 1.0}, limit_state="SLS")
# A point support has no size of its own: punching needs the width it carries the slab on.
model.add_unity_check(
    ec2_concrete_check("ec2", "EN 1992-1-1", applies_to=plate_surfaces([slab.id]), punching_support_width=0.4)
)
model.run_analysis()
check = model.unity_check_results()[0]
for result in check["per_entity"]:
    if result["entity"]["type"].value == "Node":
        print(f"punching at node {result['entity']['node_id']}: {result['utilization']:.2f}")
print(f"EC2 slab {check['max_utilization']:.2f}: {check['governing']['trace'][-1]['formula']}")
# The bars are asked for per plate element; the governing result can be a node's punching.
plates = [r for r in check["per_entity"] if r["entity"]["type"].value == "PlateElement"]
worst = max(plates, key=lambda r: r["utilization"])
for steel in worst["required_reinforcement"]["layers"]:
    print(f"a_s required, {steel['layer'].value}: {steel['area_per_width'] * 1e6:.0f} mm2/m")
```

On plates the same check gives one result per plate element and one per node where a column or a
point support carries the slab (punching, §6.4). An element result covers bending in both
directions at both faces (the twisting moment added by Wood and Armer), shear without links, the
minimum and maximum steel and bar spacing, and under SLS the stresses and crack width; it states
the steel each layer needs in m²/m. The four layers are `z_negative_x`, `z_negative_y`,
`z_positive_x`, `z_positive_y`: a positive `mx` stretches the −z face along local x. The bars of both
directions are principal ones (9.1N) unless the slab is given as spanning one way,
`PlateReinforcement(..., one_way_span="x")`: the bars across that span are then secondary, a fifth
of the principal bars at least. The check does not guess the span from the moments. Not covered,
and said in the result: slab deflection, walls and shells (membrane compression past 0.1·f_cd·t
reads `NotChecked`; a membrane tension goes to the bars), punching reinforcement. The moments and
shear of an element at a point support are the mesh's peak there, not a mean over the support. A
moment is read at the element's centre and at a wall, a beam or a fixed edge beside it. In the span
and over a column a coarse mesh reads too little: give a slab at least eight elements from support
to support, and twelve where it spans both ways or stands on columns. A check that holds a result
without a verdict reads `NotChecked` as a whole, unless it fails.

## A portal frame built by hand

```python
from fers_core import (
    FERS, AnalysisOrder, DistributedLoad, MaterialLibrary, Member, MemberSet, NodalLoad,
    NodalSupport, Node, Section,
)
from fers_core.unity_checks import all_members, ec3_steel_check

model = FERS()  # create it first: it restarts the id counters
model.settings.analysis_options.order = AnalysisOrder.LINEAR
steel = MaterialLibrary.get("S235")
hea200, ipe300 = Section.from_name("HEA200", steel), Section.from_name("IPE300", steel)

# 6 m wide, 4 m tall, in the XY plane (Y up), fixed at both bases.
a, b = Node(0, 0, 0, nodal_support=NodalSupport()), Node(6, 0, 0, nodal_support=NodalSupport())
c, d = Node(0, 4, 0), Node(6, 4, 0)
girder = Member(start_node=c, end_node=d, section=ipe300)
for start, end in ((a, c), (b, d)):
    # rotation_angle=90: the column bends about its strong axis in the XY plane.
    # Sway frame: in-plane buckling about local z with L_cr = 2 x 4 m.
    column = Member(start_node=start, end_node=end, section=hea200, rotation_angle=90)
    model.add_member_set(MemberSet(members=[column], effective_length_factor_z=2.0))
model.add_member_set(MemberSet(members=[girder]))

dead, wind = model.create_load_case(name="G"), model.create_load_case(name="W")
DistributedLoad(member=girder, load_case=dead, magnitude=10_000.0, direction=(0, -1, 0))
NodalLoad(node=c, load_case=wind, magnitude=5_000.0, direction=(1, 0, 0))
model.create_load_combination("ULS", {dead: 1.35, wind: 1.5}, limit_state="ULS")
model.create_load_combination("SLS", {dead: 1.0, wind: 1.0}, limit_state="SLS")
model.add_unity_check(ec3_steel_check("ec3", "EN 1993-1-1", applies_to=all_members(), limit_state="ULS"))
model.hold_out_of_plane()  # a plane frame: no node may move or rotate out of the XY plane
model.run_analysis()

sls = model.resultsbundle.loadcombinations["SLS"]
print(f"sway {sls.displacement_nodes[str(c.id)].dx * 1000:.2f} mm")
print(f"left base Fy {sls.reaction_nodes[str(a.id)].nodal_forces.fy / 1000:.2f} kN")
print(f"EC3 {model.unity_check_results()[0]['max_utilization']:.2f}")
```

Supports: `NodalSupport()` is fully fixed. A pin frees the rotations,
`NodalSupport(rotation_conditions={"X": "Free", "Y": "Free", "Z": "Free"})`; a roller
also frees a translation, `displacement_conditions={"X": "Free"}`. A member of
`member_type="Truss"` carries axial force only.

## Handing the model to the user

```python
model.save_to_json("model.json")  # the input, plus the results once solved
```

Without a way to run FERS, give the user `model.json` and tell them to open
https://ferscloud.com/studio, File → Import JSON..., which solves it in their browser.
`fers validate model.json` checks a file before you hand it over.
