# 001: Grouping complaints by failure, and a trained ranker

**Outcome:** grouping did not help and was not added. A trained ranker did, and is now a detector.

## What was tried

Complaints are clustered by vehicle and NHTSA system, such as "Engine". The idea was that grouping
by what actually failed would give clearer signals.

Narratives were grouped with k-means, fitted only on complaints from before 2018:

- TF-IDF features, 300 groups
- `minishlab/potion-base-8M` embeddings with 100, 300 and 800 groups

Each was ranked by count, by surge and by severity, with and without complaints that cite an
existing recall. With NHTSA's own systems included, that made 30 setups on 2018–2020.

## What happened

| 2018–2020, 10 alerts a week | Precision |
| --- | --- |
| NHTSA systems, by count | 9.0% |
| NHTSA systems, by severity | 9.5% |
| Best text grouping | 7.1% |

The metric is part of the reason. An alert counts as correct when the same vehicle and system is
recalled later, so a vague cluster has more ways to be right. Of 66 matched pairs read by hand, only
17 were about the defect that was recalled (`labels/pairs_2018_2020.csv`; 57 rows after removing
repeats and alerts made up only of complaints that cite a recall).

An automatic same-defect judge was tried, using MiniLM embeddings and a cross-encoder. On the 57
labels its best kappa was about 0.36, too low to trust, so it was not added. By that rough judge, all
30 setups landed between 2.2% and 3.7%, too close to tell apart.

## The ranker

The ranker keeps NHTSA's systems and learns from past clusters: vehicle age, severity, growth and
earlier recalls. It trains on 2017-04 to 2020-01, so every training outcome was known before the
replay starts. On 2021–2023 it reached 12.6%, against 7.9% for count.

## Caveats

- 2021–2023 has now been used to accept this change. It is no longer untouched. 2024 onward still is.
- The ranker learns from the same loose definition of correct, so part of its gain may come from
  spotting vehicles that get recalled often.
- To check that, 30 correct alerts from each method were read without knowing which method raised
  them (`labels/alerts_2021_2023.csv`). The same defect was described in 13 of 30 for the ranker and
  10 of 30 for count. That sample is too small to show a difference.
- **All labels were made by Claude, an AI model,** from about six complaints per alert. Review them
  before quoting them.
