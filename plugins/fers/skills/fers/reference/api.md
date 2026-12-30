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
arguments without the check, in 8 elements with nodal results (load case `"Load"`).
Nothing holds it sideways between its supports.

The EN 1993-1-1 check works out the cross-section class from the section's plate sizes,
for each combination, and `ec3["governing"]["message"]` names it. From the same sizes it checks
a slender web for shear buckling (EN 1993-1-5), with no stiffeners between the supports, and the
torsion of a tube (§6.2.7). Angles and channels carry no plate sizes: class 1 is assumed there and
the web is not checked. Torsion in anything but a tube is not checked either. The message says so
each time. Pass that on.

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
rectangles of solid timber and glulam. The deflection of a cantilever reads `NotChecked`, unless
it is over the limit already. `check_beam` and `check_strut` are steel-only. Presets:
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
# One member set, so the result states what the beam needs.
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
under the loads that stay: each case's `psi_2`). The deflection of a cantilever reads
`NotChecked`, unless it is over the limit already. The bars are the section's, placed by
`SectionReinforcement.rectangular`, `.circular` or `.tee`, or given as `(y, z, diameter)` from the centroid.
A column's l_0 is the length of its member set (where that is not one line, of the straight run
through the column), as if both ends were held sideways. One that holds the frame against sway
buckles over more: give its set `buckling_length_y`/`_z`
(`effective_length_factor_y`/`_z` multiplies the length of each member in the set). In a first-order
solve the result's `message` says when neither is given, unless `braced=True`. In a second-order
solve, the default, the check adds no imperfection and no second-order moment: put the
imperfections in the model.
Every result states the reinforcement the forces ask for, and a section without bars reads
`NotChecked` with that. The analysis takes the concrete as uncracked. National Annex
values are arguments (`alpha_cc`, `gamma_c`, `gamma_s`). Presets: `concrete_C20_25` to
`concrete_C45_55`; any class of Table 3.1 through `Material(..., concrete=ConcreteProperties("C50/60"))`.

The same check reads a T-beam, a round column and other outlines (`Section.shape_path`):

```python
# 1.2 m of a 150 mm slab, its effective width (5.3.2.1), on a 250 mm web.
tee = dict(h=0.5, b=1.2, h_f=0.15, b_w=0.25)
links = dict(link_diameter=0.008, link_spacing=0.2)
bars = SectionReinforcement.tee(**tee, cover=0.032, bottom=(4, 0.020), **links)
t_beam = Section.create_t_section("T", c30, **tee, reinforcement=bars)
model = create_beam(6.0, t_beam, material=c30, udl=40_000.0)
model.create_load_combination("ULS", {model.load_cases[0]: 1.0}, limit_state="ULS")
model.add_unity_check(ec2_concrete_check("ec2", "EN 1992-1-1"))
model.run_analysis()
print("EC2", model.unity_check_results()[0]["max_utilization"])
ring = SectionReinforcement.circular(0.4, cover=0.032, bars=(8, 0.020), **links)
column = Section.create_circular_section("D400", c30, 0.4, reinforcement=ring)
```

A flange counts as wide as it is drawn; its shear against the web (6.2.4) is not checked. An L or a Z
reads `NotChecked`.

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
    mesh=PlateMeshSettings(element_shape="Quad", method="Structured", divisions=PlateMeshDivisions(10, 10)),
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
reads `NotChecked`; a membrane tension goes to the bars), punching reinforcement. The shear of an
element at a point support is the mesh's peak there, not a mean over the support. Its moment is the
mean over the column strip, a quarter of the shorter span to each side of the column, read at the
column's face. Past the end of a wall, as beside a door, it is the mean over such a strip too. In
the span a moment is read by the element's nodes, and beside a wall, a beam or a fixed edge along
that line. Give a slab at least eight elements from support to support, and twelve where the engine
makes the mesh. An element too coarse to tell reads `NotChecked`, with the width
that settles it. A check that holds a result without a verdict reads `NotChecked` as a whole, unless
it fails.

## A concrete beam with the ACI 318-19 check

