from datetime import date, timedelta

import pytest
from conftest import complaint, recall

from faultline.detectors import DETECTORS, Cluster, poisson_tail
from faultline.ingest import load
from faultline.replay import (
    Alert,
    Outcome,
    load_outcomes,
    matches,
    observe,
    precision_gain,
    run,
    score,
    weeks,
)

START, END = date(2022, 1, 3), date(2024, 12, 30)
KEY = ("ACME", "ROADSTER", "ENGINE")


def alert(day, years=(2020,), key=KEY):
    return Alert(day, Cluster(*key, frozenset(years), 5, 0))


def outcome(received, years=(2020,), prior=10, campaign="A"):
    return Outcome(campaign, received, {KEY: frozenset(years)}, prior)


def world():
    """One system surges before its recall. Another gets steady complaints and no recall."""
    recalled = date(2024, 1, 10)
    rows = [complaint(i, recalled - timedelta(days=100 - 5 * i)) for i in range(15)]
    rows += [
        complaint(1000 + i, date(2020, 1, 1) + timedelta(days=9 * i), "STEERING", model="SEDAN")
        for i in range(200)
    ]
    return rows, [recall(1, recalled)]


def replay(conn, end, budget=10):
    seen = [observe(conn, day) for day in weeks(START, end)]
    return {name: run(seen, detector, budget) for name, detector in DETECTORS.items()}


def test_surge_finds_the_defect_before_the_recall(conn, snapshot):
    load(conn, snapshot(*world()))
    alerts = replay(conn, END, budget=1)["surge"]
    report = score("surge", alerts, load_outcomes(conn, START, END, 365), START, END)
    assert (report.recalls, report.recalls_caught, report.detectable_caught) == (1, 1, 1)
    assert 0 < report.median_lead_days <= 100


def test_future_records_cannot_change_past_alerts(conn, snapshot):
    """The leak test: rewriting everything after a date must not move any earlier alert."""
    rows, recalls = world()
    cutoff = date(2023, 11, 20)
    load(conn, snapshot(rows, recalls))
    before = replay(conn, cutoff)
    future = [complaint(9000 + i, cutoff + timedelta(days=1 + i)) for i in range(300)]
    load(conn, snapshot(rows + future, [recall(7, cutoff + timedelta(days=1))]))
    assert replay(conn, cutoff) == before
    assert any(before.values())


def test_match_rules():
    day = date(2023, 1, 1)
    assert matches(alert(day), outcome(day + timedelta(days=365)), 365)
    assert not matches(alert(day), outcome(day + timedelta(days=366)), 365)
    assert not matches(alert(day), outcome(day), 365), "same-day alerts are not early"
    assert not matches(alert(day, years=(2015,)), outcome(day + timedelta(days=9)), 365)
    assert matches(alert(day, years=(9999,)), outcome(day + timedelta(days=9)), 365)


def test_alerts_too_recent_to_judge_do_not_count_as_wrong():
    alerts = [alert(date(2023, 1, 1)), alert(END - timedelta(days=5))]
    report = score("x", alerts, [outcome(date(2023, 6, 1))], START, END)
    assert (report.alerts, report.scored_alerts, report.precision) == (2, 1, 1.0)


def test_recalls_without_warning_are_reported_separately():
    outcomes = [outcome(date(2024, 1, 1)), outcome(date(2024, 1, 1), prior=0, campaign="B")]
    report = score("x", [], outcomes, START, END)
    assert (report.recalls, report.detectable) == (2, 1)


def test_window_shorter_than_horizon_is_refused():
    with pytest.raises(ValueError, match="longer"):
        score("x", [], [], START, START + timedelta(days=100))


def test_poisson_tail_known_values():
    assert poisson_tail(1, 1.0) == pytest.approx(0.19920, abs=1e-4)  # P = 1 - 1/e
    assert poisson_tail(3, 1.0) == pytest.approx(1.09521, abs=1e-4)  # P = 0.0803014
    assert poisson_tail(500, 1.0) > 1000


def test_precision_gain_separates_a_clear_winner_from_a_tie():
    days = weeks(START, date(2022, 12, 26))
    outcomes = [outcome(date(2023, 1, 1))]
    right = score("right", [alert(d) for d in days], outcomes, START, END)
    wrong = score(
        "wrong", [alert(d, key=("ACME", "SEDAN", "TIRES")) for d in days], outcomes, START, END
    )
    low, high = precision_gain(right, wrong)
    assert low > 0.9 and high <= 1
    assert precision_gain(right, right) == (0, 0)
