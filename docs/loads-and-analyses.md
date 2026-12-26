# Self-weight, seismic and time-history analysis, and reports

## Self-weight

The solver works out the self-weight of each member, density·area·g, and of each
plate, density·thickness·g per unit area, and puts it in the load case that
`self_weight_load_case_id` names. A load combination carries the self-weight only
if it includes that case, so give it your permanent-load case:
`create_load_case("G", self_weight=True)` creates G and sets both options.

```python
from fers_core.builders import create_beam

model = create_beam(6.0, "IPE300", udl=5_000.0, load_case_name="Q")   # 5 kN/m imposed load
imposed = model.load_cases[0]
dead = model.create_load_case("G", self_weight=True)                   # G takes the self-weight
model.create_load_combination("ULS", {dead: 1.35, imposed: 1.5}, limit_state="ULS")
model.run_analysis()

uls = model.resultsbundle.loadcombinations["ULS"]
print(round(sum(r.nodal_forces.fy for r in uls.reaction_nodes.values()), 1))   # 48357.4
```

The ULS reactions are 1.5 × 30 kN plus 1.35 × the beam's 2.49 kN. With
`enable_self_weight` set and no `self_weight_load_case_id`, the solver puts the
self-weight in a load case of its own, "Self-weight", which combinations built
from your load cases do not include. `run_analysis` refuses such a model when it
has combinations, rather than solve every one of them without self-weight, and
the solver warns with `self_weight_not_in_combinations` on each combination. A
model without combinations solves, and its "Self-weight" case is a result of its
own, as below.

The solver also works out each member's mass for modal and seismic analysis from
the section. A member that carries more, such as cladding or a services run, can
override both:

```python
from fers_core.builders import create_beam

model = create_beam(5.0, "IPE180")                  # no load but its own weight
model.settings.analysis_options.enable_self_weight = True
for member in model.members:
    member.weight_override = 1500.0                 # N/m, gravity included
model.run_analysis()

self_weight = model.resultsbundle.loadcases["Self-weight"]
print(round(sum(r.nodal_forces.fy for r in self_weight.reaction_nodes.values()), 1))   # 7500.0
```

The solver applies 1500 N/m in place of the section's 184 N/m, and takes
1500 / 9.81 kg/m as the member's mass. With `0.0` the member weighs nothing, for a
dummy link or a part whose weight is already in a load case; `None` leaves it to
the section. A `Cable` always hangs under its section's weight and a `Rigid` member
has none, so an override on either raises an error. `weight_override` is in the model's
force/length units. `Member.weight` is a different thing: the member's mass as
the SDK computes it, density·area·length, which is never sent to the solver.

## Seismic analysis

`add_seismic_analysis` asks the solver for a modal response-spectrum analysis
(the default), the lateral-force method, or both. The spectrum helpers build
EN 1998-1 design spectra. Accelerations are in m/s² and periods in seconds,
whatever the model's units; nodal masses are in kg.

```python
from fers_core import (
    FERS, Member, MemberSet, MaterialLibrary, NodalMass, NodalSupport, Node, Section,
    SeismicAnalysisSettings,
)

model = FERS()                                                    # first: it restarts the ids
steel = MaterialLibrary.S235()
column = Section.from_name("HEB200", steel)
nodes = [Node(0.0, float(height), 0.0) for height in range(7)]    # a 6 m mast
nodes[0].nodal_support = NodalSupport()                           # fixed base
model.add_member_set(MemberSet(members=[Member(a, b, section=column) for a, b in zip(nodes, nodes[1:])]))
model.add_nodal_mass(NodalMass(nodes[-1], 2000.0))                # 2 t of equipment on top

model.add_seismic_analysis(
    SeismicAnalysisSettings.eurocode_spectrum(ag=2.5, ground_type="C", q=1.5),
    directions=["X"],
    num_modes=4,
)
model.run_analysis()

x = model.resultsbundle.seismic["modal_response_spectrum"]["per_direction"][0]
print(f"{x['participating_mass_ratio']:.0%} of the mass, base shear {x['base_shear'] / 1000:.1f} kN")
```

