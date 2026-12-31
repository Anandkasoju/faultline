import argparse
import json
import os
from datetime import date, timedelta
from pathlib import Path

from . import (
    dashboard,
    gate,
    ingest,
    investigator,
    investigator_check,
    judge,
    ranker,
    replay,
    search,
    search_check,
)
from .db import as_of, connect, init_schema
from .detectors import DETECTORS, active_clusters
from .llm import BudgetExceeded, BudgetMissing, ChatModel, usage

LOG = Path("results/llm.jsonl")


def _percent(part: int, whole: int) -> str:
    return f"{100 * part / whole:.1f}% ({part}/{whole})" if whole else "n/a"


def _run_replay(
    start: date, end: date, train_start: date | None, budget: int, horizon: int, workers: int
) -> tuple[dict[str, list[replay.Alert]], list[replay.Outcome], dict[str, replay.Report]]:
    detectors = dict(DETECTORS)
    if train_start:
        days = ranker.training_days(train_start, start, horizon)
        with connect() as conn:
            past = replay.load_outcomes(conn, train_start, start, horizon)
        seen = replay.observe_all(connect, days, workers)
        detectors["ranker"] = ranker.train(seen, past, horizon)

    seen = replay.observe_all(connect, replay.weeks(start, end), workers)
    alerts = {name: replay.run(seen, d, budget) for name, d in detectors.items()}
    with connect() as conn:
        outcomes = replay.load_outcomes(conn, start, end, horizon)
    reports = {
        name: replay.score(name, found, outcomes, start, end, horizon)
        for name, found in alerts.items()
    }
    return alerts, outcomes, reports


def _replay(args: argparse.Namespace) -> None:
    alerts, outcomes, reports = _run_replay(
        args.start, args.end, args.train_start, args.budget, args.horizon, args.workers
    )
    print("| Detector | Precision | Gain over count | Detectable caught | Lead (days) |")
    print("| --- | --- | --- | --- | --- |")
    for name, r in reports.items():
        gain = "" if name == "count" else "{:+.1%} to {:+.1%}".format(
            *replay.precision_gain(r, reports["count"])
        )  # fmt: skip
        print(
            f"| {name} | {_percent(r.correct_alerts, r.scored_alerts)} | {gain} "
            f"| {_percent(r.detectable_caught, r.detectable)} | {r.median_lead_days} |"
        )
    if args.dashboard:
        best = "ranker" if "ranker" in alerts else "surge"
        with connect() as conn:
            page = dashboard.build(conn, alerts[best], outcomes, args.end, args.horizon)
        args.dashboard.parent.mkdir(parents=True, exist_ok=True)
        args.dashboard.write_text(dashboard.render(page))
    if args.judge:
        _judge_replay(args, alerts, outcomes, reports)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps([r.as_dict() for r in reports.values()], indent=2))


def _judge_replay(
    args: argparse.Namespace,
    alerts: dict[str, list[replay.Alert]],
    outcomes: list[replay.Outcome],
    reports: dict[str, replay.Report],
) -> None:
    print("\n| Detector | Alerts judged to describe the recalled defect |\n| --- | --- |")
    model, cache = judge.Judge(), {}
    last = args.end - timedelta(days=args.horizon)
    with connect() as conn:
        for name, found in alerts.items():
            scored = [a for a in found if a.day <= last]
            same = judge.judge_alerts(conn, model, scored, outcomes, args.horizon, cache)
            print(f"| {name} | {_percent(same, reports[name].scored_alerts)} |", flush=True)


def _check_judge(args: argparse.Namespace) -> None:
    model, pairs = judge.Judge(), []
    with connect() as conn:
        for case, label in judge.labelled_cases(conn, args.labels):
            pairs.append((model.same_defect(case), label))
    figures = ", ".join(f"{k} {v:.2f}" for k, v in judge.agreement(pairs).items())
    print(f"{model.model.name} on {len(pairs)} labels: {figures}")


def _search(args: argparse.Namespace) -> None:
    with connect() as conn, as_of(conn, args.as_of) as cur:
        for kind in search.SOURCES:
            hits = search.search(
                cur, kind, args.query, args.make, args.model, args.year, args.limit
            )
            for hit in hits:
                print(f"{kind} {hit.id}, {hit.day}: {' '.join(hit.text.split())[:300]}\n")


def _check_search(args: argparse.Namespace) -> None:
    with connect() as conn:
        found = search_check.cases(conn, args.start, args.end)
        if not found:
            raise SystemExit("no usable complaints in that period")
        print(f"{len(found)} complaints, {len({c.campaign for c in found})} recalls")
        for name, ranker_ in (
            ("newest first", search_check.newest_first_rank),
            ("search", search_check.rank),
        ):
            figures = search_check.summary([ranker_(conn, c) for c in found])
            print(f"{name}: " + ", ".join(f"{k} {v:.3f}" for k, v in figures.items()))


def _investigate(args: argparse.Namespace) -> None:
    key = args.make.upper(), args.model.upper(), args.component.upper()
    with connect() as conn, as_of(conn, args.as_of) as cur:
        found = [c for c in active_clusters(cur, args.as_of) if c.key == key]
        if not found:
            raise SystemExit("no alert to investigate: fewer than 3 complaints in the last 90 days")
        case = investigator.investigate(
            cur, ChatModel(purpose="investigate"), found[0], args.as_of, args.searches
        )
    print(investigator.render(case))


