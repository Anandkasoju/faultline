# 002: A language model that checks for the same defect

**Outcome:** a small free model agrees with the labels moderately well. It was added as an optional
extra check, not as the main score.

## Why

An alert counts as correct when the same vehicle and system is recalled within a year. The recall may
be for a different fault. The judge reads the complaints behind an alert and the recall text, and
answers one question: do they describe the same failure?

## What was tried

The model is Gemma 4 E4B, quantized to about 5 GB, running on a CPU through Ollama. It sees up to six
complaints and answers Yes or No. The prompt was not tuned. Complaint extracts were cut to 250
characters after a four-pair speed test, before any full run.

| Labels | Agree | Kappa | Precision | Recall |
| --- | --- | --- | --- | --- |
| 2018–2020, 57 pairs, used to choose the model | 81% | 0.57 | 0.64 | 0.82 |
| **2021–2023, 60 alerts, run once at the end** | **73%** | **0.43** | **0.67** | **0.61** |

Always answering No would agree with 62% of the second set, with a kappa of 0. The embedding judge from
[experiment 001](001-grouping-and-ranking.md) reached about 0.36 on the first set, with its cutoff tuned
on those same labels.

Gemma 4 12B was stopped after 29 of the first 57 pairs. It was more than twice as slow and not clearly
better. Qwen3.5 4B and 9B were downloaded but only tried on four pairs, so they are not ruled out.

## Re-scoring the replay

The judge read every correct alert from the 2021–2023 replay, which took about 30 minutes.

| Detector | Same vehicle and system | Judged the same defect |
| --- | --- | --- |
| chance | 5.8% (60/1040) | 1.2% (13/1040) |
| count | 7.9% (82/1040) | 2.5% (26/1040) |
| surge | 9.0% (94/1040) | 3.7% (38/1040) |
| ranker | 12.6% (131/1040) | 4.1% (43/1040) |

The order stays the same, but only about a third of correct alerts look like the same defect. The gap
between the ranker, surge and count is now too small to rely on, given how often the judge is wrong.

## Caveats

- A third of the alerts the judge accepts are not the same defect according to the labels, and it misses
  about four in ten that are. Do not quote its verdict on a single alert.
- **All labels were made by Claude, an AI model,** from short extracts. Some disagreements may be label
  mistakes. Labels checked by a person would settle that.
- The 60 alerts have now been used. A new prompt or model needs fresh labels for a fair final check.
