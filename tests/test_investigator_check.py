from datetime import date

import pytest

from faultline.detectors import Cluster
from faultline.investigator import CaseFile, Claim
from faultline.investigator_check import Labelled, as_row, auc, auc_interval, read, report

DAY = date(2022, 1, 3)


def test_auc():
    assert auc([3, 2, 1], [True, False, False]) == 1
    assert auc([1, 1], [True, False]) == 0.5
    assert auc([1, 2], [True, False]) == 0
    low, high = auc_interval([5, 1, 4, 2, 3, 3], [True, True, False, False, True, False])
    assert 0 <= low < 0.5 < high <= 1


def test_reads_labels(tmp_path):
    path = tmp_path / "labels.csv"
    path.write_text(
        "alert_day,make,model,component,ranker_score,recalled,same_defect\n"
        "2022-01-03,ACME,ROADSTER,ENGINE,0.25,1,0\n"
    )
    assert read(path) == [Labelled(DAY, ("ACME", "ROADSTER", "ENGINE"), 0.25, True, False)]


@pytest.mark.parametrize("unusable", [0, 1])
def test_report_leaves_out_unusable_cases(unusable):
    cluster = Cluster("ACME", "ROADSTER", "ENGINE", frozenset({2020}), 3, 0)
    claim = Claim("Stalls", "complaint", "1", "it stalled again")
    good = CaseFile(DAY, cluster, verdict="escalate", chance=80, claims=[claim])
    weak = CaseFile(DAY, cluster, verdict="dismiss", chance=5, rejected=["no quote"])
    none = [CaseFile(DAY, cluster)] * unusable
    alerts = [Labelled(DAY, cluster.key, s, s < 0.5, False) for s in (0.1, 0.9)]
    alerts += [Labelled(DAY, cluster.key, 0.5, True, True)] * unusable
    text = report(alerts, [as_row(c) for c in (good, weak, *none)])
    assert f"2 of {2 + unusable} alerts" in text
    assert "| escalate | 1 | 1 | 0 |" in text
    assert "| recalled | 1.00 (1.00 to 1.00) | 0.00 (0.00 to 0.00) |" in text
    assert "1 claims kept, 1 removed" in text
