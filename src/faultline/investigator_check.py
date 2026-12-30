"""Does the agent separate alerts that led to a recall from alerts that did not?"""

import csv
import json
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date
from itertools import product
from pathlib import Path
from random import Random
from statistics import quantiles
from threading import Lock

import psycopg

from .db import as_of
from .detectors import active_clusters
from .investigator import VERDICTS, CaseFile, investigate
from .llm import ChatModel


@dataclass(frozen=True)
class Labelled:
    day: date
    key: tuple[str, str, str]
    ranker_score: float
    recalled: bool  # same vehicle and system, within a year
    same_defect: bool  # and the recall was for what the complaints describe


def read(path: Path) -> list[Labelled]:
    with path.open(newline="") as f:
        return [
            Labelled(
                date.fromisoformat(r["alert_day"]),
                (r["make"], r["model"], r["component"]),
                float(r["ranker_score"]),
                r["recalled"] == "1",
                r["same_defect"] == "1",
            )
            for r in csv.DictReader(f)
        ]


def run(
    open_connection: Callable[[], psycopg.Connection],
    model: ChatModel,
    alerts: list[Labelled],
    searches: int,
    out: Path,
    workers: int = 3,
) -> list[dict]:
    """Investigate every alert, saving each result as it arrives. Skips alerts already in `out`."""
    done = {}
    if out.exists():
        for line in out.read_text().splitlines():
            row = json.loads(line)
            if row["max_searches"] != searches:
                raise ValueError(f"{out} holds results for {row['max_searches']} searches")
            done[row["day"], *row["key"]] = row
    lock = Lock()

    def work(alert: Labelled) -> None:
        with open_connection() as conn, as_of(conn, alert.day) as cur:
            found = {c.key: c for c in active_clusters(cur, alert.day)}
            case = investigate(cur, model, found[alert.key], alert.day, searches)
        row = as_row(case) | {"max_searches": searches}
        with lock, out.open("a") as f:
            done[row["day"], *alert.key] = row
            f.write(json.dumps(row) + "\n")

    todo = [a for a in alerts if (a.day.isoformat(), *a.key) not in done]
    with ThreadPoolExecutor(workers) as pool:
        list(pool.map(work, todo))
    return [done[a.day.isoformat(), *a.key] for a in alerts]


def as_row(case: CaseFile) -> dict:
    row = {k: v for k, v in vars(case).items() if k not in ("day", "cluster", "claims")}
    claims = [vars(c) for c in case.claims]
    return {"day": case.day.isoformat(), "key": case.cluster.key, "claims": claims} | row


def report(alerts: list[Labelled], cases: list[dict]) -> str:
    """Compare the agent's chance with the ranker's score, and count what each verdict led to."""
    usable = [(a, c) for a, c in zip(alerts, cases, strict=True) if c["verdict"]]
    lines = [f"{len(usable)} of {len(cases)} alerts got a usable case file", ""]
    lines += ["| Verdict | Alerts | Recalled | Same defect |", "| --- | --- | --- | --- |"]
    for verdict in VERDICTS:
        got = [a for a, c in usable if c["verdict"] == verdict]
        recalled, same = sum(a.recalled for a in got), sum(a.same_defect for a in got)
        lines.append(f"| {verdict} | {len(got)} | {recalled} | {same} |")
    lines += ["", "| AUC (95% interval) | Agent | Ranker |", "| --- | --- | --- |"]
    for label in ("recalled", "same_defect"):
        truth = [getattr(a, label) for a, _ in usable]
        if len(set(truth)) < 2:
            continue
        cells = []
        for scores in ([c["chance"] for _, c in usable], [a.ranker_score for a, _ in usable]):
            low, high = auc_interval(scores, truth)
            cells.append(f"{auc(scores, truth):.2f} ({low:.2f} to {high:.2f})")
        lines.append(f"| {label} | {' | '.join(cells)} |")
    claims, bad = (sum(len(c[k]) for c in cases) for k in ("claims", "rejected"))
    per_case = [sum(c[k] for c in cases) / len(cases) for k in ("calls", "tokens_in", "tokens_out")]
    lines += [
        "",
        f"{claims} claims kept, {bad} removed by the quote check",
        "per alert: {:.1f} model calls, {:.0f} tokens read, {:.0f} written".format(*per_case),
    ]
    return "\n".join(lines)


def auc(scores: list[float], labels: list[bool]) -> float:
    """The chance that a recalled alert scores above one that was not. 0.5 is guessing."""
    yes = [s for s, y in zip(scores, labels, strict=True) if y]
    no = [s for s, y in zip(scores, labels, strict=True) if not y]
    return sum((a > b) + (a == b) / 2 for a, b in product(yes, no)) / (len(yes) * len(no))


def auc_interval(scores: list[float], labels: list[bool], draws: int = 2000) -> tuple[float, float]:
    """95% interval, resampling alerts within each label."""
    rng = Random(0)
    pairs = list(zip(scores, labels, strict=True))
    recalled, other = [s for s, y in pairs if y], [s for s, y in pairs if not y]
    values = []
    for _ in range(draws):
        yes, no = rng.choices(recalled, k=len(recalled)), rng.choices(other, k=len(other))
        values.append(auc(yes + no, [True] * len(yes) + [False] * len(no)))
    cuts = quantiles(values, n=40)
    return cuts[0], cuts[-1]
