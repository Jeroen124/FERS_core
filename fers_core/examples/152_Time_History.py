"""
152 - Time History with Artificial Accelerograms (EN 1998-1)
============================================================

The portal frame of example 151, shaken along its span by seven artificial
accelerograms that follow the elastic spectrum of the site. The solver follows
the frame in time; with seven ground motions EN 1998-1 §4.3.3.4.3(3) takes the
mean of their peaks.

Cross-check:  the frame sways as one storey, so the mean base shear is close to
              that of the spectrum the accelerograms follow (q = 1):

                  F_b ≈ S_e(T₁) · (m_roof + m_columns / 2)

              One accelerogram alone scatters about it.
"""

from fers_core import (
    FERS,
    DistributedLoad,
    GroundMotion,
    Material,
    Member,
    MemberSet,
    NodalSupport,
    Node,
    Section,
    SeismicAnalysisSettings,
)
from fers_core.supports.supportcondition import SupportCondition

# Parameters
SPAN = 6.0  # [m]
HEIGHT = 4.0  # [m]
ROOF_WEIGHT = 3500.0  # beam + cladding self-weight [N/m], gravity included
FINISHES = 2000.0  # permanent roof finishes [N/m]

# EN 1998-1 Type 1 spectrum, ground type C: S = 1.15, T_B = 0.2 s, T_C = 0.6 s,
# T_D = 2.0 s. The response is elastic, so q = 1.
AG = 2.0  # design ground acceleration [m/s²]

steel = Material(name="S355", e_mod=210e9, g_mod=81e9, density=7850.0, yield_stress=355e6)
heb200 = Section.from_name("HEB200", steel)
ipe300 = Section.from_name("IPE300", steel)

# Model: two fixed-base columns and a roof beam in the X-Y plane, held out of plane
model = FERS()
braced = NodalSupport(
    displacement_conditions={"X": SupportCondition.free(), "Y": SupportCondition.free()},
    rotation_conditions={"Z": SupportCondition.free()},
)
left_base = Node(0.0, 0.0, 0.0, nodal_support=NodalSupport())
right_base = Node(SPAN, 0.0, 0.0, nodal_support=NodalSupport())
left_top = Node(0.0, HEIGHT, 0.0, nodal_support=braced)
right_top = Node(SPAN, HEIGHT, 0.0, nodal_support=braced)
roof_nodes = [left_top] + [Node(SPAN * i / 4, HEIGHT, 0.0) for i in range(1, 4)] + [right_top]
roof = [Member(a, b, section=ipe300, weight_override=ROOF_WEIGHT) for a, b in zip(roof_nodes, roof_nodes[1:])]
columns = [
    Member(left_base, left_top, section=heb200, rotation_angle=90.0),
    Member(right_base, right_top, section=heb200, rotation_angle=90.0),
]
model.add_member_set(MemberSet(members=columns + roof))

finishes = model.create_load_case("Roof finishes")
for member in roof:
    DistributedLoad(member=member, load_case=finishes, magnitude=FINISHES, direction=(0.0, -1.0, 0.0))

spectrum = SeismicAnalysisSettings.eurocode_spectrum(ag=AG, ground_type="C", spectrum_type="TYPE1", q=1.0)
model.add_time_history_analysis(
    GroundMotion.from_spectrum(spectrum, count=7, directions=["X"]),
    combination="MEAN",
    mass_sources=[(finishes, 1.0)],
    history_nodes=[left_top],
)
model.run_analysis()

# Results
history = model.resultsbundle.time_history
x = history["directions"][0]
print("=" * 72)
print(f"Sway period {x['sway_period']:.3f} s, {x['total_seismic_mass']:.0f} kg, damping 5 %")
print(f"  {'ground motion':<16}  {'peak ground [m/s²]':>18}  {'base shear [kN]':>15}  {'at [s]':>6}")
for run in history["runs"]:
    along = run["directions"][0]
    print(
        f"  {run['name']:<16}  {along['peak_ground_acceleration']:18.2f}"
        f"  {along['base_shear'] / 1000:15.2f}  {along['time']:6.2f}"
    )

# Hand check: S_e(T) for T_B <= T <= T_D (EN 1998-1 (3.3), (3.4)).
G = 9.81
roof_mass = (ROOF_WEIGHT + FINISHES) * SPAN / G
column_mass = 2 * HEIGHT * heb200.area * steel.density
s, t_c = 1.15, 0.6
s_e = AG * s * 2.5 * min(1.0, t_c / x["sway_period"])
print("=" * 72)
print(f"Base shear, mean of the seven      {x['base_shear'] / 1000:7.2f} kN")
print(f"  S_e(T1) x (roof + columns / 2)   {s_e * (roof_mass + column_mass / 2) / 1000:7.2f} kN")

foot = str(left_base.id)
most, least = (history[side]["reaction_nodes"][foot]["nodal_forces"]["mz"] for side in ("maximum", "minimum"))
print(f"Moment in the left foot            {least / 1000:7.2f} to {most / 1000:.2f} kNm")
top = history["runs"][0]["nodes"][0]
print(f"The roof feels                     {top['peak_acceleration'][0]:7.2f} m/s² in ground motion 1")
print("=" * 72)