```python
from fers_core import (
    FERS, AnalysisOrder, DistributedLoad, MaterialLibrary, Member, MemberSet, NodalSupport, Node,
    Section, SectionReinforcement, us_bar,
)
from fers_core.settings.units_settings import UnitSettings
from fers_core.unity_checks import aci318_concrete_check, member_sets

# In inches, kips and ksi: f'c = 4,000 psi, 12 x 20 in, simply supported over 20 ft, 0.7 kip/ft dead
# and 0.6 kip/ft live.
model = FERS()
model.settings.unit_settings = UnitSettings(
    system="imperial", length_unit="in", force_unit="kip", pressure_unit="ksi", density_unit="lb/ft3"
)
model.settings.analysis_options.order = AnalysisOrder.LINEAR
concrete = MaterialLibrary.concrete_4000psi().in_units("ksi", "lb/ft3")
bars = SectionReinforcement.rectangular(
    20.0, 12.0, cover=1.5, bottom=(3, us_bar("#8")), link_diameter=us_bar("#3"), link_spacing=8.0
)
section = Section.create_rectangular_section("12x20", concrete, h=20.0, b=12.0, reinforcement=bars)
pin = NodalSupport(rotation_conditions={"X": "Fixed", "Y": "Free", "Z": "Free"})
roller = NodalSupport(
    displacement_conditions={"X": "Free"}, rotation_conditions={"X": "Free", "Y": "Free", "Z": "Free"}
)
beam = Member(Node(0, 0, 0, nodal_support=pin), Node(240, 0, 0, nodal_support=roller), section)
beam_set = MemberSet(members=[beam])
model.add_member_set(beam_set)
dead = model.create_load_case("D", action="Dead")
live = model.create_load_case("L", action="Live", psi_2=0.25)
DistributedLoad(member=beam, load_case=dead, magnitude=0.7 / 12, direction=(0.0, -1.0, 0.0))
DistributedLoad(member=beam, load_case=live, magnitude=0.6 / 12, direction=(0.0, -1.0, 0.0))
model.generate_asce7_combinations(allowable=False)
model.create_load_combination("D + L", {dead: 1.0, live: 1.0}, limit_state="SLS")
model.add_unity_check(aci318_concrete_check("aci", "ACI 318-19", applies_to=member_sets([beam_set.id])))
model.run_analysis()
check = model.unity_check_results()[0]
print(f"ACI 318-19 {check['max_utilization']:.2f}: {check['governing']['trace'][-1]['formula']}")
needed = check["governing"]["required_reinforcement"]
for steel in needed["longitudinal"]:
    print(f"A_s required, {steel['location'].value}: {steel['area']:.2f} in2")
```

One check covers the strength combinations (axial force with flexure, shear, the limits on bars,
stirrups and ties, the magnified moments of a slender column) and SLS ones: bar spacing for crack
control, and the deflections of Table 24.2.2 with the cracked section. The deflection of a
cantilever reads `NotChecked`, unless it is over the limit already. In a first-order solve a
slender column needs `braced=True`, which says the frame is braced against sway; without it the
column reads `NotChecked`, and a second-order solve holds the sway itself. Dead and live loads are
told apart by each case's `action`, the sustained share is its `psi_2`, and the SLS combination is
yours to add. `f_yk` of the bars is f_y, Grade 60 when omitted. Presets:
`concrete_3000psi` to `concrete_8000psi`; any other through
`Material(..., concrete=ConcreteProperties(fc_prime=...))`. The analysis runs on the uncracked
section, and the check says so where the code asks for more.

On plates (`applies_to=plate_surfaces([...])`, bars as in the slab example above) the same check
gives flexure, one-way shear, the least steel and bar spacing per element, and one result per node
where a column or a point support carries the slab: two-way shear with the moment the column
passes (§22.6), the bars over it, and one-way shear across the slab. A point support needs
`punching_support_width`, and so does a column of steel or timber: there it is the side of its base
or cap plate. A surface needs its `local_x_direction`, the way its x bars run. Mesh two or more
elements between walls and six or more from column to column: a slab whose mesh cannot show how it
bends reads `NotChecked`. Springs at the slab's nodes, no more than four thicknesses apart, are
soil: give each the stiffness under its own part of the slab, half at an edge and a quarter at a
corner. Piles drawn as springs need two or more elements from one to the next, and a wall drawn as
nodal loads needs those no more than two thicknesses apart. A footing under one column, drawn as a
member, bends by the moment of the soil pressure past the column's face, shared over the footing's
width (§13.2.6.6). Not checked, and said in the result: shear reinforcement of a slab, its
deflection and least thickness, T-beams, torsion past the threshold, and seismic detailing.

## A continuous beam with your own material and section

