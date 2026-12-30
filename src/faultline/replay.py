"""Replay history one week at a time, then score the alerts against what happened next."""

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from datetime import date, timedelta
from random import Random
from statistics import median, quantiles

import psycopg

from .db import as_of
from .detectors import Cluster, Detector, active_clusters

COOLDOWN_DAYS = 365  # do not repeat an alert, or raise one for something just recalled


@dataclass(frozen=True)
class Alert:
    day: date
    cluster: Cluster


@dataclass(frozen=True)
class Outcome:
    """One recall campaign and the vehicle-system pairs it covers."""

    campaign: str
    received: date
    targets: dict[tuple[str, str, str], frozenset[int]]
    prior_complaints: int


@dataclass(frozen=True)
class Report:
    detector: str
    start: date
    end: date
    alerts: int
    scored_alerts: int  # alerts whose full horizon has passed
    correct_alerts: int
    precision: float | None
    recalls: int
    recalls_caught: int
    detectable: int  # recalls with enough earlier complaints to be findable
    detectable_caught: int
    median_lead_days: float | None
    correct_by_week: dict[date, tuple[int, int]] = field(default_factory=dict, repr=False)

    def as_dict(self) -> dict:
        values = asdict(self) | {"start": self.start.isoformat(), "end": self.end.isoformat()}
        del values["correct_by_week"]
        return values


@dataclass(frozen=True)
class Observation:
    """Everything a detector may know on one day."""

    day: date
    clusters: list[Cluster]


def weeks(start: date, end: date) -> list[date]:
    return [start + timedelta(days=d) for d in range(0, (end - start).days + 1, 7)]


def observe(conn: psycopg.Connection, day: date) -> Observation:
    """Read one day's clusters through the as-of views, minus anything just recalled."""
    with as_of(conn, day) as cur:
        clusters = active_clusters(cur, day)
        cur.execute(
            "SELECT DISTINCT make, model, component FROM asof.recalls WHERE received_date > %s",
            (day - timedelta(days=COOLDOWN_DAYS),),
        )
        recalled = set(cur.fetchall())
    return Observation(day, [c for c in clusters if c.key not in recalled])


def observe_all(
    open_connection: Callable[[], psycopg.Connection], days: list[date], workers: int = 4
) -> list[Observation]:
    """Days do not depend on each other, so read them in parallel."""

    def work(chunk: list[date]) -> list[Observation]:
        with open_connection() as conn:
            return [observe(conn, day) for day in chunk]

    with ThreadPoolExecutor(workers) as pool:
        chunks = pool.map(work, [days[i::workers] for i in range(workers)])
        return sorted((o for chunk in chunks for o in chunk), key=lambda o: o.day)


def run(observations: list[Observation], detector: Detector, budget: int = 10) -> list[Alert]:
    """Raise at most `budget` alerts per week, in date order."""
    alerts: list[Alert] = []
    last_alert: dict[tuple[str, str, str], date] = {}
    for seen in observations:
        fresh = [
            c
            for c in detector(seen.clusters, seen.day)
            if c.key not in last_alert or (seen.day - last_alert[c.key]).days >= COOLDOWN_DAYS
        ]
        for cluster in fresh[:budget]:
            last_alert[cluster.key] = seen.day
            alerts.append(Alert(seen.day, cluster))
    return alerts


