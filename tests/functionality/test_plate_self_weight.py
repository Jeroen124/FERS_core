import pytest

from fers_core import FERS, AnalysisOrder, Material, Node, NodalSupport, Plate

LENGTH, WIDTH, THICKNESS, DENSITY = 3.0, 0.5, 0.05, 2500.0


def test_self_weight_takes_the_plates():
    """A cantilevered strip in the XZ plane: its weight at the root, and w·L/2·L of moment."""
    model = FERS()
    model.settings.analysis_options.order = AnalysisOrder.LINEAR
    concrete = Material(name="C30/37", e_mod=33e9, g_mod=13.75e9, density=DENSITY, yield_stress=30e6)
    fixed = NodalSupport()
    nx = 12
    rows = [
        [Node(X=LENGTH * i / nx, Y=0.0, Z=z, nodal_support=fixed if i == 0 else None) for i in range(nx + 1)]
        for z in (0.0, WIDTH)
    ]
    near, far = rows
    for i in range(nx):
        model.add_plate(
            Plate(nodes=[near[i], near[i + 1], far[i + 1], far[i]], material=concrete, thickness=THICKNESS)
        )
    dead = model.create_load_case("G", self_weight=True)
    imposed = model.create_load_case("Q")
    model.create_load_combination("ULS", {dead: 1.35, imposed: 1.5}, limit_state="ULS")
    model.run_analysis()

    weight = DENSITY * THICKNESS * 9.81 * LENGTH * WIDTH
    bundle = model.resultsbundle

    def root(results, component):
        return sum(getattr(r.nodal_forces, component) for r in results.reaction_nodes.values())

    assert root(bundle.loadcases["G"], "fy") == pytest.approx(weight, rel=1e-6)
    assert abs(root(bundle.loadcases["G"], "mz")) == pytest.approx(weight * LENGTH / 2, rel=1e-6)
    assert root(bundle.loadcases["Q"], "fy") == pytest.approx(0.0, abs=1e-6)
    assert root(bundle.loadcombinations["ULS"], "fy") == pytest.approx(1.35 * weight, rel=1e-6)
