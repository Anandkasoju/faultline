"""Baseline detectors. An agent has to beat these to justify its cost.

A detector gets an as-of cursor and returns clusters ranked by suspicion. It never sees raw data.
"""

import math
import random
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import date, timedelta

import psycopg

from .components import UNSPECIFIC

RECENT_DAYS = 90
HISTORY_DAYS = 730
MIN_RECENT = 3


@dataclass(frozen=True)
class Cluster:
    make: str
    model: str
    component: str
    model_years: frozenset[int]
    recent: int
    history: int
    score: float = 0.0
    signals: tuple[float, ...] = ()  # in the order of SIGNALS, used by the ranker

    @property
    def key(self) -> tuple[str, str, str]:
        return self.make, self.model, self.component


Detector = Callable[[list[Cluster], date], list[Cluster]]

SIGNALS = (
    "recent", "history", "last_30_days", "severe", "fires", "severe_history",
    "median_age", "newest_age", "age_to_2", "age_to_5", "model_year_count",
    "vehicle_recent", "vehicle_history",
    "vehicle_recalls", "vehicle_system_recalls", "make_recalls", "system_recalls",
)  # fmt: skip


def active_clusters(cur: psycopg.Cursor, day: date) -> list[Cluster]:
    """Every vehicle and system with recent complaints, and what was known about each."""
    recalls = _recall_history(cur, day)
    recent = day - timedelta(days=RECENT_DAYS)
    cur.execute(
        """
        WITH complaint AS (
            SELECT odi_number, make, model, component,
                   min(model_year) AS model_year,
                   min(known_from) AS known_from,
                   bool_or(crash OR fire OR injured > 0 OR deaths > 0) AS severe,
                   bool_or(fire) AS fire
            FROM asof.complaints
            WHERE known_from > %(history)s AND component <> ALL(%(unspecific)s)
              AND NOT cites_recall
            GROUP BY odi_number, make, model, component
        ), dated AS (
            SELECT *, known_from > %(recent)s AS recent,
                   CASE WHEN model_year < 9999 THEN %(year)s - model_year END AS age
            FROM complaint
        ), cluster AS (
            SELECT make, model, component,
                   array_agg(DISTINCT model_year) FILTER (WHERE recent) AS years,
                   count(*) FILTER (WHERE recent) AS n,
                   count(*) FILTER (WHERE NOT recent) AS history,
                   count(*) FILTER (WHERE known_from > %(month)s) AS last_30_days,
                   count(*) FILTER (WHERE recent AND severe) AS severe,
                   count(*) FILTER (WHERE recent AND fire) AS fires,
                   count(*) FILTER (WHERE NOT recent AND severe) AS severe_history,
                   percentile_cont(0.5) WITHIN GROUP (ORDER BY age) FILTER (WHERE recent),
                   min(age) FILTER (WHERE recent),
                   count(*) FILTER (WHERE recent AND age <= 2),
                   count(*) FILTER (WHERE recent AND age <= 5),
                   count(DISTINCT model_year) FILTER (WHERE recent),
                   sum(count(*) FILTER (WHERE recent)) OVER vehicle,
                   sum(count(*) FILTER (WHERE NOT recent)) OVER vehicle
            FROM dated GROUP BY make, model, component
            WINDOW vehicle AS (PARTITION BY make, model)
        )
        SELECT * FROM cluster WHERE n >= %(minimum)s ORDER BY make, model, component
        """,
        {
            "recent": recent,
            "month": day - timedelta(days=30),
            "history": recent - timedelta(days=HISTORY_DAYS),
            "year": day.year,
            "unspecific": list(UNSPECIFIC),
            "minimum": MIN_RECENT,
        },
    )
    clusters = []
    for make, model, component, years, n, history, *rest in cur:
        past = (
            recalls[make, model],
            recalls[make, model, component],
            recalls[make],
            recalls[None, component],
        )
        signals = tuple(math.nan if v is None else float(v) for v in (n, history, *rest, *past))
        clusters.append(
            Cluster(make, model, component, frozenset(years), n, history, signals=signals)
        )
    return clusters


def _recall_history(cur: psycopg.Cursor, day: date) -> Counter:
    """Distinct campaigns in the last three years, by vehicle, system and make."""
    cur.execute(
        "SELECT DISTINCT campaign, make, model, component FROM asof.recalls "
        "WHERE received_date > %s",
        (day - timedelta(days=3 * 365),),
    )
    groups = set()
    for campaign, make, model, component in cur:
        for group in (make, (make, model), (make, model, component), (None, component)):
            groups.add((campaign, group))
    return Counter(group for _, group in groups)


def poisson_tail(k: int, mean: float) -> float:
    """-log10 P(X >= k) for a Poisson variable, stable for very small probabilities."""
    if k <= mean:
        below = sum(math.exp(i * math.log(mean) - mean - math.lgamma(i + 1)) for i in range(k))
        return -math.log10(max(1 - below, 1e-300))
    term = total = 1.0
    i = k
    while term > 1e-12 * total:
        i += 1
        term *= mean / i
        total += term
    log_first = k * math.log(mean) - mean - math.lgamma(k + 1)
    return -(log_first + math.log(total)) / math.log(10)


def _ranked(clusters: list[Cluster], score: Callable[[Cluster], float]) -> list[Cluster]:
    scored = [replace(c, score=score(c)) for c in clusters]
    return sorted(scored, key=lambda c: (-c.score, c.key))


def chance(clusters: list[Cluster], day: date) -> list[Cluster]:
    """Random order. Shows how often an alert looks right by luck."""
    rng = random.Random(day.toordinal())
    return _ranked(clusters, lambda _: rng.random())


def count(clusters: list[Cluster], day: date) -> list[Cluster]:
    """Most complaints in the last 90 days."""
    return _ranked(clusters, lambda c: c.recent)


def surge(clusters: list[Cluster], day: date) -> list[Cluster]:
    """Most surprising rise over the cluster's own two-year rate."""

    def score(c: Cluster) -> float:
        # Half a complaint of prior history keeps brand-new clusters finite.
        expected = (c.history + 0.5) * RECENT_DAYS / HISTORY_DAYS
        return poisson_tail(c.recent, expected)

    return _ranked(clusters, score)


DETECTORS: dict[str, Detector] = {"chance": chance, "count": count, "surge": surge}