def load_outcomes(conn: psycopg.Connection, start: date, end: date, horizon: int) -> list[Outcome]:
    """Recalls received after `start`, up to `end`. This is the answer key, so it reads raw."""
    rows = conn.execute(
        """
        SELECT campaign, make, model, component, array_agg(DISTINCT model_year), min(received_date)
        FROM raw.recalls WHERE received_date > %s AND received_date <= %s
        GROUP BY campaign, make, model, component
        """,
        (start, end),
    ).fetchall()
    prior = dict(
        conn.execute(
            """
            WITH r AS (
                SELECT campaign, make, model, component, model_year,
                       min(received_date) OVER (PARTITION BY campaign) AS received
                FROM raw.recalls WHERE received_date > %(start)s AND received_date <= %(end)s
            )
            SELECT r.campaign, count(DISTINCT c.odi_number)
            FROM r JOIN raw.complaints c
              ON (c.make, c.model, c.component) = (r.make, r.model, r.component)
             AND (c.model_year = r.model_year OR 9999 IN (c.model_year, r.model_year))
             AND c.known_from < r.received AND c.known_from >= r.received - %(horizon)s::int
            GROUP BY r.campaign
            """,
            {"start": start, "end": end, "horizon": horizon},
        ).fetchall()
    )
    conn.commit()
    campaigns: dict[str, dict] = {}
    received: dict[str, date] = {}
    for campaign, make, model, component, years, day in rows:
        campaigns.setdefault(campaign, {})[make, model, component] = frozenset(years)
        received[campaign] = min(day, received.get(campaign, day))
    return [Outcome(c, received[c], t, prior.get(c, 0)) for c, t in sorted(campaigns.items())]


def matches(alert: Alert, outcome: Outcome, horizon: int) -> bool:
    """Same vehicle and system, overlapping model years, and the recall came later."""
    lead = (outcome.received - alert.day).days
    years = outcome.targets.get(alert.cluster.key)
    if years is None or not 0 < lead <= horizon:
        return False
    return bool(years & alert.cluster.model_years) or 9999 in years | alert.cluster.model_years


def score(
    name: str,
    alerts: list[Alert],
    outcomes: list[Outcome],
    start: date,
    end: date,
    horizon: int = 365,
    detectable_at: int = 5,
) -> Report:
    """`end` is the last day whose recalls we know.

    Alerts within `horizon` of `end` cannot be judged yet, so they leave precision. Recalls
    within `horizon` of `start` had less time to be caught, so they leave the recall figures.
    """
    if (end - start).days <= horizon:
        raise ValueError("the replay window must be longer than the horizon")
    judged = [a for a in alerts if a.day + timedelta(days=horizon) <= end]
    correct = [a for a in judged if any(matches(a, o, horizon) for o in outcomes)]
    by_week: dict[date, tuple[int, int]] = {}
    for found, right in ((judged, 0), (correct, 1)):
        for a in found:
            c, n = by_week.get(a.day, (0, 0))
            by_week[a.day] = (c + right, n + 1 - right)
    eligible = [o for o in outcomes if o.received > start + timedelta(days=horizon)]
    leads = {}
    for outcome in eligible:
        days = [(outcome.received - a.day).days for a in alerts if matches(a, outcome, horizon)]
        if days:
            leads[outcome.campaign] = max(days)
    detectable = [o for o in eligible if o.prior_complaints >= detectable_at]
    return Report(
        detector=name,
        start=start,
        end=end,
        alerts=len(alerts),
        scored_alerts=len(judged),
        correct_alerts=len(correct),
        precision=len(correct) / len(judged) if judged else None,
        recalls=len(eligible),
        recalls_caught=len(leads),
        detectable=len(detectable),
        detectable_caught=sum(o.campaign in leads for o in detectable),
        median_lead_days=median(leads.values()) if leads else None,
        correct_by_week=by_week,
    )


def precision_gain(report: Report, baseline: Report, draws: int = 2000) -> tuple[float, float]:
    """95% interval for the precision difference, resampling whole weeks."""
    days = sorted(report.correct_by_week.keys() | baseline.correct_by_week.keys())
    rng = Random(0)

    def precision(r: Report, sample: list[date]) -> float:
        counts = [r.correct_by_week.get(d, (0, 0)) for d in sample]
        return sum(c for c, _ in counts) / max(sum(n for _, n in counts), 1)

    gains = []
    for _ in range(draws):
        sample = rng.choices(days, k=len(days))
        gains.append(precision(report, sample) - precision(baseline, sample))
    cuts = quantiles(gains, n=40)
    return cuts[0], cuts[-1]
