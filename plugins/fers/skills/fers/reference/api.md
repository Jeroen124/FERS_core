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
Every result states the reinforcement the forces ask for, and a section without bars reads
`NotChecked` with that. The analysis runs on the uncracked concrete section. National Annex
values are arguments (`alpha_cc`, `gamma_c`, `gamma_s`). Presets: `concrete_C20_25` to
`concrete_C45_55`; any class of Table 3.1 through `Material(..., concrete=ConcreteProperties("C50/60"))`.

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

## Buckling: alpha_cr per combination

```python
import math

from fers_core import check_strut

# HEA200 strut, 4 m, pinned at both ends, 200 kN; alpha_cr under two ULS combinations.
model = check_strut(4.0, "HEA200", axial_load=200_000.0)
n = model.load_cases[0]
model.create_load_combination("ULS 1.5", {n: 1.5}, limit_state="ULS")
# One cubic element per member reads alpha_cr up to 21 % high: ask for four.
model.add_buckling_analysis(references=list(model.load_combinations), elements_per_member=4)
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
```

alpha_cr is the factor on the first-order state of the combination a run names. With one
reference (`reference=`) the modes are in `model.resultsbundle.buckling`; with more, each
run is a dict in `buckling_runs` whose `reference` is an id, so map it back through
`model.load_combinations` as above. `all_combinations=True` takes every combination.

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

# In the XZ plane (Y up), a 24 x 16 grid; the edge nodes are pinned: held, free to rotate.
nx, nz = 24, 16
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
