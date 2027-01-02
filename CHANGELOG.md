# Changelog

## 0.2.123

- **New: solid parts** (engine 0.2.187), for what is no beam and no plate: a lug, a bracket, a thick base plate. A
  `SolidBody` is divided into tetrahedra by the solver and gives the stresses over its whole outside
  ([docs/solids.md](https://github.com/Jeroen124/FERS_core/blob/main/docs/solids.md)).
  - **`SolidBody.from_outline(...)`** draws one from corners, rounded or not, holes and a thickness.
    `SolidBody(points, triangles, triangle_faces, material)` takes the closed outside of any shape.
  - **Supports and loads name its faces by number.** `SolidSupport` holds them `fixed`, `sliding`, by `symmetry`, along
    `axes` or on `springs`; `SolidLoad` puts a `pressure`, a `force`, a `moment` or a `pin` on them. `part.faces` says
    what each face is, and `part.face_at(point)` which one lies there.
  - **Results** are in `solid_results` of a load case or combination: the greatest von Mises and principal stresses of
    the part and of each face, and where they are. `mesh_error` is about how far a stress may be off, and `singular`
    marks one that the theory gives no limit. `solid_meshes` has the points that all stresses belong to.
  - **A `Generic` check** reads `solid_stress(...)` for `all_solids()` or `solid_bodies([1, 2])`. Where the elements are
    too large to tell if the part passes, it is `NotChecked`.
  - **`TemperatureLoad`** takes `solid_body=`, and with `delta_t_formula=` a temperature that differs from place to place.
  - **At most 1,000 solid elements** in a model without a Pro key, and 100,000 with one. The error over it names a size
    of element that fits, or says that none does.
  - **Not beside members or plates**, to first order only, and no check of a joint: no contact, bolts, welds or yielding.
  - **How exact:** on four parts with a known stress it was at most 5 to 18 % off around the size of element that the
    solver chooses, and at most 2 to 6 % around half of it.
  - **The same on every computer:** the same script gives a part the same elements, and so the same stresses.
- **NAFEMS LE10 and LE11** are in the tests, on fewer than 1,000 elements with smaller ones where the stress is read:
  3.3 % and 0.2 % off their targets.
- `fers_core/examples/161_Solid_Thick_Ring.py` compares a ring under pressure with Lamé's formulas.
- **`fers validate`** counts the solid parts, and **`fers check`** names the one that governs.
- **The skill** has a page on solid parts, `reference/solids.md`.

## 0.2.122

- **Pins engine 0.2.186: the EN 1993-1-1 check of members held sideways along their whole length is as fast as that of
  free ones**, with the same utilizations. Purlins under a roof sheet and beams under a floor deck get a short
  `ltb_length`, such as 0.1 m. A hall of 94 members with 40 such purlins and 60 combinations took 9 s and takes 0.5 s.
  - The `message` of such a member says that the length is too short to tip, and its trace gives the least `m_cr` and
    `c1` that the length can have. It gave those of the lowest stretch.
  - A length that can tip, such as 0.3 m of an IPE 100, takes as long as before.

## 0.2.121

- **Pins engine 0.2.185** (results change in every model with plates). Plates bent far too little on a coarse mesh, in
  their own plane most of all, and nothing said so. They have new elements:
  - **A slab of 6 x 6 m, 200 mm thick and clamped along its edges**, sags 1.09 times what it should on 4 x 4 elements,
    for 0.30, and 1.02 times on 8 x 8, for 0.85.
  - **A wall of 6 x 0.5 m on two supports** sags 0.95 times what it should on one row of four elements, for 0.08.
  - **A slab and the walls it is one with** pass their moment on with one element each too, where the joint had none.
    So does a member that ends on one node of a wall: the wall gives there, and the warning `plate_gives_at_one_node`
    says by how much where that matters.
  - **Linear buckling** reads a square plate at 4.00 for 4.00 on 4 x 4 elements, and `theory="Auto"` is `Mindlin` there
    too.
  - **The slab checks:** EN 1992 reads a span on eight elements at 0.97 to 1.10 of its moment on a fine mesh, for 0.99
    to 1.27, and both codes see the peak past the end of a wall on coarse elements. Verdicts can change either way.
  - Models without plates keep their results.
- **New: `PlateResult.nodal_resultants`** has `nx`, `ny`, `nxy`, `mx`, `my` and `mxy` at each corner of an element, by
  node. The largest forces and moments of a plate are there; `resultants` is the middle of the element. The
  `PlateStress` check takes the largest of both, so it reads more where the largest stress is at an edge.
- **Refused by name:** a plate of thickness 0 or less, a plate on a node that is not in the model, and an
  `OrthotropicPlateMaterial` with a `nu_xy` of `sqrt(e_x / e_y)` or more.
- The NAFEMS tests of plates read the stress at the node: LE1 is 0.8 % off its target (was 2.7), LE6 1.7 % (4.4) and T1
  1.6 % (3.3).
- The skill asks for eight elements from support to support and twelve from column to column.

## 0.2.120

- **A beam from `create_beam` or `check_beam` is free to move sideways** (results change). Its two supports turn both ways and
  the model is solved in 3D. The ends turned up and down only, in a 2D model:
  - **An angle or a Z bends sideways too, and sags more.** In `check_beam` an L 100x75x10 in S235 of 3 m under 5 kN/m reads 1.13
    in the EC3 check for 0.99, and sags 23.1 mm for 16.9.
  - **Buckling and vibration find the sideways modes.** An IPE300 of 6 m with 100 kN along it: α_cr 3.5 for 47, and a first
    frequency of 7.6 Hz for 28. In second order a load past such a mode is refused (`second_order_instability`).
  - **A point load twists a channel in `check_beam`**, and so does any load on a cantilever: they act beside its shear centre.
    A UPE200 of 6 m under 10 kN sags 16.5 mm for 11.4, and the check says that the torsion is not checked. In `create_beam` the
    loads pass through the shear centre, and a channel answers as before.
  - First-order forces, sags and checks of I-sections, tubes, timber and concrete do not change.
  - `check_beam(..., restrained=True)` stays in its plane, held by what holds its flange. For a `create_beam` under a deck set
    `settings.analysis_options.dimensionality = Dimensionality.TWO_DIMENSIONAL`.
- **A model with buckling curves from before 0.2.119 says so** when it is loaded, and in `fers solve`, `check`, `validate` and
  `report` (`notes` in the JSON): its tubes, angles and S420 sections by name. The file is solved as it is; make those sections
  again. A pipe or a square box welded from plates cannot be told from a hot-finished one in the file: make those again too.
- The warning on a plane model that gives way sideways no longer tells you to hold it in its plane where nothing does.

## 0.2.119

- **Buckling curves to EN 1993-1-1 Tables 6.2 and 6.4** (results change: these checks read too low):
  - **S420 takes the curves of S235 to S420**, not those of S460: an HEA200 column of 4 m in S420 under 1,200 kN reads
    1.15 for 0.94.
  - **A rectangular tube and an angle buckle sideways on curve d**, those of the library too: an RHS 400x200x10 in S355,
    16 m and free between its ends, under 120 kN at mid-span reads 1.03 for 0.95, and an L200x100x10 of 4 m under 20 kN
    0.80 for 0.64.
  - **`create_rhs(..., fabrication="welded")` is a box of plates**: curve b, not a, and its class counts the whole width
    between the plates. A column of 300x300x10 in S355, 8 m under 2,500 kN, reads 0.90 for 0.82.
  - A pipe with `fabrication="welded"` takes curve c, and a word that is not known is an error. Both passed for
    hot-finished.
- A saved model keeps the curves its sections were saved with. Make a section again to get these.

## 0.2.118

- **New: `ec3_joint_check` checks a bolted steel joint to EN 1993-1-8**: a fin plate, angle cleats, the gusset of a brace,
  an end plate (flush or extended, with a haunch and column stiffeners if there are any) or a column's base plate. It takes
  the joint's bolts, plates and welds and the member ends it is used at, `ends=[(2, "start")]`, and gives a row for each
  bolt row, plate and weld with its calculation. An end plate and a base plate also give their stiffness S_j,ini.
- A force that a joint is not made for reads `NotChecked` with the reason, and so does the concrete around anchors in
  tension (EN 1992-4).
- **Pins engine 0.2.184.** No existing check changes with it.

## 0.2.117

- **Pins engine 0.2.183** (results change), for frames whose columns can turn at their tops or on their feet:
  - **At an angle in plan a hall keeps its beams and braces**, in first order too. Coordinates that are rounded to the
    millimetre put a joint a hair beside the line of its beam or brace, and what nothing held turned through that hair
    until the force was gone, without a message. Two bays of 6 m under 2.5 kN/m, at 17.3°: the hinged column in the middle
    carries 18.75 kN for 15.00, and the beam 11.25 kN·m over it for 0. A bay of 4 m high on ball feet, with braces on
    gussets and 1 kN sideways, goes 0.171 mm for 97.7. The notes `beams_taken_in_line` and `rods_taken_through_joints` name
    what was drawn beside its line.
  - **Halls with beams drawn `Normal` and pinned at both ends between hinged columns solve** in second order, linear
    buckling, the lateral force method, frequencies and the response spectrum. Whether they were refused hung on the last
    bits of a number: second order refused 30 of 60 sound halls.
  - **A `Truss`, tie or strut that passes beside a joint that nothing holds** is an error now, `reactions_miss_load`, with the
    member, the node and the distance. It braced the frame for nothing: 0.033 mm for 9.83. Frequencies, the spectrum and the
    time history of such a frame are right, and linear buckling refuses it.
  - First order takes longer on a large hall at an angle: 0.9 s for 0.1 at 1,045 members.
- **An error on a seismic result counts.** `fers solve`, `fers check` and `SolveWarning` read the errors of the load cases and
  combinations only, so lateral forces that the engine itself called unusable came with exit code 0. They end with 4 and
  "DO NOT USE the seismic results", and `--json` counts them in `seismic_errors`.

## 0.2.116

- **Plate elements are capped like members** (engine 0.2.182): 100 without a key, 10,000 with a Pro key and 1,000,000 with
  an Enterprise one, counted apart from the members. A `PlateSurface` counts as the elements it is meshed into. A larger
  model is not solved: "Number of plate elements (144) exceeds allowed maximum of 100". Results within the caps do not
  change.
- The slab examples of the skill have meshes of at most 100 elements.
- The NAFEMS tests FVP, LE1, LE6 and T1 and two slab tests have more, and run with `FERS_API_KEY` only.

## 0.2.115

- **An area load can lie on a plate in one piece:** `SurfaceLoad(..., continuous=True)` (engine 0.2.181). Each line of
  members then takes its reaction as a stiff support under that plate: 0.375, 1.25 and 0.375 bay on three equal lines, not
  0.5, 1 and 0.5. Uneven bays, overhangs and slanted lines count. Off by default, and models without it keep their results.
  - The plate lies loose: it comes off a line that would have to hold it down, and the warning
    `surface_load_plate_comes_off` names the members. A plate that is fixed to its members, as every one under suction is,
    loads others near such a line more: model it.
- The skill's routine says when to use it.

## 0.2.114

- **Pins engine 0.2.180** (results change):
  - **The EN 1993-1-1 check finds the worst stretch between braces.** With an `ltb_length` shorter than the member set it
    could pass by the stretch with the lowest M_cr: up to 5 % too high for a line, and by a third or more for a member that
    carries little. Of eleven equal spans of 5 m in one set, held every 3.75 m, the eighth read 237.5 kN·m and the fourth,
    which mirrors it, 212.6. Both read 212.6 now. A member reads the stretches that touch it and no others, so for some
    M_cr goes up.
  - **A moment on a member between its ends counts as one at a node.** Under the moment of a bracket M_cr read up to 15 %
    too high. An IPE 300 in S355 of 8 m under 3 kN/m, with 40 kN·m from a bracket at 5.8 m, goes from 197.8 to
    174.5 kN·m, and its utilization from 0.217 to 0.235.
  - **The steel check of a hall takes about a tenth of the time:** 0.7 s for 6.1, for 32 members and 74 combinations of
    wind and snow.

## 0.2.113

- **The skill says how a plate, slab, deck or board divides its load over the members under it** (`reference/routine.md`):
  cut over each member, in one piece over several, or resting on all four edges, and when to model the plate itself.

## 0.2.112

- **`fers sections list 40x40` searches the section names**, as `--contains` does, and `fers sections` alone lists the
  series. Both were refused. Spacing does not matter in a search, and a size starts where the text does: `6x4` does not
  find HSS16X4.
- **`SHS 40x3` is read as `SHS 40x40x3`**, and a name that is not in the library names the closest ones.

## 0.2.111

- **Pins engine 0.2.179** (results change):
  - **The EN 1992-1-1 check reads concrete sections of any shape**: a T-beam, a round column, a box, an I. They read
    `NotChecked`. Two moments at once are held against the resistance in their own direction, and the shear, the minimum
    steel, the stresses, the cracks and the deflections are those of the shape. A flange counts as wide as it is drawn,
    and an L or a Z still reads `NotChecked`. Rectangles keep their numbers.
  - **The bars of a mirrored concrete member are mirrored too**: with `Member(mirror=True)` and other bars at −y than at
    +y, both concrete checks read them at the wrong side.
- **New:** `Section.create_t_section` and `Section.create_circular_section`, and `SectionReinforcement.tee` and
  `.circular` for their bars. `ec2_concrete_check(interaction_surface=True)` checks a rectangle as the other shapes are, and
  `fers_calculations.concrete_section_resistance` gives the resistance of one section without a model.

## 0.2.110

- **Pins engine 0.2.178** (results change):
  - **The moments between the ends of a member that leans, in P-Delta**, count its axial force times the sidestep up to
    there. That is `P_DELTA` by name, a second-order model with a member or scissor hinge and no method named, and any
    model with a cable. The ends were right. A pinned column of 6 m under 400 kN and 6 kN/m of wind, in a frame that sways
    64 mm, read 14.1 or 39.9 kN·m halfway, by the end it was drawn from. It reads 27.0 now, as by hand. A check can come
    out higher or lower: a clamped column without a load across it goes from 2.04 to 1.37 to EN 1993-1-1.
  - **A fixed support stays where it is in second order.** Under a bar on a hinge that only its own tension holds, as a
    hanger or a stay, it moved, and whatever else was fixed there read forces that do not exist: -263 kN in an idle bar.
  - **A high shear lowers the axial resistance too** in the EN 1993-1-1 check (§6.2.10): an SHS 100x100x5 under 0.75 of
    its axial and 0.9 of its shear resistance reads 1.305 for 0.952. Over half of the shear resistance only.
  - **A round tube or bar with a shear along both axes has one row**, `Shear (6.2.6)`, for the two together. A CHS 219.1x8
    under 0.8 of its shear resistance both ways read 0.80 and Green; it reads 1.131. A report template that names
    `{{Shear y (6.2.6)}}` finds the two as `{{Shear (6.2.6)}}`.
  - **A steel section without a section modulus reads `NotChecked` where it bends**, and names the field to fill in. A beam
    at 64 % of its bending resistance read 0.05 and Green. An axis without a moment needs no modulus.
- **The skill's API reference has buckling, a continuous beam and a supported slab.** `reference/api.md` gains alpha_cr
  and effective lengths per load combination (against Euler), a two-span beam with its own `Material` and `Section`
  (against the three-moment equation), and a slab on supported edges with Poisson's ratio through `g_mod` (against
  Navier's series). Agents working from the skill had guessed all three.
- **The skill names the local end forces in full:** `local_start_forces` and `local_end_forces`, without `node`.
- **The skill covers a frame designed in Claude's 3D Builds** (`reference/3d-builds.md`): from the design to a model by
  numbers or by STEP file, what the drawing does not say, and how a new size goes back into the design.
- **`fers_core.settings.analysis_options`** is the module that was misspelled `anlysis_options`; the old name still
  imports. `AnalysisOptions` is exported by `fers_core` as well.

## 0.2.109

- **Pins engine 0.2.177** (results change):
  - **Past the end of a wall, as beside a door, a slab is designed for the mean moment over a strip**, a quarter of the
    shorter span to each side, in both concrete checks. They read each element's own moment there, far too little on long
    elements, so slabs passed that should fail. A floor of 250 mm with a door of 3 m under it read 15 kN·m/m on elements of
    1 m, and 8 in the ACI 318 check. It reads 38 now, and 42 on a fine mesh.
  - **On long elements the result says how much too low that moment can be**, 22 % at a quarter of the span, and the slab
    passes only where it holds that much more. Where the mesh cannot tell, it reads `NotChecked`. Give a slab eight elements
    or more from support to support.
  - **A deck or a strip footing on one row of columns** is designed for the moment that gathers across the row at each
    column. It read as little as half of it: 7.8 kN·m/m where a deck of 2 m on columns 7 m apart has 16.

## 0.2.108

- **Pins engine 0.2.176** (results change):
  - **Load combinations with one name, or without one, each keep their results, and a check reads them all.** Results are
    kept by name, and `LoadCombination()` without a name is "Load Combination" every time. Of two such combinations every
    check read only one, and nothing said so: a shed that fails at 1.35 passed at 0.18.
  - **The first of a name keeps it, the next is "Load Combination (2)".** An empty name becomes "Combination 3" or
    "Load case 3", with its id for the number. The warning `result_sets_renamed` on each result set names the ids, with the
    name before and after.
  - Where the last of a name was kept (second order, ties, struts, one-way supports, imperfections), that name now gives
    the first one.
  - **The EN 1993-1-1 check has a row for the torsion of a tube** (§6.2.7), and its shear and bending count the torque. An
    SHS 100x100x5 in S355 under twice the torque that it resists read 0.0 and Green; it reads 2.0. For any other section
    the message says that the torsion is not checked, and a member that carries nothing else reads `NotChecked`.
  - **Three small faults in the same check:** a shear over its resistance made a bending row negative; a shear about turned
    principal axes (an angle, a Z) is read where it peaks; a thin tube with large corners gets no verdict, where it passed.
- **The AISC 360-22 check covers a flat steel bar** (results change). `Section.create_rectangular_section` writes the
  section's `profile` for steel, as the factories for I sections, tubes and pipes do. Without it the check reported the
  member as `NotChecked`. The Eurocode 3 check gives the same numbers and no longer says that it assumes class 1.

## 0.2.107

- **Pins engine 0.2.175** (results change):
  - **A slack tie or strut bends under the load on it.** A `Tension` member that is pushed, or a `Compression` member that is
    pulled, carries no axial force, and the engine gave it no shear and no moment either, so its check passed at 0.0. It has
    the forces of a simple span now: an HEA 120 of 6 m as a pulled strut under 3 kN/m of wind reads 0.98 to EN 1993-1-1.
    The steel and timber checks still leave the bending of a `Tension` member out.
  - **Its own weight shows as a small axial force**, a pull above and a push below, zero on average. "Zero at both ends" no
    longer tells which members are slack.
  - **A unity check does not read what did not settle** (engine 0.2.174). A combination with one-way supports, ties or struts
    for which the solver found no settled state counts as unsolved: the check reads `Indeterminate`, or `Red` where the others
    already fail, and names the combination in `unsolved_combination_ids`. A frame on three push-only feet read Green 0.355
    on numbers that the result itself called wrong.

## 0.2.106

- **Time-history analysis.** `model.add_time_history_analysis(GroundMotion.from_spectrum(spectrum, count=7), combination="MEAN")`
  shakes the model with accelerograms and follows its response in time.
  - Artificial records follow an elastic spectrum of EN 1998-1 or your own; `GroundMotion.record(accelerations, time_step)`
    takes a measured one. Each ground motion shakes along one, two or three axes at once.
  - `resultsbundle.time_history` holds the greatest and the least of every displacement, force and reaction, what acts
    together at the peak of the base shear, and the chosen nodes over time.
  - `static_load` is the load that rests on the structure meanwhile, and `include_geometric_stiffness=True` counts its
    P-Δ effect. The response is linear: ties and one-way supports keep the state they start in.
  - Example 152 gives a portal frame seven artificial records. The mean of their base shears is 20.95 kN, against 20.75 kN
    by hand from the spectrum they follow.
- **Pins engine 0.2.173** (results change):
  - **A flat slab or a mat is designed for the mean moment over a strip at its columns**, a quarter of the shorter span to
    each side, in both concrete checks. EN 1992 read the elements' centres, which show too little of it on a coarse mesh, so
    slabs passed that should fail: 0.37 on six elements from column to column, where it reads 0.52 now and a fine mesh 0.53.
    ACI 318 read the mesh's peak, which is safe and asks for too much steel.
  - **The EN 1992 check reads the moment in a span by the elements' nodes.** Their centres show too little of it as well: under
    1.15 times the load that its bars hold, a slab of 6 x 6 m on four walls passed at 0.77 on four elements a side.
  - **An element too coarse to tell reads `NotChecked`**, with the width that settles it. Give a slab eight elements or more
    from support to support, and twelve where the engine makes the mesh.
  - **An ACI 318 check in service no longer stops the solve on a rigid member.** A check on all members of a model with one
    rigid link was enough for "index out of bounds" and no result at all. Rigid members have no row of their own now, in
    EN 1992 and EN 1995 too, and a rigid piece inside a beam goes with that beam.
  - **A cantilever that carries something at its tip is no longer read as a span.** Its deflection was measured from the line
    through its ends, which goes down with the tip: a beam of 3 m with 5 kN on an arm at its tip passed on 0.24 mm of 10,
    where the tip goes down 1.25. It is `NotChecked`: "a cantilever", as one with a bare tip was, unless it is over the limit
    already. A row of cantilevers with a beam along their tips is still read as spans, and the result says so.
  - **A loose ring of 32 or more members**, joined to nothing, no longer keeps a check from ending.
  - **A `custom_spectrum` whose table starts at its longest period** was read as that one value at every period. The base
    shear of the portal above came out at 1.5 kN; it is 20.6 kN in either order now.

## 0.2.105

- **Temperature loads.** `TemperatureLoad(case, delta_t=30.0, whole_model=True)` heats the whole model, or one member,
  member set, plate surface or element; `delta_t_y` and `delta_t_z` make one face warmer than the other. What cannot
  expand gets the force, in first order, second order and buckling. `UnitSettings(temperature_unit=...)` gives the degree.
  - A material needs its `thermal_expansion`, and every `MaterialLibrary` preset has it now.
  - A load case takes the action `Temperature`. ASCE 7 leaves its factor to the engineer: `generate_asce7_combinations`
    names such a case and leaves it out.
  - Checked against NAFEMS T1, a membrane with a hot spot: 48.3 MPa beside the spot for 50, and 49.7 on a finer mesh.
- **Pins engine 0.2.170** (results change):
  - **A floor of plates that turns with its beams and columns** leaned on nothing: an L-shaped floor under wind read forces
    4 % too small, and a slab on one column a base shear a fifth too low. A part that only that made-up stiffness holds, such
    as a bracket on one node of a wall, gets the warning `plate_turn_made_up`.
  - **Cables buckle and vibrate with the tension they hang in.** At a reference load they were taut along their chord: a mast
    with four guys read a critical load factor of 4.72 for 0.787.
  - **A loaded beam in P-Delta on a connector that gives along it** feels its own thrust: 53.6 kNm, where it read 46.7.
  - **A load combination numbered 0** stays out of the results of an earthquake.

## 0.2.104

- **Pins engine 0.2.166** (trusses, ties and struts under a load of their own; results change):
  - **A `Truss`, `Tension` or `Compression` member has forces between its ends.** It had its two end forces alone, so its own
    weight or a load on it bent it without a word: 2 m under 19.62 kN/m read 19.6 kN of shear and no moment. It reads
    9.81 kNm now, in the diagram and in the checks: an HEA120 of 6 m under 4 kN/m goes from 0.00, passes, to 1.04, fails.
    The steel and timber checks leave the bending of a `Tension` member out, as a rod hangs in its own weight.
  - **A load that is not even along such a member** went to its ends as in a clamped beam: 1,418 and 82 N where 1,312.5 and
    187.5 are right.
  - **A steel beam in line with a loaded `Tension` member** gets the right lateral-buckling moment: 1.40, where it read 1.74.
  - **The global `maximums` and `minimums` of an earthquake result** no longer hold forces in the member's own axes.
- `fers solve` counts and names the warnings of the seismic analysis with the others (`1 warning (seismic_too_few_modes)`).
  It read the load cases and combinations only, so a base shear from too few modes came without a word.

## 0.2.103

- **Pins engine 0.2.165** (hinged columns, rods with a pretension, seismic modes; results change):
  - **Frames on hinged columns sway as by hand** in first order. A beam pinned at both ends between columns that are hinged at
    their tops can spin about its own axis. The solver held that with springs, and they took part of the load: two columns of
    4 m, HEA140 about the weak axis, with 1 kN sideways swayed 9.12 mm where 13.05 mm is right. Since 0.2.101 most of those
    frames were called a mechanism (`singular_model`).
  - **A rod with a `pretension` goes slack.** A `Tension` or `Compression` member with a `pretension` took force of the wrong
    sign too: of two crossing rods with 1 N in them the one pulled with 60.6 kN and the other pushed with 62.4. The first
    pulls with 120.9 now and the second hangs slack, as without a pretension.
  - A hall that has both can be refused as singular in second order and by the lateral-force method where it was solved
    before: the rods that pushed often hid that its beams can spin.
  - **A seismic analysis warns when its modes take too little of the mass** (`seismic_too_few_modes`): the base shear then
    comes out too low, down to nothing in a hall with pinned beams. The warning says to raise `num_modes`. A part that next to
    nothing holds is named too (`seismic_mass_not_held`). No number changes.

## 0.2.102

- **Reinforced concrete to ACI 318-19.** `unity_checks.aci318_concrete_check(...)` checks beams and columns with a
  solid rectangle, slabs, and the slab at each column and point support. Pins engine 0.2.164.
  - Strength combinations (`generate_asce7_combinations`) get axial force with flexure, shear, and the limits on bars,
    stirrups and ties; SLS ones crack control and the deflections of Table 24.2.2, which read each load case's
    `action` and `psi_2`. Every result states the steel its forces ask for.
  - A slender column gets the moment magnifier of §6.6.4 in rows of its own. In a first-order solve the frame has to
    be marked `braced=True`; else it reads `NotChecked`.
  - The moments of a slab are followed over each element, so that a strip reads right on a coarse mesh too. What a mesh
    cannot show reads `NotChecked`: one element between two supports that take a moment, or one beside a column that is
    longer or wider than a quarter of the shorter span.
  - Springs at all nodes of a slab are soil: what they push is a load on it. A much stiffer one among them is a pile, and
    equal ones 0.6 m or more apart, which may be either, get no verdict. A footing under one column bends by the moment
    of the soil pressure past the column's face, shared over its width.
  - A column of steel or timber needs `punching_support_width`, the side of its base or cap plate: the slab counts as
    loaded up to midway between the column's sides and the plate's edges (§13.2.7).
  - A slab with `one_way_span` on its reinforcement needs no bars for a face that only its twist stretches, short of
    cracking it, nor for what Poisson's ratio brings across the span.
- **Concrete in US terms.** `ConcreteProperties(fc_prime=..., lightweight_factor=...)`, the presets
  `MaterialLibrary.concrete_3000psi()` to `concrete_8000psi()`, and `us_bar("#8")` for the diameter of a bar.
- **The AISC 360-22 check under the Direct Analysis Method** (results change). Over α·P_r/P_ns = 0.5 the magnifier B1
  takes the stiffness 0.8·τ_b·EI; it took 0.8·EI, by which a stocky beam-column could read up to 2 % too low. P_ns of a
  section with slender parts is that of its effective area. Slender flanges about the weak axis hold 1.4 % more
  (F6-4 of the 2022 edition).
- **`MaterialLibrary.A500_GrC_round()` has F_y = 50 ksi**, the yield stress of round HSS since A500-21. It was 46.
- **The deflection a check reads** (`unity_checks.member_deflection`, and the timber and concrete checks' own) leaves
  out shear deformation in a model with `include_shear_deformation=False`, as the solve does (results change).
- **Bending of slabs to EN 1992** (engine 0.2.163; results change):
  - The moment at a wall, a beam or a fixed edge counts. An element read its moment at its own centre, where it is
    smaller, so a coarse mesh could pass a slab that fails: two spans of 5 m over a wall read 0.55 on four elements a
    span, and read 1.05 now, as by hand.
  - It is read at the face of a wall of plates or of a rectangular concrete beam, and at the axis of any other support.
    The row `Moment at the line support` says which.
  - Where the mesh is too coarse to tell, the result is `NotChecked` and names the width of element that settles it.
  - Moments in the span and over a column are still read at the elements' centres, too little on a coarse mesh: give a slab
    at least eight elements from support to support, and twelve where it spans both ways or stands on columns.
- **Punching to EN 1992** (results change): between a column above and one below of two sizes the loaded area is that
  of the column which brings the force, not the smaller; a column beside a step in the slab's edge is an edge column,
  not a corner one; and coordinates rounded to three decimals no longer move a result.
- An SLS combination marked `AllowableStress` is read by the steel, timber and concrete checks, which skipped it.

## 0.2.101

- **Pins engine 0.2.162** (members that are drawn in pieces, and loads that a solve lost; results change):
  - The steel, timber and concrete checks measure a member along the straight run it is part of, where it is in no member
    set or in one whose members do not all lie on one line. They took the length of the piece, and did not say so: a pinned
    column of 6 m, HEA140 in S355 under 200 kN, reads 1.105 in one piece and read 0.377 in two. It reads 1.105 either way
    now. The run ends where another member, a plate or a support that holds it both ways comes in, and the message names it.
  - What comes in from the side counts as a hold, whether anything braces it or not. Where two columns are only tied to
    each other halfway, give their set its buckling lengths.
  - `buckling_restraints` count along the run. In a set that is not one line they were ignored.
  - A post or a beam that carries an arm at its free end is a cantilever: a GL24h post with a bracket on top reads 0.611,
    where it read 0.183.
  - A long row of posts or beams in one set no longer passes for one beam. 41 beams IPE400 of 4 m, 5 m apart under 300 kN
    each, read 0.174 and read 0.241 now, as 40 of them did.
  - Point loads a rounding apart, such as 0.3 and 3 * 0.1, act at one place. The engine stopped on them or lost part of the
    load, and 150 kN at 0.1 mm from a node gave 150.488 kN of reactions.
  - Every part of a model has to balance by itself, not only the whole. A result that lost over 1 % of its load has the new
    error `reactions_miss_load`, which `fers solve` and `fers check` exit 4 on; between 0.1 and 1 % it is a warning.
  - A member whose set is one straight line keeps its numbers.

## 0.2.100

- The README's first example shows what it prints now: utilization 3.19 at a ULS moment of 67.5 kNm. It still had the
  2.87 of a load factor of 1.35. The README links to a guide for building your own agent. Results do not change.

## 0.2.99

- **Pins engine 0.2.161** (the steel check of slender webs, and vibration of models with hinged members; results change):
  - The check to EN 1993-1-1 looks at shear buckling of a slender web, to EN 1993-1-5 §5. It compared the shear with
    the resistance to yielding however thin the web was, and did not say so. A welded girder of 1500 x 300 x 8 x 15 in
    S355 under 1,000 kN of shear reads 1.31, where it read 0.69.
  - Where the shear is over half of what the web holds, the bending beside it is checked too (§7.1).
  - Both work from the plate sizes in `Section.profile`, for the web of an I and the walls of a rectangular tube: with
    stiffeners at the supports and none between them, as the message says. An angle, a channel or a section made from
    bare numbers reads as before, and its message now says that shear buckling is not checked.
  - The mass of a member with a hinge, or of a `Truss`, `Tension` or `Compression` member, reaches its joints through its
    releases. A joint had to swing the beams that only lean on it, so frequencies and earthquake forces came out too low. A
    clamped column of 4 m with a beam of 12 m pinned to its top reads 3.22 Hz and 745 N of base shear, for 2.96 Hz and
    605 N. A model without such members keeps its numbers.
  - A beam that can spin about its own axis with its two joints no longer stops the search for modes. It reads 0 Hz and
    takes one of the modes asked for: ask for more where `participating_mass_ratio` is low.
  - With X up, the refusal of a seismic analysis with two spectra and no `directions` gave advice that led to too small a
    base shear. It now says which spectrum each axis takes. Only words change.

## 0.2.98

- The Claude plugin's README no longer tells users to add the local MCP server: the plugin does not declare it, and the
  Claude directory refuses a plugin that points to a server it does not declare. The hosted connector and
  `pip install FERS` stay as they were. Results do not change.

## 0.2.97

- **Pins engine 0.2.160** (the concrete check of slabs; results change):
  - An element beside a support that is wider than twice the effective depth read its shear too far from the support, so a
    coarse mesh could pass a slab that fails. It is now read at its centre and at d from the support with all of the load
    between: it fails by the first, passes by the second, and between the two it is `NotChecked`. The message then says how
    wide the elements may be. A cover of 3 x 3 m and 400 mm that carries 1.12 of its shear resistance passed at 0.90 on
    three elements a side.
  - A light partition, or a small force on a node near a support, no longer makes a floor fail in shear. A floor of 6 x 6 m
    and 200 mm under 20 kN/m² with a partition of 3 kN/m read up to 1.41, and reads 0.39 to 0.43.
  - A floor drawn as a surface on held nodes no longer fails in its corners with a mesh of triangles.
- **With it engine 0.2.159** (automatic meshes of plate surfaces; results change where the old mesh was off):
  - Surfaces of one `mesh_group_id` keep to their `target_size`. The mesh along shared edges could grow until it was
    many times finer than asked, or stop with "Plate element triangle is degenerate": nine bays of 5.7 x 6.1 m at
    0.75 m got 31,202 nodes and get 907. The coarser mesh that was asked for deflects a little less; give a smaller
    `target_size` for the old accuracy.
  - Walls and slabs drawn as one group no longer read too high in the concrete shear check: 6 x 6 m of 200 mm on four
    walls under 12.6 kN/m² read 1.12 to 1.21 before and 0.30 to 0.35 now. By hand it is 0.29.
  - A model turned in plan gets the same mesh, and so the same results, as the model drawn square.
  - A wall with a door from the floor and a triangular surface are refined to the target size. A surface with nodes
    along a slanted edge solves, and an opening on a sloped edge no longer stops the engine.

## 0.2.95

- **Pins engine 0.2.158** (the seismic analysis; results change):
  - Without `directions` a model is shaken along its two horizontal axes, X and Z with Y up. It was X and Y, so along
    the vertical and never along Z. A plane model that is held out of its plane is shaken in it alone. Where
    `gravity_direction` is left at −Y and neither the mass sources nor the supports show that Y is up, the solver
    refuses and says what to give. It also refuses where Z would be shaken with another spectrum than the other axis.
  - The lateral-force method takes 15 % off the base shear (λ = 0.85) only for a building that says it has three
    storeys or more. It took that from three different node heights on: a frame of one storey with a node halfway a post
    read 144.5 kN for 170.0, one of two storeys 257.9 for 303.5. A taller building reads 18 % more until it gives its
    storeys, and the result says so.
  - New warnings: the vertical shaken on a horizontal spectrum, a horizontal axis that is not shaken, a spectrum that is
    not read, storey heights along a `gravity_direction` that looks forgotten, and mass sources with loads that point
    up. A negative ψ is refused.
- **`SeismicAnalysisSettings(storeys=...)`**, the number of storeys the lateral-force method asks for. The texts of the
  spectra and of `directions` say what the solver does with them.

## 0.2.94

- **Pins engine 0.2.157** (the steel check; results change for slender sections):
  - The check to EN 1993-1-1 works out the cross-section class itself, for each load combination, from the plate sizes
    in `Section.profile`. It took class 1 for every section with plastic moduli, so a slender section was checked on
    its full area. An SHS 400 x 400 x 6 in S355 as a 3 m strut under 2,850 kN reads 1.39, where it read 0.88.
  - Class 3 takes the elastic moduli, class 4 the effective area and moduli to EN 1993-1-5. A round tube of class 4
    reads `NotChecked` with the reason, and the check as a whole no longer passes on the other members.
  - A `section_class` you give goes first, as before. An angle, a channel or a section made from bare numbers has no
    plate sizes: class 1 is assumed for it, and the message says so.
  - The message names the class, the part of the section that sets it and where it came from.

## 0.2.93

- **Pins engine 0.2.154** (plates, and the concrete check of slabs; results change), and with it 0.2.153:
  - A Mindlin plate, which `Auto` is, no longer favours one corner of each element. A square slab on its four edges was
    sheared most in one corner, and a thin plate on a coarse mesh came out far too stiff: a square 100 times as wide as
    it is thick deflected 32 % of what it should on 8 x 8 quads, and deflects 72 % now. On fine meshes the numbers move
    a little. Kirchhoff plates and membranes keep theirs.
  - An ordinary floor slab no longer fails in shear. 6 x 6 m of 200 mm on four held edges under 12.6 kN/m² read 0.92 to
    2.14 where a hand calculation gives 0.29, and reads 0.23 to 0.30. An element beside a wall, a beam or a row of held
    nodes counts its shear toward them, and along them only what bends the slab that way: the rest is where its twist
    closes. A light bar, a kerb or a stair's riser is no such support, and there all of the shear counts.
  - A slab of two elements each way reads `NotChecked` where it does not fail: such a mesh cannot show its shear.
  - The slab check says when the moment at a wall or a fixed edge asks for more than the one at the element's centre,
    which it reads, and whether the check would fail with it. The verdict does not change.
  - A steel or timber column without a buckling length says so in the result's `message` in a first-order solve, as a
    concrete one does: a column that holds the frame against sway buckles over more than its own length.
  - A seismic mass source whose load has no part along `gravity_direction` is refused, and one with less than half of
    it there is warned of. The mass was lost without a word, as in a model drawn with Z up that gives no direction.
- **The skill's slab example** reads the bars from the worst plate element. The governing result can be a node's
  punching, which asks for none, and the example stopped with an error there.

## 0.2.92

- **Pins engine 0.2.152** (the steel and the timber member check; results change for some members):
  - A member in tension over one part and in compression over the rest is checked for buckling on that compression,
    also where the tension is the larger. The checks to EN 1993-1-1 and EN 1995-1-1 read one axial force per member,
    the largest of either sign. An HEA 120 in S235 over 5 m with 240 kN of tension and 160 kN of compression read 0.40
    on the tension; its compression is 1.11 times the buckling resistance, and that is what it reads now.
  - The timber check gives such a member its tension rows and its compression rows.
  - A tension-only member or a cable is no longer checked for buckling, in the AISC check too: its own weight leaves a
    trace of compression near its lower end, and a long rod could fail on that.
  - A member whose axial force keeps one sign reads as before.

## 0.2.91

- **Pins engine 0.2.151** (the concrete check, and plates in a model drawn at an angle; results change):
  - A braced column with small end moments is no longer taken as stocky in a first-order solve. The slenderness limit
    of EN 1992-1-1 §5.8.3.1 read the end moments however small they were; r_m is now 1.0 while the imperfection moment
    N_Ed·e_i is the larger part, and counts that moment in both ends above it. A 300 x 300 column over 5 m that read
    0.50 with ±0.1 kNm at its ends reads 0.97, as it does without them.
  - A column without a buckling length says so in the result's `message` in a first-order solve, unless `braced=True`:
    one that holds the frame against sway buckles over more than its own length.
  - Slabs: the shear of an element in the punching zone of a column or a support is that node's punching check, so a
    flat slab no longer fails at every support on the peak the mesh gives there. An element beside a column that
    passes a moment to the slab can still fail in shear.
  - Two plate surfaces that share an edge stay joined when the model is turned. Where a coordinate on that edge was
    zero but for rounding, as after a rotation in code, they came apart without a warning: two 4 x 4 m slabs turned a
    quarter gave 23.1 mm for 13.1. Models typed on a square grid were right.
  - The punching perimeter at an edge or corner column of a turned slab keeps all its corners. It read too short,
    which was on the safe side.

## 0.2.90

- **ASCE 7-22 combinations, §2.4.5 equation 9** (allowable stress, snow beside an earthquake) takes 0.1·S, where it
  took 0.525·S (results change: that combination gets lighter).
- **`generate_asce7_combinations()` warns** when a load case that carries load, or the self-weight, has no `action`:
  such a case is in no combination, which nothing said. The warning names the cases.
- **W24X55 to AISC 360-22** carries the Manual's k_des in its `profile`, so its web is beyond the limit of G2.1(a) at
  50 ksi, as the Specification's note says: φ_v = 0.90 where it was 1.00 (results change: 10 % less shear strength). Its
  web also counts as slightly more slender in compression (about 1 % less strength for a short column).

## 0.2.89

- **Steel members to AISC 360-22, in LRFD or ASD.** `unity_checks.aisc360_steel_check(...)`, and `check_beam(...,
  code="AISC 360-22", design_method="LRFD")`. Sections carry the plate thicknesses the check classifies from
  (`Section.profile`): every factory and every catalogue section fills it. `Material(ultimate_stress=...)` gives F_u.
- **ASCE 7-22 load combinations.** `LoadCase(action=...)` ("Dead", "Live", "RoofLive", "Snow", "Rain", "Wind",
  "Seismic") and `model.generate_asce7_combinations()`: the §2.3 strength (LRFD) set and the §2.4 (ASD) set,
  marked `design_basis="AllowableStress"`, which only an ASD check reads. "Effects of one or more loads not
  acting" are investigated: each row comes again without L, without its companion roof load and, beside E,
  without S.
- **US units.** ASTM presets (`MaterialLibrary.A992()`, `A572_Gr50`, `A36`, `A500_GrC_rect`, `A500_GrC_round`,
  `A53_GrB`), `Material.in_units("ksi", "lb/ft3")`, and `Section.from_name(name, material, length_unit="in")`
  for a model stored in those units. Pins engine 0.2.150.
- **`AnalysisOptions(direct_analysis=True)`**: the stiffness reduction of AISC 360 §C2.3 for the Direct Analysis
  Method, E and G of the steel × 0.8 in the load cases and combinations (the modal, buckling and seismic analyses
  keep the full stiffness).

## 0.2.88

- **Concrete slabs and punching to EN 1992-1-1.** `ec2_concrete_check` on plates (`plate_surfaces`,
  `plate_elements`, `all_plates`): bending in both directions at both faces, shear without links, crack width, and
  punching at each column and point support. The bars are the plate's (`PlateReinforcement`, four layers, and
  `one_way_span` where the slab spans one way); every element states the steel each layer needs. Pins engine 0.2.149.

## 0.2.86

- **`AnalysisOptions(max_step_halvings=...)`** bounds how often a second-order solve halves the load steps of a
  step that does not converge before it gives up (0 to 20; the engine's default stays 10). Each halving starts the
  load schedule again in twice as many steps as the try before, so where a structure has no equilibrium past some
  load every halving costs about twice the one before: a lower number gives up sooner.
- Pins engine 0.2.148. The licence check asks again after a temporary answer (HTTP 429, 500, 502, 503 or 504)
  within `license_timeout`, and raises `FersTimeoutError` if the answers stay temporary, where one such answer
  raised `RuntimeError`. A lateral-force seismic analysis balances its reactions against the base shear also where
  a mass sits on a held support or a sliding end (results change), and `one_way_contact_not_settled` states its
  forces and displacements in the model's units.

## 0.2.85

- **Reinforced concrete to EN 1992-1-1.** `unity_checks.ec2_concrete_check` checks beams and columns with a solid
  rectangle: bending with axial force, shear, slenderness, and at SLS stresses, crack width and the cracked
  deflection with creep. The bars are the section's (`SectionReinforcement`, `Section(reinforcement=...)`), the
  concrete the material's (`ConcreteProperties`; the presets carry their class, C40/50 and C45/55 are new). Every
  result states the reinforcement the forces ask for. Slabs follow.
- Pins engine 0.2.147. A timber cantilever column with no buckling length given takes L_cr = 2·L per plane, and
  past a restraint, where it took L (results change); the check deflection of a beam with point loads between its
  ends, and of a member with a roll, is the solve's own.

## 0.2.84

- Pins engine 0.2.146: P-Delta reads each beam's axial force as its solve carries it, so a column's sway no longer
  grows as it shortens (+1.8 % for a column a hundred times thinner at 0.63 of its critical load). LinearMpc holds the
  supports of nodes only plates use; a tie's pretension is no seismic mass; a concave or crossed plate quad is
  refused; buckling at a small reference load scales; a past-critical stop carries `code` and `past_critical` on its
  failure entry.
- `hold_out_of_plane()` is suggested only when a flagged result leaves its plane, moving along its normal or turning
  about an axis in it. A 7 m cantilever whose large linear deflection stayed in its plane was told to hold what its
  members held.

## 0.2.83

- Pins engine 0.2.145: a unity check does not read a combination the solver flags (`singular_model`,
  `second_order_instability`). It reads Indeterminate and names it in `unsolved_combination_ids`, or Red when what it
  did read already fails; a mechanism could read Green. A stiff rigid link no longer hides a second-order
  instability, a plate surface with a member point load and a modal analysis of an unsupported frame solve, and a
  rigid member is rigid in twist, so buckling factors of models with rigid members rise slightly.

## 0.2.82

- Pins engine 0.2.144: a check that evaluates nothing reads `NotChecked` with the reason in `message` (it read
  Green at 0), and `fers check` quotes it. The LTB row carries its M_cr, C1, λ_LT, curve, χ_LT and M_b,Rd in `ltb`;
  a C1 of 0 or less is refused, and a second-order solve that gives way says where.

## 0.2.81

- **`Section.create_cfs_z` calculates the Z it draws.** It meshed the Z turned over, top flange down, so `i_yz` and
  `principal_axis_angle` had the wrong sign (the principal axes leaned the other way), and with unequal flanges so
  had `y_s`. Area, I_y, I_z, J and I_w are unchanged.
- `centroid_y` and `centroid_z` are the centroid's local y and z in the section's own outline, as documented. They
  were crossed, and the C, Z and angle were meshed away from their outlines, so a viewer that centres the outline
  on them drew channels, angles, Cs and Zs 18 to 47 mm off the member axis. The solver does not read them.
- The drawn outlines of `Section.create_cfs_c` and `create_cfs_z` are whole: the Z had no bottom flange (it enclosed
  71 % of its area), a C without lips had its flange tips cut at 45°, and neither drew its bends at `r_out`.

## 0.2.80

- Pins engine 0.2.143: an `ltb_length` gives the same LTB check however many members the set is cut into (the
  worst stretch of that length), and a support inside a member set shortens its buckling lengths in what it holds.

## 0.2.79

- Pins engine 0.2.142: an EC3 check given `z_g` with `c2 = 0` is refused (the load height did nothing), and a
  check with a capacity of 0 reads Red instead of writing a result that cannot be read back.
- 188 cold-formed tubes (EN 10219-2) join the library: the SCI Blue Book's CHS, SHS and RHS sizes it did not
  name, with 2t, 2.5t or 3t corners and curve c. `hollow_standard` tells a cold-formed CHS too.
- A column leaning less than 0.81° counts as vertical in `local_coordinate_system()`, as in the engine: its plotted
  section and moment diagram no longer turn a quarter turn from what was calculated.

## 0.2.78

- Pins engine 0.2.141: a unity check that cannot form a number (no value, NaN, an evaluation error) reads
  `NotChecked`, not Green, and plate checks see elements meshed from surfaces.

## 0.2.77

- Library SHS and RHS have the rounded corners their product standards work them out with, so **A drops 0.7–6 %
  and I and W 1–11 %**: 93 are hot-finished (EN 10210-2), the 29 with a 3 or 6 mm wall cold-formed (EN 10219-2,
  curve c). `hollow_standard(name)` says which; `create_rhs` takes `r_in`; a tube's c/t is at least (h − 3t)/t.

## 0.2.76

- Section factories mesh a profile alike in m, mm and in: a section in mm builds in under a second, not over a minute,
  and is no longer turned 90° to principal axes. **Meshed values move slightly**: J by up to -1.7% in m (catalogue
  too) and +0.7% in in, shear areas by up to 1.2%, i_w by 0.3%; area, I and moduli do not move.

## 0.2.75

- Pins engine 0.2.140, so a solve now does what 0.2.74 describes: a `2D` model stays in its plane, and surfaces with
  one `mesh_group_id` share their edge nodes.

## 0.2.74

- `MemberHinge(hinge_type="PINNED")` with no release value is the pin it names (`rotational_release_my`/`_mz` 0) and
  warns; `UnitSettings(system="imperial")` with every unit metric is refused. `system` left out follows the units.
- `generate_plate_meshes` shares nodes between surfaces, and surfaces with one `mesh_group_id` share their edge
  nodes; hanging nodes warn. Engine 0.2.140 does the same, and holds a `2D` model out of its plane.

## 0.2.73

- Engine 0.2.139: a buckling analysis finds lateral torsional buckling, so **α_cr can drop** for a beam free to twist;
  `add_buckling_analysis(include_moment_terms=False)` gives the old factors. `DistributedLoad` and `MemberPointLoad`
  take `offset=(y, z)`, where the load acts from the member's axis.

## 0.2.72

- `NodalLoad(load_type="moment")` returns a `NodalMoment`, so the moment reaches the rotations. It was written as a
  nodal load, which the engine applied as a force of the same number. An unknown `load_type` is refused.

## 0.2.71

- `plot_results_2d` and `plot_results_3d` draw a moment on its tension side, both alike and whichever way a member
  runs. **Moment diagrams can change side.** Both read better: curves follow the shear between stations, values at
  the ends and peaks in kN·m, a planar structure face on with Y up (`plane="auto"` in 2D).

## 0.2.70

- `plot_results_2d` and `plot_results_3d` draw member forces with the values of `plot_diagram`: no sign flip at the
  member's end, and the curve runs through every station the solver gives. The interactive `N` layer is tension
  positive.

## 0.2.69

- `create_ipe_section`, `create_he` and `create_welded_i_section` take `length_unit`, the model's lengthUnit (default m):
  Table 6.2 picks the buckling curve by flange thickness in mm, and a section in mm or in got a lower curve than it
  should. **A model in another unit than m refuses such a section made without it.**

## 0.2.68

- A member's force diagrams (`plot_diagram`, `render_diagram`) no longer flip sign at its end: they read the end force
  as the force in the member, so a truss bar's constant force is drawn constant. **The `N` diagram plots tension
  positive**, like `N_start`; `fx` stays the raw local force.

## 0.2.67

- A member result gives its axial force with tension positive: `N_start`, `N_end`, and `N_max`/`N_min` along the
  member. Local `fx` is the force on the member, positive at the start of a strut and negative at its end.

## 0.2.66

- The section factories read a material's yield stress in its new `pressure_unit` (default Pa; a loaded model sets its
  own) when they set the EN 1993 class: ksi or MPa was read as Pa, so a class 4 section came out class 1. **Such sections
  can now be class 2 to 4.** A model refuses a section classified in another unit, and reads `mpa` as MPa, `pa` as Pa.

## 0.2.65

- The skill follows one routine: what was read and what was assumed, a stop on a result that may not be used, one
  independent check and a calculation note (`reference/routine.md`). The plugin adds a `checker` agent that redoes a
  governing value by hand.
- `fers check` calls a check that evaluated no rule, or that reads exactly 0, undecided (exit 5). It was a pass.

## 0.2.64

- Engine 0.2.137: a model can be stored in US units: `UnitSettings(length_unit="ft", force_unit="kip",
  pressure_unit="ksi", density_unit="lb/ft3")`, also `in`, `lbf` and `psi`.
- Library sections and `MaterialLibrary` presets are SI: a model in other units that uses them is refused, not solved wrong.

## 0.2.63

- Engine 0.2.136: a `MemberDeflection` check on a member set that is not one line of members (it branches, or holds several
  beams) reads `NotChecked` and says why; its number was mostly the structure's sway. Give each beam a set of its own.

## 0.2.62

- Engine 0.2.135: a `SurfaceLoad` keeps its whole load beside a line of members that stops short; it lost part of it.
  **Forces go up there, and gable walls on columns get other numbers.**
- The EN 1993 lateral-torsional check reads a piece drawn against the rest of its member set the right way round. With
  concentrated moments that check was up to 16 % too low: **such a member that passed can now fail.**
- A `MemberDeflection` check on a branching member set gives the same answer every run.

## 0.2.61

- Engine 0.2.130: a `SurfaceLoad` keeps its whole load on members cut into pieces, or with a point load on them; it lost
  most of it. **Forces and utilizations of such models go up.**
- `run_analysis_from_file` on a file that still holds results returns the new ones only.
- `Material(density=0)` solves: a material without weight or mass.

## 0.2.60

- Engine 0.2.129: self-weight takes plates too (density·thickness·g). **If your dead load already holds the plates'
  weight, take it out, or it counts twice.** A flat `Membrane` sheet that sags under a load says so (`membrane_sag`).
- The self-weight case as a seismic mass source no longer counts that weight twice; the lateral-force method counts
  plate mass.

## 0.2.59

- `FERS.translate_model` copies the whole model, loads and settings included, without its results; it left most of
  that out. `translate_member_set` keeps every property and the nodes its members share.
- `create_combined_model_pattern` keeps scissor hinges, and copies a member that is in two sets once.

## 0.2.58

- `Member(weight_override=0.0)` makes a member weightless; it gave the section's own weight, with no warning. A
  moved copy (`translate_model`, `translate_member_set`) keeps its override.
- `weight_override` on a `Cable` or `Rigid` member, which the solver ignores, raises `ValueError`.

## 0.2.57

- Engine 0.2.128: second order is about three times faster on a large frame, and with `P_DELTA` and a loose
  `tolerance` (0.01) a combination or a load case is no longer returned as its first-order start: it takes a
  correction first. Results can move within the tolerance.

## 0.2.56

- Engine 0.2.127: a check left partly undone (a timber member whose strength the EN 1995 check does not cover,
  a steel brace in a timber set) no longer reads as a pass: it is `NotChecked`, with what was checked and why.

## 0.2.55

- Engine 0.2.126 and its EN 1995-1-1 timber check: `unity_checks.ec5_timber_check`, with
  `LoadCase(load_duration=..., psi_2=...)` for k_mod and creep and `Material(timber=TimberProperties("GL30c"))`
  for any EN 338 / EN 14080 class. The timber presets carry their class.

## 0.2.54

- Timber: `MaterialLibrary.timber_C24` and three more (EN 338 / EN 14080 mean values), and
  `Section.create_rectangular_section`. On engine 0.2.125 a steel check reports a timber member
  `NotChecked`; `check_beam` and `check_strut` refuse timber, and `fers check` exits 5.

## 0.2.53

### A hollow section with rounded corners draws its corners outward

- `ShapePath.create_rhs_profile` with `r_out` swept every corner arc the wrong way, so
  the tube's outline was dented in each corner. Its hole now runs clockwise, as in
  `create_chs_profile`. Section properties never came from the outline and are unchanged.

## 0.2.52

### Second-order results change slightly: the default `tolerance` is 1e-6

- `AnalysisOptions.tolerance` defaults to 1e-6, down from 0.01, where a second-order
  solve could stop short and still report `converged: true`: a cantilever at 0.63 of
  its Euler load swayed 3.6 % too little. A saved file keeps the `tolerance` it carries.

## 0.2.51

### A solve that must not be used warns

- `run_analysis()` gives a `SolveWarning` when a result set carries solver errors,
  did not converge or failed, in the words `fers solve` prints. It does not raise.
- `model.hold_out_of_plane()` holds every node of a planar model in its plane. A
  second-order solve refuses a plane frame that is free to buckle sideways.
- Result objects print their numbers, `errors_and_warnings` and `solver_diagnostics`
  read by attribute as well as by key, and `check_beam` takes `c1`.

## 0.2.50

`fers_calculations` is pinned to 0.2.124, up from 0.2.123. `fers_core.types` is
stamped 0.2.124.

### Engine 0.2.124: buckling and modal settle one-way supports

- Buckling, modal, seismic and time history use the `positive_only` and
  `negative_only` supports in contact under their own reference load. They read
  what the last load case solved had left released. Without a reference every
  one-way support is held, with the warning `one_way_supports_held`.
- A lift-off loop that came back to a contact set it had tried gave up. It now
  goes on one support at a time.

## 0.2.49

`fers_calculations` is pinned to 0.2.123, up from 0.2.122. `fers_core.types` is
stamped 0.2.123.

### Engine 0.2.123: one-way supports lift off under result requests

- A `positive_only` or `negative_only` support lifts off again when the model
  asks for `result_requests`. Since engine 0.2.82 it stayed held there, and the
  combination came back `converged: false` with `singular_model`.
- In second order a foot in tension could stay held, with its tension reported
  as 0. It lifts now. A lift-off that does not settle is the error
  `one_way_contact_not_settled`.

## 0.2.48

`fers_calculations` is pinned to 0.2.122, up from 0.2.120. `fers_core.types` is
stamped 0.2.122.

- Engine 0.2.121: a plate's `classification` is read, and each buckling mode gives
  the share of plates without a surface in `participation_by_plate_classification`.
- Engine 0.2.122: in a combination with a geometric imperfection, surface loads
  stay on the plates and members they load. A wall leaning along its normal used
  to lose its wind there.

## 0.2.47

`fers_calculations` is pinned to 0.2.120, up from 0.2.118. `fers_core.types` is
stamped 0.2.120.

### Engine 0.2.119: plates in buckling

- Plates now carry geometric stiffness in buckling and in a preloaded modal
  analysis. Each buckling mode gives their share in `participation_by_plate_surface`.

### Engine 0.2.120: plate pressures in the model's units

- **Breaking:** `PlatePressure.magnitude` is read in the model's force and length
  units, as surface loads are. It used to be N/m² whatever the units.

## 0.2.46

`fers_calculations` is pinned to 0.2.118, up from 0.2.117. `fers_core.types` is
stamped 0.2.118.

### Engine 0.2.118: a support secant at the solve's own precision no longer fails the step

- A second-order step whose support stiffness curve stopped within the solve's
  own precision of settled no longer reports `converged: false` with
  `support_secant_not_settled`. The warning, where it remains, names the
  spring, and `solver_diagnostics.support_secant_gap` reports the measure.

## 0.2.45

- Engine 0.2.117: short rigid links no longer stall a second-order solve; their bending
  stiffness is capped (`AnalysisOptions(rigid_stiffness_ratio=...)`, default 1e5), and
  `solver_diagnostics.rounding_bound` says how much residual rounding can leave.

## 0.2.44

### `from fers_core import *` works without the plotting extra

- `__all__` listed `ModelRenderer` and `ResultRenderer`, which need pyvista, so a
  star import after a plain `pip install FERS` raised `ImportError`. They are no
  longer in `__all__`; `fers_core.ModelRenderer` and `fers_core.ResultRenderer`
  resolve as before with `FERS[plot]` installed.

## 0.2.43

`fers_calculations` is pinned to 0.2.116, up from 0.2.115. `fers_core.types` is
stamped 0.2.116.

### Engine 0.2.116: the buckling analysis can mesh the members itself

- **`BucklingAnalysisSettings(elements_per_member=n)`**, 1 to 16, runs the
  buckling eigen analysis on a copy of the model with each member cut into `n`
  equal elements. One cubic element per member overstates `alpha_cr` by up to
  12/π², about 21 % on a pinned column, on the unsafe side; four put it within
  0.1 % of Euler. The static results keep the model as given.
- Left whole: truss, tension-only, compression-only, cable and rigid members,
  members whose two ends release the same translation or torsion, and members in
  tension under the reference load. A new warning,
  `buckling_tension_members_whole`, says when the tension stiffening that whole
  members carry is large enough to matter.
- A 2D frame stays planar: the new nodes are held out of plane like the model's
  own.
- `results.buckling["mesh_refinement"]` reports the elements per member, how
  many members were cut and left whole, and the refined model's DOFs. Mode
  shapes report the model's own nodes.
- Omitted or 1, every result is as before. A refined model over 1,000,000 DOFs
  is refused.

## 0.2.42

### `check_beam` matches the hosted tool: `restrained`, loads in kN, ULS factor 1.5

- **`restrained=True`** leaves the lateral-torsional buckling check (6.3.2) out,
  for a compression flange held continuously by decking or a slab. Before, every
  `check_beam` included it, so a restrained beam read too high.
- **`load_kN_per_m` and `point_load_kN`** take the load in kN, as FERS Cloud's
  hosted `check_beam` does. `udl` and `point_load` stay in N/m and N: a kN value
  given there is a load 1,000 times too small, and the check passes.
- **The default ULS factor is 1.5** (the imposed-load factor of EN 1990), up from
  1.35, as on the hosted tool. A call without `uls_factor` now gives an 11 % higher
  utilization; pass `uls_factor=1.35` for a permanent load.
- A steel grade spelled `steel_S355`, as the hosted tools write it, is read by
  `check_beam` and by `fers sections get --material`.
- `fers sections show` is `fers sections get`.

## 0.2.41

`fers_calculations` is pinned to 0.2.115, up from 0.2.113, so this release carries
engines 0.2.114 and 0.2.115. The schema is unchanged; `fers_core.types` is stamped
0.2.115.

### Engine 0.2.115: a past-critical verdict engages the slack members a buckling mode stretches

- A second-order step that fails past the critical load stops with "the load is
  past the elastic critical load" (since 0.2.107). On drive-in racks under a load
  with no sideways component, the rear tension-only strips sit slack at about 0 N,
  and the check read the rack without them: it refused combinations at 50–97 % of
  the load that a sway settles by taking up a strip. The check now engages the
  slack members the buckling mode stretches, on the side that adds less stiffness,
  and reads the critical load again. The verdict stands only when the mode
  stretches nothing more, and the message says how many members it engaged.
- A guy that a push already holds taut is no reason to engage the slack one on the
  far side, so a guyed column pushed past its critical load is refused as before.
- When a load step failed and the schedule refined, the next attempt started in
  the tension-only set the failed one ended in. One rack that took 14 s on engine
  0.2.110 failed after 22 minutes on 0.2.112 and 0.2.114. It now converges in
  23 s, at the same result. The engine's 941-model corpus is unchanged.

### Engine 0.2.114: a support curve driven by its own spring reads its reaction

- A support stiffness curve that reads its own spring's reaction, such as a
  base rotational spring whose stiffness follows the base moment (`Mz`), sat
  at its first point whatever the load, with no warning. It now reads the
  spring's reaction. A 3 m column pushed 10 kN at its top on such a curve
  moved 39.43 mm, at the curve's initial stiffness; now 75.43 mm, the closed
  form. A 6 m portal's base moment goes from 6,818.16 to 6,343.74 N·m in
  Linear and from 6,914.12 to 6,429.39 N·m in Nonlinear.
- A `P_DELTA` or hinged solve could stop at a support stiffness that had just
  changed, and report `converged: true` 0.27 % off. The last load step now
  waits for the support curves to settle, as it does for connectors. If it
  runs out of iterations first, it returns its last state with
  `converged: false` and the warning `support_secant_not_settled`.
- A curve on a fixed support's reaction, such as a base plate's stiffness on
  the column's axial force, reads as before. Such models move by 4e-5 at most.

## 0.2.40

### Engine 0.2.113: second-order load steps read connectors at the moment and the pretension they carry

`fers_calculations` is pinned to 0.2.113, up from 0.2.112. The schema is
unchanged; `fers_core.types` is stamped 0.2.113.

- A Nonlinear solve that steps its load read a connector on a span-loaded
  member at the whole load's fixed-end forces, so a `Failure` connector could
  break at the first step under a load it holds. A portal's 25 kN·m
  connectors now hold 19,602 N·m, as a constant spring of their stiffness does.
- A moment–rotation connector now gets past its knee onto a near-flat segment.
  A diagram flat at 25 kN·m gives 25,000 N·m, where the solve failed, or came
  back at 62,269 N·m with `converged: true`. Free play reads its gap.
- Each load step carries all of a tie's pretension. A connector that the
  pretension alone breaks held in Nonlinear once the load relieved it; it now
  breaks there too, as in Linear.
- A Nonlinear model on `rigid_strategy: LinearMpc` with rigid links and no
  connectors came back `converged: false` with `corotational_not_used`: the
  corotational correction never converged there. It now gives the answer of
  the same model without the rigid links. On support stiffness curves such a
  model panicked; it solves now.

## 0.2.39

### `axial_slack` is left to the engine unless you set it

`AnalysisOptions` wrote `axial_slack: 500` (N) into every model that did not set
it, while the engine's own default is 1e-3. A file without the field therefore
solved with one value through `fers check` and another through `fers solve`.

The value is the force below which a member gets no geometric stiffness, and the
switching band of tension- and compression-only members. At 500 N, α_cr came out
high: on the Simple Shed template 31.09 against 30.90 (mode 1), and 6–11 % on
modes 2 and 3 of the shed and the solar rail. First-order results of the SDK's
examples are unchanged or move under 0.1 %.

`axial_slack` is now written only when set. A model that sets it, or a saved file
that carries it, keeps its value.

## 0.2.38

### Engine 0.2.112: a tension-only member at its switching point is held engaged

`fers_calculations` is pinned to 0.2.112, up from 0.2.111. The schema is
unchanged; `fers_core.types` is stamped 0.2.112.

- On drive-in racks under vertical load, rear strips sat right at the
  tension-only switch: released, the rack swayed into them; engaged, they were
  a few newtons short. A second-order solve cycled until the step failed, and
  the past-critical check then refused the combination at 60–97 % of the load,
  or the step halved for 907 s. Those racks now converge in about 2 s.
- A member the solve has itself switched back on now stays engaged while its
  wrong-sign force is within `EA·1e-6` (0.2 MPa in steel). Such a result carries
  the warning `unilateral_held_engaged`, naming the members and the largest
  force. Members the solve never re-engaged keep the old test.
- A frozen last step still gets no past-critical check, so one rack that is
  really past critical now ends `converged: false` with `active_set_frozen`
  instead of "buckles at 98.5 %". Both refuse the load.

## 0.2.37

### Engine 0.2.111: a quad's stresses in one frame, and a meshed surface returns its mesh

`fers_calculations` is pinned to 0.2.111, up from 0.2.110.

- A quad plate element without `local_x_direction` reported its resultants
  across two frames: pure tension of 1,000 N/m read nx 750, ny 250, nxy -250, and
  its von Mises stress was 21 % low. It now reports them in one frame, the quad's
  first edge. A plate von Mises check on such a quad moves with it. Triangles,
  and quads with a local x, are unchanged.
- `results.plate_mesh` holds the mesh the engine made of `plate_surfaces`: the
  generated elements and every node they use, in the model's units. A meshed
  surface's `plate_results` name those elements and nodes, which are in no
  input. None when no surface was meshed.

## 0.2.36

### `fers check` refuses a key the engine would ignore; engine 0.2.110 names them

A misspelled field took its default with no word: `"ordre": "NONLINEAR"` in
`analysis.options` gave a first-order check, exit 0. `fers check` reads the file
into SDK objects, which dropped the key before the engine could see it.

- `fers check` now refuses such a file before solving: exit 2, naming each path
  (`$.analysis.options.ordre`), and `ignored_keys` in `--json`.
- `fers_calculations` is pinned to 0.2.110, up from 0.2.109. Its result sets carry
  `ignored_input_fields` for every key it ignored, and `fers solve` reads that as
  "do not use the numbers" (exit 4).
- Ten keys FERS Cloud and earlier FERS versions write, which the engine reads
  nowhere (node `classification`, `weightUnit`, `temperatureUnit`, …), are not
  reported, by `fers validate` either. The engine skips the same ten.

## 0.2.35

### Engine 0.2.109: a second-order solve settles its k(M) connectors, or says it did not

`fers_calculations` is pinned to 0.2.109, up from 0.2.108. A Nonlinear solve of
a model with a stiffness curve on a member hinge (a connector stiffness that
follows an end force, such as the moment) could stop before that stiffness had
settled on its curve and still report `converged: true` with no warning. On a
beam whose connectors no node can move it made a single pass: measured on a
clamped 6 m beam under 10 kN/m, the end moment came out 8.6 % short on a gently
softening curve and 74 % short on a steep one. The last load step now converges
only once every such stiffness is within 1e-6 of its curve. A step that runs
out of iterations first keeps its last balanced state, with `converged: false`
and a `hinge_secant_not_settled` warning naming the connector. Models without
these connector curves, moment–rotation diagrams included, solve as in 0.2.108.
The schema is unchanged; `fers_core.types` is stamped 0.2.109.

## 0.2.34

### Engine 0.2.108: a Linear analysis takes stiffness curves, each set at its own load

`fers_calculations` is pinned to 0.2.108, up from 0.2.107. A Linear analysis
of a model with a stiffness curve on a support, or a stiffness curve or
moment–rotation diagram on a member hinge, was refused ("require NonLinear
(second-order) analysis order"). It now solves: each load case and each
combination on its own, at its own load, with every curve iterated to its
secant there. The results do not superpose: a combination is not the sum of
its load cases' results, and each such result says so in the new
`solver_diagnostics.curve_secant_iterations`. A set whose curves do not settle
fails alone, in `load_case_failures` or `solve_failures`, naming the curve.
The buckling reference of a span-loaded member with a curve hinge now reads its
connector at the reference load's own secant. `StiffnessCurveConfig`'s
docstring says this, and `fers_core.types` takes the new field.

## 0.2.33

### Engine 0.2.107: a second-order solve past its critical load stops at once and says so

`fers_calculations` is pinned to 0.2.107, up from 0.2.106. A second-order load
step that did not converge was halved up to ten times, and each halving ran the
load schedule again from its first step. Past the elastic critical load none of
that can help, because there is no equilibrium to find. Such a combination took
minutes to hours and then failed with "non-descent at αmin; flip-left failed;
max substepping reached".

The engine now checks a failed step against the critical load of the last
equilibrium it found, with the tension- and compression-only members as they
were engaged there. If the step was carrying the load past it, the combination
fails at once, and `solve_failures` says so: "Second-order: the load is past
the elastic critical load of the model. Linearized about the equilibrium found
at 80.0 % of the load, the model buckles at 94.7 %, …". Combinations that
converge are unchanged. `fers_core.types` only takes the new engine version.

## 0.2.32

### A plate with only some stiffness modifiers set now solves

`PlateStiffnessModifiers(membrane=0.5)` left `bending` and `shear` as `None`,
and `to_dict()` wrote them as JSON `null`. The engine reads a missing factor as
1.0 but refuses a `null` one, so the solve stopped with "JSON deserialization
error: invalid type: null, expected f64", naming neither the plate nor the
field. Setting one factor and leaving the others at 1.0 (cracked concrete in
bending only, say) is the normal use. `to_dict()` now leaves an unset factor
out, on plates and plate surfaces alike, so the engine applies 1.0. A model
read back with `from_dict` still has `None` for the factors it left out.
Factors that are set, including 0.0, are written as before. The engine pin
stays at 0.2.106.

## 0.2.31

A shorter README: what FERS computes, one checked example, how it is tested, and
links. The longer sections moved to `docs/` (results, hinges, self-weight and
seismic, keys and timeouts, the command line), with the example's utilization
updated to the 2.87 the current engine gives. Banner comments are gone from the
code, and the plotting methods share one result-set picker, which now refuses a
load-case index of 0 instead of taking the last one.

## 0.2.30

### Engine 0.2.106: plate models are assembled sparse

`fers_calculations` is pinned to 0.2.106, up from 0.2.105. A model with plates
built its stiffness as one dense (7 × nodes)² matrix, and its reactions came
from a second one. Past about 2,300 nodes that stopped the browser engine, and
natively it took gigabytes: a 2,701-node membrane model with 9 load cases
peaked at 10.6 GB and then failed. Plates now go straight into the sparse
stiffness, and that model solves in 0.5 s and 0.34 GB. Results are unchanged
up to round-off, with one exception: on a plate model, a `Spring` support (or
a bedded one-way support in contact) now reports its reaction, −k·u. Before,
it reported 0, and the reactions did not add up to the load.
`fers_core.types` is unchanged apart from the engine version it names.

## 0.2.29

### Engine 0.2.105: a mode shape's rotations are in proportion with its translations

`fers_calculations` is pinned to 0.2.105, up from 0.2.104. The engine scales
each buckling and modal mode so its largest translation is 1, but it did so in
metres, and the translations were then read in the model's length unit. In a
model in mm or cm, a mode's rotations were therefore out of proportion with its
translations by the length factor (1000 in mm, 100 in cm). From 0.2.105 the
rotations and warping of `modes[].displacements`, in buckling, every
`buckling_runs` entry and modal results, are scaled with the translations.
Models in metres are unchanged, and so are every critical load factor and
frequency. FERS's own plots draw load cases and combinations, not mode shapes,
so they look the same; code that reads mode rotations from a mm or cm model
now gets them multiplied by the metres per model unit (0.001 in mm, 0.01 in cm).
`fers_core.types` takes the engine's new descriptions of the two
`displacements` fields; no field changes.

## 0.2.28

### Engine 0.2.104: a solve can report how far it has come

`fers_calculations` is pinned to 0.2.104, up from 0.2.103. The engine now
counts a solve's steps (its load cases, load combinations and modal, buckling
and seismic analyses) and can report each one as it finishes. FERS Studio
shows this as a percentage while a calculation runs. A Python solve runs as
before and its results are unchanged. The schema is unchanged, so
`fers_core.types` moves only its engine-version stamp.

### The Claude plugin uses the hosted FERS connector

`plugins/fers/.mcp.json` now points at the hosted server,
`https://ferscloud.com/api/mcp`, instead of starting `@ferscloud/fers-mcp` with
`npx`. Anthropic's directory takes an MCP server that runs on the user's
computer only from a Verified organization, and refused the plugin for it. The
connector signs in with a FERS account and returns a link that solves the model
in the browser. The skill now says so, and solves with `pip install FERS` as
well where it can run Python, for numbers in the chat. The local server is
still one command away: `claude mcp add fers-local -- npx -y @ferscloud/fers-mcp`.

## 0.2.27

### Engine 0.2.103: a second-order solve no longer stops on a stale tangent or while it is still converging

`fers_calculations` is pinned to 0.2.103, up from 0.2.102. Two ways a
second-order solve could stop short of equilibrium are closed:

- A stop on a stiffness factorisation reused from an earlier iteration is
  retried on a fresh one. A column stayed by a cable stopped 1.6 N short of a
  5 kN push that way before 0.2.85, which then refactorised every iteration
  of a model with a cable. That rule is gone; the retry covers it, and the
  results of models with a cable move by up to 2e-5, towards equilibrium.
- Rigid links on the `LinearMpc` strategy solve on the engine's dense path.
  There the solve stopped as soon as the displacement settled, even while the
  residual was still falling fast: a short column under a rigid cap stopped 5 %
  out of equilibrium, flagged `second_order_residual_floor`. It now converges.

The warning `second_order_residual_floor` now names which exit kept the step.
The schema is unchanged, so `fers_core.types` moves only its engine-version
stamp.

## 0.2.26

### The Claude plugin on fers-mcp 2.102.0

`plugins/fers/.mcp.json` pins `@ferscloud/fers-mcp@2.102.0`, up from 2.99.0:
the local MCP server on engine 0.2.102. It refuses a `stiffness_curve` on a
support condition that is not `Spring`, as `fers_core` already did, and
`set_support` now makes a warping curve a `Spring` like the other six DOFs
instead of sending it beside a `Fixed` warping condition.

The engine pin stays at 0.2.102, so `fers_core` itself is unchanged.

## 0.2.25

### Engine 0.2.102: a stiffness curve on a support condition that is not Spring is refused

`fers_calculations` is pinned to 0.2.102, up from 0.2.101. The engine now
refuses a `stiffness_curve` on any support condition but `Spring`, naming the
support, the axis and the condition type. Up to 0.2.101 it accepted one and
read it before the type: a `Fixed` DOF lost its reaction, a `Free` DOF became a
spring, and a one-way DOF never released or pulled after release.

`SupportCondition` already refused that combination, so a model built with
`fers_core` solves exactly as before. What changes is a model written as JSON
by hand or by another tool. The schema's shape is unchanged, so
`fers_core.types` moves only its engine-version stamp.

## 0.2.24

### Engine 0.2.101, and the Claude plugin on fers-mcp 2.99.0

`fers_calculations` is pinned to 0.2.101, up from 0.2.99. Neither 0.2.100 nor
0.2.101 changes the engine: 0.2.100 fixes how the npm package's model types are
built, and 0.2.101 renames a benchmark binary that the wheel's SBOM lists. The
schema is unchanged, so `fers_core.types` moves only its engine-version stamp.

`plugins/fers/.mcp.json` pins `@ferscloud/fers-mcp@2.99.0`, up from 2.82.0: the
local MCP server on engine 0.2.99, with the same neutral wording in its tool
descriptions.

## 0.2.23

### Engine 0.2.99; neutral wording in examples and descriptions

`fers_calculations` is pinned to 0.2.99, up from 0.2.97. This includes 0.2.98,
which adds a WASM export only; the Python package is unchanged by it. 0.2.99
changes wording only: five field descriptions in the schema (and so in
`fers_core.types`) now give neutral examples.

Examples, docstrings and the README use the same neutral wording: example 055
turns a frame in plan, example 131's base plates are column base plates, and
the `result_requests` example names its members `Column_1`. No behaviour
changes.

## 0.2.22

### Engine 0.2.97: tension-only members in first-order combinations; a frozen set is not converged

`fers_calculations` is pinned to 0.2.97, up from 0.2.95. This includes 0.2.96.

- **0.2.96:** a first-order load combination now settles its tension- and
  compression-only members both ways, as a load case always did. Before, a
  combination that re-engaged a member could end with a tension-only member
  in compression, or a slack one stretched. Both were in balance and had no
  warning.
- **0.2.97:** when a second-order solve cannot settle which tension- or
  compression-only members are engaged and freezes the set, it now reports
  `converged: false` beside the `active_set_frozen` warning. Before, it
  reported `converged: true`.

## 0.2.21

### Engine 0.2.95: tension- and compression-only members in a second-order solve

`fers_calculations` is pinned to 0.2.95, up from 0.2.94. Three fixes to the
second-order active-set loop:

- A tension-only member that re-engaged after a step had converged was
  measured against a stale residual. It could report a force no node balanced,
  with `converged: true`, or the solve could fail with "non-descent at αmin".
- Members that steer each other, such as strips in a braced plane beside an
  unbraced bay, no longer go round in circles: the set now pivots one member at
  a time until it settles.
- A frozen active set reports the equilibrium it converged to, and the
  `active_set_frozen` warning describes the state reported.

## 0.2.20

### Engine 0.2.94: the member-deflection check sees self-weight and surface loads

`fers_calculations` is pinned to 0.2.94, up from 0.2.93. The member-deflection
check rebuilds a member's sag from its span loads, and it did not see
self-weight or surface loads spread onto members. A beam carrying only its own
weight was checked at 80 % of its sag. Those loads now reach the check.

The same check read E in the model's pressure unit against forces in its force
unit. With `force_unit="kN"` and `pressure_unit="MPa"` (or `"Pa"`), the sag was
off by a factor of 1000. N·m·Pa (the default), N·mm·MPa and kN·m·kPa were right.

## 0.2.19

### Engine 0.2.93: an explicit `ltb_length` keeps the eigenvalue C1

`fers_calculations` is pinned to 0.2.93, up from 0.2.92. With an explicit
`ltb_length` on a member set, 0.2.92 still used the quarter-point C1, so a
length equal to the span gave a slightly different result from the default.
C1 now comes from the eigenvalue solve over the member's diagram and is applied
at the given length.

## 0.2.18

### Engine 0.2.92: the LTB check takes M_cr from an eigenvalue solve

`fers_calculations` is pinned to 0.2.92, up from 0.2.91. The EN 1993-1-1
lateral-torsional buckling check took C1 from the quarter-point formula and
checked every member, cantilevers included, as a fork-supported span. It now
solves for M_cr over the LTB length with the member's exact moment diagram.

- **Cantilevers were unconservative.** A 3 m IPE 300 cantilever under a UDL had
  M_cr = 584 kN·m; with its root free to warp it is 407. Across IPE 300,
  IPE 600 and HEB 300 cantilevers of 1.5–6 m the utilization was up to 20 % low.
  A free end (no support, no restraint, no other member) is now a cantilever
  tip and the other end a root free to warp; the check's message says so.
- **Multi-span lengths were very conservative:** three 6 m spans with one 18 m
  LTB length had C1 = 1.14, now 2.13.
- An explicit `c1` in the check, or an explicit `ltb_length`, keeps the formula.

## 0.2.17

### Engine 0.2.91: C1 is back to the 0.2.89 rule

`fers_calculations` is pinned to 0.2.91, up from 0.2.90. Engine 0.2.90 let the
lateral-torsional buckling factor C1 take its M_max from the exact peaks
between the stations too. That made the LTB check less conservative: a beam of
three 6 m spans without lateral restraint at the inner supports went from 3.0
to 1.54. A change in that direction should follow a check against a reference
solution, so 0.2.91 restores C1 as it was. The exact demands (M_Ed, V_Ed, N_Ed)
and envelopes from 0.2.90 stay.

## 0.2.16

### Engine 0.2.90: member extremes and check demands miss no peak

`fers_calculations` is pinned to 0.2.90, up from 0.2.89. A member's results
carry its internal forces at three stations (L/4, L/2, 3L/4), and the
envelopes (`maximums`, `local_maximums` and their minimums) and every unity
check's `Max`/`Min`/`MaxAbs`, the EN 1993-1-1 check among them, read only
those and the ends. A peak between them was missed, on the low side: a 6 m
simply supported beam with 10 kN/m on its first half peaks at 25.31 kN·m (at
3L/8) and was reported as 22.50; an IPE 300 EC3 bending check on it read 0.152
instead of 0.171. The engine now finds where each force peaks between load ends
and uses those points too. `section_forces` and `internal_force_series` keep
their stations.

### Engine 0.2.90: the envelopes take the end as an internal force

The end node force is in the reaction convention, and the envelopes used it
raw: a simply supported beam's shear envelope read 30 kN one way and 15 kN the
other, and a 10 kN tie read −10 to +10 kN. Both ends are now internal forces.

### Engine 0.2.90: the unity report names the major axis

The HTML report adds "(major axis)" or "(minor axis)" after a member's
`Bending y/z` and `Shear y/z` rows, from the section's principal inertias.

## 0.2.15

### Engine 0.2.89: the calculation trace prints at least four significant figures

`fers_calculations` is pinned to 0.2.89, up from 0.2.88. The trace's numbers
(each check's `substituted` line and the unity-check report) printed four
decimals between 10⁻³ and 10⁶, so an area in m² came out with two figures: an
IPE 400's shear area in the §6.2.6 line read `0.0043`, and a hand check from it
gave 0.0747 against the solver's 0.0752. It now reads `0.004272`. Values do not
change, only how they are printed.

## 0.2.14

### Engine 0.2.88: the EC3 shear check uses EN 1993-1-1's A_v

`fers_calculations` is pinned to 0.2.88, up from 0.2.87. The §6.2.6 shear check
divided by `a_sz` and `a_sy`, the Timoshenko shear areas the element uses for
shear deformation. EN 1993-1-1 §6.2.6(3) gives its own A_v per section type,
and for the sections it covers that area is the larger one. The parametric and
catalogue sections now carry it in `Section.ec3` as `a_v_y` (shear along the
depth) and `a_v_z`, and the engine checks shear and the §6.2.8 reduction
against it.

| Section | Stiffness area | §6.2.6(3) A_v |
|---|---|---|
| IPE 300, along the web | 2,076 mm² | 2,569 mm² (a) |
| HEB 300, along the web | 3,226 mm² | 4,747 mm² (a) |
| UB 457×191×67, along the web | 3,716 mm² | 4,207 mm² (a) |
| RHS 200×100×8, along the depth | 2,867 mm² | 3,029 mm² (f) |
| CHS 168.3×5 | 1,283 mm² | 1,630 mm² (g) |

- **Shear utilizations go down**, by the ratio of the two areas: a 6 m IPE 300
  under 13.5 kN/m design load from 0.144 to 0.116. They were on the safe side,
  but not the code's numbers, and a hand check found the difference.
- Where the clause has no formula, nothing changes: angles, cold-formed open
  sections, and a rolled I or channel across its flanges stay on the stiffness
  areas. η is 1.0, the clause's conservative value.
- British Steel and AISC sections compute A_v on their published area.
- The trace's shear row prints the A_v it used.
- A section built with `Section(...)` directly gets none unless you put them
  in `ec3`; `code_shear_areas()` in `fers_core.members.ec3_section` gives them
  from the dimensions.

### Engine 0.2.88: a truss, tie or strut with an end offset is attached by a rigid arm

A beam's end offset was a rigid arm on every solve path; a truss, tie or
strut had it only in the corotational solve. Its first-order and P-Delta
stiffness ignored the arm, so a node's rotation did not move the work point,
and its end forces reached the nodes without the arm's moment. A tie 0.3 m
below its node at a column head: head sway 0.184 mm before, 0.336 mm now, as
a model with the arm built as a stiff beam gives.

## 0.2.13

### Engine 0.2.87: the default second-order method carries a member's own bow

`fers_calculations` is pinned to 0.2.87, up from 0.2.86. A model that names no
`nonlinear_method` and has no member hinges is solved corotationally. That
element turned with its chord but stayed straight between its ends, so a member
modelled as one element had no P-δ at all. It now bows.

- **Coarse second-order models move, toward the converged answer.** A 6 m
  HEB200 cantilever column as one element, 500 kN + 10 kN sideways
  (N/N_cr = 0.61): tip sway 120.2 mm before, 151.5 mm now, 153.0 mm closed
  form. A portal with one element per member and 900 kN per column swayed
  67.2 mm, now 75.3 mm (79.4 mm with 16 elements): 0.2.86 was 15 %
  unconservative there. Split into 16 elements, the two engines agree within
  0.5 %.
- **A member whose ends are held apart now shows its membrane force.**
- `P_DELTA` and first-order results do not change, nor do members with a member
  hinge or a scissor release.
- A mechanism still reports `singular_model`.

### Engine 0.2.87: a Free account's API key solves at Free

`api_key` with a Free account's key raised "Your account does not have a
premium license" before solving anything, with a link that was a 404. It now
solves at Free-tier limits (non-commercial use, up to 100 members) with a
`UserWarning` on stderr that links the pricing page, so `fers solve --json`
keeps clean JSON on stdout. A stall, an unreachable server or a rejected key
still raises as before. The README and example 203 say so.

### Engine 0.2.87: two more fixes

- **A member with end offsets reports the right forces in a corotational
  solve.** The force recovery counted each offset's arm twice; the
  displacements were right.
- **A cable's deflected-shape stations follow its end nodes**, on the chord
  between them, where every station used to be zero.

### Examples 201 and 202: the API key link

They sent you to `ferscloud.com/settings/api-keys`, which does not exist. API
keys are on your profile page, `ferscloud.com/profile`.

The plugin's version follows the SDK's, so it goes out as 0.2.13. Its MCP
server pin is unchanged.

## 0.2.12

### Engine 0.2.86: a large-displacement result is no longer called unstable while it is stable

`fers_calculations` is pinned to 0.2.86, up from 0.2.85. The schema did not
change, and no displacement, force or reaction moves. What changes is the
error `second_order_instability` on a second-order result solved with the
corotational method. That is the method of a model that names none and has no
member hinges.

The engine attached the error after testing a stiffness built on the
undeformed shape. A member that has rotated has shortened along its old axis,
and the test read that shortening as compression.

The figures below are from a 3 m fixed-free column, 250 x 250 mm,
E = 32.836 GPa, with a 5 mm bow and 10 kN sideways on its tip. Its buckling
load is pi^2 EI / 4L^2 = 2930 kN.

- **Below the buckling load the error is gone.** It came from 0.8 of the
  buckling load, where the tip sways 61.1 mm (beam-column closed form
  61.6 mm).
- **Above the buckling load the buckled shape comes back without an error.**
  At 4000 kN the tip ends 2.2558 m sideways and 1.5537 m down. The elastica
  gives 2.2584 m and 1.5470 m. The displacements are large and they are right.
  The engine does not say that the load is above the buckling load; a buckling
  analysis does.
- **An unstable state keeps the error.** A perfectly straight column with
  nothing to push it sideways stays straight above its buckling load, and is
  flagged. A `P_DELTA` result above the buckling load is flagged as before.
- **Such a solve is faster.** A false verdict made the engine solve a second
  time in full steps: 246 iterations for 87 on the column at 0.8.
- **Three saved example models change**, in
  `fers_core/examples/json_input_solver`. `085_triple_cantilever_3D_rotated_45Y`
  and `911_double_cantilever` lose the error. `084_triple_cantilever_3D`
  failed in that second solve and now gives a result.

The plugin's version follows the SDK's, so it goes out as 0.2.12. Its MCP
server pin is unchanged.

## 0.2.11

### Engine 0.2.85: a cable under its own weight solves clean, and a load along its span is refused

`fers_calculations` is pinned to 0.2.85, up from 0.2.84. The schema did not
change. Only models with a `Cable` member are affected.

The figures below are from a 4 m column on a fixed base with a cable from a
second support 3 m away to its head (unstretched 5.01 m), 3734.6 N in all.

- **A cable under its own weight no longer comes back as `singular_model`.** A
  cable carries its weight in the catenary. The engine's statics check did not
  count that weight as load, while the reactions carried it, so every load
  case and combination in which a cable weighed was refused as a mechanism.
  The supports carried 3734.6 N of 3734.6 N and the case was refused. Now it
  solves clean, with the same numbers.
- **A load along a cable's span is refused, by name.** A distributed load on a
  cable, a member point load or point moment inside its span, and a surface
  load whose strip lands on one now fail validation, with the load, the load
  case and the member in the message. Before, the load went to the cable's two
  end nodes: the cable's force and sag ignored it, and the share at a
  supported end was in no reaction, 250 N of a 500 N line load. A point load
  at a cable's end is a load on that node, as before. **A model with a load on
  a cable's span no longer solves.** Apply the load to nodes.
- **A model with a cable reaches equilibrium where it could stop short.** With
  its weight and a 5 kN push the column stopped 2.1 N from equilibrium,
  flagged `converged: false` with `second_order_residual_floor`, and a
  combination of the two stopped 364 N out. Both now converge. **Results of
  cable models move** by what they were out. The second-order solve of a
  cable model takes about 30 % longer on a frame of a thousand members.

The plugin's version follows the SDK's, so it goes out as 0.2.11. Its MCP
server pin is unchanged.

## 0.2.10

### Engine 0.2.84: a slack tie or strut standing on a support keeps its weight in the reactions

`fers_calculations` is pinned to 0.2.84, up from 0.2.83. The schema did not
change. Only support reactions move, and only in a model where a tension-only
or compression-only member goes slack.

A slack tie or strut carries no force, but its own weight, or a line load on
it, still acts at its two ends. The half at a supported end was missing from
that support's reaction, so the reactions summed to less than the load: by
half the weight of every slack member standing on a support. Member forces,
displacements and unity checks were right and have not moved.

- **The reactions now sum to the load.** A 4 m column on a fixed base, with a
  5 m tension-only brace from a second support to its head, weighs 1771.2 N.
  With a push on the head that takes the brace slack, the supports carried
  1655.7 N. Now they carry 1771.2 N, and the brace's support carries half the
  brace, 115.5 N. **Reactions of such models rise.**
- **That column no longer comes back as `singular_model`.** Where the missing
  share passed 1 % of the load, the engine's statics check refused a sound
  result as a mechanism.
- **A larger frame was short without a word.** A steel hall with tension-only
  X-bracing from its pinned bases was 1182.2 N short in its permanent load
  case, 0.40 % of it: four slack wall diagonals at half their weight each.

The plugin's version follows the SDK's, so it goes out as 0.2.10. Its MCP
server pin is unchanged.

## 0.2.9

### The skill says how to reproduce a textbook result

The skill's note on shear deformation now covers forces as well as deflections
and names the switch. A continuous beam's support moment comes out about 1 %
below the three-moment value with a catalogue section, because its shear area
makes the member Timoshenko. Setting
`analysis_options.include_shear_deformation = False` gives the textbook value
exactly. Before, an agent that saw the 1 % gap could guess the cause but not
check it. No code or engine change; the engine pin stays at 0.2.83.

## 0.2.8

### Engine 0.2.83: §6.3.3 for biaxial bending with lateral-torsional buckling

`fers_calculations` is pinned to 0.2.83, up from 0.2.82. The schema did not
change. Only EN 1993-1-1 unity checks move, in the cases below.

- **§6.3.3 runs with N_Ed = 0** for a member bent about both axes, with
  lateral-torsional buckling evaluated and no compression. Before, it got the
  LTB row, which reads the major-axis moment alone, and §6.2.1, which leaves out
  χ_LT, so nothing combined χ_LT with the minor-axis moment. A 4 m IPE 300 under
  M_y = 60 kN·m and M_z = 5 kN·m went from 0.654 to 0.824. A member in tension
  gets the same check, and its tension is not counted. **Utilizations of such
  members can rise.**
- **Annex A at N_Ed = 0** takes C_my at its limit of 1.
- **A round-off axial force is zero,** as a round-off shear or moment has been
  since 0.2.77.
- **A class 4 section needs W_eff about each axis it bends about.** With a real
  minor-axis moment and no `ec3.wel_z_eff`, the check is skipped and names the
  missing property. Before, it used the gross modulus, which overstates
  M_c,Rd.

### The Claude plugin runs fers-mcp 2.82.0

`plugins/fers/.mcp.json` pins `@ferscloud/fers-mcp@2.82.0`, up from 2.80.0: the
local MCP server on engine 0.2.82, whose second order at a million members
needs much less memory, and whose `validate_model` accepts exactly the enum
spellings the engine reads.

The plugin's version follows the SDK's, so it goes out as 0.2.8.

## 0.2.7

### Engine 0.2.82: a million-member model solves in second order

`fers_calculations` is pinned to 0.2.82, up from 0.2.80. Results are
byte-identical to 0.2.80's.

- **Second order at 1,000,000 members.** On 16 cores and 64 GB, a model
  of 1,083,083 members with 15 load cases, 25 combinations and result requests
  solves in second order in 56 minutes, one combination at a time, peaking at
  15.1 GB. On 0.2.80 it would have needed an estimated 31 to 41 GB.
- **A result set keeps only what its result requests read.** A load case or
  combination keeps just those values from the moment it is stored, and a
  Newton-Raphson iteration holds fewer copies of the stiffness matrix. At
  54,873 members a second-order solve now peaks at 0.76 GB, where 0.2.80
  peaked at 1.97 GB.
- **The stability check after a second-order solve reuses the stiffness
  matrix** the steps assembled, instead of building it again.
- **`run_analysis_to_file` and `fers solve` write the result as it is
  serialised,** without holding a copy of it. At a million members, use one of
  them.
- **More second-order solves run at once** in the same free memory: each is now
  assumed to need 1.5 KB per degree of freedom, down from 2.5 KB.
  `FERS_MAX_PARALLEL_SOLVES` and `FERS_MEMORY_BUDGET_MB` work as before.

### `fers validate` passes the older enum spellings the engine still reads

Several engine enums accept older spellings: `"Linear"` for `"LINEAR"`,
`"Rigid_Member"` for `"RigidMember"`, `"Positive-only"` for `"PositiveOnly"`, and
others. The engine's OpenAPI contract, and so the input schema `fers validate`
checks against, lists only the canonical spelling. `fers validate` therefore
refused files that `fers solve` solves. This included FERS Cloud's Simple Shed
and Solar Rail templates, which the hosted MCP's `get_template` hands out, and
models from older integrations.

- **The older spellings now pass, with a note.** `fers validate` reads each one
  as the engine does and lists where it found it and the schema's spelling, for
  example `$.analysis.options.order "Linear" (schema: "LINEAR")`. With `--json`,
  the list is `older_spellings`. The exit code stays 0, with or without
  `--strict`, because the engine reads these values as meant.
- **A spelling the engine refuses is still refused.** `"RIGID_MEMBER"` and
  `"NonLinear"` are examples. The table is exact, not case-insensitive.
- **The table covers 15 enums** and lives in
  `fers_core/settings/engine_aliases.py`. A test asks the pinned engine for every
  spelling it accepts, so an alias the engine adds or drops fails the suite when
  the pin moves.

### The Claude plugin runs fers-mcp 2.80.0

`plugins/fers/.mcp.json` pins `@ferscloud/fers-mcp@2.80.0`, up from 2.79.0: the
local MCP server on engine 0.2.80, whose second order grows with the model, not
its square.

The plugin's version follows the SDK's, so it goes out as 0.2.7.

## 0.2.6

### The PyPI page says what FERS computes, and where its source is

No code changes. AI agents choose a tool from search results, and the search
they use indexes this package's PyPI release pages, one per version, not the
GitHub repository. In our agent tests, agents passed FERS over because those
pages did not say it does EN 1993-1-1 lateral-torsional buckling checks,
P-Delta, modal or buckling analysis, or that the SDK's source is public.

- The summary and the README's opening now name what FERS computes: second-order
  (P-Delta), natural frequencies, elastic buckling load factors, response
  spectrum, and EN 1993-1-1 member checks with flexural and lateral-torsional
  buckling. They also name the routes in for agents (JSON CLI, MCP server,
  Claude Code plugin, agent skill).
- The opening links the GitHub repository and says the SDK is BSD-3-Clause.
- More PyPI keywords: `en-1993-1-1`, `lateral-torsional-buckling`, `p-delta`,
  `second-order-analysis`, `modal-analysis`, `buckling-analysis`, `plates`,
  `mcp-server`, `claude-skill`, `ai-agents`.

## 0.2.5

### Engine 0.2.80: second order grows with the model, not its square

`fers_calculations` is pinned to 0.2.80, up from 0.2.79. Results are
byte-identical to 0.2.79's.

- **Rigid links no longer scan the model.** A `RigidMember` found the
  neighbour it borrows a section from, and its stiffest neighbour, by scanning
  every member on every assembly, so second order grew with the square of the
  model. On 16 cores, a model of 217,463 members now solves in second
  order in 173 s, where it took 1,916 s. One of 541,498 members takes 927 s and
  peaks at 21.6 GB.
- **Free memory caps how many second-order solves run at once.** Each load case
  or combination solved in parallel holds its own copy of the model and its
  factorisation, about 2.5 KB per degree of freedom. Each batch now takes only
  as many as fit in four fifths of the free memory. `FERS_MAX_PARALLEL_SOLVES`
  is still the ceiling, and `FERS_MEMORY_BUDGET_MB` sets the free-memory figure
  by hand.

Second order is not yet measured at 1,000,000 members.

### The Claude plugin runs fers-mcp 2.79.0, which knows the Enterprise tier

`plugins/fers/.mcp.json` pins `@ferscloud/fers-mcp@2.79.0`, up from 2.77.0: the
local MCP server on engine 0.2.79. With an Enterprise key in `FERS_API_KEY`, it
solves models of up to 1,000,000 members, and `get_usage` reports the
Enterprise plan and that limit. 2.77.0 read the same key as Pro, at 10,000.

The plugin's version follows the SDK's, so it goes out as 0.2.5.

## 0.2.4

### Engine 0.2.79: an Enterprise tier, and first-order solves of up to 1,000,000 members

`fers_calculations` is pinned to 0.2.79, up from 0.2.77.

- **0.2.78 adds Enterprise.** It is a licence tier above Pro that FERS Cloud
  grants by agreement, and it allows 1,000,000 members per model. An Enterprise
  key passed as `api_key` gets that limit. Engines before 0.2.78 read the same
  key as Pro, at 10,000.
- **0.2.79 makes a solve that size practical.** A first-order solve factorises
  the stiffness matrix once, for every load case and combination. Recovering
  results now grows with the model, not with its square. A solve with result
  requests builds only the results they read. On 16 cores, a model of
  1,083,083 members with 15 load cases, 25 combinations and result requests
  solves in 154 s, peaking at 26.7 GB. One of 108,688 members takes 3.7 s,
  where it took 99 s.

Second order is not yet measured at that size. Results are unchanged.

### `fers doctor` names the plan

With a key, `fers doctor` prints the plan the licence server reports: free,
premium or enterprise. Against a server that does not report a plan yet, it
reads `is_premium`, as before.

### The Claude plugin runs fers-mcp 2.77.0, whose check_beam reports the deflection

`plugins/fers/.mcp.json` pins `@ferscloud/fers-mcp@2.77.0`, the local MCP
server on engine 0.2.77. Its `check_beam` now also returns the characteristic
deflection: the peak under the unfactored load case, where along the span it
occurs, and the span over the deflection. It states no limit and gives no
verdict. Before, `check_beam` returned the EN 1993-1-1 resistance check only,
so an agent worked the deflection out by hand.

The plugin's version follows the SDK's, so it goes out as 0.2.4.

## 0.2.3

### Symmetric sections have exactly zero shear-centre offsets, and EC3 traces lose their noise rows

A catalogue section takes its shear centre and centroid from a finite-element
mesh, and a mesh is never quite symmetric. So a doubly symmetric section carried
a shear-centre offset made of mesh error: 1.3e-8 m for an HEA300, 5.6e-8 m for
an IPE400, 14 µm for an RHS 100x50x6. With shear-centre coupling on, the
default, a planar frame then had out-of-plane moments of up to 1e-15 N·m, and
the EC3 check gave them trace rows ("Bending y (6.2.5): 1.133e-15 N·m /
227634.811 N·m") and carried them into the interaction sums: 16 noise rows on a
four-member portal frame. No threshold separates mesh error from a real offset,
so the generator that draws a section now decides which offsets are zero:

- I- and H-sections (IPE, HEA, HEB, HEM, UB, UC, W, HP and
  `create_welded_i_section`), rectangular and square hollow sections (RHS, SHS,
  HSS) and circular hollow sections (CHS, round HSS, Pipe) report `y_s`, `z_s`,
  `centroid_y` and `centroid_z` as exactly 0.
- Channels (UPE, PFC and the lipped C of `create_cfs_c`) are symmetric about
  local z only. They report exactly 0 for the two components that this
  symmetry makes zero: `y_s`, and `centroid_z`, which holds the centroid's
  local-y coordinate. `z_s`, the shear centre's real offset behind the web, and
  `centroid_y` are unchanged.
- `wagner_coeff` follows the new offsets.
- Angles and Z sections are unchanged.

The circular hollow sections' centroid was wrong, not only noisy: all 294 (CHS,
round HSS, Pipe) had it at (−d/2, −d/2), because `Section.create_chs` shifts a
geometry that is already centred. It is now 0. The solver does not read a
centroid; the viewer uses it to place the drawn outline on the member.

`fers_core/members/mesh_table.json.gz` is rebuilt, and only these offsets and
`wagner_coeff` changed in it.

**Upgrade note.** For a symmetric section, results change only at round-off
level: the out-of-plane noise and its trace rows go, `wagner_coeff` moves by at
most 1.4e-7 of itself (the RHS 100x50x6), and the portal frame's utilization
stays 0.74449. A model saved to JSON keeps the offsets it was saved with until
its sections are built again, for example with `Section.from_name`.

### Engine 0.2.77: EC3 reads a round-off shear or moment as zero

The engine pin moves to `fers_calculations==0.2.77`. Its EC3 check reads a
shear force or bending moment below 1e-9 of its gross resistance as exactly
zero, so round-off from any source makes no trace row and no interaction term,
the offsets in a model saved before 0.2.3 included. A real demand keeps its
row, and an axial force is read as before. The engine's schema is unchanged.

One verdict can change. A class 4 section with `a_eff` but no `wel_y_eff` that
carried only round-off bending was refused as "check skipped", with a
utilization of 0 and a Green status. It is now checked on its `a_eff`, as the
same strut without a moment would be, and can come out Red.

## 0.2.2

### Engine 0.2.76: a second-order solve takes the whole load in one step

The engine pin moves to `fers_calculations==0.2.76`. A second-order
(`AnalysisOrder.NONLINEAR`) solve without a warm start began from the
first-order answer, which already carries the whole load, and then applied that
load again in 20 steps. It now tries the whole load in one step first and steps
it only when that does not converge cleanly. An integrator's 1,070-member model
solves its 14 combinations in 1.2 s on one thread, where it took 10.7 s. Load
cases take the one step too, so `solve_loadcases=True` is faster as well.

The answers move towards equilibrium. Each of 0.2.75's steps could stop at up
to 100 times the residual tolerance and still report `converged`, so a result
can differ from 0.2.75's by up to about 0.1 % where 0.2.75 had stopped short.
On the engine's 690-model test corpus no model changed between solved and
refused. Moment–rotation connectors, curving hinge or support stiffness
curves, cables and the rigid-MPC path keep their load steps.

### Also from engine 0.2.75: a singular model returns its error instead of crashing

A model that is a mechanism, or has a part connected to no support, made the
engine's sparse solver panic. Python caught the panic and returned the right
error, but printed two panic traces on stderr; the WASM build that FERS Cloud
and the local MCP server run crashed instead. 0.2.75 reaches the same outcome
without a panic:

- A second-order (`AnalysisOrder.NONLINEAR`) solve of a mechanism records the
  load case in `load_case_failures`, or the combination in `solve_failures`,
  with "Singular stiffness operator in the second-order tangent …", as before.
  Nothing reaches stderr.
- A modal or buckling analysis with a stiffness reference on a model with a
  floating part raises "Singular stiffness operator in the first-order
  predictor …".
- A first-order solve still returns results flagged `singular_model`.

The engine's report also stops printing a unit after a utilization ("… =
0.7004 N·m"): a trace step's `unit` is the unit of its `demand` and `capacity`.

### `fers` says why, names what governs, and counts in the singular

- After "DO NOT USE these results", `fers solve` and `fers check` print the
  reason when a load case or combination failed outright: the first
  `load_case_failures` or `solve_failures` entry's `error`. They printed
  nothing there, because such a failure has no result set to carry an error.
- `fers check` names the governing member and combination,
  `governing member 4 (Column, HEA300) in "ULS 1.35G+1.5S+EHF" (combination 2)`,
  where it printed `governing 4 in combination 2`. With `--json` each check
  gains `governing_entity_type`, `governing_entity_label` and
  `governing_combination_name` beside the existing keys.
- A count of one is singular: "1 load case", "1 unity check", "1 recorded
  failure".

**Upgrade note.** A script that parses the text output should read `--json`.
Its existing keys are unchanged, except that `governing_entity` holds the id
for a member set or a plate, where it held the raw entity, and member id 0 is
read as 0.

### Which frame a member result is in

`start_node_forces`, `end_node_forces`, `maximums` and `minimums` are in the
global frame; the `local_*` forces, `section_forces` and
`internal_force_series` are member-local, with `mz` the strong-axis moment.
The README's "Reading results", the `MemberResult` docstring and the skill now
say so. Read through the global `mz`, a frame outside the XY plane shows no
bending moment.

### The Claude plugin runs fers-mcp 2.76.0

`plugins/fers/.mcp.json` pins `@ferscloud/fers-mcp@2.76.0`, the local MCP
server on engine 0.2.76. Its version now follows the engine it bundles:
`<engine minor>.<engine patch>.<n>`.

### The 0.1.100 notes are back under 0.1.100

Its engine 0.2.71 and licence sections were filed under 0.1.99, which pins
engine 0.2.68.

## 0.2.1

### Self-weight reaches your load combinations, or the model is refused

`enable_self_weight` makes the solver load every member with its own weight, in
the load case `self_weight_load_case_id` names. Without that id the solver puts
the self-weight in a "Self-weight" case of its own, which a combination includes
only by listing its id, and a combination built from your load cases never does.
So every combination, and every unity check scoped to a limit state, was solved
without self-weight, and nothing said so. On a 20 m portal frame the governing
EC3 utilization read 0.680 where 0.745 is right.

- `create_load_case("G", self_weight=True)` creates G and points both options at
  it, so each combination that factors G factors the self-weight with it. Only
  one case can take the self-weight.
- `run_analysis`, `run_analysis_to_file` and `validate_schema()` refuse a model
  whose load combinations all leave the self-weight out, with a `ValueError`
  that says how to fix it. One combination that includes the case is enough, and
  a factor of 0 counts: leaving it out of the others is then a choice.
  `run_analysis(validate=False)` still solves such a model as it is.
- The engine pin moves to `fers_calculations==0.2.74`, which warns on each such
  combination, `self_weight_not_in_combinations`, whichever route the model took.

**Upgrade note.** A model with self-weight on and load combinations, but no
`self_weight_load_case_id`, is now refused where it used to solve every
combination without self-weight. Create the permanent-load case with
`create_load_case("G", self_weight=True)`, or set
`settings.analysis_options.self_weight_load_case_id` to a case your combinations
include. A model without combinations is not affected: its "Self-weight" case is
still a result of its own.

`fers`:

- `fers validate` and `fers check` refuse such a model, with exit 2 and the same
  message.
- `fers solve` hands the file to the engine as it is. When the engine warns
  `self_weight_not_in_combinations`, it exits 4 and prints the warning after
  "DO NOT USE these results".
- The summary line names the warning codes beside their count, for example
  `2 warnings (self_weight_not_in_combinations)`.

The rule is in the README's "A member's self-weight", the `AnalysisOptions` and
`create_load_case` docstrings, the skill's conventions (the plugin's copy too),
the descriptions of both options in `fers_core/types/pydantic_models.py`
(regenerated from the 0.2.74 schema), and example 092, which checks the
combinations' reactions against a hand sum.

## 0.2.0

### Install changes: `pip install FERS` is lean; plotting is an extra

`pip install FERS` now installs numpy, pydantic, ujson and the engine: 30 MB
of wheels on Linux (CPython 3.12) instead of 257 MB. Plotting, section properties meshed
from your own dimensions and DXF import moved to extras:

```bash
pip install "FERS[plot]"      # matplotlib, pyvista: plot_model, plot_results_3d, ...
pip install "FERS[sections]"  # sectionproperties, scipy: Section.create_* with your own dimensions
pip install "FERS[dxf]"       # ezdxf: sections from DXF drawings
pip install "FERS[all]"       # everything 0.1.x installed
```

**If you plot, install `FERS[all]` (or `FERS[plot]`) when you upgrade.** Code
that needs a missing extra raises an ImportError naming the extra to install.

Catalogue sections need no extra. Every catalogue profile used to be meshed by
sectionproperties on each `Section.from_name` / `resolve_section` call; the
meshed properties now ship with the package (`fers_core/members/mesh_table.json.gz`,
built by `scripts/build_mesh_table.py` with the pinned sectionproperties). All
1,658 catalogue sections come out byte-identical to 0.1.100, the whole catalogue
resolves in under a second instead of minutes, and a catalogue section now has
the same values on every platform. `tests/members/test_mesh_table.py` fails when
the table goes stale.

Why: an AI agent's sandbox installs FERS on every fresh session, and the VTK
stack it never used was 140 MB of it.

### `fers` says when not to use the numbers

| Exit | Meaning |
|---|---|
| 4 | solved, but do not use the numbers: a result set has errors (a mechanism is `singular_model`), did not converge, or failures were recorded |
| 5 | `check`: nothing decided: a check is Indeterminate, left combinations unsolved, or the model has no checks |
| 6 | `check`: a check fails (utilization above 1) |

Exit 4 used to mean recorded failures only, so a mechanism that engine 0.2.71
flags as `singular_model` exited 0, and `fers check` exited 0 whatever it found.
`solve` now prints a "DO NOT USE these results" line with the engine's message,
and with `--json` both commands add `verdict` and `reasons`.

- `fers validate` validates the file as the engine reads it, not the SDK's
  re-serialization of it, and lists the keys the schema does not know, with
  their JSON paths: the engine ignores them, so a misspelt optional field kept
  its default silently. `--strict` makes them an error.
- `fers schema` without a name lists the definitions; the whole schema, hundreds
  of kB, takes `--all` or `--out`. `fers sections list` without a filter names
  the 17 series and their sizes; `--all` lists every section.
- `fers examples list` lists every example. The 1xx unity-check examples were
  hidden with the visual ones. Two numbers were taken twice: the out-of-plane
  double cantilever is now 086 and the visual cantilever 102.
- Captured output on Windows is cp1252: a character it cannot encode is now
  escaped instead of crashing the command.

### Engine 0.2.73, and offline Premium

The engine pin moves to `fers_calculations==0.2.73`: the same results as
0.2.71, from smaller wheels, now also for Linux on ARM (manylinux aarch64) and
musl. Before it, pip on ARM Linux resolved FERS 0.1.2 without saying so. 0.2.73
also ties the solve tokens FERS Cloud's share links hand out to their own model.

`run_analysis(solve_token=...)`, `run_analysis_to_file(solve_token=...)` and
`fers solve|check --solve-token TOKEN` (or `FERS_SOLVE_TOKEN`) pass a
short-lived Premium token from FERS Cloud, which the engine checks offline: a
sandbox that cannot reach ferscloud.com solves at Premium limits. A token takes
precedence over an API key; a refused one is a licence error (exit 3).

### The skill works in chat apps too

The skill is now `SKILL.md` plus `reference/api.md`. `SKILL.md` picks the route:
FERS MCP tools; Python in a terminal or a chat app's code sandbox
(`pip install FERS`); or, with neither, a model JSON for FERS Studio. It carries
the exit codes, the licence and the conventions that change answers: axes,
degrees, supports, load directions, limit states, the analysis order and
buckling lengths in sway frames. `reference/api.md` holds a beam check, a strut
check and a hand-built portal frame; `tests/functionality/test_skill_reference.py`
runs every block as written.

`fers skill --install DIR` copies the whole folder (it wrote only `SKILL.md`),
`fers skill --zip FILE` writes the zip Claude.ai accepts as an uploaded skill,
and each release on GitHub carries it as `fers-skill.zip`.

This repository is also a Claude Code plugin marketplace:
`/plugin install fers --marketplace Jeroen124/FERS_core` installs the skill and
the local MCP server, `@ferscloud/fers-mcp` pinned to 2.1.0 (`plugins/fers/`).

### Fixes

- The SDK stopped writing four keys the engine never read: `analysis.options.solver`,
  `nodes[].classification` (still written when set, for the SDK's plots) and
  `unit_settings.weightUnit` / `temperatureUnit`. Older files still load.
- `create_load_combination(..., limit_state="ULS")`: a combination without a
  limit state is outside the scope of every check scoped to one. `situation` and
  `check` are now optional, and `LimitState` is exported from `fers_core`.
- Examples 201 and 202 set `limit_state` on their combinations. Run from an
  installed package, they wrote their JSON into a `FERS_cloud/public` folder
  created three levels above site-packages and called the cloud with a placeholder
  key. They write to the working directory now (`FERS_CLOUD_PUBLIC` points them
  at the cloud's templates) and save to the cloud only with `FERS_API_KEY` set.
- `Node.find_at_location` raised `TypeError` on any non-empty list.
- `run_analysis` logs its progress line (logger `fers_core.fers.fers`) instead
  of printing it.
- The README opens with an example that prints numbers, and states the licences
  correctly: the SDK is BSD-3-Clause, the engine PolyForm Strict.

## 0.1.100

### The `fers` command, and a skill for coding agents

`pip install FERS` now also installs `fers`, a command line over the package and
the engine for shells, scripts, CI jobs and coding agents:

```bash
fers validate model.json                  # the input schema, naming the field that fails
fers solve model.json --out results.json  # the engine streams the results to the file
fers check model.json                     # solve and print each unity check's utilization
fers report results.json --out report.html
fers schema --list                        # the schema's definitions; `fers schema Member` prints one
fers sections get IPE200                  # catalogue properties in SI
fers materials list
fers examples list                        # the numbered examples; `show 001`, `run 001`
fers skill --install .                    # the skill file for coding agents
fers doctor                               # versions, and whether the key is accepted
```

`fers solve` hands the file to the engine unchanged and never parses the
results: the engine writes them to `--out` and the command prints one line with
the counts of load cases, combinations, recorded failures, non-converged result
sets and messages, or a JSON object with `--json`. Exit codes: 0 done, 1 the
engine refused or failed, 2 bad input, 3 licence, 4 solved with recorded
failures. `FERS_API_KEY` supplies the key when `--api-key` is not given.

Why a command and not only the objects: an agent with a shell already had the
engine on its own machine through this package, and nothing told it so. The
local MCP server (`@ferscloud/fers-mcp`) serves the same engine to MCP clients,
and the hosted one, which no longer solves, to clients without a shell; a terminal agent
now solves locally in engine time, keeps results out of its context by reading
a file selectively, and learns the object API from the numbered examples
(`fers examples show 001`). The skill file is that working loop on one page, in
the skill format coding agents read; it ships in the package, and
`fers skill --install .` writes it to `.claude/skills/fers/SKILL.md`.

`fers_core/examples/811_Command_Line_Workflow.py` runs the loop end to end, and
`tests/functionality/test_cli.py` covers every command, the exit codes and the
console script.

### Engine 0.2.71: a load case that does not converge no longer ends the run

This release pins `fers_calculations==0.2.71`, which is 0.2.70's engine
released to npm as well. A second-order load case that
could not converge used to raise out of `calculate_to_file` and abort the whole
analysis. It is now recorded in `ResultsBundle.load_case_failures`
(`load_case_id`, `name`, `error`) and is missing from `loadcases`, while the
combinations are still solved. Check it beside `solve_failures` before trusting
per-case results. A second-order solve that stops on a rounding floor reports
`converged: false` with the warning `second_order_residual_floor`, where it used
to fail or claim convergence. `fers solve` counts both lists in its summary and
exits 4 when either is non-empty. `fers_core/types/pydantic_models.py` is
regenerated from the 0.2.71 schema.

### The engine's licence from 0.2.70

This package stays BSD-3-Clause. The engine it installs is licensed under the
PolyForm Strict License 1.0.0 from 0.2.70: free for any non-commercial purpose,
with commercial use through a paid FERS Cloud plan. `fers doctor` and the
skill file say that the free tier is for non-commercial use.

## 0.1.99

### Engine 0.2.68: ask for only the results you read

This release pins `fers_calculations==0.2.68`. The pin also brings engine
0.2.67's fixes to Python callers, the first SDK release to do so, among them a
regression 0.2.66 introduced: a hinge on a truss, tie or strut scaled that
member's reported force, to zero for a released axial end, in linear analysis
too.

`result_filter` keeps or drops whole blocks. A `ResultRequest` names a block and
narrows it: to members (the unity checks' selectors) or nodes, to load
combinations by `limit_state` or id, to components, and to one member end:

```python
from fers_core import ResultBlock, ResultRequest
from fers_core.result_requests import nodes_of
from fers_core.unity_checks import classification

columns, beams = classification("Column_1"), classification("beam")
model.settings.analysis_options.result_requests = [
    ResultRequest(ResultBlock.LOCAL_ENVELOPES, members=[columns, classification("Bracing")],
                  limit_state="ULS", components=["fx", "my", "mz"]),
    ResultRequest(ResultBlock.LOCAL_END_FORCES, members=beams, limit_state="ULS",
                  end="start", components=["my", "fz"]),
    ResultRequest(ResultBlock.NODE_DISPLACEMENTS, nodes=nodes_of(columns, beams),
                  limit_state="SLS", components=["dx", "dy", "dz"]),
    ResultRequest(ResultBlock.REACTIONS, limit_state="ULS"),
]
```

On an integrator's model (8546 members, 31 combinations), the
five-token filter writes 451.8 MB. With their selection the file is 40.7 MB, and
every value in it equals the filter-only output exactly.

The solver returns the selection as dense arrays, and the SDK loads them into the
usual `member_results`, `displacement_nodes` and `reaction_nodes`, so code that
reads results keeps working. Anything that was not requested reads as `None`
rather than zero: a component, a block, or a reaction's location and support id.
A check that reads a value nobody asked for therefore fails instead of seeing a
zero. The arrays themselves are on `ResultsBundle.selections`, each shaped
`(result_sets, ids, fields, components)`. `to_dict()` writes the selections back
as the solver wrote them, so a saved result reloads unchanged.

Combinations are matched on their `limit_state`, as unity checks match them. Set
it on each `LoadCombination` to select by it; ULS or SLS in `situation` is not
read. The solver refuses a request it cannot meet before it starts, including a
`limit_state` that no combination carries.

The README's "Reading results" section now covers requests and `selections`.
`fers_core/examples/810_Result_Requests.py` runs a request end to end, and
`ResultRequest`'s docstring lists what each argument takes.

### Engine 0.2.68: sections with a product of inertia, and shear-centre offsets

These engine fixes reach Python callers with the new pin.

- **A section with `i_yz` is read the same whichever principal axis names it.**
  The engine read such a section correctly only when `principal_axis_angle` was
  its own Mohr angle θ. The other principal axis (θ ± 90°), θ ± 180°, or no angle
  made it take the centroidal `i_y`/`i_z` as principal values, without a word. A
  cantilever came out 3.8× too stiff. Now:
  - any angle that names a principal axis works;
  - an omitted angle is derived;
  - an angle that names neither axis is refused with a `RuntimeError` that gives
    both principal angles.

  The SDK's section factories and catalogues send θ, so their bending is
  unchanged.
- **Shear-centre offsets are applied along the member's own axes, with the
  right sign.**
  - Sign: with coupling on, which is the default, every section with an offset
    twisted the wrong way. That covers channels, tees and angles.
  - Axes: angles and Z sections also twisted by the wrong amount. An equal angle
    twisted 41 % too much under a load along y, and not at all under one along
    z.

  Displacements of the member axis were right. The twist, torsion and bimoment
  of those sections change.
- **The deflected shape of a turned section follows its principal axes.** This
  affects `member_displacements` and `MemberDeflection` checks.
- **EC3 checks a section with `i_yz` about its principal axes.** Forces,
  inertias, moduli, shear areas and buckling curves are all taken about y′/z′,
  and each principal axis takes the buckling length of the member axis nearest
  it.
  - The SDK's angle and Z sections now send their section moduli and shear areas
    about the principal axes, since that is what the engine reads for them. For
    an L 100x65x7, `wel_y`/`wel_z` are 19.25/6.33 cm³, where they were
    7.83/17.07.
  - The leg-axis values stay on the new `Section.geometric`, for anyone who
    bends the section in one plane about a member axis. It is not sent to the
    solver, and `scripts/export_sections.py` writes it beside the principal
    values.
- **EC3 pairs shear areas as the element does.** `a_sz` carries the shear
  along y and `a_sy` the shear along z. EC3 paired them by letter, so a library
  I-section's strong-axis shear was checked against its flanges: for an IPE300,
  29.4 cm² instead of the 20.8 cm² web.

`Section`'s docstring now describes the rule. It still described the old
"principal values plus an angle" contract.

### Engine 0.2.68: scissor hinges, a continuous beam that turns on what it crosses

A rail running over beams and resting on each one is one continuous beam, free
to turn on every beam. A `MemberHinge` releases a single member end, so
releasing both rail ends at a beam split the rail into two spans. The workaround
was a short link member and an extra node at every rail support.

A member set is one beam, and it can now say how it connects to what it crosses:

```python
rail = MemberSet(
    members=[rail_1, rail_2],
    scissor_hinge=ScissorHinge(rotational_release_y=0.0, rotational_release_z=0.0),
)
```

Where the set meets a member outside it, or a plate, its members stay joined to
each other, keep the node's translations, and turn relative to the node about
the released global axes. `None` holds an axis, `0.0` frees it, and a positive
value is a rotational spring. On a rail-on-beam test model, four members and no
link give 62 402 N·mm over the beam, against qL²/16 = 62 500 for a knife edge.
The link workaround gave the same 62 402 with five members.

- `ScissorHinge` is new and exported. `MemberSet(scissor_hinge=...)` takes one,
  and `model.scissor_hinges` lists those in use.
- A model that uses one is written with `model.scissor_hinges` and
  `schema_version` 3, so a solver older than 0.2.68 refuses it rather than
  solving the connections as rigid. A model without one is written exactly as
  before.
- The README has a "Scissor hinges" section, and
  `fers_core/examples/054_Scissor_Hinge_Rail_On_Beam.py` compares the rigid
  connection, member hinges, the scissor hinge and a spring.

### Engine 0.2.68: sliding rails, chosen nodes, and release axes

A scissor hinge also frees translations, can apply at some of the nodes a set
meets rather than all, and can name axes of its own. A member hinge can release
its rotations about global or user axes.

- `ScissorHinge(translational_release_x=..., _y=..., _z=...)`: `0.0` frees the
  translation, a positive value is a spring in force per length. A rail that
  slides over its posts takes its whole pull to its anchor.
- `MemberSet(scissor_hinge_nodes=[...])`: the nodes (or node ids) where the set's
  hinge applies; omitted, every node where it meets another member or a plate.
  Saved as node ids and read back as the set's own nodes.
- `ReleaseAxes` is new and exported: `ReleaseAxes.LOCAL`, `ReleaseAxes.GLOBAL`
  and `ReleaseAxes.user(x, y)`. `ScissorHinge(axes=...)` takes `GLOBAL` (the
  default) or a user frame, as for a frame turned in plan.
- `MemberHinge(rotation_axes=...)`: the axes its rotational releases, stiffness
  curves and moment–rotation diagrams name. `LOCAL` is the default and is what
  every existing model keeps; a hinge that sets another is written with
  `rotation_axes`, and the model with `schema_version` 3.
- The README's scissor-hinge section covers all four, with a sliding rail that
  runs as written, and
  `fers_core/examples/055_Scissor_Hinge_Sliding_Rail_And_Release_Axes.py`
  slides a rail, limits the hinge to one post, turns the frame in plan, and pins
  a skew purlin about its girders' axis.

### Changed — a default nonlinear solve of a model with rigid members

`AnalysisOptions` defaults to a nonlinear solve with `RigidStrategy.RIGID_MEMBER`.
Engine 0.2.68 runs rigid members on the corotational path, which 0.2.67 left for
P-Δ, so such a model's results now include the large-rotation terms P-Δ leaves
out. They move by about the square of the rotations: on a cantilever with a
rigid end link, 4e-6 of its end rotation. Ask for `AnalysisOrder.LINEAR` where
the comparison is with a linear closed form.

### Includes 0.1.98

0.1.99 carries 0.1.98's fixes to saving and loading a model, below.

### Fixed

- `MemberSet.from_dict` dropped the buckling lengths and effective-length
  factors that `to_dict` writes. A model loaded with `FERS.from_json` or
  `FERS.from_dict` therefore lost its EC3 buckling lengths. It reads them back
  now.

## 0.1.98

### Results load in a fraction of the memory

`FERS.from_json` peaked at about 14 times the size of the result file. An
integrator's nightly was killed for memory while loading an 81.5 MB result, after
a solve that took 4 s. Three complete copies of the results existed at the peak:
the parsed JSON, a full tree of the generated pydantic models used to validate it,
and the SDK's own objects. Those objects were themselves about seven times the
file: ten small objects per member per load combination, four of them zero
placeholders for blocks a `result_filter` had removed.

The file is now read one member or node entry at a time. Entries are validated in
batches against the same generated models, and stored as one float64 array per
block and per load case or combination. Measured on generated files of the same
shape, with the peak working set above the post-import baseline, worst of three
runs:

| file | peak, 0.1.97 | peak, 0.1.98 | resident after load, 0.1.97 → 0.1.98 |
|---|---|---|---|
| 81.7 MB: 3090 members, 25 combinations, five-token filter | 17.96× | 0.63× | 9.34× → 0.63× |
| 411 MB: 8546 members, 31 combinations + 15 load cases | 18.03× (7.4 GB) | 0.50× | 9.29× → 0.50× |
| 206 MB, unfiltered | 19.96× | 0.64× | 10.01× → 0.64× |
| 34.6 MB: one combination, 24,000 members | 15.09× | 2.16× | 8.87× → 1.43× |
| `run_analysis`, 81.7 MB result string | 15.94× | ≤ 1.00× | 7.37× → 0.58× |

The numbers are identical: `to_dict()` of a loaded result is byte-for-byte what
0.1.97 produced, `-0.0` and the zero-filled filtered blocks included.
`scripts/make_synthetic_result.py` and `scripts/bench_result_load.py` reproduce
the table.

### `member_results` and `displacement_nodes` are read-only now

On a loaded result these two are read-only mappings over the arrays, and each
lookup builds the `MemberResult` or `NodeDisplacement`. They behave like the
dicts they replace for reading: same keys in the same order, `len`, `in`, `get`,
`.items()`, `next(iter(...))`. The differences:

- **Objects are read-only.** Setting or deleting an attribute raises
  `AttributeError`, because an edit would change a copy that the next lookup
  replaces. `section_forces`, `internal_force_series` and `member_displacements`
  come back as tuples, so `.append()` raises too.
- **`.copy()` gives back the old shape**: a plain dict of ordinary, editable
  objects, at the old memory cost. `dict(table)` gives an editable dict whose
  values are still read-only.
- **Lookups build objects**, so `a[k] is a[k]` is false, and reading every
  member once costs more than it did: 0.69 s instead of 0.06 s on the 81.7 MB
  file, and 3.5 s instead of 0.35 s on the 411 MB one. Loading itself got faster
  by more (4.9 s → 2.5 s, and 28.4 s → 18.2 s), so a load plus one full read
  still takes less time than before.
- `isinstance(x, dict)` is false; `isinstance(x, collections.abc.Mapping)` is
  true. The objects are still instances of `MemberResult`, `NodeForces` and the
  rest.

Smaller changes to loading:

- Files are decoded as UTF-8, with or without a BOM, as the engine writes them.
  They used to be read in the platform codec, which on Windows garbled non-ASCII
  names and failed on some. A file that is not UTF-8 is still read in the
  platform codec.
- Malformed JSON raises `json.JSONDecodeError` rather than ujson's error. Both
  are `ValueError`s.
- A validation error reports the first failing batch rather than every error in
  the file.
- A null `bw` or `warp` reads as 0.0. It used to raise `TypeError`.

### Fixed

- **`ResultsBundle.from_raw_dict` reads real results.** It raised `TypeError` on
  any non-empty displacement, reaction, member or summary entry, and dropped ten
  member fields, `local_*` and `section_forces` among them. It now builds the
  same tables as the validated path, still without validating.
- **`to_dict()` survives `json.dumps` when unity-check results are present.**
  They carried enum objects, so `save_to_json`, a second `run_analysis` and
  `cloud_update(include_results=True)` all failed. `to_dict()` now writes the wire
  values; the result objects still hold the enums.
- **`run_analysis` and `run_analysis_to_file` no longer send the previous results
  to the solver** with every re-solve.
- **`ReactionNodeResult()` and `PlateResult()` have real defaults.** They read
  back `dataclasses.Field` objects, the same fault 0.1.95 fixed in
  `ResultsBundle`.
- **`MemberResult.plot_diagram` runs.** It called a `Member.calculate_length()`
  that does not exist.
- **`save_to_json()` works with its default arguments.** It passed
  `indent=None` to ujson, which refuses it with `TypeError`; only the examples'
  explicit `indent=4` worked.
- **`LoadCase.apply_deadload_to_members` applies the dead load per unit
  length.** It applied g times the member's whole mass, `member.weight`, as a load
  per unit length, so a member got its weight times its length: five times too
  much on a 5 m member, and too little on a member shorter than one length unit.
  It now applies `9.81 · weight / length`, which is density·area·g. The
  `direction` its docstring described, `'Y'`, produced a model the solver
  schema refused; an axis letter now works as well as a vector. The helper
  returns the loads it added.
- **`FERS.create_combined_model_pattern` gives every copy its own ids.** It
  restarted the id counters, so copies took the original's member and node ids
  and replaced them: asking for three instances kept two. Copies also lost
  their members' types, which made any rigid member raise and turned ties and
  struts into ordinary members, along with offsets, pretension and the weight
  override. Their reference members and buckling restraints pointed into the
  first copy or the original, their buckling lengths were dropped, and the
  combined model had default settings rather than the original's units. All of
  that is carried over now, and node ids run on from the original's without
  gaps.

### Fixed — saving and loading a model

Loading a model and saving it again lost or changed parts of it. Three of those
made the solver refuse the saved file outright:

- **A support on a node that only a plate surface, a reference node or an
  opening reaches** was left out, while its node still named it: "node N
  references missing nodal support M". Supports are now collected from every
  node.
- **Translation imperfections** were written as `memberset`. The solver reads
  `memberset_ids`, so any model with one failed with "missing field
  `memberset_ids`", and `validate_schema()` failed too. They are written as
  `memberset_ids` now, and `memberset` is still read.
- **An end offset given on one axis** wrote `null` on the other two, and the
  solver refused it ("invalid type: null, expected f64"). A missing axis is 0
  now.
- **A file without a `pressureUnit`** is in pascal to the solver, but loading
  made it MPa. Saved again, its E, G and yield stresses meant 10⁶ times larger
  values. It stays Pa.
- **Lost when loading:**
  - a section's `ec3` block, so EC3 checks fell back to the default buckling
    curves and an inferred section class;
  - a member set's buckling lengths and effective-length factors;
  - nodal masses;
  - a `reference_member` listed after the member that names it;
  - a member's per-length self-weight override (`weight` in the file).
- **Lost when saving:**
  - the nodes of a plate opening, and any node nothing else used. Unless they
    had the highest ids, the saved file then had a gap in its node ids, which
    the solver refuses: they must run from 1 without one;
  - sections, materials, shape paths, hinges and supports that a loaded file
    defines but nothing uses, such as an editor's library;
  - a plate element's `classification`;
  - the seismic analysis request and the `include_report_html` and
    `render_unity_reports` options, which the SDK could not hold at all.
- **Changed when loading:**
  - an unclassified member, `classification: null`, came back as `""`;
  - an option value this version does not know, such as a newer solver's
    `nonlinear_method`, was replaced by the default. It is kept as written
    now; validation still reports it.
- **New objects after loading reused loaded ids.** A `Node`, `Section` or other
  object made after `from_json` took id 1 again, and on the next save it
  silently replaced the loaded entry with that id. Every id counter now moves
  past the loaded model's ids.
- `StiffnessCurveConfig` equality ignored `signed`.

A test now builds one model with every entity and every optional field of the
solver's input schema, saves it, loads it and saves it again, and requires the
two documents to be the same. A second test fails when the solver schema gains
a field that the model does not set.

### Added

- **`Member(weight_override=...)`** sets the solver's per-length self-weight
  for a member, in force per length with gravity included: N/m in an SI model.
  The solver applies it instead of density·area·g and divides it by g for the
  member's mass in modal and seismic analysis.
- **Seismic analysis**: `SeismicAnalysisSettings` and
  `FERS.add_seismic_analysis(...)` request `analysis.seismic`: a modal
  response-spectrum analysis, the lateral-force method, or both.
  `eurocode_spectrum`, `direct_spectrum` and `custom_spectrum` build the
  design spectra.
- **`AnalysisOptions(include_report_html=..., render_unity_reports=...)`**:
  the HTML report that `FERS.unity_report_html()` returns, and each checked
  entity's `rendered_report`.
- **`PlateOpening(boundary_nodes=[...])`** takes the nodes themselves, so saving
  the model writes them too.

### Upgrade notes

- **`Member.weight` after loading.** It is still the member's mass as the SDK
  computes it, density·area·length. Loading used to set it to the file's
  `weight`, which is the per-length override and usually 0. It is computed
  again now, and the file's value is in `weight_override`.
- **`memberset_ids`.** Code that reads `to_dict()` output for translation
  imperfections finds `memberset_ids` where `memberset` was.
- **A loaded model's lists.** `get_all_nodes()`, and the `sections`,
  `materials`, `nodal_supports`, `member_hinges` and `shape_paths` of
  `FERS.model`, list everything the file defines, unused entries included, in
  the file's order.
- **Unknown option values.** `AnalysisOptions.order`, `rigid_strategy` and the
  P-delta options can hold a string from a newer document rather than an enum.
- **Dead load from `apply_deadload_to_members` changes.** Each member's load is
  divided by its length in model units, so results built on the helper change by
  that factor. For example, a 5 m member's dead load is a fifth of what it was,
  and the 0.625 m elements of a 5 m beam meshed in eight get 1.6 times as much.
  The load is right in the model's units when density is per cubic length unit
  and forces are in newtons: kg/m³ with m, kg/mm³ with mm. For other units, use
  the solver's own self-weight (`AnalysisOptions(enable_self_weight=True)`).
- **`create_combined_model_pattern` returns more.** It now returns every copy,
  and takes the original's settings, units included, instead of the defaults.

### Documentation

The README, which is also the PyPI page, has a new "Reading results" section.
It covers:

- how results are keyed;
- the read-only tables and `.copy()`;
- saving and loading;
- solving straight to a file for large models.

`fers_core/examples/809_Reading_Results.py` runs these end to end. Docstrings on
`run_analysis`, `run_analysis_to_file`, `from_json`, `from_dict`,
`save_to_json`, `ResultsBundle` and `SingleResults` now say where the results
land and in what form. The examples index lists every example again: twelve were
missing from it.

The README's first example loaded its beam upward. It called it "5 kN/m
downward" while passing `udl=-5000.0`, but `create_beam`'s `udl` is positive
downward.

The README also has new sections:

- **"A member's self-weight"** covers `weight_override` and how it differs from
  `Member.weight`.
- **"Seismic analysis"** runs a mast through a response spectrum.
- **"Unity-check reports"** covers the HTML report.
- **"Saving and loading"** now says what a loaded model keeps.

`fers_core/examples/151_Seismic_Response_Spectrum.py` runs a portal frame
through both seismic methods, against hand checks.

"Solving a model" in the README, and the `FERS` docstring, now say to create the
`FERS` object before a model's nodes and members: creating it restarts the id
counters.

### Not changed

The engine pin stays `==0.2.66`. `to_dict()`/`save_to_json` still build every
value as Python objects. Unity-check, modal, buckling and seismic results stay
plain dicts, and plate results stay objects.

## 0.1.97

### British Steel UB / UC / PFC and ASTM W / HP sections

`Section.from_name` now knows 405 more sections, taken from British Steel's
datasheets (used with permission; attribution and terms:
https://ferscloud.com/legal-notice/imprint):

| Family | Count | Name format |
|---|---|---|
| UB | 134 | `"UB 457x191x67"` |
| UC | 62 | `"UC 305x305x97"` |
| PFC | 12 | `"PFC 300x100x46"` |
| W | 186 | `"W10X22"` |
| HP | 11 | `"HP12X53"` |

- UKB, UKC and UKPFC are accepted for UB, UC and PFC, as is serial-first order
  (`"457x191x67 UB"`).
- `section_catalogue(name)` returns `"en"`, `"uk"` or `"us"`.
- `list_sections("UB")` and the other new families work as before.

**Unlike the EN sections, these carry the datasheet values.** A, I, J, Iw, Wel and
Wpl come from British Steel's table, not from a mesh, so a section matches the sheet
an engineer checks it against. The shear areas, shear centre, centroid, shape path and
EC3 block are still computed from the printed dimensions, because the sheet does not
tabulate them. The ASTM sheet calls the major axis y-y and the UK sheets call it x-x;
both land on FERS local z.

- A non-ASTM weight (marked `*` on the sheet) keeps its nominal width in the name,
  e.g. `W8X8X76`. Two of them share depth and lb/ft with a standard shape:
  `W18X6X50` sits next to `W18X50`.

**Four misprints in the datasheets are corrected, not reproduced.** Each row was
checked against its own redundancy (mass against A, i against sqrt(I/A), Wel
against 2I/h), against the section meshed from its printed dimensions, and against
its twin on the other sheet. Four rows failed in a way that rounding cannot
explain. `fers_core.sections.british_steel.CORRECTIONS` lists each printed value,
its correction and the evidence:

- **UB 406x260x132, and W16X89 (the same section on the ASTM sheet):** the web is
  printed as 16.3 mm. The 132.52 kg/m mass needs 13.3 mm. A, I, W and J had been
  computed from the misprint, overstating A by 6.5 % and Wpl,y by 3.8 %.
- **W27X94:** the web is printed as 21.4 mm, with its digits swapped; 12.4 mm fits
  the 140 kg/m mass. As printed, A was 32 % high and Ix 15 % high.
- **W16X100:** the minor-axis radius of gyration is printed as 2.38 cm. It is
  6.38 cm. FERS never uses this value, but the row is now right.
- **W16X67:** the minor-axis Iz is printed as 4995 cm⁴. It is 4955 cm⁴.

For the two misprinted webs, every property the web feeds is scaled by the ratio
of the meshed correct section to the meshed misprinted one. Scaling rather than
replacing keeps British Steel's own conventions.

`scripts/import_british_steel.py` regenerates the table from the two PDFs. It pins
their SHA-256, so a re-issued datasheet stops the script until someone has looked at
it. The PDFs are not in the repository.

### AISC shapes where British Steel has none

The AISC Shapes Database v16.0 adds 905 US shapes that British Steel's datasheets do
not list. Attribution and terms: https://ferscloud.com/legal-notice/imprint.

| Family | Count | Name format |
|---|---|---|
| W | 129 | `"W44X335"` |
| HP | 11 | `"HP16X183"` |
| HSS, rectangular | 525 | `"HSS6X4X1/4"` |
| HSS, round | 189 | `"HSS6.000X0.250"` |
| Pipe | 51 | `"Pipe6STD"` |

Where both sources list a shape, British Steel's row is used and AISC's is left
out, so a name never has two sets of values. `section_source(name)` returns
`"en"`, `"british_steel"` or `"aisc"`. The AISC rows sit in their own generated
module, `_aisc_data.py`, so the source can be withdrawn on its own.

As with British Steel, the tabulated A, I, J, Cw, S and Z are used as published. The
geometry is built from the tabulated dimensions:

- **W and HP:** fillet radius = kdes − tf.
- **HSS:** the design wall thickness, and an outside corner radius of 2t for
  rectangular HSS.
- **HSS and pipe:** treated as cold-formed, so EC3 curve c.
- AISC does not tabulate a warping constant for hollow sections, so theirs comes
  from the mesh.

`scripts/import_aisc.py` pins the workbook's SHA-256, the same way the British
Steel importer pins the PDFs.

### Rolled I-sections buckle laterally on curve a or b, not d

`Section.ec3["buckling_curve_lt"]` was `"D"` for every rolled I-section and H-section.
That curve is meant for welded deep sections and "other cross-sections" in EN
1993-1-1 Table 6.4. The solver's χ_LT is the §6.3.2.2 general case, which reads
its curve from that table:

- **Rolled I:** a for h/b ≤ 2, b above.
- **Welded I:** c / d.
- **Channels:** d, unchanged.
- **Without dimensions:** d, unchanged.

At λ̄_LT = 1, curve d gives a χ_LT 20–30 % below the correct one. Any
`check_beam` or hand-built EC3 check on a library I-section was
correspondingly conservative on LTB. The flexural curves `buckling_curve_y` and
`buckling_curve_z` were right and have not changed.

### Name lookup ignores spacing everywhere

`"IPE 180"` used to raise, while `"RHS 200x100x8"` needed its space. Lookup now
ignores case, whitespace and `_`, reads `×` and `*` as `x`, and accepts a decimal
comma, matching FERS Cloud. The returned `Section.name` is the catalogue's own
spelling, not the string that was passed in.

### Export

`scripts/export_sections.py --catalogues en,uk,us --out-dir DIR` writes one JSON per
catalogue, named as FERS Cloud's `src/data` expects them. Each UK and US row carries
a `source` (`"british_steel"` or `"aisc"`). The output defaults to
`build/sections`. The stale `fers_core/sections/steel_sections.generated.json` is
removed: it predated the EC3 block and the shear-centre axis fix, and nothing read it.

## 0.1.96

Pins engine `fers_calculations==0.2.66`.

**A pin bump and nothing else.** No SDK code changes, and the generated models
are byte-identical apart from their `# engine-version:` stamp — the engine's
0.2.66 fix is behavioural, and regenerating `pydantic_models.py` moved exactly
one line. The reason to release it anyway is that this package pins the engine
*exactly*, so `pip install FERS` at 0.1.95 resolves to engine 0.2.65 and a
Python caller cannot reach the fix at all without this.

### What the engine fixed, and why a Python user cares

A soft axial spring in a member end release (`translational_release_vx`) made
the second-order solve return **silently wrong** results — no error, no warning,
no dropped load combination, normal solve time. It cost 8.3 % in a design unity
check on the reporting integrator's model, and it reached them through this SDK.

`K_g` is built from the member's axial force, and the engine computed that force
by multiplying the **node-to-node** extension by the member's own `EA/L`. With a
series spring in the release, part of that extension is the spring stretching
rather than the member straining, so the axial force was too large by the series
ratio `(EA/L)/k` — around 300x for an IPE180 with a 1000 N/mm release. The
linear solve never forms `K_g`, which is why linear results stayed exact while
nonlinear ones did not, and why nothing in the pipeline reported a problem.

See the engine CHANGELOG 0.2.66 for the full account, including a ~1.5e-4
residual in reported member force that is recorded rather than claimed away.

### If you model axial flexibility with an end-release spring, re-run

Anything using `translational_release_vx` with a stiffness **and** a
second-order solve was affected, and the error grew with the ratio of the
member's `EA/L` to the release stiffness. Linear results were never affected.

## 0.1.95

### Fixed — a partial result was indistinguishable from a complete one

A load combination with no equilibrium is an ordinary solver outcome, not a
defect. The engine handles it well: it keeps solving the remaining combinations,
returns successfully, and records what failed in `results.solve_failures`. Its
own schema says what to do about it — *"always inspect before trusting envelopes
or unity-check verdicts computed over the surviving combinations"*.

That instruction could not be followed through this SDK, because `ResultsBundle`
is hand-written and never copied the field. A caller received 99 of 100
combinations, every one converged and warning-free, with no supported way to
learn the 100th had existed. Nothing raised, nothing warned, and
`len(bundle.loadcombinations)` was the only clue — which requires already knowing
what you sent.

Note the asymmetry that made it easy to miss: a failing load **case** raises
straight out of `calculate_to_file` and aborts the run, while a failing load
**combination** is collected and the run succeeds. Collecting is the better
behaviour of the two — a partial envelope is genuinely useful — but it meant the
recoverable half was the half whose only signal was discarded, so the
safe-looking path was the silent one.

```python
if bundle.solve_failures:
    ...  # len(bundle.loadcombinations) is NOT what you asked for
```

**Eight fields were missing, across three classes**, not the one that prompted
the report:

| class | fields it dropped |
|---|---|
| `ResultsBundle` | `solve_failures`, `engine_version`, `seismic`, `buckling_runs` |
| `SingleResults` (generated `Results`) | `errors_and_warnings`, `solver_diagnostics` |
| `MemberResult` | `internal_force_series`, `member_displacement_peak` |

The `SingleResults` pair is the same bug wearing a different hat: those are the
per-combination convergence diagnostics, so the obvious way to check a result was
sound was itself unreachable. And `member_displacement_peak` had been
*documented* since 0.2.58 — `examples/104_visual_member_deflected_shape.py` tells
you to read it rather than scanning the 11-station `member_displacements` grid,
which steps over a peak that does not land on a station and under-reports sag in
the unconservative direction. The field that advice depends on was discarded.

### Fixed — `ResultsBundle.from_raw_dict` could not be called at all

It raised `TypeError: SingleResults() takes no arguments`. `SingleResults` and
`ResultsBundle` both used `dataclasses.field(default_factory=...)` on classes
that were never decorated `@dataclass`, which does nothing at all: no `__init__`
was generated, so the keyword construction inside `from_raw_dict` could not work,
and every default read back as a `dataclasses.Field` object rather than a dict or
a list.

That second half is why it had to be fixed here rather than later. `Field` is
**truthy**, so `if bundle.solve_failures:` on a freshly constructed bundle would
have reported a partial result on something that had never been near a solver —
adding the field without this would have shipped a check that lies. Both classes
are now real dataclasses.

### Added — field parity as a property, not a field list

`tests/functionality/test_schema_conformance.py` guarded the input side only: a
model built in Python validating against the generated schema. The result side
had the same failure mode and no guard, which is how eight fields went missing
without a test noticing.

`test_result_class_carries_every_generated_field` now asserts, for all nine
hand-written result classes, that every field the generated model declares exists
on the hand-written one. A test per field would only ever have caught the field
someone thought to add.

One wrinkle worth knowing if it ever needs extending: these classes declare their
fields in three different ways — dataclass fields, bare class annotations, and
`MemberResult` in its `__init__` signature. A scan that understands only one
shape reports the other two as *entirely* missing, which looks like catastrophic
drift and is really a broken test.

### Not done, deliberately

Emitting a warning from `run_analysis()` / `run_analysis_to_file()` when
`solve_failures` is non-empty. Raising would be wrong — partial results are the
point of collecting rather than aborting — but a caller who never thinks to look
is exactly the case this is about. Left as the owner's call.

## 0.1.94

Pins engine `fers_calculations==0.2.65`.

### Fixed — the SDK could not run any one-way support model

`SupportConditionType` is written twice, and the two spellings disagreed. The
hand-written enum here emitted `"Positive-only"` / `"Negative-only"`; the enum
generated from the solver's OpenAPI into `fers_core/types/pydantic_models.py`
accepts only `"PositiveOnly"` / `"NegativeOnly"`.

The Rust engine takes both, because the variants carry serde aliases — but a
serde alias is not part of the OpenAPI document utoipa derives, so the generated
schema never learned about it. `run_analysis()` and `run_analysis_to_file()` both
pre-validate against that schema, so both refused **every** model containing a
`PositiveOnly` or `NegativeOnly` condition, including the `ground_contact_y`
preset the MCP tools hand out:

```
ValueError: FERS model does not conform to the solver input schema:
1 validation error for FERS
model.nodal_supports.1.Y.condition_type
  Input should be 'Fixed', 'Free', 'Spring', 'PositiveOnly' or 'NegativeOnly'
  [type=enum, input_value='Positive-only', input_type=str]
```

It read like the caller had passed something wrong. The caller had passed
`SupportCondition.positive_only()`.

`validate_schema` was doing exactly the job its docstring claims — catching
drift between a hand-written `to_dict()` and the schema, "wrong enum value"
included. The check was right; the drift was real. Anything driving the engine
directly was unaffected, which is why this went unnoticed.

The two values are now the canonical variant names.

### Fixed — a condition string read back out of a dumped model still loads

`to_dict()` now emits `"PositiveOnly"`, and `NodalSupport(displacement_conditions=
{"Y": "PositiveOnly"})` has to keep working, so `_coerce_condition` accepts the
compact spelling alongside the hyphenated one. Without this the canonical change
would have broken exactly the round trip it was meant to fix. `from_dict` already
normalised `"positive-only" | "positiveonly" | "pos-only" | "pos"`, so JSON
written before this release is unaffected either way.

### Tests — the class, not the instance

`tests/functionality/test_schema_conformance.py` was written for this family of
bug: its docstring names "a hand-written `to_dict()` drifting from the solver
contract". It had no `SupportConditionType` case. It now has three:

- every member of the hand-written enum must survive `validate_schema()` on a
  model that uses it — parametrised over the enum, so a new variant is covered
  the day it is added;
- the two enums must be the same **set**. The model-shaped test catches a value
  the schema refuses; this catches the other direction, a value the schema would
  accept that the SDK no longer emits, which no model-shaped test can see because
  you cannot build a model out of a variant you do not have;
- both spellings round-trip through `from_dict` and through the constructor.

Verified failing against the old enum before the fix — two parametrised cases and
the set comparison — and passing after. 482 tests pass against the pinned engine.

## 0.1.93

Pins engine `fers_calculations==0.2.64`.

The solver consumes `Section.ec3` but never derives it, and nothing in this
package supplied it: every section reached an EN 1993-1-1 check carrying no
class and no buckling curve, so the solver defaulted the curve to b and inferred
class 1 from the presence of `wpl_y`. For a channel the curve is c, and a 3 mm
cold-formed one is class 4 — the gross area overstates it by 11%. This release
closes that, and then goes one step further into what actually limits a
cold-formed member.

### Added — a section arrives already classified

`fers_core/members/ec3_section.py` does the missing step from a mid-line plate
decomposition of the parametric profiles: EN 1993-1-1 Table 5.2 classification,
EN 1993-1-5 §4.4 effective widths, the §6.2.9.3 centroid shift `e_N`, and
Table 6.2 buckling curves. Wired into eight `Section` factories, which now also
take a `fabrication` argument — for a hollow section the hot-finished versus
cold-formed split is curve a versus curve c, which is not a detail.

```python
sec = Section.create_u_section(
    "C 80x50x3", S390, h=0.080, b=0.050, t_f=0.003, t_w=0.003, r=0.003,
    fabrication="cold_formed",
    classify_for="compression",   # opt-in; see below
)
sec.ec3["section_class"]      # 4
sec.ec3["buckling_curve_y"]   # "C"
sec.ec3["a_eff"]              # 473.9e-6, against a gross 525.9e-6
```

Classification is opt-in through `classify_for` because it is a property of the
stress distribution, not of the section: an IPE600 web is class 4 in uniform
compression (33·eps) and class 1 in bending (72·eps), while
`Section.ec3.section_class` is one field the solver uses for both. Emitting the
compression class by default would have made the solver demand effective moduli
for ordinary beam checks on 28 of the 348 catalogue sections. Buckling curves do
not depend on the stress state and are always emitted.

CHS gets its class but no `a_eff`, on purpose: a class 4 tube is EN 1993-1-6,
not an effective width.

### Added — bending properties of the effective section

`effective_flexural_properties` returns the effective section's second moments
and minimum elastic moduli about its own — shifted — centroid, with
`channel_fibres` supplying the outline a modulus is measured to. `i_eff`
inherits the true gross second moment scaled by the reduction the mid-line model
measures, the same construction `a_eff` uses for area and sound for the same
reason: the mid-line model's systematic error is common to numerator and
denominator and cancels in the ratio.

This is what makes `e_N` usable rather than merely computed. Note that the
effective section here is the uniform-compression one, which discounts more of
an outstand than a bending stress pattern would; using its modulus for the added
moment is therefore conservative.

### Added — EN 1993-1-3 §8.3 bolted connections in thin sheet

`fers_core/members/ec3_connection.py`. A cold-formed member is rarely limited by
the member: it is bolted through one of its own walls, and the bearing
resistance of a 2 or 3 mm sheet together with the eccentricity from the bolt
line to the centroid routinely govern well below the §6.3 buckling resistance.

```python
lap = BoltedLap(d=0.012, t=0.003, f_u=460e6, e1=0.025, e2=0.040)
connection_resistance(lap).value            # 23.0 kN, bearing-governed
eccentric_compression_capacity(n_b_rd, w_eff=..., f_y=..., e=0.010)
```

Bearing per Table 8.4 with its `k_t` and end-distance term, bolt shear per
EN 1993-1-8 §3.6, and a net-section resistance that applies in tension only —
in compression the bolt fills the hole. The detailing limits the table assumes,
and the §8.3(5) ductility rule, are reported rather than raised.

`eccentric_compression_capacity` measures the offset to the **effective**
centroid, which folds §6.2.9.3 into the same calculation instead of adding it
twice: a load applied at the gross centroid leaves `e = |e_N|` and recovers
§6.2.9.3 exactly, while a load applied at a bolt line further out simply has a
larger `e`. The interaction is the conservative linear one; §6.3.3 would relieve
it.

Block tearing and the shear/tension interaction on the bolt are out of scope and
say so.

### Added — `check_strut` and `FERS.compression_capacity`

The compression counterpart to `check_beam`: a fork-supported strut carrying
pure axial load, so §6.3.1 and §6.3.1.4 are the checks that decide it. Since no
sub-check has a moment in it, every one is linear in the axial force and the
allowable follows from a single solve rather than an iteration.

```python
strut = check_strut(2.5, sec, material=S390, axial_load=10_000.0)
strut.run_analysis()
strut.compression_capacity()   # 34.98 kN
```

`MemberSet` also gains the six buckling-length fields it was missing, and the
section export carries `i_yz`, `principal_axis_angle` and `ec3` through to
consumers.

### Fixed — the shear centre was stored on the wrong axis

`_extract_advanced_props` wrote `sp.x_se` to `y_s` and `sp.y_se` to `z_s`. Every
factory stores `i_y = sp.iyy_c` and `i_z = sp.ixx_c`, which pins FERS local z to
the sectionproperties x direction, so the two were crossed. The solver reads
`y_s`/`z_s` for the §6.3.1.4 cubic, where an offset along one axis couples
torsion with the mode that deflects along the other — so this coupled the wrong
mode for every mono-symmetric section. An 80x50x3 channel has its shear centre
32.3 mm out along local z with nothing on local y, and was stored the other way
round.

`centroid_y`/`centroid_z` are crossed the same way and are deliberately left
alone: the solver never reads them, they only offset the viewer's extrusion, and
moving rendered geometry needs its own visual check.

### Fixed — `principal_axis_angle` was in the wrong units, and the wrong angle

It was `math.degrees(sp.phi)`, but sectionproperties reports `phi` in degrees
already — an equal angle gives -135.0, which came out as -7734.9. Even
unconverted it would not have worked: the solver decides whether `i_y`/`i_z` are
centroidal by matching the stored angle against its own Mohr angle,
`0.5*atan2(-2*I_yz, I_y - I_z)`, which for that same section is +45. -135 names
the same axis but fails the comparison, so the rotation was skipped and the
centroidal pair used as if it were principal — 177 cm4 standing in for 73 cm4 on
an L 100x100x10, a factor 2.4 on `N_cr`, unconservative. It is now computed from
the same two quantities the solver compares against, so the match is true by
construction and the engine's principal-axis fix actually fires.

### Fixed — `check_strut` can set the torsional buckling length

`k_y` and `k_z` were exposed but nothing set `MemberSet.buckling_length_t`, so
§6.3.1.4 kept forming `N_cr,T` over the un-scaled member length. On a channel
that row is often the one that governs, so the envelope came out unconservative
with nothing in the output to say so. `check_strut` now takes `k_t`, kept
separate from `k_y`/`k_z` because torsional restraint comes from what holds the
section against twisting, not from what holds it against deflecting.

### Fixed — the `tests/members` stubs no longer leak into the rest of the run

`tests/members/conftest.py` installs empty `sys.modules` entries for
`fers_calculations`, `ujson` and `pyvista` so the geometric unit tests can run
without a solver. Its `not in sys.modules` guard was not enough: at
`pytest_configure` time nothing has imported those yet, so the stubs won on a
machine that had the real packages, and then stayed for the whole session.
`pytest tests/members tests/functionality` failed with `module 'ujson' has no
attribute 'dumps'` while either directory passed on its own. A stub is now
installed only where the real package cannot be imported.

## 0.1.92

Pins engine `fers_calculations==0.2.63`, which stops a load case carrying
moments but no forces from silently swallowing the moment, and stops a
non-converged nonlinear solve reporting itself as converged. Nothing in this
package's API moves.

## 0.1.91

Pins engine `fers_calculations==0.2.62`. Nothing in this package's API moves.

### Added, via the engine — free-tier results identify themselves

Results from a free-tier solve now carry an `attribution` object alongside
`engine_version`:

```python
model.run_analysis()
a = model.resultsbundle.attribution
if a:                          # None on Premium
    print(a["text"])           # "Analysis by FERS 0.2.62 - ferscloud.com"
```

It is exposed as a plain dict — `generated_by`, `url`, `engine_version`,
`tier`, `text`, `html` — mirroring the solver schema, the same way `modal` and
`buckling` are carried.

Premium solves carry none: the engine omits the key from its JSON entirely, and
`resultsbundle.attribution` is `None`, so `if bundle.attribution:` is a reliable
tier check. The unity-check report gains a matching credit footer on free and
none on Premium.

**This needed a change here, not just a pin.** `ResultsBundle` in the generated
`pydantic_models.py` has no `extra='forbid'`, so an unknown `attribution` field
was not rejected — it was silently dropped during validation, and never reached
`fers_core/results/resultsbundle.py`, which did not carry the field either.
Nothing would have errored; the credit would simply not have existed in Python.
Both are fixed, and `attribution` now survives `from_pydantic`, `from_raw_dict`
and `to_dict`.

Additive and optional: existing code ignores it, and bundles stored by an older
engine still deserialize. `engine_version` is unchanged and present on both tiers.

### Changed — PyPI package metadata

The project page linked nowhere: no homepage, no documentation, no source. It
now carries `[project.urls]`, search keywords and the Science/Engineering
classifiers. `pip install FERS` is the command every doc gives, so its page
being a dead end cost more than it looked like it did.

## 0.1.90

Pins engine `fers_calculations==0.2.60`. No API in this package moves, but the
engine carries **one behaviour change you may have to act on** and one class of
answer it now refuses.

### Changed, via the engine — spring reaction signs

A support DOF restrained by `SupportConditionType.SPRING` (or by a
`SupportStiffnessCurve`) reported its reaction with the opposite sign to the
same DOF restrained by `FIXED`. Same model, same load, magnitudes exact, every
sign reversed. It is now reported the same way as every other support: the force
the support applies **to the structure**, which is what a free-body diagram
needs and what makes `Σ(reactions) + Σ(loads)` close.

**If you post-process `reaction_nodes` and special-cased spring supports, remove
that special case.** Nothing else changes; `PositiveOnly` and `NegativeOnly` were
already reported this way and are untouched.

### Changed, via the engine — a singular model is no longer answered

A structure with a degree of freedom nothing restrains used to come back with
plausible numbers. Penalty boundary conditions regularise the operator, so it
factorises and returns a mechanism: on a two-span beam with one truss member,
reactions carrying 1,000 N of the 10,000 N applied, `converged: True`, and
nothing in `errors_and_warnings` to read.

Such a result now carries a `singular_model` entry in
`errors_and_warnings.errors` and reports `converged: False`. The message says how
far off statics the answer is. The usual causes, in the order you will meet them:

- an axial-only member (`TRUSS`, `TENSION`, `COMPRESSION`) leaving a node with no
  rotational stiffness,
- an end release doing the same,
- a **planar model that has not restrained Z, RX and RY at every node** — see
  below.

`solver_diagnostics.converged` also means something on first-order results now.
It was stamped `True` unconditionally, so the field a caller naturally trusts
carried no information at all.

Some models that previously raised `Stiffness matrix is singular or
near-singular` now return results carrying `singular_model` instead. That is
deliberate: the outcome used to depend on which DOF went singular, and the
message now says how far off statics the answer is rather than only that a
factorisation failed.

### Added, via the engine — `buckling_unrefined_mesh`

`analysis.buckling` reports the critical load factor of the mesh it is given, and
one element per member is not a mesh a buckling half-wave can form on: α_cr comes
out about **21 % high, and unconservative**. Two elements are within 0.75 %, four
within 0.05 %. `BucklingResults.warnings` now says so when a compressed member
spans a straight run modelled with a single element.

Worth knowing because nothing else in the bundle behaves that way — reactions and
recovered internal forces are exact on one element for a straight prismatic
member, so the habit arrives here unexamined.

### Documented

`AnalysisOptions.dimensionality` is **declarative only** — no solver path reads
it, and the formulation is always the full 3D beam. A planar model must restrain
`Z`, `RX` and `RY` on *every* node, not just at supports. The generated
`pydantic_models.py` now carries that sentence on the field, so it reaches
`validate_schema()` users too.

## 0.1.89

Documentation only. No API, behaviour, or dependency change; the engine pin
stays at `fers_calculations==0.2.59`.

### Changed

- Doc strings in `examples/121_Shear_Deformation_Toggle.py`,
  `examples/122_Warping_Deformation_Toggle.py` and `members/moment_rotation.py`
  now cite the closed-form result each one derives as its cross-check, rather
  than pointing outside the package. These files ship inside the wheel, so
  0.1.88 and earlier still carry the old text.
- The 0.1.75 entry below describes the model behind the 0.2.47 warm-start fix
  generically instead of by project name. Its engineering content is unchanged.

## 0.1.88

> **0.1.87 carried no changes of its own** — it was a bare version bump on top of
> 0.1.86 and has no entry below, because there is nothing to describe. The pin
> stayed at engine `0.2.58`.

Pins engine `fers_calculations==0.2.59`. Additive: no existing API moves.

### Changed, via the engine

Engine 0.2.59 finishes the moment-rotation connector work. Nothing in this
package's API moves, but two behaviours you can reach from it do:

- **`CurveEndBehaviour.YIELDING` now redistributes on an indeterminate frame.**
  The connector holds its plateau and the moment it cannot carry appears
  elsewhere. Earlier engines could not converge that case at all: the secant was
  read at the end moment, which means inverting `M(phi)` across a near-flat
  plateau, and it oscillated. It is read at the rotation there now.

  On a *determinate* span nothing can redistribute — statics fixes the connector
  moment at `F * lever` whatever the connector does — so a demand above the cap
  has no solution. The solver reports that instead of returning a very large
  deflection, and the message names the connector.

- **Reactions change on any model with a connector on a span-loaded member.**
  Two engine fixes land here. The curve was being driven by a member-end moment
  computed without the equivalent nodal loads, so it was short by the fixed-end
  moment; and the load vector was condensed through the connector's initial
  stiffness rather than its converged one. Global moment equilibrium was missing
  by the difference. The connector moment itself was already right — it is the
  reactions that move.

  Only models with a moment-rotation or stiffness curve on a loaded span are
  affected. A constant `rotational_release_m*` was never involved.

### Unchanged, worth stating

`rotational_release_mx/_my/_mz` — the plain constant rotational spring — is
untouched by all of this and behaves exactly as before. It shares no code path
with the curve evaluation: a hinge DOF without a curve resolves straight to its
release value.

## 0.1.86

Pins engine `fers_calculations==0.2.58`. Additive: no existing API moves.

### Changed

- **`CurveEndBehaviour.FAILURE` is accepted.** This builder refused it, mirroring
  the solver, which refused it too. Engine 0.2.58 supports it — it latches the
  break per member end and per DOF instead of re-reading it from the current
  moment — so the client-side rejection is gone. A curve carrying `FAILURE` now
  round-trips unchanged.

  A structure with no equilibrium without the connector — a determinate one never
  has — comes back with a `hinge_connector_failed` error in the results rather
  than a deflection. Use `YIELDING` for a connector that stops taking *more*
  moment but keeps carrying what it has.

### Added, via the engine

- **`MemberResult.member_displacement_peak`** — a member's true peak transverse
  deflection, as `(x_frac, displacement)`. `member_displacements` is a display
  grid of 11 stations and its *maximum* is quantised by that grid; scanning it for
  the worst sag under-reports, always unconservatively. The new field reduces the
  same curve on the grid it was integrated on, so it does not depend on how finely
  the member was meshed. See `examples/104_visual_member_deflected_shape.py`.

- Zero or negative material and section properties are now refused by the engine
  with a message naming the offending id, instead of surfacing much later as a
  non-convergence that has nothing to do with the cause.

## 0.1.85

> **This release carries 0.1.84 as well.** 0.1.84 pinned engine `==0.2.56`, which
> was squashed into the 0.2.57 engine release and never published — so 0.1.84
> could not build and was never released either. Both entries describe real
> changes; they both ship here.

Pins engine `fers_calculations==0.2.57` and adds the builder for native
moment-rotation connectors. Additive: no existing API moves.

**Engine 0.2.57** accepts a beam-end connector as its moment-rotation diagram,
`M(phi)`, rather than only as stiffness against end force. See the engine CHANGELOG.

### Added

- **`MomentRotationCurve` and `CurveEndBehaviour`**, plus
  `MemberHinge(moment_rotation_mx=..., _my=..., _mz=...)`.

  `StiffnessCurveConfig` describes a connector as `k(M)`, which the solver
  interpolates linearly in `M` while the real characteristic is linear in `phi` —
  so the two agree only at the tabulated points. An integrator measured 9.6 % in
  deflection between them and had to densify each curve to ~50–100 points to get
  within 0.03 %. Prefer `MomentRotationCurve` wherever you have a test curve; the
  four tabulated points now reproduce the closed form exactly.

  Rotation is in **radians** in every unit system. Connector looseness — EN 15512's
  free play before the connector takes any moment — needs no special field: it is a
  flat first segment, `[[0, 0], [0.002, 0], ...]`.

  Validated on construction (ascending rotations, non-decreasing moments, a
  symmetric curve starting at the origin) so a malformed diagram is refused where it
  was written rather than at solve time. The solver validates again on its side.

- **End behaviours**: `CONTINUOUS` (default), `STOP` and `YIELDING`. `FAILURE` is
  present in the enum for schema stability but is **refused by both this builder and
  the solver** — failure is irreversible, and the solver's secant linearization
  carries no path-dependent state, so a released connector re-engages on the next
  iterate and the solve degenerates without reporting it. Use `YIELDING` for a
  connector that stops taking more moment.

### Notes

- `tests/functionality/test_engine_pin_consistency.py` fails until 0.2.57 is on
  PyPI. That is the gate working as intended — publish the engine first.

## 0.1.84

> **Never published**, and its pin points at a version that does not exist.
> Engine 0.2.56 was squashed into the 0.2.57 release, so no artifact was built
> under either number here. Everything below shipped inside 0.1.85, which pins
> `==0.2.57`. Install that.

Pins engine `fers_calculations==0.2.56` and corrects example 104, which had been
advertising a guarantee the engine did not yet keep. No model API moves.

**Engine 0.2.56** makes `member_displacements` load-exact. Until 0.2.55 it was a
cubic-Hermite interpolation of the end DOFs, so a member carrying a span load
under-reported its own mid-span sag by `w·L⁴/(384·E·I)` — 20 % on a single simply
supported element. The same reconstruction sat behind the `MemberDeflection`
serviceability check, which therefore reported 80 % of the real sag on an
undivided UDL span. It also makes `ModeShape.period` and
`SeismicModeContribution.period` nullable: a rigid-body mode has no finite
period, and the engine had been emitting a `null` its own types could not read
back. See the engine CHANGELOG.

### Fixed

- **`examples/104_visual_member_deflected_shape.py` documented a property the
  engine did not have.** It described `member_displacements` as "load-exact" and
  "quartic-accurate under member loads" while the array was the very Hermite
  reconstruction it claimed to replace — and its assertions only checked
  `x/L = 0` and `x/L = 1`, which are nodal values and exact by construction under
  either scheme. The example passed while demonstrating nothing about the
  interior.

  It now states which engine version the guarantee arrived in, and checks every
  station against the textbook cantilever-under-UDL curve
  `w(x) = −q·x²(6L² − 4Lx + x²)/24EI`. It also prints what a Hermite curve would
  have reported at mid-span (−9.387 mm against the true −9.974 mm on this model,
  ~6 % short), so the difference the example exists to show is on screen rather
  than asserted out of sight.

### Notes

- No Python-side API change accompanies the nullable `period`: nothing in
  `fers_core` reads that field outside the generated models, which regenerate
  from the engine's OpenAPI.
- `tests/functionality/test_engine_pin_consistency.py` fails until 0.2.56 is on
  PyPI. That is the gate working as intended — publish the engine first.

## 0.1.81

Pins engine `fers_calculations==0.2.54`, adds the analysis-request builders and
signed stiffness curves, and puts a guard on the engine/schema coupling. No
model API moves; the generated schema is byte-identical to 0.1.80's apart from
the version stamp, because 0.2.54 changed no schema.

**Engine 0.2.54** cuts the peak memory of a solve by roughly 4x (826 MB -> 203 MB
on a 1058-member model) and adds `FERS_MAX_PARALLEL_SOLVES` to trade wall clock
against peak. It also settles the "native memory leak" report: there is no leak,
the engine frees everything after every solve. See the engine CHANGELOG.

### Added

- **`FERS.add_buckling_analysis()` / `FERS.add_modal_analysis()`** -- request an
  eigenvalue analysis in one call, following the `add_load_case` /
  `add_member_set` convention::

      model.add_buckling_analysis(reference=combo, num_modes=5)
      model.add_modal_analysis(num_modes=10, stiffness_reference=combo,
                               include_geometric_stiffness=True)

  `BucklingAnalysisSettings` already accepted a `LoadCase` or `LoadCombination`
  directly, so the wire's externally-tagged reference dict never had to be
  written by hand. What was missing was the last step: knowing the request has to
  be assigned to `model.analysis.buckling`. Both forwarders accept every keyword
  of the underlying settings class and keep its author-time validation, so a bad
  reference still fails immediately rather than in the solver.

- **`signed` on `StiffnessCurveConfig`** (and on `SupportCondition.spring_curve`)
  -- an asymmetric curve, with different stiffness in tension and compression,
  was unreachable from the SDK even though the engine has supported it for many
  releases and the generated models carry the field. A base plate that bears hard
  and lifts soft is now expressible.

  The flag is omitted from `to_dict()` when false, so symmetric curves serialize
  byte-identically and no existing document, fixture or test changes. A symmetric
  curve carrying negative force values now warns rather than raising: those points
  are evaluated at `abs(force)` and can never be reached, but the engine accepts
  them and example `131_StiffnessCurve_Cantilever.json` contains them, so raising
  would make the SDK stricter than the contract it wraps.

- **`scripts/regenerate_types.py`** regenerates `fers_core/types/pydantic_models.py`
  from a sibling `FERS_calculations` checkout (or any `openapi.json`) and stamps
  the engine version into its header. There was no committed way to do this
  before.

- **`tests/functionality/test_engine_pin_consistency.py`** asserts four things
  agree: the pins in `pyproject.toml` and `requirements.txt`, the stamp on the
  generated models, the engine actually installed in the environment running the
  tests, and the compiled extension's `__version__` against its distribution
  metadata.

  This is not hypothetical hygiene. The generated models were still stamped
  0.2.52 against a 0.2.53 pin, and the check for the *installed* engine fails on
  a machine where `fers_calculations 0.2.43` is installed against a 0.2.53 pin --
  ten releases and a dozen correctness fixes behind, with nothing in a green run
  to say so.

  **Note the release ordering it enforces:** this version pins an engine that
  must be on PyPI first. Until `fers_calculations 0.2.54` publishes, that check
  fails by design.


## 0.1.80

Pins engine `fers_calculations==0.2.53` and surfaces its bounded licence
handshake. No solver behaviour changes; nothing in the model API moves.

**No FERS call can hang on the network any more.** Engine 0.2.53 fixes a licence
handshake that could block forever (it stalled one integrator's unattended batch
run for ~6 hours at 0 % CPU). Two changes here make that reachable and useful
from the SDK:

- `run_analysis()` gains `api_key=` and `license_timeout=`. Both default to
  `None`, which keeps today's behaviour exactly — without an API key the engine
  makes no network call at all. `license_timeout` is seconds; on expiry the
  engine raises `fers_calculations.FersTimeoutError` **before the solve starts**,
  so retrying is safe.

- **`FersTimeoutError` is no longer flattened.** `run_analysis()` wrapped every
  exception in `RuntimeError(f"Failed to run calculation: {e}")`, which would
  have turned the new typed error back into something you can only detect by
  string-matching. It is now re-raised unchanged, while every other failure keeps
  its existing `RuntimeError` wrapper. This is what makes a batch loop able to
  tell "transient stall, retry" from "bad model, skip".

**New:** `run_analysis_to_file(output_path, ...)` — wraps the engine's
`calculate_to_file`, which has existed since 0.2.48 but was not reachable from
the SDK. The result JSON is streamed straight to disk instead of passing through
the Python heap, which is what makes multi-hundred-megabyte results survivable.
`self.resultsbundle` is deliberately left untouched.

**Also fixed, same failure class:** `FersCloudClient` called
`urllib.request.urlopen(req)` with no timeout, so a stalled cloud request blocked
forever — the same defect as the engine's, against the same `/api/sdk/me`
endpoint. It now defaults to 30 s (`FersCloudClient(timeout=...)` to change it)
and raises `CloudAPIError` on expiry. Read timeouts surface bare rather than
wrapped in `URLError`, so they previously escaped the client's error hierarchy
entirely; they are now caught explicitly.

**Documented:** the README previously described no API at all. It now covers
solving, `api_key`, `license_timeout`, `FersTimeoutError` and
`FERS_LICENSE_TIMEOUT` — including why the timeout and the definitive-failure
arms must be caught separately. New example
`fers_core/examples/203_Premium_Batch_Solve.py` shows the unattended-batch
pattern this release exists for: retry on `FersTimeoutError`, skip and record on
`RuntimeError`, and always report what was skipped. It runs without an API key
(at Free tier), so it is executable as-is.

**Not changed:** `run_analysis_from_file()` takes neither new argument, because
the engine's `calculate_from_file` accepts no API key and makes no network call —
both would be inert there. `license_timeout` bounds the licence handshake, never
the solve; for a hard ceiling on a whole solve, keep using a killable subprocess.

## 0.1.79

Pins engine `fers_calculations==0.2.52` and exposes its new eigen-analysis
surface from Python. Regenerated types.

**Correctness — read this if you use `stiffness_curve` hinges or supports.**
0.2.52 fixes bugs that affected ordinary *static* results, not just buckling:

- second-order equilibrium was enforced at the **zero-force** hinge stiffness
  while the tangent used the curve secant — the converged solution belonged to
  the wrong structure (3.7× deflection error on a softening connector);
- StiffnessCurve **support reactions were reported at `k(0)·u`** — a base plate
  that converged nearly rigid reported its nearly-pinned reaction;
- **hinge stiffness curves were never unit-normalized**, so non-SI models
  consumed both curve axes in raw user units.

Models without stiffness curves are unaffected.

**Also fixed here:** `requirements.txt` still pinned `0.2.50` while
`pyproject.toml` pinned `0.2.51`, so the engine you got depended on which file
installed it. Both now agree.

**New in `BucklingAnalysisSettings`:**

- `references=[...]` and `all_combinations=True` — analyse many reference loads
  in one call, each with its own linearization and geometric stiffness. Exactly
  one reference form may be given; passing two raises rather than silently
  resolving by precedence (`from_dict` still resolves stored documents the way
  the solver does).
- `member_effective_lengths=True` and `participation_threshold` — per-member
  critical-load-method buckling lengths with relevant-mode assignment.

**New in `ModalAnalysisSettings`:**

- `stiffness_reference` — linearize StiffnessCurve supports/hinges (and
  tension/compression engagement) at a load state rather than at force = 0.
- `include_geometric_stiffness=True` — preloaded (stress-stiffened) modal
  analysis. Requires `stiffness_reference`; raises at author time without it,
  mirroring the solver's own guard.

All new fields are omitted from the wire when unset, so existing documents and
call sites are unchanged.

## 0.1.78

Pins engine `fers_calculations==0.2.51`. If you use linear buckling on models
with reaction-dependent base springs (`stiffness_curve` supports), **α_cr
rises** — the eigenproblem now linearizes those springs at the reference
reactions (the loaded state the static solve converges to) instead of at
force = 0, which had entered nearly rigid column base plates as nearly pinned.
Models without StiffnessCurve supports are unaffected. Also: exactly singular
operators (unconstrained DOFs / mechanisms) now return a structured error
instead of crashing the process. No schema change — no regenerated types.

## 0.1.77

Pins engine `fers_calculations==0.2.50`, which fixes two silent,
non-conservative correctness bugs. If you use linear buckling or EC3 member
buckling, **α_cr and unity checks can change** — see the engine's 0.2.50
changelog. Both changes move results toward the conservative side.

### Changed

- **Pin `fers_calculations==0.2.50`** (was `0.2.48`). Two fixes matter here:
  P-Delta settings (`pdelta_suppress_axes`, `pdelta_mode`,
  `pdelta_formulation`) no longer leak into linear buckling and inflate α_cr
  (measured up to 4.9×); and EC3 `L_cr` for a member-set with no
  `buckling_restraints` now uses the full member-set chain length instead of
  the single FE member length, so buckling checks on meshed columns are no
  longer mesh-dependent (measured UC 0.15 → 0.93 on a 12-element column).
- **`types/pydantic_models.py` regenerated** from the 0.2.50 schema. New
  output-only fields: `ResultsBundle.engine_version`,
  `BucklingResults.warnings`. Both additive — `schema_version` stays 2.

### Notes

- The engine version is now queryable at runtime:
  `import fers_calculations; fers_calculations.__version__`. Note this is the
  *engine* version, distinct from this package's version — `pip show FERS`
  reports the wrapper, which is what makes a capability check confusing.

## 0.1.76

### Added
- **`AnalysisOptions.result_filter`** + **`ResultBlock`** enum (engine ≥
  0.2.48): whitelist of result blocks the engine should emit. `None`
  (default) keeps today's full output; the smallest set that still feeds a
  full unity-check pipeline is `[ResultBlock.LOCAL_ENVELOPES,
  ResultBlock.LOCAL_END_FORCES, ResultBlock.LOCAL_DISPLACEMENTS,
  ResultBlock.NODE_DISPLACEMENTS, ResultBlock.REACTIONS]`, which shrinks large
  responses ~60% (the fix for the `result-filtering` OOM feedback). A token
  names the block it *keeps*, not the check it serves — dropping
  `LOCAL_END_FORCES`/`LOCAL_DISPLACEMENTS` silently zeroes
  start-node-force/chord-deflection checks; dropping `NODE_DISPLACEMENTS` is a
  hard `KeyError`. Older engines ignore the field. Unity checks always
  evaluate on the full results regardless of the filter;
  `member_displacements` stays governed by `include_member_deflected_shape`.
- The engine wheel also gained `fers_calculations.calculate_to_file(
  json_data, output_path, api_key=None)` — solve and stream the result JSON
  to a file so the response string never lives in the Python heap; composes
  with `result_filter`.

### Changed
- **Pin `fers_calculations==0.2.48`.** Schema loosening in 0.2.48: the ten
  scalar `MemberResult` blocks are now `Optional` in the generated result
  models (they are absent only when explicitly filtered out; unfiltered
  output is unchanged). Regenerated `types/pydantic_models.py` accordingly so
  `FERS.from_json` accepts a filtered response (previously raised ~64k
  "Field required" validation errors).

## 0.1.75

### Changed
- **Pin `fers_calculations==0.2.47`** (was `0.2.45`; 0.2.46 was published but
  never pinned by a `fers` release). 0.2.47 fixes the second-order
  load-combination warm start on models with tension-only / compression-only
  members: with `solve_loadcases: true`, combination solves were seeded from a
  superposition of the nonlinear load-case displacements and could converge —
  reported as clean success — onto a spurious equilibrium branch (on a braced
  model a tension-only diagonal carried 3.6× the correct force, a false
  structural FAIL). Such models now cold-start each combination and
  agree with the `solve_loadcases: false` answer; results on affected
  tension-only braced models **change (become correct)**. New advisory
  diagnostic `solver_diagnostics.unilateral_engagement_flips` + an
  `unilateral_engagement_flip` warning identify engagement flips.

### Migration note (P-Delta mode, fers_core ≤ 0.1.69 → ≥ 0.1.70)
- `AnalysisOptions` could not express `pdelta_mode` before **0.1.70** — any
  consumer that migrated from a hand-rolled wire (which typically wrote
  `"pdelta_mode": "IN_PLANE_ONLY"`) to fers_core builder objects on ≤ 0.1.69
  **silently switched to the engine default `FULL`** (all-direction P-Delta
  amplification). The two modes diverge exactly on tension-only
  braced structures. For commercial-solver parity set it explicitly:
  `AnalysisOptions(pdelta_mode=PdeltaMode.IN_PLANE_ONLY)`. The same applies to
  `nonlinear_method` / `pdelta_formulation` (engine defaults `COROTATIONAL` /
  `CONSISTENT`; only emitted when explicitly set).

- Upstream 0.2.46 completes the EC3
  §6.3 member-buckling checks: the §6.3.3 member-buckling interaction is
  implemented per Annex A (Method 1) and validated against ECCS N°119 Worked
  Example 4; buckling lengths (`L_cr`, `l_LTB`, `l_T`) are now derived from the
  `buckling_restraints` spacing — **results change:** models that already carry
  buckling restraints now get the shorter, correct `L_cr` instead of the full
  system length; §6.3.3 is evaluated in code axes, fixing the χ_LT pairing for
  sections whose strong bending axis is local z; §6.3.1.4 torsional and
  torsional-flexural buckling is added, with the new
  `MemberSet.buckling_length_t` wire field to control the torsional buckling
  length; the equivalent uniform moment factors implement Annex B
  Tables B.1–B.3 in full, replacing the interim `Cm = 1.0` stopgap; and
  `Ec3SteelSpec` gains `cmy` / `cmz` / `cm_lt` overrides.

## 0.1.74

### Changed
- **Pin `fers_calculations==0.2.45`** (was `0.2.44`). Pin-bump-only release (no
  library changes): 0.2.44 understated end-peaked unity-check demands by up to
  ~25% (member-end sections were skipped when selecting the governing section)
  and, due to an inverted compression gate, never ran the EC3 §6.3.1/§6.3.3
  buckling checks on compressed members; 0.2.45 carries the fixes. The
  `fers_calculations` 0.2.44 publish that 0.1.73 was gated on has since
  shipped.

## 0.1.73

### Added
- **First-class modal & buckling analysis settings.** `ModalAnalysisSettings` and
  `BucklingAnalysisSettings` (`from fers_core import ...`) map to the solver's
  `analysis.modal` / `analysis.buckling` wire objects — set them via
  `calc.analysis.modal = ModalAnalysisSettings(num_modes=6)` (or the
  `modal_analysis` / `buckling_analysis` attributes) and `to_dict()` emits them;
  `from_dict()` round-trips them. `mass_formulation` is normalized to the canonical
  uppercase tokens (`"CONSISTENT"`/`"LUMPED"`, new `MassFormulation` enum) so the
  document passes the generated-schema gate, and the buckling `reference` accepts a
  `LoadCase`/`LoadCombination` object, a tagged dict, or a `(kind, id)` tuple and is
  normalized to the externally-tagged `{"LoadCase": id}` / `{"LoadCombination": id}`
  form. Optionals (`tolerance`, `max_iterations`) are omitted when unset.
- **`ResultsBundle` now carries modal/buckling results.** Solver `results.modal` /
  `results.buckling` (previously dropped in `from_pydantic`) are exposed as plain
  dicts on `resultsbundle.modal` / `resultsbundle.buckling` (`None` when the
  analysis was not requested) and survive `to_dict()` / `from_raw_dict()`.
- `tests/functionality/test_modal_buckling_settings.py` — exact wire shapes,
  reference normalization, round-trips, schema conformance, and an end-to-end
  modal solve on a cantilever through the installed `fers_calculations` wheel.

### Changed
- The NAFEMS harness (`tests/nafems/nafems_harness.py`) now attaches the modal
  request through the first-class API instead of injecting raw dicts into the
  wire JSON (the `weight = 0` belt-and-braces guard remains).
- **Pin `fers_calculations==0.2.44`** (was `0.2.43`). Upstream, the Kirchhoff/DKT
  plate element is rewritten to the canonical Batoz–Bathe–Ho formulation and
  validated (exact constant-curvature patch test; SS square plate within 0.31%
  at 16×16; clamped within 2%; converging), so `theory="Kirchhoff"` is no longer
  grossly under-stiff. `Auto` still resolves to Mindlin/DSG3 as the
  general-purpose default. The engine also gains a NAFEMS FV3 free-free
  regression test. Stale "Kirchhoff/DKT is unreliable" and "plate modal is
  unsupported" notes in the NAFEMS reference templates were refreshed
  accordingly. **This release is gated on the `fers_calculations` 0.2.44
  publish** (unreleased at the time of writing; CI publishes on merge).

## 0.1.72

### Fixed
- **Unity checks now conform to the solver schema.** `generic_check` places
  `report_template` on the `UnityCheckDefinition` (top level) instead of inside the
  `GenericSpec` (which the solver serialises with `deny_unknown_fields` and would
  reject), and `ec3_steel_check` exposes the missing `c2` / `c3` / `z_g` LTB factors.
  Every check is validated against the generated `UnityCheckDefinition` at author time.
- **Analysis enums.** `AnalysisOrder` and `RigidStrategy` serialise the canonical solver
  tokens (`LINEAR`/`NONLINEAR`, `LinearMpc`/`RigidMember`) instead of the legacy
  spellings. The solver accepts both via serde aliases, so this is backward compatible.
- **`LoadCombination.to_dict()`** now serialises `limit_state` as its string value
  (e.g. `"ULS"`) instead of the raw `LimitState` enum, so combinations that carry a
  limit state pass the schema-validation gate and are correctly typed on the wire.

### Added
- **`create_beam(...)` convenience builder** (`from fers_core import create_beam`).
  A ready-to-solve single-span beam from a few keyword args: named section
  (`"IPE180"`, via the section library) or a `Section`; a steel grade or a `Material`;
  `simply_supported` / `cantilever` / `fixed`; a UDL and/or point load. Returns a
  `FERS` you can `run_analysis()` straight away. First-order 2D analysis for
  predictable, textbook-matching results.
- **`check_beam(...)` EC3 member check** (`from fers_core import check_beam`). Builds a
  single-span beam with a ULS load combination and an EN 1993-1-1 (Ec3Steel) unity
  check, ready to `run_analysis()` then read `unity_check_results()`. Covers
  cross-section resistance (bending, shear, N+M) and lateral-torsional buckling
  (§6.3.2), verified against hand calculations (IPE300, 6 m, 10 kN/m → bending 0.41,
  LTB governs at 0.86). Requires `fers_calculations >= 0.2.42` (the major-axis LTB fix).
- **Section elastic/plastic moduli.** `Section` now computes and carries
  `wel_y` / `wel_z` / `wpl_y` / `wpl_z` (via `sectionproperties`), so named sections are
  ready for EC3 checks. Verified against published tables (IPE180 Wel,y = 146 cm³,
  Wpl,y = 166 cm³). `scripts/export_sections.py` includes them in the exported JSON.
- `FERS.validate_schema()` validates the assembled input against the generated pydantic
  `FERS` model — the single source of truth generated from the engine's OpenAPI.
  `run_analysis(validate=True)` (the default) runs this gate before solving, so any
  drift between a hand-written `to_dict()` and the schema fails fast with a clear error;
  pass `validate=False` to skip.
- `tests/functionality/test_schema_conformance.py` — round-trips every shipped example
  model plus surface-load, spring-curve, and unity-check models through the schema gate.

## 0.1.70

### Added
- **Member deflected shape.** `AnalysisOptions.include_member_deflected_shape`
  requests the engine's sampled deflected polyline; `MemberResult.member_displacements`
  now carries it (parsed from the result), and `ResultRenderer` /
  `MemberResult.render_deformed_shape` draw this **load-exact** shape in preference to
  the simplified client-side cubic-Hermite reconstruction, with automatic fallback when
  it is absent (older engine, mode shapes, or the option off).
- New example `examples/104_visual_member_deflected_shape.py`.

### Changed
- Pin `fers_calculations==0.2.41` (was `0.2.40`, which was never published to PyPI).

### Notes
- `fers_core/types/pydantic_models.py` gained `MemberDisplacementSample` +
  `MemberResult.member_displacements`. This was a surgical add; a full regen of the
  pydantic models from the engine's 0.2.41 `openapi.json` is recommended to also pick
  up the other 0.2.41 schema/docstring updates.
