---
name: fers
description: Structural analysis with FERS, a finite-element solver for beams, frames, trusses, plates and solid parts with steel checks to Eurocode 3 (EN 1993-1-1) or AISC 360-22 and concrete checks to Eurocode 2 (EN 1992-1-1) or ACI 318-19. Read it before the first FERS tool call or `fers` command of a calculation, also when FERS MCP tools are already connected - it holds the routine (what was read and what was assumed, a stop on a result that may not be used, one independent check, the calculation note) and the conventions that change answers. For deflections, reactions, internal forces, buckling loads, natural frequencies, a steel or concrete check, to check a frame designed in Claude's 3D Builds, or to solve, validate or inspect a FERS model JSON. Works through FERS MCP tools, a terminal, or a chat app's code sandbox.
---

# FERS: structural analysis

FERS solves structural models with a finite-element engine and checks steel members to
EN 1993-1-1 or AISC 360-22 (timber to EN 1995-1-1, concrete to EN 1992-1-1 or ACI 318-19). Use it for the numbers instead of working them out by hand, then sanity-check
them by hand: a large mismatch with a textbook formula means a modelling error.

## Pick the route (first that applies)

1. **FERS MCP tools are connected** (`check_beam`, `create_frame`, `build_model`,
   `solve_model`, ...): use them. They validate, solve and summarise for you. The hosted
   connector (ferscloud.com) solves nothing itself: its `open_url` solves the model in the
   user's browser, so give the user that link, and if you can also run Python (route 2),
   solve there too for numbers in the chat.
2. **You can run Python with internet access** (a terminal, Claude Code, Codex, a chat
   app's code sandbox): `pip install "FERS>=0.2"`, about 30 MB, then the Python API or the
   `fers` command below. Everything runs where you are; nothing is sent anywhere.
3. **Neither**: write the model as FERS JSON (`reference/api.md`), give it to the user as
   a file, and tell them to open it in FERS Studio (https://ferscloud.com/studio, File →
   Import JSON...), which solves it in their browser. Never invent results.

In a chat sandbox, never set `FERS_API_KEY`: the licence check needs ferscloud.com, which
a sandbox usually cannot reach, so it would wait 30 s and fail. Without a key nothing
leaves the sandbox. A model over 100 members, 100 plate elements or 1,000 solid elements needs Pro there: with the FERS connector,
`get_usage` with `sandbox_token: true` gives a Pro account a 15-minute token to set as
`FERS_SOLVE_TOKEN` (checked offline); otherwise have the user solve it in FERS Studio or
on their own machine.

A frame drawn in Claude's 3D Builds, or a STEP file of one: read `reference/3d-builds.md`
before you build the model.

## Licence

Free for non-commercial use, up to 100 members, 1,000 solid elements and 100 plate elements after meshing: a slab
of 10 x 10. The largest moment or stress of a plate is at a corner of an element, so read
`nodal_resultants`; `resultants` is the middle of the element. Commercial use, at any model size, needs a FERS Cloud Pro plan; if the user works for a business or a client, tell them so.

## The routine

A wrong calculation usually goes wrong before or after the solver, not in it. Work in these
steps and show each one; `reference/routine.md` has them in full, with the layout of the
calculation note.

1. **Say back** what is asked: the structure, what must be found, the design code.
2. **Three lists** before you build. Read: every value from the user's words or a drawing.
   Assumed: every value you chose, each with its reason. Not found: what the calculation
   needs and nobody gave. Ask for what is not found when the answer hangs on it.
   From a drawing, lengths come from written dimensions and levels only: never scale one
   off the picture, not even at the scale in the title block. A result that hangs on a
   length, support or load nobody gave is not reliable, and you report it as such.
3. **Model** with the MCP tools, or in Python with `fers_core`: `reference/api.md` has
   steel, timber and concrete beam checks, a strut check, a continuous beam, a hand-built portal
   frame, alpha_cr and effective lengths, and a supported slab, `reference/solids.md` the
   stresses in a lug, a bracket or a base plate, all running as written, and
   `fers examples list` shows the shipped models. Save with
   `model.save_to_json("model.json")`.
4. **Validate**: `validate_model`, or `fers validate model.json`. Both name a failing field
   and list keys the engine would ignore (a misspelt optional field silently keeps its
   default): fix them.
5. **Solve**: `solve_model`, or `fers solve model.json --out results.json`, or
   `model.run_analysis()` in Python.
6. **Stop at the verdict.** An MCP answer opens with `verdict`; in a terminal it is the exit
   code. With `usable` false, or exit 4, no number of that solve goes into your answer: fix
   the model and solve again. If the structure itself is the cause (a mechanism, buckling
   under that combination), report that finding instead of numbers.
7. **One independent check**, made by you and not by FERS: the loads you meant to apply
   against the sum of the reactions, or one governing value by a hand formula. State both
   numbers and the difference. Where the FERS plugin's `checker` agent is available (Claude
   Code, Cowork), give it the brief and your numbers and nothing else.
8. **Code check** when the brief asks for one: `run_unity_checks` or `check_beam`, or
   `fers check model.json`. Undecided (`verdict.checks`, exit 5) is not a pass.
9. **Calculation note**: what was asked, the three lists, the model, the results, the code
   check, the independent check, and what the engineer must confirm before use.

