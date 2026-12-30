# 003: Search

**Outcome:** keyword search was added. Embeddings gave no gain large enough to measure, so they were not.

## The test

Some complaints name the recall they belong to. The sentences that mention the recall, the parts or the
dealer are removed, and search must find that recall from the symptoms alone. It searches only recalls of
the same vehicle and model year that were public that day. No recall counts for more than five complaints.

## Results

This is the search that ships. 2019–2021 was used for choices, and 2022–2023 was run once at the end.
Reproduce it with `faultline check-search --start 2022-01-01 --end 2024-01-01`.

| 2022–2023, 2,425 complaints | Right recall first | In the top 5 | MRR |
| --- | --- | --- | --- |
| Newest recall first, ignoring the text | 42.8% | 82.0% | 0.595 |
| **Keyword search** | **57.1%** | **86.9%** | **0.697** |

MRR averages 1 divided by the position of the right answer, so 1 is perfect.

## Did embeddings help?

This comparison ranks every recall of the vehicle, even with no word in common, so its keyword score is
slightly higher than above.

| MRR | 2019–2021 | 2022–2023 |
| --- | --- | --- |
| Keywords (BM25 with word stems) | 0.722 | 0.716 |
| `bge-small-en-v1.5` embeddings | 0.680 | 0.685 |
| Both, combined by rank | 0.726 | 0.725 |
| Gain from adding embeddings, 95% interval | -0.005 to +0.013 | -0.002 to +0.019 |

- **The filter mattered more than the ranking.** Limiting to the right model year raised keyword MRR from
  0.532 to 0.722 on 2019–2021.
- Two smaller embedding models, `potion-base-8M` and `potion-retrieval-32M`, did worse than keywords in an
  earlier round without the year filter.
- Across all vehicles at once, every method was poor, with the right recall in the top 5 at most 15% of
  the time. Embeddings did help there, so they are worth another look if search has to cross vehicles.

## Caveats

- Drivers and recalls often use different words. On 2019–2021, 206 of 2,458 complaints shared no word with
  the right recall, so keyword search cannot find it.
- People who already know about a recall may describe the fault in its terms. Real searches may be harder.
- Only recall search was measured. Complaint and investigation search use the same code but have no test
  set yet.
- The complaint's system label was left out, because it often seems to be copied from the recall.