Without `directions` the solver shakes the model along its two horizontal axes, X
and Z with Y up. It refuses that, and says what to give, where `gravity_direction`
is left at −Y and neither the mass sources nor the supports show that Y is up. For
a building of three storeys or more give `storeys`: the lateral-force method then
takes 15 % off the base shear where the period allows it (λ = 0.85, EN 1998-1
§4.3.3.2.2), and without it says that it did not.

The modes are the `num_modes` lowest ones, whatever they move. Where they take too
little of the mass the base shear comes out too low, and
`resultsbundle.seismic["warnings"]` holds `seismic_too_few_modes`: raise `num_modes`.
`seismic_mass_not_held` names a part that next to nothing holds, such as a frame
that can slide.

`mass_sources=[(load_case, psi)]` turns gravity load cases into seismic mass
(ψE = 1.0 for permanent loads). The self-weight the solver puts in a case is left
out of it here while `include_structural_mass` is on, because the structural mass
already holds it. `direct_spectrum` takes S, T_B, T_C and T_D
directly for a national annex, and `custom_spectrum` a table of periods and
accelerations. The results are plain dicts in `resultsbundle.seismic`, one
entry per method. `fers_core/examples/151_Seismic_Response_Spectrum.py` runs a
portal frame through both methods.

## Time-history analysis

`add_time_history_analysis` shakes the model with accelerograms and follows its
response in time (engine 0.2.166 and later). This goes on with the mast above:

```python
from fers_core import GroundMotion

elastic = SeismicAnalysisSettings.eurocode_spectrum(ag=2.5, ground_type="C", q=1.0)
model.add_time_history_analysis(
    GroundMotion.from_spectrum(elastic, count=3, directions=["X"]),
    history_nodes=[nodes[-1]],
)
model.run_analysis()

history = model.resultsbundle.time_history
x = history["directions"][0]
print(f"base shear {x['base_shear'] / 1000:.1f} kN, in ground motion {x['ground_motion']} at {x['time']:.2f} s")
top = history["runs"][0]["nodes"][0]
print(f"the top feels {top['peak_acceleration'][0]:.1f} m/s² in the first one")
```

**Ground motions.** `from_spectrum` makes artificial records that follow an elastic
spectrum at 5 % damping, one of its own for each ground motion and axis; the
results carry their seeds. EN 1998-1 asks for at least three. A record of your own
goes in as `GroundMotion(x=GroundMotion.record(accelerations, time_step=0.01))`, in
m/s² whatever the model's units, or with `scale=9.81` for one in g. What `x`, `y`
and `z` of one `GroundMotion` hold acts at the same time.

**Results**, in `resultsbundle.time_history`:

- `maximum` and `minimum`: the greatest and the least value of every displacement,
  force and reaction over time, each at its own moment. They are those of the most
  unfavourable ground motion; with `combination="MEAN"`, which EN 1998-1 allows from
  seven on, the mean of each one's peak.
- `directions`: per axis the greatest base shear, and in `at_peak` the forces and
  displacements that occur together at that moment.
- `runs`: per ground motion the base shear, the ground and the `history_nodes` over
  time.
- `warnings`: for example records that stay under the spectrum they were made for,
  or a time step that is too long.

**The response is linear.** No force is divided by a behaviour factor. Ties, struts,
one-way supports and stiffness curves keep the state they have at the start, and
`time_history_one_way_reversed` names those that would have let go.

`static_load` is the load that rests on the structure meanwhile, gravity as a rule:
with it the results are totals, without it what the ground motion adds.
`include_geometric_stiffness=True` counts the P-Δ effect of that load. Damping is
5 % (`damping`), and masses come from the model and `mass_sources` as above.

## Unity-check reports

The solver can embed one HTML report of every unity check in the result:

```python
from fers_core.builders import check_beam

model = check_beam(5.0, "IPE300", udl=10000.0)
model.settings.analysis_options.include_report_html = True
model.run_analysis()
html = model.unity_report_html()                    # a complete HTML page
```

`render_unity_reports = True` also fills each checked member's
`rendered_report` from its check's `report_template`, and adds those narratives
to the HTML report. Both are off by default, which keeps the result small.
