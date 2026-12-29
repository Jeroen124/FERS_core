# A frame designed in Claude's 3D Builds

3D Builds draws the object. FERS calculates the frame in it: the forces in every bar, the
reactions, buckling, and a steel or timber check. Use it when the design is made of bars that
carry load together (a workbench, a rack, a shed, a pergola, a machine frame) and the
question is whether it holds, how far it bends, or which size it needs.

Do not use it for one printed, milled or cast part, for a joint or a weld by itself, or for
tipping over: a bar model has none of these. Say so, and leave them to another check.

## From the design to the model

**By numbers.** This always works, and it is the better way for boards, for timber laid on
timber, and for a design with few bars.

- Read the lengths, places and sections from the design's own files, not from a picture.
- One bar is one member on its **centre line**. A rail between two posts runs to the posts'
  centre lines: its member is half a post longer at each end than the piece that is cut.
- 3D Builds has Z up and millimetres. FERS has Y up and metres: `[x, y, z]` in mm becomes
  `[x, z, -y] / 1000`. A design with `"up": "y"` keeps its axes.
- Name sections as `list_sections` spells them, or give a rectangle its own size with
  `create_section`. Give the material the design names: timber left as steel is about
  nineteen times too heavy and nineteen times too stiff.
- A shelf or worktop is a load on the bars under it, unless it is itself what bends: then it
  is a member of its own, a flat rectangle.
- A spread load divides over the rails as the board carries it. In one piece over three rails
  at equal distances, the middle rail takes 5/8 and each end rail 3/16, not 1/2 and 1/4: those
  are for a board cut over the middle rail. Where the board can also rest on the long rails,
  calculate that way too and report the worse of the two.

**By STEP file.** With `import_step`, if the tool is there: export the design as STEP and pass
the file. Straight bars of one section come in as members. Then read the answer before you
solve:

- `assumed.up_axis` and `assumed.height_m`: is the frame as tall as the design? If not, import
  again with the other `up_axis`.
- `assumed.material_grades` and the notes on material: what stands in for a material FERS
  does not have.
- `left_out`: plates, bolts and short parts are normal there. A shelf board in that list was
  not calculated; a rigid link may stand where it was. Build that design by numbers.
- `round_bars: true` takes solid rods in as members (tie rods).
- `welded: false` joins timber that lies on timber, such as rafters on a beam.
- The file has no loads and no code check. The model comes in with self weight and with
  combinations of self weight alone: add the other loads, a ULS and an SLS combination that
  hold them, and a check with `add_unity_check`.

## What the drawing does not say

Ask, or put it in the list of assumptions with a reason:

- **The loads**, and where they act: spread, or on one spot. Include a sideways push. A frame
  that carries 300 kg straight down can still fall over sideways.
- **The joints.** Welded corners are rigid. A corner with one bolt or a few screws turns: put
  a hinge there. If the frame is then a mechanism, that is the answer: it needs a brace.
- **The feet.** Standing on a floor, a foot is `pinned`, never `fixed`, unless it is bolted
  down with a base plate made for it.

## Back to the design

When a bar fails or bends too far, choose the next size from `list_sections`, one that can be
bought. Solve again before you change the design, then change that size in the design and
check that the parts still fit. The design and the model must have the same sizes when you
report.

## What to report

The bar that governs and its utilization, the largest deflection, the loads and joints you
assumed, and what was not checked: the welds, bolts and screws, tipping, impact and the
single parts. A check that passes is a calculation of a model, so never write that the object
is safe. Anything that carries people, or hangs above them, needs a qualified engineer
before it is used.
