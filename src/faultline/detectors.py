"""Baseline detectors. An agent has to beat these to justify its cost.

A detector gets an as-of cursor and returns clusters ranked by suspicion. It never sees raw data.
"""

import math
import random
from collections.abc import Callable
from dataclasses import dataclass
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

    @property
    def key(self) -> tuple[str, str, str]:
        return self.make, self.model, self.component


Detector = Callable[[list[Cluster], date], list[Cluster]]


def active_clusters(cur: psycopg.Cursor, day: date) -> list[Cluster]:
    """Every vehicle and system with recent complaints, split into recent and history counts."""
    recent = day - timedelta(days=RECENT_DAYS)
    history = recent - timedelta(days=HISTORY_DAYS)
    cur.execute(
        """
        SELECT make, model, component,
               array_agg(DISTINCT model_year) FILTER (WHERE known_from > %(recent)s),
               count(DISTINCT odi_number) FILTER (WHERE known_from > %(recent)s),
               count(DISTINCT odi_number) FILTER (WHERE known_from <= %(recent)s)
        FROM asof.complaints
        WHERE known_from > %(history)s AND component <> ALL(%(unspecific)s)
        GROUP BY make, model, component
        HAVING count(DISTINCT odi_number) FILTER (WHERE known_from > %(recent)s) >= %(minimum)s
        ORDER BY make, model, component
        """,
        {
            "recent": recent,
            "history": history,
            "unspecific": list(UNSPECIFIC),
            "minimum": MIN_RECENT,
        },
    )
    return [Cluster(a, b, c, frozenset(y), r, h) for a, b, c, y, r, h in cur]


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
    scored = [
        Cluster(c.make, c.model, c.component, c.model_years, c.recent, c.history, score(c))
        for c in clusters
    ]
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
