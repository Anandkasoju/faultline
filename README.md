# Faultline

**An early-warning system for car defects. It reads public driver complaints and picks out the ones
most likely to end in a safety recall.**

[![Tests](https://github.com/Anandkasoju/faultline/actions/workflows/ci.yml/badge.svg)](https://github.com/Anandkasoju/faultline/actions/workflows/ci.yml)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/story-dark.svg">
  <img src="docs/images/story-light.svg" width="800" alt="Timeline of one real example, the 2022 Hyundai Santa Cruz. 18 February 2022: three owners report the new pickup losing power. 28 February 2022: Faultline puts it in that week's top 10. 6 October 2022: the maker recalls it for loss of drive power, 56,148 vehicles, 220 days after the alert.">
</picture>

This is one of the clearest hits, chosen to show the idea. Most alerts are not followed by a recall, and
the [results](#does-it-work) below cover all of them.

## See it in action

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/dashboard-dark.png">
  <img src="docs/images/dashboard-light.png" width="800" alt="The Faultline dashboard for the week of 28 February 2022. It lists 10 alerts. The Hyundai Santa Cruz alert is open, showing complaints rising after the alert, what three drivers wrote, and the recall 220 days later.">
</picture>

Pick any week from 2021 or 2022 to see its 10 alerts, the complaints behind each one and what happened next.
You can also hide the future and guess for yourself. To try it, download
[the dashboard](docs/dashboard/index.html) and open it in a browser. It needs no setup.

## The problem

When a car has a dangerous fault, drivers often notice first. They report it to the US road safety
agency, NHTSA, which publishes every complaint. About 1,000 arrive each week, so an early pattern of three
or four similar reports is easy to miss.

Faultline narrows that down to **10 vehicles worth a closer look each week**.

## How it works

```mermaid
flowchart TB
    A["<b>1. Collect</b><br/>800,000 public complaints"] --> B["<b>2. Group</b><br/>Same vehicle, same part<br/>such as Santa Cruz + power train"]
    B --> C["<b>3. Rank</b><br/>A model trained on past recalls<br/>scores every group"]
    C --> D["<b>4. Alert</b><br/>The 10 most worrying groups<br/>each week"]
    D --> E["<b>5. Check</b><br/>Was there a recall<br/>within a year?"]
    E --> F["<b>6. Double-check</b><br/>An AI model reads both:<br/>is it the same fault?"]
```

You can also **search one vehicle's history** by describing a problem. Two results from a real search, set to
1 November 2022:

> **"Loses power when accelerating from a stop"**, 2022 Hyundai Santa Cruz
>
> - **Recall 22V746000:** a transmission oil pump fault can cause a complete loss of drive power
> - **Complaint 11452475:** "It will lose power and finally take off"

## Does it work?

It does better than simpler methods, and there is plenty of room to improve.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/results-dark.svg">
  <img src="docs/images/results-light.svg" width="800" alt="Bar chart of how often an alert was followed by a recall. Faultline's trained model 12.6%, biggest sudden rise 9.0%, most complaints 7.9%, random picks 5.8%.">
</picture>

- **About 1 in 8 alerts was followed by a recall** of the same vehicle and part within a year. Random picks
  managed about 1 in 17.
- **It flagged 116 of the 226 recalls it had a fair chance to catch**, meaning those with at least five
  complaints beforehand. Across all the recalls it caught, half were flagged more than five months early.
- **A match is not always the same fault.** A small AI model read every successful alert and
  judged that about a third described the exact fault that was later recalled. It is a rough check:
  [it matched 73% of 60 test labels](docs/experiments/002-same-defect-judge.md), which a larger AI model wrote.

## Why you can trust the score

It is easy to "predict" the past if the answers leak in. Faultline is tested as if it were running back
then, and the database itself blocks anything published later.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/rewind-dark.svg">
  <img src="docs/images/rewind-light.svg" width="800" alt="Diagram of the test. Pretend today is 28 February 2022. Faultline reads only the past, and the database refuses to show the future. Raise 10 alerts, uncover the next year and mark each alert, then move on one week and repeat.">
</picture>

An automated test rewrites the "future" data and confirms that no past alert changes.

## Skills this project shows

| Skill | Where to see it |
| --- | --- |
| **Data engineering** | Loads over a million rows of messy government data into Postgres: [`ingest.py`](src/faultline/ingest.py) |
| **Machine learning** | Trains a ranking model and compares it with three simpler methods: [`ranker.py`](src/faultline/ranker.py) |
| **Evaluation** | Replays history week by week and reports how certain the gain is: [`replay.py`](src/faultline/replay.py) |
| **Language model evaluation** | Tests a free local AI model on labelled cases before using its answers: [`judge.py`](src/faultline/judge.py) |
| **AI agent** | Investigates one alert with its own searches, then writes a case file where every claim must quote a real record: [`investigator.py`](src/faultline/investigator.py) |
| **Search** | Finds the right recall from a driver's description in the top 5 for 87% of 2,425 test complaints, against 82% for simply listing the newest: [`search.py`](src/faultline/search.py) |
| **Database design** | Blocks future data with views and permissions: [`schema.sql`](src/faultline/schema.sql) |
| **Testing** | 73 automated tests, run on every change: [`tests/`](tests) |
| **Honest experiments** | Writes up what failed as well as what worked: [experiments](docs/experiments) |

**Built with** Python, PostgreSQL, scikit-learn, Gemma 4, Ollama, Docker and GitHub Actions.

## What is done and what is next

| Stage | Status |
| --- | --- |
| Data loading, time-travel testing and the trained model | ✅ Done |
| A language model that checks whether an alert and a recall describe the same fault | ✅ First version done |
| Search across complaints, recalls and past investigations | ✅ First version done |
| An AI agent that investigates an alert and writes up the evidence | ✅ First version done |
| Several agents working together, if they beat a single one | Planned |

**What the agent can and cannot do:** its write-ups are well supported. In a check of 40 claims, also made by
an AI, 37 matched the record they quoted. Its verdicts were no better than guessing on 60 past alerts, so it
explains alerts and does not choose them. A team of agents has to beat the trained model and a single prompt.
[Experiment 004](docs/experiments/004-investigator.md) has the details.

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

## Read more

- [Technical notes](docs/technical.md): exact results, rules, limits, code layout and tests
- [Experiment 001](docs/experiments/001-grouping-and-ranking.md): the idea that failed and the model that worked
- [Experiment 002](docs/experiments/002-same-defect-judge.md): how far a small AI model can be trusted
- [Experiment 003](docs/experiments/003-search.md): why simple keyword search was enough
- [Experiment 004](docs/experiments/004-investigator.md): what an AI agent added, and what it did not

Data comes from [NHTSA](https://www.nhtsa.gov/nhtsa-datasets-and-apis). Faultline is an independent project
and is not a source of safety advice. To check a car for recalls, use
[nhtsa.gov/recalls](https://www.nhtsa.gov/recalls).
