import os

import fers_calculations
import pytest


@pytest.fixture
def pro(monkeypatch):
    """For a mesh over Free's 100 plate elements: solves with FERS_API_KEY, and skips without one."""
    key = os.environ.get("FERS_API_KEY")
    if not key:
        pytest.skip("over 100 plate elements: needs FERS_API_KEY of a Pro account")
    solve = fers_calculations.calculate_from_json
    monkeypatch.setattr(
        fers_calculations,
        "calculate_from_json",
        lambda text, **options: solve(text, **{**options, "api_key": key}),
    )
