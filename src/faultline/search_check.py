"""Measure search on complaints that name the recall they belong to.

The sentences that mention the recall are removed, and search has to find it from the symptoms.
"""

import re
from dataclasses import dataclass
from datetime import date
from random import Random

import psycopg

from .db import as_of
from .search import search

CAMPAIGN = re.compile(r"\b(\d\d[VETC])-?(\d{3})(?:-?000)?\b", re.IGNORECASE)
NOT_A_SYMPTOM = re.compile(
    r"recall|campaign|nhtsa|notification|vin tool|reasonable amount|failure mileage"
    r"|\bparts?\b[^.]*\b(available|repair)|not (yet )?experienced|contact own(s|ed)"
    r"|(manufacturer|dealer) (was|had)|not (been )?(diagnosed|repaired)",
    re.IGNORECASE,
)
MIN_CHARS = 80
MAX_CHARS = 1000
PER_RECALL = 5  # so one huge recall cannot dominate


@dataclass(frozen=True)
class Case:
    odi_number: str
    make: str
    model: str
    year: int | None
    day: date
    symptoms: str
    campaign: str


def symptoms(narrative: str) -> str:
    sentences = re.split(r"(?<=[.!?])\s+", " ".join(narrative.split()))
    return " ".join(s for s in sentences if not NOT_A_SYMPTOM.search(s))


def cited_campaign(narrative: str) -> str | None:
    """The recall a complaint names, if it names exactly one."""
    named = {(a + b).upper() + "000" for a, b in CAMPAIGN.findall(narrative)}
    return named.pop() if len(named) == 1 else None


def cases(conn: psycopg.Connection, start: date, end: date) -> list[Case]:
    """Complaints from `start` up to, not including, `end`."""
    recalls = {
        (campaign, make, model): known
        for campaign, make, model, known in conn.execute(
            "SELECT campaign, make, model, min(known_from) FROM raw.recalls GROUP BY 1, 2, 3"
        )
    }
    rows = conn.execute(
        """
        SELECT odi_number, min(make), min(model), min(model_year), min(known_from), min(narrative)
        FROM raw.complaints
        WHERE cites_recall AND known_from >= %s AND known_from < %s
        GROUP BY odi_number HAVING count(DISTINCT (make, model)) = 1 ORDER BY odi_number
        """,
        (start, end),
    ).fetchall()
    conn.commit()
    found = []
    for odi, make, model, year, day, narrative in rows:
        campaign, text = cited_campaign(narrative), symptoms(narrative)
        known = recalls.get((campaign, make, model))
        if known and known <= day and len(text) >= MIN_CHARS and not CAMPAIGN.search(text):
            year = None if year == 9999 else year
            found.append(Case(odi, make, model, year, day, text[:MAX_CHARS], campaign))
    Random(5).shuffle(found)
    taken: dict[str, int] = {}
    kept = []
    for case in found:
        taken[case.campaign] = taken.get(case.campaign, 0) + 1
        if taken[case.campaign] <= PER_RECALL:
            kept.append(case)
    return kept


def rank(conn: psycopg.Connection, case: Case) -> int | None:
    """Where search puts the right recall, counting from 1. None if it is missing."""
    with as_of(conn, case.day) as cur:
        hits = search(cur, "recall", case.symptoms, case.make, case.model, case.year, limit=None)
    return next((i for i, h in enumerate(hits, 1) if h.id == case.campaign), None)


def newest_first_rank(conn: psycopg.Connection, case: Case) -> int | None:
    """The baseline: ignore the text and list the vehicle's recalls, newest first."""
    with as_of(conn, case.day) as cur:
        cur.execute(
            "SELECT campaign FROM asof.recalls WHERE make = %s AND model = %s "
            "AND (%s::int IS NULL OR model_year IN (%s, 9999)) "
            "GROUP BY campaign ORDER BY min(known_from) DESC, campaign",
            (case.make, case.model, case.year, case.year),
        )
        order = [r[0] for r in cur]
    return order.index(case.campaign) + 1 if case.campaign in order else None


def summary(ranks: list[int | None]) -> dict[str, float]:
    n = len(ranks)
    return {
        "first": sum(r == 1 for r in ranks) / n,
        "top 5": sum(r is not None and r <= 5 for r in ranks) / n,
        "mrr": sum(1 / r for r in ranks if r) / n,
    }
