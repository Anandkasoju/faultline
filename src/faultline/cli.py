import argparse
import json
from datetime import date
from pathlib import Path

from . import ingest, replay
from .db import connect, init_schema
from .detectors import DETECTORS


def _percent(part: int, whole: int) -> str:
    return f"{100 * part / whole:.1f}% ({part}/{whole})" if whole else "n/a"


def _replay(args: argparse.Namespace) -> None:
    seen = replay.observe_all(connect, replay.weeks(args.start, args.end), args.workers)
    alerts = {name: replay.run(seen, d, args.budget) for name, d in DETECTORS.items()}
    with connect() as conn:
        outcomes = replay.load_outcomes(conn, args.start, args.end, args.horizon)
    reports = [
        replay.score(name, found, outcomes, args.start, args.end, args.horizon)
        for name, found in alerts.items()
    ]
    print("| Detector | Precision | Recalls caught | Detectable caught | Median lead (days) |")
    print("| --- | --- | --- | --- | --- |")
    for r in reports:
        print(
            f"| {r.detector} | {_percent(r.correct_alerts, r.scored_alerts)} "
            f"| {_percent(r.recalls_caught, r.recalls)} "
            f"| {_percent(r.detectable_caught, r.detectable)} | {r.median_lead_days} |"
        )
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps([r.as_dict() for r in reports], indent=2))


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
    p.add_argument("--workers", type=int, default=4, help="parallel database connections")
    p.add_argument("--out", type=Path)
    p.set_defaults(run=_replay)

    args = parser.parse_args()
    args.run(args)
