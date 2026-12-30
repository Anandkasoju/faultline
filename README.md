# Faultline

Faultline looks for emerging vehicle defects in public safety complaints. It can also rewind to
any past day, raise alerts from only what was public then, and score them against the recalls
that followed.

This is the foundation: data loader, point-in-time database, replay harness and three baselines.
There are no agents yet. They come next, and they have to beat the numbers below.

## Quick start

You need Docker and [uv](https://docs.astral.sh/uv/).

```sh
docker compose up -d
uv sync
uv run faultline download                     # about 215 MB from NHTSA, saved to data/<today>/
uv run faultline load data/<today>            # add --makes FORD HONDA for a smaller set
uv run faultline replay --start 2018-01-01 --end 2023-12-31 --out results/dev.json
```

Set `DATABASE_URL` to use another Postgres server.

## Baseline results

Development window 2018-01-01 to 2023-12-31, all makes, 10 alerts a week, one-year horizon,
NHTSA files downloaded 2026-12-30.

| Detector | Precision | Recalls caught | Detectable caught | Median lead (days) |
| --- | --- | --- | --- | --- |
| chance | 5.9% (155/2610) | 3.5% (156/4476) | 26.6% (139/522) | 188 |
| count | 9.3% (243/2610) | 4.9% (220/4476) | 38.5% (201/522) | 193 |
| surge | 7.5% (195/2610) | 4.5% (200/4476) | 30.8% (161/522) | 145.5 |

- **chance** picks active clusters at random. **count** takes those with the most complaints in 90
  days. **surge** takes the most surprising rise over a cluster's own two-year rate.
- **Precision** is the share of alerts followed within a year by a recall of the same make, model
  and system with an overlapping model year.
- **Detectable** recalls had at least five matching complaints in the year before. Only about one
  recall in nine did, so complaints alone cannot catch most recalls.
- Lead time means little by itself: chance scores well on it too. Read it next to precision.

**Do not tune on 2024 onward.** Keep it as the final test and run it once.

## How the future is kept out

- Detectors read views in the `asof` schema, through a database role that cannot open the raw
  tables. If no date is set, the views raise an error.
- An investigation's outcome, subject and summary stay hidden until the case closes. So does the
  number of recalls it led to.
- Complaints count as public the day after NHTSA received them, which matches the current files.
- `test_future_records_cannot_change_past_alerts` rewrites everything after a date and checks that
  no earlier alert moves.

**Known gap:** NHTSA edits old records in place, and the files hold only the latest version. Run
`faultline download` regularly: the dated snapshots are the only record of what was public when.

## Other limits

- Vehicles are matched by exact model name. In a check of eight large makes, 300 of 335 recalled
  models since 2018 had a complaint under the same name. The rest can never match.
- An alert with no later recall is counted as wrong, though some may be real defects.
- Personal fields are not loaded into the database, but narratives are free text and the downloaded
  zips contain names and phone numbers. Keep `data/` out of git.
- There are no schema migrations yet. After changing `schema.sql`, recreate the database.

## Layout

| Path | What it does |
| --- | --- |
| `src/faultline/schema.sql` | Raw tables, as-of views, reader role |
| `src/faultline/ingest.py` | Download, parse and load the NHTSA files |
| `src/faultline/components.py` | One vocabulary for vehicle systems |
| `src/faultline/detectors.py` | Baselines. Add yours to `DETECTORS` |
| `src/faultline/replay.py` | Weekly replay, matching and scoring |

## Tests

```sh
TEST_DATABASE_URL=postgresql://faultline:faultline@localhost:5432/faultline uv run pytest
```

Each test creates and drops its own database, so loaded data is safe.

## Next

1. Tag and embed complaints, and cluster by failure description instead of NHTSA's broad systems.
2. Add search over complaints, bulletins and past investigations.
3. Add one investigating agent that re-ranks clusters, and compare it with `count`.