| Exit | Meaning |
|---|---|
| 0 | done; `check`: every check passes |
| 2 | bad input; the message names the field |
| 3 | licence: a key or solve token was refused, or the licence check timed out |
| 4 | solved, but **do not use the numbers**: solver errors (a mechanism is `singular_model`, a lost load `reactions_miss_load`), not converged, or recorded failures. Fix the model; never report them. |
| 5 | `check`: nothing decided (an Indeterminate check, unsolved combinations, no checks). Not a pass. |
| 6 | `check`: a check fails (utilization above 1) |

In Python `run_analysis()` warns (`SolveWarning`) when a solve says so, and the same
facts sit on each result set: `errors_and_warnings.errors` must be empty and
`solver_diagnostics.converged` true before you use its numbers.

## Conventions that change answers

- Units are SI (m, N, Pa, kg) unless the model's `unit_settings` say otherwise. In SI a
  load of 10 kN/m is `10_000.0`.
- Global Y is up; gravity acts along -Y.
- A section's `i_z` is its strong axis: Eurocode tables' I_y is FERS `i_z`.
- A member result's `start_node_forces`, `end_node_forces`, `maximums` and `minimums` are
  in the global frame. `local_start_forces`, `local_end_forces`, `local_maximums`,
  `local_minimums`, `section_forces` and `internal_force_series` are member-local, with
  `mz` the strong-axis moment (no `node` in the local names). Read a frame's moments from
  the local ones: outside the XY plane the global `mz` is not the bending moment (a frame in
  the YZ plane reads 0 there).
- A member's axial force is `N_start`/`N_end` on its result (`N_max`/`N_min` along it),
  tension positive. Its local `fx` is the force on the member: a strut has positive `fx`
  at its start and in the envelopes, negative at its end.
- `rotation_angle` on a member is in degrees. A column in a frame in the XY plane needs
  `rotation_angle=90` to bend about its strong axis in that plane; at 0 it bends about
  its weak axis.
- `NodalSupport()` is fixed in every direction; `"Free"` releases a direction; a number is
  a spring stiffness in the model's units (SI: N/m, or N·m/rad for rotations).
- A load's `direction` multiplies its magnitude: give a unit vector.
- A combination needs `limit_state` ("ULS", "SLS"): a check scoped to a limit state
  selects only combinations that carry it. An ASCE 7 §2.4 (ASD) combination also carries
  `design_basis="AllowableStress"`: only an AISC 360 check in ASD reads it, and the
  Eurocode checks skip it.
- Self-weight reaches a combination only through its load case: create the permanent
  loads' case with `model.create_load_case("G", self_weight=True)` and factor G.
  `enable_self_weight` alone puts the self-weight in a case no combination includes, and
  `run_analysis`, `fers check` and `fers validate` refuse that model.
- A plate, slab, deck or board divides its load over the members under it by its own
  stiffness: in one piece over three beams the middle one takes 1.25 bays, not 1. A
  `SurfaceLoad` on members gives 1, and 1.25 with `continuous=True` (`continuous` in the
  model). `reference/routine.md`, step 3, has the division.
- A temperature load gives force only where the structure is held back; one that can grow
  freely reads zero, and that is right. Every material it reaches needs `thermal_expansion`
  (steel 0.000012 per °C; the library materials have it). `generate_asce7_combinations`
  leaves its case out: ASCE 7 leaves that factor to the engineer.
- A model built by hand solves second-order (`AnalysisOrder.NONLINEAR`) unless you set
  `AnalysisOrder.LINEAR`; the builders (`create_beam`, `check_beam`, `check_strut`) set
  LINEAR. Compare with a first-order hand calculation only on a LINEAR solve.
- Shear deformation is included for any section with a shear area, every catalogue
  section among them: a deflection comes out a little above 5wL⁴/384EI, and a
  continuous beam's support moment about 1 % below the three-moment value, more for a
  short or deep member. Textbook formulas leave it out; to compare with one, set
  `model.settings.analysis_options.include_shear_deformation = False`.
- An EC3 check takes each member set's length as its buckling length (factor 1.0, both
  ends held); in a set that is not one straight line, that of the straight run through
  each member, up to where another member comes in. A sway frame's columns need
  `effective_length_factor_y`/`_z` on their member set, or the column check is
  unconservative.
- A plane frame built in 3D must still hold its out-of-plane directions at every node:
  `model.hold_out_of_plane()` does that. Left free, a second-order solve refuses the
  frame, which can buckle sideways (`second_order_instability`), and any out-of-plane
  load makes it a mechanism (`singular_model`); both are exit 4. Not for a beam from
  `create_beam` or `check_beam`, unless a deck holds it: it bends and buckles sideways,
  and holding it hides that (an L 100x75x10 reads 0.99 for 1.13).

## Reading results

Load cases and combinations are keyed by name, nodes and members by id as a string:
`model.resultsbundle.loadcombinations["ULS"].displacement_nodes["5"].dy`,
`.reaction_nodes["1"].nodal_forces.fy`, `.member_results["4"].local_minimums.mz`.
A one-member beam has nodes only at its ends: read its sag from
`member_results[id].member_displacement_peak` after setting
`analysis_options.include_member_deflected_shape = True`. Signs and axes:
https://ferscloud.com/conventions. A large model writes hundreds of megabytes; ask for a
selection with `ResultRequest` (https://github.com/Jeroen124/FERS_core/blob/main/docs/results.md).