def _check_investigator(args: argparse.Namespace) -> None:
    alerts = investigator_check.read(args.labels)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    cases = investigator_check.run(
        connect, ChatModel(purpose="check-investigator"), alerts, args.searches, args.out
    )
    print(investigator_check.report(alerts, cases))


def _gate(args: argparse.Namespace) -> None:
    """The same replay and search test as the published results."""
    _, _, reports = _run_replay(
        date(2021, 1, 4), date(2023, 12, 31), date(2017, 4, 3), 10, 365, args.workers
    )
    best = reports["ranker"]
    with connect() as conn:
        cases = search_check.cases(conn, date(2022, 1, 1), date(2024, 1, 1))
        found = search_check.summary([search_check.rank(conn, c) for c in cases])
    measured = {
        "ranker precision": best.correct_alerts / best.scored_alerts,
        "ranker detectable caught": best.detectable_caught / best.detectable,
        "search first": found["first"],
        "search top 5": found["top 5"],
    }
    if args.update:
        gate.save(args.baseline, measured)
        print(f"saved {args.baseline}")
        return
    table, passed = gate.check(json.loads(args.baseline.read_text()), measured)
    print(table)
    if not passed:
        raise SystemExit("\nIf the change is meant to do this, run `faultline gate --update`.")


def _usage(args: argparse.Namespace) -> None:
    if not args.log.exists():
        raise SystemExit(f"no calls logged in {args.log}")
    print(usage(args.log.read_text().splitlines()))


def main() -> None:
    parser = argparse.ArgumentParser(prog="faultline")
    commands = parser.add_subparsers(required=True)

    p = commands.add_parser("download", help="save today's NHTSA files")
    p.add_argument("--data", type=Path, default=Path("data"))
    p.set_defaults(run=lambda a: ingest.download(a.data))

    p = commands.add_parser("load", help="load one snapshot folder into Postgres")
    p.add_argument("folder", type=Path)
    p.add_argument("--makes", nargs="*", default=[], help="for example: --makes FORD HONDA")

    def load(a: argparse.Namespace) -> None:
        with connect() as conn:
            init_schema(conn)
            print(json.dumps(ingest.load(conn, a.folder, a.makes), indent=2))

    p.set_defaults(run=load)

    p = commands.add_parser("replay", help="replay history and score every baseline")
    p.add_argument("--start", type=date.fromisoformat, required=True)
    p.add_argument("--end", type=date.fromisoformat, required=True)
    p.add_argument("--budget", type=int, default=10, help="alerts per week")
    p.add_argument("--horizon", type=int, default=365, help="days a recall may follow an alert")
    p.add_argument(
        "--train-start",
        type=date.fromisoformat,
        help="also train the ranker, on days from here to one horizon before --start",
    )
    p.add_argument("--workers", type=int, default=4, help="parallel database connections")
    p.add_argument("--out", type=Path)
    p.add_argument(
        "--judge", action="store_true", help="also ask a language model about each correct alert"
    )
    p.add_argument("--dashboard", type=Path, help="write the best detector's alerts to a web page")
    p.set_defaults(run=_replay)

    p = commands.add_parser("check-judge", help="compare the language model with labelled alerts")
    p.add_argument("labels", type=Path, help="a file from labels/")
    p.set_defaults(run=_check_judge)

    p = commands.add_parser("search", help="search the records about one vehicle")
    p.add_argument("query", help="what went wrong, in plain words")
    p.add_argument("--make", required=True)
    p.add_argument("--model", required=True)
    p.add_argument("--year", type=int, help="model year")
    p.add_argument("--as-of", type=date.fromisoformat, default=date.today())
    p.add_argument("--limit", type=int, default=3, help="results of each kind")
    p.set_defaults(run=_search)

    p = commands.add_parser("check-search", help="test search on complaints that name a recall")
    p.add_argument("--start", type=date.fromisoformat, required=True)
    p.add_argument("--end", type=date.fromisoformat, required=True)
    p.set_defaults(run=_check_search)

    p = commands.add_parser("investigate", help="have the agent write a case file for one alert")
    p.add_argument("--make", required=True)
    p.add_argument("--model", required=True)
    p.add_argument("--component", required=True, help='for example: "POWER TRAIN"')
    p.add_argument("--as-of", type=date.fromisoformat, default=date.today())
    p.add_argument("--searches", type=int, default=investigator.MAX_SEARCHES)
    p.set_defaults(run=_investigate)

    p = commands.add_parser(
        "check-investigator", help="test the agent on alerts with known results"
    )
    p.add_argument("labels", type=Path, help="labels/investigations_2021_2022.csv")
    p.add_argument(
        "--out", type=Path, required=True, help="results, one per line. Resumes if cut off"
    )
    p.add_argument(
        "--searches", type=int, default=investigator.MAX_SEARCHES, help="0 tests a single prompt"
    )
    p.set_defaults(run=_check_investigator)

    p = commands.add_parser("gate", help="fail if results moved too far from the saved baseline")
    p.add_argument("--baseline", type=Path, default=Path("baseline.json"))
    p.add_argument("--update", action="store_true", help="save the new results as the baseline")
    p.add_argument("--workers", type=int, default=4, help="parallel database connections")
    p.set_defaults(run=_gate)

    p = commands.add_parser("usage", help="summarize the log of language model calls")
    p.add_argument("log", type=Path, nargs="?", default=LOG)
    p.set_defaults(run=_usage)

    args = parser.parse_args()
    os.environ.setdefault("LLM_LOG", str(LOG))
    try:
        args.run(args)
    except (BudgetExceeded, BudgetMissing) as limit:
        raise SystemExit(f"stopped: {limit}") from None
