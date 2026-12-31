<div align="center">

# Faultline

**Spots dangerous car problems early, by reading what drivers report.**

[**Play: can you spot the recall?**](https://anandkasoju.github.io/faultline/docs/play/) ·
[**Live dashboard**](https://anandkasoju.github.io/faultline/docs/dashboard/) ·
[How it works](#how-it-works) · [Does it work?](#does-it-work) · [For engineers](#for-engineers)

</div>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/story-dark.svg">
  <img src="docs/images/story-light.svg" width="800" alt="Timeline of one real example, the 2022 Hyundai Santa Cruz. 18 February 2022: three owners report the new pickup losing power. 28 February 2022: Faultline puts it in that week's top 10. 6 October 2022: the maker recalls it for loss of drive power, 56,148 vehicles, 220 days after the alert.">
</picture>

This is one of the clearest hits, chosen to show the idea. Most alerts are not followed by a recall, and the
[results](#does-it-work) cover all of them.

## The idea

When a car has a dangerous fault, its drivers often notice first. In the US, they can report it to the road
safety agency, which publishes every report. If a fault is confirmed, the maker has to fix those cars for free.
That is called a **recall**.

The trouble is volume. About 1,000 reports arrive each week, so three or four that describe the same fault are
easy to miss. Faultline goes through them all and picks **the 10 problems most worth a closer look each week**.

## How it works

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/steps-dark.svg">
  <img src="docs/images/steps-light.svg" width="800" alt="Four steps. 1: Drivers report problems, about 1,000 public reports each week. 2: Faultline picks 10, having learned from past recalls which patterns matter. 3: An AI agent investigates, searching the records and quoting the evidence. 4: History marks the answer: was that car recalled within a year?">
</picture>

Steps 1, 2 and 4 cover every week of the test. The agent in step 3 looks into any alert you give it.

## What the AI agent writes

The agent works like a careful researcher. It reads the reports, looks for reasons it could be wrong, and
backs up what it says with real quotes. This is one of its case files, shortened and put in plain words:

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/case-dark.svg">
  <img src="docs/images/case-light.svg" width="800" alt="A case file for the Subaru Ascent, written as of 30 August 2021, about engine and gearbox problems. Verdict: look closer. One driver said the transmission chain had snapped. Another said the car lurched forward but would not move. The agent says earlier recalls do not explain it, because they covered a sensor and a valve. What happened next: Subaru recalled it 101 days later, because the clutch could engage before the chain was held tight.">
</picture>

This is one of its best cases. Overall, its **evidence is good**: an AI check found that 37 of 40 claims
matched the report they quoted. Its **verdicts are not reliable yet**: on 60 past alerts they were no better
than guessing. So the agent explains alerts, and does not choose them.

## Try it yourself

<a href="https://anandkasoju.github.io/faultline/docs/dashboard/">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/dashboard-dark.png">
  <img src="docs/images/dashboard-light.png" width="800" alt="The Faultline dashboard for the week of 28 February 2022. It lists 10 alerts. The Hyundai Santa Cruz alert is open, showing complaints rising after the alert, what three drivers wrote, and the recall 220 days later.">
</picture>
</a>

**[Open the live dashboard](https://anandkasoju.github.io/faultline/docs/dashboard/)**, pick a week from 2021 or
2022, and see its 10 alerts. You can hide what happened next and guess for yourself.

## Does it work?

Better than simpler methods, with plenty of room to improve.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/results-dark.svg">
  <img src="docs/images/results-light.svg" width="800" alt="Bar chart of how often an alert was followed by a recall. Faultline's trained model 12.6%, biggest sudden rise 9.0%, most complaints 7.9%, random picks 5.8%.">
</picture>

- **About 1 in 8 alerts was followed by a recall** within a year. Random picks managed about 1 in 17.
  The exact figure depends slightly on the computer: 12.6% on the one used here, 12.4% on GitHub's.
- **It caught about half of the recalls it had a fair chance to catch:** 116 of 226. A fair chance
  means at least five earlier reports to go on.
- **Not every match is the same fault.** The recall is for the same car and the same part, but a rough AI check
  suggests that only about a third were for exactly what drivers had described.

### No peeking at the future

It is easy to "predict" the past if the answers leak in. So Faultline is tested as if it were running back then,
and its database refuses to show anything published later.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/rewind-dark.svg">
  <img src="docs/images/rewind-light.svg" width="800" alt="Diagram of the test. Pretend today is 28 February 2022. Faultline reads only the past, and the database refuses to show the future. Raise 10 alerts, uncover the next year and mark each alert, then move on one week and repeat.">
</picture>

## For engineers

| Skill | Where to see it |
| --- | --- |
| **AI agents** | Tool use, limited access and checked citations: [`investigator.py`](src/faultline/investigator.py) |
| **AI evaluation** | Agent tested against a single prompt, AI judge tested against labels: [experiments](docs/experiments) |
| **Search** | Right recall in the top 5 for 87% of 2,425 test complaints: [`search.py`](src/faultline/search.py) |
| **Machine learning** | A ranking model, replayed week by week: [`ranker.py`](src/faultline/ranker.py), [`replay.py`](src/faultline/replay.py) |
| **Data engineering** | Over a million messy rows, with future data blocked: [`ingest.py`](src/faultline/ingest.py), [`schema.sql`](src/faultline/schema.sql) |
| **Production** | AI call log, spending limits, and a check that fails a change if results get worse: [`llm.py`](src/faultline/llm.py), [`gate.py`](src/faultline/gate.py) |
| **Testing** | 85 automated tests, run on every change: [`tests/`](tests) |

[![Tests](https://github.com/Anandkasoju/faultline/actions/workflows/ci.yml/badge.svg)](https://github.com/Anandkasoju/faultline/actions/workflows/ci.yml)

**Built with** Python, PostgreSQL, scikit-learn, Gemma 4, Ollama, Docker and GitHub Actions.

**Next:** several agents working together, if they can beat the trained model and a single prompt.

**Go deeper**

- [Run it yourself](docs/technical.md#run-it-yourself): setup with Docker, in five commands
- [Technical notes](docs/technical.md): exact results, rules, limits, code layout and tests
- [Experiment 001](docs/experiments/001-grouping-and-ranking.md): the idea that failed and the model that worked
- [Experiment 002](docs/experiments/002-same-defect-judge.md): how far a small AI model can be trusted
- [Experiment 003](docs/experiments/003-search.md): why simple keyword search was enough
- [Experiment 004](docs/experiments/004-investigator.md): what an AI agent added, and what it did not

Data comes from [NHTSA](https://www.nhtsa.gov/nhtsa-datasets-and-apis). Faultline is an independent project
and is not a source of safety advice. To check a car for recalls, use
[nhtsa.gov/recalls](https://www.nhtsa.gov/recalls).
