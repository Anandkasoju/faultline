"""Ask a language model whether an alert's complaints describe the defect that was recalled.

This only scores past alerts. It reads recalls the detectors must never see.
"""

import csv
import os
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

import httpx
import psycopg

from .detectors import RECENT_DAYS
from .replay import Alert, Outcome, matches

URL = "http://localhost:11434/v1"  # Ollama. Any OpenAI-compatible server works.
MODEL = "huggingface.co/unsloth/gemma-4-E4B-it-GGUF:Q4_K_M"
MAX_COMPLAINTS = 6
MAX_CHARS = 250
MAX_RECALLS = 3

PROMPT = """\
You compare driver complaints with a safety recall to see whether they are about the same fault.

Vehicle: {vehicle}
Part of the vehicle: {system}

Recall:
{recall}

Complaints:
{complaints}

Do several of these complaints, or most of them if there are only a few, describe the failure in \
the recall? The same part must fail in the same way. A different problem in the same system is a \
No. Drivers may not know the cause, so match on what they experienced.

Answer Yes or No only."""


@dataclass(frozen=True)
class Case:
    """One alert's complaints, and the recalls that followed it."""

    key: tuple[str, str, str]
    recalls: list[str]
    complaints: list[str]


class Judge:
    def __init__(self, client: httpx.Client | None = None) -> None:
        key = os.environ.get("JUDGE_API_KEY")
        self.client = client or httpx.Client(
            base_url=os.environ.get("JUDGE_URL", URL),
            headers={"Authorization": f"Bearer {key}"} if key else {},
            timeout=300,
        )
        self.model = os.environ.get("JUDGE_MODEL", MODEL)

    def same_defect(self, case: Case) -> bool:
        """True if the complaints describe the defect in any of the recalls."""
        if not case.complaints:
            return False
        return any(self._ask(prompt(case, recall)) for recall in case.recalls)

    def _ask(self, text: str) -> bool:
        body = {
            "model": self.model,
            "messages": [{"role": "user", "content": text}],
            "temperature": 0,
            "max_tokens": 5,
            "reasoning_effort": "none",
        }
        response = self.client.post("chat/completions", json=body)
        response.raise_for_status()
        answer = response.json()["choices"][0]["message"]["content"] or ""
        word = answer.strip(" \n*.\"'").lower()
        if word not in ("yes", "no"):
            raise ValueError(f"expected Yes or No from {self.model}, got {answer!r}")
        return word == "yes"


def prompt(case: Case, recall: str) -> str:
    make, model, system = case.key
    lines = (" ".join(c.split())[:MAX_CHARS] for c in _spread(case.complaints))
    return PROMPT.format(
        vehicle=f"{make} {model}",
        system=system,
        recall=recall,
        complaints="\n".join(f"- {line}" for line in lines),
    )


def _spread(items: list[str]) -> list[str]:
    """Up to MAX_COMPLAINTS items, evenly spaced."""
    n = min(len(items), MAX_COMPLAINTS)
    return [items[i * len(items) // n] for i in range(n)]


def alert_case(
    conn: psycopg.Connection, key: tuple[str, str, str], day: date, campaigns: list[str]
) -> Case:
    """The recent complaints an alert was raised on, with the recalls to compare them to."""
    rows = conn.execute(
        """
        SELECT min(narrative) FROM raw.complaints
        WHERE (make, model, component) = (%s, %s, %s) AND NOT cites_recall
          AND known_from <= %s AND known_from > %s
        GROUP BY odi_number ORDER BY odi_number
        """,
        (*key, day, day - timedelta(days=RECENT_DAYS)),
    )
    return Case(key, _defects(conn, campaigns), [r[0] for r in rows if r[0]])


def judge_alerts(
    conn: psycopg.Connection,
    judge: Judge,
    alerts: list[Alert],
    outcomes: list[Outcome],
    horizon: int,
    cache: dict[tuple, bool],
) -> int:
    """How many alerts describe a recalled defect. `cache` is shared between detectors."""
    same = 0
    for alert in alerts:
        found = [o for o in outcomes if matches(alert, o, horizon)]
        if not found:
            continue
        seen = alert.day, alert.cluster.key
        if seen not in cache:
            campaigns = [o.campaign for o in found]
            cache[seen] = judge.same_defect(
                alert_case(conn, alert.cluster.key, alert.day, campaigns)
            )
        same += cache[seen]
    return same


def labelled_cases(conn: psycopg.Connection, path: Path) -> Iterator[tuple[Case, bool]]:
    """Cases with a verdict from reading them, in either of the formats in labels/."""
    with path.open(newline="") as f:
        for row in csv.DictReader(f):
            key = row["make"], row["model"], row["component"]
            if "complaints" in row:
                rows = conn.execute(
                    "SELECT min(narrative) FROM raw.complaints WHERE odi_number = ANY(%s) "
                    "GROUP BY odi_number ORDER BY odi_number",
                    (row["complaints"].split(),),
                )
                texts = [r[0] for r in rows if r[0]]
                case = Case(key, _defects(conn, [row["campaign"]]), texts)
            else:
                day = date.fromisoformat(row["alert_day"])
                case = alert_case(conn, key, day, row["campaigns"].split())
            yield case, row["same_defect"] == "1"


def _defects(conn: psycopg.Connection, campaigns: list[str]) -> list[str]:
    rows = conn.execute(
        "SELECT max(defect) FROM raw.recalls WHERE campaign = ANY(%s) "
        "GROUP BY campaign ORDER BY campaign",
        (campaigns[:MAX_RECALLS],),
    )
    return [r[0] for r in rows if r[0]]


def agreement(pairs: list[tuple[bool, bool]]) -> dict[str, float]:
    """Compare (verdict, label) pairs. Kappa is agreement beyond chance: 0 is chance, 1 is full."""
    n = len(pairs)
    both = sum(v and y for v, y in pairs)
    said, true = sum(v for v, _ in pairs), sum(y for _, y in pairs)
    same = sum(v == y for v, y in pairs) / n
    chance = (said * true + (n - said) * (n - true)) / n**2
    return {
        "agree": same,
        "kappa": (same - chance) / (1 - chance) if chance < 1 else 1.0,
        "precision": both / said if said else 0.0,
        "recall": both / true if true else 0.0,
    }
