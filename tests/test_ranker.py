from datetime import date, timedelta

import pytest
from conftest import complaint, recall

from faultline.db import as_of
from faultline.detectors import SIGNALS, Cluster, active_clusters
from faultline.ingest import load
from faultline.ranker import train, training_days
from faultline.replay import Observation, Outcome

DAY = date(2020, 6, 1)


def cluster(i, fires):
    signals = dict.fromkeys(SIGNALS, 5.0) | {"fires": float(fires)}
    return Cluster(
        "ACME", f"CAR{i}", "ENGINE", frozenset({2019}), 5, 5, signals=tuple(signals.values())
    )


def test_ranker_learns_which_clusters_led_to_recalls():
    clusters = [cluster(i, fires=i % 2 * 4) for i in range(400)]
    outcomes = [
        Outcome(str(i), DAY + timedelta(days=60), {c.key: frozenset({2019})}, 5)
        for i, c in enumerate(clusters)
        if i % 2
    ]
    ranker = train([Observation(DAY, clusters)], outcomes)
    best, worst = ranker([cluster(900, fires=0), cluster(901, fires=4)], DAY)
    assert (best.model, worst.model) == ("CAR901", "CAR900")
    assert best.score > 0.9 > 0.1 > worst.score
    assert ranker([], DAY) == []


def test_training_stops_one_horizon_before_the_replay():
    days = training_days(date(2017, 1, 2), date(2021, 1, 4), 365)
    assert days[-1] + timedelta(days=365) <= date(2021, 1, 4)
    with pytest.raises(ValueError, match="horizon"):
        training_days(date(2020, 6, 1), date(2021, 1, 4), 365)


def test_signals_use_only_what_was_public(conn, snapshot):
    rows = [complaint(i, DAY - timedelta(days=5 + i), year=2019) for i in range(4)]
    rows += [complaint(10 + i, DAY + timedelta(days=i)) for i in range(9)]
    recalls = [
        recall(1, DAY - timedelta(days=400), campaign="OLD"),
        recall(2, DAY + timedelta(days=9), campaign="NEW"),
    ]
    load(conn, snapshot(rows, recalls))
    with as_of(conn, DAY) as cur:
        (found,) = active_clusters(cur, DAY)
    signals = dict(zip(SIGNALS, found.signals, strict=True))
    assert signals["recent"] == signals["severe"] == signals["age_to_2"] == 4
    assert signals["median_age"] == 1
    assert signals["vehicle_system_recalls"] == signals["make_recalls"] == 1
