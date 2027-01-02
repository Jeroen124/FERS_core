# The routine in full

The nine steps of `SKILL.md`, with what each one needs, and the layout of the calculation
note. In a measured batch of agent sessions FERS gave no wrong number: every wrong answer
was the agent replacing FERS's number with its own, misreading it, or not asking for it.
Steps 2, 6 and 7 are there for that.

## 1. Say back

One or two sentences: the structure, what must be found, the design code that applies. A
user who reads "a 6 m beam, deflection at midspan, EN 1993" can correct you before you build.

## 2. Three lists

- **Read**: every value taken from the user's words or a drawing: spans, levels, sections,
  supports, hinges, loads.
- **Assumed**: every value you chose yourself, each with its reason: a steel grade nobody
  named, a support read as pinned, a load factor.
- **Not found**: what the calculation needs and nobody gave.

Ask for what is not found when the answer hangs on it. If you cannot ask, move it to Assumed
and say with the result how far another choice would move it.

From a drawing, lengths come from written dimensions and levels only. Never scale one off
the picture, not even at the scale in the title block: a sheet without dimensions gives no
length to calculate with. The same holds for a support nobody drew and a load nobody gave.
A result that hangs on such a value is not reliable: say that with the number, name the
value, and do not call the calculation checked.

## 3. Model

Section names as `list_sections` (or the catalogue in Python) spells them, field names from
`get_schema` or `reference/api.md`, never guessed. Every load case that must count sits in a
load combination, and every combination carries its `limit_state`.

**A plate, slab, deck or board on members** hands its load to them by its own stiffness. How it
divides is an assumption, so write it in that list. For a uniform load q on equal bays s:

| The plate | Load per metre on the members |
|---|---|
| Spans one way, cut or hinged over each member | half a bay from each side: qs inside, qs/2 at the edges |
| Spans one way, in one piece over 3 members | 0.375, **1.25**, 0.375 times qs |
| ... over 4 | 0.4, **1.1**, 1.1, 0.4 |
| ... over 5 | 0.39, **1.14**, 0.93, 1.14, 0.39 |
| Rests on members along all four edges, sides within 2 : 1 | lines at 45° from the corners: a triangle on each short side, a trapezium on each long one |

- Sheeting and planks span one way. A sheet or a slab spans to every member it rests on.
- The factors are for members that hardly sag and turn with the plate. One that sags sheds load
  to the others; members that cannot turn clamp the plate, and the first row holds again.
- A `SurfaceLoad` on members divides by the first row. With `continuous=True` it divides as a
  plate in one piece does, for any bays and overhangs: the plate ends where the load's polygon
  ends. Its `distribution_direction` is the direction of the members that take the load.
- That plate lies loose: beside a bay much wider than its own it comes off a member, and the
  warning `surface_load_plate_comes_off` names it. A plate that is fixed there, as every one
  under suction is, loads the members near it more: model it.
- Where the answer hangs on it, model the plate: a grid of `Plate`s that share their nodes with
  the members (`reference/api.md`, the supported slab). Otherwise calculate each division that
  could be true and report the worst.

## 4. Validate

Fix every error, and every warning about an unknown field: the solver skips a field it does
not know and uses a default, so the model it solves is not the one you meant.

## 5. Solve

Where the solve runs on the user's computer (the hosted connector), `get_results` returns
the numbers once their browser has solved the model.

## 6. Stop at the verdict

| Route | The solve may be used | It may not |
|---|---|---|
| MCP tools | `verdict.usable` is true | `verdict.usable` is false; `verdict.reasons` says why and where |
| `fers` command | exit 0 | exit 4 |
| Python | no `SolveWarning`, `errors_and_warnings.errors` empty, `solver_diagnostics.converged` true | otherwise |

The reasons an MCP verdict gives: `mechanism` (nothing holds a direction), `not_converged`,
`solve_failed`, `solver_errors`, `input_not_used` (a field never reached the engine).
`load_case_alone` leaves `usable` true: a load case has no equilibrium by itself, which can
be right with supports that only take compression. Report from the combinations then, and
no number from that load case.

A stop is a result too. "This frame is a mechanism under the sideways load: the feet are
pinned and every corner is hinged" is an answer. Numbers from that solve are not.

## 7. One independent check

Do one of these yourself, without FERS:

- **Equilibrium.** Add up the loads you meant to apply in a load case. The reactions add up
  to minus that, self-weight included when it is on. With the MCP tools, `solve_model`'s
  answer has `reaction_sum` per load case and combination. In Python, add
  `reaction_nodes[...].nodal_forces` over the supports.
- **A hand formula** for one governing value:

  | Case | Moment | Deflection |
  |---|---|---|
  | Simply supported, uniform load w | wL²/8 | 5wL⁴/384EI |
  | Simply supported, point load P at midspan | PL/4 | PL³/48EI |
  | Cantilever, uniform load w | wL²/2 | wL⁴/8EI |
  | Cantilever, point load P at the tip | PL | PL³/3EI |
  | Pin-ended strut | N_cr = π²EI/L² | |

State both numbers and the difference in percent. A difference above about 5 % that
self-weight, shear deformation or second-order effects do not explain is a modelling error:
find it before you go on. The usual causes are a load in the wrong unit or direction, a
section turned about its weak axis, a support that holds more or less than meant, and a
load case that is in no combination.

The number you report stays FERS's. The hand value only checks it.

With the FERS plugin in Claude Code or Cowork, the `checker` agent does this step with fresh
eyes. Give it the brief and the numbers you are about to report. Do not give it the model or
the solver's output: it should come to the number another way.

## 8. Code check

`check_beam` for a single steel (EN 1993-1-1, or AISC 360-22 with `code`), timber or concrete beam; `add_unity_check` and
`run_unity_checks`, or `fers check`, for a model. From Python a concrete beam or column takes
`ec2_concrete_check` or `aci318_concrete_check` and the bars on its section; a slab takes the
same check and the bars on its plate surface (`PlateReinforcement`). A bolted steel joint takes an `Ec3Joint` check
(EN 1993-1-8) on the ends of the members it joins: fin plate, angle cleats, gusset, end plate or base plate, from Python
`ec3_joint_check` (`reference/joints.md`). The stresses in a part of a joint, such as a lug, come from a solid
(`reference/solids.md`). A member check says nothing of its joints. A check decides only when it reads `pass`
or `fail`. Undecided means it evaluated nothing, left members out, or a combination did not
solve: the reasons name which, and the note says the check is open.

An EC3 check, and an EC2 check of a column, takes each member set's length as its buckling length
unless you set `buckling_length_y`/`_z` or `effective_length_factor_y`/`_z` on the set. In a set
that is not one straight line it takes the straight run through each member. Write the buckling
lengths it used in the note.

## 9. Calculation note

```
Asked           the brief in one or two sentences
Read            the values taken from the brief or the drawing
Assumed         the values you chose, each with its reason
Not found       what is still missing
Model           supports, sections and grade, loads, combinations, first or second order
Results         the governing values, each with its combination and its place, in the
                units of the brief
Code check      the governing rule, its utilization, pass or fail, the buckling lengths used
Independent     both numbers and the difference
To confirm      each assumption, and what the model leaves out: connections, foundations,
                fire, fatigue, the erection stage
Model file      the model_ref, the link or the file
```

Say what governs and which general options exist: a stiffer section, a shorter buckling
length, another support. Which one to build is the engineer's decision. The engineer who
signs is responsible for the calculation, and this note is their draft.
