# Technical notes

The [README](../README.md) gives the short version. This page has the exact numbers, rules and limits.

## Run it yourself

You need [Docker](https://docs.docker.com/get-docker/) and [uv](https://docs.astral.sh/uv/).

```sh
docker compose up -d                  # start the database
uv sync                               # install the project
uv run faultline download             # get the public data, about 215 MB
uv run faultline load data/<today>    # use the folder name that download created
uv run faultline replay --start 2021-01-04 --end 2023-12-31 --train-start 2017-04-03
```

Then ask it about a vehicle, as of any day:

```sh
uv run faultline search "loses power when accelerating" \
  --make hyundai --model "santa cruz" --year 2022 --as-of 2022-11-01
```

Set `DATABASE_URL` to use another Postgres server. To try a smaller set, add `--makes FORD HONDA` to the
`load` command.

The agent and the same-defect check also need a [local model](#the-same-defect-check-optional).

## Data flow

```mermaid
flowchart TB
    N["NHTSA files<br/>complaints, recalls, investigations"] -->|ingest.py| R[("Postgres<br/>raw tables")]
    R -->|schema.sql| V["Date-limited views<br/>(asof schema)"]
    V -->|"reader role, no raw access"| D["Detectors<br/>detectors.py, ranker.py"]
    D -->|"10 alerts a week"| S["Scoring<br/>replay.py"]
    R -->|"answer key: later recalls"| S
```

## Results

2021-01-04 to 2023-12-31, all makes, 10 alerts a week, one-year horizon, NHTSA files downloaded
2026-12-30. Precision counts the 1,040 alerts from the first 104 weeks, because later ones did not have
a full year of recalls to be checked against. The ranker is trained on 2017-04 to 2020-01.

| Detector | Precision | Gain over count (95% interval) | Detectable caught | Median lead (days) |
| --- | --- | --- | --- | --- |
| chance | 5.8% (60/1040) | -4.3 to +0.0 points | 26.5% (60/226) | 181.5 |
| count | 7.9% (82/1040) | | 44.7% (101/226) | 169 |
| surge | 9.0% (94/1040) | -1.3 to +3.6 points | 37.6% (85/226) | 150 |
| **ranker** | **12.6% (131/1040)** | **+2.2 to +7.1 points** | **51.3% (116/226)** | 164 |

- **chance** picks active clusters at random. **count** takes those with the most complaints in 90
  days. **surge** takes the most surprising rise over a cluster's own two-year rate. **ranker**
  learns from vehicle age, severity, growth and earlier recalls.
- **Precision** is the share of alerts followed within a year by a recall of the same make, model
  and system with an overlapping model year.
- **Precision is generous.** The recall may be for a different defect in the same system. In a blind
  reading of 30 correct alerts per method, 13 of the ranker's and 10 of count's described the
  recalled defect. See [the experiment notes](experiments/001-grouping-and-ranking.md).
- **Detectable** recalls had at least five matching complaints in the year before. Most recalls do
  not, so complaints alone cannot catch them.
- Lead time means little by itself: chance scores well on it too. Read it next to precision.

**Do not tune on 2024 onward.** Keep it as the final test and run it once. 2021–2023 was used to accept
the ranker, so treat it as development data from now on.

## The same-defect check (optional)

A language model can read the complaints behind each correct alert and say whether they describe the
defect that was recalled. It agrees with the labels on 73% of 60 held-out alerts (kappa 0.43), so treat it
as a rough second opinion. Details are in [experiment 002](experiments/002-same-defect-judge.md).

With [Ollama](https://ollama.com/download) installed and about 8 GB of free memory:

```sh
ollama pull huggingface.co/unsloth/gemma-4-E4B-it-GGUF:Q4_K_M
uv run faultline check-judge labels/alerts_2021_2023.csv     # about 5 minutes on 4 CPU cores
uv run faultline replay --start 2021-01-04 --end 2023-12-31 --train-start 2017-04-03 --judge
```

If Ollama's memory use keeps growing, start it with `LLAMA_ARG_CACHE_RAM=0`. To use another provider with
an OpenAI-compatible API, set `LLM_URL`, `LLM_MODEL` and `LLM_API_KEY`. Only the local setup has been
tested. The complaint text is sent to whichever server you choose.

## Running it safely

**Call log.** Every language model call adds a line to `results/llm.jsonl`: purpose, model, seconds, tokens,
cost and error. Prompts and answers are left out, because complaints can hold personal details.
`uv run faultline usage` sums it up. Set `LLM_LOG` to write it elsewhere.

**Spending limits.** A server that is not on your own machine is refused until you set a limit for each run.
Before a call, its largest likely use is set aside, so parallel calls cannot pass the limit together. Token
counts are estimated before the call and corrected after it, so treat the limit as close, not exact.

| Setting | Meaning |
| --- | --- |
| `LLM_BUDGET_TOKENS` | Most tokens, read plus written |
| `LLM_BUDGET_USD` | Most dollars. Needs both prices below |
| `LLM_PRICE_IN`, `LLM_PRICE_OUT` | Your provider's dollars per million tokens |

Busy servers and dropped connections are retried twice. Each try is logged.

**Quality gate.** `uv run faultline gate` repeats the published replay and search test, then compares four
figures with `baseline.json`. It fails if one falls too far. It also fails on a large rise, which can mean
that future data leaked in. The limits are in `src/faultline/gate.py`. If a change is meant to move the
results, run `uv run faultline gate --update` and commit the new baseline.

On GitHub's machines the same data gives the ranker 12.4% instead of 12.6%, which is 129 correct alerts instead
of 131, and 49.6% of detectable recalls instead of 51.3%. The training gives slightly different models on
different machines. The exact cause is not known. The limits allow for it.

GitHub runs the gate on every pull request that changes code. It was tested by breaking the code on purpose:

| Break | What the gate saw |
| --- | --- |
| Search ignores the model year | Right recall first fell from 57.1% to 35.3%. Failed, as it should |
| Detectors read 180 days ahead | Alert precision fell from 12.6% to 7.5%. Failed, as it should |

The gate does not run the language model, so it cannot catch a worse agent or judge. Use
`check-investigator` and `check-judge` for those.

## Search

`faultline search` ranks one vehicle's recalls, investigations and complaints by keyword (BM25 with word
stems). It reads through the date-limited views, and its word statistics come only from the records it
searches, so later records cannot change a ranking. Results and the embedding comparison are in
[experiment 003](experiments/003-search.md).

## The investigating agent

`faultline investigate` takes one alert, searches that vehicle's records up to four times, and writes a
case file with a verdict, the best argument against it, and claims that each quote a record. It needs the
same local model as the same-defect check. **Its verdicts did no better than guessing** on 60 past alerts, so
use it to read the evidence, not to rank alerts. See [experiment 004](experiments/004-investigator.md).

```sh
uv run faultline investigate --make hyundai --model "santa cruz" --component "power train" \
  --as-of 2022-02-28
```

- **Limited tools.** The model can search or finish. The vehicle and the day are fixed by code, and the
  search runs through the date-limited views, so it writes no SQL and cannot ask about a later day.
- **Checked claims.** Code confirms that each cited record was shown to the model and contains the quote.
  A claim that fails gets one chance to be fixed, then it is removed. A claim cannot
  speak for "several complaints", because it cites one. This proves the quote is real. It does not prove that
  the claim follows from it.
- **Hidden names.** The model may remember famous recalls, so the make, model, years and record numbers are
  masked. This is not perfect: a related model or a part name can still give the vehicle away.
- **Untrusted text.** Complaints can contain anything, including instructions. The prompt says to ignore
  them and the tools are read-only, but there is no injection test yet.

## Dashboard

`docs/dashboard/index.html` is one self-contained page built from the ranker's alerts. To rebuild it, add
`--dashboard docs/dashboard/index.html` to the replay command above. Phone numbers, email addresses
and full VINs are removed from complaint text.

## Guessing game

`docs/play/index.html` shows two alerts from the same week and asks which one was recalled. After rebuilding the
dashboard, run `python docs/play/make.py`. Claude, an AI model, picked the 20 recalled problems, because the
reports behind many alerts do not describe the recalled fault. The other card is a random pick from that week.
A score in the game is not a measure of Faultline.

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
| `src/faultline/ranker.py` | Trained ranker |
| `src/faultline/replay.py` | Weekly replay, matching and scoring |
| `src/faultline/llm.py` | Language model client: call log, spending limits, retries |
| `src/faultline/gate.py`, `baseline.json` | Quality gate and the results it compares with |
| `src/faultline/judge.py` | Optional language-model check for the same defect |
| `src/faultline/search.py` | Keyword search over one vehicle's records |
| `src/faultline/search_check.py` | Tests search on complaints that name a recall |
| `src/faultline/llm.py` | Client for the language model |
| `src/faultline/investigator.py` | The agent, its citation check and the case file |
| `src/faultline/investigator_check.py` | Tests the agent on alerts with known results |
| `src/faultline/dashboard.py`, `dashboard.html` | Writes a replay to one web page |
| `labels/` | Alerts read by hand (by Claude), with a same-defect verdict |
| `docs/experiments/` | What was tried, including what failed |

## Tests

```sh
TEST_DATABASE_URL=postgresql://faultline:faultline@localhost:5432/faultline uv run pytest
```

Each test creates and drops its own database, so loaded data is safe.
