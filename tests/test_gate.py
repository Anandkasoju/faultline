import json

import pytest

from faultline.gate import LIMITS, check, save

BASELINE = {name: 0.5 for name in LIMITS}


@pytest.mark.parametrize(
    ("change", "passed", "word"),
    [(0, True, "ok"), (-0.01, True, "ok"), (-0.02, False, "fell"), (0.05, False, "leaked")],
)
def test_limits(change, passed, word):
    table, result = check(BASELINE, BASELINE | {"ranker precision": 0.5 + change})
    assert result is passed
    assert word in table.splitlines()[2]


def test_saved_baseline_passes(tmp_path):
    save(tmp_path / "b.json", BASELINE)
    assert check(json.loads((tmp_path / "b.json").read_text()), BASELINE)[1]
