"""Stop a change that makes results worse, or suspiciously better."""

import json
from pathlib import Path

# How far each figure may move from the saved baseline: (drop, rise).
# A big rise usually means that the future leaked in, so it needs a person to look.
LIMITS = {
    "ranker precision": (0.01, 0.04),
    "ranker detectable caught": (0.04, 0.12),
    "search first": (0.01, 0.10),
    "search top 5": (0.01, 0.08),
}


def check(baseline: dict[str, float], measured: dict[str, float]) -> tuple[str, bool]:
    """A table of every figure, and whether all of them are within limits."""
    lines = ["| Figure | Baseline | Now | Result |", "| --- | --- | --- | --- |"]
    passed = True
    for name, (drop, rise) in LIMITS.items():
        before, now = baseline[name], measured[name]
        change = round(now - before, 6)
        if change < -drop:
            result = f"FAILED: fell more than {drop:.0%}"
        elif change > rise:
            result = f"FAILED: rose more than {rise:.0%}, check for leaked future data"
        else:
            result = "ok"
        passed &= result == "ok"
        lines.append(f"| {name} | {before:.1%} | {now:.1%} | {result} |")
    return "\n".join(lines), passed


def save(path: Path, measured: dict[str, float]) -> None:
    path.write_text(json.dumps({k: round(measured[k], 4) for k in LIMITS}, indent=2) + "\n")
