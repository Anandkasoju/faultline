# 004: One investigating agent

**Outcome:** the agent writes case files that are well cited, but its verdicts are no better than guessing.
Use it to read the evidence behind an alert. Do not use it to choose or rank alerts.

## What was built

The agent gets one alert, up to eight of its complaints and up to four searches. It returns a verdict
(escalate, watch or dismiss), a chance of a recall, and claims that each quote one record. Code checks
every quote. The model is Gemma 4 E4B, the same local model as in
[experiment 002](002-same-defect-judge.md), with the make, model and years masked.

The prompt was written on 2018–2020 alerts. The test uses 60 ranker alerts from 2021–2022: 30 that were
followed by a recall and already had a same-defect label, and 30 picked at random from those that were not.

## Do the verdicts help?

| 60 alerts | Agent | Same model, one prompt, no search |
| --- | --- | --- |
| Escalate: alerts, then recalled | 24, 10 | 10, 4 |
| Watch: alerts, then recalled | 26, 13 | 43, 22 |
| Dismiss: alerts, then recalled | 10, 7 | 7, 4 |
| Model calls per alert | 5.0 | 1.1 |
| Tokens read per alert | 8,753 | 1,294 |

AUC is the chance that a recalled alert scores above one that was not. 0.5 is guessing.

| AUC (95% interval) | Agent | One prompt | Ranker score |
| --- | --- | --- | --- |
| Recalled | 0.43 (0.29 to 0.58) | 0.47 (0.33 to 0.62) | 0.58 (0.45 to 0.73) |
| Same defect recalled | 0.53 (0.34 to 0.73) | 0.50 (0.30 to 0.69) | 0.58 (0.39 to 0.75) |

- Searching did not measurably help. The gap between the agent and one prompt is -0.04 (-0.15 to +0.07).
- The intervals are wide. With 60 alerts, only a large effect would show.
- All 60 alerts are already the ranker's top picks, which makes them hard to separate, for the ranker too.

## Are the claims supported?

Every quote is real, because code checks it. Whether the claim follows from the quote was checked by reading.

- **First version: 40 claims read.** Nearly half said things like "several drivers report" while citing one
  complaint. The agent now rejects such claims, and the test above was restarted from zero with that change.
- **Final version: 40 of 179 claims read.** 37 (93%) were supported. The other 3 added something that the
  record does not say, such as a car shutting off "while driving" when it was parked.
- The summary and the argument against are free text. Only their record references are checked.
- 175 of the 179 claims cite complaints. The agent searches recalls and investigations but rarely cites them.

## Caveats

- **The claims were read by Claude, an AI model,** as were the same-defect labels.
- The first version had been run on 25 of the 60 alerts. Its claims were read before the wording rule was
  added, but its verdicts were not compared with the outcomes.
- Half of the sample was recalled, against about 1 in 8 of all ranker alerts, so do not read precision from it.
- Masking hides names, not everything. The model may still recognise a famous case.
- A larger model may do better. Set `LLM_URL`, `LLM_MODEL` and `LLM_API_KEY` to try one.
- A team of agents now has to beat both the ranker and a single prompt, not just this agent.

## Reproduce

A little over an hour for each, on 4 CPU cores. An interrupted run resumes.

```sh
uv run faultline check-investigator labels/investigations_2021_2022.csv --out results/agent.jsonl
uv run faultline check-investigator labels/investigations_2021_2022.csv --searches 0 --out results/single.jsonl
```

Start Ollama with `OLLAMA_NUM_PARALLEL=3 OLLAMA_CONTEXT_LENGTH=6144 LLAMA_ARG_CACHE_RAM=0`.