```python
from fers_core import (
    FERS, AnalysisOrder, DistributedLoad, Material, Member, MemberSet, NodalSupport, Node, Section,
)

model = FERS()  # create it first: it restarts the id counters
model.settings.analysis_options.order = AnalysisOrder.LINEAR
model.settings.analysis_options.include_shear_deformation = False  # to compare with the three-moment equation
# E and G in Pa, density in kg/m3. i_z is the strong axis; areas in m2, second moments in m4.
steel = Material("S355", e_mod=205e9, g_mod=79e9, density=7850, yield_stress=355e6)
section = Section("Welded I 400", steel, i_y=2.5e-5, i_z=2.4e-4, j=5.0e-7, area=9.0e-3)

# Spans of 8 m and 5 m on three supports, 12 kN/m. One end holds the beam along its axis and in torsion.
pin = NodalSupport(rotation_conditions={"X": "Fixed", "Y": "Free", "Z": "Free"})
roller = NodalSupport(
    displacement_conditions={"X": "Free"}, rotation_conditions={"X": "Free", "Y": "Free", "Z": "Free"}
)
a, b, c = Node(0, 0, 0, nodal_support=pin), Node(8, 0, 0, nodal_support=roller), Node(13, 0, 0, nodal_support=roller)
left, right = Member(a, b, section), Member(b, c, section)
model.add_member_set(MemberSet(members=[left, right]))
g = model.create_load_case("G")
for span in (left, right):
    DistributedLoad(member=span, load_case=g, magnitude=12_000.0, direction=(0.0, -1.0, 0.0))
model.run_analysis()

case = model.resultsbundle.loadcases["G"]
before, after = case.member_results[str(left.id)], case.member_results[str(right.id)]
three_moment = 12.0 * (8**3 + 5**3) / (8 * (8 + 5))
print(f"over b: {before.local_end_forces.mz / 1e3:.2f} and {after.local_start_forces.mz / 1e3:.2f} kNm")
print(f"three-moment equation: {three_moment:.2f} kNm")
print(f"reaction at b: {case.reaction_nodes[str(b.id)].nodal_forces.fy / 1e3:.2f} kN")
print(f"most sagging in the long span: {before.local_minimums.mz / 1e3:.2f} kNm")
```

An end force acts on the member at that end, so the two members at a support read the same moment with
opposite signs. The envelopes are the moment along the member: here hogging is positive `mz`, sagging negative.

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
`member_type="Truss"` is hinged at both ends; a load on it, its own weight too, bends it as a simple span.

## A beam that warms up

```python
from fers_core import TemperatureLoad, create_beam

model = create_beam(10.0, "IPE300", support="fixed")
summer = model.create_load_case("Summer", action="Temperature")
TemperatureLoad(summer, delta_t=30.0, whole_model=True)  # 30 °C warmer than when it was built
# The top 15 °C warmer than the underside: the face at local +y minus the one at -y.
TemperatureLoad(summer, delta_t_y=15.0, member_set=model.member_sets[0])
model.run_analysis()
beam = model.resultsbundle.loadcases["Summer"].member_results["1"]
print(f"held: N {beam.N_start / 1e3:.1f} kN, M {beam.local_maximums.mz / 1e3:.2f} kNm")
```

One target per load: `member`, `member_set`, `surface_id`, `plate_element_id` or
`whole_model=True`. Loads on the same member add up. `delta_t_z` is the same difference along
local z, and through a plate's thickness. A material of your own needs `thermal_expansion`
per degree; the degree is Celsius unless `UnitSettings(temperature_unit="fahrenheit")`.

## Buckling: alpha_cr per combination

```python
import math

from fers_core import check_strut

# HEA200 strut, 4 m, pinned at both ends, 200 kN; alpha_cr under two ULS combinations.
model = check_strut(4.0, "HEA200", axial_load=200_000.0)
n = model.load_cases[0]
model.create_load_combination("ULS 1.5", {n: 1.5}, limit_state="ULS")
# One cubic element per member reads alpha_cr up to 21 % high: ask for four.
# Four modes, as the first need not bend the member about both axes.
model.add_buckling_analysis(
    references=list(model.load_combinations), elements_per_member=4, num_modes=4, member_effective_lengths=True
)
model.settings.analysis_options.include_shear_deformation = False  # to compare with Euler
model.run_analysis()

section = model.members[0].section
n_cr = math.pi**2 * section.material.e_mod * min(section.i_y, section.i_z) / 4.0**2
combination = {c.id: c for c in model.load_combinations}
for run in model.resultsbundle.buckling_runs:
    c = combination[run["reference"]["LoadCombination"]]
    alpha_cr = run["results"]["modes"][0]["critical_load_factor"]
    euler = n_cr / (c.load_cases_factors[n] * 200_000.0)
    print(f"alpha_cr {c.name}: {alpha_cr:.3f}, Euler {euler:.3f}")
    for row in run["results"]["member_effective_lengths"]:
        for axis in ("about_y", "about_z"):
            if row[axis]:  # None: not in compression, or no computed mode bends it that way
                print(f"L_cr member {row['member_id']} {axis}: {row[axis]['effective_length']:.3f} m")
```

