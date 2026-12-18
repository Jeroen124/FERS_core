"""Which members count as vertical when their local axes are built. The engine
(member.rs) takes global Z as the reference within ~0.81 deg of global Y; the
package must agree, or its plots draw a slightly leaning column's section and
moment diagram a quarter turn from what was calculated.
"""

import numpy as np
import pytest

from fers_core import Material, Member, Node
from fers_core.members.section import Section

STEEL = Material(name="S355", e_mod=210e9, g_mod=81e9, density=7850.0, yield_stress=355e6)
SECTION = Section(name="column", material=STEEL, i_y=1e-5, i_z=1e-5, j=1e-6, area=1e-3)


def column_to(x: float, y: float) -> Member:
    return Member(start_node=Node(0.0, 0.0, 0.0), end_node=Node(x, y, 0.0), section=SECTION)


@pytest.mark.parametrize("lean_x", [0.0, 0.03, -0.03])
def test_a_column_leaning_under_0_81_deg_is_vertical(lean_x):
    column = column_to(lean_x, 4.0)
    local_x, _, local_z = column.local_coordinate_system()
    expected_z = np.cross(local_x, [0.0, 0.0, 1.0])
    expected_z /= np.linalg.norm(expected_z)
    np.testing.assert_allclose(local_z, expected_z, atol=1e-12)


def test_a_column_leaning_over_0_81_deg_uses_global_y():
    # 0.1 m over 4 m is 1.4 deg: no longer vertical, the reference stays global Y.
    column = column_to(0.1, 4.0)
    local_x, _, local_z = column.local_coordinate_system()
    expected_z = np.cross(local_x, [0.0, 1.0, 0.0])
    expected_z /= np.linalg.norm(expected_z)
    np.testing.assert_allclose(local_z, expected_z, atol=1e-12)