alpha_cr is the factor on the first-order state of the combination a run names. With one
reference (`reference=`) the modes are in `model.resultsbundle.buckling`; with more, each
run is a dict in `buckling_runs` whose `reference` is an id, so map it back through
`model.load_combinations` as above. `all_combinations=True` takes every combination.
L_cr is π·√(E·I / (alpha_cr·N)) of the lowest computed mode that bends the member about that
axis. It is not cut to the member's own length, and `num_modes` is 1 when not given.

## A simply supported slab

```python
import math

from fers_core import FERS, AnalysisOrder, Material, NodalSupport, Node, Plate, SurfaceLoad

# A 6 m x 4 m slab, 180 mm, C30/37, 5 kPa down, simply supported on all four edges.
a, b, t, q, nu = 6.0, 4.0, 0.18, 5_000.0, 0.2
model = FERS()  # create it first: it restarts the id counters
model.settings.analysis_options.order = AnalysisOrder.LINEAR
# Material takes no Poisson's ratio: a plate uses nu = E / (2 G) - 1, so set G from it.
concrete = Material("C30/37", e_mod=33e9, g_mod=33e9 / (2 * (1 + nu)), density=2500, yield_stress=30e6)

# In the XZ plane (Y up), a 12 x 8 grid; the edge nodes are pinned: held, free to rotate.
nx, nz = 12, 8
grid = {}
for i in range(nx + 1):
    for k in range(nz + 1):
        edge = i in (0, nx) or k in (0, nz)
        pin = NodalSupport(rotation_conditions={"X": "Free", "Y": "Free", "Z": "Free"}) if edge else None
        grid[i, k] = Node(a * i / nx, 0.0, b * k / nz, nodal_support=pin)
for i in range(nx):
    for k in range(nz):
        ring = [grid[i, k], grid[i + 1, k], grid[i + 1, k + 1], grid[i, k + 1]]
        # Kirchhoff for a thin slab (span/thickness 4 / 0.18 = 22, over 20).
        model.add_plate(Plate(ring, concrete, t, theory="Kirchhoff", local_x_direction=(1, 0, 0)))

load = model.create_load_case(name="q")
SurfaceLoad(load, polygon=[(0, 0, 0), (a, 0, 0), (a, 0, b), (0, 0, b)], magnitude=q, direction=(0, -1, 0))
model.run_analysis()

w = -model.resultsbundle.loadcases["q"].displacement_nodes[str(grid[nx // 2, nz // 2].id)].dy
d = 33e9 * t**3 / (12 * (1 - nu**2))
navier = (16 * q / (math.pi**6 * d)) * sum(
    math.sin(m * math.pi / 2) * math.sin(n * math.pi / 2) / (m * n * (m**2 / a**2 + n**2 / b**2) ** 2)
    for m in range(1, 60, 2)
    for n in range(1, 60, 2)
)
print(f"slab centre {w * 1000:.3f} mm, Navier {navier * 1000:.3f} mm")
```

A `Plate` takes 3 or 4 nodes in order around it; the order sets its normal and the sign of
mx, my and mxy. Kirchhoff suits span/thickness 20 and over; Mindlin, which the solver takes
when no theory is given, locks on a coarse mesh of a thin plate and reads it too stiff. A
`PlateSurface` is meshed by the solver and held only at its boundary nodes, so a slab with
supported edges is written as a grid of plates, as above. One `SurfaceLoad` loads every
plate whose centroid lies in its polygon, along `direction`.

## Handing the model to the user

```python
model.save_to_json("model.json")  # the input, plus the results once solved
```

Without a way to run FERS, give the user `model.json` and tell them to open
https://ferscloud.com/studio, File → Import JSON..., which solves it in their browser.
`fers validate model.json` checks a file before you hand it over.
